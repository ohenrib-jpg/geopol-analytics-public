"""Scénarios : comportement observé, Delta et niveau de risque — vérification du 12/12/2026.

Constats corrigés (rapport `VERIFICATION_AUDIT_2026-12-12.md`) :
- sans aucune donnée, `observe_behavior` partait d'une distribution écrite en dur et remplaçait les entrées absentes
  par 0 : les cinq scénarios publiaient des Delta de 0,25 à 0,69 et une projection « DEVIATION » ou « ESCALATION_PROBABLE »
  de risque élevé, lus par le Trade-Bot comme des acteurs déviants ;
- une ignorance totale (Pl = 1) se lisait « Evidence supports escalation » ; les projections de surveillance publiaient
  « low » (« transit normal ») sur une entrée absente ;
- le scénario générique publiait un intervalle robuste (valeur − 1, valeur + 1) inventé après un appel en erreur, et
  des masses Dempster-Shafer constantes.

Les doublures (Redis coupé, entrées fournies à la main) prouvent la logique, pas les données réelles. Contrôle sur le
serveur : voir la commande du §5 du rapport de vérification.
"""

import numpy as np
import pytest

import Flask.utils.redis_cache as redis_cache
from Flask.modules.game_theory.projector import SCENARIO_REGISTRY, StrategicProjector
from Flask.modules.game_theory.scenarios.generic import GenericScenario
from Flask.modules.game_theory.solver import GameSolver
from Flask.oracle import game_theory_bridge

BUILTIN = ['ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage']

# Entrées observées et calmes pour chaque scénario (fournies à la main : une valeur présente compte comme mesurée)
OBSERVED = {
    'ormuz': {'transit_delta_pct': -2.0, 'rss_hormuz_severity': 20, 'conflict_tension': 10, 'carrier_present': False},
    'red_sea': {'suez_transit_delta_pct': -3.0, 'rss_red_sea_severity': 20, 'conflict_tension': 10,
                'us_strikes_reported': True},
    'taiwan': {'strait_transit_delta_pct': -2.0, 'rss_taiwan_severity': 20, 'pla_exercises_active': False,
               'conflict_tension': 10, 'us_carrier_pacific': False},
    'kashmir': {'rss_kashmir_severity': 20, 'terror_attack_recent': False, 'conflict_tension': 10},
    'china_triple_leverage': {'measures_by_cn_30d': 0, 'minerals_vs_semis_pct': -1.0,
                              'measures_against_cn_7d': 0, 'measures_against_cn_30d': 1},
}


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    """Redis coupé : le couplage économique ne lit rien (sinon chaque lecture attend ses délais de reconnexion)."""
    monkeypatch.setattr(redis_cache, 'redis_get', lambda *a, **k: None)


@pytest.fixture(scope='module')
def scenarios():
    import Flask.utils.redis_cache as rc
    saved = rc.redis_get
    rc.redis_get = lambda *a, **k: None
    try:
        return {sid: SCENARIO_REGISTRY[sid]['class']() for sid in BUILTIN}
    finally:
        rc.redis_get = saved


@pytest.mark.parametrize('sid', BUILTIN)
def test_without_any_data_no_delta_no_deviation_and_no_risk_level(scenarios, sid):
    r = scenarios[sid].analyze({})
    assert all(d is None for d in r.delta_signals.values()), r.delta_signals
    signals = {p['signal'] for p in r.projections}
    assert not signals & {'DEVIATION', 'ESCALATION_PROBABLE', 'MONITORING'}, signals
    levels = {p['risk_level'] for p in r.projections} - {'info'}
    assert levels <= {'undetermined', 'critical', 'high', 'elevated'} and 'low' not in levels, levels
    for info in r.metadata['observed_behavior'].values():
        assert info['status'] == 'absent' and info['strategy'] is None


@pytest.mark.parametrize('sid', BUILTIN)
def test_an_actor_with_all_its_inputs_observed_gets_a_delta(scenarios, sid):
    r = scenarios[sid].analyze(dict(OBSERVED[sid]))
    calibrated = r.metadata['qre']['calibration']['calibrated']
    for actor, info in r.metadata['observed_behavior'].items():
        # Une entrée positive seulement (incidents, frappes) absente reste inconnue : intervalle (« partial »)
        assert info['status'] in ('estimated', 'partial'), (actor, info)
        assert isinstance(info['delta_interval'][0], float)
        if calibrated:     # Delta publié = borne basse de l'intervalle (écart certain)
            assert r.delta_signals[actor] == info['delta_interval'][0]
        else:              # QRE non calibré : aucun Delta publié, intervalle seulement indicatif
            assert r.delta_signals[actor] is None and info['delta_status'] == 'uncalibrated'


