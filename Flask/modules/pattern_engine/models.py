"""
Flask/modules/pattern_engine/models.py
Constantes, types de patterns et specification du vecteur de features
pour le Causal Pattern Engine.
"""

# ============================================================================
# FEATURE VECTOR — 25 dimensions normalisees 0-1, None = non mesurée (v2)
# Dimensions 0-19 : signaux originaux (18-19 redéfinies en v2 : écarts à la tendance au lieu de niveaux de prix)
# Dimensions 20-24 : extension Pensee8 (2026-07-19 ; 20-21 redéfinies en v2)
# ============================================================================

FEATURE_VECTOR_SPEC = [
    # (nom, min, max)
    # ── Dimensions originales (0-19) ──
    ('bed_score', 0, 100),
    ('icr_fr', 95, 115),
    ('icr_us', 95, 115),
    ('carry_score', 0, 100),
    ('cascade_score', 0, 100),
    ('correlation_spy_tlt', -1, 1),
    ('lsi_score', 0, 100),
    ('breadth_score', 0, 100),
    ('refuge_score', 0, 100),
    ('hhi_score', 0, 100),
    ('fng_score', 0, 100),
    ('energy_risk', 0, 100),
    ('vix_value', 10, 80),
    ('spy_change_pct', -10, 10),
    ('yield_10y', 0, 8),
    ('yield_2y', 0, 8),
    ('omega_resonance', 0, 1),
    ('omega_critical_count', 0, 32),
    # v2 : écart en % à la moyenne des 200 dernières séances (archive des prix). Les niveaux bruts de la v1 (or entre
    # 1 500 et 3 500 $, BTC, SOX, « BDI » entre 500 et 5 000 alors que la clé contient l'ETF BDRY à ~10 $) saturaient :
    # dimensions constantes, donc ressemblance fabriquée, et incomparables d'une époque à l'autre (amorçage depuis 1998).
    ('gold_trend_gap', -15, 15),
    ('btc_trend_gap', -50, 50),
    # ── Extension Pensee8 (20-24) ──
    ('sox_trend_gap', -30, 30),           # SOXX (ETF semi-conducteurs) contre sa moyenne 200 séances
    ('bdi_change_5d', -20, 20),           # BDRY (vrac sec) : variation sur 5 séances
    ('per_forward_spread', 0, 20),        # PER NASDAQ - PER Forward (divergence valorisation)
    ('gold_rate_correlation', -1, 1),     # Correlation rolling 30j Or vs 10Y yield
    ('sector_rotation_score', 0, 100),    # Score rotation tech → defensives
]

FEATURE_DIM = len(FEATURE_VECTOR_SPEC)  # 25
FEATURE_DIM_LEGACY = 20  # pour backward-compat avec anciens vecteurs

# Version du moteur (audit du 16/10/2026, P1 ; refonte du 17/10/2026). v1 : lectures fausses, valeurs manquantes
# remplacées par 0,5, suites mesurées le jour du contrôle, validations factices ; ses photographies, chaînes et modèles
# sont conservés mais marqués « hérités » et exclus des modèles et des injections. v2 : lectures justes, dimensions non
# mesurées masquées (None), ressemblance par distance masquée, suites mesurées à leur horizon dans l'archive des prix.
ENGINE_VERSION = 2

# Poids des dimensions dans la ressemblance et la couverture (dimensions Pensee8 à 0,5 pendant leur montée en charge)
DIM_WEIGHTS = [1.0] * FEATURE_DIM_LEGACY + [0.5] * (FEATURE_DIM - FEATURE_DIM_LEGACY)
MIN_COVERAGE = 0.5          # part pondérée minimale de dimensions mesurées dans les DEUX vecteurs pour comparer

# Injection d'une concordance dans OMEGA et les contextes LLM (décision du 17/10/2026 : « suspendue jusqu'à preuve »).
# Constantes fixées a priori, avant toute donnée v2.
INJECTION_MIN_SCORE = 0.70
INJECTION_MIN_CHAINS = 3
INJECTION_MIN_COVERAGE = 0.6


