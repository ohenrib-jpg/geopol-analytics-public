"""
S3c (15/10/2026) : report des entrées géopolitiques absentes, avec leur âge, et couche corruption lue dans l'Investo-Meter.

Archive du 10 au 15 octobre : le score géopolitique sautait d'au moins 5 points à 37 % des scans, en partie parce qu'une
entrée manquait un scan (météo spatiale présente 28 % du temps, panne des sanctions de 2 h 54, moyenne des deux clés OMEGA
à moitié absente) ; la couche corruption n'était jamais renseignée (résumé décrit par nom de pays en français).
"""

import json
import types
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import signal_aggregator as sa
from Flask.modules.tradebot.tests.test_signal_hygiene import FakeRedis

NOW = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)


def _mem(value, hours_ago):
    return {'value': value, 'at': (NOW - timedelta(hours=hours_ago)).isoformat()}


def test_the_maximum_ages_are_those_validated_on_15_october():
    m = sa.GEO_CARRY_MAX_S
    assert m['omega_risk'] == m['omega_resonance'] == 2 * 3600
    assert m['space_weather'] == 6 * 3600 and m['sanctions'] == m['corruption'] == 24 * 3600
    assert 'rss' not in m                       # une absence de presse est une information : jamais reportée


def test_a_present_input_is_remembered_and_an_absent_one_carried_within_its_age():
    shared = {'omega_risk': 70.0, 'omega_resonance': None, 'space_weather': {}, 'sanctions': {}}
    memory = {'omega_resonance': _mem(55.0, 1.5), 'space_weather': _mem({'kp': 3}, 5.0), 'sanctions': _mem({'total': 9}, 30)}
    carried, updates = sa.carry_geo_inputs(shared, memory, NOW)
    assert updates['omega_risk']['value'] == 70.0 and 'omega_resonance' not in updates
    assert shared['omega_resonance'] == 55.0 and carried['omega_resonance'] == 5400
    assert shared['space_weather'] == {'kp': 3} and carried['space_weather'] == 18000
    assert shared['sanctions'] == {} and 'sanctions' not in carried          # 30 h > 24 h : absente


def test_a_real_change_is_never_smoothed():
    shared = {'omega_risk': 100.0}                    # bascule ÉLEVÉ → CRITIQUE : lecture d'OMEGA, gardée telle quelle
    carried, updates = sa.carry_geo_inputs(shared, {'omega_risk': _mem(70.0, 0.5)}, NOW)
    assert shared['omega_risk'] == 100.0 and carried == {} and updates['omega_risk']['value'] == 100.0


def test_a_future_or_unreadable_memory_is_ignored():
    shared = {}
    carried, _ = sa.carry_geo_inputs(shared, {'space_weather': {'value': {'kp': 2}, 'at': 'hier'},
                                              'sanctions': _mem({'total': 3}, -1)}, NOW)
    assert carried == {} and 'space_weather' not in shared and 'sanctions' not in shared


def test_corruption_comes_from_the_investo_meter_by_iso_code():
    countries = [{'code': 'CN', 'risk_breakdown': {'corruption': 59.6}},
                 {'code': 'NO', 'risk_breakdown': {'corruption': 6.0}},
                 {'code': 'XX', 'risk_breakdown': {'corruption': None}}, {'label': 'sans code'}]
    by_country = sa.investo_corruption(countries)
    assert by_country == {'CN': 59.6, 'NO': 6.0} and sa.investo_corruption(None) == {}
    agg = sa.SignalAggregator()
    shared = {'corruption': by_country}
    assert agg._geo_corruption(shared, 'X', {'country_expo': ['CN', 'NO']}) == pytest.approx(32.8)
    assert agg._geo_corruption(shared, 'X', {'country_expo': ['FR']}) is None
    assert agg._geo_corruption({}, 'X', {'country_expo': ['CN']}) is None


@pytest.fixture
def scan_env(monkeypatch):
    assets = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast', 'tickers': ['GC=F'],
                       'country_expo': ['CN']}}
    monkeypatch.setattr(sa, 'get_tracked_assets', lambda: assets)
    monkeypatch.setattr(sa.SignalAggregator, '_batch_rss_sentiment', lambda self, t, rc=None: {})
    from Flask.modules.tradebot import cache_contract
    readings = {}

    def batch(rc, keys):
        return {name: types.SimpleNamespace(value=readings.get(name), present=name in readings) for name in keys}
    monkeypatch.setattr(cache_contract, 'batch_read_contracted', batch)
    return FakeRedis(), readings


def test_the_periodic_scan_carries_missing_inputs_and_archives_their_age(scan_env):
    rc, readings = scan_env
    rc.kv['investo:countries'] = json.dumps([{'code': 'CN', 'risk_breakdown': {'corruption': 59.6}}])
    # Lecture complète, de la forme publiée par le SDR (un score de météo spatiale exige Kp, Dst, protons GOES et état)
    readings.update(space_weather={'kp': 5, 'dst': -20, 'goes_sep_active': False, 'ionospheric_state': 'disturbed'},
                    sanctions_summary={'total': 120, 'data': []})
    agg = sa.SignalAggregator()
    first = agg.scan(rc, persist=True)
    gold = agg._geo_parts['GOLD']
    assert gold['corruption'] == 59.6 and gold['space_weather'] is not None and gold['sanctions'] is not None
    assert first['v2_observation']['readings']['geo_carried'] == {}
    assert set(json.loads(rc.h[sa.GEO_CARRY_KEY]['space_weather'])) == {'value', 'at'}

    # Scan suivant : la météo spatiale et les sanctions manquent, elles sont reportées avec leur âge
    readings.clear()
    second = agg.scan(rc, persist=True)
    parts = agg._geo_parts['GOLD']
    assert parts['space_weather'] == gold['space_weather'] and parts['sanctions'] == gold['sanctions']
    carried = second['v2_observation']['readings']['geo_carried']
    assert set(carried) == {'space_weather', 'sanctions'}          # la corruption (Investo-Meter) reste lue
    assert all(age >= 1 for age in carried.values())
    # Un scan d'affichage lit la mémoire sans l'avancer
    before = dict(rc.h[sa.GEO_CARRY_KEY])
    readings.update(space_weather={'kp': 1})
    agg.scan(rc)
    assert rc.h[sa.GEO_CARRY_KEY] == before
