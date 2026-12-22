"""
Flask/modules/pattern_engine/snapshot_recorder.py
Collecte l'etat complet du systeme (13 signaux Quant + marches + Oracle)
et enregistre un snapshot en PostgreSQL + Redis.

v2 (audit du 16/10/2026, P1) : chaque valeur est lue là où son écrivain la publie (clé et chemin vérifiés dans le
code des tâches) ; une source absente donne None, jamais « STABLE », 0 ou « unknown » ; chaque dimension porte sa
provenance, et la photographie sa couverture.
"""

import json
import logging
import uuid
from datetime import datetime, timezone

from .market_features import trend_features
from .models import ENGINE_VERSION, REDIS_SNAPSHOT_LATEST, build_feature_vector, coverage

logger = logging.getLogger(__name__)


def _safe_float(val, default=None):
    """Convertit en float, retourne default si impossible."""
    if val is None or isinstance(val, bool):
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return f if f == f else default


def _read_redis_json(redis_conn, key):
    """Lit une cle Redis et parse le JSON. Retourne {} si absent."""
    try:
        raw = redis_conn.get(key)
        if raw:
            data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _read_redis_text(redis_conn, key):
    """Valeur texte brute (ex. omega:risk_level:last = 'HIGH') ; None si absente."""
    try:
        raw = redis_conn.get(key)
    except Exception:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8', 'replace')
    if not isinstance(raw, str):
        return None
    return raw.strip().strip('"') or None


def _path(data, dotted):
    for part in dotted.split('.'):
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


def _as_of(payload):
    for field in ('timestamp', 'computed_at', 'fetched_at', 'updated_at', 'snapshot_time'):
        if payload.get(field):
            return str(payload[field])
    return None


# (dimension, clé Redis, chemin) — lectures directes ; les autres sont calculées plus bas
_DIRECT = [
    ('bed_score', 'economic:bond_equity_divergence:signals', 'score'),
    ('carry_score', 'economic:carry_trade:signals', 'cpi.score'),
    ('cascade_score', 'economic:cascade_index:signals', 'cci.score'),
    ('lsi_score', 'economic:logistics_stress:signals', 'score'),
    ('breadth_score', 'economic:breadth:signals', 'bsi.score'),          # BSI : 100 = concentration extrême
    ('refuge_score', 'economic:refuge_flow:signals', 'rfi.score'),
    ('hhi_score', 'economic:concentration:signals', 'concentration_score.score'),
    ('fng_score', 'economic:market_fear_greed:latest', 'value'),
    ('per_forward_spread', 'economic:nasdaq:per_forward', 'spread'),
    ('gold_rate_correlation', 'economic:gold_rate_corr:30d', 'correlation'),
    ('sector_rotation_score', 'economic:sector_rotation:score', 'score'),
    ('sox_index', 'flux:prices:yf:sox', 'price'),                       # contexte brut, hors vecteur
    ('bdi_proxy', 'flux:macro:fred:harpex', 'value'),                   # ETF BDRY (vrac sec), contexte brut
]
# (dimension, clé du groupe FRED, série) — les taux sont dans la courbe, pas dans le groupe « risk »
_FRED = [('vix_value', 'flux:macro:fred:risk', 'VIXCLS'),
         ('yield_10y', 'flux:macro:fred:treasury_curve', 'DGS10'),
         ('yield_2y', 'flux:macro:fred:treasury_curve', 'DGS2')]


def _first_in(items, wanted, field='symbol'):
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get(field) in wanted:
            return item
    return None