def normalize_feature(value, vmin, vmax):
    """Normalise une valeur entre 0 et 1 (clamp). Valeur absente ou illisible : None (avant : 0,5 « neutre »)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v or vmax == vmin:          # NaN
        return None
    return max(0.0, min(1.0, (v - vmin) / (vmax - vmin)))


def build_feature_vector(data: dict) -> list:
    """Vecteur 25D normalisé ; une dimension non mesurée vaut None (masquée dans les comparaisons)."""
    return [normalize_feature(data.get(name), vmin, vmax) for name, vmin, vmax in FEATURE_VECTOR_SPEC]


def coverage(vec, weights=None) -> float:
    """Part pondérée des dimensions mesurées."""
    weights = weights or DIM_WEIGHTS
    total = sum(weights[:len(vec)])
    return round(sum(w for v, w in zip(vec, weights) if v is not None) / total, 4) if total else 0.0


# Colonnes de l'ancien enregistreur dont la valeur par défaut, quand la source manquait, était indiscernable d'une
# mesure (OMEGA absent → résonance 0,0, compte critique 0) : elles ne sont pas reprises dans un vecteur recalculé.
_LEGACY_AMBIGUOUS = ('omega_resonance', 'omega_critical_count')
# Valeurs précises que l'ancienne chaîne écrivait faute de donnée : ICR à 100,0 sans aucune composante, variation du
# S&P à 0 % sans clôture précédente. Une vraie mesure égale est possible mais indiscernable : elle n'est pas reprise.
_LEGACY_DEFAULTS = {'icr_fr': 100.0, 'icr_us': 100.0, 'spy_change_pct': 0.0}


def legacy_feature_vector(row: dict):
    """Vecteur v2 (masqué) recalculé depuis les colonnes brutes d'une photographie v1, et sa couverture."""
    data = {k: v for k, v in (row or {}).items()
            if k not in _LEGACY_AMBIGUOUS and not (k in _LEGACY_DEFAULTS and v == _LEGACY_DEFAULTS[k])}
    vec = build_feature_vector(data)
    return vec, coverage(vec)


def pad_vector(vec, target_dim=None, pad_value=None):
    """Complète un vecteur court (ex: 20D legacy) vers target_dim ; les dimensions ajoutées sont non mesurées."""
    if target_dim is None:
        target_dim = FEATURE_DIM
    if not vec:
        return [pad_value] * target_dim
    if len(vec) >= target_dim:
        return vec[:target_dim]
    return list(vec) + [pad_value] * (target_dim - len(vec))


# ============================================================================
# PATTERN TYPES — 13 categories
# ============================================================================

PATTERN_TYPES = {
    # ── 8 types originaux ──
    'flight_to_safety': 'Fuite vers valeurs refuge (gold, bonds)',
    'bond_stress_correction': 'Correction obligataire → actions',
    'geopolitical_escalation': 'Choc geopolitique → cascade marches',
    'carry_unwind': 'Debouclage carry trade',
    'liquidity_squeeze': 'Assechement liquidite',
    'contagion_spread': 'Contagion inter-marches',
    'risk_appetite_return': 'Retour appetit pour le risque',
    'generic_stress': 'Stress non classifiable',
    # ── 5 types Pensee8 (2026-07-19) ──
    'valuation_divergence': 'Divergence PER/Forward — risque correction earnings',
    'semiconductor_rotation': 'Rotation sectorielle SOX → defensives',
    'chokepoint_disruption': 'Disruption chokepoint physique (Suez/Ormuz)',
    'infrastructure_break': 'Rupture infrastructure (cables sous-marins/latence)',
    'gold_rate_decorrelation': 'Decorrelation or/taux — signal peur systemique',
}


# ============================================================================
# TRIGGER CONDITIONS — 12 declencheurs de snapshot
# ============================================================================

