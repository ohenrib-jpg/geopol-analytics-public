"""
Calcul des risques des matériaux : étapes chronométrées et bornées, données du matériau collectées une fois pour ses trois
régions (décision de l'auteur du 07/12/2026, addendum 144, § 8).

Constat (relevé A9 du 07/12) : des calculs de 5 à 10 minutes (lithium 304 s, nickel 319 s, arsenic 515 s, manganèse
622 s) faisaient manquer au calcul horaire sa limite de temps, et un passage a encore été tué. Le journal ne donnait que la
durée du calcul entier. La production, la gouvernance et les prix, qui ne dépendent pas de la région, étaient redemandés
pour chacune des trois régions.

Ces tests échouent sur l'ancien code : une étape qui bloque bloquait tout le calcul, sans le dire ; chaque région
recollectait les données du matériau ; le rapport ne portait aucune durée. Les clients et l'agrégateur sont des
doublures : ils prouvent la logique, pas la vitesse des API réelles (commande A9 de ETAT_AVANCEMENT.md, journal du calcul
horaire, lignes « calcul lent »).
"""

import time

import pytest

from Flask.fluxStrategiques import data_collector as dc
from Flask.fluxStrategiques.data_collector import FluxStrategiquesDataCollector
from Flask.fluxStrategiques.tests.test_verite_v1 import _aggregator

INFO = {'main_producers': ['CN', 'RU'], 'yfinance_proxies': ['GAL'], 'eurostat_cn_code': '81129289',
        'world_bank_indicator': 'X.GAL'}


@pytest.fixture
def collector(monkeypatch):
    calls = {'production': 0, 'gouvernance': 0, 'prix': 0, 'commerce': 0}
    c = FluxStrategiquesDataCollector()

    def count(stage, value, pause=0.0):
        def fn(*a, **k):
            calls[stage] += 1
            time.sleep(pause)
            return value
        return fn
    c.get_mineral_production_data = count('production', {'CN': 600.0, 'RU': 40.0})
    c.get_wgi_governance_scores = count('gouvernance', {'CN': {'political_stability': -0.4}})
    c.get_price_history = count('prix', {'GAL': [100.0, 101.0, 99.5]})
    c.get_trade_data = count('commerce', {'import_dependency': 0.9, 'data_source': 'eurostat'})
    return c, calls, count


def test_a_stage_that_blocks_is_cut_and_the_report_says_so(collector, monkeypatch):
    c, calls, count = collector
    monkeypatch.setattr(dc, 'STAGE_TIMEOUT_S', 0.2, raising=False)
    c.get_trade_data = count('commerce', {'import_dependency': 0.9}, pause=1.5)       # appel qui ne répond pas
    started = time.monotonic()
    data = c.get_comprehensive_data('GALLIUM', INFO, 'EU27')
    assert time.monotonic() - started < 1.0                         # avant : le calcul attendait l'appel bloqué
    assert data['trade_data'] is None and data['timeouts'] == ['commerce']
    assert data['production_data'] == {'CN': 600.0, 'RU': 40.0}
    assert set(data['timings']) == {'production', 'gouvernance', 'prix', 'commerce'}
    assert 0.15 <= data['timings']['commerce'] < 1.0


def test_the_material_data_is_collected_once_for_its_three_regions(collector, monkeypatch):
    c, calls, _ = collector
    reports = [c.get_comprehensive_data('GALLIUM', INFO, region) for region in ('EU27', 'AMERICAS', 'ASIAPAC')]
    # Avant : production, gouvernance et prix redemandés pour chaque région (3 fois chacun)
    assert calls == {'production': 1, 'gouvernance': 1, 'prix': 1, 'commerce': 3}
    assert [r['material_memo'] for r in reports] == [False, True, True]
    assert all(r['production_data'] == {'CN': 600.0, 'RU': 40.0} for r in reports)
    reports[1]['production_data']['CN'] = 0.0                       # une région ne modifie pas les données d'une autre
    assert c.get_comprehensive_data('GALLIUM', INFO, 'EU27')['production_data']['CN'] == 600.0
    monkeypatch.setattr(dc, 'MATERIAL_MEMO_S', -1, raising=False)    # passage suivant : collecte à nouveau
    c.get_comprehensive_data('GALLIUM', INFO, 'EU27')
    assert calls['production'] == 2


