"""
O3 — concentration des paris et réexamen des ordres refusés faute de place (décisions de l'auteur du 11/11/2026).

Constat (export du 11/11/2026) : le 09/11, les 13 ordres en attente du v2 ont été refusés par le plafond de 8 positions
et aucun n'est revenu quand trois positions ont fermé ; les deux carnets vendaient ensemble les semi-conducteurs et les
métaux sur une même source d'OMEGA, sans plafond commun (le v1 n'en avait aucun ; celui du v2 ne couvrait que cinq
scénarios). Ces tests échouent sur l'ancien code (modules absents, plafond de 8). Les carnets et Redis sont des
doublures : ils prouvent la logique, pas l'état des carnets du serveur (commande de contrôle dans la PR).
"""

import json
from datetime import datetime, timedelta, timezone

from Flask.modules.tradebot import blocked_orders, concentration
from Flask.modules.tradebot.rhythm import select_candidates
from Flask.modules.tradebot.risk_manager import MAX_SIMULTANEOUS_BY_LAYER, RiskManager
from Flask.modules.tradebot.risk_v2 import RiskManagerV2

NOW = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)

PUBLICATION = {'assets': {
    'NVDA': {'direction': 'down', 'driver': 'theatre:CN',
             'intelligence': {'direction': 'down', 'driver': 'theatre:CN'}},
    'AMD': {'direction': 'down', 'driver': 'theatre:CN', 'intelligence': {'direction': 'down', 'driver': 'theatre:CN'}},
    'ASML': {'direction': 'down', 'driver': 'theatre:CN',
             'intelligence': {'direction': 'down', 'driver': 'theatre:CN'}},
    'SP500': {'direction': 'down', 'driver': 'mecanisme:orientation',
              'intelligence': {'direction': None, 'driver': None}},
    'BRENT': {'direction': None, 'driver': None, 'intelligence': {'direction': None, 'driver': None}},
}}


class FakePM:
    def __init__(self, positions=(), cash=100_000.0):
        self.positions = [dict(p) for p in positions]
        self.state = {'cash': cash, 'total_value': 100_000.0, 'drawdown_pct': 0.0, 'circuit_breaker': False}

    def get_state(self):
        return dict(self.state)

    def get_open_positions(self):
        return list(self.positions)


class FakeRedis:
    def __init__(self):
        self.h = {}

    def hset(self, key, field, value):
        self.h.setdefault(key, {})[field] = value

    def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def hdel(self, key, *fields):
        for f in fields:
            self.h.get(key, {}).pop(f, None)

    def expire(self, key, ttl):
        pass


def _pos(asset, layer='medium', value=3000):
    return {'asset_id': asset, 'layer': layer, 'position_value': value}


# ── Moteurs dominants ────────────────────────────────────────────────────────

def test_each_engine_reads_the_driver_of_the_direction_it_reads():
    full = concentration.drivers(PUBLICATION, intelligence=False)
    intel = concentration.drivers(PUBLICATION, intelligence=True)
    assert full['SP500'] == 'mecanisme:orientation' and 'SP500' not in intel     # v1 : direction complète
    assert intel['NVDA'] == full['NVDA'] == 'theatre:CN'
    assert 'BRENT' not in full                                                    # sans direction : aucun groupe
    assert concentration.drivers(None, intelligence=True) is None                 # publication absente : dite


def test_a_third_bet_on_the_same_driver_is_refused_in_both_books():
    held = [_pos('NVDA'), _pos('AMD')]
    drivers = concentration.drivers(PUBLICATION, intelligence=True)
    ok, why = RiskManagerV2(FakePM(held), drivers=drivers).can_open('ASML')
    assert (ok, why) == (False, 'driver_limit_theatre:CN')
    ok, why = RiskManager(FakePM(held), drivers=concentration.drivers(PUBLICATION, False)).can_open_position(
        'ASML', 'medium')
    assert (ok, why) == (False, 'driver_limit_theatre:CN')                       # avant : aucun plafond au v1


def test_another_driver_or_an_unestablished_one_is_not_capped():
    held = [_pos('NVDA'), _pos('AMD')]
    drivers = concentration.drivers(PUBLICATION, intelligence=False)
    assert RiskManager(FakePM(held), drivers=drivers).can_open_position('SP500', 'medium') == (True, 'ok')
    assert RiskManager(FakePM(held), drivers=drivers).can_open_position('BRENT', 'medium') == (True, 'ok')
    assert RiskManager(FakePM(held), drivers=None).can_open_position('ASML', 'medium') == (True, 'ok')


