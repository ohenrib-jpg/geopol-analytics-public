"""Couplage économique — vérification du 12/12/2026 (constat C8).

Le moteur lisait `comtrade:bilateral:{A}:{B}`, que rien n'écrit, et retombait toujours sur une table de couplages écrits
en dur, ni sourcés ni datés (États-Unis–Chine 0,75, paire inconnue 0,5) : ces constantes modifiaient les gains des
scénarios et étaient publiées comme un indice de couplage. La fuite des capitaux comptait une valeur refuge non mesurée
comme une variation nulle.

La mesure elle-même (dépendance mutuelle, déclin par secteur) est testée dans test_bilateral_trade.py.
Doublures : cache Redis remplacé par un dictionnaire (la logique, pas les données réelles). Contrôle sur le serveur :
`redis-cli --scan --pattern 'comtrade:bilateral:*'` (trois clés après la collecte du lundi).
"""

import numpy as np
import pytest

import Flask.utils.redis_cache as redis_cache
from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine


def engine(store):
    e = EconomicCouplingEngine()
    e._redis_get = lambda key: store.get(key)
    return e


def test_unmeasured_trade_publishes_no_coupling_and_no_payoff_modifier():
    e = engine({})
    r = e.compute_coupling('CN', 'US')
    assert r.status == 'absent'
    assert r.coupling_index is None and r.game_modifier is None and r.escalation_level is None
    assert 'non mesure' in r.interpretation
    mod_a, mod_b = e.payoff_modifier_matrix('CN', 'US', 4, 4)
    assert not mod_a.any() and not mod_b.any()
    cost = e.get_escalation_cost('CN', 'US')
    assert cost['available'] is False and cost['cost_for_a'] is None


def test_an_unknown_pair_gets_no_assumed_moderate_coupling():
    r = engine({}).compute_coupling('FR', 'BR')
    assert r.coupling_index is None and r.game_modifier is None


def test_measured_bilateral_trade_still_drives_the_modifier():
    store = {'comtrade:bilateral:CN:US': {'coupling_index': 0.8, 'sectors': {}, 'source': 'UN Comtrade 2025'}}
    e = engine(store)
    r = e.compute_coupling('CN', 'US')
    assert r.status == 'measured' and r.coupling_index == 0.8
    assert r.game_modifier == pytest.approx(6.4)            # fort couplage : 0,8 × 8
    assert r.decoupling_trend is None                          # tendance non mesurée : absente, pas 0
    mod_a, _ = e.payoff_modifier_matrix('CN', 'US', 4, 4)
    assert mod_a[0, 0] == 0 and mod_a[3, 0] == pytest.approx(-3.2)


def test_capital_flight_counts_only_measured_safe_havens():
    e = engine({})
    assert e._compute_capital_flight({}) is None
    assert e._compute_capital_flight({'GC=F': {'change_pct_5d': None}}) is None
    # Or seul mesuré, +5 % en 5 jours : (5/10 × 1,0) / 1,0 = 0,5 ; les autres valeurs refuges ne diluent rien
    assert e._compute_capital_flight({'GC=F': {'change_pct_5d': 5.0}}) == pytest.approx(0.5)


def test_without_data_the_taiwan_game_keeps_its_nominal_payoffs(monkeypatch):
    monkeypatch.setattr(redis_cache, 'redis_get', lambda *a, **k: None)
    from Flask.modules.game_theory.scenarios.taiwan import CN_PAYOFF_NOMINAL, US_PAYOFF_NOMINAL, TaiwanScenario
    A, B = TaiwanScenario().build_payoff_matrix({})
    assert np.array_equal(A, CN_PAYOFF_NOMINAL) and np.array_equal(B, US_PAYOFF_NOMINAL)