def test_the_report_carries_stage_durations_and_a_blocked_media_stage_is_cut(monkeypatch):
    monkeypatch.setattr(dc, 'STAGE_TIMEOUT_S', 0.2, raising=False)
    agg = _aggregator({'data_sources': [], 'timings': {'production': 0.4, 'commerce': 0.1}, 'timeouts': []})

    def media(code):
        time.sleep(1.5)
        return {'risk_score': 70.0}
    agg._compute_media_intelligence = media
    started = time.monotonic()
    report = agg.analyze_material_risk('GALLIUM')
    assert time.monotonic() - started < 1.0                          # avant : le calcul attendait les médias
    assert report['indicators']['media_intelligence'] is None
    assert report['timeouts'] == ['medias']
    assert report['timings']['production'] == 0.4 and 0.15 <= report['timings']['medias'] < 1.0


def test_a_stage_runs_in_the_application_context_of_its_caller():
    # Le calcul horaire tourne dans un contexte d'application Flask ; un fil ne le reçoit pas de lui-même, et une étape
    # qui lit current_app (prix, presse, enrichissement narratif) échouerait à chaque fois
    from flask import Flask, current_app
    app = Flask('essai')
    timings, timeouts = {}, []
    with app.app_context():
        name = dc.bounded_stage('prix', lambda: current_app.name, timings, timeouts)
    assert name == 'essai' and timeouts == [] and 'prix' in timings


def test_the_media_signal_is_computed_once_for_the_three_regions_of_a_material(monkeypatch):
    # Relevé A9 du 07/12 au soir : les médias, l'étape la plus lente (15 à 43 s), ne dépendent pas de la région et
    # étaient recalculés pour chacune des trois régions d'un matériau
    calls = []
    agg = _aggregator({'data_sources': []})

    def media(code):
        calls.append(code)
        return {'risk_score': 70.0, 'sources': ['GDELT']}
    agg._compute_media_intelligence = media
    reports = [agg.analyze_material_risk('GALLIUM', region=r) for r in ('EU27', 'AMERICAS', 'ASIAPAC')]
    assert calls == ['GALLIUM']                                          # avant : ['GALLIUM'] × 3
    assert [r['media_memo'] for r in reports] == [False, True, True]
    assert all(r['indicators']['media_intelligence'] == {'risk_score': 70.0, 'sources': ['GDELT']} for r in reports)
    reports[1]['indicators']['media_intelligence']['risk_score'] = 0.0   # une région ne modifie pas celle d'une autre
    assert agg.analyze_material_risk('GALLIUM', region='EU27')['indicators']['media_intelligence']['risk_score'] == 70.0
    agg.analyze_material_risk('COBALT', region='EU27')                   # un autre matériau a son propre calcul
    monkeypatch.setattr(dc, 'MATERIAL_MEMO_S', -1, raising=False)        # passage suivant : calcul à nouveau
    agg.analyze_material_risk('GALLIUM', region='EU27')
    assert calls == ['GALLIUM', 'COBALT', 'GALLIUM']


def test_a_media_stage_cut_by_its_delay_is_said_for_each_region(monkeypatch):
    monkeypatch.setattr(dc, 'STAGE_TIMEOUT_S', 0.2, raising=False)
    agg = _aggregator({'data_sources': []})

    def media(code):
        time.sleep(1.0)
        return {'risk_score': 70.0}
    agg._compute_media_intelligence = media
    reports = [agg.analyze_material_risk('GALLIUM', region=r) for r in ('EU27', 'AMERICAS')]
    assert [r['timeouts'] for r in reports] == [['medias'], ['medias']]
    assert all(r['indicators']['media_intelligence'] is None for r in reports)

