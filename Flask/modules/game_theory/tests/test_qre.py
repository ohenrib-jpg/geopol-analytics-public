"""Équilibre à réponse quantale (QRE logit) comme prédiction du Delta — décision de l'auteur du 13/12/2026.

Constat en production (13/12/2026, 20:35 UTC) : avec toutes les entrées calmes et mesurées, les cinq scénarios
publiaient « DEVIATION » (Delta 0,46 à 0,73), parce qu'un Nash pur était comparé à des tables d'observation toujours
étalées. Le QRE (McKelvey et Palfrey, 1995) prédit une stratégie mixte ; λ est estimé par maximum de vraisemblance sur
le comportement de référence (calme) de chaque scénario, et le Delta n'est publié que si l'ajustement est acceptable.

Les propriétés du QRE sont vérifiées sur des jeux dont la solution est connue ; l'estimateur, sur des données produites
par un λ connu.
"""

import numpy as np
import pytest

import Flask.utils.redis_cache as redis_cache
from Flask.modules.game_theory.projector import SCENARIO_REGISTRY
from Flask.modules.game_theory.solver import GameSolver

S = GameSolver()


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    monkeypatch.setattr(redis_cache, 'redis_get', lambda *a, **k: None)


# ── Le QRE lui-même ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_lambda_zero_is_uniform_and_large_lambda_reaches_the_strict_nash():
    A = np.array([[3, 0], [5, 1]])                    # dilemme du prisonnier : trahir domine
    p, q = S.qre(A, A.T, 0.0)
    assert np.allclose(p, 0.5) and np.allclose(q, 0.5)
    p, q = S.qre(A, A.T, 200.0)
    assert p[1] > 0.999 and q[1] > 0.999


def test_qre_is_a_fixed_point_of_the_logit_response():
    rng = np.random.default_rng(3)
    A, B = rng.normal(size=(3, 4)), rng.normal(size=(3, 4))
    lam = 4.0
    p, q = S.qre(A, B, lam)
    An, Bn = S._unit_scale(A), S._unit_scale(B)
    assert np.allclose(p, S._softmax(lam * (An @ q)), atol=1e-8)
    assert np.allclose(q, S._softmax(lam * (Bn.T @ p)), atol=1e-8)


def test_matching_pennies_qre_stays_at_one_half():
    A = np.array([[1, -1], [-1, 1]])
    for lam in (0.5, 5.0, 50.0):
        p, q = S.qre(A, -A, lam)
        assert np.allclose(p, 0.5, atol=1e-6) and np.allclose(q, 0.5, atol=1e-6)


def test_the_estimator_recovers_a_known_lambda():
    rng = np.random.default_rng(5)
    A, B = rng.normal(size=(4, 4)), rng.normal(size=(4, 4))
    for true_lam in (2.0, 8.0):
        p, q = S.qre(A, B, true_lam)
        fit = S.qre_fit(A, B, p, q)
        assert fit['lambda'] == pytest.approx(true_lam, rel=0.15)
        assert fit['log_likelihood'] >= fit['log_likelihood_uniform']


# ── Calibration des scénarios ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('sid', ['ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage'])
def test_a_calm_and_fully_measured_scenario_never_publishes_a_deviation(sid):
    """Échouait sur le code fusionné le 13/12 (Nash pur) : « DEVIATION » partout, au calme."""
    sc = SCENARIO_REGISTRY[sid]['class']()
    r = sc.analyze(dict(sc.CALM_REFERENCE))
    assert r.projections[0]['signal'] != 'DEVIATION'
    assert all(d is None or d < 0.3 for d in r.delta_signals.values()), r.delta_signals


def test_calibration_verdicts_and_reasons():
    verdicts = {}
    for sid in ('ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage'):
        cal = SCENARIO_REGISTRY[sid]['class']().qre_calibration()
        verdicts[sid] = cal['calibrated']
        if cal['calibrated']:
            assert cal['lambda'] >= 1.0 and all(r is None or r < 0.2 for r in cal['calm_residual'].values())
            assert cal['reason'] is None
        else:
            assert cal['reason']
    # Constat du 13/12/2026 : gains nominaux et comportement de référence se contredisent pour trois scénarios
    assert verdicts == {'ormuz': False, 'red_sea': True, 'taiwan': False, 'kashmir': True,
                        'china_triple_leverage': False}


def test_the_published_summary_carries_the_qre_block():
    from Flask.modules.game_theory.projector import StrategicProjector
    proj = StrategicProjector()
    proj.analyze('kashmir', data={'rss_kashmir_severity': 70, 'terror_attack_recent': True,
                                  'conflict_tension': 60, 'kashmir_incidents_7d': 6})
    s = proj.get_summary('kashmir')
    assert s['qre']['calibration']['calibrated'] is True
    assert set(s['qre']['prediction']) == {'pakistan', 'india'}
    assert abs(sum(s['qre']['prediction']['pakistan'].values()) - 1) < 1e-3
