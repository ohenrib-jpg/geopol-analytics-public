"""Moindre engagement : une entrée absente prend son domaine, jamais 0 (12/12/2026, décision de l'auteur).

Avant : `or 0` et `data.get(x, False)` traitaient une entrée absente comme une valeur nulle ou une condition fausse.
Dans les preuves, l'absence gonflait la masse du statu quo (renseignement de conflit, mesures d'État : une absence
comptée comme un calme) ; dans les gains, un modificateur inconnu était tenu pour inactif sans que l'incertitude
n'apparaisse nulle part. Désormais :
- le jeu ponctuel (Nash, Delta) est inchangé : gains nominaux et modificateurs mesurés, le postulat de départ ;
- un modificateur inconnu élargit le jeu à intervalles du minimax robuste ;
- une masse de preuve est l'enveloppe inférieure des masses possibles, le reste à l'inconnu Θ.

Les tests de comportement (croyance du statu quo, jeu ponctuel) s'écrivent sur `build_evidence` et
`build_payoff_matrix`, présents dans l'ancien code : ils y échouent par le comportement, pas par une fonction absente.
"""

import numpy as np
import pytest

import Flask.utils.redis_cache as redis_cache
from Flask.modules.game_theory.scenarios.base import DE, ESC, SQ, PayoffModel, any3
from Flask.modules.game_theory.scenarios.china_leverage import ChinaTripleLeverageScenario
from Flask.modules.game_theory.scenarios.kashmir import KashmirScenario
from Flask.modules.game_theory.scenarios.red_sea import RedSeaScenario
from Flask.modules.game_theory.scenarios.taiwan import (CN_PAYOFF_NOMINAL, MODIFIERS, US_PAYOFF_NOMINAL,
                                                        TaiwanScenario)


@pytest.fixture(scope='module')
def sc():
    saved = redis_cache.redis_get
    redis_cache.redis_get = lambda *a, **k: None
    try:
        return {'taiwan': TaiwanScenario(), 'red_sea': RedSeaScenario(), 'kashmir': KashmirScenario(),
                'china': ChinaTripleLeverageScenario()}
    finally:
        redis_cache.redis_get = saved


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(redis_cache, 'redis_get', lambda *a, **k: None)


def bel(scenario, evidence, hyp):
    return scenario.ds_engine.combine_multiple(evidence).belief(hyp) if evidence else 0.0


# ── Preuves : une absence n'est jamais un calme ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('name', ['taiwan', 'red_sea', 'kashmir'])
def test_an_absent_conflict_tension_never_raises_the_status_quo_belief(sc, name):
    s = sc[name]
    absent = bel(s, s.build_evidence({'gdelt_event_count': 10}), SQ)
    for tension in (0, 30, 60, 100):
        measured = bel(s, s.build_evidence({'gdelt_event_count': 10, 'conflict_tension': tension}), SQ)
        assert absent <= measured + 1e-9, (tension, absent, measured)


def test_conflict_envelope_keeps_what_holds_for_every_value(sc):
    s = sc['taiwan']
    m = s.conflict_intel_mass({'gdelt_event_count': 10}, reliability=1.0).masses
    # tension inconnue : ESC au moins 0,10 (tension 0), au plus 0,25 ; statu quo au plus 0,05 (tension forte)
    assert m[ESC] == pytest.approx(0.10) and m[SQ] == pytest.approx(0.05)
    assert m[frozenset(['escalation', 'status_quo', 'de_escalation'])] == pytest.approx(0.85)
    # tout mesuré : la formule d'avant, à l'identique
    m = s.conflict_intel_mass({'gdelt_event_count': 10, 'conflict_tension': 40}, reliability=1.0).masses
    assert m[ESC] == pytest.approx(0.22) and m[SQ] == pytest.approx(0.08)
    # rien de sûr : aucune preuve
    assert s.conflict_intel_mass({'conflict_tension': 20}, reliability=1.0) is None


def test_a_country_not_read_never_counts_as_untargeted(sc):
    s = sc['red_sea']
    only_iran = {'measures_against_ir_7d': 0, 'measures_against_ir_30d': 3, 'eased_ir_30d': 0}
    absent_yemen = bel(s, s.build_evidence(only_iran), SQ)
    calm_yemen = bel(s, s.build_evidence({**only_iran, 'measures_against_ye_7d': 0, 'measures_against_ye_30d': 0,
                                          'eased_ye_30d': 0}), SQ)
    targeted_yemen = bel(s, s.build_evidence({**only_iran, 'measures_against_ye_7d': 6, 'measures_against_ye_30d': 12,
                                              'eased_ye_30d': 0}), SQ)
    assert absent_yemen <= min(calm_yemen, targeted_yemen) + 1e-9


def test_state_measures_envelope_respects_seven_days_within_thirty(sc):
    s = sc['taiwan']
    m = s.state_measures_envelope({'measures_against_cn_30d': 12, 'eased_cn_30d': 0},
                                  [('measures_against_cn_7d', 'measures_against_cn_30d', 'eased_cn_30d')],
                                  reliability=1.0).masses
    # 30 j = 12 : escalade 0,3 quel que soit le compte sur 7 jours ; statu quo 0,1 (cas 7 j ≥ 5)
    assert m[ESC] == pytest.approx(0.3) and m[SQ] == pytest.approx(0.1)
    measured = {'measures_against_cn_7d': 1, 'measures_against_cn_30d': 12, 'eased_cn_30d': 0}
    env = s.state_measures_envelope(measured, [('measures_against_cn_7d', 'measures_against_cn_30d', 'eased_cn_30d')],
                                    reliability=0.8).masses
    assert env == s.state_measures_mass(1, 12, 0, 0.8).masses


