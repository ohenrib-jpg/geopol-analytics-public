"""
Trade-Bot — lecture des donnees du moteur v2 a chaque scan.

Rassemble, a partir de ce que le scan a deja lu (raw_data, shared) et de
quelques cles Redis (Oracle, theorie des jeux, taux reels), les entrees de
engine_v2.compute_contributions, puis evalue la conviction de chaque actif.

Les signaux strategiques sont lus en ECART a leur moyenne propre (z) : un
regime de stress installe depuis des semaines est deja dans les prix ; c'est
son evolution qui porte une information directionnelle. Les signaux
structurels (taux reels, cout reel, logistique, concentration) sont lus en
niveau, sur l'echelle du module qui les produit.

Seul le scan periodique (persist=True) met a jour les moyennes, comme pour la
tension (voir SignalAggregator.scan).
"""

import json
import logging
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from . import engine_v2
from .config import TRIGGER_CONFIG
from .utils import safe_json, safe_float

logger = logging.getLogger(__name__)

V2_STATS_KEY = 'tradebot:v2:stats'
V2_EVAL_KEY = 'tradebot:v2:eval:{}'
V2_CONVICTIONS_KEY = 'tradebot:v2:convictions'
V2_EVAL_TTL = 3 * 3600
V2_STATS_TTL = 14 * 86400

# Dernier cours connu par actif (prix, variation du jour, heure UTC). Audit du 10/10/2026 : la variation du jour manquait
# dans 15 % des evaluations (cache de cours expire entre deux rafraichissements) ; la couche tactique disparaissait, les
# autres couches etaient renormalisees et la conviction sautait (deux sauts >= 0,15 sur trois). Reporter le dernier cours
# connu de moins de 2 h divise ces sauts par plus de deux (10,2 % -> 4,5 % des pas, rejeu des 381 scans archives).
QUOTE_MEMORY_KEY = 'tradebot:v2:last_quote'
QUOTE_CARRY_MAX_S = 2 * 3600
QUOTE_MEMORY_TTL = 86400

# v2.2 : conviction lissee de chaque actif ({'value', 'raw', 'at'}, rhythm.smooth) et dernier examen par le moteur
# ({'at', 'action', 'conv'}, ecrit par tradebot_v2_tasks.decide_and_record) pour choisir les candidats de chaque scan
SMOOTH_KEY = 'tradebot:v2:smooth'
SMOOTH_TTL = 30 * 86400
LAST_REVIEW_KEY = 'tradebot:v2:last_review'
LAST_REVIEW_TTL = 60 * 86400
# Appreciations OMEGA plus anciennes : perimees (omega:directions vit 40 min, publiee apres chaque graphe)
OMEGA_MAX_AGE_S = 2400

_SCENARIO_KEYS = {sid: f'game_theory:{sid}:latest' for sid in engine_v2.SCENARIO_ASSET_DIRECTION}

# Plancher de l'ecart-type par echelle de signal : 1,5 point sur les indices 0-100
# (comme la tension), 0,03 sur les probabilites et croyances (0-1)
_UNIT_SCALE_SIGNALS = ('oracle', 'gt:')


def _sigma_floor(name: str) -> float:
    return 0.03 if name.startswith(_UNIT_SCALE_SIGNALS) else TRIGGER_CONFIG['sigma_floor']


def _score(data, *paths):
    from .signal_aggregator import _extract_score
    return _extract_score(data if isinstance(data, dict) else None, *paths)


RELATIONS_SUMMARY_KEY = 'relations:summary:latest'      # ecrit par Flask.modules.relations.shift_runner
FREIGHT_KEY = 'logistics:freight_tension:latest'           # ecrit par compute_freight_tension (S3b-bis)


