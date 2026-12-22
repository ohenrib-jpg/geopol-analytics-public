"""
Indice maison de tension du fret conteneurs (S3b-bis, 15 octobre 2026) : reroutage AIS par le Cap, panier d'armateurs
contre le marché mondial, congestion des ports des deux routes ; assureurs maritimes et distributeurs de carburant en
observation ; indice de perturbation par zone (persistance radio du SDR et ports de la zone).
"""

import math
from datetime import date, datetime, timedelta

import pytest

from Flask.modules.economic import freight_tension as ft

NOW = datetime(2026, 10, 15, 14)
CAPE, BAB = ft.CAPE, ft.BAB


def snapshot(cape, bab, covered=(CAPE, BAB)):
    passages = {p: 0 for p in covered}
    mix = {}
    for p, n in ((CAPE, cape), (BAB, bab)):
        if p in covered and n:
            passages[p] = n
            mix[p] = {'cargo': {'count': n, 'pct': 60.0}, 'tanker': {'count': 3, 'pct': 40.0}}
    return {'passages': passages, 'cargo_mix': mix, 'no_coverage': [p for p in (CAPE, BAB) if p not in covered]}


def closes(start, n, drift=0.0, jump_last=0.0, wiggle=0.01, phase=0.0):
    out, p = [], 100.0
    for i in range(n):
        p *= math.exp(drift + wiggle * math.sin(i * 1.7 + phase))
        if i == n - 1:
            p *= math.exp(jump_last)
        out.append((start + timedelta(days=i), p))
    return out


# ── Reroutage ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_cape_share_needs_both_passages_covered_and_enough_cargo():
    assert ft.cape_share(snapshot(6, 14)) == 0.3
    assert ft.cape_share(snapshot(0, 12)) == 0.0                                   # passage couvert, aucun cargo
    assert ft.cape_share(snapshot(6, 14, covered=(BAB,))) is None                   # le Cap sans couverture AIS
    assert ft.cape_share(snapshot(1, 2)) is None                                    # trop peu de cargos


def test_rerouting_is_measured_against_the_ais_week_then_its_own_daily_history():
    calm = [snapshot(4, 16) if i % 2 else snapshot(5, 15) for i in range(30)]
    comp = ft.reroute_component(snapshot(12, 8), calm, [])
    assert comp['status'] == 'measured' and comp['baseline'] == 'ais_7d' and comp['z'] > 3
    assert ft.reroute_component(snapshot(12, 8), calm[:5], [])['status'] == 'warming'
    daily = [{'date': f'2026-09-{d:02d}', 'reroute_share': 0.2 + 0.01 * (d % 3)} for d in range(1, 15)]
    comp = ft.reroute_component(snapshot(12, 8), calm, daily)
    assert comp['baseline'] == 'daily' and comp['z'] > 3
    assert ft.reroute_component(snapshot(6, 14, covered=(BAB,)), calm, daily)['status'] == 'absent'


# ── Marché : armateurs contre le marché mondial ───────────────────────────────────────────────────────────────────────

def test_container_lines_jumping_against_the_world_market_raise_the_market_component():
    start = date(2025, 10, 1)
    bench = closes(start, 120)
    lines = {s: closes(start, 120, jump_last=0.25, phase=1.3) for s, _ in ft.BASKETS['container_lines']['symbols']}
    comp = ft.basket_component(dict(lines, ACWI=bench), list(lines), bench)
    assert comp['status'] == 'measured' and comp['z'] > 3 and comp['relative_return_pct'] > 20
    calm = {s: closes(start, 120, phase=1.3) for s in lines}
    assert abs(ft.basket_component(calm, list(calm), bench)['z']) < 2
    assert ft.basket_component({}, list(lines), bench)['status'] == 'absent'
    assert ft.basket_component({s: closes(start, 15) for s in lines}, list(lines), closes(start, 15))['status'] == 'warming'


# ── Congestion portuaire ──────────────────────────────────────────────────────────────────────────────────────────────

def test_cape_route_ports_filling_while_suez_route_ports_empty_is_congestion():
    hist = [{'date': f'2026-09-{d:02d}', 'ports': {'ZADUR': 50 + d % 3, 'MAPTM': 55, 'DJJIB': 50, 'GRPIR': 52}}
            for d in range(1, 16)]
    now = {'ZADUR': {'occupancy': 80}, 'MAPTM': {'occupancy': 75}, 'DJJIB': {'occupancy': 30}, 'GRPIR': {'occupancy': 45}}
    comp = ft.congestion_component(now, hist)
    assert comp['status'] == 'measured' and comp['gap'] == 40.0 and comp['z'] > 3
    assert ft.congestion_component({'ZADUR': {'occupancy': 80}}, hist)['status'] == 'absent'
    assert ft.congestion_component(now, hist[:4])['status'] == 'warming'


