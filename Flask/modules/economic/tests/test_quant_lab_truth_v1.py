"""
V1 « vérité » — Quant-Lab (audit des données du 16/10/2026, constats Q1 à Q6 ;
Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md).

Chaque test décrit un comportement du code avant correction et échouait sur ce code (REGLES_DU_PROJET.md : un test de correction
échoue d'abord). Les doublures remplacent Redis et les marchés : ces tests prouvent la logique, pas les données réelles du
serveur.
"""

import math
import pathlib

from Flask.modules.economic.logistics_stress_index import LogisticsStressIndex

REPO = pathlib.Path(__file__).resolve().parents[4]


# ── Q1 : le LSI lit le HHI et la dépendance là où la tâche des Flux stratégiques les écrit ─────────────────────────

def _flux_payload(hhi, dep, hhi_src='CATALOG_ESTIMATE', dep_src='ABSENT'):
    """Forme écrite par precompute_flux_risk dans flux:risk:{MAT}:{REGION}."""
    return {'success': True, 'risk_score': 70.0,
            'indicators': {'concentration': {'risk_score': hhi, 'data_source': hhi_src},
                           'trade_dependency': {'risk_score': dep, 'data_source': dep_src}}}


def test_flux_items_read_the_indicators_where_the_task_writes_them():
    items = LogisticsStressIndex.flux_items({
        'flux:risk:GALLIUM:EU27': _flux_payload(92.0, None),
        'flux:risk:COBALT:EU27': _flux_payload(70.0, 64.0, dep_src='COMTRADE'),
        'flux:risk:COBALT:ASIAPAC': _flux_payload(70.0, 10.0, dep_src='COMTRADE'),   # LSI : marché cible Europe
    })
    by_mat = {i['material']: i for i in items}
    assert set(by_mat) == {'GALLIUM', 'COBALT'}
    assert by_mat['GALLIUM']['hhi_score'] == 92.0 and by_mat['GALLIUM']['dependency_score'] is None
    assert by_mat['COBALT']['dependency_score'] == 64.0 and by_mat['COBALT']['dependency_source'] == 'COMTRADE'


