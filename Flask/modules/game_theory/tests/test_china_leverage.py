"""Scénario « triple levier chinois » (minerais critiques, énergie, IA) — 10 octobre 2026.

Lu par les deux moteurs du Trade-Bot depuis leur création, il n'était produit par personne. Le même audit a trouvé que
deux canaux de données de la théorie des jeux n'avaient aucun écrivain (`market:tickers:latest`, `lsi:current`) : les
quatre scénarios existants tournaient sur leurs valeurs par défaut pour le VIX, le pétrole, les semi-conducteurs et le
stress logistique.
"""

import json

import pytest

from Flask.lib.data_catalog import store_reader
from Flask.modules.game_theory import data_bridge as db_mod
from Flask.modules.game_theory.data_bridge import GameDataBridge
from Flask.modules.game_theory.projector import SCENARIO_REGISTRY, StrategicProjector
from Flask.modules.game_theory.scenarios.china_leverage import (CN_STRATEGIES, WEST_STRATEGIES,
                                                                ChinaTripleLeverageScenario)
from Flask.modules.tradebot.config import yf_cache_key


def _bridge(store):
    return GameDataBridge(reader=store_reader(store))


def _price(symbol, price, change, prefix='any'):
    return {yf_cache_key(f'yfinance_{prefix}_{symbol}'): {'data': {'current_price': price, 'change_percent': change}}}


CALM = {'relations_available': True, 'measures_against_cn_7d': 0, 'measures_against_cn_30d': 1,
        'measures_by_cn_30d': 0, 'eased_cn_30d': 0, 'hhi_critical': 0.45, 'minerals_vs_semis_pct': -1.0,
        'taiwan_escalation_belief': 0.05, 'sector_dissonance': 0.3, 'sources_available': ['state_measures']}
TENSE = {'relations_available': True, 'measures_against_cn_7d': 6, 'measures_against_cn_30d': 14,
         'measures_by_cn_30d': 4, 'eased_cn_30d': 0, 'hhi_critical': 0.72, 'minerals_vs_semis_pct': 6.5,
         'taiwan_escalation_belief': 0.45, 'sector_dissonance': 2.4, 'brent_change_pct': 3.5,
         'sources_available': ['state_measures']}


def test_the_scenario_is_registered_and_protected_from_custom_ids():
    from Flask.modules.game_theory.custom_scenarios import _BUILTIN_IDS
    reg = SCENARIO_REGISTRY['china_triple_leverage']
    assert reg['data_collector'] == 'collect_china_leverage_data' and hasattr(GameDataBridge, reg['data_collector'])
    assert 'china_triple_leverage' in _BUILTIN_IDS
    assert 'china_triple_leverage' in {s['id'] for s in StrategicProjector.list_scenarios()}


def test_the_trade_bot_reads_the_key_this_scenario_publishes():
    from Flask.modules.tradebot import engine_v2, v2_inputs
    assert 'china_triple_leverage' in engine_v2.SCENARIO_ASSET_DIRECTION
    assert v2_inputs._SCENARIO_KEYS['china_triple_leverage'] == 'game_theory:china_triple_leverage:latest'


def test_evidence_of_lever_use_raises_the_escalation_belief():
    scenario = ChinaTripleLeverageScenario()
    calm, tense = scenario.analyze(dict(CALM)), scenario.analyze(dict(TENSE))
    assert tense.ds_metrics['belief'] > calm.ds_metrics['belief']
    assert tense.ds_metrics['plausibility'] > calm.ds_metrics['plausibility']
    assert set(tense.equilibrium_strategies['china']) == set(CN_STRATEGIES)
    assert set(tense.equilibrium_strategies['tech_coalition']) == set(WEST_STRATEGIES)
    active = tense.metadata['conditions']['active_modifiers']
    assert {'mineral_dominance', 'western_pressure', 'chinese_retaliation', 'taiwan_coupling', 'ai_price_war'} <= set(active)
    assert calm.metadata['conditions']['active_modifiers'] == []


def test_no_data_means_ignorance_not_an_invented_status_quo():
    result = ChinaTripleLeverageScenario().analyze({'sources_available': []})
    assert result.ds_metrics['ignorance'] == pytest.approx(1.0)
    assert result.ds_metrics['belief'] == pytest.approx(0.0)