def test_twelve_positions_for_both_books():
    eight = [_pos(f'A{i}', layer=('fast', 'medium', 'slow')[i % 3]) for i in range(8)]
    assert RiskManagerV2(FakePM(eight), drivers={}).can_open('GOLD') == (True, 'ok')          # avant : max_positions_8
    assert RiskManager(FakePM(eight), drivers={}).can_open_position('GOLD', 'medium') == (True, 'ok')
    twelve = [_pos(f'A{i}', layer=('fast', 'medium', 'slow')[i % 3]) for i in range(12)]
    assert RiskManagerV2(FakePM(twelve), drivers={}).can_open('GOLD') == (False, 'max_positions_12')
    assert sum(MAX_SIMULTANEOUS_BY_LAYER.values()) >= 12                          # avant : 9, sous le plafond total


# ── Réexamen des ordres refusés faute de place ───────────────────────────────

def test_only_capacity_refusals_are_noted():
    rc = FakeRedis()
    assert blocked_orders.mark('v2', 'NVDA', 'SELL', 'max_positions_8', 8, rc, NOW)
    assert blocked_orders.mark('v2', 'ASML', 'SELL', 'driver_limit_theatre:CN', 9, rc, NOW)
    assert not blocked_orders.mark('v2', 'GOLD', 'BUY', 'already_positioned', 9, rc, NOW)
    assert set(rc.h['tradebot:blocked:v2']) == {'NVDA', 'ASML'}


def test_a_refused_asset_comes_back_once_when_a_place_frees_up():
    rc = FakeRedis()
    blocked_orders.mark('v2', 'NVDA', 'SELL', 'max_positions_8', 8, rc, NOW)
    assert blocked_orders.due('v2', 8, rc, NOW + timedelta(hours=1)) == []            # aucune place libérée
    assert blocked_orders.due('v2', 7, rc, NOW + timedelta(hours=2)) == ['NVDA']      # une position a fermé
    assert blocked_orders.due('v2', 6, rc, NOW + timedelta(hours=3)) == []            # une fois par libération


def test_oldest_refusals_first_within_the_budget_the_rest_wait():
    rc = FakeRedis()
    for i, asset in enumerate(('BHP', 'GOOGL', 'UNH')):
        blocked_orders.mark('v2', asset, 'SELL', 'max_positions_8', 8, rc, NOW + timedelta(minutes=i))
    assert blocked_orders.due('v2', 5, rc, NOW + timedelta(hours=1), limit=2, skip=('BHP',)) == ['GOOGL', 'UNH']
    assert blocked_orders.due('v2', 5, rc, NOW + timedelta(hours=1)) == ['BHP']       # resté noté, examiné ensuite


def test_a_note_older_than_a_week_is_forgotten():
    rc = FakeRedis()
    blocked_orders.mark('main', 'AMD', 'SELL', 'layer_limit_medium_4', 6, rc, NOW)
    assert blocked_orders.due('main', 3, rc, NOW + timedelta(days=8)) == []
    assert rc.h['tradebot:blocked:main'] == {}


def test_the_v2_examines_a_freed_asset_whose_conviction_still_holds():
    entries = {'NVDA': {'conviction': -0.33, 'sessions': 5}, 'AMD': {'conviction': -0.12, 'sessions': 5}}
    reviews = {a: {'at': (NOW - timedelta(hours=6)).isoformat(), 'conv': e['conviction']} for a, e in entries.items()}
    assert select_candidates(entries, reviews, [], NOW) == []                         # avant : rien jusqu'au rythme
    assert select_candidates(entries, reviews, [], NOW, freed=['NVDA', 'AMD']) == [('NVDA', 'place_libre')]


def test_the_v1_notes_a_refusal_at_the_next_open(monkeypatch):
    from Flask.tasks import tradebot_tasks as tt
    noted = []
    monkeypatch.setattr(blocked_orders, 'mark', lambda *a, **k: noted.append(a) or True)

    class FullRM:
        def can_open_position(self, asset_id, layer, action=None):
            return False, 'max_positions_12'

    out = tt.open_v1(None, FakePM([_pos(f'A{i}') for i in range(12)]), FullRM(), 'NVDA', 'SELL', 170.0, 'medium',
                     0.8, None)
    assert out == {'opened': False, 'reason': 'max_positions_12'}
    assert noted == [('main', 'NVDA', 'SELL', 'max_positions_12', 12)]


def test_a_stored_note_is_readable_json():
    rc = FakeRedis()
    blocked_orders.mark('main', 'AA', 'SELL', 'size', 6, rc, NOW)
    note = json.loads(rc.h['tradebot:blocked:main']['AA'])
    assert note == {'at': NOW.isoformat(), 'action': 'SELL', 'reason': 'size', 'open': 6}
