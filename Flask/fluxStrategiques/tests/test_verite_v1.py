"""
V1 « vérité » — Flux stratégiques (audit des données du 16/10/2026, constats F1 à F11 ;
Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md).

Chaque test décrit un comportement constaté dans le code avant correction et échouait sur ce code (REGLES_DU_PROJET.md : un test
de correction échoue d'abord). Les doublures remplacent les API : ces tests prouvent la logique, pas les données
réelles du serveur.
"""

import logging
import math
import pathlib
from datetime import datetime

import pytest

from Flask.eurostat.hybrid_connector import EurostatHybridConnector
from Flask.fluxStrategiques.analytics.risk_aggregator import AcademicFormulaEngine, SupplyRiskAggregator
from Flask.fluxStrategiques.data_collector import FluxStrategiquesDataCollector
from Flask.fluxStrategiques.indicators.geopolitical_risk import GeopoliticalRiskIndicator
from Flask.fluxStrategiques.indicators.hhi import SupplyConcentrationIndicator
from Flask.fluxStrategiques.indicators.price_volatility import PriceVolatilityIndicator
from Flask.fluxStrategiques.indicators.trade_dependency import TradeDependencyIndicator
from Flask.fluxStrategiques.materials import STRATEGIC_MATERIALS

REPO = pathlib.Path(__file__).resolve().parents[3]


# ── F1 : le repli Eurostat ne répond jamais pour un produit avec un total tous produits ────────────────────────────

class EurostatClient:
    def __init__(self):
        self.calls = []

    def get_data(self, dataset, params):
        self.calls.append((dataset, dict(params)))
        return {'value': {'0': 1.0}}

    def get_latest_value(self, dataset, params):
        return {'value': 5e9, 'period': '2024'}


def test_every_eurostat_query_for_a_product_filters_on_that_product(monkeypatch):
    # Lot 7 de l'audit fonctionnel (20/12/2026) : la requête part directement vers l'API de diffusion de Comext, et
    # non plus par eurostat_client. L'assertion reste celle de F1, portée sur les requêtes HTTP envoyées.
    import Flask.eurostat.hybrid_connector as hc
    calls = []

    class _Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {'dimension': {'time': {'category': {'index': {'2026-09': 0}}}}, 'value': {'0': 1.0}}

    def fake_get(url, params=None, timeout=None):
        calls.append(dict(params or {}))
        return _Resp()
    monkeypatch.setattr(hc.requests, 'get', fake_get)
    conn = EurostatHybridConnector.__new__(EurostatHybridConnector)
    conn.eurostat_client = EurostatClient()
    conn.get_trade_by_product('280530', region='EU27_2020')
    assert calls, 'aucune requête'
    assert all(params.get('product') == '280530' for params in calls)


# ── F2 : la production du cuivre n'est pas le total des exportations de marchandises ─────────────────────────────

def test_no_material_maps_to_total_merchandise_exports():
    collector = FluxStrategiquesDataCollector.__new__(FluxStrategiquesDataCollector)
    for code in ('COPPER', 'GOLD', 'IRON'):
        assert collector._guess_wb_indicator(code) is None


# ── F10, F11 : année glissante, trace des sources conservée ─────────────────────────────────────────────────────

def _collector(trade_calls):
    collector = FluxStrategiquesDataCollector.__new__(FluxStrategiquesDataCollector)
    collector.logger = logging.getLogger('test')
    collector.get_mineral_production_data = lambda *a, **k: None
    collector.get_wgi_governance_scores = lambda countries: {'CN': {'rl': 0.1}}
    collector.get_price_history = lambda tickers, material_code=None: {'MP': [1.0, 2.0, 3.0]}

    def trade(cn_code, region='EU27', year=None, **kw):
        trade_calls.append(year)
        return None
    collector.get_trade_data = trade
    return collector