def test_the_summary_carries_what_both_trade_bot_engines_read():
    projector = StrategicProjector()
    projector.analyze('china_triple_leverage', dict(TENSE))
    summary = projector.get_summary('china_triple_leverage')
    for key in ('escalation_belief', 'escalation_plausibility', 'ds_ignorance', 'overall_risk', 'game_value'):
        assert key in summary
    json.dumps(summary, default=str)                      # publiable dans Redis


def test_the_collector_reads_relations_concentration_markets_taiwan_and_media():
    store = {
        'relations:summary:latest': {'countries': {'CN': {'against_7d': 4, 'against_30d': 12, 'by_30d': 3,
                                                          'eased_30d': 1, 'shifts_30d': 2}}},
        'flux:hhi_temporal:GALLIUM': {'series': [{'hhi': 0.5}, {'hhi': 0.9}]},
        'flux:hhi_temporal:GERMANIUM': {'series': [{'hhi': 0.7}]},
        'game_theory:taiwan:latest': {'escalation_belief': 0.31},
        'investo:facteur_z': [{'id': 'rare', 'z': -2.2}, {'id': 'semi', 'z': 1.1}, {'id': 'health', 'z': 5.0}],
    }
    for sym, chg in (('REMX', 4.0), ('MP', 6.0), ('SOXX', -1.0), ('NVDA', -3.0), ('BZ=F', 1.2)):
        store.update(_price(sym, 100.0, chg))
    data = _bridge(store).collect_china_leverage_data()
    assert (data['measures_against_cn_7d'], data['measures_by_cn_30d'], data['eased_cn_30d']) == (4, 3, 1)
    assert data['hhi_critical'] == pytest.approx(0.8)               # dernière année de chaque matériau
    assert data['minerals_vs_semis_pct'] == pytest.approx(7.0)     # (4 + 6) / 2 - (-1 - 3) / 2
    assert data['taiwan_escalation_belief'] == 0.31 and data['sector_dissonance'] == 2.2
    assert data['brent_change_pct'] == 1.2
    assert {'relations:summary:latest', 'flux:hhi_temporal:{material}', 'game_theory:taiwan:latest',
            'investo:facteur_z'} <= set(data['sources_available'])
    observed = ('relations_available', 'hhi_critical', 'minerals_vs_semis_pct', 'sector_dissonance')
    assert all(data['_inputs'][k]['status'] == 'measured' for k in observed)


def test_a_country_absent_from_the_relations_summary_counts_zero_measures():
    data = _bridge({'relations:summary:latest': {'countries': {'RU': {'against_7d': 3}}}}).collect_china_leverage_data()
    assert data['relations_available'] is True and data['measures_against_cn_30d'] == 0
    assert 'relations_available' not in _bridge({}).collect_china_leverage_data()


# ── Canaux sans écrivain, reconnectés pour les cinq scénarios ───────────────────────────────────────────────────────

def test_market_data_now_comes_from_the_price_cache():
    store = {}
    store.update(_price('^VIX', 21.5, 4.0))
    store.update(_price('CL=F', 88.0, 1.0, prefix='commodity'))
    store.update(_price('TSM', 180.0, -2.5, prefix='stock'))
    market = _bridge(store)._get_market_data()
    assert market['^VIX'] == {'price': 21.5, 'change_pct': 4.0}
    assert market['CL=F']['price'] == 88.0 and market['TSM']['change_pct'] == -2.5
    # market:tickers:latest n'a aucun écrivain : plus jamais lue (catalogue commun des sources, S3b)
    assert _bridge({'market:tickers:latest': {'^VIX': {'price': 30}}})._get_market_data() == {}


def test_logistics_stress_now_comes_from_the_lsi_key():
    assert _bridge({'economic:logistics_stress:signals': {'score': 57.3, 'level': 'elevated'}})._get_lsi() == {
        'composite_score': 57.3, 'level': 'elevated'}
    assert _bridge({})._get_lsi() == {}
    taiwan = _bridge({'economic:logistics_stress:signals': {'score': 57.3}}).collect_taiwan_data()
    assert taiwan['lsi_score'] == 57.3
