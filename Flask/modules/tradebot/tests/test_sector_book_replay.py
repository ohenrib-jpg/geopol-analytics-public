"""
Rejeu de développement du livre « secteurs » (protocole `protocols/sector_rotation_omega.md`, S8).

Module nouveau : ces tests prouvent la comptabilité sur une doublure calculée à la main (exécution à la clôture qui
suit le jour du scan, valeurs, frais et glissement, emprunt des ventes, déclencheur qui ne touche que son secteur et
ACWI). Le rejeu sur l'export se lance avec `python -m Flask.modules.tradebot.sector_book_replay <dossier>` ; il ne
prouve rien sur la valeur d'OMEGA.
"""

from datetime import date, datetime, timezone

import pytest

from Flask.modules.tradebot import sector_book_replay as R

COSTS = {'fees_bps': 5.0, 'slippage_bps': 10.0, 'borrow_bps_day': 2.0}
GROUPS = {'defense': ['D1', 'D2', 'D3'], 'semi': ['S1', 'S2', 'S3']}
DAYS = [date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)]
CLOSES = {**{a: list(zip(DAYS, [100.0, 100.0, 110.0])) for a in GROUPS['defense']},
          **{a: list(zip(DAYS, [100.0, 100.0, 90.0])) for a in GROUPS['semi']},
          'ACWI': list(zip(DAYS, [100.0, 100.0, 100.0]))}


def _scan(day, hour, defense, semi):
    up = lambda s: ['up', s, 1.0, 'fast', 'secteur']      # noqa: E731
    down = lambda s: ['down', s, 1.0, 'fast', 'secteur']  # noqa: E731
    entries = {a: up(defense) for a in GROUPS['defense']}
    entries.update({a: down(semi) for a in GROUPS['semi']})
    return datetime(2026, 11, day, hour, tzinfo=timezone.utc), entries


def test_a_rotation_executes_at_the_next_close_and_pays_its_costs():
    events = R.decide([_scan(2, 10, 0.5, 0.5)], GROUPS, DAYS)
    assert [e['kind'] for e in events] == ['rotation']
    assert events[0]['weights'] == pytest.approx({'defense': 0.5, 'semi': -0.5})      # exposition nette nulle
    r = R.simulate(events, GROUPS, CLOSES, COSTS, 100_000.0)
    # Exécution le 03/11 à 100 ; le 04/11, défense +10 % sur 50 000, semi-conducteurs −10 % sur une vente de 50 000
    assert r['total']['gross'] == pytest.approx(10_000.0)
    assert r['total']['fees'] == pytest.approx(100_000.0 * 15 / 1e4)
    assert r['total']['borrow'] == pytest.approx(50_000.0 * 2 / 1e4 * 1)          # un jour calendaire de vente
    assert r['total']['net'] == pytest.approx(10_000.0 - 150.0 - 10.0)
    assert r['trades'] == 6 and r['turnover'] == pytest.approx(1.0)


def test_a_trigger_touches_only_its_sector_and_the_world_hedge():
    scans = [_scan(2, 10, 0.5, 0.5), _scan(3, 12, 0.5, 0.1)]             # semi-conducteurs : −0,5 → −0,1
    events = R.decide(scans, GROUPS, DAYS)
    assert [e['kind'] for e in events] == ['rotation', 'trigger'] and events[1]['sectors'] == ['semi']
    assert events[1]['weights'] == pytest.approx({'defense': 0.5, 'semi': -0.1, 'ACWI': -0.4})
    r = R.simulate(events, GROUPS, CLOSES, COSTS, 100_000.0)
    # 04/11 : les ventes de semi-conducteurs (−15 000 chacune après la baisse) passent à −3 333,33, soit +11 666,67
    # chacune ;
    # ACWI vendu 40 000 ; la défense n'est pas touchée (18 333,33 chacune, sans transaction)
    fees = (100_000.0 + 3 * 11_666.666667 + 40_000.0) * 15 / 1e4
    assert r['total']['gross'] == pytest.approx(10_000.0)
    assert r['total']['fees'] == pytest.approx(fees)
    assert r['total']['borrow'] == pytest.approx(10.0)
    assert r['trades'] == 10
    assert r['by']['defense']['fees'] == pytest.approx(50_000.0 * 15 / 1e4)     # la défense n'a payé que son entrée


def test_without_trigger_only_the_weekly_rotation_trades():
    scans = [_scan(2, 10, 0.5, 0.5), _scan(3, 12, 0.5, 0.1)]
    assert [e['kind'] for e in R.decide(scans, GROUPS, DAYS, use_triggers=False)] == ['rotation']


def test_the_weekly_ic_reads_the_sector_baskets_after_the_rotation():
    calendar = [date(2026, 11, d) for d in (2, 3, 4, 5, 6, 9, 10)]
    closes = {**{a: [(d, 100.0 + 2 * i) for i, d in enumerate(calendar)] for a in GROUPS['defense']},
              **{a: [(d, 100.0 - 2 * i) for i, d in enumerate(calendar)] for a in GROUPS['semi']},
              **{a: [(d, 100.0) for d in calendar] for a in ('E1', 'E2', 'E3')}}
    groups = dict(GROUPS, energy=['E1', 'E2', 'E3'])
    ev = {'kind': 'rotation', 'day': date(2026, 11, 2), 'notes': {'defense': 0.5, 'semi': -0.5, 'energy': 0.0}}
    ics = R.weekly_ic([ev], groups, closes, calendar)
    assert len(ics) == 1 and ics[0]['ic'] == pytest.approx(1.0) and ics[0]['sectors'] == 3
