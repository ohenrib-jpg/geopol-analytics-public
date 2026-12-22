"""Delta en intervalle (décision de l'auteur du 13/12/2026, moindre engagement).

Une entrée manquante du comportement observé prend son domaine : le Delta devient [Δmin ; Δmax], et le Delta publié
(lu par le Trade-Bot, l'Oracle et les projections) est Δmin, l'écart qui vaut pour toute valeur manquante. Une
déviation n'est signalée que si elle est certaine ; un acteur sans aucune entrée observée reste sans Delta. Avant : une
seule entrée manquante retirait le Delta de l'acteur.

Les tests vérifient l'intervalle contre le Delta calculé pour chaque valeur possible de l'entrée manquante, pas contre
les sorties de la fonction elle-même. Ils portent sur le Cachemire, dont le QRE est calibré (Delta publié) ; Taïwan, non
calibré, publie l'intervalle à titre indicatif seulement.
"""

import pytest

import Flask.utils.redis_cache as redis_cache
from Flask.modules.game_theory.scenarios.kashmir import KashmirScenario
from Flask.modules.game_theory.scenarios.red_sea import RedSeaScenario
from Flask.modules.game_theory.scenarios.taiwan import TaiwanScenario

FULL = {'rss_kashmir_severity': 55, 'terror_attack_recent': True, 'conflict_tension': 40, 'kashmir_incidents_7d': 3}


@pytest.fixture(scope='module')
def taiwan():
    """Scénario calibré des tests d'intervalle (le nom est historique) : Cachemire."""
    saved = redis_cache.redis_get
    redis_cache.redis_get = lambda *a, **k: None
    try:
        sc = KashmirScenario()
        assert sc.qre_calibration()['calibrated']
        return sc
    finally:
        redis_cache.redis_get = saved


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(redis_cache, 'redis_get', lambda *a, **k: None)


def test_with_every_input_observed_the_interval_is_the_point_delta(taiwan):
    r = taiwan.analyze(FULL)
    for actor, info in r.metadata['observed_behavior'].items():
        assert info['status'] == 'estimated'
        assert info['delta_interval'] == [r.delta_signals[actor], r.delta_signals[actor]]


@pytest.mark.parametrize('missing,values', [
    ('conflict_tension', [0, 25, 30, 31, 45, 66, 67, 90, 100]),
    ('rss_kashmir_severity', [0, 40, 60, 61, 95]),
    ('terror_attack_recent', [False, True]),
])
def test_the_interval_contains_the_delta_of_every_possible_value(taiwan, missing, values):
    partial = {k: v for k, v in FULL.items() if k != missing}
    r = taiwan.analyze(partial)
    for actor, info in r.metadata['observed_behavior'].items():
        if missing not in info['required']:
            continue
        lo, hi = info['delta_interval']
        # « estimated » quand la valeur manquante ne change pas le comportement (ex. : la chute du transit l'emporte)
        assert info['status'] in ('partial', 'estimated') and r.delta_signals[actor] == lo
        for v in values:
            exact = taiwan.analyze({**partial, missing: v}).delta_signals[actor]
            assert lo - 1e-9 <= exact <= hi + 1e-9, (missing, v, exact, lo, hi)


def test_a_deviation_is_flagged_only_when_certain(taiwan):
    sc = taiwan
    text = dict(deviation_text=lambda d: 'dev', escalation_text='esc', stable_text='calm')
    calm = {'belief': 0.0, 'plausibility': 0.2}
    # Δmin = 0,2 et Δmax = 0,6 : déviation possible, pas certaine
    assert sc.short_term_projection(calm, 0.2, **text)['signal'] != 'DEVIATION'
    assert sc.short_term_projection(calm, 0.35, **text)['signal'] == 'DEVIATION'


def test_an_actor_with_no_observed_input_has_no_delta():
    r = TaiwanScenario().analyze({'strait_transit_delta_pct': -45.0})
    us = r.metadata['observed_behavior']['us_taiwan']
    assert us['status'] == 'absent' and r.delta_signals['us_taiwan'] is None


def test_an_uncalibrated_scenario_publishes_no_delta_but_its_interval():
    r = TaiwanScenario().analyze({'strait_transit_delta_pct': -18.0, 'rss_taiwan_severity': 55,
                                  'pla_exercises_active': True, 'conflict_tension': 40, 'us_carrier_pacific': True})
    assert r.metadata['qre']['calibration']['calibrated'] is False
    assert r.delta_signals == {'china': None, 'us_taiwan': None}
    assert r.metadata['observed_behavior']['china']['delta_interval'] is not None
    assert r.projections[0]['signal'] != 'DEVIATION'


def test_positive_only_signals_open_an_interval_when_present():
    r = RedSeaScenario().analyze({'us_strikes_reported': True})
    info = r.metadata['observed_behavior']['us_coalition']
    assert info['status'] == 'partial' and 'incident_count' not in info['positive_only_present']
    lo, hi = info['delta_interval']
    for count in (0, 5, 9, 20):
        exact = RedSeaScenario().analyze({'us_strikes_reported': True, 'incident_count': count})
        assert lo - 1e-9 <= exact.delta_signals['us_coalition'] <= hi + 1e-9


def test_strategy_bounds_contain_each_possible_strategy():
    sc = KashmirScenario()
    base = {'rss_kashmir_severity': 70, 'terror_attack_recent': False, 'kashmir_incidents_7d': 1}
    r = sc.analyze(base)
    bounds = r.metadata['observed_behavior']['pakistan']['strategy_bounds']
    for tension in (0, 50, 100):
        exact = sc.analyze({**base, 'conflict_tension': tension})
        for st, p in exact.metadata['observed_behavior']['pakistan']['strategy'].items():
            assert bounds[st][0] - 1e-4 <= p <= bounds[st][1] + 1e-4