def test_the_trace_of_sources_is_kept_and_the_trade_year_is_the_last_complete_one():
    calls = []
    out = _collector(calls).get_comprehensive_data(
        'NEODYMIUM', {'main_producers': ['CN'], 'yfinance_proxies': ['MP'], 'eurostat_cn_code': '280530'})
    assert out['data_sources'] == ['world_bank_wgi', 'yfinance:MP']          # avant : ['MP'], la trace WGI effacée
    assert calls == [datetime.now().year - 1]                                  # avant : 2023 figé


# ── F4, F5 : dépendance commerciale ────────────────────────────────────────────────────────────────────────────

def test_no_supplier_detail_is_unknown_not_perfectly_diversified():
    t = TradeDependencyIndicator()
    assert t.calculate_supplier_concentration({}) is None                     # avant : 0,0
    assert t.calculate_diversification_score({}) is None                      # avant : 100


def test_dependency_needs_a_known_domestic_production():
    t = TradeDependencyIndicator()
    out = t.analyze_material('GALLIUM', trade_data={'imports': 50.0, 'exports': 10.0, 'import_sources': {}})
    assert out['dependency_ratio'] is None and out['risk_score'] is None and out['error'] is None
    measured_zero = t.analyze_material('GALLIUM', trade_data={'imports': 50.0, 'exports': 10.0, 'production': 0.0,
                                                               'import_sources': {}})
    assert measured_zero['dependency_ratio'] == 100.0                         # production nulle mesurée : légitime


def test_a_net_exporter_is_not_totally_dependent():
    out = TradeDependencyIndicator().analyze_material(
        'GALLIUM', trade_data={'imports': 10.0, 'exports': 80.0, 'production': 0.0, 'import_sources': {}})
    assert out['dependency_ratio'] is None                                    # avant : 100 % « dépendance totale »


def test_a_missing_flow_leaves_the_dependency_unknown_without_crashing():
    out = TradeDependencyIndicator().analyze_material(
        'GALLIUM', trade_data={'imports': 50.0, 'exports': None, 'production': 0.0, 'import_sources': {}})
    assert out['error'] is None and out['dependency_ratio'] is None


def test_without_any_trade_source_the_dependency_is_absent_not_a_catalog_formula():
    out = TradeDependencyIndicator().analyze_material('GALLIUM')
    assert out['dependency_ratio'] is None and out['risk_score'] is None      # avant : 50 + HHI × 45
    assert out['data_source'] == 'ABSENT'


# ── F6 : géopolitique sur les parts de référence, pays sans gouvernance exclus ─────────────────────────────────

def test_production_shares_are_the_reference_shares_not_invented_ones():
    agg = SupplyRiskAggregator.__new__(SupplyRiskAggregator)
    shares = agg._get_production_shares('GALLIUM', STRATEGIC_MATERIALS['GALLIUM'])
    assert shares == {'CN': 0.94, 'JP': 0.03, 'KR': 0.02}                      # avant : CN √0,94 ≈ 0,97, reste uniforme


def test_a_country_without_governance_data_is_left_out_not_counted_as_medium():
    g = GeopoliticalRiskIndicator.__new__(GeopoliticalRiskIndicator)
    assert g.calculate_weighted_supply_risk({'CN': 0.9, 'XX': 0.1}, {'CN': 80.0}) == 80.0   # avant : 77 (XX à 50)
    assert g.calculate_weighted_supply_risk({}, {'CN': 80.0}) is None                        # avant : 50


def test_without_governance_nor_catalog_tension_the_risk_is_absent():
    g = GeopoliticalRiskIndicator.__new__(GeopoliticalRiskIndicator)
    g.logger = logging.getLogger('test')
    g._check_producers_sanctions = lambda shares: []
    out = g.analyze_material('X', production_shares={'CN': 1.0}, wgi_data=None, fallback_tension=None)
    assert out['risk_score'] is None and out['data_source'] == 'ABSENT'      # avant : 50 « DEFAULT_ESTIMATE »


# ── F7, F8, F9 et composite : rapport complet sur doublures ────────────────────────────────────────────────────

class _Collector:
    def __init__(self, real_data):
        self.real_data = real_data

    def get_comprehensive_data(self, code, info, region):
        return self.real_data


