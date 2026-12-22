"""
Provenance des preuves des scénarios et déclencheurs alimentés (S3b, 15 octobre 2026).

Avant cet audit, le Trade-Bot lisait les conclusions des scénarios (croyance, plausibilité, ignorance) sans savoir
qu'elles reposaient en partie sur des valeurs par défaut : un transit AIS absent valait 0 % et donnait une masse 0,5 au
statu quo, la clé presse d'Ormuz était cherchée sous « Hormuz », le LSI était déclaré disponible même absent, et 17
déclencheurs étaient des constantes (porte-avions présent, soutien iranien vrai, découplage 35, posture nucléaire...).
"""

import json

import pytest

from Flask.lib.data_catalog import store_reader
from Flask.modules.game_theory.data_bridge import GameDataBridge
from Flask.modules.game_theory.projector import StrategicProjector
from Flask.modules.game_theory.scenarios.kashmir import KashmirScenario
from Flask.modules.game_theory.scenarios.ormuz import OrmuzScenario
from Flask.modules.game_theory.scenarios.red_sea import RedSeaScenario
from Flask.modules.game_theory.scenarios.taiwan import TaiwanScenario
from Flask.modules.tradebot.config import yf_cache_key

SCENARIOS = ('ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage')
COLLECTORS = {'ormuz': 'collect_ormuz_data', 'red_sea': 'collect_red_sea_data', 'taiwan': 'collect_taiwan_data',
              'kashmir': 'collect_kashmir_data', 'china_triple_leverage': 'collect_china_leverage_data'}


def bridge(store):
    return GameDataBridge(reader=store_reader(store))


def price(symbol, value, change, prefix='any'):
    return {yf_cache_key(f'yfinance_{prefix}_{symbol}'): {'data': {'current_price': value, 'change_percent': change}}}


def events(**themes):
    """event_signals du pont RSS : {thème: (articles sur 7 jours, articles sur 3 jours)}."""
    base = {t: {'articles': 0, 'recent': 0, 'score': 0.0} for t in
            ('pla_drills', 'taiwan_arms_sale', 'kashmir_tension', 'kashmir_terror', 'india_china_border',
             'india_pakistan_mediation')}
    for t, (n, recent) in themes.items():
        base[t] = {'articles': n, 'recent': recent, 'score': min(100.0, 30.0 * n)}
    return base


def summarize(store, sid):
    projector = StrategicProjector()
    projector.data_bridge = bridge(store)
    projector.analyze(sid)
    return projector.get_summary(sid)


# ── Aucune donnée : ignorance totale, jamais un statu quo inventé ─────────────────────────────────────────────────────

@pytest.mark.parametrize('sid', SCENARIOS)
def test_without_any_data_every_scenario_is_total_ignorance(sid):
    summary = summarize({}, sid)
    assert summary['ds_ignorance'] == pytest.approx(1.0) and summary['escalation_belief'] == pytest.approx(0.0)
    assert summary['data_coverage'] == 0.0 and summary['missing_sources']
    json.dumps(summary, default=str)


@pytest.mark.parametrize('cls', (OrmuzScenario, RedSeaScenario, TaiwanScenario, KashmirScenario))
def test_analyze_without_data_no_longer_uses_invented_defaults(cls):
    result = cls().analyze(None)
    assert result.ds_metrics['ignorance'] == pytest.approx(1.0)
    assert result.metadata['data_quality']['data_coverage'] == 0.0


def test_an_absent_transit_no_longer_counts_as_a_calm_status_quo():
    lsi_only = {'economic:logistics_stress:signals': {'score': 80.0}}
    with_calm_transit = dict(lsi_only, **{'lsi:transit:volumes': {'deltas': {'Ormuz': 0.0}}})
    a, b = summarize(lsi_only, 'ormuz'), summarize(with_calm_transit, 'ormuz')
    assert 'ais_transit' in a['missing_sources'] and 'ais_transit' not in b['missing_sources']
    # Le transit calme mesuré pèse vers le statu quo ; absent, il ne pèse pas
    assert b['escalation_plausibility'] < a['escalation_plausibility']
    assert a['input_provenance']['transit_delta_pct']['status'] == 'absent'


# ── Correctifs : clé presse d'Ormuz, faux LSI, provenance publiée ─────────────────────────────────────────────────────

