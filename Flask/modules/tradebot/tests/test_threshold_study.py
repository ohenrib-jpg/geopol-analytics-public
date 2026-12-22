"""
Étude du seuil d'action du moteur v2 en rejeu (protocole du 27/10/2026). Le rejeu est remplacé par une doublure qui rend
des convictions choisies ici, et les clôtures sont construites ici : la logique de l'étude est prouvée (décision au seuil,
échantillonnage, bandes, coûts, critère), pas ses résultats sur l'archive. Sur le serveur :
`python -m Flask.modules.tradebot.threshold_study --recent 2026-10-23`.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import engine_v2 as e
from Flask.modules.tradebot import threshold_study as T
from Flask.modules.tradebot.replay_v2 import WITH_OMEGA

COSTS = {'version': 'c1', 'fees_bps': 5.0, 'slippage_bps': 10.0, 'borrow_bps_day': 2.0, 'short_collateral': 1.0}
TABLES = [{'key': 'technical', 'layer': 'tactical', 'value': 0.3, 'weight': 1.0, 'label': 'technical'},
          {'key': 'risk_regime', 'layer': 'strategic', 'value': 0.2, 'weight': 1.0, 'label': 'risk_regime'}]


def _conv(c, intensity=0.2, layers=None):
    sign = 1 if c >= 0 else -1
    return {'conviction': c, 'layers': layers or {'tactical': 0.3 * sign, 'strategic': 0.2 * sign, 'structural': None},
            'intensity': intensity, 'layers_available': 2, 'omega': None}


def test_the_production_threshold_is_unchanged_and_a_lower_one_can_be_studied():
    conv = _conv(0.22)
    assert e.decide(conv, TABLES)['action'] == 'HOLD'                        # 0,30 : signaux faibles
    assert e.decide(conv, TABLES, act=0.20)['action'] == 'BUY'
    assert e.decide(_conv(0.35), TABLES)['action'] == 'BUY'


def _fake_replay(script):
    """script : [(jour, heure, actif, conviction, intensité, couches)] → les sorties de replay_v2.replay."""
    def replay(rows, tracked):
        for day, hour, asset, c, intensity, layers in script:
            at = datetime(2026, 10, day, hour, tzinfo=timezone.utc).isoformat()
            conv = _conv(c, intensity, layers)
            yield at, asset, {'inertia': {'coherence': 0.8}}, {WITH_OMEGA: ({'conviction': conv,
                                                                            'contributions': TABLES}, None)}, {}
    return replay


def test_each_threshold_keeps_the_first_algorithmic_bet_of_the_day(monkeypatch):
    conflict_layers = {'tactical': 0.6, 'strategic': -0.5, 'structural': 0.4}
    monkeypatch.setattr(T, 'replay', _fake_replay([
        (19, 9, 'GOLD', 0.22, 0.2, None), (19, 10, 'GOLD', 0.23, 0.2, None),     # un seul pari du jour
        (20, 9, 'GOLD', 0.27, 0.2, None),
        (21, 9, 'GOLD', 0.35, 0.2, None),
        (21, 9, 'SP500', 0.33, 0.5, conflict_layers),                            # couche opposée : au LLM
    ]))
    data = T.collect([], {'GOLD': {'class': 'commodity_future'}})
    assert [len(data['bets'][t]) for t in T.THRESHOLDS] == [3, 2, 1]
    assert data['bets'][0.20][0]['conviction'] == 0.22 and data['bets'][0.20][0]['domain'] == 'matières premières'
    assert data['conflicts'] == {0.20: 1, 0.25: 1, 0.30: 1} and data['scans'] == 4


def _closes(start, values):
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


def test_bets_are_graded_net_of_costs_and_split_by_conviction_band():
    at = datetime(2026, 10, 1, 15, tzinfo=timezone.utc)
    data = {'bets': {0.20: [{'asset': 'A', 'at': at, 'side': 1, 'conviction': 0.22, 'domain': 'actions'},
                            {'asset': 'B', 'at': at, 'side': -1, 'conviction': -0.31, 'domain': 'actions'}],
                     0.30: [{'asset': 'B', 'at': at, 'side': -1, 'conviction': -0.31, 'domain': 'actions'}]},
            'conflicts': {0.20: 0, 0.30: 0}, 'scans': 1, 'first': at, 'last': at}
    closes = {'A': _closes(date(2026, 10, 1), [100, 100, 101, 102]),          # entrée le 2 à 100, sortie le 4 à 102
              'B': _closes(date(2026, 10, 1), [50, 50, 49, 48])}
    r = T.study(data, closes, {'A': 2, 'B': 2}, COSTS, recent_since=date(2026, 10, 1))
    low = r['thresholds']['0.20']
    assert low['n'] == 2 and low['hits'] == 2
    net_a = 0.02 - 0.003
    net_b = 0.04 - 0.003 - 0.0002 * 2                                          # vente : emprunt sur 2 jours
    assert low['mean_net'] == pytest.approx((net_a + net_b) / 2, abs=1e-6)
    assert r['bands']['0.20-0.30']['n'] == 1 and r['bands']['0.20-0.30']['marginal']
    assert r['bands']['0.20-0.30']['verdict'] == 'insufficient'
    assert not r['bands']['>=0.30']['marginal']
    assert {x['asset'] for x in r['recent']} == {'A', 'B'}
    assert 'Étude des seuils' in T.render(r)


def test_an_unfinished_window_is_pending_not_graded():
    at = datetime(2026, 10, 26, 15, tzinfo=timezone.utc)
    g = T.study({'bets': {0.20: [{'asset': 'A', 'at': at, 'side': -1, 'conviction': -0.24, 'domain': 'actions'}]},
                 'conflicts': {0.20: 0}, 'scans': 1, 'first': at, 'last': at},
                {'A': _closes(date(2026, 10, 26), [100, 99])}, {'A': 5}, COSTS)
    assert g['thresholds']['0.20']['n'] == 0 and g['thresholds']['0.20']['pending'] == 1


def test_a_lower_threshold_needs_enough_significant_and_profitable_bets():
    base = {'n': 80, 'p_value': 0.01, 'mean_net': 0.004}
    assert T.verdict(base) == 'passed'
    assert T.verdict(dict(base, n=59)) == 'insufficient'
    assert T.verdict(dict(base, p_value=0.2)) == 'not_significant'
    assert T.verdict(dict(base, mean_net=-0.001)) == 'not_profitable'
    assert T.band_of(-0.27) == '0.25-0.30' and T.band_of(0.30) == '>=0.30' and T.band_of(0.2) == '0.20-0.25'


def test_a_full_pass_on_the_real_replay():
    """Le vrai rejeu (replay_v2) sur une archive simulée : OMEGA et les tables annoncent la hausse de l'or ; chaque
    seuil plus bas garde au moins les paris du seuil supérieur."""
    from Flask.modules.tradebot.tests.test_omega_bulletin import TRACKED, _Store, _days, _rows
    store = _Store({'GC=F': _days(40, start=date(2026, 9, 25), step=0.5)})
    r = T.compute(_rows(12), TRACKED, {'GOLD': {'h_star': 2, 'symbol': 'GC=F'}}, store, COSTS)
    counts = [r['thresholds'][f'{t:.2f}']['n'] + r['thresholds'][f'{t:.2f}']['pending'] for t in T.THRESHOLDS]
    assert counts == sorted(counts, reverse=True) and r['observations']['scans'] == 24
    assert all(s['rate'] in (None, 1.0) for s in r['thresholds'].values())   # l'or monte : aucun pari perdant