def freight_reading(rc) -> Optional[dict]:
    """Indice maison de tension du fret conteneurs et ses canaux (armateurs dans l'indice ; assureurs maritimes et
    distributeurs de carburant en observation), en OBSERVATION SEULE : archive avec les lectures du scan pour que la
    boucle de validation juge le sens et l'avance de chaque canal avant qu'une conviction ne le lise. None si la cle est
    absente ou perimee (plus de 6 h)."""
    from .cache_contract import read_contracted
    try:
        env = read_contracted(rc, FREIGHT_KEY)
    except Exception:
        return None
    value = env.value
    if not env.present or env.stale or not isinstance(value, dict):
        return None
    comps = value.get('components') or {}
    obs = value.get('observation') or {}
    return {
        'z': value.get('z'), 'level': value.get('level'), 'coverage': value.get('coverage'),
        'age_s': round(env.age_s) if env.age_s is not None else None, 'version': value.get('version'),
        'components': {k: (c or {}).get('z') for k, c in comps.items()},
        'cape_share': (comps.get('reroute') or {}).get('share'),
        'container_lines_pct': (comps.get('market') or {}).get('relative_return_pct'),
        'insurers': {k: (obs.get('marine_insurers') or {}).get(k) for k in ('z', 'relative_return_pct')},
        'fuel_distributors': {k: (obs.get('fuel_distributors') or {}).get(k) for k in ('z', 'relative_return_pct')},
        'zones': {z: {'sdr_days': (h or {}).get('sdr_days'), 'port_z': (h or {}).get('port_z'),
                      'hint': bool((h or {}).get('disruption_hint'))} for z, h in (value.get('zones') or {}).items()},
    }


def relations_reading(rc) -> Optional[dict]:
    """Synthese des relations entre Etats, en OBSERVATION SEULE : archivee avec les lectures brutes du scan pour que la
    boucle de validation juge plus tard si elle aurait servi ; aucune conviction ne la lit. None si la cle est absente,
    perimee (plus de 3 h) ou de schema inattendu : jamais une valeur neutre inventee."""
    from .cache_contract import read_contracted
    try:
        env = read_contracted(rc, RELATIONS_SUMMARY_KEY)
    except Exception:
        return None
    value = env.value
    if not env.present or env.stale or not env.schema_ok or not isinstance(value, dict):
        return None
    countries = value.get('countries') or {}
    pressured = sorted(((iso, c) for iso, c in countries.items() if isinstance(c, dict)),
                       key=lambda kv: (-(kv[1].get('against_7d') or 0), -(kv[1].get('against_30d') or 0), kv[0]))[:5]
    gdelt = value.get('gdelt') if isinstance(value.get('gdelt'), dict) else {}
    return {
        'as_of': value.get('as_of'),
        'age_s': round(env.age_s) if env.age_s is not None else None,
        'gdelt_ok': bool(gdelt.get('ok')),
        'shifts_available': bool(value.get('shifts_available')),
        'candidates': value.get('candidates'),
        'pairs_in_shift': len(value.get('hot_pairs') or []),
        'hot_pairs': [{'pair': h.get('pair'), 'metric': h.get('metric'), 'stance': h.get('stance'),
                       'severity': h.get('severity')} for h in (value.get('hot_pairs') or [])[:5] if isinstance(h, dict)],
        'most_pressured': [{'country': iso, 'against_7d': c.get('against_7d'), 'against_30d': c.get('against_30d')}
                           for iso, c in pressured if (c.get('against_30d') or 0) > 0],
    }