def test_the_ormuz_press_signal_is_read_under_the_key_the_rss_bridge_publishes():
    data = bridge({'lsi:rss:signals': {'article_count': 500, 'passage_scores': {'Ormuz': 64.0}}}).collect_ormuz_data()
    assert data['rss_hormuz_severity'] == 64.0 and data['_inputs']['rss_hormuz_severity']['status'] == 'measured'
    # Corpus présent sans article sur Ormuz : 0 mesuré (rien de signalé), pas une absence
    data = bridge({'lsi:rss:signals': {'article_count': 500, 'passage_scores': {}}}).collect_ormuz_data()
    assert data['rss_hormuz_severity'] == 0.0
    # Corpus vide ou absent : pas de mesure
    assert 'rss_hormuz_severity' not in bridge({'lsi:rss:signals': {'article_count': 0}}).collect_ormuz_data()


def test_an_absent_lsi_is_no_longer_declared_available():
    data = bridge({}).collect_red_sea_data()
    assert 'lsi_score' not in data and data['_inputs']['lsi_score']['status'] == 'absent'
    assert 'economic:logistics_stress:signals' not in data['sources_available']


def test_a_stale_input_is_used_but_flagged_carried_with_its_age():
    store = {'lsi:transit:volumes': {'deltas': {'Ormuz': -35.0}}}
    data = GameDataBridge(reader=store_reader(store, ages={'lsi:transit:volumes': 3 * 3600})).collect_ormuz_data()
    prov = data['_inputs']['transit_delta_pct']
    assert data['transit_delta_pct'] == -35.0 and prov == {'status': 'carried', 'source': 'lsi:transit:volumes',
                                                           'age_s': 10800}
    assert OrmuzScenario().data_quality(data)['evidence_status']['ais_transit'] == 'carried'


# ── Déclencheurs autrefois constants ──────────────────────────────────────────────────────────────────────────────

def test_unsourced_triggers_are_unknown_never_invented():
    ormuz, red_sea = bridge({}).collect_ormuz_data(), bridge({}).collect_red_sea_data()
    taiwan, kashmir = bridge({}).collect_taiwan_data(), bridge({}).collect_kashmir_data()
    # Porte-avions et fret ont désormais une source (S3b-bis) : sans donnée, ils sont absents, pas inventés
    assert 'carrier_present' not in ormuz and ormuz['_inputs']['carrier_present']['status'] == 'absent'
    assert 'freight_tension_z' not in red_sea and red_sea['_inputs']['freight_tension_z']['status'] == 'absent'
    assert 'iran_support_detected' not in red_sea and red_sea['_inputs']['iran_support_detected']['status'] == 'unknown'
    assert 'us_carrier_pacific' not in taiwan and 'tech_decoupling_score' not in taiwan
    assert 'nuclear_posture_change' not in kashmir
    summary = summarize({}, 'red_sea')
    assert set(summary['unmeasured_inputs']) == {'iran_support_detected', 'egypt_suez_revenue_drop'}
    assert summarize({}, 'ormuz')['unmeasured_inputs'] == {} and summarize({}, 'taiwan')['unmeasured_inputs'] == {}


def test_taiwan_triggers_come_from_the_press_detector_markets_and_state_measures():
    store = {'lsi:rss:signals': {'article_count': 900, 'passage_scores': {},
                                 'event_signals': events(pla_drills=(5, 3), taiwan_arms_sale=(2, 0))},
             'relations:summary:latest': {'countries': {'CN': {'against_7d': 4, 'against_30d': 12, 'by_30d': 3}}}}
    store.update(price('TSM', 150.0, -5.0, 'stock'))
    store.update(price('SOXX', 200.0, -1.0))
    data = bridge(store).collect_taiwan_data()
    assert data['pla_exercises_active'] is True and data['us_arms_sale_recent'] is True
    assert data['tsm_vs_soxx_pct'] == -4.0 and data['tsmc_disruption_risk'] is True
    assert data['tech_decoupling_active'] is True and data['tech_decoupling_score'] == 15
    calm = dict(store, **{'lsi:rss:signals': {'article_count': 900, 'passage_scores': {}, 'event_signals': events()},
                          'relations:summary:latest': {'countries': {}}})
    calm.update(price('TSM', 150.0, 0.5, 'stock'))
    assert summarize(store, 'taiwan')['escalation_belief'] > summarize(calm, 'taiwan')['escalation_belief']
    result = TaiwanScenario().analyze(bridge(store).collect_taiwan_data())
    assert result.metadata['conditions']['tech_decoupling_active'] is True