def collect_system_state(r, archive=None, now=None):
    """
    Collecte l'etat complet du systeme depuis Redis (et l'archive des prix pour les écarts à la tendance).
    Retourne un dict avec toutes les valeurs brutes ; `_provenance` dit, pour chaque dimension, sa source, son
    statut (measured / absent) et sa date.
    """
    now = now or datetime.now(timezone.utc)
    state, prov = {}, {}

    def put(name, value, key, payload=None, status=None):
        state[name] = value
        prov[name] = {'source': key, 'status': status or ('measured' if value is not None else 'absent'),
                      'as_of': _as_of(payload) if payload and value is not None else None}

    # ── OMEGA ── (avant : « STABLE », 0 et 0,0 quand OMEGA manquait)
    # omega_sweep publie d'abord omega:latest avec un niveau provisoire « STABLE » et sans résonance, le temps de
    # reconstruire le graphe : le niveau se lit là où il est final (omega:risk_level:last, comme le Trade-Bot), et
    # l'amplitude là où la résonance l'écrit (omega:resonance:score).
    omega = _read_redis_json(r, 'omega:latest')
    level = _read_redis_text(r, 'omega:risk_level:last')
    put('omega_risk_level', level, 'omega:risk_level:last', None)
    put('omega_direction', omega.get('direction'), 'omega:latest', omega)
    put('omega_critical_count', _safe_float(omega.get('critical_count')), 'omega:latest', omega)
    put('omega_high_count', _safe_float(omega.get('high_count')), 'omega:latest', omega)
    resonance = _read_redis_json(r, 'omega:resonance:score')
    put('omega_resonance', _safe_float(resonance.get('amplitude')), 'omega:resonance:score', resonance)
    for name in ('omega_critical_count', 'omega_high_count'):
        if state[name] is not None:
            state[name] = int(state[name])

    # ── Signaux Quant Lab ──
    for name, key, path in _DIRECT:
        payload = _read_redis_json(r, key)
        put(name, _safe_float(_path(payload, path)), key, payload)

    for cc in ('FR', 'DE', 'US'):
        key = f'economic:icr:{cc}:signals'
        icr = _read_redis_json(r, key)
        # Sans aucune composante, l'ICR publie 100,0 : ce n'est pas une mesure
        measured = (_safe_float(icr.get('components_available')) or 0) > 0
        put(f'icr_{cc.lower()}', _safe_float(icr.get('icr_index')) if measured else None, key, icr)

    corr = _read_redis_json(r, 'economic:correlations:signals')
    matrix = corr.get('corr_matrix_21d') if isinstance(corr.get('corr_matrix_21d'), dict) else {}
    rho = matrix.get('SPY|TLT', matrix.get('TLT|SPY'))
    put('correlation_spy_tlt', _safe_float(rho), 'economic:correlations:signals', corr)

    regime = _read_redis_json(r, 'economic:market_regime:signals')
    put('regime_label', regime.get('regime') or None, 'economic:market_regime:signals', regime)

    # Risque énergétique : vulnérabilité moyenne des grands importateurs (même calcul que le LSI)
    esi = _read_redis_json(r, 'energy:esi:all')
    from Flask.modules.economic.logistics_stress_index import LogisticsStressIndex
    energy, _ = LogisticsStressIndex()._score_energy_corridor(esi)
    put('energy_risk', _safe_float(energy), 'energy:esi:all', esi)

    for name, key, sid in _FRED:
        fred = _read_redis_json(r, key)
        series = fred.get('data', fred) if isinstance(fred.get('data', fred), dict) else {}
        entry = series.get(sid) if isinstance(series.get(sid), dict) else {}
        value = _safe_float(entry.get('latest_value'))
        put(name, value, f'{key}:{sid}', fred)
        if value is not None and entry.get('latest_date'):
            prov[name]['as_of'] = str(entry['latest_date'])

    # ── Marchés (contexte brut ; le vecteur n'en garde que la variation du S&P) ──
    markets = _read_redis_json(r, 'economic:markets:us') or _read_redis_json(r, 'markets:us:latest')
    spy = _first_in(markets.get('indices', markets.get('data', [])), ('SPY', '^GSPC', 'S&P 500')) or {}
    put('spy_price', _safe_float(spy.get('price')), 'economic:markets:us', markets)
    put('spy_change_pct', _safe_float(spy.get('change_pct', spy.get('change_percent'))), 'economic:markets:us',
        markets)

    crypto = _read_redis_json(r, 'economic:crypto:latest')
    btc = _first_in(crypto.get('coins', crypto.get('data', [])), ('BTC', 'BTC-USD')) or \
        _read_redis_json(r, 'economic:crypto:BTC')
    put('btc_price', _safe_float(btc.get('price')), 'economic:crypto:latest', crypto)

    commod = _read_redis_json(r, 'economic:commodities:latest')
    items = commod.get('commodities', commod.get('data', []))
    gold = next((i for i in items if isinstance(i, dict) and 'gold' in str(i.get('name', '')).lower()), None) \
        if isinstance(items, list) else None
    put('gold_price', _safe_float((gold or {}).get('price')), 'economic:commodities:latest', commod)

    # ── Écarts à la tendance (archive des prix) ──
    trends, trend_prov = trend_features(archive, now)
    state.update(trends)
    prov.update(trend_prov)

    # ── Oracle ── (format publié : dict optimiste / neutre / pessimiste ; le repli statique est marqué)
    oracle = _read_redis_json(r, 'oracle:latest')
    scenarios = oracle.get('scenarios')
    if isinstance(scenarios, dict) and scenarios:
        llm = oracle.get('llm_model')
        state['oracle_scenarios'] = {**scenarios,
                                     '_source': 'fallback_static' if llm in (None, 'fallback') else llm}
    else:
        state['oracle_scenarios'] = {}
    state['oracle_confidence'] = _safe_float(oracle.get('confidence'))

    state['_provenance'] = prov
    return state