def global_readings(rc, shared: dict) -> dict:
    """Niveaux bruts des signaux communs a tous les actifs."""
    from .signal_aggregator import _ICR_TENSION_POINTS, _piecewise

    readings = {
        # Stress de marche (Quant-Lab), lus en ecart a leur moyenne
        'regime': shared.get('regime_composite'),
        'refuge': _score(shared.get('refuge_flow'), 'rfi.score'),
        'carry': _score(shared.get('carry'), 'cpi.score'),
        'cascade': _score(shared.get('cascade'), 'cci.score'),
        'bonds': _score(shared.get('bonds'), 'stress_score.score'),
        'bed': _score(shared.get('bond_equity_div'), 'score'),
        'breadth': _score(shared.get('breadth'), 'bsi.score'),
        'concentration': _score(shared.get('concentration'), 'concentration_score.score'),
    }
    oracle = safe_json(rc.get('oracle:adjusted')) or safe_json(rc.get('oracle:latest'))
    if isinstance(oracle, dict):
        bel_t = safe_float(oracle.get('ds_bel_tension'))
        bel_s = safe_float(oracle.get('ds_bel_stable'))
        if bel_t is not None and bel_s is not None:
            readings['oracle'] = bel_t - bel_s          # croyance nette en la tension
        readings['oracle_bel_tension'], readings['oracle_bel_stable'] = bel_t, bel_s
    # Facteur de précision de l'Oracle, commun aux deux moteurs (None sans précision de la méthode en cours)
    from .oracle_precision import read_factor
    readings['oracle_precision_factor'] = read_factor(rc)
    scenarios = {}
    try:
        raws = rc.mget(list(_SCENARIO_KEYS.values()))
    except Exception:
        raws = [None] * len(_SCENARIO_KEYS)
    for sid, raw in zip(_SCENARIO_KEYS, raws):
        gt = safe_json(raw)
        if not isinstance(gt, dict):
            continue
        bel = safe_float(gt.get('escalation_belief'))
        pl = safe_float(gt.get('escalation_plausibility'))
        if bel is None or pl is None:
            continue
        # Probabilite pignistique d'escalade : milieu de l'intervalle [Bel, Pl]
        # S3b : couverture des preuves du scenario (part des sources observees) ; None pour un resume anterieur
        scenarios[sid] = {'p': (bel + pl) / 2.0, 'belief': bel, 'plausibility': pl,
                          'ignorance': safe_float(gt.get('ds_ignorance'), 0.0),
                          'coverage': safe_float(gt.get('data_coverage')),
                          'missing': [m for m in (gt.get('missing_sources') or []) if isinstance(m, str)][:10]}
    readings['scenarios'] = scenarios

    # Structurel : niveaux
    icr = _score(shared.get('real_cost'), 'icr_index')
    readings['icr_index'] = icr
    readings['icr_tension'] = _piecewise(icr, _ICR_TENSION_POINTS) if icr is not None else None
    readings['lsi_score'] = _score(shared.get('logistics'), 'score')
    readings['supply_hhi'] = _score(shared.get('flux_hhi'), 'hhi', 'score')
    rr = safe_json(rc.get('flux:macro:fred:real_rates'))
    real = None
    if isinstance(rr, dict) and rr.get('success'):
        s = (rr.get('data') or {}).get('DFII10')
        if isinstance(s, dict):
            real = safe_float(s.get('latest_value', s.get('value')))
    readings['real_rate_10y'] = real
    # S3c : les deux entrees d'OMEGA du score geopolitique, archivees separement (son basculement de niveau est sa
    # lecture des inerties de ses chaines causales : a etudier, pas a lisser), et l'age des entrees reportees
    readings['omega_risk'] = shared.get('omega_risk')
    readings['omega_resonance'] = shared.get('omega_resonance')
    readings['geo_carried'] = shared.get('_geo_carried') or {}
    readings['investo_withheld'] = shared.get('_investo_withheld') or []       # I-1 : lectures périmées retirées
    # Observation seule (aucune conviction ne lit cette cle) : voir relations_reading
    readings['relations'] = relations_reading(rc)
    # S3b-bis : tension du fret et ses canaux (armateurs, assureurs, distributeurs de carburant), observation seule
    readings['freight'] = freight_reading(rc)
    # Appreciations du moteur d'intelligence : entree de la conviction depuis la v2.2, et archivees pour le bulletin
    readings['omega_directions'] = omega_directions_reading(rc)
    # A06 : signal COMTRADE du dossier LLM (v1 et arbitrage v2), archive pour couper la periode fantome a sa mise
    # en marche ; observation seule, aucune conviction ne le lit
    readings['comtrade_signal'] = comtrade_signal_reading(rc)
    return readings


def comtrade_signal_reading(rc) -> dict:
    """Croissance des importations de l'UE que lit le signal « volumes COMTRADE » du dossier super-cycle, avec la
    date de mise en marche du signal ({'since', 'materials': {matiere: {growth_pct, basis, year}}})."""
    from Flask.modules.economic.import_growth import GROWTH_KEY, MATERIALS, SIGNAL_SINCE
    out = {'since': SIGNAL_SINCE, 'materials': {}}
    if not rc:
        return out
    try:
        raws = rc.mget([GROWTH_KEY.format(material=m) for m in MATERIALS])
    except Exception as e:
        logger.debug("[TRADEBOT-V2] Lecture croissance COMTRADE: %s", e)
        return out
    for material, raw in zip(MATERIALS, raws or []):
        try:
            g = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            g = None
        if isinstance(g, dict) and g.get('success'):
            out['materials'][material] = {'growth_pct': g.get('yoy_growth_pct'), 'basis': g.get('basis'),
                                          'year': g.get('year')}
    return out


# Nature de la source principale d'une appreciation OMEGA (debut du libelle de son chemin le plus fort,
# omega_directions.compute_directions) : le bulletin d'OMEGA note les appreciations par nature de source.
OMEGA_KINDS = (('Cours', 'cours'), ('Pays', 'pays'), ('Approvisionnement', 'approvisionnement'),
               ('Producteur alternatif', 'substitution'), ('Secteur', 'secteur'), ('Orientation du march', 'orientation'),
               ('Cascade des m', 'cascade'), ('Choc de taux', 'taux'))