@pytest.mark.parametrize('sid', BUILTIN)
def test_one_missing_input_turns_the_delta_into_an_interval(scenarios, sid):
    """Décision de l'auteur du 13/12/2026 (moindre engagement) : une entrée manquante prend son domaine ; le Delta
    devient un intervalle et le Delta publié en est la borne basse (avant : le Delta était retiré)."""
    sc = scenarios[sid]
    actor = sc.actors[0].id
    required = sc.OBSERVATION_INPUTS[actor]['required']
    data = dict(OBSERVED[sid])
    data.pop(required[0])
    r = sc.analyze(data)
    info = r.metadata['observed_behavior'][actor]
    assert required[0] in info['missing'] and info['status'] in ('partial', 'estimated')
    lo, hi = info['delta_interval']
    assert lo <= hi
    expected = lo if r.metadata['qre']['calibration']['calibrated'] else None
    assert r.delta_signals[actor] == expected


@pytest.mark.parametrize('sid', BUILTIN)
def test_the_published_equilibrium_is_a_nash_equilibrium_of_the_published_game(scenarios, sid):
    sc = scenarios[sid]
    A, B = sc.build_payoff_matrix({})
    r = sc.analyze({})
    p = np.array(list(r.equilibrium_strategies[sc.actors[0].id].values()))
    q = np.array(list(r.equilibrium_strategies[sc.actors[1].id].values()))
    assert GameSolver.is_equilibrium(A, B, p, q, tol=1e-5)
    assert r.game_value == pytest.approx(float(p @ A @ q), abs=1e-4)


@pytest.mark.parametrize('sid', BUILTIN)
def test_total_ignorance_is_published_as_undetermined(scenarios, sid):
    proj = StrategicProjector()
    proj._scenarios[sid] = scenarios[sid]
    proj.analyze(sid, data={})
    summary = proj.get_summary(sid)
    assert summary['escalation_belief'] == 0 and summary['escalation_plausibility'] == 1
    assert summary['overall_risk'] == 'undetermined'
    context = proj.get_llm_context(sid)
    assert 'DEVIATES' not in context and 'Behaviour not observed' in context


def test_short_term_reading_uses_the_interval_not_the_plausibility_alone(scenarios):
    sc = scenarios['taiwan']
    text = dict(deviation_text=lambda d: 'dev', escalation_text='esc', stable_text='calm')
    ignorance = {'belief': 0.0, 'plausibility': 1.0}
    assert sc.short_term_projection(ignorance, None, **text)['risk_level'] == 'undetermined'
    escalation = {'belief': 0.45, 'plausibility': 0.8}
    assert sc.short_term_projection(escalation, None, **text)['signal'] == 'ESCALATION_PROBABLE'
    calm = {'belief': 0.0, 'plausibility': 0.2}
    assert sc.short_term_projection(calm, None, **text)['risk_level'] == 'low'
    assert sc.short_term_projection(calm, 0.4, **text)['signal'] == 'DEVIATION'


def test_the_oracle_bridge_skips_an_undetermined_scenario():
    out = game_theory_bridge.summarize({'taiwan': {'overall_risk': 'undetermined', 'data_coverage': 0.4,
                                                   'delta_signals': {'china': None}}})
    assert out['composite'] is None
    assert 'indéterminé' in out['skipped']['taiwan']


# ── Scénario générique (scénarios personnalisés) ─────────────────────────────────────────────────────────────────────

GENERIC = {'scenario_id': 'pd', 'label': 'Dilemme', 'row_actor': {'id': 'r', 'name': 'R', 'strategies': ['C', 'D']},
           'col_actor': {'id': 'c', 'name': 'C', 'strategies': ['C', 'D']},
           'payoff_A': [[3, 0], [5, 1]], 'payoff_B': [[3, 5], [0, 1]]}


def test_generic_scenario_publishes_the_true_equilibrium_and_no_invented_value():
    r = GenericScenario(GENERIC).analyze({})
    assert r.equilibrium_strategies == {'r': {'C': 0.0, 'D': 1.0}, 'c': {'C': 0.0, 'D': 1.0}}
    assert r.game_value == 1.0
    assert r.delta_signals == {'r': None, 'c': None}
    assert r.ds_metrics['belief'] == 0 and r.ds_metrics['ignorance'] == 1
    lo, hi = r.metadata['robust_interval']
    assert (lo, hi) != (r.game_value - 1, r.game_value + 1)
    assert lo <= r.metadata['robust_value'] <= hi
    assert 'INDETERMINATE' in {p['signal'] for p in r.projections}