_COLUMNS = (
    'omega_risk_level', 'omega_direction', 'omega_critical_count', 'omega_high_count', 'omega_resonance',
    'bed_score', 'icr_fr', 'icr_de', 'icr_us', 'carry_score', 'cascade_score', 'correlation_spy_tlt',
    'regime_label', 'lsi_score', 'breadth_score', 'refuge_score', 'hhi_score', 'fng_score', 'energy_risk',
    'spy_price', 'spy_change_pct', 'vix_value', 'yield_10y', 'yield_2y', 'btc_price', 'gold_price',
    'sox_index', 'bdi_proxy', 'per_forward_spread', 'gold_rate_correlation', 'sector_rotation_score',
    'gold_trend_gap', 'btc_trend_gap', 'sox_trend_gap', 'bdi_change_5d',
)


def record_snapshot(redis_conn, db_manager, trigger_type, trigger_detail=None, archive=None):
    """
    Enregistre un snapshot complet en PostgreSQL et Redis.
    Retourne le snapshot_id ou None si erreur.
    """
    snapshot_id = f"snap_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

    try:
        state = collect_system_state(redis_conn, archive=archive)
        feature_vector = build_feature_vector(state)
        cov = coverage(feature_vector)

        columns = ('snapshot_id', 'trigger_type', 'trigger_detail') + _COLUMNS + (
            'oracle_scenarios', 'oracle_confidence', 'feature_vector', 'engine_version', 'coverage', 'provenance')
        values = (snapshot_id, trigger_type, json.dumps(trigger_detail) if trigger_detail else None) + \
            tuple(state.get(c) for c in _COLUMNS) + (
            json.dumps(state['oracle_scenarios']), state['oracle_confidence'], feature_vector, ENGINE_VERSION, cov,
            json.dumps(state['_provenance']))
        # Un vecteur peut contenir des NULL (dimension non mesurée) : type explicite, ARRAY[NULL] seul serait du texte
        placeholders = ', '.join('%s::float8[]' if c == 'feature_vector' else '%s' for c in columns)
        conn = db_manager.get_connection()
        # Noms de colonnes constants (module) ; toutes les valeurs passent en paramètres
        conn.execute(f"INSERT INTO causal_snapshots ({', '.join(columns)}) "   # nosec B608
                     f"VALUES ({placeholders})", values)
        conn.commit()

        # Cache Redis
        snapshot_summary = {
            'snapshot_id': snapshot_id,
            'trigger_type': trigger_type,
            'omega_risk_level': state['omega_risk_level'],
            'bed_score': state['bed_score'],
            'vix_value': state['vix_value'],
            'coverage': cov,
            'engine_version': ENGINE_VERSION,
            'created_at': datetime.utcnow().isoformat(),
        }
        try:
            from Flask.utils.redis_cache import redis_set
            redis_set(REDIS_SNAPSHOT_LATEST, snapshot_summary, ttl=3600)
            redis_set(f'pattern:snapshot:{snapshot_id}', {**state, 'snapshot_id': snapshot_id}, ttl=604800)
        except Exception:
            pass

        logger.info(
            "[PATTERN_ENGINE] Snapshot %s enregistre (trigger=%s, couverture=%.2f, omega=%s, BED=%s, VIX=%s)",
            snapshot_id, trigger_type, cov, state['omega_risk_level'],
            state['bed_score'], state['vix_value'],
        )
        return snapshot_id

    except Exception as e:
        logger.error("[PATTERN_ENGINE] record_snapshot error: %s", e)
        return None