def test_the_task_no_longer_reads_the_top_level_paths():
    text = (REPO / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8')
    assert "data.get('hhi', {}).get('risk_score', 0)" not in text          # avant : toujours absent, donc 0
    assert "risk_keys[:30]" not in text                                     # avant : 30 clés quelconques


def test_a_measured_zero_is_counted_not_discarded():
    lsi = LogisticsStressIndex()
    score, _ = lsi._score_hhi([{'material': 'X', 'hhi_score': 0.0}, {'material': 'Y', 'hhi_score': 50.0}])
    assert score == 0.6 * 25.0 + 0.4 * 50.0                                 # avant : 0 écarté, score 50
    dep, _ = lsi._score_trade_dependency([{'material': 'X', 'dependency_score': 0.0}])
    assert dep == 0.0                                                       # avant : None


def test_without_any_component_there_is_no_score_not_a_fluid_zero():
    out = LogisticsStressIndex().detect({})
    assert out['score'] is None and out['level'] == 'INCONNU'               # avant : 0 « Fluide »
    assert out['confidence'] == 0


def test_the_lsi_tells_where_its_material_inputs_come_from():
    items = LogisticsStressIndex.flux_items({
        'flux:risk:GALLIUM:EU27': _flux_payload(92.0, None),
        'flux:risk:COBALT:EU27': _flux_payload(70.0, 64.0, dep_src='COMTRADE'),
    })
    out = LogisticsStressIndex().detect({'flux_risk': items})
    assert out['provenance']['hhi_concentration'] == {'CATALOG_ESTIMATE': 2}
    assert out['provenance']['trade_dependency'] == {'COMTRADE': 1}
    assert out['score'] is not None


def test_commodity_volatility_counts_unchanged_prices_and_says_it_is_an_estimate():
    vol = LogisticsStressIndex.commodity_volatility({'A': {'change_percent': 0.0}, 'B': {'change_percent': -2.0},
                                                     'C': {'change_percent': None}})
    assert math.isclose(vol['avg_volatility_30d'], 1.0 * math.sqrt(252))    # avant : 0 écarté, 2 × √252
    assert vol['estimated'] is True and vol['n'] == 2
    assert LogisticsStressIndex.commodity_volatility({'A': {'change_percent': None}}) == {}


# ── Q2 : régime de marché — la tâche ne transforme plus l'absence en 0, le détecteur n'invente ni 50, ni 40, ni VIX 18 ─

from Flask.modules.economic.regime_detector import REGIMES, MarketRegimeDetector   # noqa: E402


def test_regime_inputs_keep_missing_values_absent():
    from Flask.modules.economic.regime_detector import regime_inputs
    data = regime_inputs(carry={'signals': []}, cascade={'cci': {}, 'signals': [1], 'cascade_data': {'vix': 17.0}},
                         corr={'success': True, 'regime': {}, 'returns_5d': {}}, fear_greed=None, bonds=None,
                         facteur_z=None)
    assert data['cpi_score'] is None and data['cci_score'] is None                    # avant : 0
    assert data['spy_5d'] is None and data['tlt_5d'] is None and data['btc_5d'] is None   # avant : 0
    assert data['corr_regime'] is None and data['corr_regime_score'] is None          # avant : « TRANSITION », 0
    assert data['carry_signals'] == 0 and data['cascade_signals'] == 1 and data['vix'] == 17.0


def test_the_regime_task_uses_the_pure_input_reader():
    text = (REPO / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8')
    assert "cd.get('etf_spy_5d', 0)" not in text and "reg.get('regime', 'TRANSITION')" not in text


def test_without_any_input_the_regime_is_unknown_not_an_expansion():
    out = MarketRegimeDetector().detect({})
    assert out['composite_score'] is None and out['regime'] == 'UNKNOWN'      # avant : 20, « EXPANSION »
    assert out['regime_code'] == REGIMES['UNKNOWN']['code'] and out['confidence'] == 0.0


def test_cross_asset_and_density_are_absent_without_their_sources():
    det = MarketRegimeDetector()
    assert det._score_cross_asset({})[0] is None                               # avant : base 40
    assert det._score_cross_asset({'spy_5d': -6.0})[0] == 75                   # SPY seul mesuré : 40 + 35
    assert det._score_signal_density({})[0] is None                            # avant : 0 signal
    assert det._score_signal_density({'cascade_signals': 0})[0] == 0           # source présente, 0 mesuré


def test_a_missing_vix_does_not_push_the_ambiguous_zone_into_stress():
    out = MarketRegimeDetector().detect({'cpi_score': 40.0, 'cci_score': 40.0, 'corr_regime_score': 40.0,
                                         'spy_5d': 0.0, 'carry_signals': 6, 'cascade_signals': 0,
                                         'corr_signals': 0})
    assert 35 <= out['composite_score'] < 45
    assert out['components']['vix']['score'] is None
    assert out['regime'] != 'STRESS'                                           # avant : VIX absent compté 50 → STRESS


def test_indices_are_called_calm_only_when_all_three_are_known():
    _, signals = MarketRegimeDetector()._score_indices({'cci_score': 10.0})
    assert 'INDICES_CALM' not in [s['code'] for s in signals]                  # avant : CPI et Corr absents comptés 0
    _, signals = MarketRegimeDetector()._score_indices({'cci_score': 10.0, 'cpi_score': 5.0, 'corr_regime_score': 8.0})
    assert 'INDICES_CALM' in [s['code'] for s in signals]


def test_an_absent_score_is_not_a_schema_violation_for_the_trade_bot():
    from Flask.lib import data_catalog as catalog
    src = catalog.source('economic:market_regime:signals')
    assert catalog.validate_schema(src, {'composite_score': None}) is True      # avant : violation de schéma
    assert catalog.validate_schema(src, {'composite_score': 'élevé'}) is False


# ── Q3 : cascade (CCI) — sous-vecteurs absents exclus, pas de levier « théorique 3,0 », pas de carry à 0 ─────────────

from Flask.modules.economic.cascade_interpreter import CascadeInterpreter   # noqa: E402


def test_cascade_context_inputs_do_not_invent_carry_nor_a_trend():
    from Flask.modules.economic.cascade_interpreter import cascade_context_inputs
    d = cascade_context_inputs(carry={'success': True, 'cpi': {}, 'signals': [1, 2]},
                               facteur_z=[{'id': 'energy', 'z': 2.0}, {'id': 'tech', 'z': -1.0}], facteur_z_history=None)
    assert d['carry_cpi'] is None and d['carry_signal_count'] == 2             # avant : CPI 0
    assert d['facteur_z_avg'] == 1.5 and d['facteur_z_trend'] is None          # avant : « stable » sans historique
    d = cascade_context_inputs(carry=None, facteur_z=[{'z': 2.0}], facteur_z_history=[{'date': 'x'}, {'date': 'y'}])
    assert d['facteur_z_trend'] is None and 'carry_cpi' not in d               # avant : moyenne précédente 0 → « rising »


def test_etf_stress_is_absent_when_none_of_its_vectors_is_measured():
    cci = CascadeInterpreter().compute_cascade_index({'etf_spy_5d': -1.0})
    assert cci['components']['etf_stress']['score'] is None                   # avant : (0+0+0+0)/4 = 0 « mesuré »


def test_etf_stress_averages_only_its_measured_vectors():
    sectors = {f'X{i}': (-6.0 if i % 2 else 6.0) for i in range(11)}        # dispersion ~6 % → 100
    cci = CascadeInterpreter().compute_cascade_index({'sector_returns_5d': sectors, 'sectors_down_count': 5})
    assert cci['components']['etf_stress']['score'] == round((100 + 5 / 11 * 100) / 2, 1)   # avant : / 4


def test_a_leveraged_pair_without_its_ratio_is_skipped_not_compared_to_3():
    cci = CascadeInterpreter().compute_cascade_index({'leveraged_ratios': {'TQQQ': {'actual': 2.0}}})
    assert cci['components']['etf_stress']['score'] is None                   # avant : |2/3 − 1| → stress 100
    assert not [s for s in CascadeInterpreter().interpret({'leveraged_ratios': {'TQQQ': {'actual': 2.0}}})
                if s['signal'].startswith('LEVERAGE')]


def test_sovereign_and_cross_market_use_only_their_measured_parts():
    cci = CascadeInterpreter().compute_cascade_index({'yield_10y_move_5d': 50.0, 'dxy_move_5d': 4.0})
    assert cci['components']['sovereign_spread']['score'] == 100.0           # avant : 30 (courbe et US-DE à 0)
    assert cci['components']['cross_market']['score'] == 100.0               # avant : 25 (corrélation, vente à 0)


def test_without_any_component_there_is_no_cci_not_a_calm_zero():
    cci = CascadeInterpreter().compute_cascade_index({})
    assert cci['score'] is None and cci['level'] == 'UNKNOWN'                 # avant : 0 « CALM »


def test_signals_accept_an_unknown_sector_count():
    assert CascadeInterpreter().interpret({'sectors_down_count': None}) == []   # avant : TypeError


# ── Q4 : flux refuges (RFI) et largeur de marché (BSI) — composantes absentes exclues, aucun écart inventé ──────────

from Flask.modules.economic.breadth_interpreter import BreadthInterpreter        # noqa: E402
from Flask.modules.economic.refuge_flow_interpreter import RefugeFlowInterpreter  # noqa: E402


def test_refuge_score_weights_only_measured_components():
    it = RefugeFlowInterpreter()
    data = {'vix_value': 40.0}
    rfi = it.compute_refuge_score(data, it.interpret(data))
    assert rfi['components']['usd_flow'] is None and rfi['components']['equity_stress'] is None   # avant : 0
    assert rfi['score'] == round(100 * 0.15 / (0.15 + 0.20), 1)              # avant : 15 (absents comptés 0)


def test_without_any_refuge_input_there_is_no_score_not_risk_on():
    rfi = RefugeFlowInterpreter().compute_refuge_score({}, [])
    assert rfi['score'] is None and rfi['level'] == 'UNKNOWN'                  # avant : 0 « RISK-ON »


def test_breadth_does_not_invent_a_gap_against_a_missing_index():
    it = BreadthInterpreter()
    data = {'sp500_return': 2.0, 'rsp_return': 2.0}
    bsi = it.compute_breadth_score(data, it.interpret(data))
    assert bsi['components']['size_divergence'] is None                       # avant : |2 − 0| / 3 → 66,7
    assert bsi['components']['ndx_divergence'] is None and bsi['components']['sp_divergence'] == 0.0
    only_sp = it.compute_breadth_score({'sp500_return': 2.0}, [])
    assert only_sp['score'] is None and only_sp['level'] == 'UNKNOWN'          # avant : écarts inventés


def test_refuge_and_breadth_histories_do_not_store_invented_zeros():
    text = (REPO / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8')
    assert "refuge_data.get('usd_return', 0)" not in text
    assert "(breadth_data.get('rsp_return', 0) or 0)" not in text
    assert "if not breadth_data.get('sp500_return'):" not in text            # un rendement nul mesuré n'est pas absent


def _omega_graph(monkeypatch, tmp_path, store):
    import Flask.utils.redis_cache as rcache
    from Flask.archiviste_v4.core import database as archiviste_db
    from Flask.lib import omega_graph
    from Flask.oracle import oracle_db
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    monkeypatch.setattr(oracle_db, 'get_strategic_events', lambda **k: [])
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)
    return {n['id'] for n in omega_graph.build_omega_graph().get('nodes', [])}


def test_the_omega_graph_reads_breadth_where_it_is_published(monkeypatch, tmp_path):
    ids = _omega_graph(monkeypatch, tmp_path, {
        'economic:breadth:signals': {'success': True, 'bsi': {'score': 40.0, 'level': 'ELEVATED'}, 'signals': []}})
    assert 'fin_breadth' in ids                                               # avant : lu sous « breadth_score »


def test_unknown_quant_scores_create_no_omega_node(monkeypatch, tmp_path):
    # Garde (pas un test de correction) : les scores None publiés depuis V1 ne créent ni nœud ni exception.
    ids = _omega_graph(monkeypatch, tmp_path, {
        'economic:breadth:signals': {'success': True, 'bsi': {'score': None, 'level': 'UNKNOWN'}},
        'economic:refuge_flow:signals': {'success': True, 'rfi': {'score': None, 'level': 'UNKNOWN'}},
        'economic:cascade_index:signals': {'success': True, 'cci': {'score': None, 'level': 'UNKNOWN'}},
        'economic:market_regime:signals': {'success': True, 'regime': 'UNKNOWN', 'composite_score': None},
        'economic:logistics_stress:signals': {'success': True, 'score': None, 'level': 'INCONNU'}})
    assert not ids & {'fin_breadth', 'fin_refuge_flow', 'fin_cascade_index', 'fin_market_regime',
                      'fin_logistics_stress'}


# ── Q5 : corrélations — pas de régime ni de score sans données, pas de signal contre un rendement absent ───────────

from Flask.modules.economic.correlation_interpreter import CorrelationInterpreter   # noqa: E402


def test_without_any_correlation_nor_return_the_regime_is_unknown():
    it = CorrelationInterpreter()
    regime = it.detect_regime({}, {})
    assert regime['regime'] == 'UNKNOWN' and regime['risk_off_score'] is None   # avant : « TRANSITION », 0
    score = it.compute_regime_score(regime, [], [])
    assert score['score'] is None and score['level'] == 'UNKNOWN'              # avant : 20 « WATCH »


def test_a_measured_signal_is_not_compared_with_a_missing_sp500():
    signals = CorrelationInterpreter().interpret({'returns_5d': {'EEM': -3.0}})
    assert 'EM_DECOUPLING' not in [s['signal'] for s in signals]              # avant : S&P absent compté 0
    signals = CorrelationInterpreter().interpret({'returns_5d': {'EEM': -3.0, 'SPY': 0.2}})
    assert 'EM_DECOUPLING' in [s['signal'] for s in signals]


def test_displayed_quotes_are_not_invented_zeros():
    text = (REPO / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8')
    assert "idx.get('current_price', idx.get('close', 0))" not in text
    assert "f.get('price', f.get('close', 0))" not in text and "d.get('price', d.get('value', 0))" not in text


_CORR_PAYLOAD = {'success': True, 'regime': {'regime': 'RISK-OFF', 'confidence': 74, 'risk_off_score': 3},
                 'regime_score': {'score': 60.0, 'level': 'HIGH'}, 'anomalies': [], 'signals': []}


def test_the_omega_graph_reads_the_correlation_regime_where_it_is_published(monkeypatch, tmp_path):
    ids = _omega_graph(monkeypatch, tmp_path, {'economic:correlations:signals': _CORR_PAYLOAD})
    assert 'fin_correlation_regime' in ids                       # avant : lu sous regime.score / regime.type, absents


class _FakeRedis:
    def __init__(self, store):
        self.store = store

    def get(self, key):
        import json as _json
        return _json.dumps(self.store[key]) if key in self.store else None


def test_the_investo_report_context_reads_the_correlation_regime_and_score():
    from Flask.modules.investo_meter.service import InvestoMeterService
    svc = InvestoMeterService.__new__(InvestoMeterService)
    svc._redis = _FakeRedis({'economic:correlations:signals': _CORR_PAYLOAD})
    parts = []
    svc._enrich_report_quant(parts, 'general')
    line = next(p for p in parts if p.startswith('Correlation Regime'))
    assert line.startswith('Correlation Regime: RISK-OFF (score 60/100)')   # avant : le dictionnaire entier, sans score


# ── Q6 : divergence obligations / actions (BED) — budgets des seules composantes mesurées, pas de référence −0,30 ───

from Flask.modules.economic.bond_equity_divergence import BondEquityDivergenceInterpreter   # noqa: E402


def test_bed_scores_only_its_measured_components():
    out = BondEquityDivergenceInterpreter().detect({'bonds': {'us_10y': 4.50, 'us_10y_5d_ago': 4.25}})
    comps = out['components']
    assert comps['yield_momentum']['score'] == 20 and comps['sovereign']['score'] == 0
    assert comps['equity_momentum']['score'] is None and comps['correlation']['score'] is None   # avant : 0 points
    assert comps['leverage']['score'] is None
    assert out['score'] == round(100 * 20 / (25 + 20), 1)                    # avant : 20 (absents « sans divergence »)


def test_bed_has_no_default_spy_tlt_baseline():
    out = BondEquityDivergenceInterpreter().detect({'spy_tlt_corr': -0.05})
    assert out['components']['correlation']['score'] == 0                    # avant : 6, contre une référence −0,30 inventée


def test_bed_without_any_input_has_no_score_not_a_stable_zero():
    out = BondEquityDivergenceInterpreter().detect({})
    assert out['score'] is None and out['level'] == 'UNKNOWN'                # avant : 0 « STABLE »


def test_the_bond_task_does_not_label_a_daily_change_as_five_days():
    text = (REPO / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8')
    assert "equity_data['sp500_change_5d'] = sp['change_pct']" not in text   # avant : variation d'un jour
    assert "'vix': vix_val or 0" not in text