TRIGGER_CONDITIONS = [
    {
        'name': 'omega_critical',
        'redis_key': 'omega:latest',
        'field': 'risk_level',
        'op': 'eq',
        'threshold': 'CRITICAL',
        'description': 'OMEGA risk level CRITICAL',
    },
    {
        'name': 'omega_escalation',
        'redis_key': 'omega:latest',
        'field': 'risk_level',
        'op': 'escalation',
        'threshold': 'HIGH',
        'prev_key': 'omega:risk_level:last',
        'description': 'OMEGA level escalade vers HIGH',
    },
    {
        'name': 'bed_spike',
        'redis_key': 'economic:bond_equity_divergence:signals',
        'field': 'score',
        'op': 'gt',
        'threshold': 45,
        'description': 'BED score > 45',
    },
    {
        'name': 'icr_divergence_fr',
        'redis_key': 'economic:icr:FR:signals',
        'field': 'divergence',
        'op': 'gt',
        'threshold': 3.0,
        'description': 'ICR divergence FR > 3.0',
    },
    {
        'name': 'icr_divergence_us',
        'redis_key': 'economic:icr:US:signals',
        'field': 'divergence',
        'op': 'gt',
        'threshold': 3.0,
        'description': 'ICR divergence US > 3.0',
    },
    {
        'name': 'carry_trade_high',
        'redis_key': 'economic:carry_trade:signals',
        'field': 'cpi.score',                    # avant : 'score' au premier niveau, jamais présent
        'op': 'gt',
        'threshold': 60,
        'description': 'Carry Trade score > 60',
    },
    {
        'name': 'cascade_high',
        'redis_key': 'economic:cascade_index:signals',
        'field': 'cci.score',
        'op': 'gt',
        'threshold': 50,
        'description': 'Cascade Index > 50',
    },
    {
        'name': 'vix_spike',
        'redis_key': 'flux:macro:fred:risk',
        'field': 'data.VIXCLS.latest_value',     # avant : 'VIX', champ inexistant
        'op': 'gt',
        'threshold': 25,
        'description': 'VIX > 25',
    },
    {
        'name': 'extreme_fear',
        'redis_key': 'economic:market_fear_greed:latest',   # avant : clé sans écrivain
        'field': 'value',
        'op': 'lt',
        'threshold': 25,
        'description': 'Fear & Greed < 25 (extreme fear)',
    },
    {
        # BSI : 0 = marché sain, 100 = concentration extrême. L'ancien déclencheur « < 30 » lisait l'échelle à l'envers.
        'name': 'breadth_stress',
        'redis_key': 'economic:breadth:signals',
        'field': 'bsi.score',
        'op': 'gt',
        'threshold': 70,
        'description': 'Market Breadth Stress > 70 (concentration extreme)',
    },
    {
        'name': 'refuge_flow_high',
        'redis_key': 'economic:refuge_flow:signals',
        'field': 'rfi.score',
        'op': 'gt',
        'threshold': 60,
        'description': 'Refuge Flow > 60',
    },
    {
        'name': 'lsi_high',
        'redis_key': 'economic:logistics_stress:signals',   # avant : clé sans écrivain
        'field': 'score',
        'op': 'gt',
        'threshold': 65,
        'description': 'LSI > 65',
    },
    # ── Triggers Pensee8 (2026-07-19) ──
    {
        'name': 'per_forward_divergence',
        'redis_key': 'economic:nasdaq:per_forward',
        'field': 'spread',
        'op': 'gt',
        'threshold': 8,
        'description': 'PER/Forward spread > 8 (valorisation tendue)',
    },
    {
        'name': 'sox_break_support',
        'redis_key': 'flux:prices:yf:sox',
        'field': 'below_ma200',
        'op': 'eq',
        'threshold': True,
        'description': 'SOX sous MA200 (signal baissier semi-conducteurs)',
    },
    {
        'name': 'bdi_spike',
        'redis_key': 'flux:macro:fred:harpex',
        'field': 'change_5d_pct',
        'op': 'gt',
        'threshold': 20,
        'description': 'BDI/HARPEX spike > 20% 5j (stress fret)',
    },
    {
        'name': 'gold_rate_decorrelation',
        'redis_key': 'economic:gold_rate_corr:30d',
        'field': 'correlation',
        'op': 'gt',
        'threshold': 0.3,
        'description': 'Correlation Or/10Y > +0.3 (rupture pattern historique)',
    },
    {
        'name': 'sector_rotation_alert',
        'redis_key': 'economic:sector_rotation:score',
        'field': 'score',
        'op': 'gt',
        'threshold': 70,
        'description': 'Rotation sectorielle tech→defensives > 70',
    },
]

# Anti-flood : delai minimum entre deux snapshots (secondes)
SNAPSHOT_COOLDOWN = 14400  # 4 heures

# Redis keys
REDIS_SNAPSHOT_LOCK = 'pattern:snapshot:lock'
REDIS_SNAPSHOT_LATEST = 'pattern:snapshot:latest'
REDIS_CONCORDANCE_LATEST = 'pattern:concordance:latest'
REDIS_TEMPLATES_INDEX = 'pattern:templates:index'
REDIS_STATS = 'pattern:stats'