def test_kashmir_now_has_a_press_feed_incidents_and_triggers():
    tense = {'lsi:rss:signals': {'article_count': 900, 'passage_scores': {},
                                 'event_signals': events(kashmir_tension=(6, 4), kashmir_terror=(3, 2),
                                                         india_china_border=(3, 2))},
             'sec:acled:recent': {'events': [
                 {'country': 'India', 'location': 'Poonch, Jammu and Kashmir', 'fatalities': 7,
                  'event_type': 'Violence against civilians'},
                 {'country': 'Pakistan', 'location': 'Kotli', 'fatalities': 1, 'event_type': 'Battles'},
                 {'country': 'India', 'location': 'Manipur', 'fatalities': 3, 'event_type': 'Battles'}]}}
    data = bridge(tense).collect_kashmir_data()
    assert data['rss_kashmir_severity'] == 100.0 and data['kashmir_incidents_7d'] == 2       # Manipur exclu
    assert data['terror_attack_recent'] is True and data['lac_tension'] is True and data['mediation_active'] is False
    calm = {'lsi:rss:signals': {'article_count': 900, 'passage_scores': {},
                                'event_signals': events(india_pakistan_mediation=(3, 3))}}
    calm_data = bridge(calm).collect_kashmir_data()
    assert calm_data['mediation_active'] is True and 'kashmir_incidents_7d' not in calm_data
    assert summarize(tense, 'kashmir')['escalation_belief'] > summarize(calm, 'kashmir')['escalation_belief']


def test_acled_absence_is_not_a_measured_calm():
    data = bridge({'sec:acled:recent': {'events': [{'country': 'Brazil', 'location': 'Rio'}]}}).collect_red_sea_data()
    assert 'incident_count' not in data and 'us_strikes_reported' not in data
    summary = summarize({'sec:acled:recent': {'events': []}}, 'ormuz')
    assert 'military_osint' not in summary['missing_sources']        # hors de la couverture : positif seulement


def test_red_sea_incidents_on_the_coast_and_us_strikes():
    store = {'sec:acled:recent': {'events': [
        {'country': 'Yemen', 'location': 'Al Hudaydah port', 'actors': {'actor1': 'Ansar Allah', 'actor2': 'Civilians'}},
        {'country': 'Yemen', 'location': 'Sanaa',
         'actors': {'actor1': 'Military Forces of the United States', 'actor2': 'Ansar Allah'}},
        {'country': 'Yemen', 'location': 'Marib', 'actors': 'Government vs Houthi'}]}}
    data = bridge(store).collect_red_sea_data()
    assert data['incident_count'] == 1 and data['us_strikes_reported'] is True       # Marib : guerre civile, exclue


def test_state_measures_and_ormuz_diplomatic_tension_come_from_the_relations_module():
    tense = {'relations:summary:latest': {'countries': {'IR': {'against_7d': 3, 'against_30d': 14, 'eased_30d': 0}}}}
    data = bridge(tense).collect_ormuz_data()
    assert data['diplomatic_score'] == pytest.approx(15 / 16, abs=1e-3) and data['measures_against_ir_30d'] == 14
    eased = {'relations:summary:latest': {'countries': {'IR': {'against_30d': 1, 'eased_30d': 6}}}}
    assert bridge(eased).collect_ormuz_data()['diplomatic_score'] < 0.3
    assert summarize(tense, 'ormuz')['escalation_belief'] > summarize(eased, 'ormuz')['escalation_belief']


def test_the_sector_facteur_z_replaces_the_key_nobody_writes():
    store = {'investo:facteur_z': [{'id': 'energy', 'z': 2.4}, {'id': 'agri', 'z': -0.4}, {'id': 'semi', 'z': 0.2},
                                   {'id': 'defense', 'z': None}],
             'facteur_z:latest': {'delta_24h': 50}}
    assert bridge(store).collect_ormuz_data()['sector_dissonance'] == 2.4
    assert bridge(store).collect_red_sea_data()['sector_dissonance'] == 2.4
    assert bridge(store).collect_taiwan_data()['sector_dissonance'] == 0.2
    assert 'sector_dissonance' not in bridge(store).collect_kashmir_data()       # défense non mesurée
    assert all('facteur_z_delta' not in getattr(b, c)() for b in (bridge(store),) for c in COLLECTORS.values())


def test_the_summary_publishes_coverage_and_the_provenance_of_every_input():
    store = {'lsi:transit:volumes': {'deltas': {'Suez': -45.0}},
             'economic:logistics_stress:signals': {'score': 65.0}}
    summary = summarize(store, 'red_sea')
    assert 0 < summary['data_coverage'] < 1
    assert summary['evidence_status']['ais_transit'] == 'measured'
    assert summary['input_provenance']['suez_transit_delta_pct']['source'] == 'lsi:transit:volumes'
    assert 'shipping_rates' in summary['missing_sources']