def omega_kind(explanation) -> Optional[str]:
    if not isinstance(explanation, list) or not explanation or not isinstance(explanation[0], dict):
        return None
    path = str(explanation[0].get('path') or '')
    return next((kind for prefix, kind in OMEGA_KINDS if path.startswith(prefix)), 'autre')


def _compact(e: dict) -> list:
    out = [e.get('direction'), e.get('score'), e.get('coherence'), e.get('layer'), omega_kind(e.get('explanation'))]
    # Ignorance d'OMEGA (part de son exposition sans sens, addendum 75), lue par la taille (addendum 100) : seulement si
    # la publication la porte (None : aucune exposition) ; une publication antérieure garde la forme à cinq éléments
    if 'ignorance' in e:
        out.append(e.get('ignorance'))
    return out


def omega_directions_reading(rc) -> Optional[dict]:
    """Directions OMEGA (Flask/lib/omega_directions.py). Forme compacte, archivee a chaque scan :
    {computed_at, orientation, assets: {actif: [sens, force, coherence, couche, nature de la source principale]},
    assets_full: {...}}.

    v2.3 (decision A1 du 21/10/2026) : 'assets', lu par le moteur, ne garde que la direction « intelligence » d'OMEGA
    (chaines causales, evenements, filieres), sans l'orientation de marche, le choc de taux ni la cascade des metaux,
    que les tables lisent deja (regime de risque). 'assets_full' garde la direction complete, notee a part par le
    bulletin. Une publication anterieure sans partie « intelligence » donne la direction complete aux deux."""
    data = safe_json(rc.get('omega:directions'))
    if not isinstance(data, dict) or not isinstance(data.get('assets'), dict):
        return None
    orientation = data.get('orientation')
    entries = {a: e for a, e in data['assets'].items() if isinstance(e, dict)}
    return {
        'computed_at': data.get('computed_at'),
        'orientation': orientation.get('value') if isinstance(orientation, dict) else orientation,
        # Alertes qui forment l'orientation (audit du 21/10/2026 : la valeur seule ne disait pas laquelle l'avait tenue
        # a +0,8 pendant une semaine)
        'orientation_components': (orientation.get('components') or {}) if isinstance(orientation, dict) else {},
        'assets': {a: _compact(e['intelligence'] if isinstance(e.get('intelligence'), dict) else e)
                   for a, e in entries.items()},
        'assets_full': {a: _compact(e) for a, e in entries.items()},
        # Explications archivées (décision de l'auteur du 15/11/2026, addendum 110) : sans elles, la part d'une source
        # dans une direction passée ne se relisait pas (histoires « Global »), ni le chemin qui s'est trompé. Aucun
        # moteur ne lit cette clé.
        'explanations': {a: _explained(e) for a, e in entries.items()},
    }


def _paths(e: dict) -> list:
    """[[contribution, chemin], ...] : les trois premières contributions publiées, telles quelles."""
    return [[item.get('contribution'), item.get('path')] for item in (e.get('explanation') or [])
            if isinstance(item, dict)]


def _explained(e: dict) -> dict:
    """Explication d'un actif : chemins de la direction « intelligence » (lue par le moteur), composantes et moteur
    dominant (O3) ; ceux de la direction complète seulement s'ils diffèrent."""
    intel = e['intelligence'] if isinstance(e.get('intelligence'), dict) else e
    out = {'paths': _paths(intel),
           'components': [[c.get('key'), c.get('value')] for c in (intel.get('components') or []) if isinstance(c, dict)],
           'driver': intel.get('driver')}
    if intel is not e and _paths(e) != out['paths']:
        out['paths_full'] = _paths(e)
    return out


def omega_status(reading: Optional[dict], now: datetime) -> str:
    """Etat de la publication OMEGA entiere : 'ok', 'absent' (cle absente) ou 'stale' (calcul trop ancien)."""
    if not isinstance(reading, dict):
        return 'absent'
    try:
        at = datetime.fromisoformat(str(reading.get('computed_at')).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return 'ok'                      # sans date lisible : la duree de vie de la cle borne deja son age
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)   # omega_directions ecrit en UTC sans fuseau
    return 'stale' if (now - at).total_seconds() > OMEGA_MAX_AGE_S else 'ok'


def omega_input(reading: Optional[dict], status: str, asset_id: str) -> dict:
    """Entree OMEGA du moteur pour un actif (engine_v2.omega_value), ou l'etat degrade de la publication."""
    if status != 'ok':
        return {'status': status, 'value': None}
    return engine_v2.omega_value(((reading or {}).get('assets') or {}).get(asset_id))


