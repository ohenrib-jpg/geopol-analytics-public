"""
Omega Engine — GEOPOL / EMMA Intelligence Platform
Calcule les variations significatives entre deux snapshots de données.
32 métriques : 13 financières (% de changement) + 19 comptages OSINT (rang de la variation parmi leurs variations
sur 7 jours depuis O0, audit du 22/10/2026 ; le seuil absolu de COUNT_METRICS ne sert plus qu'au rapport de
recalibrage III-4).

V2 (2026-08-15) : Intelligence réelle
  - Z-scores sur timeseries 7j (anomalies vs seuils fixes)
  - Corrélations laggées injectées dans risk_level
  - Régime de marché module les seuils

V3 (2026-08-15) : Validation Archiviste + Seuils adaptatifs
  - III-3 : Patterns OMEGA validés contre précédents historiques (PDFs SOURCES/)
  - III-4 : Seuils auto-calibrés par hit rate (miss_rate → seuils relevés)
"""
import hashlib
import json
import math
import re
import logging
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path

logger = logging.getLogger(__name__)

# ─── Définition des métriques ────────────────────────────────────────────────

NUMERIC_METRICS = [
    # (clé, label, seuil %, yFinance symbol, polarity)
    # polarity: 'risk' = hausse dangereuse (rouge), 'asset' = hausse positive (vert), 'neutral' = contexte (bleu)
    ('vix',        'VIX Fear Index',   5.0,  '^VIX',     'risk'),
    ('wti',        'WTI Crude',        3.0,  'CL=F',     'neutral'),
    ('brent',      'Brent Crude',      3.0,  'BZ=F',     'neutral'),
    ('natgas',     'Natural Gas',      5.0,  'NG=F',     'neutral'),
    ('usd_index',  'USD Index',        1.0,  'DX-Y.NYB', 'neutral'),
    ('10y_yield',  '10Y Treasury',     3.0,  '^TNX',     'risk'),
    ('gold',       'Gold',             2.0,  'GC=F',     'asset'),
    ('btc',        'Bitcoin',          5.0,  'BTC-USD',  'neutral'),
    # P5 — indices & devises supplémentaires
    ('sp500',      'S&P 500',          2.0,  '^GSPC',    'asset'),
    ('euro_stoxx', 'Euro Stoxx 50',    2.0,  '^STOXX50E','asset'),
    ('eur_usd',    'EUR/USD',          1.0,  'EURUSD=X', 'neutral'),
    ('silver',     'Silver',           3.0,  'SI=F',     'asset'),
    ('copper',     'Copper',           3.0,  'HG=F',     'neutral'),
]

COUNT_METRICS = [
    # (clé, label, seuil absolu, polarity)
    # polarity: 'risk' = hausse dangereuse, 'asset' = hausse positive, 'neutral' = contexte
    ('conflict_events',    'Articles de conflit (titres, 48 h)', 3, 'risk'),
    ('conflict_fatalities','Victimes conflits',      10,  'risk'),
    # Série thermique (décision Q1b du 09/12/2026, protocole Flask/modules/satellite/protocols/omega_thermal_series.md) :
    # NOAA-20 et NOAA-21, monde, 24 h glissantes ; remplace thermal_total (Suomi NPP, arrêté le 02/11/2026). Le seuil
    # n'est lu par aucun calcul : la gravité d'un comptage est son rang (O0), et la clé, absente de
    # omega_thresholds.json, n'a pas de seuil adaptatif III-4 (rapport 1, comme les métriques P5).
    ('thermal_world_24h',  'Détections thermiques (monde, 24 h)', 5000, 'risk'),
    ('air_total',          'Avions trackés',         50,  'neutral'),
    ('sdr_online',         'Récepteurs SDR',         3,   'neutral'),
    ('news_count',         'Nouveaux articles RSS',  5,   'neutral'),
    ('weak_signals',       'Signaux faibles actifs', 2,   'risk'),
    ('sources_ok',         'Sources saines (catalogue)', 1, 'asset'),
    ('social_posts',       'Posts sociaux',          20,  'neutral'),
    ('sanctions_entries',  'Nouvelles mesures de sanctions (7 j)', 100, 'risk'),
    ('osome_propagations', 'Propagations OSoME',     3,   'neutral'),
    ('rag_queries',        'Requêtes RAG',           5,   'neutral'),
    # P5 — métriques OSINT supplémentaires
    ('sentiment_negative', 'Articles négatifs',      10,  'risk'),
    ('earthquake_count',   'Séismes M4+ (7j)',       5,   'risk'),
    ('cyber_threats',      'Menaces cyber',          5,   'risk'),
    ('rss_sources_active', 'Sources RSS actives',    3,   'asset'),
    ('flux_alerts',        'Alertes flux strat.',    2,   'risk'),
    ('travel_warnings',    'Avis voyage élevés',     5,   'risk'),
    ('archiviste_searches','Recherches archiviste',  10,  'neutral'),
]

# Métriques utilisées pour calculer la direction globale
RISK_KEYS = {
    'vix', 'conflict_events', 'conflict_fatalities', 'thermal_world_24h',
    'weak_signals', 'news_count', 'social_posts', 'sdr_online',
    # P5
    'sentiment_negative', 'earthquake_count', 'cyber_threats',
    'flux_alerts', 'travel_warnings',
}

# Regroupement par domaine (pour UI et briefs)
DOMAIN_METRICS = {
    'financial':    ['vix', '10y_yield', 'gold', 'btc', 'wti', 'brent', 'natgas',
                     'usd_index', 'sp500', 'euro_stoxx', 'eur_usd', 'silver', 'copper'],
    'conflict':     ['conflict_events', 'conflict_fatalities', 'earthquake_count', 'travel_warnings'],
    'cyber':        ['cyber_threats'],
    'environment':  ['thermal_world_24h'],
    'osint':        ['news_count', 'sentiment_negative', 'social_posts', 'osome_propagations',
                     'rss_sources_active', 'rag_queries', 'archiviste_searches'],
    'infra':        ['air_total', 'sdr_online', 'sources_ok', 'weak_signals'],
    'strategic':    ['sanctions_entries', 'flux_alerts'],
}

# ─── Seuils configurables ─────────────────────────────────────────────────────

# Cache des seuils chargés depuis le fichier de configuration
_CONFIGURED_THRESHOLDS: Optional[dict] = None
_CONFIG_PATH = Path(__file__).parent.parent / 'config' / 'omega_thresholds.json'