# ── Indice composite, observation, zones ──────────────────────────────────────────────────────────────────────────────

def test_the_index_averages_available_components_and_publishes_its_coverage():
    z, cov = ft.composite({'reroute': {'z': 2.0}, 'market': {'z': 1.0}, 'congestion': {'z': None}})
    assert cov == 0.75 and z == pytest.approx((0.4 * 2 + 0.35 * 1) / 0.75, abs=1e-3)
    assert ft.composite({}) == (None, 0.0)
    assert ft.level(2.1) == 'crise' and ft.level(-1.2) == 'détente' and ft.level(None) is None


def test_build_publishes_components_observation_channels_and_zone_hints():
    start = date(2025, 10, 1)
    bench = closes(start, 120)
    series = {s: closes(start, 120, jump_last=0.2, phase=1.3) for s, _ in ft.basket_symbols()}
    series['ACWI'] = bench
    calm = [snapshot(4, 16) for _ in range(30)]
    from Flask.modules.satellite.port_engine import METHOD
    ports_hist = [{'date': (NOW.date() - timedelta(days=d)).isoformat(), 'method': METHOD,
                   'ports': {'DJJIB': 50 + d % 2, 'ZADUR': 50, 'MAPTM': 50, 'GRPIR': 50}} for d in range(1, 16)]
    ports = {'ports': {c: {'occupancy': v, 'method': 'sar'}
                       for c, v in (('DJJIB', 10), ('ZADUR', 50), ('MAPTM', 50), ('GRPIR', 50))}}
    today = NOW.date()
    sdr = {'red_sea': {(today - timedelta(days=d)).isoformat(): {'military': 2} for d in range(4)}}
    result = ft.build(snapshot(12, 8), calm, ports, ports_hist, series, [], sdr, NOW)
    assert result['version'] == 'f1' and result['coverage'] == 1.0 and result['z'] > 1
    assert set(result['observation']) == {'marine_insurers', 'fuel_distributors'}
    assert result['observation']['marine_insurers']['status'] == 'measured'
    assert result['zones']['red_sea'] == dict(result['zones']['red_sea'], sdr_days=4, disruption_hint=True)
    assert result['zones']['gulf']['disruption_hint'] is False
    entry = ft.history_entry(result, today)
    assert entry['reroute_share'] == 0.6 and ft.append_history([entry], entry, today) == [entry]


def test_nothing_measured_gives_no_index_rather_than_zero():
    result = ft.build(None, None, None, None, {}, None, None, NOW)
    assert result['z'] is None and result['coverage'] == 0.0 and result['level'] is None


def test_every_basket_symbol_is_archived_with_the_price_universe():
    from Flask.modules.archive.prices import BY_SYMBOL
    assert {s for s, _ in ft.basket_symbols()} | {ft.BENCHMARK} <= set(BY_SYMBOL)
    assert len(ft.BASKETS['container_lines']['symbols']) == 5


# ── Trade-Bot : lecture en observation ────────────────────────────────────────────────────────────────────────────────

def test_the_trade_bot_archives_a_compact_freight_reading():
    import json
    from Flask.modules.tradebot import v2_inputs

    class R:
        def __init__(self, kv):
            self.kv = kv

        def get(self, k):
            return self.kv.get(k)

        def ttl(self, k):
            return -1 if k in self.kv else -2

    value = {'version': 'f1', 'computed_at': datetime.utcnow().isoformat(), 'z': 1.4, 'level': 'tension',
             'coverage': 0.75, 'components': {'reroute': {'z': 2.0, 'share': 0.55}, 'market': {
                 'z': 1.1, 'relative_return_pct': 6.2}, 'congestion': {'z': None}},
             'observation': {'marine_insurers': {'z': -0.4, 'relative_return_pct': -1.0},
                             'fuel_distributors': {'z': 0.8, 'relative_return_pct': 2.0}},
             'zones': {'red_sea': {'sdr_days': 4, 'port_z': -2.1, 'disruption_hint': True}}}
    reading = v2_inputs.freight_reading(R({v2_inputs.FREIGHT_KEY: json.dumps(value)}))
    assert reading['z'] == 1.4 and reading['cape_share'] == 0.55 and reading['components']['congestion'] is None
    assert reading['insurers'] == {'z': -0.4, 'relative_return_pct': -1.0}
    assert reading['zones']['red_sea'] == {'sdr_days': 4, 'port_z': -2.1, 'hint': True}
    old = dict(value, computed_at=(datetime.utcnow() - timedelta(hours=12)).isoformat())
    assert v2_inputs.freight_reading(R({v2_inputs.FREIGHT_KEY: json.dumps(old)})) is None
    assert v2_inputs.freight_reading(R({})) is None