def test_china_measures_by_china_absent_is_not_zero(sc):
    """Absence ≠ zéro mesuré. Le moindre engagement vaut source par source : combinée par la règle de Dempster à une
    autre source mesurée, une preuve contraire possible ferait baisser la croyance du statu quo de celle-ci ;
    l'enveloppe du résultat combiné n'est pas calculée (limite publiée dans la méthodologie)."""
    s = sc['china']
    base = {'relations_available': True, 'measures_against_cn_7d': 0, 'measures_against_cn_30d': 1,
            'eased_cn_30d': 0}
    absent = bel(s, s.build_evidence(base), SQ)
    assert absent < bel(s, s.build_evidence({**base, 'measures_by_cn_30d': 0}), SQ)
    # Au niveau de la source : aucune masse n'est sûre quand le compte est inconnu, donc aucune preuve
    assert len(s.build_evidence(base)) == len(s.build_evidence({**base, 'measures_by_cn_30d': 0})) - 1


def test_red_sea_strikes_not_reported_are_unknown_not_absent(sc):
    s = sc['red_sea']
    absent = bel(s, s.build_evidence({'incident_count': 1}), SQ)
    reported = bel(s, s.build_evidence({'incident_count': 1, 'us_strikes_reported': True}), SQ)
    assert absent <= reported + 1e-9


# ── Gains : jeu ponctuel inchangé, jeu à intervalles élargi ──────────────────────────────────────────────────────────

def test_point_game_is_nominal_plus_measured_modifiers(sc):
    s = sc['taiwan']
    A, B = s.build_payoff_matrix({'conflict_tension': 60, 'pla_exercises_active': False})
    assert np.array_equal(A, CN_PAYOFF_NOMINAL + MODIFIERS['conflict_high']['cn'])
    assert np.array_equal(B, US_PAYOFF_NOMINAL + MODIFIERS['conflict_high']['us'])


def test_an_unknown_modifier_widens_only_the_interval_game(sc):
    s = sc['taiwan']
    model = s.payoff_model({'pla_exercises_active': False})
    assert np.array_equal(model.A, CN_PAYOFF_NOMINAL)                       # postulat de départ
    assert 'pla_exercises' not in model.unknown and 'conflict_high' in model.unknown
    assert 'economic_coupling' in model.unknown                             # couplage non mesuré
    assert np.all(model.A_lo <= model.A) and np.all(model.A <= model.A_hi)
    width = model.A_hi - model.A_lo
    for name in ('tsmc_supply_threat', 'us_arms_sale', 'economic_decoupling', 'conflict_high'):
        assert np.all(width >= np.abs(MODIFIERS[name]['cn']) - 1e-9)
    # tout mesuré, couplage compris : plus aucun intervalle dû aux entrées
    s.coupling_engine._redis_get = lambda key: {'coupling_index': 0.8, 'sectors': {}} \
        if key == 'comtrade:bilateral:CN:US' else None
    s.__dict__.pop('_coupling_cache', None)       # couplage gardé 10 min par instance : nouvelle source, cache vidé
    try:
        full = {'tsmc_disruption_risk': False, 'pla_exercises_active': False, 'us_arms_sale_recent': False,
                'tech_decoupling_active': False, 'conflict_tension': 10}
        m2 = s.payoff_model(full)
        assert m2.unknown == ['economic_coupling']                          # fuite des capitaux non mesurée
        assert np.array_equal(m2.A_lo[1:], m2.A[1:]) and np.array_equal(m2.A_hi[1:], m2.A[1:])
    finally:
        s.coupling_engine._redis_get = lambda *a, **k: None
        s.__dict__.pop('_coupling_cache', None)


def test_unmeasured_inputs_are_always_unknown(sc):
    assert 'nuclear_test_signal' in sc['kashmir'].payoff_model({}).unknown
    model = sc['red_sea'].payoff_model({})
    assert {'iran_support_visible', 'egypt_pressure'} <= set(model.unknown)


def test_the_robust_range_contains_the_point_game_range_and_publishes_the_unknowns(sc):
    s = sc['taiwan']
    r = s.analyze({'pla_exercises_active': True})
    game = r.metadata['game']
    assert 'pla_exercises' in game['modifiers_active'] and 'conflict_high' in game['modifiers_unknown']
    lo, hi = np.array(game['payoff_row_bounds'][0]), np.array(game['payoff_row_bounds'][1])
    assert np.all(lo <= np.array(game['payoff_row'])) and np.all(np.array(game['payoff_row']) <= hi)


def test_interval_regulation_reduces_to_the_point_regulation():
    from Flask.modules.game_theory.dempster_shafer import DSEngine
    ds = DSEngine()
    Z = np.array([[1.0, -2.0], [3.0, 0.5]])
    ev = [ds.create_mass(frozenset(['escalation', 'status_quo', 'de_escalation']),
                         {ESC: 0.3, frozenset(['escalation', 'status_quo', 'de_escalation']): 0.7})]
    a = ds.regulate_game(Z, ev, ESC)
    b = ds.regulate_interval_game(Z, Z, ev, ESC)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


def test_kleene_or_and_payoff_model_states():
    assert any3(True, None) is True and any3(False, False) is False and any3(False, None) is None
    m = PayoffModel(np.zeros((2, 2)), np.zeros((2, 2)))
    m.apply('x', None, np.array([[1, -2], [0, 3]]), np.zeros((2, 2)))
    assert np.array_equal(m.A, np.zeros((2, 2)))
    assert np.array_equal(m.A_lo, [[0, -2], [0, 0]]) and np.array_equal(m.A_hi, [[1, 0], [0, 3]])
    m.apply('y', False, np.ones((2, 2)), np.ones((2, 2)))
    assert m.unknown == ['x'] and m.active == []
    _ = DE  # le cadre a trois hypothèses