def load_configured_thresholds() -> dict:
    """
    Charge les seuils depuis le fichier de configuration.
    Retourne un dict {metric_key: threshold_value}.
    Si le fichier n'existe pas, retourne un dict vide.
    """
    global _CONFIGURED_THRESHOLDS

    if _CONFIGURED_THRESHOLDS is not None:
        return _CONFIGURED_THRESHOLDS

    if not _CONFIG_PATH.exists():
        _CONFIGURED_THRESHOLDS = {}
        return {}

    try:
        with open(_CONFIG_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        thresholds = data.get('thresholds', {})
        _CONFIGURED_THRESHOLDS = thresholds
        logger.debug('[OMEGA] %d seuils chargés depuis %s', len(thresholds), _CONFIG_PATH)
        return thresholds
    except Exception as e:
        logger.warning('[OMEGA] Erreur lecture seuils config: %s', e)
        _CONFIGURED_THRESHOLDS = {}
        return {}


def get_threshold(metric_key: str, metric_type: str = 'numeric') -> float:
    """
    Retourne le seuil configuré pour une métrique, ou la valeur par défaut.
    """
    configured = load_configured_thresholds()
    if metric_key in configured:
        return configured[metric_key]

    # Fallback aux valeurs par défaut
    if metric_type == 'numeric':
        for key, _, threshold, _, _pol in NUMERIC_METRICS:
            if key == metric_key:
                return threshold
    else:  # count
        for key, _, threshold, _pol in COUNT_METRICS:
            if key == metric_key:
                return float(threshold)

    logger.warning('[OMEGA] Métrique inconnue: %s, type: %s', metric_key, metric_type)
    return 5.0  # valeur de secours


# ─── Intelligence V2 : contexte dynamique ────────────────────────────────────

def _get_zscore_context() -> dict:
    """Calcule mean/std sur 7 jours de timeseries pour chaque métrique.
    Retourne {metric_key: {'mean': float, 'std': float, 'n': int}}.
    """
    try:
        from Flask.lib.omega_memory import omega_memory
        all_keys = [k for k, *_ in NUMERIC_METRICS] + [k for k, *_ in COUNT_METRICS]
        series = omega_memory.get_timeseries_multi(all_keys, hours=168)  # 7 jours
        result = {}
        for key, points in series.items():
            if len(points) < 10:  # pas assez de données pour une stat fiable
                continue
            values = [p['v'] for p in points if p.get('v') is not None]
            if len(values) < 10:
                continue
            mean = sum(values) / len(values)
            variance = sum((v - mean) ** 2 for v in values) / len(values)
            std = math.sqrt(variance) if variance > 0 else 0.001
            result[key] = {'mean': mean, 'std': std, 'n': len(values)}
        return result
    except Exception as e:
        logger.debug('[OMEGA:V2] Z-score context unavailable: %s', e)
        return {}


# ─── O0 (audit OMEGA du 22/10/2026) : gravité des comptages par leur rang dans leur propre histoire ─────────────────
# Un seuil absolu ne dit rien d'un compteur : 5 articles sur une base de 3 900 (0,13 %) classaient « critique » une
# baisse de 1,1 % du volume RSS, et ce seul signal portait le niveau OMEGA à HIGH. La variation est jugée contre les
# variations de la même métrique, au même écart de temps, sur les 7 jours de omega_timeseries, par son rang : part des
# variations passées au moins aussi fortes (écart à leur médiane). Modéré au-delà de 95 % d'entre elles, élevé au-delà
# de 99 %, critique au-delà de toutes. Première version (22/10/2026, déploiement de 04:06) : un z sur l'écart robuste
# (MAD), seuils 3/4/5 ; démentie par le rejeu des 7 jours sur le serveur — ces compteurs avancent par marches,
# l'écart robuste mesure leur immobilité, et « critique » tombait dans 40 % des balayages pour les victimes.
COUNT_TAIL_MODERATE, COUNT_TAIL_HIGH = 0.05, 0.01
COUNT_MIN_SAMPLES = 48      # une demi-journée de balayages : en deçà, la variation n'est pas jugée (gravité inconnue)


def _parse_ts(value) -> Optional[float]:
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def lagged_changes(points: list, gap_s: float) -> list:
    """Variations v(t) - v(t - gap) d'une série [{'t', 'v'}] triée : pour chaque point, le point antérieur le plus
    proche de t - gap, à gap/4 près (un trou de la série ne fabrique pas une variation sur une autre durée)."""
    import bisect
    series = [(ts, p['v']) for p in points
              if p.get('v') is not None and (ts := _parse_ts(p.get('t'))) is not None]
    times = [ts for ts, _ in series]
    out = []
    for i, (ts, value) in enumerate(series):
        target = ts - gap_s
        j = bisect.bisect_right(times, target, 0, i) - 1
        candidates = [k for k in (j, j + 1) if 0 <= k < i]
        if not candidates:
            continue
        k = min(candidates, key=lambda k: abs(times[k] - target))
        if abs(times[k] - target) <= gap_s / 4:
            out.append(value - series[k][1])
    return out


def change_reference(changes: list) -> Optional[dict]:
    """Médiane des variations et écarts absolus à cette médiane, triés ; None si l'historique est trop court."""
    if len(changes) < COUNT_MIN_SAMPLES:
        return None
    ordered = sorted(changes)
    n = len(ordered)
    median = (ordered[n // 2] + ordered[(n - 1) // 2]) / 2
    return {'median': median, 'deviations': sorted(abs(c - median) for c in changes), 'n': n}


def _get_change_context(keys: list, gap_s: Optional[float]) -> dict:
    """{clé: référence des variations sur 7 jours} pour l'écart de temps comparé ; vide si la mémoire OMEGA ou
    l'écart de temps manquent."""
    if not gap_s or gap_s <= 0:
        return {}
    try:
        from Flask.lib.omega_memory import omega_memory
        series = omega_memory.get_timeseries_multi(keys, hours=168)
    except Exception as e:
        logger.debug('[OMEGA:O0] historique des comptages indisponible : %s', e)
        return {}
    out = {}
    for key, points in (series or {}).items():
        ref = change_reference(lagged_changes(points, gap_s))
        if ref:
            out[key] = ref
    return out


def count_change_severity(diff: float, ref: Optional[dict], mult: float = 1.0) -> tuple:
    """(gravité, part des variations passées au moins aussi fortes, base) d'une variation de comptage.

    Sans historique suffisant : gravité 'unknown', jamais un seuil de repli. Le régime et le recalibrage III-4
    élargissent (mult < 1) ou resserrent (mult > 1) les queues modérée et élevée ; « critique » reste « au-delà de
    tout ce que les 7 jours ont vu ». Métrique immobile 7 jours : un mouvement est sans précédent mais d'ampleur non
    mesurable, gravité plafonnée à 'moderate'."""
    import bisect
    if not ref:
        return 'unknown', None, 'absent'
    devs, n = ref['deviations'], ref['n']
    dev = abs(diff - ref['median'])
    share = (n - bisect.bisect_left(devs, dev)) / n          # variations passées au moins aussi fortes
    if share == 0:
        if devs[-1] == 0:
            return 'moderate', 0.0, 'sans_precedent'
        return 'critical', 0.0, 'rang_empirique'
    if share <= COUNT_TAIL_HIGH / mult:
        sev = 'high'
    elif share <= COUNT_TAIL_MODERATE / mult:
        sev = 'moderate'
    else:
        sev = 'stable'
    return sev, round(share, 4), 'rang_empirique'



# Correspondance des régimes du détecteur (Flask/modules/economic/regime_detector.py) vers la modulation d'OMEGA.
# Activée le 17/10/2026 (audit O2) : OMEGA attendait « risk-off » / « risk-on » / « transition », que le détecteur ne
# publie pas — la modulation n'avait jamais joué. UNKNOWN, régime absent, non daté ou périmé : aucune modulation.
DETECTOR_TO_OMEGA_REGIME = {
    'STRESS': 'risk-off', 'CRISIS': 'risk-off',
    'EXPANSION': 'risk-on', 'EUPHORIA': 'risk-on',
    'RECOVERY': 'transition',
}
REGIME_MAX_AGE_S = 9 * 3600   # régime publié à 6 h, 10 h, 14 h, 18 h, 22 h : au plus 8 h entre deux


def _age_s(timestamp) -> Optional[float]:
    from datetime import datetime, timezone
    try:
        ts = datetime.fromisoformat(str(timestamp))
    except (TypeError, ValueError):
        return None
    if ts.tzinfo is None:                      # le détecteur écrit datetime.utcnow().isoformat()
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds()


def _get_market_regime() -> dict:
    """Lit le régime de marché depuis Redis.
    Retourne {'regime': 'risk-off'|'risk-on'|'transition'|'unknown', 'detector_regime', 'score', 'age_s'}.
    """
    try:
        from Flask.utils.redis_cache import redis_get
        data = redis_get('economic:market_regime:signals')
        if data and isinstance(data, dict):
            score = data.get('composite_score', data.get('score'))
            detector = data.get('regime', data.get('phase'))
            age = _age_s(data.get('timestamp'))
            fresh = age is not None and age <= REGIME_MAX_AGE_S
            # Noms déjà au format OMEGA acceptés tels quels ; sinon correspondance du détecteur
            applied = detector if detector in _REGIME_MULTIPLIERS else DETECTOR_TO_OMEGA_REGIME.get(detector)
            return {
                'regime': applied if (applied and fresh) else 'unknown',
                'detector_regime': detector,
                # absent : None (audit du 16/10/2026, O1 ; avant : 50, et float(None) faisait tomber dans le repli)
                'score': float(score) if isinstance(score, (int, float)) else None,
                'age_s': round(age) if age is not None else None,
            }
    except Exception as e:
        logger.debug('[OMEGA:V2] Market regime unavailable: %s', e)
    return {'regime': 'unknown', 'detector_regime': None, 'score': None, 'age_s': None}


def _get_correlation_context() -> dict:
    """Lit les corrélations laggées depuis Redis.
    Retourne {(metric_a, metric_b): {'rho': float, 'lag_days': int, 'p_value': float}}.
    """
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if not r:
            return {}
        raw = r.get('omega:resonance:correlations')
        if not raw:
            return {}
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
        # Format attendu : liste de {pair: [a, b], rho: float, lag: int, p: float}
        result = {}
        pairs = data if isinstance(data, list) else data.get('pairs', data.get('correlations', []))
        for entry in pairs:
            if not isinstance(entry, dict):
                continue
            pair = entry.get('pair', entry.get('keys', []))
            if len(pair) == 2:
                rho = float(entry.get('rho', entry.get('correlation', 0)))
                lag = int(entry.get('lag', entry.get('lag_days', 0)))
                p_val = float(entry.get('p', entry.get('p_value', 1.0)))
                if abs(rho) > 0.3 and p_val < 0.05:  # seulement les corrélations significatives
                    result[(pair[0], pair[1])] = {'rho': rho, 'lag_days': lag, 'p_value': p_val}
        logger.debug('[OMEGA:V2] Loaded %d significant correlations', len(result))
        return result
    except Exception as e:
        logger.debug('[OMEGA:V2] Correlation context unavailable: %s', e)
        return {}


# Multiplicateurs de seuil par régime
_REGIME_MULTIPLIERS = {
    # En risk-off, seuils abaissés pour les actifs risqués (plus sensible aux mouvements)
    # et relevés pour les actifs refuges (moins sensible car mouvement attendu)
    'risk-off': {
        'risk':    0.7,   # VIX, conflits — seuils abaissés, on est plus vigilant
        'asset':   1.4,   # Gold, S&P — seuils relevés, les mouvements sont normaux en crise
        'neutral': 1.0,
    },
    'risk-on': {
        'risk':    1.3,   # VIX calme en risk-on, un mouvement est plus significatif
        'asset':   0.8,   # Assets bougent beaucoup en risk-on, c'est normal
        'neutral': 1.0,
    },
    'transition': {
        'risk':    0.9,   # Légèrement plus vigilant en transition
        'asset':   1.0,
        'neutral': 1.0,
    },
}


# ─── Dataclasses ─────────────────────────────────────────────────────────────

@dataclass
class OmegaEntry:
    key:        str
    label:      str
    previous:   Optional[float]
    current:    Optional[float]
    pct_change: float          # pour les numériques
    abs_change: float          # pour les comptages
    severity:   str            # 'critical' | 'high' | 'moderate' | 'stable'
    metric_type: str           # 'numeric' | 'count'
    polarity:   str = 'neutral'  # 'risk' | 'asset' | 'neutral'
    exceedance: Optional[float] = None   # comptages (O0) : part des variations des 7 jours au moins aussi fortes
    basis:      Optional[str] = None     # comptages : 'rang_empirique', 'sans_precedent' ou 'absent' (gravité inconnue)

    def is_significant(self) -> bool:
        return self.severity in ('critical', 'high', 'moderate')

    def to_dict(self) -> dict:
        return {
            'key':        self.key,
            'label':      self.label,
            'previous':   self.previous,
            'current':    self.current,
            'pct_change': round(self.pct_change, 2),
            'abs_change': round(self.abs_change, 2),
            'severity':   self.severity,
            'type':       self.metric_type,
            'polarity':   self.polarity,
            'exceedance': self.exceedance,
            'basis':      self.basis,
        }


@dataclass
class OmegaResult:
    changes:   list[OmegaEntry] = field(default_factory=list)
    direction: str = 'STABLE'   # 'ESCALATING' | 'STABLE' | 'DE-ESCALATING'
    critical_count: int = 0
    high_count:     int = 0
    snapshot_time:  Optional[str] = None
    regime_modulation: Optional[dict] = None   # régime appliqué aux seuils (O2) : détecteur et nom OMEGA
    compared_to:    Optional[str] = None       # O0 : instant du snapshot de comparaison, et écart en secondes
    gap_s:          Optional[float] = None
    unavailable:    list = field(default_factory=list)   # O0 : métriques sans valeur (source en échec ou absente)
    unavailable_reasons: dict = field(default_factory=dict)   # et la raison publiée par le collecteur
    sources_health: Optional[dict] = None      # sources du catalogue : mesurées, reportées (périmées), absentes

    def significant(self) -> list[OmegaEntry]:
        return [c for c in self.changes if c.is_significant()]

    def to_dict(self) -> dict:
        return {
            'changes':        [c.to_dict() for c in self.changes],
            'direction':      self.direction,
            'critical_count': self.critical_count,
            'high_count':     self.high_count,
            'snapshot_time':  self.snapshot_time,
            'regime_modulation': self.regime_modulation,
            'compared_to':    self.compared_to,
            'gap_s':          self.gap_s,
            'unavailable_metrics': self.unavailable,
            'unavailable_reasons': self.unavailable_reasons,
            'sources_health': self.sources_health,
        }


# ─── Moteur principal ─────────────────────────────────────────────────────────

class OmegaEngine:
    """
    Calcule les deltas entre deux snapshots de données OSINT/marché.

    Snapshot format attendu :
    {
        # Métriques financières (float)
        'vix': 18.5, 'wti': 72.3, 'brent': 76.1, ...

        # Métriques de comptage (int)
        'conflict_events': 23, 'air_total': 1250, ...
    }
    """

    def compute(
        self,
        current:  dict,
        previous: dict,
        snapshot_time: str | None = None,
    ) -> OmegaResult:
        """Calcule le delta entre current et previous.

        V2: intègre z-scores (anomalies statistiques) et régime de marché
        pour moduler dynamiquement les seuils de sévérité.
        """
        result = OmegaResult(snapshot_time=snapshot_time)

        # V2: Charger le contexte d'intelligence
        zscore_ctx = _get_zscore_context()
        regime = _get_market_regime()
        regime_name = regime.get('regime', 'unknown')
        regime_mults = _REGIME_MULTIPLIERS.get(regime_name, {})
        result.regime_modulation = {'detector_regime': regime.get('detector_regime'),
                                    'applied': regime_name if regime_mults else None}

        # O0 : écart de temps réellement comparé (le snapshot précédent n'est pas toujours celui du balayage d'avant)
        t_cur, t_prev = _parse_ts(current.get('_collected_at')), _parse_ts(previous.get('_collected_at'))
        gap_s = (t_cur - t_prev) if (t_cur is not None and t_prev is not None) else None
        result.compared_to = previous.get('_collected_at')
        result.gap_s = round(gap_s) if gap_s is not None else None
        result.unavailable = sorted(k for k, *_ in NUMERIC_METRICS + COUNT_METRICS
                                    if self._to_float(current.get(k)) is None)
        reasons = current.get('_unavailable') if isinstance(current.get('_unavailable'), dict) else {}
        result.unavailable_reasons = {k: reasons.get(k) for k in result.unavailable}
        health = current.get('_sources_health')
        result.sources_health = health if isinstance(health, dict) else None

        # Métriques numériques (% de changement)
        for key, label, default_threshold, _, polarity in NUMERIC_METRICS:
            curr_val = self._to_float(current.get(key))
            prev_val = self._to_float(previous.get(key))
            if curr_val is None or prev_val is None or prev_val == 0:
                continue
            pct = ((curr_val - prev_val) / abs(prev_val)) * 100
            threshold = get_adaptive_threshold(key, 'numeric')  # III-4: seuils adaptatifs

            # V2: Moduler le seuil par le régime de marché
            regime_mult = regime_mults.get(polarity, 1.0)
            effective_threshold = threshold * regime_mult

            sev = self._numeric_severity(abs(pct), effective_threshold)

            # V2: Z-score upgrade — si le mouvement est statistiquement anormal
            # même s'il ne dépasse pas le seuil fixe, on l'upgrade
            zctx = zscore_ctx.get(key)
            if zctx and curr_val is not None:
                zscore = abs(curr_val - zctx['mean']) / zctx['std']
                if zscore > 3.0 and sev == 'stable':
                    sev = 'moderate'
                    logger.info('[OMEGA:V2] Z-score upgrade %s: z=%.1f (mean=%.2f, std=%.2f)',
                                key, zscore, zctx['mean'], zctx['std'])
                elif zscore > 4.0 and sev == 'moderate':
                    sev = 'high'
                    logger.info('[OMEGA:V2] Z-score upgrade %s: z=%.1f → HIGH', key, zscore)

            entry = OmegaEntry(
                key=key, label=label,
                previous=prev_val, current=curr_val,
                pct_change=pct, abs_change=curr_val - prev_val,
                severity=sev, metric_type='numeric',
                polarity=polarity,
            )
            result.changes.append(entry)

        # Métriques de comptage : rang de la variation parmi ses propres variations (O0 ; avant : seuil absolu, et un
        # z-score du niveau qui relevait la gravité d'un compteur resté loin de sa moyenne, sans mouvement)
        change_ctx = _get_change_context([k for k, *_ in COUNT_METRICS], gap_s)
        for key, label, default_threshold, polarity in COUNT_METRICS:
            curr_val = self._to_float(current.get(key))
            prev_val = self._to_float(previous.get(key))
            if curr_val is None or prev_val is None:
                continue
            diff = curr_val - prev_val
            # Le régime (O2) et le recalibrage par taux d'échec (III-4) modulent les queues, dans le rapport où ils
            # modulaient le seuil absolu
            static = get_threshold(key, 'count')
            adaptive_ratio = (get_adaptive_threshold(key, 'count') / static) if static else 1.0
            mult = regime_mults.get(polarity, 1.0) * adaptive_ratio
            sev, exceedance, basis = count_change_severity(diff, change_ctx.get(key), mult)

            # Si previous == 0, c'est une initialisation, pas un spike → plafonner à 'moderate'
            if prev_val == 0 and curr_val > 0 and sev in ('high', 'critical'):
                sev = 'moderate'

            pct = ((diff / abs(prev_val)) * 100) if prev_val != 0 else 0.0
            entry = OmegaEntry(
                key=key, label=label,
                previous=prev_val, current=curr_val,
                pct_change=pct, abs_change=diff,
                severity=sev, metric_type='count',
                polarity=polarity, exceedance=exceedance, basis=basis,
            )
            result.changes.append(entry)

        # Trier par sévérité
        sev_order = {'critical': 0, 'high': 1, 'moderate': 2, 'stable': 3}
        result.changes.sort(key=lambda e: sev_order.get(e.severity, 3))

        # Compter
        result.critical_count = sum(1 for c in result.changes if c.severity == 'critical')
        result.high_count      = sum(1 for c in result.changes if c.severity == 'high')

        # Direction globale
        result.direction = self._global_direction(result.changes)

        return result

    # ── Sévérité ──────────────────────────────────────────────────────────────

    @staticmethod
    def _numeric_severity(abs_pct: float, threshold: float) -> str:
        if abs_pct > threshold * 3:  return 'critical'
        if abs_pct > threshold * 2:  return 'high'
        if abs_pct > threshold:      return 'moderate'
        return 'stable'

    # ── Direction globale ─────────────────────────────────────────────────────

    @staticmethod
    def _global_direction(changes: list[OmegaEntry]) -> str:
        """
        Calcule la direction sur les métriques RISK_KEYS.
        Une hausse de VIX / conflits / feux = 'ESCALATING'.
        Seules votent les métriques de polarité 'risk' (O0) : le volume de presse, les posts sociaux ou les
        récepteurs SDR (polarité 'neutral', contexte) ne disent pas dans quel sens va le risque.
        """
        escalating_score = 0
        de_escalating_score = 0

        for entry in changes:
            if entry.key not in RISK_KEYS or entry.polarity != 'risk':
                continue
            if entry.severity == 'stable':
                continue
            weight = {'critical': 3, 'high': 2, 'moderate': 1}.get(entry.severity, 0)
            if entry.pct_change > 0 or entry.abs_change > 0:
                escalating_score += weight
            else:
                de_escalating_score += weight

        if escalating_score > de_escalating_score:
            return 'ESCALATING'
        if de_escalating_score > escalating_score:
            return 'DE-ESCALATING'
        return 'STABLE'

    # ── Déduplication sémantique ──────────────────────────────────────────────

    @staticmethod
    def semantic_hash(text: str) -> str:
        """
        Hash sémantique 12 chars pour déduplication d'alertes.
        Normalise le texte : retire timestamps, normalise chiffres, retire ponctuation.
        """
        t = text.lower()
        t = re.sub(r'\d{1,2}[:/]\d{2}(:[/\d]+)?', 'N', t)   # timestamps
        t = re.sub(r'\d+\.?\d*', 'N', t)                      # chiffres
        t = re.sub(r'[^\w\s]', '', t)                          # ponctuation
        t = re.sub(r'\s+', ' ', t).strip()
        return hashlib.sha256(t.encode()).hexdigest()[:12]

    # ── Utils ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _to_float(val) -> Optional[float]:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None


# Singleton
_engine = OmegaEngine()


def compute_omega(current: dict, previous: dict, snapshot_time: str | None = None) -> OmegaResult:
    """Fonction raccourci pour usage externe."""
    return _engine.compute(current, previous, snapshot_time)


def semantic_hash(text: str) -> str:
    return OmegaEngine.semantic_hash(text)


RISK_LEVELS = ('STABLE', 'ELEVATED', 'HIGH', 'CRITICAL')
RISK_LEVEL_KEY = 'omega:risk_level:last'     # niveau final du dernier balayage achevé (texte brut, TTL 1 h)


def toward_risk(c) -> bool:
    """Le changement va-t-il vers le risque : metrique de RISK_KEYS, de polarite 'risk', en hausse (regle O0)."""
    c = c.to_dict() if isinstance(c, OmegaEntry) else c
    if not isinstance(c, dict) or c.get('key') not in RISK_KEYS or c.get('polarity') != 'risk':
        return False
    return (c.get('pct_change') or 0) > 0 or (c.get('abs_change') or 0) > 0


def escalation_counts(changes: list) -> tuple:
    """(critiques, élevés) parmi les changements qui vont vers le risque : métrique de RISK_KEYS, de polarité
    'risk', en hausse. Ce sont eux qui fondent le niveau OMEGA (O0, audit du 22/10/2026) : une baisse ou un compteur
    neutre ne le relève plus. Avant, n'importe quel changement critique — une baisse de 1,1 % du volume RSS —
    suffisait à publier HIGH, alors même que la direction globale disait DE-ESCALATING."""
    n_critical = n_high = 0
    for c in changes or []:
        if not toward_risk(c):
            continue
        c = c.to_dict() if isinstance(c, OmegaEntry) else c
        sev = c.get('severity')
        n_critical += sev == 'critical'
        n_high += sev == 'high'
    return n_critical, n_high


def final_risk_level(r=None) -> Optional[str]:
    """Niveau OMEGA final (omega:risk_level:last) ; None s'il est absent, illisible ou hors des quatre niveaux. Le
    champ risk_level de omega:latest vaut None (statut 'pending') pendant la reconstruction du graphe."""
    try:
        if r is None:
            from Flask.utils.redis_cache import redis_conn
            r = redis_conn()
        raw = r.get(RISK_LEVEL_KEY) if r else None
    except Exception:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode()
    return raw if raw in RISK_LEVELS else None


def compute_risk_level(
    n_critical: int,
    n_high: int,
    direction: str,
    resonance_amplitude: float = 0.0,
    convergent_paths: int = 0,
    changes: list = None,
    archiviste_boost: int = 0,
) -> str:
    """Calcul unifié du risk_level — delta engine + résonance + corrélations + régime + Archiviste.

    V2: Intègre les corrélations laggées (anticipation) et le régime de marché.
    V3 (III-3): Archiviste boost quand des précédents historiques confirment les patterns.
    La résonance amplifie les signaux delta existants, elle ne crée
    jamais d'alerte à partir de rien.
    """
    effective_critical = n_critical
    effective_high = n_high

    # ── 0. III-3: Archiviste boost (précédents historiques confirment) ──
    if archiviste_boost > 0:
        effective_high += archiviste_boost
        logger.info('[OMEGA:III-3] Archiviste boost +%d effective_high', archiviste_boost)

    # ── 1. Résonance (existant) ──
    if resonance_amplitude > 0.7 and convergent_paths >= 3:
        effective_critical += 1
    elif resonance_amplitude > 0.5 and direction == 'ESCALATING':
        effective_high += 2

    # ── 2. V2: Corrélations laggées — détection de propagation anticipée ──
    correlations = _get_correlation_context()
    if correlations and changes:
        # Métriques qui ont bougé significativement VERS LE RISQUE (règle O0) ; une baisse du VIX n'annonce pas un risque
        moved_keys, moved = {}, set()
        for c in (changes if isinstance(changes, list) else []):
            d = c.to_dict() if isinstance(c, OmegaEntry) else c
            if not isinstance(d, dict):
                continue
            key = d.get('key', '')
            if d.get('severity', 'stable') in ('critical', 'high', 'moderate'):
                moved.add(key)
                if toward_risk(d):
                    moved_keys[key] = d.get('severity')

        # Une métrique de risque qui n'a pas encore bougé et suit la première (rho > 0) la suivra vers le risque ; une
        # corrélation négative annonce l'inverse (audit du 31/10/2026 : le signe était ignoré)
        anticipation_signals = 0
        for (key_a, key_b), corr_info in correlations.items():
            lag = corr_info.get('lag_days', 0)
            rho = corr_info.get('rho', 0)
            if lag <= 0 or rho <= 0.6:
                continue  # seules les corrélations positives et retardées annoncent le même sens
            for mover, follower in ((key_a, key_b), (key_b, key_a)):
                if mover in moved_keys and follower not in moved and follower in RISK_KEYS:
                    anticipation_signals += 1
                    logger.info('[OMEGA:V2] Anticipation: %s moved (%s) → %s expected in %dd (rho=%.2f)',
                                mover, moved_keys[mover], follower, lag, rho)
                    break

        # Signaux d'anticipation amplifient la vigilance (le seuil le plus haut d'abord : avant le 31/10/2026, la
        # branche « 5 et plus » venait après « 3 et plus » et n'était jamais atteinte)
        if anticipation_signals >= 5:
            effective_critical += 1
            logger.info('[OMEGA:V2] %d anticipation signals → +1 effective_critical', anticipation_signals)
        elif anticipation_signals >= 3:
            effective_high += 1
            logger.info('[OMEGA:V2] %d anticipation signals → +1 effective_high', anticipation_signals)

    # ── 3. V2: Régime de marché — modulation du verdict final ──
    regime = _get_market_regime()
    regime_name = regime.get('regime', 'unknown')

    # En risk-off, un niveau ELEVATED devient HIGH (vigilance accrue)
    risk_off_boost = (regime_name == 'risk-off')

    # ── Verdict final ──
    if effective_critical >= 3 or (direction == 'ESCALATING' and effective_critical >= 1):
        return 'CRITICAL'
    elif effective_critical >= 1 or effective_high >= 3 or direction == 'ESCALATING':
        return 'HIGH'
    elif effective_high >= 1:
        # V2: En risk-off, ELEVATED → HIGH (le marché est déjà fragile)
        if risk_off_boost and effective_high >= 2:
            logger.info('[OMEGA:V2] Risk-off regime upgrade: ELEVATED → HIGH')
            return 'HIGH'
        return 'ELEVATED'
    return 'STABLE'


# ─── III-3 : Validation Archiviste ──────────────────────────────────────────

# Mapping métrique OMEGA → keywords/crisis_type pour interroger l'Archiviste
_METRIC_TO_ARCHIVISTE = {
    # Financier
    'vix':               {'keywords': ['volatility', 'VIX', 'fear'],        'crisis_type': 'financial'},
    'gold':              {'keywords': ['gold', 'safe haven', 'refuge'],     'crisis_type': 'financial', 'asset_class': 'gold'},
    'brent':             {'keywords': ['oil', 'brent', 'energy'],           'crisis_type': 'energy',    'asset_class': 'oil'},
    'wti':               {'keywords': ['oil', 'WTI', 'crude'],             'crisis_type': 'energy',    'asset_class': 'oil'},
    'natgas':            {'keywords': ['gas', 'natural gas', 'energy'],     'crisis_type': 'energy',    'asset_class': 'gas'},
    '10y_yield':         {'keywords': ['yield', 'treasury', 'bonds'],       'crisis_type': 'financial', 'asset_class': 'bonds'},
    'sp500':             {'keywords': ['equity', 'S&P', 'stock market'],    'crisis_type': 'financial', 'asset_class': 'equity'},
    'btc':               {'keywords': ['bitcoin', 'crypto'],                'crisis_type': 'financial', 'asset_class': 'crypto'},
    'usd_index':         {'keywords': ['dollar', 'USD', 'currency'],        'crisis_type': 'financial'},
    'copper':            {'keywords': ['copper', 'industrial', 'metal'],    'crisis_type': 'economic',  'asset_class': 'commodities'},
    # Géopolitique
    'conflict_events':   {'keywords': ['conflict', 'war', 'military'],      'crisis_type': 'geopolitical'},
    'conflict_fatalities': {'keywords': ['casualties', 'fatalities', 'war'],'crisis_type': 'geopolitical'},
    'earthquake_count':  {'keywords': ['earthquake', 'seismic', 'natural disaster'], 'crisis_type': 'natural'},
    'thermal_world_24h': {'keywords': ['fire', 'thermal', 'wildfire'],      'crisis_type': 'environmental'},
    'sanctions_entries': {'keywords': ['sanctions', 'embargo', 'trade war'],'crisis_type': 'geopolitical'},
    'cyber_threats':     {'keywords': ['cyber', 'attack', 'vulnerability'], 'crisis_type': 'cyber'},
    'travel_warnings':   {'keywords': ['travel', 'advisory', 'instability'],'crisis_type': 'geopolitical'},
    'flux_alerts':       {'keywords': ['supply chain', 'strategic', 'dependency'], 'crisis_type': 'economic'},
    'sentiment_negative': {'keywords': ['sentiment', 'negative', 'crisis'], 'crisis_type': 'financial'},
}


# Equivalents francais des mots-cles ci-dessus : les chaines de l'Archiviste
# (mecanismes de Boyer, crises historiques) sont redigees en francais, et
# « oil » ne trouvait ni le choc petrolier de 1973 ni l'OPEP.
_METRIC_ANALOGUE_TERMS_FR = {
    'vix':                 ['volatilite', 'panique'],
    'gold':                ['valeur refuge', 'flight to safety'],
    'brent':               ['petrole', 'OPEP', 'brut'],
    'wti':                 ['petrole', 'OPEP', 'brut'],
    'natgas':              ['gaz'],
    '10y_yield':           ['taux', 'obligations', 'obligataire'],
    'sp500':               ['bourse', 'krach', 'actions'],
    'btc':                 ['crypto'],
    'usd_index':           ['dollar', 'dedollarisation'],
    'copper':              ['cuivre', 'metaux', 'mineraux'],
    'conflict_events':     ['guerre', 'militaire', 'escalade', 'conflit'],
    'conflict_fatalities': ['guerre', 'victimes'],
    'earthquake_count':    ['seisme', 'catastrophe naturelle'],
    'thermal_world_24h':   ['incendie', 'secheresse'],
    'sanctions_entries':   ['sanctions', 'embargo'],
    'cyber_threats':       ['cyber'],
    'travel_warnings':     ['instabilite'],
    'flux_alerts':         ['approvisionnement', 'dependance', 'chaines logistiques'],
    'sentiment_negative':  ['panique', 'confiance'],
}


def _is_documented_chain(chain: dict) -> bool:
    """Une analogie s'appuie sur une chaine documentee (crise historique, mecanisme
    de Boyer, chaine operationnelle), pas sur une correlation promue par OMEGA
    ni sur une autre analogie."""
    return (chain.get('source_type') != 'analogy'
            and not str(chain.get('mechanism', '')).startswith('omega_resonance:'))


def _find_analogue(db, metric_key: str) -> Optional[dict]:
    """Chaine documentee la plus pertinente, puis la plus fiable, rattachee a la metrique."""
    mapping = _METRIC_TO_ARCHIVISTE.get(metric_key, {})
    terms = list(mapping.get('keywords', [])) + _METRIC_ANALOGUE_TERMS_FR.get(metric_key, [])
    found, hits = {}, {}
    for term in terms:
        for c in db.search_causal_chains(cause_keyword=term, min_confidence=0.3, limit=10,
                                         exclude_source_types=['analogy']):
            if _is_documented_chain(c):
                found.setdefault(c['chain_id'], c)
                hits[c['chain_id']] = hits.get(c['chain_id'], 0) + 1
    if not found:
        return None
    # Pertinence d'abord (termes de la metrique retrouves), puis fiabilite
    return max(found.values(),
               key=lambda c: (hits[c['chain_id']], c.get('reliability', 0),
                              c.get('source_type') == 'historical'))


def _search_precedent_documents(db, metric_key: str, limit: int = 5) -> list:
    """Sections des documents ingeres (PDF historiques, archives) qui documentent la metrique.

    La recherche passait les mots-cles anglais bruts (« oil », « brent ») au champ
    des categories et des valeurs que l'Archiviste n'emploie pas (crise « energy »,
    actif « oil », « gas », « bonds ») : elle ne trouvait jamais rien.

    Deux cercles, dans les categories de l'Archiviste :
      1. precedents directs : le terme francais le plus precis de la metrique
         (« petrole ») dans le texte, parmi les sections de sa classe d'actifs ;
      2. domaine : les sections de la meme categorie (« commodities »), car une
         variation se propage a tout son domaine (Brent → diesel → fret →
         logistique alimentaire). Chaque section porte 'precedent' = 'direct'
         ou 'domain'.
    """
    from Flask.archiviste_v4.core.document_ingester import classify_terms
    mapping = _METRIC_TO_ARCHIVISTE.get(metric_key, {})
    fr_terms = _METRIC_ANALOGUE_TERMS_FR.get(metric_key, [])
    candidates = fr_terms or list(mapping.get('keywords', []))
    if not candidates:
        return []
    profile = classify_terms(list(mapping.get('keywords', [])) + fr_terms)
    asset = profile['asset_classes'][0] if profile['asset_classes'] else None
    docs = db.search_documents(query=candidates[0], asset_class=asset, limit=limit)
    for d in docs:
        d['precedent'] = 'direct'
    if len(docs) < limit and (profile['keywords'] or asset):
        seen = {(d.get('source_file'), d.get('page'), d.get('section_title')) for d in docs}
        for d in db.search_documents(keywords=profile['keywords'] or None, asset_class=asset,
                                     limit=limit * 2):
            if (d.get('source_file'), d.get('page'), d.get('section_title')) in seen:
                continue
            d['precedent'] = 'domain'
            docs.append(d)
            if len(docs) >= limit:
                break
    return docs


def _chain_summary(chain: dict) -> dict:
    return {
        'chain_id': chain.get('chain_id', ''),
        'cause': chain.get('cause', ''),
        'effect': chain.get('effect', ''),
        'mechanism': chain.get('mechanism', ''),
        'source_type': chain.get('source_type', ''),
        'confidence': chain.get('confidence', 0),
        'reliability': chain.get('reliability', chain.get('confidence', 0)),
        'keywords': chain.get('keywords', []),
        'asset_classes': chain.get('asset_classes', []),
        'historical_examples': chain.get('historical_examples', []),
    }


def _extract_significant_metrics(changes: list) -> list:
    """Extrait les métriques significatives (moderate+) avec mapping Archiviste."""
    return [(key, sev) for key, sev, _ in _significant_changes(changes)]


def _significant_changes(changes: list) -> list:
    """[(key, severity, variation)] des métriques significatives ayant un mapping Archiviste."""
    significant = []
    for c in (changes if isinstance(changes, list) else []):
        if isinstance(c, dict):
            data = c
        elif hasattr(c, 'to_dict'):
            data = c.to_dict()
        else:
            continue
        key, sev = data.get('key', ''), data.get('severity', 'stable')
        if sev in ('critical', 'high', 'moderate') and key in _METRIC_TO_ARCHIVISTE:
            significant.append((key, sev, {
                'label': data.get('label', key),
                'pct_change': data.get('pct_change'),
                'abs_change': data.get('abs_change'),
                'current': data.get('current'),
                'type': data.get('type', data.get('metric_type')),
                'toward_risk': toward_risk(data),
            }))
    return significant


EXTERNAL_PRECEDENT_KEY_PREFIX = 'omega:archiviste:external:'
EXTERNAL_PRECEDENT_TTL = 172800  # 48h


def validate_with_archiviste(changes: list, direction: str) -> dict:
    """III-3 : Interroge l'Archiviste pour valider les patterns détectés par OMEGA.

    Deux niveaux :
    1. SQLite local (PDFs SOURCES/) — synchrone, immédiat
    2. Cache Redis des recherches externes (7 APIs) — peuplé par Celery async

    Pour chaque métrique significative (moderate+), cherche des précédents
    documentaires et des chaînes causales connues. Un précédent trouvé booste
    la confiance, aucun précédent flag un "pattern inédit".

    Returns:
        {
            'precedents_found': int,
            'novel_patterns': int,
            'archiviste_boost': int,
            'external_hits': int,
            'details': [...]
        }
    """
    try:
        from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4 as ArchivisteDatabase
    except ImportError:
        logger.debug('[OMEGA:III-3] Archiviste import unavailable')
        return {'precedents_found': 0, 'novel_patterns': 0, 'archiviste_boost': 0,
                'external_hits': 0, 'details': []}

    significant = _significant_changes(changes)

    if not significant:
        return {'precedents_found': 0, 'novel_patterns': 0, 'archiviste_boost': 0,
                'external_hits': 0, 'details': []}

    try:
        db = ArchivisteDatabase()
    except Exception as e:
        logger.debug('[OMEGA:III-3] Archiviste DB init error: %s', e)
        return {'precedents_found': 0, 'novel_patterns': 0, 'archiviste_boost': 0,
                'external_hits': 0, 'details': []}

    # Lire le cache externe Redis (peuplé par Celery task)
    external_cache = {}
    try:
        from Flask.utils.redis_cache import redis_get
        for key, _sev, _var in significant:     # avant (31/10/2026) : « key, _sev » échouait, le cache n'était jamais lu
            cached = redis_get(f'{EXTERNAL_PRECEDENT_KEY_PREFIX}{key}')
            if cached and isinstance(cached, dict):
                external_cache[key] = cached
    except Exception:
        pass

    precedents_found = 0
    novel_patterns = 0
    external_hits = 0
    details = []

    for key, severity, variation in significant:
        mapping = _METRIC_TO_ARCHIVISTE[key]
        kw_list = mapping.get('keywords', [])

        # Niveau 1 : SQLite local (PDFs SOURCES/)
        docs = _search_precedent_documents(db, key)
        # Les chaines « analogie » sont elles-memes nees de III-3 : on ne cherche
        # les precedents que parmi les chaines historiques, semees et decouvertes.
        chains = db.search_causal_chains(
            cause_keyword=kw_list[0] if kw_list else key,
            min_confidence=0.3,
            limit=5,
            exclude_source_types=['analogy'],
        )

        # Analogue documente (crise historique, mecanisme de Boyer) pour la chaine
        # actuelle qui sera integree au graphe (voir record_analogy_chains)
        analogue = _find_analogue(db, key)

        # Niveau 2 : Cache externe (7 APIs via Celery)
        ext = external_cache.get(key, {})
        ext_count = ext.get('total_results', 0)
        ext_sources = ext.get('sources', [])

        local_total = len(docs) + len(chains)
        combined_total = local_total + ext_count + (1 if analogue and not chains else 0)

        detail = {
            'metric': key,
            'severity': severity,
            'variation': variation,
            'local_documents': len(docs),
            'local_documents_direct': sum(1 for d in docs if d.get('precedent') == 'direct'),
            'causal_chains': len(chains),
            'external_results': ext_count,
            'external_sources': ext_sources,
        }

        if combined_total > 0:
            precedents_found += 1
            detail['status'] = 'precedent_found'
            if ext_count > 0:
                external_hits += 1
            if chains:
                detail['best_chain'] = _chain_summary(chains[0])
            if analogue:
                detail['analogue'] = _chain_summary(analogue)
            logger.info('[OMEGA:III-3] %s (%s): %d local + %d ext — PRECEDENT',
                        key, severity, local_total, ext_count)
        else:
            novel_patterns += 1
            detail['status'] = 'novel_pattern'
            logger.info('[OMEGA:III-3] %s (%s): aucun précédent — PATTERN INÉDIT',
                        key, severity)

        details.append(detail)

    # Calcul du boost : des précédents confirment un mouvement VERS LE RISQUE (règle O0). Avant (31/10/2026), tout
    # mouvement fort comptait : une chute du VIX avec un précédent montait le niveau de risque
    # 2+ précédents critical/high → +1 ; confirmés par des sources externes → +1 supplémentaire
    risky = [d for d in details if d['status'] == 'precedent_found' and d['severity'] in ('critical', 'high')
             and (d.get('variation') or {}).get('toward_risk')]
    critical_or_high_with_precedent = len(risky)
    external_risky = sum(1 for d in risky if d.get('external_results', 0) > 0)
    archiviste_boost = 0
    if critical_or_high_with_precedent >= 2:
        archiviste_boost = 1
    if external_risky >= 2 and critical_or_high_with_precedent >= 1:
        archiviste_boost += 1  # double confirmation locale + externe

    if archiviste_boost:
        logger.info('[OMEGA:III-3] %d précédents critical/high, %d externes → boost +%d',
                    critical_or_high_with_precedent, external_hits, archiviste_boost)

    if novel_patterns and not precedents_found:
        logger.warning('[OMEGA:III-3] ATTENTION: %d patterns inédits sans aucun précédent historique',
                       novel_patterns)

    return {
        'precedents_found': precedents_found,
        'novel_patterns': novel_patterns,
        'archiviste_boost': archiviste_boost,
        'external_hits': external_hits,
        'details': details,
    }


# Chaines actuelles nees d'une analogie (III-3 complete)
ANALOGY_EXPIRY_DAYS = 14   # sans nouvelle confirmation (inertie evenementielle, facteurs inconnus)
ANALOGY_SEVERITY_WEIGHT = {'critical': 1.0, 'high': 0.8, 'moderate': 0.6}


def analogy_chain_id(metric_key: str, analogue_chain_id: str) -> str:
    return 'analogy_' + hashlib.md5(f'{metric_key}:{analogue_chain_id}'.encode()).hexdigest()[:12]


def _metric_label(metric_key: str) -> str:
    for key, label, *_ in NUMERIC_METRICS + COUNT_METRICS:
        if key == metric_key:
            return label
    return metric_key


def _describe_variation(metric_key: str, severity: str, variation: dict) -> str:
    variation = variation or {}
    label = variation.get('label') or _metric_label(metric_key)
    if variation.get('type') == 'count' and variation.get('abs_change') is not None:
        change = f"{variation['abs_change']:+g}"
    elif variation.get('pct_change') is not None:
        change = f"{variation['pct_change']:+.1f} %"
    else:
        change = 'variation'
    return f"{label} : {change} (OMEGA, {severity})"


def record_analogy_chains(validation: dict, db=None, now=None) -> list:
    """III-3 complete : chaque precedent trouve devient une chaine causale ACTUELLE.

    L'Archiviste a reconnu, pour une variation OMEGA significative, une chaine
    documentee (crise historique, mecanisme de Boyer, chaine operationnelle ;
    jamais une simple correlation promue). On l'integre au present :
      cause    = la variation observee (noeud de la metrique dans le graphe)
      effet    = l'effet de la chaine analogue, etudiee dans ses consequences
      lien     = 'causal_historical' vers l'analogue (heritage historique)
      confiance = fiabilite de l'analogue x poids de la severite
    La chaine expire apres ANALOGY_EXPIRY_DAYS jours sans nouvelle confirmation ;
    chaque balayage qui retrouve le meme precedent la reconfirme.

    Returns: liste des chaines enregistrees (dict).
    """
    from datetime import datetime, timedelta
    now = now or datetime.now()
    details = (validation or {}).get('details') or []
    candidates = [d for d in details
                  if d.get('status') == 'precedent_found'
                  and (d.get('analogue') or {}).get('chain_id')]
    if not candidates:
        return []
    if db is None:
        try:
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
            db = ArchivisteDatabaseV4()
        except Exception as e:
            logger.debug('[OMEGA:III-3] Archiviste indisponible pour les analogies: %s', e)
            return []

    recorded = []
    for d in candidates:
        analogue = d['analogue']
        metric, severity = d['metric'], d.get('severity', 'moderate')
        reliability = float(analogue.get('reliability') or analogue.get('confidence') or 0.0)
        confidence = round(min(0.99, reliability * ANALOGY_SEVERITY_WEIGHT.get(severity, 0.6)), 3)
        mapping = _METRIC_TO_ARCHIVISTE.get(metric, {})
        chain = {
            'chain_id': analogy_chain_id(metric, analogue['chain_id']),
            'cause': _describe_variation(metric, severity, d.get('variation')),
            'effect': analogue.get('effect', ''),
            'mechanism': analogue.get('mechanism', ''),
            'confidence': confidence,
            'source_type': 'analogy',
            'source_document': f"analogy:{analogue['chain_id']}",
            'keywords': list(dict.fromkeys(list(mapping.get('keywords', []))
                                           + list(analogue.get('keywords') or [])))[:15],
            'asset_classes': analogue.get('asset_classes') or [],
            'historical_examples': [{
                'description': (f"Analogie avec : {analogue.get('cause', '')} → {analogue.get('effect', '')} "
                                f"(fiabilite {reliability:.0%})"),
                'year': (re.search(r'(1[89]\d{2}|20\d{2})', analogue['chain_id']) or [''])[0],
                'analogue_chain_id': analogue['chain_id'],
                'analogue_source_type': analogue.get('source_type', ''),
                'analogue_cause': analogue.get('cause', ''),
                'analogue_effect': analogue.get('effect', ''),
                'analogue_reliability': round(reliability, 3),
                'analogue_examples': analogue.get('historical_examples') or [],
                'metric': metric,
                'severity': severity,
                'variation': d.get('variation') or {},
                'local_documents': d.get('local_documents', 0),
                'external_results': d.get('external_results', 0),
                'external_sources': d.get('external_sources', []),
                'last_confirmed': now.isoformat(),
            }],
            'expires_at': (now + timedelta(days=ANALOGY_EXPIRY_DAYS)).isoformat(),
        }
        try:
            if db.save_causal_chain(chain):
                recorded.append(chain)
        except Exception as e:
            logger.debug('[OMEGA:III-3] Enregistrement analogie %s: %s', chain['chain_id'], e)
    if recorded:
        logger.info('[OMEGA:III-3] %d chaine(s) actuelle(s) par analogie (%s)', len(recorded),
                    ', '.join(f"{c['historical_examples'][0]['metric']}~"
                              f"{c['historical_examples'][0]['analogue_chain_id']}" for c in recorded))
    return recorded


def search_external_precedents(metric_key: str, severity: str) -> dict:
    """III-3 externe : Recherche de précédents historiques via les 7 APIs Archiviste.

    Appelé par Celery task (async). Instancie les clients directement
    sans le gros orchestrateur (pas besoin de sentiment/research engine).

    Returns:
        {'total_results': int, 'sources': [...], 'articles': [...top 10...]}
    """
    import asyncio

    mapping = _METRIC_TO_ARCHIVISTE.get(metric_key)
    if not mapping:
        return {'total_results': 0, 'sources': [], 'articles': []}

    keywords_en = mapping.get('keywords', [])
    crisis_type = mapping.get('crisis_type', '')

    # Enrichir les keywords avec le type de crise
    search_keywords = keywords_en[:3]
    if crisis_type and crisis_type not in search_keywords:
        search_keywords.append(crisis_type)

    # Instancier les clients légers (pas d'orchestrateur lourd)
    clients = {}
    try:
        from Flask.archiviste_v4.clients.wayback_machine import WaybackMachineClient
        clients['wayback'] = WaybackMachineClient()
    except Exception:
        pass
    try:
        from Flask.archiviste_v4.clients.chronicling_america import ChroniclingAmericaClient
        clients['chronicling_america'] = ChroniclingAmericaClient()
    except Exception:
        pass
    try:
        from Flask.archiviste_v4.clients.wikidata_events import WikidataEventsClient
        clients['wikidata'] = WikidataEventsClient()
    except Exception:
        pass
    try:
        from Flask.archiviste_v4.clients.dbpedia_events import DBpediaEventsClient
        clients['dbpedia'] = DBpediaEventsClient()
    except Exception:
        pass
    try:
        from Flask.archiviste_v4.clients.europeana_newspapers import EuropeanaNewspapersClient
        clients['europeana'] = EuropeanaNewspapersClient()
    except Exception:
        pass
    try:
        import os
        api_key = os.getenv('GOOGLE_CUSTOM_SEARCH_API_KEY', '')
        cx = os.getenv('GOOGLE_CUSTOM_SEARCH_CX', '')
        if api_key.startswith('AIza') and cx:
            from Flask.archiviste_v4.clients.google_custom_search import GoogleCustomSearchClient
            clients['google'] = GoogleCustomSearchClient(api_key=api_key, cx=cx)
    except Exception:
        pass

    if not clients:
        logger.warning('[OMEGA:III-3:EXT] Aucun client Archiviste disponible')
        return {'total_results': 0, 'sources': [], 'articles': []}

    # Rechercher sur les 50 dernières années (précédents historiques)
    async def _search_all():
        tasks = {}
        for name, client in clients.items():
            async def _safe_search(c=client, n=name):
                try:
                    return await asyncio.wait_for(
                        c.search_by_period_theme(1970, 2026, search_keywords, max_results=10),
                        timeout=10.0,
                    )
                except asyncio.TimeoutError:
                    logger.debug('[OMEGA:III-3:EXT] %s timeout', n)
                    return []
                except Exception as e:
                    logger.debug('[OMEGA:III-3:EXT] %s error: %s', n, e)
                    return []
            tasks[name] = _safe_search()

        results = {}
        gathered = await asyncio.gather(*tasks.values(), return_exceptions=True)
        for name, res in zip(tasks.keys(), gathered):
            if isinstance(res, list):
                results[name] = res
            else:
                results[name] = []
        return results

    # Exécuter dans un event loop dédié
    try:
        loop = asyncio.new_event_loop()
        all_results = loop.run_until_complete(_search_all())
        loop.close()
    except Exception as e:
        logger.error('[OMEGA:III-3:EXT] Event loop error: %s', e)
        return {'total_results': 0, 'sources': [], 'articles': []}

    # Agréger
    all_articles = []
    active_sources = []
    for source_name, articles in all_results.items():
        if articles:
            active_sources.append(source_name)
            for art in articles:
                art['_source'] = source_name
                all_articles.append(art)

    # Trier par pertinence et garder le top 10
    all_articles.sort(key=lambda a: a.get('relevance_score', 0), reverse=True)
    top_articles = []
    for a in all_articles[:10]:
        top_articles.append({
            'title': a.get('title', '')[:200],
            'source': a.get('_source', ''),
            'year': a.get('year'),
            'relevance': a.get('relevance_score', 0),
            'url': a.get('url', ''),
        })

    total = len(all_articles)
    logger.info('[OMEGA:III-3:EXT] %s: %d résultats de %d sources (%s)',
                metric_key, total, len(active_sources), ', '.join(active_sources))

    return {
        'total_results': total,
        'sources': active_sources,
        'articles': top_articles,
        'metric': metric_key,
        'severity': severity,
        'keywords': search_keywords,
    }


# ─── III-4 : Seuils adaptatifs ──────────────────────────────────────────────

ADAPTIVE_THRESHOLDS_KEY = 'omega:adaptive_thresholds'
ADAPTIVE_THRESHOLDS_TTL = 604800  # 7 jours


def recalibrate_thresholds() -> dict:
    """III-4 : Recalcule les seuils OMEGA en fonction du hit rate.

    Logique :
    - miss_rate élevé → seuils relevés (moins de faux positifs)
    - hit_rate élevé → seuils maintenus ou légèrement abaissés
    - threshold_adaptatif = base * (1 + miss_rate * 0.5)

    Les seuils adaptatifs sont stockés dans Redis et overlayent
    omega_thresholds.json sans le modifier.

    Returns:
        {'thresholds': {key: value}, 'miss_rate': float, 'adjustments': int}
    """
    from Flask.utils.redis_cache import redis_get, redis_set as _redis_set

    # Lire le hit rate actuel
    accuracy = redis_get(ALERT_ACCURACY_KEY)
    if not accuracy or not isinstance(accuracy, dict):
        logger.info('[OMEGA:III-4] Pas de données hit rate — seuils statiques maintenus')
        return {'thresholds': {}, 'miss_rate': 0.0, 'adjustments': 0}

    total = accuracy.get('total', 0)
    if total < 5:
        logger.info('[OMEGA:III-4] Seulement %d évaluations — pas assez pour calibrer', total)
        return {'thresholds': {}, 'miss_rate': 0.0, 'adjustments': 0}

    hit_rate = accuracy.get('hit_rate', 0.5)
    miss_rate = accuracy.get('misses', 0) / max(total, 1)

    # Charger les seuils de base
    base_thresholds = load_configured_thresholds()
    if not base_thresholds:
        # Fallback: construire depuis les constantes
        base_thresholds = {}
        for key, _, threshold, _, _pol in NUMERIC_METRICS:
            base_thresholds[key] = threshold
        for key, _, threshold, _pol in COUNT_METRICS:
            base_thresholds[key] = threshold

    # Calcul adaptatif
    adaptive = {}
    adjustments = 0
    for key, base_val in base_thresholds.items():
        # miss_rate 0.0 → multiplicateur 1.0 (pas de changement)
        # miss_rate 0.5 → multiplicateur 1.25 (seuils +25%)
        # miss_rate 1.0 → multiplicateur 1.5 (seuils +50%)
        multiplier = 1.0 + miss_rate * 0.5

        # hit_rate > 0.8 → légère réduction pour ne pas rater de vrais signaux
        if hit_rate > 0.8:
            multiplier *= 0.95

        new_val = round(base_val * multiplier, 2)
        if new_val != base_val:
            adjustments += 1
        adaptive[key] = new_val

    # Stocker dans Redis
    result = {
        'thresholds': adaptive,
        'miss_rate': round(miss_rate, 3),
        'hit_rate': round(hit_rate, 3),
        'total_evaluated': total,
        'adjustments': adjustments,
        'calibrated_at': __import__('datetime').datetime.utcnow().isoformat(),
    }

    try:
        _redis_set(ADAPTIVE_THRESHOLDS_KEY, result, ADAPTIVE_THRESHOLDS_TTL)
        logger.info('[OMEGA:III-4] Seuils recalibrés: %d ajustements (miss_rate=%.1f%%, hit_rate=%.1f%%)',
                    adjustments, miss_rate * 100, hit_rate * 100)
    except Exception as e:
        logger.warning('[OMEGA:III-4] Erreur stockage seuils adaptatifs: %s', e)

    return result


def get_adaptive_threshold(metric_key: str, metric_type: str = 'numeric') -> float:
    """Retourne le seuil adaptatif si disponible, sinon le seuil statique."""
    try:
        from Flask.utils.redis_cache import redis_get
        adaptive = redis_get(ADAPTIVE_THRESHOLDS_KEY)
        if adaptive and isinstance(adaptive, dict):
            thresholds = adaptive.get('thresholds', {})
            if metric_key in thresholds:
                return thresholds[metric_key]
    except Exception:
        pass
    # Fallback seuil statique
    return get_threshold(metric_key, metric_type)


# ─── Hit Rate : précision des alertes ESCALATING ────────────────────────────

ESCALATION_LOG_KEY = 'omega:escalation_log'
ESCALATION_LOG_MAX = 200
ESCALATION_LOG_TTL = 2592000  # 30 jours
ALERT_ACCURACY_KEY = 'omega:alert_accuracy'
ALERT_ACCURACY_TTL = 604800   # 7 jours
HIT_RATE_EVAL_DELAY_H = 24   # Evaluer 24h après l'alerte

# Métriques de risque surveillées pour la confirmation
_RISK_CONFIRMATION_KEYS = [
    'vix', 'conflict_events', 'conflict_fatalities',
    'thermal_world_24h', 'weak_signals', 'sentiment_negative',
    'brent', 'gold', '10y_yield',
]


def log_escalation_event(direction: str, risk_level: str,
                         snapshot: dict, trigger_metrics: dict = None):
    """Enregistre un événement ESCALATING dans Redis pour évaluation future.

    Args:
        direction: 'ESCALATING'
        risk_level: 'HIGH' ou 'CRITICAL'
        snapshot: snapshot complet des métriques au moment de l'alerte
        trigger_metrics: dict des métriques qui ont déclenché l'alerte
    """
    from Flask.utils.redis_cache import redis_conn
    from datetime import datetime
    import json as _json

    r = redis_conn()
    if not r:
        return

    event = {
        'timestamp': datetime.utcnow().isoformat(),
        'direction': direction,
        'risk_level': risk_level,
        'trigger_metrics': trigger_metrics or {},
        'snapshot': {k: v for k, v in snapshot.items()
                     if k in _RISK_CONFIRMATION_KEYS and isinstance(v, (int, float))},
    }

    try:
        r.lpush(ESCALATION_LOG_KEY, _json.dumps(event))
        r.ltrim(ESCALATION_LOG_KEY, 0, ESCALATION_LOG_MAX - 1)
        r.expire(ESCALATION_LOG_KEY, ESCALATION_LOG_TTL)
        logger.info('[OMEGA:HITRATE] Escalation logged: %s %s', direction, risk_level)
    except Exception as e:
        logger.warning('[OMEGA:HITRATE] Log error: %s', e)


def evaluate_hit_rate() -> dict:
    """Evalue la précision des alertes ESCALATING passées.

    Pour chaque alerte >24h, compare le snapshot au moment de l'alerte
    avec le snapshot actuel. Si les métriques de risque se sont effectivement
    dégradées → hit. Si stables ou améliorées → miss.

    Returns:
        dict avec total, hits, misses, partial, hit_rate, recent
    """
    from Flask.utils.redis_cache import redis_conn, redis_get
    from datetime import datetime
    import json as _json

    r = redis_conn()
    if not r:
        return {'total': 0, 'hits': 0, 'misses': 0, 'partial': 0,
                'hit_rate': 0.0, 'evaluated_at': datetime.utcnow().isoformat()}

    # Lire toutes les entrées du log
    try:
        raw_entries = r.lrange(ESCALATION_LOG_KEY, 0, -1)
    except Exception:
        raw_entries = []

    if not raw_entries:
        return {'total': 0, 'hits': 0, 'misses': 0, 'partial': 0,
                'hit_rate': 0.0, 'evaluated_at': datetime.utcnow().isoformat()}

    # Snapshot actuel depuis omega:latest
    current = redis_get('omega:latest')
    if not current or not isinstance(current, dict):
        return {'total': 0, 'hits': 0, 'misses': 0, 'partial': 0,
                'hit_rate': 0.0, 'evaluated_at': datetime.utcnow().isoformat(),
                'error': 'no_current_snapshot'}

    # Extraire les valeurs actuelles des métriques de risque
    current_snapshot = {}
    # omega:latest stocke les métriques dans 'changes' (list de dicts) ou directement
    changes = current.get('changes', [])
    if isinstance(changes, list):
        for c in changes:
            if isinstance(c, dict) and c.get('key'):
                current_snapshot[c['key']] = c.get('current', 0)
    # Fallback : métriques directes dans le snapshot
    for k in _RISK_CONFIRMATION_KEYS:
        if k not in current_snapshot and k in current:
            val = current[k]
            if isinstance(val, (int, float)):
                current_snapshot[k] = val

    now = datetime.utcnow()
    hits, misses, partial_count = 0, 0, 0
    recent = []

    for raw in raw_entries:
        try:
            event = _json.loads(raw)
        except Exception:
            continue

        ts_str = event.get('timestamp', '')
        try:
            ts = datetime.fromisoformat(ts_str)
        except (ValueError, TypeError):
            continue

        # Ne pas évaluer les alertes de moins de 24h
        age_hours = (now - ts).total_seconds() / 3600
        if age_hours < HIT_RATE_EVAL_DELAY_H:
            continue

        alert_snapshot = event.get('snapshot', {})
        if not alert_snapshot:
            continue

        # Comparer : compter combien de métriques de risque ont empiré
        worsened = 0
        improved = 0
        compared = 0
        reasons = []

        for key in _RISK_CONFIRMATION_KEYS:
            alert_val = alert_snapshot.get(key)
            current_val = current_snapshot.get(key)
            if alert_val is None or current_val is None:
                continue
            compared += 1

            # Pour les métriques 'risk' (VIX, conflits...) : hausse = empiré
            # Pour gold : hausse = fuite vers valeur refuge = confirmation tension
            diff_pct = ((current_val - alert_val) / max(abs(alert_val), 0.01)) * 100

            if abs(diff_pct) < 1.0:
                continue  # Pas de changement significatif

            if diff_pct > 0:
                worsened += 1
                reasons.append(f'{key} +{diff_pct:.1f}%')
            else:
                improved += 1

        if compared == 0:
            continue

        # Classification
        if worsened >= 2 and worsened > improved:
            outcome = 'hit'
            hits += 1
        elif improved >= 2 and improved > worsened:
            outcome = 'miss'
            misses += 1
        else:
            outcome = 'partial'
            partial_count += 1

        recent.append({
            'timestamp': ts_str,
            'risk_level': event.get('risk_level', '?'),
            'outcome': outcome,
            'reason': '; '.join(reasons[:3]) if reasons else 'stable',
            'age_hours': round(age_hours, 1),
        })

    total = hits + misses + partial_count
    hit_rate = hits / max(total, 1)

    result = {
        'total': total,
        'hits': hits,
        'misses': misses,
        'partial': partial_count,
        'hit_rate': round(hit_rate, 3),
        'evaluated_at': now.isoformat(),
        'recent': recent[-20:],  # 20 derniers
    }

    # Stocker dans Redis
    try:
        from Flask.utils.redis_cache import redis_set
        redis_set(ALERT_ACCURACY_KEY, result, ALERT_ACCURACY_TTL)
    except Exception as e:
        logger.warning('[OMEGA:HITRATE] Store error: %s', e)

    logger.info('[OMEGA:HITRATE] Evaluated %d alerts: %d hits, %d misses, %d partial (%.1f%%)',
                total, hits, misses, partial_count, hit_rate * 100)

    return result
