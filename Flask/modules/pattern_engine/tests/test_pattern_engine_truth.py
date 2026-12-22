"""
P1 phase 1 — moteur de motifs juste (audit des données du 16/10/2026, addendum P1 ; décisions du 17/10/2026).

Le moteur photographie l'état du système, mesure les suites à T+7/14/30, valide des « chaînes » et compare la situation
courante à des modèles. Il n'avait aucun test. Chaque test ci-dessous décrit un comportement de l'ancien code et
échouait sur lui (REGLES_DU_PROJET.md), sauf ceux marqués « fonction nouvelle ». Les doublures (faux Redis, fausse base, archive en
mémoire) prouvent la logique, pas les données réelles du serveur.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from Flask.database_pg import PgRow
from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.pattern_engine import chain_validator, concordance, models, outcome_tracker, snapshot_recorder
from Flask.modules.pattern_engine.models import FEATURE_DIM


class _Redis:
    def __init__(self, store=None):
        self.store = dict(store or {})

    def get(self, key):
        value = self.store.get(key)
        return json.dumps(value) if value is not None and not isinstance(value, str) else value

    def set(self, *a, **k):
        return True

    def delete(self, *a):
        return True


class _Cursor:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _Conn:
    """Fausse connexion : `handler(sql, params)` rend les lignes ; les écritures sont consignées."""

    def __init__(self, handler):
        self.handler, self.writes = handler, []

    def execute(self, sql, params=()):
        head = sql.lstrip().split()[0].upper()
        if head in ('INSERT', 'UPDATE', 'DELETE', 'ALTER', 'CREATE'):
            self.writes.append((sql, params))
            return _Cursor()
        return _Cursor(self.handler(sql, params))

    def commit(self):
        pass


class _DB:
    def __init__(self, handler):
        self.conn = _Conn(handler)

    def get_connection(self):
        return self.conn


# ── 1. Lectures : les clés et les champs réellement publiés ──────────────────────────────────────────────────────────

QUANT_PAYLOADS = {
    'economic:carry_trade:signals': {'cpi': {'score': 40.0}},
    'economic:cascade_index:signals': {'cci': {'score': 30.0}},
    'economic:correlations:signals': {'success': True, 'corr_matrix_21d': {'SPY|TLT': -0.4}},
    'economic:market_regime:signals': {'regime': 'STRESS', 'composite_score': 52.0},
    'economic:logistics_stress:signals': {'score': 55.0},
    'economic:breadth:signals': {'bsi': {'score': 20.0}},
    'economic:refuge_flow:signals': {'rfi': {'score': 35.0}},
    'economic:concentration:signals': {'concentration_score': {'score': 60.0}},
    'economic:market_fear_greed:latest': {'value': 30.0},          # champ publié par la tâche : « value »
    'energy:esi:all': {'DE': {'score': 70.0}, 'FR': {'score': 50.0}},
    'flux:macro:fred:risk': {'success': True, 'data': {'VIXCLS': {'latest_value': 21.0}}},
    # Les taux sont publiés dans la courbe (groupe FRED treasury_curve), pas dans le groupe « risk » : la première
    # version de ce test les y plaçait, comme le code ; l'erreur a été vue sur le serveur le 17/10/2026.
    'flux:macro:fred:treasury_curve': {'success': True, 'data': {'DGS10': {'latest_value': 4.2},
                                                                 'DGS2': {'latest_value': 3.9}}},
}


def test_the_snapshot_reads_quant_lab_values_where_they_are_published():
    state = snapshot_recorder.collect_system_state(_Redis(QUANT_PAYLOADS))
    assert state['carry_score'] == 40.0 and state['cascade_score'] == 30.0          # avant : 'score' au 1er niveau
    assert state['correlation_spy_tlt'] == -0.4 and state['regime_label'] == 'STRESS'   # avant : clé inexistante
    assert state['lsi_score'] == 55.0 and state['breadth_score'] == 20.0 and state['refuge_score'] == 35.0
    assert state['hhi_score'] == 60.0 and state['fng_score'] == 30.0 and state['energy_risk'] == 60.0
    assert state['vix_value'] == 21.0 and state['yield_10y'] == 4.2 and state['yield_2y'] == 3.9


def test_an_absent_omega_or_regime_is_absent_not_stable():
    state = snapshot_recorder.collect_system_state(_Redis())
    assert state['omega_risk_level'] is None and state['omega_direction'] is None    # avant : « STABLE »
    assert state['omega_resonance'] is None and state['omega_critical_count'] is None   # avant : 0,0 et 0
    assert state['regime_label'] is None                                                 # avant : « unknown »


def test_omega_level_and_resonance_are_read_where_they_are_final():
    # omega_sweep publie d'abord omega:latest avec un niveau provisoire « STABLE » et sans résonance, le temps de
    # reconstruire le graphe (vu sur le serveur le 17/10/2026). Le niveau final est dans omega:risk_level:last (lu
    # aussi par le Trade-Bot), l'amplitude dans omega:resonance:score.
    state = snapshot_recorder.collect_system_state(_Redis({
        'omega:latest': {'risk_level': 'STABLE', 'direction': 'ESCALATING', 'critical_count': 2},
        'omega:risk_level:last': 'HIGH',
        'omega:resonance:score': {'amplitude': 0.7, 'computed_at': '2026-10-17T12:39:00'}}))
    assert state['omega_risk_level'] == 'HIGH' and state['omega_resonance'] == 0.7   # avant : STABLE et None
    assert state['omega_direction'] == 'ESCALATING' and state['omega_critical_count'] == 2


def test_triggers_read_the_published_paths():
    from Flask.tasks import pattern_tasks
    names = {name for name, _ in pattern_tasks._evaluate_triggers(_Redis({
        'economic:carry_trade:signals': {'cpi': {'score': 70.0}},
        'economic:breadth:signals': {'bsi': {'score': 80.0}},           # BSI : 100 = concentration extrême
        'flux:macro:fred:risk': {'data': {'VIXCLS': {'latest_value': 30.0}}},
    }))}
    assert {'carry_trade_high', 'breadth_stress', 'vix_spike'} <= names            # avant : aucun ne se déclenchait


# ── 2. Vecteur : une dimension non mesurée est masquée, pas une moitié « neutre » ────────────────────────────────────

def test_a_missing_feature_is_masked_not_a_neutral_half():
    vec = models.build_feature_vector({'bed_score': 50.0})
    assert vec[0] == 0.5 and all(v is None for v in vec[1:])                     # avant : 0,5 partout


def _template(vector, engine_version=2, chain_count=5, hit_rate=0.8):
    return ('tpl_1', 'flight_to_safety', vector, {'bed_score': {'avg': 70.0, 'min': 60.0, 'max': 80.0}},
            {'spy_change': -3.0}, {}, chain_count, 0.9, hit_rate, engine_version)


def test_similarity_sees_the_level_of_a_situation():
    db = _DB(lambda sql, p: [_template([0.8] * FEATURE_DIM)])
    out = concordance.compute_concordance([0.2] * FEATURE_DIM, db)
    assert out['injection_ready'] is False                                       # avant : cosinus 1,0 → injecté
    assert out['matches'][0]['similarity'] == pytest.approx(0.4, abs=1e-3)       # 1 − écart moyen 0,6


def test_legacy_templates_are_neither_compared_nor_injected():
    db = _DB(lambda sql, p: [_template([0.2] * FEATURE_DIM, engine_version=1)])
    out = concordance.compute_concordance([0.2] * FEATURE_DIM, db)
    assert out['matches'] == [] and out['injection_ready'] is False             # avant : modèle hérité utilisé


def test_a_situation_with_too_few_measured_dimensions_is_not_compared():
    current = [0.5, 0.5, 0.5] + [None] * (FEATURE_DIM - 3)
    out = concordance.compute_concordance(current, _DB(lambda sql, p: [_template([0.5] * FEATURE_DIM)]))
    assert out['matches'] == [] and out['injection_ready'] is False             # avant : None × float → plantage


# ── 3. Suites mesurées à leur horizon, dans l'archive des prix ───────────────────────────────────────────────────────

def _archive(points):
    store = MemoryArchiveStore()
    store.upsert_many([Row('prices:yfinance', sym, datetime(d.year, d.month, d.day, tzinfo=timezone.utc), 'day',
                           {'close': close}) for sym, d, close in points])
    return store


def test_outcomes_are_measured_at_their_horizon_not_on_the_day_of_the_check(monkeypatch):
    t0 = (datetime.utcnow() - timedelta(days=40)).replace(hour=15, minute=0, second=0, microsecond=0)
    d0 = t0.date()
    store = _archive([('SPY', d0, 100.0), ('SPY', d0 + timedelta(days=7), 103.0),
                      ('SPY', d0 + timedelta(days=14), 98.0), ('SPY', d0 + timedelta(days=30), 110.0),
                      ('SPY', (datetime.utcnow() - timedelta(days=1)).date(), 111.0),     # archive à jour
                      ('^VIX', d0, 20.0)])
    monkeypatch.setattr(outcome_tracker, '_archive', lambda: store, raising=False)
    snap = ('snap_1', t0, 100.0, 20.0, 4.0, 60000.0, 2000.0, '{}')
    db = _DB(lambda sql, p: [snap] if 'resolution_status' in sql else [])
    current = _Redis({'economic:markets:us': {'indices': [{'symbol': 'SPY', 'price': 120.0}]}})
    outcome_tracker.check_outcomes(current, db)
    inserted = {p[1]: p for sql, p in db.conn.writes if 'causal_outcomes' in sql}
    assert {h: inserted[h][3] for h in (7, 14, 30)} == {7: 3.0, 14: -2.0, 30: 10.0}   # avant : +20 % aux trois
    assert all(inserted[h][5] is None for h in (7, 14, 30))                         # VIX absent : pas −20 points


def test_an_unreachable_price_archive_records_no_outcome(monkeypatch):
    class _Down:
        def rows(self, *a, **k):
            raise RuntimeError('DATABASE_URL absent')
    monkeypatch.setattr(outcome_tracker, '_archive', lambda: _Down(), raising=False)
    t0 = datetime.utcnow() - timedelta(days=40)
    db = _DB(lambda sql, p: [('snap_1', t0, 100.0, 20.0, 4.0, 60000.0, 2000.0, '{}')] if 'resolution_status' in sql
             else [])
    current = _Redis({'economic:markets:us': {'indices': [{'symbol': 'SPY', 'price': 120.0}]}})
    assert outcome_tracker.check_outcomes(current, db) == 0
    assert db.conn.writes == []                       # ni suite vide ni photographie close (avant : +20 % écrits)


# ── 4. Validation honnête ────────────────────────────────────────────────────────────────────────────────────────────

ORACLE = {'optimiste': {'probability': 0.2}, 'neutre': {'probability': 0.3}, 'pessimiste': {'probability': 0.5}}


def test_oracle_scenarios_are_read_as_published_and_a_static_fallback_is_not_a_forecast():
    label, direction_match, magnitude_match, score = outcome_tracker._match_scenario(ORACLE, 'down', 3.0)
    assert (label, direction_match, magnitude_match) == ('pessimiste', True, None)    # avant : dict ignoré
    assert outcome_tracker._match_scenario({**ORACLE, '_source': 'fallback_static'}, 'down', 3.0)[1] is None
    neutral_first = {'optimiste': {'probability': 0.2}, 'neutre': {'probability': 0.6},
                     'pessimiste': {'probability': 0.2}}
    assert outcome_tracker._match_scenario(neutral_first, 'up', 2.0)[1] is None     # « neutre » ne valide rien


def test_classification_ignores_unmeasured_values_and_reads_breadth_as_stress():
    assert chain_validator.classify_pattern({'lsi_score': 60.0, 'breadth_score': None},
                                            {'spy_change_pct': -1.0}) != 'liquidity_squeeze'   # avant : absent = 0
    assert chain_validator.classify_pattern({'lsi_score': 60.0, 'breadth_score': 80.0},
                                            {'spy_change_pct': -1.0}) == 'liquidity_squeeze'   # BSI élevé = stress


LEGACY_COLUMNS = [
    'id', 'snapshot_id', 'created_at', 'trigger_type', 'trigger_detail', 'omega_risk_level', 'omega_direction',
    'omega_critical_count', 'omega_high_count', 'omega_resonance', 'bed_score', 'icr_fr', 'icr_de', 'icr_us',
    'carry_score', 'cascade_score', 'correlation_spy_tlt', 'regime_label', 'lsi_score', 'breadth_score',
    'refuge_score', 'hhi_score', 'fng_score', 'energy_risk', 'spy_price', 'spy_change_pct', 'vix_value', 'yield_10y',
    'yield_2y', 'btc_price', 'gold_price', 'oracle_scenarios', 'oracle_confidence', 'feature_vector',
    'resolution_status', 'resolved_at']
TABLE_COLUMNS = LEGACY_COLUMNS + ['sox_index', 'bdi_proxy', 'per_forward_spread', 'gold_rate_correlation',
                                  'sector_rotation_score', 'engine_version', 'coverage']


def test_validation_reads_snapshot_columns_by_name():
    values = {c: None for c in TABLE_COLUMNS}
    values.update(snapshot_id='snap_1', per_forward_spread=9.0, engine_version=2, coverage=0.8)
    snapshot = PgRow(TABLE_COLUMNS, [values[c] for c in TABLE_COLUMNS])
    outcome = (1, 'snap_1', 14, None, None, None, -4.0, None, None, None)

    def handler(sql, params):
        return [snapshot] if 'FROM causal_snapshots' in sql else [outcome]
    db = _DB(handler)
    chain_validator.validate_outcomes(db)
    chains = [p for sql, p in db.conn.writes if 'validated_chains' in sql]
    assert chains and chains[0][3] == 'valuation_divergence'                    # avant : colonnes Pensee8 perdues


# ── 5. Entrées du Trade-Bot et des contextes LLM ─────────────────────────────────────────────────────────────────────

def test_sector_rotation_without_tech_returns_no_score(monkeypatch):
    import pandas as pd
    import yfinance
    from Flask.tasks import pattern_tasks
    idx = pd.date_range('2026-09-01', periods=10, freq='B')
    frame = pd.DataFrame({('Close', 'XLP'): [100.0 + i for i in range(10)],
                          ('Close', 'XLV'): [100.0 + i for i in range(10)]}, index=idx)
    monkeypatch.setattr(yfinance, 'download', lambda *a, **k: frame)
    written = {}
    import Flask.utils.redis_cache as rcache
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, value))
    out = pattern_tasks.compute_sector_rotation()
    assert out['success'] is False and 'economic:sector_rotation:score' not in written   # avant : XLK = 0 %


def test_the_investo_report_uses_the_concordance_only_when_it_is_injection_ready():
    from Flask.modules.investo_meter.service import InvestoMeterService
    svc = InvestoMeterService.__new__(InvestoMeterService)
    svc._redis = _Redis({'pattern:concordance:latest': {
        'injection_ready': False, 'matches': [{'pattern_type': 'flight_to_safety', 'concordance_score': 0.62}]}})
    parts = []
    svc._enrich_report_quant(parts, 'general')
    assert not [p for p in parts if p.startswith('Pattern Concordance')]          # avant : seuil 0,50 sans garde


# ── 6. Données héritées requalifiées (fonction nouvelle) ─────────────────────────────────────────────────────────────

def test_legacy_vectors_are_rebuilt_from_measured_columns_only():
    vec, coverage = models.legacy_feature_vector({'bed_score': 50.0, 'carry_score': None, 'omega_resonance': 0.0,
                                                  'omega_critical_count': 0})
    assert vec[0] == 0.5 and vec[3] is None
    # Les défauts de l'ancien enregistreur (résonance 0,0 et compte 0 quand OMEGA manquait) sont indiscernables
    # d'une mesure : ils ne sont pas repris.
    assert vec[16] is None and vec[17] is None and 0 < coverage < 0.1


# ── 7. Défauts trouvés en chemin ─────────────────────────────────────────────────────────────────────────────────────

def test_a_price_level_is_not_a_feature_that_saturates():
    # v1 : or entre 1 500 et 3 500 $ (à 4 100 $, dimension figée à 1,0) ; « BDI » entre 500 et 5 000 alors que la clé
    # contient l'ETF BDRY (~10 $, dimension figée à 0). Des dimensions constantes gonflent toute ressemblance.
    vec = models.build_feature_vector({'gold_price': 4100.0, 'bdi_proxy': 10.0, 'sox_index': 7000.0})
    assert vec[18] is None and vec[20] is None and vec[21] is None                # avant : 1,0, 1,0 et 0,0


def test_trend_dimensions_are_read_in_the_price_archive():
    # Fonction nouvelle (lectures v2 dans l'archive des prix)
    from Flask.modules.pattern_engine import market_features
    asof = datetime(2026, 10, 16, 21, 0, tzinfo=timezone.utc)
    days = [asof.date() - timedelta(days=i) for i in range(260)][::-1]
    store = _archive([('GC=F', d, 4000.0 if i < 259 else 4400.0) for i, d in enumerate(days)] +
                     [('BDRY', d, 10.0 if i < 255 else 12.0) for i, d in enumerate(days)])
    state = snapshot_recorder.collect_system_state(_Redis(), archive=store, now=asof)
    assert state['gold_trend_gap'] == pytest.approx((4400 / ((199 * 4000 + 4400) / 200) - 1) * 100, abs=1e-2)
    assert state['bdi_change_5d'] == pytest.approx(20.0)
    assert state['btc_trend_gap'] is None and state['_provenance']['btc_trend_gap']['status'] == 'absent'
    assert state['_provenance']['gold_trend_gap']['as_of'] == asof.date().isoformat()
    assert market_features.trend_gap([(d, 1.0) for d in days[:150]]) is None      # moins de 200 séances : absent


def test_an_icr_without_any_component_is_absent_not_100():
    state = snapshot_recorder.collect_system_state(_Redis({
        'economic:icr:FR:signals': {'icr_index': 100.0, 'components_available': 0},
        'economic:icr:US:signals': {'icr_index': 104.2, 'components_available': 5}}))
    assert state['icr_fr'] is None and state['icr_us'] == 104.2                    # avant : 100,0 « mesuré »


def test_an_escalation_needs_a_known_previous_level():
    from Flask.tasks import pattern_tasks
    names = {name for name, _ in pattern_tasks._evaluate_triggers(_Redis({'omega:latest': {'risk_level': 'HIGH'}}))}
    assert 'omega_escalation' not in names                                         # avant : précédent supposé STABLE
    known = _Redis({'omega:latest': {'risk_level': 'HIGH'}, 'omega:risk_level:last': 'ELEVATED'})
    assert 'omega_escalation' in {name for name, _ in pattern_tasks._evaluate_triggers(known)}


def test_daily_market_writers_keep_their_value_until_the_next_run(monkeypatch):
    # Tâches quotidiennes (7 h 45) écrites avec 2 h de durée de vie : le S&P, le BTC et l'or manquaient 22 h sur 24
    # (constaté sur le serveur le 17/10/2026). La valeur doit durer jusqu'au passage suivant, et dire sa date.
    import pandas as pd
    import yfinance
    from Flask.tasks import pattern_tasks
    import Flask.utils.redis_cache as rcache

    class _Ticker:
        def __init__(self, symbol):
            self.fast_info = None

        def history(self, *a, **k):
            return pd.DataFrame({'Close': [100.0, 101.0]}, index=pd.date_range('2026-10-15', periods=2))
    monkeypatch.setattr(yfinance, 'Ticker', _Ticker)
    written = {}
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, (value, ttl)))
    pattern_tasks.refresh_snapshot_markets()
    pattern_tasks.refresh_snapshot_crypto()
    pattern_tasks.refresh_snapshot_commodities()
    for key in ('economic:markets:us', 'economic:crypto:latest', 'economic:commodities:latest'):
        value, ttl = written[key]
        assert ttl >= 86400 and value.get('fetched_at'), key                     # avant : 7 200 s, sans date


def test_a_single_close_gives_no_daily_change(monkeypatch):
    import pandas as pd
    import yfinance
    from Flask.tasks import pattern_tasks
    import Flask.utils.redis_cache as rcache

    class _Ticker:
        def __init__(self, symbol):
            pass

        def history(self, *a, **k):
            return pd.DataFrame({'Close': [100.0]}, index=pd.date_range('2026-10-16', periods=1))
    monkeypatch.setattr(yfinance, 'Ticker', _Ticker)
    written = {}
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, value))
    pattern_tasks.refresh_snapshot_crypto()
    pattern_tasks.refresh_snapshot_commodities()
    assert written['economic:crypto:BTC']['change_pct'] is None                     # avant : 0 %
    assert all(i['change_pct'] is None for i in written['economic:commodities:latest']['commodities'])


def test_templates_are_built_from_v2_chains_with_a_masked_centroid():
    from Flask.modules.pattern_engine import template_builder
    vec_a = [0.2, None] + [0.4] * (FEATURE_DIM - 2)
    vec_b = [0.4, None] + [0.6] * (FEATURE_DIM - 2)
    vec_c = [None, 0.9] + [0.5] * (FEATURE_DIM - 2)

    def chain(vec, spy):
        row = ['c', 0.6, 14, vec] + [None] * 10 + [spy, None, None, None] + [None] * 7
        return tuple(row)

    def handler(sql, params):
        if 'GROUP BY pattern_type' in sql:
            return [('flight_to_safety', 3)]
        if 'JOIN causal_snapshots' in sql:
            return [chain(vec_a, -3.0), chain(vec_b, -4.0), chain(vec_c, 2.5)]
        return []
    db = _DB(handler)
    assert template_builder.rebuild_templates(db) == 1                            # avant : None + float → plantage
    sql, params = next((s, p) for s, p in db.conn.writes if 'INSERT INTO pattern_templates' in s)
    centroid, hit_rate = params[0], params[6]
    assert centroid[0] == pytest.approx(0.3) and centroid[1] is None             # mesurée dans 1 chaîne sur 3 : absente
    assert hit_rate == pytest.approx(2 / 3, abs=1e-3)                            # 2 suites sur 3 du signe médian
    assert params[-1] == models.ENGINE_VERSION


def test_legacy_snapshots_are_requalified_and_closed():
    # Fonction nouvelle (requalification des photographies héritées, décision du 17/10/2026)
    from Flask.modules.pattern_engine import migrations
    legacy = PgRow(['snapshot_id', 'bed_score', 'icr_fr', 'spy_change_pct', 'omega_resonance', 'engine_version'],
                   ['snap_old', 50.0, 100.0, 0.0, 0.0, 1])
    conn = _Conn(lambda sql, p: [legacy] if 'engine_version < 2' in sql else [])
    assert migrations.requalify_legacy(conn) == 1
    sql, params = conn.writes[0]
    vec, cov = params[0], params[1]
    assert vec[0] == 0.5 and vec[1] is None and vec[13] is None and vec[16] is None   # défauts v1 non repris
    assert cov == pytest.approx(1 / sum(models.DIM_WEIGHTS), abs=1e-3) and "'legacy'" in sql
