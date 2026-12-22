"""
Trade-Bot P0 — Signal Aggregator (Flux 1)
Veille continue : lit les caches Redis, calcule un score de tension par actif.
Pur algorithmique, zero appel API, zero LLM.
Declenchement event-driven : si tension > seuil -> convoque le ContextBuilder.
"""

import json
import logging
import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from Flask.lib import data_catalog, facteur_z

from .config import (
    TENSION_WEIGHTS, TENSION_THRESHOLD,
    TENSION_DELTA_THRESHOLD, TENSION_CRITICAL, REDIS_KEYS,
    INERTIA_LAYERS, REDIS_HISTORY_KEYS, ACCELERATION_CONFIG,
    ASSET_RSS_KEYWORDS, GEO_EXPOSURE_ZONES,
    MAX_DECISIONS_PER_ASSET_PER_DAY, TRIGGER_CONFIG,
    get_tracked_assets, get_yfinance_redis_keys, get_ta_summary_symbols,
    resolve_asset_id, tradable, yf_cache_key as _yf_cache_key,
)
from .inertia import shift as shift_layer
from .utils import keyword_matcher, safe_json as _safe_json

logger = logging.getLogger(__name__)

# Ton de presse par actif (decision de l'auteur du 31/10/2026) : ecart a l'actualite ordinaire, puis a l'histoire propre
PRESS_TONE_KEY = 'tradebot:press_tone:stats'
PRESS_TONE_TTL = 30 * 86400
PRESS_TONE_MIN_ARTICLES = 3          # en dessous, le ton d'un actif n'est ni lu ni appris
PRESS_TONE_SIGMA_FLOOR = 0.03        # plancher de l'ecart-type (echelle du sentiment, -1 a 1)
PRESS_TONE_POINTS_PER_Z = 15.0       # v1 : un ecart-type de degradation = +15 points de stress de presse


def _weighted_mean(pairs) -> Optional[float]:
    """Moyenne ponderee des seules valeurs disponibles (None ecarte), poids renormalises."""
    avail = [(v, w) for v, w in pairs if v is not None]
    total_w = sum(w for _, w in avail)
    if total_w <= 0:
        return None
    return sum(v * w for v, w in avail) / total_w


def _piecewise(x: float, points) -> float:
    """Interpolation lineaire sur des points (x, y) croissants, bornee aux extremites."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


# ICR (indice du cout reel, base 100 = prix d'il y a un an) → tension 0-100.
# Points d'appui = seuils du module lui-meme (real_cost_index.ICR_LEVELS) :
# STABLE <= 103, TENSION <= 107, STRESS <= 112, CRITIQUE au-dela.
_ICR_TENSION_POINTS = [(97, 10), (100, 20), (103, 35), (107, 60), (112, 85), (118, 100)]


# ── Cadence des decisions (arbitrage 2026-10-01) ──────────────────────────
_STATS_KEY = 'tradebot:tension_stats:{}'
# Requete de presse du scan hors contexte Flask (PostgreSQL direct) : bornee, comme toute requete du Trade-Bot (A05)
SCAN_QUERY_TIMEOUT_MS = 20000
_STATS_TTL = 7 * 86400
_LAST_DECIDED_KEY = 'tradebot:last_decided'
_DAILY_COUNT_KEY = 'tradebot:decisions_today:{}'


def _today_key() -> str:
    return _DAILY_COUNT_KEY.format(datetime.now(timezone.utc).strftime('%Y%m%d'))


def _ewma_update(stats: Optional[dict], value: float) -> dict:
    """Moyenne et variance exponentielles (demi-vie TRIGGER_CONFIG en scans)."""
    alpha = 1.0 - 0.5 ** (1.0 / TRIGGER_CONFIG['ewma_half_life_scans'])
    if not stats or stats.get('n', 0) == 0:
        return {'mean': value, 'var': 0.0, 'n': 1}
    diff = value - stats['mean']
    incr = alpha * diff
    return {
        'mean': stats['mean'] + incr,
        'var': (1.0 - alpha) * (stats['var'] + diff * incr),
        'n': stats['n'] + 1,
    }


def _ewma_sigma(stats: dict, floor: Optional[float] = None) -> float:
    """Ecart-type corrige du biais de demarrage (variance initialisee a 0), avec plancher.

    floor : plancher dans l'unite du signal (par defaut celui de la tension, 0-100).
    """
    alpha = 1.0 - 0.5 ** (1.0 / TRIGGER_CONFIG['ewma_half_life_scans'])
    n = stats.get('n', 0)
    correction = 1.0 - (1.0 - alpha) ** max(1, n - 1)
    var = stats.get('var', 0.0) / correction if correction > 0 else 0.0
    floor = TRIGGER_CONFIG['sigma_floor'] if floor is None else floor
    return max(math.sqrt(max(var, 0.0)), floor)


def evaluate_trigger(tension: float, coverage: float, critical_threshold: float,
                     stats: Optional[dict], last_decided: Optional[dict],
                     decisions_today: int) -> dict:
    """Decide si un actif merite une decision a ce scan.

    - significatif : tension au-dela du seuil critique absolu, ou ecart a la
      moyenne propre de l'actif >= z_trigger ecarts-types (apres echauffement) ;
    - nouveau : la tension a bouge d'au moins novelty_sigma ecarts-types depuis
      la derniere decision sur cet actif (sinon on redeciderait la meme chose) ;
    - plafond : au plus MAX_DECISIONS_PER_ASSET_PER_DAY decisions par jour UTC ;
    - couverture : assez de composantes renseignees pour que la tension ait un sens.
    """
    stats = stats or {}
    sigma = _ewma_sigma(stats) if stats.get('n') else TRIGGER_CONFIG['sigma_floor']
    warm = stats.get('n', 0) >= TRIGGER_CONFIG['warmup_scans']
    z = (tension - stats['mean']) / sigma if warm else None

    critical = tension >= critical_threshold
    significant = critical or (z is not None and abs(z) >= TRIGGER_CONFIG['z_trigger'])
    novel = (last_decided is None
             or abs(tension - float(last_decided.get('tension', 0.0)))
             >= TRIGGER_CONFIG['novelty_sigma'] * sigma)

    blocked = None
    if coverage < TRIGGER_CONFIG['min_coverage']:
        blocked = 'low_coverage'
    elif not significant:
        blocked = 'warmup' if not warm and not critical else None
    elif not novel:
        blocked = 'no_change_since_last_decision'
    elif decisions_today >= MAX_DECISIONS_PER_ASSET_PER_DAY:
        blocked = 'daily_cap'

    triggered = significant and blocked is None
    reason = None
    if triggered:
        reason = 'critical_threshold' if critical else 'significant_change'
    return {
        'triggered': triggered,
        'trigger_reason': reason,
        'blocked_by': blocked,
        'z': round(z, 2) if z is not None else None,
        'sigma': round(sigma, 2),
        'baseline': round(stats['mean'], 1) if stats.get('n') else None,
    }


def record_dispatch(rc, asset_id: str, tension: float):
    """Note qu'une decision a ete demandee pour cet actif (cadence)."""
    try:
        key = _today_key()
        pipe = rc.pipeline()
        pipe.hincrby(key, asset_id, 1)
        pipe.expire(key, 2 * 86400)
        pipe.hset(_LAST_DECIDED_KEY, asset_id, json.dumps({
            'tension': tension, 'at': datetime.now(timezone.utc).isoformat()}))
        pipe.expire(_LAST_DECIDED_KEY, _STATS_TTL)
        pipe.execute()
    except Exception as e:
        logger.debug("[TRADEBOT] record_dispatch %s: %s", asset_id, e)


def _extract_score(data: Optional[dict], *paths) -> Optional[float]:
    """Extrait un score numerique depuis un dict imbrique, essaie plusieurs paths."""
    if not data:
        return None
    for path in paths:
        val = data
        for key in path.split('.'):
            if isinstance(val, dict):
                val = val.get(key)
            else:
                val = None
                break
        if val is not None:
            try:
                return float(val)
            except (ValueError, TypeError):
                continue
    return None


# ── OMEGA risk_level → score 0-100 (CB-07) ───────────────────────────────
# compute_risk_level() retourne une string brute parmi ces 4 niveaux
# (omega_engine.py). On la mappe en tension 0-100 : haut = risque eleve.
# ── S3c (15/10/2026) : report des entrees geopolitiques absentes, avec leur age ──────────────────────────────────────
# Archive du 10 au 15 octobre (207 scans, 90 actifs) : le score geopolitique sautait d'au moins 5 points a 37 % des scans,
# en partie parce qu'une entree manquait un scan et que les poids etaient renormalises (meteo spatiale presente 28 % du
# temps, une panne des sanctions de 2 h 54, les deux cles d'OMEGA moyennees quand l'une manquait). Une entree absente
# reprend sa derniere valeur tant qu'elle n'est pas plus vieille que son age maximal (valide le 15/10/2026), et cet age
# est archive. Un vrai changement de valeur n'est jamais lisse : le basculement du niveau OMEGA est sa lecture des
# inerties de ses chaines causales. La presse n'est pas reportee : son absence (aucun article en 3 jours) est une
# information.
GEO_CARRY_KEY = 'tradebot:geo:last_inputs'
GEO_CARRY_TTL = 3 * 86400
GEO_CARRY_MAX_S = {
    'omega_risk': 2 * 3600, 'omega_resonance': 2 * 3600,      # reportees separement : plus de moyenne a moitie absente
    'space_weather': 6 * 3600,                               # indice Kp publie toutes les 3 h
    'sanctions': 24 * 3600, 'corruption': 24 * 3600,         # donnees quotidiennes ou plus lentes
    'acled': 24 * 3600, 'death_7d': 24 * 3600, 'ocha': 24 * 3600,
    'maslow_fr': 24 * 3600, 'maslow_us': 24 * 3600, 'politico_net': 24 * 3600,
}


def _geo_present(value) -> bool:
    return value is not None and value != {} and value != []