def _aggregator(real_data):
    agg = SupplyRiskAggregator.__new__(SupplyRiskAggregator)
    agg.logger = logging.getLogger('test')
    agg.data_collector = _Collector(real_data)
    agg.hhi_indicator = SupplyConcentrationIndicator(world_bank_client=None, gdelt_client=None)
    agg.geopolitical_indicator = GeopoliticalRiskIndicator.__new__(GeopoliticalRiskIndicator)
    agg.geopolitical_indicator.logger = logging.getLogger('test')
    agg.geopolitical_indicator._check_producers_sanctions = lambda shares: []
    agg.volatility_indicator = PriceVolatilityIndicator(None)
    agg.dependency_indicator = TradeDependencyIndicator()
    agg.academic_engine = AcademicFormulaEngine()
    agg.intelligence_crossover = None
    agg.gdelt_client = agg.rss_enricher = None
    return agg


def _calm_prices(n=120):
    return [100.0 * (1 + 0.001 * math.sin(i)) for i in range(n)]


def test_no_media_source_is_absent_not_a_neutral_50():
    assert _aggregator({})._compute_media_intelligence('GALLIUM') is None     # avant : 50 « BASELINE »


def test_a_measured_volatility_is_not_overwritten_by_the_catalog_floor():
    report = _aggregator({'price_data': _calm_prices(), 'data_sources': ['yfinance:WOLF']}).analyze_material_risk(
        'GALLIUM')
    vol = report['indicators']['price_volatility']
    assert vol['risk_score'] is not None and vol['risk_score'] < 65          # avant : relevé au plancher 65 (EXTREME)
    assert 'catalog_floor' not in (vol.get('data_source') or '')


def test_the_report_tells_its_real_provenance():
    report = _aggregator({'data_sources': []}).analyze_material_risk('GALLIUM')
    assert report['data_source'] != 'live_apis' and 'ABSENT' in report['provenance'].values()
    assert report['provenance']['media_intelligence'] == 'ABSENT'
    assert report['indicators']['media_intelligence'] is None


def test_no_indicator_at_all_gives_no_score_not_very_low():
    engine = AcademicFormulaEngine()
    assert engine.compute_composite_score({'concentration': None, 'geopolitical': None}) is None   # avant : 0,0
    assert engine.get_risk_category(None) == 'INCONNU'


def test_the_pipeline_no_longer_stamps_live_apis_nor_turns_a_missing_score_into_zero():
    for path in ('Flask/fluxStrategiques/app_integration.py', 'Flask/tasks/scheduled_tasks.py'):
        text = (REPO / path).read_text(encoding='utf-8')
        assert '"live_apis"' not in text and "'live_apis'" not in text, path
    app = (REPO / 'Flask/fluxStrategiques/app_integration.py').read_text(encoding='utf-8')
    assert 'analysis.get("composite_score", 0)' not in app


# ── Vues statiques et résumés : aucune dimension inventée, moyenne sur les scores connus ──────────────────────

def test_the_static_view_scores_only_known_dimensions():
    from Flask.fluxStrategiques.app_integration import static_material_scores
    st = static_material_scores({'supply_concentration_hhi': 0.9, 'geopolitical_tension': 'HIGH'}, {}, media=None)
    assert st['scores']['media'] is None and st['scores']['trade'] is None    # avant : presse 50, dépendance HHI × 70
    assert st['composite'] == 75.0 and st['coverage'] == 0.5
    assert static_material_scores({}, {}, None)['composite'] is None


def test_summaries_ignore_unknown_scores_instead_of_counting_zero():
    from Flask.fluxStrategiques.app_integration import risk_color_label, score_summary
    assert score_summary([{'score': 80}, {'score': None}, {'score': 55}]) == {
        'average_score': 67.5, 'critical_count': 1, 'high_count': 1, 'unknown_count': 1}
    assert score_summary([{'score': None}])['average_score'] is None
    assert risk_color_label(None) == ('#64748b', 'Inconnu')                   # avant : vert « Faible »