def _quote_memory(rc) -> Dict[str, dict]:
    try:
        raw = rc.hgetall(QUOTE_MEMORY_KEY) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        k = k.decode() if isinstance(k, bytes) else k
        parsed = safe_json(v)
        if isinstance(parsed, dict):
            out[k] = parsed
    return out


def carried_quote(yf: Optional[dict], memory: Optional[dict], now: datetime) -> Tuple[Optional[dict], Optional[int]]:
    """Cours a utiliser et son age en secondes (0 = lu a ce scan). Sans cours ni variation du jour a ce scan : le
    dernier cours connu s'il a moins de QUOTE_CARRY_MAX_S, sinon rien (jamais de valeur inventee)."""
    if yf and safe_float(yf.get('current_price')) is not None and safe_float(yf.get('change_percent')) is not None:
        return yf, 0
    if not memory:
        return yf, None
    from .quotes import to_utc
    try:
        # Dates ramenees en UTC (A04) : une date sans fuseau ne fait plus echouer la soustraction
        age = (to_utc(now) - to_utc(memory['at'])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return yf, None
    if age < 0 or age > QUOTE_CARRY_MAX_S:
        return yf, None
    # Age >= 1 s : un cours reporte ne passe jamais pour un cours lu (il serait re-date et reporte sans fin)
    return {'current_price': memory.get('price'), 'change_percent': memory.get('change')}, max(1, int(age))


class _StatsBook:
    """Moyennes exponentielles des signaux v2 (un hash Redis, ecrit si persist)."""

    def __init__(self, rc, persist: bool):
        self.rc, self.persist = rc, persist
        try:
            raw = rc.hgetall(V2_STATS_KEY) or {}
        except Exception:
            raw = {}
        self.stats = {}
        for k, v in raw.items():
            k = k.decode() if isinstance(k, bytes) else k
            parsed = safe_json(v)
            if isinstance(parsed, dict):
                self.stats[k] = parsed
        self.updated = {}

    def z(self, name: str, value: Optional[float]) -> Optional[float]:
        """Ecart a la moyenne propre (avant mise a jour), None en echauffement."""
        from .signal_aggregator import _ewma_sigma, _ewma_update
        if value is None:
            return None
        st = self.stats.get(name)
        z = None
        if st and st.get('n', 0) >= TRIGGER_CONFIG['warmup_scans']:
            z = (value - st['mean']) / _ewma_sigma(st, floor=_sigma_floor(name))
        self.updated[name] = _ewma_update(st, value)
        return z

    def save(self):
        if not self.persist or not self.updated:
            return
        try:
            pipe = self.rc.pipeline()
            for name, st in self.updated.items():
                pipe.hset(V2_STATS_KEY, name, json.dumps(st))
            pipe.expire(V2_STATS_KEY, V2_STATS_TTL)
            pipe.execute()
        except Exception as e:
            logger.debug("[TRADEBOT-V2] stats: %s", e)


def _hash_json(rc, key) -> Dict[str, dict]:
    try:
        raw = rc.hgetall(key) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        parsed = safe_json(v)
        if isinstance(parsed, dict):
            out[k.decode() if isinstance(k, bytes) else k] = parsed
    return out


def assess(asset_id: str, cfg: dict, inputs: dict, reading: Optional[dict], coherence_of,
           smooth_prev: Optional[dict], now: datetime, oracle_factor: Optional[float] = None) -> dict:
    """Evaluation v2.2 d'un actif, commune au scan et au rejeu de l'archive (banc_llm.cases.replay_observations).

    inputs : entrees de engine_v2.compute_contributions, dont 'rhythm' (rhythm.momentum_input, None sans base d'inertie)
    et 'omega' (omega_input). reading : lecture d'inertie du scan (couche effective). coherence_of(contributions) : la
    coherence de l'organisation sur l'actif. smooth_prev : etat precedent de la conviction lissee. oracle_factor : facteur
    de precision de l'Oracle (oracle_precision.factor), commun au v1 ; None : sans effet."""
    from . import rhythm
    from .inertia import LAYER_SESSIONS

    crypto = cfg.get('class') == 'crypto'
    contributions = engine_v2.compute_contributions(asset_id, cfg, inputs)
    conv = engine_v2.conviction(contributions, omega_status=(inputs.get('omega') or {}).get('status'))
    coherence = coherence_of(contributions)
    rhythm_in = inputs.get('rhythm')
    if rhythm_in is None:
        conv['degraded'] = conv['degraded'] + ['inertie']
    layer = (reading or {}).get('layer') or cfg.get('layer') or 'medium'
    sessions = rhythm_in['sessions'] if rhythm_in else LAYER_SESSIONS.get(layer, LAYER_SESSIONS['medium'])
    half_life = rhythm.half_life_hours(sessions, crypto)
    # Conviction lissee au rythme de l'actif : c'est elle qui decide et qui juge les sorties
    smoothed = rhythm.smooth(smooth_prev, conv['conviction'], now, half_life)
    conv['raw'], conv['conviction'] = conv['conviction'], smoothed['value']
    conv['half_life_h'] = round(half_life, 1)
    # Facteur de precision de l'Oracle avant la decision, comme la confiance du v1 ; l'etat lisse n'est pas touche
    conv['oracle_factor'] = oracle_factor
    if oracle_factor is not None:
        conv['conviction'] = round(max(-1.0, min(1.0, conv['conviction'] * oracle_factor)), 4)
    decision = engine_v2.decide(conv, contributions, coherence=coherence)
    return {'contributions': contributions, 'conviction': conv, 'decision': decision, 'coherence': coherence,
            'ignorance': engine_v2.ignorance(conv, contributions), 'smoothed': smoothed, 'layer': layer,
            'sessions': sessions, 'crypto': crypto,
            # v2.5 : niveaux structurels publiés à titre d'observation, hors de la conviction (audit, addendum 72)
            'structural_observed': engine_v2.structural_levels(asset_id, cfg, inputs)}


def evaluate_all(rc, tracked: dict, raw_data: dict, shared: dict, assets_result: dict,
                 yf_lookup, persist: bool = False,
                 now: Optional[datetime] = None) -> Tuple[Dict[str, dict], list, Optional[dict]]:
    """Conviction v2 de chaque actif du scan.

    Retourne ({asset_id: resume v2}, angles_morts, observation). Les evaluations
    completes (contributions detaillees) sont memorisees dans Redis par le scan
    periodique, qui recoit aussi l'observation brute a archiver (None sinon).

    v2.2 : avant les contributions, le rythme de chaque actif (couche effective, horizon, momentum a l'horizon propre) ;
    l'appreciation OMEGA entre dans la conviction ; la conviction est lissee au rythme de l'actif (seul le scan periodique
    fait avancer la moyenne) ; la coherence de l'organisation et l'ignorance accompagnent chaque evaluation. Le resume dit
    aussi ce qui sert a choisir les candidats du scan (rhythm.select_candidates, dans la tache de scan).
    """
    from . import rhythm
    from .inertia_runner import add_coherence, finish_scan, scan_rhythm

    readings = global_readings(rc, shared)
    book = _StatsBook(rc, persist)
    z = {name: book.z(name, readings.get(name)) for name in
         engine_v2.STRESS_SIGNALS + engine_v2.FRAGILITY_SIGNALS}
    scen = {}
    for sid, info in readings['scenarios'].items():
        scen[sid] = {'z': book.z(f'gt:{sid}', info['p']), 'ignorance': info['ignorance'],
                     'coverage': info.get('coverage')}

    ta_assets = ((shared.get('ta_summary') or {}).get('assets') or {})
    from .config import get_ta_summary_symbols
    ta_symbols = get_ta_summary_symbols()
    rss = raw_data.get('_rss_sentiment') or {}
    # Presse des pays d'exposition : la lecture du scan, commune aux deux moteurs (signal_aggregator._country_press)
    country_surges = raw_data.get('_country_press_assets') or {}
    readings['country_press'] = raw_data.get('_country_press')
    readings['redis_missing'] = raw_data.get('_redis_missing')
    quotes = _quote_memory(rc)
    now_dt = now or datetime.now(timezone.utc)
    now = now_dt.isoformat()

    omega_reading = readings.get('omega_directions')
    readings['omega_status'] = omega_state = omega_status(omega_reading, now_dt)
    omega_assets = (omega_reading or {}).get('assets') or {}

    # Rythme de chaque actif, avant ses contributions : couche effective et causes d'acceleration du moment
    pre = {}
    for asset_id in assets_result:
        total = safe_float((rss.get(asset_id) or {}).get('total'))
        st = book.stats.get(f'news:{asset_id}') or {}
        mean = st.get('mean') if st.get('n', 0) >= TRIGGER_CONFIG['warmup_scans'] else None
        pre[asset_id] = {'news_total': total, 'news_mean': mean, 'omega': omega_assets.get(asset_id),
                         'country_press': country_surges.get(asset_id)}
    try:
        scan = scan_rhythm(rc, pre, now_dt)
    except Exception as e:
        logger.debug("[TRADEBOT-V2] rythme : %s", e)
        scan = {}
    rhythm_assets, bases = scan.get('assets') or {}, scan.get('base') or {}
    smooth_state = _hash_json(rc, SMOOTH_KEY)

    results, blind_spots, observed_assets = {}, [], {}
    pipe = None
    if persist:
        try:
            pipe = rc.pipeline()
        except Exception:
            pipe = None

    for asset_id, res in assets_result.items():
        cfg = tracked.get(asset_id, {})
        yf, quote_age = carried_quote(yf_lookup(asset_id), quotes.get(asset_id), now_dt)
        if pipe is not None and quote_age == 0:
            pipe.hset(QUOTE_MEMORY_KEY, asset_id, json.dumps({
                'price': safe_float(yf.get('current_price')), 'change': safe_float(yf.get('change_percent')), 'at': now}))
        geo = (res.get('components') or {}).get('geopolitical')
        reading, base = rhythm_assets.get(asset_id), bases.get(asset_id)
        price = safe_float(yf.get('current_price')) if yf else None
        rhythm_in = (rhythm.momentum_input(base, reading['layer'], reading['steps'], price, now_dt.date())
                     if reading and base else None)
        omega_in = omega_input(omega_reading, omega_state, asset_id)
        inputs = {
            'ta': _fresh_ta(ta_assets.get(ta_symbols.get(asset_id, asset_id))),
            'change_pct': safe_float(yf.get('change_percent')) if yf else None,
            'news': rss.get(asset_id),
            'z': z,
            'geo_z': book.z(f'geo:{asset_id}', geo),
            'scenarios': scen,
            'icr_tension': readings['icr_tension'],
            'lsi_score': readings['lsi_score'],
            'real_rate_10y': readings['real_rate_10y'],
            'supply_hhi': readings['supply_hhi'],
            'rhythm': rhythm_in,
            'omega': omega_in,
        }
        if persist:
            observed_assets[asset_id] = observe_asset(yf, inputs['ta'], inputs['news'], geo, res, quote_age)
            observed_assets[asset_id]['rhythm'] = rhythm_in
            observed_assets[asset_id]['country_press'] = country_surges.get(asset_id)
            total = safe_float((inputs['news'] or {}).get('total'))
            if total is not None:
                book.z(f'news:{asset_id}', total)          # moyenne propre du volume de presse de l'actif
        ev = assess(asset_id, cfg, inputs, reading,
                    lambda cs: add_coherence(reading, base, cs) if reading else None,
                    smooth_state.get(asset_id), now_dt, readings.get('oracle_precision_factor'))
        contributions, conv, decision = ev['contributions'], ev['conviction'], ev['decision']
        coherence, ignorance, layer, sessions = ev['coherence'], ev['ignorance'], ev['layer'], ev['sessions']
        summary = {
            'conviction': conv['conviction'],
            'raw': conv['raw'],
            'oracle_factor': conv['oracle_factor'],
            'tables': conv['tables'],
            'omega': conv['omega'],
            'omega_status': conv['omega_status'],
            'degraded': conv['degraded'],
            'intensity': conv['intensity'],
            'layers': conv['layers'],
            'layers_available': conv['layers_available'],
            'stratum': decision['stratum'],
            'action': decision['action'],
            'path': decision['path'],
            'reason': decision['reason'],
            'coherence': coherence,
            'ignorance': ignorance,
            'layer': layer,
            'sessions': sessions,
            'crypto': ev['crypto'],
            'new_acceleration': bool((reading or {}).get('new_acceleration')),
        }
        results[asset_id] = summary
        if conv['layers_available'] < engine_v2.V2_THRESHOLDS['min_layers']:
            blind_spots.append({'asset_id': asset_id, 'class': cfg.get('class'),
                                'sector': cfg.get('sector'),
                                'layers_available': conv['layers_available']})
        if pipe is not None:
            pipe.setex(V2_EVAL_KEY.format(asset_id), V2_EVAL_TTL, json.dumps({
                'contributions': contributions, 'conviction': conv,
                'structural_observed': ev['structural_observed'],
                'decision': decision, 'computed_at': now,
                'rhythm': rhythm_in, 'layer': layer, 'coherence': coherence, 'ignorance': ignorance}, default=str))
            pipe.hset(V2_CONVICTIONS_KEY, asset_id, conv['conviction'])
            pipe.hset(SMOOTH_KEY, asset_id, json.dumps(ev['smoothed']))

    if pipe is not None:
        try:
            pipe.expire(V2_CONVICTIONS_KEY, V2_EVAL_TTL)
            pipe.expire(QUOTE_MEMORY_KEY, QUOTE_MEMORY_TTL)
            pipe.expire(SMOOTH_KEY, SMOOTH_TTL)
            pipe.execute()
        except Exception as e:
            logger.debug("[TRADEBOT-V2] eval persist: %s", e)
    book.save()
    observation = None
    if persist:
        finish_scan(rc, scan, now_dt)
        for asset_id, r in rhythm_assets.items():
            if asset_id in observed_assets:
                observed_assets[asset_id]['inertia'] = r
        readings['organisation_flow'] = scan.get('flow')
        # Regle d'execution des deux moteurs (27/10/2026 : ordres decides marche ferme executes a l'ouverture suivante),
        # archivee a chaque scan pour dater la bascule dans les mesures
        from .market_hours import EXECUTION_RULE
        readings['execution_rule'] = EXECUTION_RULE
        observation = {'observed_at': now, 'readings': readings, 'assets': observed_assets}
    return results, blind_spots, observation


def _fresh_ta(entry):
    """Analyse technique de l'actif, ou None si elle manque ou date de plus de quelques jours (archive.technical)."""
    from Flask.modules.archive.technical import is_fresh
    return entry if is_fresh(entry) else None


def load_last_reviews(rc) -> Dict[str, dict]:
    return _hash_json(rc, LAST_REVIEW_KEY)


def record_review(rc, asset_id: str, action: str, conv: Optional[float], at: Optional[datetime] = None) -> None:
    """Dernier examen d'un actif par le moteur v2 (choix des candidats : rhythm.candidate_reason)."""
    try:
        rc.hset(LAST_REVIEW_KEY, asset_id, json.dumps({
            'at': (at or datetime.now(timezone.utc)).isoformat(), 'action': action, 'conv': conv}))
        rc.expire(LAST_REVIEW_KEY, LAST_REVIEW_TTL)
    except Exception as e:
        logger.debug("[TRADEBOT-V2] dernier examen %s : %s", asset_id, e)


def observe_asset(yf: Optional[dict], ta: Optional[dict], news: Optional[dict],
                  geo: Optional[float], res: dict, quote_age_s: Optional[int] = None) -> dict:
    """Lectures brutes d'un actif pour l'archive : aucun signe suppose. quote_age_s : age du cours retenu
    (0 = lu a ce scan, sinon dernier cours connu reporte, voir carried_quote)."""
    ta = ta if isinstance(ta, dict) else {}
    tri = ta.get('triangle') or {}
    candle = ta.get('candlestick') or {}
    news = news if isinstance(news, dict) else {}
    return {
        'price': safe_float((yf or {}).get('current_price')),
        'change_pct': safe_float((yf or {}).get('change_percent')),
        'geo': geo,
        'tension': res.get('tension'),
        'coverage': res.get('coverage'),
        'ta_trend': ta.get('trend_direction'),
        'ta_trend_status': ta.get('trend_status'),
        'ta_triangle_bias': tri.get('breakout_bias') if tri.get('detected') else None,
        'ta_triangle_prob': safe_float(tri.get('breakout_probability')) if tri.get('detected') else None,
        'ta_bullish': candle.get('bullish_count'),
        'ta_bearish': candle.get('bearish_count'),
        'news_total': news.get('total'),
        'news_sentiment': safe_float(news.get('avg_sentiment')),
        'news_relative': safe_float(news.get('relative_sentiment')),
        'news_tone_z': safe_float(news.get('tone_z')),
        'quote_age_s': quote_age_s,
        'components': res.get('components'),       # composantes de la tension (carnet principal)
        'geo_parts': res.get('geo_parts'),         # sous-sources du score geopolitique
    }


def load_evaluation(rc, asset_id: str) -> Optional[dict]:
    return safe_json(rc.get(V2_EVAL_KEY.format(asset_id)))


def load_convictions(rc) -> Dict[str, float]:
    try:
        raw = rc.hgetall(V2_CONVICTIONS_KEY) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        k = k.decode() if isinstance(k, bytes) else k
        f = safe_float(v.decode() if isinstance(v, bytes) else v)
        if f is not None:
            out[k] = f
    return out