def carry_geo_inputs(shared: Dict, memory: Dict[str, dict], now: datetime) -> Tuple[Dict[str, int], Dict[str, dict]]:
    """Complete `shared` avec la derniere valeur connue des entrees geopolitiques absentes.

    memory : {nom: {'value', 'at'}} (derniere valeur lue de chaque entree). Rend (ages en secondes des valeurs
    reportees, mises a jour de la memoire pour les entrees lues a ce scan)."""
    carried, updates = {}, {}
    stamp = now.isoformat()
    for name, max_age in GEO_CARRY_MAX_S.items():
        value = shared.get(name)
        if _geo_present(value):
            updates[name] = {'value': value, 'at': stamp}
            continue
        last = memory.get(name) if isinstance(memory, dict) else None
        if not isinstance(last, dict) or not _geo_present(last.get('value')):
            continue
        try:
            at = datetime.fromisoformat(str(last.get('at')))
        except ValueError:
            continue
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        age = (now - at).total_seconds()
        if 0 <= age <= max_age:
            shared[name] = last['value']
            carried[name] = max(1, int(age))
    return carried, updates


def _read_investo(rc, key):
    """Lecture d'une clé de l'Investo-Meter par le catalogue commun (âge lu dans investo:stamps) ; absente sur erreur."""
    try:
        return data_catalog.read(rc, key)
    except Exception:
        return data_catalog.absent(key)


def investo_corruption(countries) -> Dict[str, float]:
    """{code ISO: risque de corruption 0-100} de l'Investo-Meter (WGI CC.EST, investo:countries), meme valeur que dans
    la formule du risque pays. Remplace sec:corruption:summary, decrit par nom de pays en francais ('pays',
    'score_corruption') : la couche n'etait jamais renseignee (0 % de presence du 10 au 15 octobre)."""
    out = {}
    for c in countries if isinstance(countries, list) else []:
        if not isinstance(c, dict) or not c.get('code'):
            continue
        value = (c.get('risk_breakdown') or {}).get('corruption')
        if isinstance(value, (int, float)) and math.isfinite(value):
            out[c['code']] = float(value)
    return out


_RISK_LEVEL_SCORES = {
    'STABLE': 20.0,
    'ELEVATED': 40.0,
    'HIGH': 70.0,
    'CRITICAL': 100.0,
}


def _facteur_z_value(fz) -> Optional[float]:
    """Moyenne des |z| des secteurs mesurés (dissonance RSS <-> social globale), par le lecteur unique du Facteur Z ;
    None si absent. L'ancien format dict (valeur directe) reste lu par robustesse."""
    if isinstance(fz, dict) and not fz.get('sectors'):
        return _extract_score(fz, 'value', 'facteur_z', 'score')
    mean = facteur_z.mean_abs_z(facteur_z.sectors(fz))
    return round(mean, 4) if mean is not None else None


# ── I-1 : contrat Investo-Meter → Trade-Bot ────────────────────────────────────────────────────────────────────────
# Une donnée de l'Investo-Meter plus vieille que sa fraîcheur (catalogue commun, dates d'écriture investo:stamps) ou
# absente n'alimente pas le scan : la seule contribution qui en dépend est retirée (score média, couche corruption,
# cause d'accélération), jamais l'actif entier ; pendant le préchauffage, ces contributions sont simplement absentes.
INVESTO_REDIS_NAMES = ('facteur_z',)


def investo_withheld(envelopes: Dict) -> List[str]:
    """Noms logiques des lectures de l'Investo-Meter présentes mais périmées : leur valeur n'est pas servie."""
    return sorted(n for n in INVESTO_REDIS_NAMES
                  if n in envelopes and envelopes[n].present and envelopes[n].stale)


def _exposure_zones(asset_id: str, cfg: dict = None) -> list:
    """Zones d'exposition géo d'un actif.

    Priorité au country_expo dynamique (classificateur de tickers, stocké
    dans le registre), sinon GEO_EXPOSURE_ZONES statique résolu ticker→asset ID.
    Corrige la dégradation silencieuse où le registre dynamique clé par ticker
    ('CL=F') ne matchait pas les maps statiques clées par asset ID ('WTI').
    """
    if cfg and cfg.get('country_expo'):
        return cfg['country_expo']
    return GEO_EXPOSURE_ZONES.get(resolve_asset_id(asset_id), [])


def _press_terms(ticker: str, name: Optional[str], rc=None) -> list:
    """Termes du moteur de presse unique (investo_meter.press) pour un ticker sans mots-cles cures. Nom : celui du
    registre, sinon le profil yFinance en cache (comme la fiche actif de l'Investo-Meter), sinon le symbole seul."""
    tk = (ticker or '').upper()
    if not name or name.upper() == tk:
        name = None
        try:
            profile = _safe_json(rc.get(f'ticker:profile:{tk}')) if rc is not None else None
            if isinstance(profile, dict):
                fund = profile.get('fundamentals') or profile
                name = fund.get('name') or fund.get('longName') or fund.get('shortName')
        except Exception:
            name = None
    try:
        from Flask.modules.investo_meter import press
        return press.build_terms(tk, name)
    except Exception:
        return []


def _finite_or_none(v) -> Optional[float]:
    """Nombre fini, ou None (absent, texte, NaN, infini)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


# Bonus d'état ionosphérique du score de météo spatiale, par état publié par le SDR (voir `_geo_space_weather`)
_IONO_STATE_BONUS = {'normal': 0, 'disturbed': 20, 'blackout': 50}


class SignalAggregator:
    """
    Aggregateur de signaux pour le Trade-Bot.
    Lit tous les caches Redis existants, produit un score de tension par actif.
    """

    def __init__(self):
        self._last_tensions: Dict[str, float] = {}
        self._last_scan_at: Optional[str] = None
        self._geo_parts: Dict[str, Dict] = {}

    def scan(self, rc, persist: bool = False) -> Dict:
        """
        Scan complet : lit Redis, calcule tensions, detecte declenchements.

        Args:
            rc: connexion Redis (from redis_conn())
            persist: True pour le seul scan periodique (Celery). Il memorise la
                tension de reference, les moyennes par actif et le cadencement.
                Les scans d'affichage (tableau de bord, chat) restent en lecture
                seule : auparavant ils ecrasaient la tension precedente toutes
                les minutes, et le delta du scan periodique tombait a ~0.

        Returns:
            {
                'assets': {asset_id: {tension, delta, components, triggered, ...}},
                'global_stress': float,
                'triggers': [asset_ids qui depassent le seuil],
                'scanned_at': ISO timestamp,
                'redis_health': {key: bool alive}
            }
        """
        now = datetime.utcnow().isoformat()

        # ── 1. Lire toutes les cles Redis via MGET (1 round-trip) ──────
        from .cache_contract import batch_read_contracted
        raw_data = {}
        redis_health = {}
        withheld = []
        try:
            envelopes = batch_read_contracted(rc, REDIS_KEYS)
            for name, env in envelopes.items():
                raw_data[name] = env.value
                redis_health[name] = env.present
            # I-1 : Investo-Meter périmé → valeur non servie, contribution retirée (présence comptée normalement)
            for name in investo_withheld(envelopes):
                raw_data[name] = None
                withheld.append(name)
        except Exception as e:
            logger.warning("MGET batch error, fallback sequentiel: %s", e)
            for name, key in REDIS_KEYS.items():
                try:
                    val = rc.get(key)
                    raw_data[name] = _safe_json(val)
                    redis_health[name] = val is not None
                except Exception:
                    raw_data[name] = None
                    redis_health[name] = False

        # Cles absentes de ce scan : archivees avec l'observation v2 pour reperer les sources
        # intermittentes (une composante absente est ecartee et les poids sont renormalises)
        raw_data['_redis_missing'] = sorted(k for k, ok in redis_health.items() if not ok)
        self._geo_parts = {}

        # ── 1b. Lire les cles yfinance prix par actif (MGET batch) ─────
        yf_redis_keys = get_yfinance_redis_keys()
        yf_batch = {}  # {nom_logique: cle_redis_hashee}
        for asset_id, keys in yf_redis_keys.items():
            for logical_key in keys:
                lk = f'_yf_{logical_key}'
                if lk not in yf_batch:
                    yf_batch[lk] = _yf_cache_key(logical_key)
        try:
            yf_envelopes = batch_read_contracted(rc, yf_batch)
            for name, env in yf_envelopes.items():
                parsed = env.value
                # Unwrap cache_manager envelope {data: {...}, cached_at, ...}
                if isinstance(parsed, dict) and 'data' in parsed:
                    parsed = parsed['data']
                raw_data[name] = parsed
        except Exception as e:
            logger.warning("MGET yfinance batch error: %s", e)
            for name, redis_key in yf_batch.items():
                try:
                    val = rc.get(redis_key)
                    parsed = _safe_json(val)
                    if isinstance(parsed, dict) and 'data' in parsed:
                        parsed = parsed['data']
                    raw_data[name] = parsed
                except Exception:
                    raw_data[name] = None

        # ── 1c. RSS sentiment par actif (batch DB query) ────────────────
        tracked = get_tracked_assets()
        rss_sentiment = self._batch_rss_sentiment(tracked, rc)
        self._press_tone(rss_sentiment, rc, persist)
        raw_data['_rss_sentiment'] = rss_sentiment
        # Presse des pays d'exposition (lot 1 du 27/10/2026) : une lecture, commune aux deux moteurs
        raw_data['_country_press'], raw_data['_country_press_assets'] = self._country_press(tracked, rc)

        # ── 2. Extraire les metriques partagees (cross-asset) ────────────
        shared = self._extract_shared_metrics(raw_data)
        # S3c : corruption lue dans l'Investo-Meter (code ISO), lecture explicite hors du ratio de sante du scan
        # I-1 : lue par le catalogue commun ; une table perimee n'est jamais servie comme fraiche. La corruption etant
        # lente, la regle S3c s'applique ensuite : la derniere valeur fraiche est reportee avec son age (24 h au plus),
        # sinon la couche est retiree (et elle seule)
        countries_env = _read_investo(rc, 'investo:countries')
        shared['corruption'] = investo_corruption(countries_env.value) if countries_env.status == 'measured' else {}
        # S3c : entrees geopolitiques absentes reportees, avec leur age (memoire avancee par le seul scan periodique)
        carried, carry_updates = carry_geo_inputs(shared, self._read_hash_json(rc, GEO_CARRY_KEY),
                                                  datetime.now(timezone.utc))
        shared['_geo_carried'] = carried
        if countries_env.status == 'carried' and 'corruption' not in carried:
            withheld.append('countries')
        shared['_investo_withheld'] = withheld
        if persist and carry_updates:
            try:
                pipe = rc.pipeline()
                for name, entry in carry_updates.items():
                    pipe.hset(GEO_CARRY_KEY, name, json.dumps(entry, default=str))
                pipe.expire(GEO_CARRY_KEY, GEO_CARRY_TTL)
                pipe.execute()
            except Exception as _carry_err:
                logger.debug("[TRADEBOT] memoire geo : %s", _carry_err)

        # ── 3. Calculer la tension par actif ─────────────────────────────
        assets_result = {}
        triggers = []
        prices = {}
        no_data = []

        asset_ids = list(tracked.keys())
        prev_tensions = self._read_float_map(rc, [f'tradebot:tension_last:{a}' for a in asset_ids])
        stats_map = self._read_json_map(rc, [_STATS_KEY.format(a) for a in asset_ids])
        last_decided = self._read_hash_json(rc, _LAST_DECIDED_KEY)
        daily_counts = self._read_hash_int(rc, _today_key())
        new_stats = {}

        for i, (asset_id, asset_cfg) in enumerate(tracked.items()):
            yf_data = self._yf_data_for(asset_id, raw_data)
            if yf_data and yf_data.get('current_price') is not None:
                prices[asset_id] = yf_data['current_price']

            components = self._compute_components(asset_id, asset_cfg, raw_data, shared)
            tension, coverage = self._weighted_tension(components)
            if tension is None:
                no_data.append(asset_id)
                continue

            # Tension precedente du scan periodique (survit entre taches Celery)
            prev_tension = prev_tensions[i] if prev_tensions[i] is not None else tension
            delta = tension - prev_tension

            # Seuils adaptes par couche d'inertie (le seuil critique reste absolu). Une flambee de presse sur un pays
            # d'exposition accelere la couche d'un cran, sans donner de sens (meme regle que la cause d'inertie du v2)
            declared_layer = asset_cfg.get('layer', 'medium')
            press_surges = (raw_data.get('_country_press_assets') or {}).get(asset_id) or []
            layer_id = shift_layer(declared_layer, 1) if press_surges else declared_layer
            layer = INERTIA_LAYERS.get(layer_id, INERTIA_LAYERS['medium'])
            t_threshold = layer.get('tension_threshold', TENSION_THRESHOLD)
            d_threshold = layer.get('delta_threshold', TENSION_DELTA_THRESHOLD)
            c_threshold = layer.get('critical_threshold', TENSION_CRITICAL)

            stats = stats_map[i]
            trig = evaluate_trigger(
                tension, coverage, c_threshold, stats,
                last_decided.get(asset_id), daily_counts.get(asset_id, 0),
            )
            # Rendement ou indice de volatilité : sa tension reste lue (stress global), mais il ne déclenche aucune
            # décision ; observé, jamais négocié (décision de l'auteur du 05/12/2026, addendum 142)
            if not tradable(asset_id, asset_cfg):
                trig = dict(trig, triggered=False, trigger_reason=None, blocked_by='not_tradable')
            new_stats[asset_id] = _ewma_update(stats, tension)

            assets_result[asset_id] = {
                'tension': round(tension, 1),
                'delta': round(delta, 1),
                'previous': round(prev_tension, 1),
                'coverage': round(coverage, 2),
                'triggered': trig['triggered'],
                'trigger_reason': trig['trigger_reason'],
                'blocked_by': trig['blocked_by'],
                'z': trig['z'],
                'baseline': trig['baseline'],
                'sigma': trig['sigma'],
                'decisions_today': daily_counts.get(asset_id, 0),
                'components': {k: (round(v, 2) if v is not None else None)
                               for k, v in components.items()},
                'geo_parts': self._geo_parts.get(asset_id),
                'asset_class': asset_cfg['class'],
                'label': asset_cfg['label'],
                'layer': layer_id,
                'layer_declared': declared_layer,
                'country_press': press_surges or None,
                'thresholds': {
                    'tension': t_threshold,
                    'delta': d_threshold,
                    'critical': c_threshold,
                },
            }

            if trig['triggered']:
                triggers.append(asset_id)

        if no_data:
            logger.info("[TRADEBOT] %d actifs sans aucune composante renseignee: %s",
                        len(no_data), no_data[:10])

        # ── 4. Score de stress global ────────────────────────────────────
        all_tensions = [a['tension'] for a in assets_result.values()]
        global_stress = sum(all_tensions) / len(all_tensions) if all_tensions else 0

        # ── 5. Analyse temporelle — history reads + acceleration ─────────
        history_data = self._read_history_keys(rc)
        temporal = self._compute_temporal_dynamics(history_data)

        # ── 5b. Coherence cross-asset des deltas ────────────────────────
        cross_asset = self._compute_cross_asset_coherence(assets_result)

        # ── 6. Memoriser pour le prochain cycle (scan periodique seulement) ──
        self._last_tensions = {aid: a['tension'] for aid, a in assets_result.items()}
        self._last_scan_at = now
        if persist:
            try:
                pipe = rc.pipeline()
                for aid, a in assets_result.items():
                    pipe.setex(f'tradebot:tension_last:{aid}', 86400, str(a['tension']))
                for aid, st in new_stats.items():
                    pipe.setex(_STATS_KEY.format(aid), _STATS_TTL, json.dumps(st))
                pipe.execute()
            except Exception as _persist_err:
                logger.debug("[TRADEBOT] Tension persist error: %s", _persist_err)

        # ── 7. Moteur v2 : conviction signee de chaque actif (PR 2) ──────
        blind_spots, observation = [], None
        try:
            from .v2_inputs import evaluate_all
            v2_results, blind_spots, observation = evaluate_all(
                rc, tracked, raw_data, shared, assets_result,
                lambda aid: self._yf_data_for(aid, raw_data), persist=persist)
            for aid, v2 in v2_results.items():
                assets_result[aid]['v2'] = v2
        except Exception as e:
            logger.warning("[TRADEBOT-V2] Evaluation impossible: %s", e, exc_info=True)

        # Ordre de traitement (le budget par scan est limite) : seuil critique,
        # puis par strates — direction nette (A), conflit (B), signaux faibles (C) —
        # et, dans chaque strate, l'ecart le plus atypique d'abord.
        stratum_rank = {'A': 0, 'B': 1, 'C': 2}
        triggers.sort(key=lambda aid: (
            assets_result[aid]['trigger_reason'] != 'critical_threshold',
            stratum_rank.get((assets_result[aid].get('v2') or {}).get('stratum'), 3),
            -abs(assets_result[aid]['z'] or 0.0)))

        return {
            'assets': assets_result,
            'global_stress': round(global_stress, 1),
            'triggers': triggers,
            'prices': prices,
            'v2_blind_spots': blind_spots,
            # Lectures brutes du scan periodique, archivees par la tache de scan
            'v2_observation': observation,
            'temporal_dynamics': temporal,
            'cross_asset_coherence': cross_asset,
            'scanned_at': now,
            'redis_health': redis_health,
        }

    # ── Lectures Redis groupees (cadence) ────────────────────────────────

    @staticmethod
    def _read_float_map(rc, keys) -> List[Optional[float]]:
        try:
            values = rc.mget(keys) if keys else []
        except Exception:
            values = [None] * len(keys)
        out = []
        for v in values:
            try:
                out.append(float(v.decode() if isinstance(v, bytes) else v) if v is not None else None)
            except (TypeError, ValueError):
                out.append(None)
        return out

    @staticmethod
    def _read_json_map(rc, keys) -> List[Optional[dict]]:
        try:
            values = rc.mget(keys) if keys else []
        except Exception:
            values = [None] * len(keys)
        out = []
        for v in values:
            parsed = _safe_json(v)
            out.append(parsed if isinstance(parsed, dict) else None)
        return out

    @staticmethod
    def _read_hash_json(rc, key) -> Dict[str, dict]:
        try:
            raw = rc.hgetall(key) or {}
        except Exception:
            return {}
        out = {}
        for k, v in raw.items():
            k = k.decode() if isinstance(k, bytes) else k
            parsed = _safe_json(v)
            if isinstance(parsed, dict):
                out[k] = parsed
        return out

    @staticmethod
    def _read_hash_int(rc, key) -> Dict[str, int]:
        try:
            raw = rc.hgetall(key) or {}
        except Exception:
            return {}
        out = {}
        for k, v in raw.items():
            k = k.decode() if isinstance(k, bytes) else k
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                continue
        return out

    def _extract_shared_metrics(self, raw: Dict) -> Dict:
        """Extrait les metriques cross-asset (regime, FNG, OMEGA, etc.)."""
        regime = raw.get('market_regime') or {}
        fng = raw.get('fear_greed') or {}
        omega = raw.get('omega_latest') or {}
        omega_risk = raw.get('omega_risk_level')
        fz = raw.get('facteur_z')
        ta = raw.get('technical') or {}
        resonance = raw.get('omega_resonance') or {}

        # CB-07 : omega:risk_level:last est une string brute → mapper 0-100
        omega_risk_score = None
        if isinstance(omega_risk, str):
            omega_risk_score = _RISK_LEVEL_SCORES.get(omega_risk)
        elif isinstance(omega_risk, dict):
            omega_risk_score = _extract_score(omega_risk, 'level', 'risk_level', 'value')

        # ── Geopolitique enrichie (v2) ──────────────────────────────────
        space_wx = raw.get('space_weather') or {}
        acled = raw.get('acled_summary') or {}
        sanctions = raw.get('sanctions_summary') or {}
        death_7d = raw.get('death_7d') or {}
        ocha = raw.get('ocha_data') or {}

        return {
            'regime_composite': _extract_score(regime, 'composite_score', 'composite'),
            'regime_label': regime.get('regime', regime.get('regime_label', 'unknown')),
            'fng_value': _extract_score(fng, 'value', 'score', 'fng_value'),
            'omega_risk': omega_risk_score,
            'omega_resonance': _extract_score(resonance, 'amplitude'),
            'media_sentiment': _extract_score(omega, 'media_sentiment', 'sentiment'),
            'facteur_z': _facteur_z_value(fz),
            'ta_summary': ta,
            'carry': raw.get('carry_trade') or {},
            'cascade': raw.get('cascade_index') or {},
            'bonds': raw.get('bonds') or {},
            'bond_equity_div': raw.get('bond_equity_div') or {},
            'correlations': raw.get('correlations') or {},
            'breadth': raw.get('breadth') or {},
            'refuge_flow': raw.get('refuge_flow') or {},
            'logistics': raw.get('logistics_stress') or {},
            # Phase B — signaux precedemment lus mais non scores
            'concentration': raw.get('concentration') or {},
            'real_cost': raw.get('real_cost') or {},
            'sector_rotation': raw.get('sector_rotation') or {},
            # 'corruption' : lu dans l'Investo-Meter par scan() (S3c)
            # Phase B — nouveaux signaux
            'maslow_fr': raw.get('maslow_fr') or {},
            'maslow_us': raw.get('maslow_us') or {},
            'politico_net': raw.get('politico_net') or {},
            'osome': raw.get('osome_dashboard') or {},
            # Flux Strategiques HHI (supply chain)
            'flux_hhi': raw.get('flux_hhi') or {},
            # Geo enrichie v2
            'space_weather': space_wx,
            'acled': acled,
            'sanctions': sanctions,
            'death_7d': death_7d,
            'ocha': ocha,
        }

    def _compute_components(self, asset_id: str, cfg: dict,
                            raw: Dict, shared: Dict) -> Dict[str, float]:
        """Calcule chaque composante de tension pour un actif.

        Chaque scoreur recoit asset_id + cfg pour differencier par actif/classe.
        Avant v2 (2026-09-04), 85% des composantes etaient globales.
        Apres v2 : ~70% per-asset grace aux donnees existantes dans Redis.
        """

        # ── Price momentum (per-asset via yfinance) ──────────────────────
        price_score = self._score_price_momentum(asset_id, cfg, raw)

        # ── Technical Analysis (per-asset via ta:summary.assets[symbol]) ─
        ta_score = self._score_technical(shared.get('ta_summary'), asset_id)

        # ── Regime stress (per-asset class: crypto/forex/commodity/equity)─
        regime_score = self._score_regime(shared, cfg)

        # ── Quant-Lab composite (per-asset class: filtre interpréteurs) ──
        quant_score = self._score_quant_lab(shared, cfg)

        # ── Fear & Greed (per-asset: crypto FNG / FZ sectoriel / global) ─
        fng_score = self._score_fng(shared, raw, cfg)

        # ── Media / OMEGA sentiment (per-asset via FZ sectoriel) ─────────
        media_score = self._score_media(shared, raw, cfg)

        # ── Geopolitical (per-asset via SCENARIO_ASSET_IMPACT) ───────────
        geo_score = self._score_geopolitical(shared, raw, asset_id, cfg)

        return {
            'price_momentum': price_score,
            'technical_score': ta_score,
            'regime_stress': regime_score,
            'quant_signals': quant_score,
            'fear_greed': fng_score,
            'media_sentiment': media_score,
            'geopolitical': geo_score,
        }

    def _weighted_tension(self, components: Dict[str, Optional[float]]) -> Tuple[Optional[float], float]:
        """Tension ponderee sur les seules composantes renseignees.

        Une composante absente valait 50 (« neutre ») : la tension etait tiree
        vers 50 et tous les actifs se ressemblaient. Elle est desormais ecartee
        et les poids sont renormalises. Retourne (tension, couverture) ou la
        couverture est la part des poids effectivement renseignee.
        """
        total_w = sum(TENSION_WEIGHTS.values())
        pairs = [(components.get(key), w) for key, w in TENSION_WEIGHTS.items()]
        tension = _weighted_mean(pairs)
        coverage = sum(w for v, w in pairs if v is not None) / total_w if total_w else 0.0
        if tension is None:
            return None, 0.0
        return min(100.0, max(0.0, tension)), coverage

    # ── Scoring individuel ───────────────────────────────────────────────
    # Chaque scoreur renvoie None quand la donnee manque (jamais un 50 fictif).

    def _yf_data_for(self, asset_id: str, raw: Dict) -> Optional[dict]:
        for key in get_yfinance_redis_keys().get(asset_id, []):
            d = raw.get(f'_yf_{key}')
            if d and d.get('success'):
                return d
        return None

    def _score_price_momentum(self, asset_id: str, cfg: dict, raw: Dict) -> Optional[float]:
        """Score base sur la volatilite recente des prix (yfinance Redis)."""
        yf_data = self._yf_data_for(asset_id, raw)
        if not yf_data:
            return None

        change_pct = yf_data.get('change_percent')
        if change_pct is None:
            return None

        try:
            change_pct = float(change_pct)
        except (ValueError, TypeError):
            return None

        # Logique : forte variation absolue = haute tension
        # |change| 0% = 0 tension, |change| >= 5% = 100 tension
        # Echelle non-lineaire : petits mouvements ignorés, gros amplifie
        abs_change = abs(change_pct)

        # Seuils adaptes par classe d'actif
        asset_class = cfg.get('class', '')
        if asset_class == 'crypto':
            # Crypto : volatilite naturellement plus haute
            # 0% -> 20, 3% -> 50, 8% -> 90, 15%+ -> 100
            score = min(100.0, 20.0 + abs_change * 10.0)
        elif asset_class == 'forex':
            # Forex : mouvements petits mais significatifs
            # 0% -> 20, 0.5% -> 50, 1.5% -> 80, 3%+ -> 100
            score = min(100.0, 20.0 + abs_change * 40.0)
        else:
            # Commodites, indices : echelle standard
            # 0% -> 20, 1% -> 40, 3% -> 80, 5%+ -> 100
            score = min(100.0, 20.0 + abs_change * 16.0)

        # Bonus directionnel : chute = plus de tension que hausse
        if change_pct < 0:
            score = min(100.0, score * 1.15)

        return round(score, 1)

    def _score_technical(self, ta_summary: Optional[dict],
                         asset_id: str = '') -> Optional[float]:
        """Score de l'analyse technique de l'actif dans ta:summary, ou None : actif sans analyse, ou analyse perimee.
        Il n'y a plus de repli sur un score global (la valeur d'une autre serie, audit du 31/10/2026)."""
        if not ta_summary or not isinstance(ta_summary, dict):
            return None
        from Flask.modules.archive.technical import is_fresh
        symbol = get_ta_summary_symbols().get(asset_id)
        asset_ta = (ta_summary.get('assets') or {}).get(symbol) if symbol else None
        if not is_fresh(asset_ta):
            return None
        try:
            return min(100.0, float(asset_ta['score']))
        except (KeyError, TypeError, ValueError):
            return None

    def _score_regime(self, shared: Dict, cfg: dict = None) -> Optional[float]:
        """Traduit le regime de marche en score de stress — per-asset class.

        Sensibilite differenciee par classe : les crypto sont plus sensibles
        au regime risk-off (fuite vers quality), les commodites au regime
        stress (supply chain), les equities au regime crisis.
        """
        composite = shared.get('regime_composite')
        if composite is None:
            label = str(shared.get('regime_label') or '').lower()
            regime_map = {
                'expansion': 20, 'recovery': 35,
                'stress': 65, 'euphoria': 55, 'crisis': 90,
            }
            if label not in regime_map:
                return None
            composite = float(regime_map[label])

        if not cfg:
            return min(100.0, composite)

        # Multiplicateur de sensibilite par classe d'actif
        asset_class = cfg.get('class', '')
        sensitivity = {
            'crypto':           1.25,  # crypto amplifie le regime
            'forex':            0.85,  # forex moins volatile en regime stress
            'commodity_future': 1.10,  # commodites sensibles supply chain
            'equity_index':     1.00,  # reference
            'stock':            1.05,  # stocks individuels un peu plus sensibles
            'etf_sector':       1.00,  # ETF = reference
            'etf_strategic':    1.15,  # ETF strategiques (rare/lithium) = amplifie
        }.get(asset_class, 1.0)

        return min(100.0, composite * sensitivity)

    # Mapping interpreteur → classes d'actifs pour lesquelles il est pertinent.
    # Si une classe n'est pas listee, l'interpreteur est ignore pour cet actif.
    # Cle = nom interpreteur, valeur = set de classes pertinentes.
    _QUANT_RELEVANCE = {
        'carry':       {'forex', 'equity_index', 'stock', 'etf_sector'},
        'cascade':     {'equity_index', 'stock', 'etf_sector', 'etf_strategic', 'crypto'},
        'bonds':       {'equity_index', 'stock', 'etf_sector', 'forex'},
        'bed':         {'equity_index', 'stock', 'etf_sector'},
        'correlations':{'equity_index', 'stock', 'etf_sector', 'commodity_future', 'crypto'},
        'breadth':     {'equity_index', 'stock', 'etf_sector'},
        'refuge':      {'commodity_future', 'crypto', 'forex', 'etf_strategic'},
        'logistics':   {'commodity_future', 'etf_strategic'},
        # Phase B — signaux precedemment non scores
        'concentration':    {'equity_index', 'stock', 'etf_sector', 'commodity_future'},
        'real_cost':        {'equity_index', 'stock', 'etf_sector', 'forex'},
        'sector_rotation':  {'equity_index', 'stock', 'etf_sector'},
    }

    def _score_quant_lab(self, shared: Dict, cfg: dict = None) -> Optional[float]:
        """Composite des interpreteurs Quant-Lab — filtre par classe d'actif.

        Chaque interpreteur n'est pertinent que pour certaines classes :
        - carry trade → forex/equities (pas commodites brutes)
        - breadth → equities (pas crypto/commodites)
        - refuge flow → commodites/crypto/forex (actifs refuges)
        - logistics → commodites/ETF strategiques
        etc.
        """
        asset_class = cfg.get('class', '') if cfg else ''

        all_scores = {
            'carry':       _extract_score(shared['carry'], 'cpi.score'),
            'cascade':     _extract_score(shared['cascade'], 'cci.score'),
            'bonds':       _extract_score(shared['bonds'], 'stress_score.score'),
            'correlations':_extract_score(shared['correlations'], 'regime_score.score'),
            'breadth':     _extract_score(shared['breadth'], 'bsi.score'),
            'refuge':      _extract_score(shared['refuge_flow'], 'rfi.score'),
        }
        # Bond-equity divergence : 'score' deja sur 0-100 (somme des composantes
        # 25+25+20+20+10). L'ancien « * 100 » le faisait saturer a 100.
        all_scores['bed'] = _extract_score(shared['bond_equity_div'], 'score')

        # Logistics stress
        logistics_s = _extract_score(shared.get('logistics') or {}, 'score',
                                      'lsi.score', 'composite')
        all_scores['logistics'] = logistics_s

        # Phase B — concentration marche (HHI S&P/Nasdaq)
        all_scores['concentration'] = _extract_score(
            shared.get('concentration') or {}, 'concentration_score.score')
        # Phase B — concentration supply chain (Flux Strategiques HHI)
        all_scores['supply_hhi'] = _extract_score(
            shared.get('flux_hhi') or {}, 'hhi', 'score')
        # Phase B — indice du cout reel (ICR). Le module publie icr_index (base
        # 100), pas de 'score' : l'ancien chemin ne trouvait jamais rien.
        icr_index = _extract_score(shared.get('real_cost') or {}, 'icr_index')
        all_scores['real_cost'] = (_piecewise(icr_index, _ICR_TENSION_POINTS)
                                   if icr_index is not None else None)
        # Phase B — rotation sectorielle
        all_scores['sector_rotation'] = _extract_score(
            shared.get('sector_rotation') or {}, 'score', 'rotation_score')

        # Filtrer par pertinence pour la classe d'actif
        scores = []
        for name, val in all_scores.items():
            if val is None:
                continue
            val = min(100.0, val)
            relevance = self._QUANT_RELEVANCE.get(name)
            if relevance and asset_class and asset_class not in relevance:
                continue  # interpreteur non pertinent pour cette classe
            scores.append(val)

        if not scores:
            return None
        return sum(scores) / len(scores)

    def _score_fng(self, shared: Dict, raw: Dict = None,
                   cfg: dict = None) -> Optional[float]:
        """Fear & Greed per-asset : crypto FNG, FZ sectoriel, global FNG.

        - Crypto : utilise le Crypto Fear & Greed Index (plus reactif)
        - Commodites/ETF strategiques : FZ sectoriel (dissonance RSS/Social)
        - Equities/Forex : FNG global CNN-style
        """
        asset_class = cfg.get('class', '') if cfg else ''
        raw = raw or {}

        # Crypto : FZ crypto si disponible, sinon FNG global amplifie
        if asset_class == 'crypto':
            fz_sectors = facteur_z.sectors(raw.get('facteur_z'))
            # Secteur 'semi' puis 'energy' (crypto = minage sur GPU)
            for sid in ('semi', 'energy'):
                if sid in fz_sectors:
                    return min(100.0, abs(fz_sectors[sid]['z']) * 25)

        # Commodites/ETF : FZ du secteur pertinent
        if asset_class in ('commodity_future', 'etf_strategic', 'etf_sector'):
            fz_sector_score = self._fz_for_asset(raw, cfg)
            if fz_sector_score is not None:
                return fz_sector_score

        # Global FNG fallback
        fng = shared.get('fng_value')
        if fng is None:
            return None
        distance_from_50 = abs(fng - 50)
        return min(100.0, distance_from_50 * 2)

    def _fz_for_asset(self, raw: Dict, cfg: dict) -> Optional[float]:
        """Extrait le FZ sectoriel pertinent pour un actif via ASSET_CLASS_TO_FZ_SECTORS."""
        from .config import ASSET_CLASS_TO_FZ_SECTORS
        fz_sectors = facteur_z.sectors(raw.get('facteur_z'))
        if not fz_sectors:
            return None

        asset_class = cfg.get('class', '')
        tickers = cfg.get('tickers', [])
        symbol = tickers[0] if tickers else ''
        sectors_map = ASSET_CLASS_TO_FZ_SECTORS.get(asset_class, [])

        # Mapping peut etre un dict avec sous-cles par symbole
        if isinstance(sectors_map, dict):
            sectors = sectors_map.get(symbol, sectors_map.get('_default', []))
        else:
            sectors = sectors_map

        if not sectors:
            return None

        # Moyenne des |z| des secteurs pertinents
        avg_z = facteur_z.mean_abs_z(fz_sectors, sectors)
        if avg_z is None:
            return None
        return min(100.0, avg_z * 20)  # |z|=1σ→20, |z|=3σ→60, |z|=5σ→100

    def _score_media(self, shared: Dict, raw: Dict = None,
                     cfg: dict = None) -> Optional[float]:
        """Sentiment media per-asset : FZ sectoriel + sentiment OMEGA global.

        Le FZ sectoriel donne la dissonance RSS/Social specifique au secteur
        de l'actif. Le sentiment OMEGA global reste en fallback.
        """
        scores = []

        # FZ sectoriel per-asset (prioritaire)
        if raw and cfg:
            fz_asset = self._fz_for_asset(raw, cfg)
            if fz_asset is not None:
                scores.append(fz_asset)

        # Sentiment media global OMEGA (complementaire ou fallback)
        media_s = shared.get('media_sentiment')
        if media_s is not None:
            scores.append(max(0, (1.0 - media_s) * 50))

        # FZ global si pas de sectoriel
        if not scores:
            fz = shared.get('facteur_z')
            if fz is not None:
                scores.append(min(100.0, abs(fz) * 20))

        # Phase B — OSoME propagation : narratif viral amplifie le score media
        osome = shared.get('osome')
        if osome and isinstance(osome, dict):
            avg_speed = osome.get('avg_speed_hours')
            posts_24h = osome.get('posts_24h', 0)
            if avg_speed is not None and posts_24h > 10:
                try:
                    avg_speed = float(avg_speed)
                    if avg_speed < 4.0:
                        # Propagation tres rapide (<4h) = narratif viral
                        # Amplifie la moyenne existante de +10-20 points
                        viral_boost = min(20, (4.0 - avg_speed) * 8)
                        scores.append(min(100.0, 60 + viral_boost))
                except (ValueError, TypeError):
                    pass

        if not scores:
            return None
        return sum(scores) / len(scores)

    # Sensibilite geopolitique par classe d'actif.
    # Les commodites energetiques et les ETF strategiques (terres rares, lithium)
    # sont plus sensibles aux chocs geopolitiques que les equities domestiques.
    _GEO_SENSITIVITY = {
        'commodity_future': 1.30,  # petrole/ble/metaux = tres sensibles
        'commodity':        1.25,  # metaux industriels, agri
        'etf_strategic':    1.25,  # terres rares, uranium = tres sensibles
        'strategic_stock':  1.15,  # NVDA/TSMC = geopolitique tech
        'crypto':           1.15,  # crypto = flight-to/from quality
        'forex':            1.10,  # devises reagissent aux crises
        'forex_index':      1.05,  # DXY
        'equity_index':     1.00,  # reference
        'stock':            1.00,
        'etf_sector':       1.05,  # ETF defense = sensible
    }

    # Classes sensibles a la meteo spatiale (grilles electriques, satellites, GPS)
    _SPACE_WX_SENSITIVE = {
        'commodity_future', 'commodity', 'etf_strategic',
        'strategic_stock', 'etf_sector',
    }

    def _score_geopolitical(self, shared: Dict, raw: Dict = None,
                            asset_id: str = '', cfg: dict = None) -> Optional[float]:
        """Score geopolitique multi-facteurs per-asset.

        5 couches de donnees reelles :
        1. OMEGA risk/resonance (global, pondere par sensibilite classe)
        2. SDR space weather (Kp, Dst, storms → energie/defense/tech)
        3. ACLED conflits + deces 7j (filtre par zones d'expo de l'actif)
        4. Sanctions (pression sur pays d'expo)
        5. RSS sentiment per-asset (articles negatifs recents)
        """
        raw = raw or {}
        asset_class = cfg.get('class', '') if cfg else ''

        # ── Couche 1 : OMEGA risk + resonance (base globale) ────────────
        omega_scores = []
        risk = shared.get('omega_risk')
        if risk is not None:
            omega_scores.append(min(100.0, risk))
        reso = shared.get('omega_resonance')
        if reso is not None:
            omega_scores.append(min(100.0, reso * 100))
        omega_base = (sum(omega_scores) / len(omega_scores)) if omega_scores else None

        # ── Couche 2 : Space Weather (SDR) ──────────────────────────────
        sw_score = self._geo_space_weather(shared, asset_class)

        # ── Couche 3 : Conflits ACLED + deces ───────────────────────────
        conflict_score = self._geo_conflict_intensity(shared, asset_id, cfg)

        # ── Couche 4 : Sanctions ────────────────────────────────────────
        sanctions_score = self._geo_sanctions_pressure(shared, asset_id, cfg)

        # ── Couche 5 : RSS sentiment per-asset ──────────────────────────
        rss_score = self._geo_rss_sentiment(raw, asset_id)

        # ── Couche 6 : Gouvernance / Corruption (Phase B) ──────────────
        corruption_score = self._geo_corruption(shared, asset_id, cfg)

        # ── Couche 7 : Stress societal Maslow + Politico (Phase B) ─────
        societal_score = self._geo_societal_stress(shared, asset_id, cfg)

        # ── OCHA enrichit la couche conflit (Phase B) ──────────────────
        ocha = shared.get('ocha')
        if conflict_score is not None and ocha and isinstance(ocha, dict):
            # Crise humanitaire = amplificateur du score conflit
            people_in_need = ocha.get('people_in_need', 0)
            if isinstance(people_in_need, (int, float)) and people_in_need > 1_000_000:
                # Plus d'1M de personnes en besoin = stress significatif
                conflict_score = min(100.0, conflict_score * 1.15)

        # Sous-sources archivees avec l'observation v2 : le score saute entre quelques niveaux d'un
        # scan a l'autre (ADM 56,6 / 61,5 / 68,3 le 10/10) quand une source manque et que les poids
        # sont renormalises ; l'archive dira laquelle avant tout report de valeur.
        parts = getattr(self, '_geo_parts', None)
        if parts is not None:
            parts[asset_id] = {name: (round(v, 2) if v is not None else None) for name, v in (
                ('omega', omega_base), ('conflict', conflict_score), ('sanctions', sanctions_score),
                ('rss', rss_score), ('space_weather', sw_score), ('corruption', corruption_score),
                ('societal', societal_score))}

        # ── Agregation ponderee (couches renseignees seulement) ─────────
        # OMEGA = signal principal, les autres enrichissent
        weighted = _weighted_mean([
            (omega_base, 0.25),
            (conflict_score, 0.20),
            (sanctions_score, 0.12),
            (rss_score, 0.13),
            (sw_score, 0.08),
            (corruption_score, 0.10),
            (societal_score, 0.12),
        ])
        if weighted is None:
            return None

        # Multiplicateur per-asset class
        sensitivity = self._GEO_SENSITIVITY.get(asset_class, 1.0)

        return min(100.0, weighted * sensitivity)

    def _geo_space_weather(self, shared: Dict, asset_class: str) -> Optional[float]:
        """Score meteo spatiale → impact sur actifs sensibles.

        Kp >= 5 = tempete geomagnetique : risque sur grilles electriques,
        satellites, GPS. Dst < -100 = tempete majeure.
        """
        sw = shared.get('space_weather')
        if not sw or not isinstance(sw, dict):
            return None

        # Le Kp fonde le score : absent (ou non numérique), pas de score (avant : `or 0`, et le Kp publié valait
        # toujours 0 faute de lecture, d'où un score « calme » constant ; audit du 21/12/2026, T2)
        try:
            kp = float(sw.get('kp'))
        except (ValueError, TypeError):
            return None
        if not math.isfinite(kp):
            return None

        # Composantes de tempête : chacune mesurée (ou établie), sinon pas de score. Une valeur absente ne vaut jamais
        # « pas de tempête » (avant : Dst, G et protons absents lus 0 ou faux ; décision de l'auteur du 22/12/2026).
        # - G : l'échelle NOAA publiée ; à défaut, celle que définit le Kp mesuré (G1 à Kp 5 … G5 à Kp 9) ;
        # - Dst et protons GOES (>= 10 MeV) : mesurés, sinon pas de score ;
        # - état ionosphérique : un des états publiés par le SDR, sinon pas de score.
        dst = _finite_or_none(sw.get('dst'))
        if dst is None:
            return None
        scale_g = _finite_or_none(sw.get('scale_G'))
        if scale_g is None:
            scale_g = max(0, min(5, math.floor(kp) - 4))
        scale_g = int(scale_g)
        sep_active = sw.get('goes_sep_active')
        if not isinstance(sep_active, bool):
            return None
        iono = sw.get('ionospheric_state')
        if iono not in _IONO_STATE_BONUS:
            return None

        # Score base : Kp 0-9 → 0-100
        # Kp < 4 = calme (20), Kp 5 = tempete mineure (50), Kp 7+ = majeure (85+)
        if kp < 4:
            kp_score = kp * 5 + 10
        elif kp < 6:
            kp_score = 30 + (kp - 4) * 20
        else:
            kp_score = 70 + (kp - 6) * 10

        # Dst bonus : chaque -50 nT ajoute du stress
        dst_bonus = 0
        if dst < -50:
            dst_bonus = min(30, abs(dst + 50) / 5)

        # Echelle NOAA G : chaque G ajoute un palier
        g_bonus = scale_g * 8

        # SEP active = protons energetiques = risque satellites
        sep_bonus = 15 if sep_active else 0

        # Bonus d'état ionosphérique, sur les états que le SDR publie (`_ionospheric_state`) : normal, disturbed,
        # blackout, unknown. La table lisait un vocabulaire que rien ne publie (quiet, active, minor_storm…) : le bonus
        # valait toujours 0 (audit du 21/12/2026, T2 ; mapping décidé par l'auteur). Correspondance avec l'échelle
        # d'origine : normal = quiet (0) ; disturbed = minor_storm (20 : Kp ou Hp60 >= 5, éruption M, SEP >= 30 %,
        # Dst < -100) ; blackout = severe_storm (50 : R3+, X1+, SEP >= 60 %, Dst < -200). « unknown » ne survient que
        # sans aucune mesure, donc sans Kp : le score est alors déjà absent.
        iono_bonus = _IONO_STATE_BONUS[iono]

        base = kp_score + dst_bonus + g_bonus + sep_bonus + iono_bonus

        # Si classe non sensible, attenue le score (seules les tempetes majeures comptent)
        if asset_class not in self._SPACE_WX_SENSITIVE:
            base = base * 0.4  # crypto/forex/equities = peu impactes sauf tempete extreme

        return min(100.0, max(0.0, base))

    def _geo_conflict_intensity(self, shared: Dict, asset_id: str,
                                cfg: dict = None) -> Optional[float]:
        """Score de conflit base sur ACLED + deces 7j, filtre par zone d'expo."""
        acled = shared.get('acled')
        if not acled or not isinstance(acled, dict):
            return None

        total_events = 0
        total_fatalities = 0
        try:
            total_events = int(acled.get('total_events') or 0)
            total_fatalities = int(acled.get('total_fatalities') or 0)
        except (ValueError, TypeError):
            pass

        # Score global base sur l'intensite des conflits mondiaux
        # 0 events = 10, 100 events = 40, 500+ = 70, 1000+ = 90
        if total_events < 50:
            global_score = 10 + total_events * 0.4
        elif total_events < 500:
            global_score = 30 + (total_events - 50) * 0.08
        else:
            global_score = 66 + min(34, (total_events - 500) * 0.04)

        # Bonus deces : 100 morts = +5, 500 = +15, 1000+ = +25
        fatality_bonus = min(25, total_fatalities / 40)

        # ── Filtrage par zone d'exposition ──────────────────────────────
        exposure_zones = _exposure_zones(asset_id, cfg)
        zone_bonus = 0

        if exposure_zones:
            by_country = acled.get('by_country') or {}
            top_countries = acled.get('top_countries') or []

            # Compter les evenements dans les zones d'exposition de l'actif
            zone_events = 0
            for country_data in top_countries:
                if isinstance(country_data, dict):
                    country = country_data.get('country', '')
                    count = country_data.get('count', 0)
                    # Matching par code ISO ou nom
                    for zone in exposure_zones:
                        if zone in country or country.startswith(zone):
                            zone_events += count
                            break

            # Si pas de match dans top_countries, essayer by_country dict
            if not zone_events and by_country:
                for zone in exposure_zones:
                    for country_name, count in by_country.items():
                        if zone in country_name:
                            try:
                                zone_events += int(count)
                            except (ValueError, TypeError):
                                pass

            # Bonus zone : chaque conflit dans une zone d'expo amplifie le score
            if zone_events > 0:
                zone_bonus = min(25, zone_events * 0.5)

        # ── Deces 7j (sec:death:days7) ──────────────────────────────────
        death_7d = shared.get('death_7d')
        death_bonus = 0
        if death_7d and isinstance(death_7d, dict):
            try:
                total_deaths = int(death_7d.get('total') or death_7d.get('count') or 0)
                if total_deaths > 100:
                    death_bonus = min(15, (total_deaths - 100) / 50)
            except (ValueError, TypeError):
                pass

        return min(100.0, global_score + fatality_bonus + zone_bonus + death_bonus)

    def _geo_sanctions_pressure(self, shared: Dict, asset_id: str,
                                cfg: dict = None) -> Optional[float]:
        """Score de pression sanctions, filtre par zones d'exposition."""
        sanctions = shared.get('sanctions')
        if not sanctions or not isinstance(sanctions, dict):
            return None

        # Nombre total de sanctions actives
        data = sanctions.get('data') or []
        total = len(data) if isinstance(data, list) else 0
        if not total:
            total = sanctions.get('total', 0)

        # Score global : plus il y a de sanctions actives, plus le risque est eleve
        # 0 = 20, 100 = 40, 500 = 60, 1000+ = 75
        if total < 100:
            base = 20 + total * 0.2
        elif total < 500:
            base = 40 + (total - 100) * 0.05
        else:
            base = 60 + min(20, (total - 500) * 0.02)

        # ── Filtrage par zone d'exposition ──────────────────────────────
        exposure_zones = _exposure_zones(asset_id, cfg)
        zone_bonus = 0

        if exposure_zones and isinstance(data, list):
            # Compter les sanctions touchant les pays d'exposition
            zone_hits = 0
            for entry in data[:200]:  # limiter le scan
                if not isinstance(entry, dict):
                    continue
                country = (entry.get('country') or '').upper()
                for zone in exposure_zones:
                    if zone in country:
                        zone_hits += 1
                        break

            # Bonus : chaque sanction sur un pays d'expo = signal fort
            if zone_hits > 0:
                zone_bonus = min(25, zone_hits * 2)

        return min(100.0, base + zone_bonus)

    def _geo_rss_sentiment(self, raw: Dict, asset_id: str) -> Optional[float]:
        """Stress de presse de l'actif (0-100, 50 = son ton habituel), lu sur le ton de presse commun aux deux moteurs
        (_press_tone : ecart a l'actualite, puis a l'histoire propre de l'actif). Une presse qui se degrade par rapport
        a elle-meme monte le stress, une presse qui s'ameliore le baisse, meme si elle reste negative. None : aucun
        article, ou histoire en echauffement. Avant (constat du 31/10/2026), la part brute d'articles negatifs donnait
        environ 62 a un actif ordinaire : la presse geopolitique est negative par nature (49 % d'articles negatifs)."""
        asset_rss = (raw.get('_rss_sentiment') or {}).get(asset_id)
        if not asset_rss or not asset_rss.get('total'):
            return None  # aucun article : couche absente, pas « neutre »
        z = asset_rss.get('tone_z')
        if z is None:
            return None
        total = asset_rss['total']
        # Volume : peu d'articles affaiblissent l'ecart, beaucoup le renforcent (1-3 : 0,6 ; 5-10 : 1 ; 20+ : 1,2)
        if total <= 3:
            vol_mult = 0.6
        elif total <= 10:
            vol_mult = 1.0
        else:
            vol_mult = min(1.3, 1.0 + (total - 10) * 0.02)
        return min(100.0, max(0.0, 50.0 - PRESS_TONE_POINTS_PER_Z * float(z) * vol_mult))

    # ── Phase B — Couche 6 : Gouvernance / Corruption ──────────────────

    def _geo_corruption(self, shared: Dict, asset_id: str,
                        cfg: dict = None) -> Optional[float]:
        """Risque de corruption des pays d'exposition (0-100), celui de l'Investo-Meter (S3c, investo_corruption)."""
        by_country = shared.get('corruption')
        if not isinstance(by_country, dict) or not by_country:
            return None
        values = [by_country[z] for z in _exposure_zones(asset_id, cfg) or [] if by_country.get(z) is not None]
        if not values:
            return None
        return min(100.0, sum(values) / len(values))

    # ── Phase B — Couche 7 : Stress societal (Maslow + Politico) ───────

    def _geo_societal_stress(self, shared: Dict, asset_id: str,
                             cfg: dict = None) -> Optional[float]:
        """Score de stress societal combine Maslow + Politico-Meter.

        Maslow gap eleve = besoins insatisfaits = instabilite.
        Politico net opinion negatif = mecontentement politique = risque.
        Les deux couches ne comptent que pour les pays d'exposition de l'actif.
        """
        exposure_zones = _exposure_zones(asset_id, cfg)

        # ── Maslow : gap score par pays ────────────────────────────────
        maslow_scores = []
        for key in ('maslow_fr', 'maslow_us'):
            data = shared.get(key)
            if not data or not isinstance(data, dict):
                continue
            # Determiner le pays de cette pyramide
            country = 'FR' if 'fr' in key else 'US'
            if exposure_zones and country not in exposure_zones:
                continue
            # Extraire le gap : ecart entre besoins et satisfaction
            gap = data.get('gap_score') or data.get('overall_gap') or data.get('gap')
            if gap is not None:
                try:
                    # gap 0-100 : 0 = tout va bien, 100 = crise
                    maslow_scores.append(float(gap))
                except (ValueError, TypeError):
                    pass
            else:
                # Fallback : niveaux individuels de la pyramide
                levels = data.get('levels') or data.get('pyramid') or {}
                if isinstance(levels, dict):
                    vals = []
                    for lv in levels.values():
                        if isinstance(lv, dict) and lv.get('score') is not None:
                            try:
                                vals.append(100.0 - float(lv['score']))  # inversion
                            except (ValueError, TypeError):
                                pass
                    if vals:
                        maslow_scores.append(sum(vals) / len(vals))
        maslow_score = sum(maslow_scores) / len(maslow_scores) if maslow_scores else None

        # ── Politico-Meter : opinion nette par pays ────────────────────
        # politico:net_opinion:latest = {'countries': {code: positif% - negatif%}}.
        # L'ancien chemin ('net_opinion' a la racine) n'existait pas : la couche
        # valait toujours 50.
        politico_score = None
        politico = shared.get('politico_net')
        if politico and isinstance(politico, dict) and exposure_zones:
            by_country = politico.get('countries') or {}
            nets = []
            for zone in exposure_zones:
                val = by_country.get(zone) if isinstance(by_country, dict) else None
                if val is None:
                    continue
                try:
                    nets.append(float(val))
                except (ValueError, TypeError):
                    continue
            if nets:
                net = max(-100.0, min(100.0, sum(nets) / len(nets)))
                # -100 (tout negatif) → 80, 0 → 50, +100 → 20
                politico_score = 50.0 - net * 0.30

        # Combine : 60% Maslow (structurel), 40% Politico (cyclique)
        combined = _weighted_mean([(maslow_score, 0.6), (politico_score, 0.4)])
        return min(100.0, combined) if combined is not None else None

    @staticmethod
    def _query_articles(sql: str, params: tuple) -> list:
        """Execute une requete sur la base articles, avec ou sans contexte Flask.

        Le scan periodique tourne dans Celery sans contexte d'application :
        l'ancien appel a current_app echouait en silence et le sentiment RSS
        restait vide a chaque scan. On passe par DATABASE_URL comme
        tradebot_tasks._persist_scan_audit.
        """
        try:
            from flask import current_app, has_app_context
            if has_app_context():
                db = current_app.config.get('db_manager')
                if db is not None and getattr(db, 'db_path', None) is None:
                    return [tuple(r.values()) if isinstance(r, dict) else tuple(r)
                            for r in (db.execute_query(sql, params) or [])]
        except Exception:
            pass
        import os
        if not os.environ.get('DATABASE_URL', ''):
            return []
        from .pg import cursor
        with cursor(dict_rows=False, statement_timeout_ms=SCAN_QUERY_TIMEOUT_MS) as cur:   # delais bornes (A05)
            cur.execute(sql, params)
            return cur.fetchall()

    @staticmethod
    def _country_press(tracked: dict, rc) -> tuple:
        """Lecture de la presse des pays d'exposition (Flask/lib/country_press.py) et flambees par actif. Une lecture
        absente le dit (status, raison) ; aucun actif n'est alors accelere."""
        from Flask.lib import country_press
        exposure = {aid: _exposure_zones(aid, cfg) for aid, cfg in tracked.items()}
        try:
            read = country_press.reading(rc, {cc for zones in exposure.values() for cc in zones or []})
        except Exception as e:
            read = {'status': 'absent', 'reason': str(e), 'countries': {}}
        if read.get('status') != 'measured':
            logger.info("[TRADEBOT] Presse des pays absente : %s", read.get('reason'))
        surges = {aid: country_press.surges_for(read, zones) for aid, zones in exposure.items()}
        return read, {aid: s for aid, s in surges.items() if s}

    def _press_baseline(self, cutoff: str) -> Optional[float]:
        """Sentiment moyen de tous les articles analyses depuis `cutoff`, ou None (aucun score, base illisible). Seuls les
        articles analyses par le modele de reference comptent (regle du 9 octobre, weak_signals.media_store) : un article
        en attente porte un sentiment neutre par defaut, qui n'est pas une mesure."""
        try:
            from Flask.modules.weak_signals.media_store import MODEL
            rows = self._query_articles(
                "SELECT AVG(sentiment_score), COUNT(sentiment_score) FROM articles WHERE pub_date >= %s "
                "AND analysis_model = %s", (cutoff, MODEL))
        except Exception as e:
            logger.warning("[TRADEBOT] Ton de reference de la presse illisible : %s", e)
            return None
        try:
            avg, n = rows[0][0], int(rows[0][1] or 0)
            return round(float(avg), 4) if avg is not None and n else None
        except (IndexError, TypeError, ValueError):
            return None

    def _press_tone(self, rss: dict, rc, persist: bool) -> None:
        """B : ecart du ton d'un actif (deja corrige du ton de l'actualite, A) a sa propre histoire, en ecarts-types
        (moyenne exponentielle, demi-vie TRIGGER_CONFIG, echauffement de warmup_scans scans). Ce qui compte est
        l'evolution du narratif de l'actif, pas son sens absolu (decision de l'auteur du 31/10/2026). Ecrit tone_z
        (None en echauffement) et tone_n dans chaque entree ; seul le scan periodique met l'histoire a jour."""
        raw = {}
        if rc is not None:
            try:
                raw = rc.hgetall(PRESS_TONE_KEY) or {}
            except Exception:
                raw = {}
        book = {}
        for k, v in raw.items():
            parsed = _safe_json(v)
            if isinstance(parsed, dict):
                book[k.decode() if isinstance(k, bytes) else k] = parsed
        updated = {}
        for asset_id, entry in (rss or {}).items():
            rel = entry.get('relative_sentiment')
            if rel is None or entry.get('total', 0) < PRESS_TONE_MIN_ARTICLES:
                entry['tone_z'], entry['tone_n'] = None, (book.get(asset_id) or {}).get('n', 0)
                continue
            st = book.get(asset_id)
            z = None
            if st and st.get('n', 0) >= TRIGGER_CONFIG['warmup_scans']:
                z = round((rel - st['mean']) / _ewma_sigma(st, floor=PRESS_TONE_SIGMA_FLOOR), 3)
            updated[asset_id] = _ewma_update(st, rel)
            entry['tone_z'], entry['tone_n'] = z, (st or {}).get('n', 0)
        if persist and updated and rc is not None:
            try:
                pipe = rc.pipeline()
                for asset_id, st in updated.items():
                    pipe.hset(PRESS_TONE_KEY, asset_id, json.dumps(st))
                pipe.expire(PRESS_TONE_KEY, PRESS_TONE_TTL)
                pipe.execute()
            except Exception as e:
                logger.debug("[TRADEBOT] ton de presse : %s", e)

    def _batch_rss_sentiment(self, tracked: dict, rc=None) -> dict:
        """Sentiment des articles RSS des 3 derniers jours, par actif.

        Retourne {asset_id: {total, negative, positive, neutral, avg_sentiment}}.
        Une seule requete PG, prefiltree par expression reguliere sur des mots
        entiers ; l'attribution a chaque actif se fait ensuite mot a mot
        (utils.keyword_matcher), plus par simple inclusion de texte.

        Actifs sans mots-cles cures (tickers du registre : audit du 10/10/2026, aucun
        n'avait de presse) : termes et pertinence du moteur de presse unique de
        l'Investo-Meter (nom de l'entreprise, marque, symbole en majuscules).
        """
        result = {}
        matchers = {}
        all_keywords = set()
        press_terms = {}
        for asset_id, cfg in tracked.items():
            # ASSET_RSS_KEYWORDS est cle par asset ID ('BTC','WTI'), le registre par ticker
            keywords = ASSET_RSS_KEYWORDS.get(resolve_asset_id(asset_id), [])
            if keywords:
                matchers[asset_id] = keyword_matcher(keywords)
                all_keywords.update(keywords)
                continue
            # Les trois termes les plus specifiques (nom, marque, symbole) : le filtre SQL reste borne, le scan d'affichage
            # du tableau de bord passant aussi par ici
            terms = _press_terms(asset_id, (cfg or {}).get('label'), rc)[:3]
            if terms:
                press_terms[asset_id] = terms
        if not matchers and not press_terms:
            return result
        try:
            from Flask.modules.investo_meter import press
        except Exception:
            press, press_terms = None, {}

        try:
            from datetime import timedelta
            import re
            cutoff = (datetime.utcnow() - timedelta(days=3)).strftime('%Y-%m-%d')
            # \m / \M : debut et fin de mot dans les expressions regulieres PostgreSQL
            parts = []
            if all_keywords:
                alternation = '|'.join(re.escape(k) for k in sorted(all_keywords, key=len, reverse=True))
                parts.append(r'\m(' + alternation + r')\M')
            parts += ['(' + t['pg'] + ')' for terms in press_terms.values() for t in terms]
            if not parts:                 # filtre vide : il prendrait tous les articles
                return result
            pattern = '|'.join(parts)
            rows = self._query_articles("""
                SELECT title, content, sentiment_score, sentiment_type, analysis_model
                FROM articles
                WHERE pub_date >= %s
                  AND (title ~* %s OR content ~* %s)
                ORDER BY pub_date DESC
                LIMIT 2000
            """, (cutoff, pattern, pattern))
            if not rows:
                return result

            from Flask.modules.weak_signals.media_store import MODEL
            # A : ton de l'actualite ordinaire sur la meme fenetre (tous les articles), retire du ton de chaque actif
            # (decision de l'auteur du 31/10/2026 : la presse geopolitique est negative par nature)
            baseline = self._press_baseline(cutoff)

            asset_articles = {aid: [] for aid in list(matchers) + list(press_terms)}
            for row in rows:
                text = f"{row[0] or ''} {row[1] or ''}"
                # Ton : articles analyses seulement (un article en attente porte un neutre par defaut) ; volume : tous
                analysed = len(row) > 4 and row[4] == MODEL
                article = {'score': row[2] if analysed else None,
                           'type': (row[3] or '').lower() if analysed else 'unanalysed'}
                for aid, matches in matchers.items():
                    if matches(text):
                        asset_articles[aid].append(article)
                for aid, terms in press_terms.items():
                    if press.score_article(row[0], row[1], terms)[0] >= press.SCORE_THRESHOLD:
                        asset_articles[aid].append(article)

            for asset_id, articles in asset_articles.items():
                if not articles:
                    continue
                total = len(articles)
                negative = sum(1 for a in articles if a['type'] == 'negative')
                positive = sum(1 for a in articles if a['type'] == 'positive')
                scores = []
                for a in articles:
                    try:
                        if a['score'] is not None:
                            scores.append(float(a['score']))
                    except (ValueError, TypeError):
                        pass
                avg = round(sum(scores) / len(scores), 3) if scores else None       # aucun score : absent, pas 0
                result[asset_id] = {
                    'total': total,
                    'negative': negative,
                    'positive': positive,
                    'neutral': sum(1 for a in articles if a['type'].startswith('neutral')),
                    'unanalysed': sum(1 for a in articles if a['type'] == 'unanalysed'),
                    'avg_sentiment': avg,
                    'baseline_sentiment': baseline,
                    'relative_sentiment': (round(avg - baseline, 4)
                                           if avg is not None and baseline is not None else None),
                }
        except Exception as e:
            logger.warning("[TRADEBOT] Sentiment RSS indisponible: %s", e)

        return result

    # ── Analyse temporelle (Sequence 3) ─────────────────────────────────

    def _read_history_keys(self, rc) -> Dict:
        """Lit toutes les cles *:history depuis Redis."""
        history = {}
        for name, key in REDIS_HISTORY_KEYS.items():
            if name == 'scan_history':
                # scan_history est une liste Redis (LPUSH/LRANGE), pas un GET
                try:
                    raw_list = rc.lrange(key, 0, 287)  # 288 scans = 6 jours
                    if raw_list:
                        entries = []
                        for item in raw_list:
                            parsed = _safe_json(item)
                            if parsed:
                                entries.append(parsed)
                        history[name] = entries
                except Exception as e:
                    logger.debug("History lrange %s failed: %s", key, e)
                continue
            try:
                val = rc.get(key)
                parsed = _safe_json(val)
                if parsed and isinstance(parsed, list):
                    history[name] = parsed
                elif parsed and isinstance(parsed, dict):
                    # Certaines cles stockent {entries: [...]}
                    entries = parsed.get('entries', parsed.get('history', []))
                    if isinstance(entries, list):
                        history[name] = entries
            except Exception as e:
                logger.debug("History read %s failed: %s", key, e)
        return history

    def _compute_temporal_dynamics(self, history_data: Dict) -> Dict:
        """
        Calcule la dynamique temporelle de chaque indicateur :
        - slope_short : pente sur les N derniers jours (tendance recente)
        - slope_long : pente sur les M derniers jours (tendance de fond)
        - acceleration : slope_short - slope_long (delta du delta)
        - at_high / at_low : l'indicateur est-il a un extremum N-jours ?
        - trend : 'accelerating', 'decelerating', 'stable', 'reversing'

        Format des entries attendu : [{date, score, ...}, ...]
        """
        cfg = ACCELERATION_CONFIG
        min_pts = cfg['min_history_points']
        short_w = cfg['short_window']
        long_w = cfg['long_window']
        accel_threshold = cfg['acceleration_threshold']

        result = {}
        acceleration_flags = []

        for name, entries in history_data.items():
            if name == 'scan_history':
                continue  # Traite separement
            if not entries or len(entries) < min_pts:
                continue

            # Extraire les scores (derniers en premier si tries par date desc)
            # Mapping des champs alternatifs par indicateur
            SCORE_FIELDS = {
                'regime_history': 'composite_score',
                'facteur_z_history': 'avg_z',
            }
            score_field = SCORE_FIELDS.get(name, 'score')
            scores = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                s = e.get(score_field) or e.get('score')
                if s is not None:
                    try:
                        scores.append(float(s))
                    except (ValueError, TypeError):
                        continue

            if len(scores) < min_pts:
                continue

            # S'assurer que les scores sont en ordre chronologique (ancien → recent)
            # Les history writes font append() donc c'est deja chronologique
            current = scores[-1]
            n = len(scores)

            # Pente courte (derniers short_w points)
            short_slice = scores[-min(short_w, n):]
            slope_short = (short_slice[-1] - short_slice[0]) / max(1, len(short_slice) - 1)

            # Pente longue (derniers long_w points)
            long_slice = scores[-min(long_w, n):]
            slope_long = (long_slice[-1] - long_slice[0]) / max(1, len(long_slice) - 1)

            # Acceleration = delta du delta
            acceleration = slope_short - slope_long

            # Extremums
            at_high = current >= max(scores[-min(long_w, n):])
            at_low = current <= min(scores[-min(long_w, n):])

            # Trend classification
            if abs(acceleration) < accel_threshold * 0.3:
                trend = 'stable'
            elif acceleration > accel_threshold:
                trend = 'accelerating'
            elif acceleration < -accel_threshold:
                trend = 'decelerating'
            elif slope_short * slope_long < 0:
                trend = 'reversing'
            else:
                trend = 'stable'

            indicator_result = {
                'current': round(current, 2),
                'slope_short': round(slope_short, 3),
                'slope_long': round(slope_long, 3),
                'acceleration': round(acceleration, 3),
                'at_high': at_high,
                'at_low': at_low,
                'trend': trend,
                'data_points': n,
            }
            result[name] = indicator_result

            # Collecter les drapeaux d'acceleration pour synthese
            if trend == 'accelerating':
                acceleration_flags.append({
                    'indicator': name,
                    'acceleration': round(acceleration, 3),
                    'direction': 'worsening' if slope_short > 0 else 'improving',
                })

        # Synthese globale
        n_accel = len(acceleration_flags)
        n_indicators = len(result)

        return {
            'indicators': result,
            'acceleration_flags': acceleration_flags,
            'summary': {
                'indicators_tracked': n_indicators,
                'accelerating_count': n_accel,
                'urgency': (
                    'high' if n_accel >= 3
                    else 'moderate' if n_accel >= 1
                    else 'low'
                ),
            },
        }

    def _compute_cross_asset_coherence(self, assets_result: Dict) -> Dict:
        """
        Detecte si les deltas de tension sont coherents entre actifs.
        Si >60% des actifs bougent dans le meme sens = stress systemique.

        Boyer mecanisme C (resonance inter-marches) :
        quand tous les actifs bougent ensemble, c'est de la contagion.
        """
        threshold = ACCELERATION_CONFIG['cross_asset_coherence_pct']

        deltas = []
        for aid, data in assets_result.items():
            d = data.get('delta', 0)
            if abs(d) > 1.0:  # Ignorer les micro-mouvements
                deltas.append(d)

        if len(deltas) < 5:
            return {
                'coherent': False,
                'reason': 'insufficient_deltas',
                'moving_assets': len(deltas),
            }

        positive = sum(1 for d in deltas if d > 0)
        negative = sum(1 for d in deltas if d < 0)
        total = len(deltas)

        dominant_direction = 'up' if positive >= negative else 'down'
        dominant_count = max(positive, negative)
        coherence_ratio = dominant_count / total

        is_coherent = coherence_ratio >= threshold

        return {
            'coherent': is_coherent,
            'direction': dominant_direction if is_coherent else 'mixed',
            'ratio': round(coherence_ratio, 3),
            'positive_deltas': positive,
            'negative_deltas': negative,
            'total_moving': total,
            'interpretation': (
                f"CONTAGION DETECTEE — {dominant_count}/{total} actifs bougent "
                f"{'a la hausse' if dominant_direction == 'up' else 'a la baisse'} "
                f"(Boyer mecanisme C : resonance inter-marches)"
                if is_coherent
                else f"Mouvements heterogenes ({positive} hausse, {negative} baisse)"
            ),
        }
