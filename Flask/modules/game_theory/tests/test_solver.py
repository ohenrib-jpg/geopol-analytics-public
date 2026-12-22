"""Solveur de théorie des jeux — vérification du 12/12/2026.

`nash()` renvoyait de faux équilibres : quand les supports n'avaient pas la même taille, le système d'indifférence était
résolu par moindres carrés sans contrôle, et la vérification finale ne testait que les stratégies hors support contre la
moyenne des gains du support. Sur le dilemme du prisonnier, il annonçait trois équilibres et en retenait un faux ; sur
400 jeux aléatoires, 79 % des équilibres renvoyés étaient faux, et quatre scénarios sur cinq publiaient un équilibre
principal faux. Les échecs du solveur rendaient en outre une valeur 0,0 et des stratégies uniformes.

Ces tests vérifient le comportement contre des jeux dont les équilibres sont connus, et contre le critère d'équilibre
lui-même (aucune stratégie pure ne rapporte plus que la stratégie mixte jouée) : ils ne relisent aucune valeur que le
solveur fabrique.
"""

import numpy as np
import pytest

from Flask.modules.game_theory.solver import GameSolver

S = GameSolver()
# Les stratégies sont publiées arrondies à 6 décimales : 1e-5 couvre cet arrondi ; un faux équilibre s'écarte de 0,1 et plus
TOL = 1e-5


def is_nash(A, B, p, q):
    A, B, p, q = (np.asarray(x, float) for x in (A, B, p, q))
    return (A @ q).max() <= p @ A @ q + TOL and (B.T @ p).max() <= p @ B @ q + TOL


def as_set(equilibria):
    return {(tuple(np.round(p, 4)), tuple(np.round(q, 4))) for p, q in equilibria}


# ── Jeux de référence (équilibres connus) ───────────────────────────────────────────────────────────────────────────

def test_prisoners_dilemma_has_a_single_equilibrium_defect_defect():
    A = np.array([[3, 0], [5, 1]])               # coopérer, trahir
    r = S.nash(A, A.T)
    assert as_set(r.equilibria) == {((0.0, 1.0), (0.0, 1.0))}
    assert r.strategy_row.tolist() == [0.0, 1.0] and r.strategy_col.tolist() == [0.0, 1.0]
    assert r.value == 1.0
    assert r.metadata['n_equilibria'] == 1


def test_chicken_has_two_pure_and_one_mixed_equilibrium():
    A = np.array([[0, -1], [1, -10]])            # céder, foncer
    r = S.nash(A, A.T)
    assert as_set(r.equilibria) == {((1.0, 0.0), (0.0, 1.0)), ((0.0, 1.0), (1.0, 0.0)),
                                    ((0.9, 0.1), (0.9, 0.1))}


def test_stag_hunt_has_two_pure_and_one_mixed_equilibrium():
    A = np.array([[4, 0], [3, 3]])               # cerf, lièvre
    r = S.nash(A, A.T)
    assert as_set(r.equilibria) == {((1.0, 0.0), (1.0, 0.0)), ((0.0, 1.0), (0.0, 1.0)),
                                    ((0.75, 0.25), (0.75, 0.25))}
    # Règle de sélection publiée : plus forte somme des gains, ici (cerf, cerf)
    assert r.strategy_row.tolist() == [1.0, 0.0]


def test_matching_pennies_has_only_the_mixed_equilibrium():
    A = np.array([[1, -1], [-1, 1]])
    r = S.nash(A, -A)
    assert as_set(r.equilibria) == {((0.5, 0.5), (0.5, 0.5))}


def test_rock_paper_scissors_minimax_and_nash_agree():
    A = np.array([[0, -1, 1], [1, 0, -1], [-1, 1, 0]])
    m = S.minimax(A)
    assert m.value == pytest.approx(0.0, abs=1e-6)
    assert np.allclose(m.strategy_row, 1 / 3, atol=1e-5) and np.allclose(m.strategy_col, 1 / 3, atol=1e-5)
    r = S.nash(A, -A)
    assert as_set(r.equilibria) == {((0.3333,) * 3, (0.3333,) * 3)}


def test_minimax_value_of_a_zero_sum_game_with_a_saddle_point():
    A = np.array([[3, 1, 4], [2, 0, 1], [5, 1, 6]])   # point-selle de valeur 1
    m = S.minimax(A)
    assert m.value == pytest.approx(1.0, abs=1e-6)


# ── Critère d'équilibre sur des jeux quelconques ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('seed', range(6))
def test_every_returned_equilibrium_satisfies_the_nash_condition(seed):
    rng = np.random.default_rng(seed)
    for trial in range(40):
        m, n = rng.integers(2, 5, size=2)
        if trial % 2:      # gains entiers sur une petite plage : jeux souvent dégénérés
            A = rng.integers(-3, 4, size=(m, n)).astype(float)
            B = rng.integers(-3, 4, size=(m, n)).astype(float)
        else:
            A, B = rng.normal(size=(m, n)), rng.normal(size=(m, n))
        r = S.nash(A, B)
        assert r.equilibria, f'aucun équilibre trouvé : A={A.tolist()} B={B.tolist()}'
        for p, q in r.equilibria:
            assert is_nash(A, B, p, q), f'faux équilibre p={p} q={q} pour A={A.tolist()} B={B.tolist()}'
        assert is_nash(A, B, r.strategy_row, r.strategy_col)
        assert r.value == pytest.approx(float(r.strategy_row @ A @ r.strategy_col), abs=1e-5)


def test_a_nondegenerate_game_has_an_odd_number_of_equilibria():
    """Théorème de Wilson : un jeu non dégénéré a un nombre impair d'équilibres."""
    rng = np.random.default_rng(42)
    for _ in range(30):
        A, B = rng.normal(size=(3, 3)), rng.normal(size=(3, 3))
        assert len(S.nash(A, B).equilibria) % 2 == 1


# ── Échecs explicites, jamais une valeur inventée ────────────────────────────────────────────────────────────────────

def test_a_failed_minimax_publishes_no_value(monkeypatch):
    import Flask.modules.game_theory.solver as solver_mod

    class _Failed:
        success, message, x = False, 'forcé', None

    monkeypatch.setattr(solver_mod, 'linprog', lambda *a, **k: _Failed())
    r = S.minimax(np.array([[1.0, 2.0], [3.0, 0.0]]))
    assert r.value is None and r.strategy_row is None and r.strategy_col is None
    assert r.metadata['error']


def test_a_nash_search_that_finds_nothing_publishes_no_value(monkeypatch):
    monkeypatch.setattr(GameSolver, '_solve_support', lambda self, *a: None)
    r = S.nash(np.array([[1.0, 0.0], [0.0, 1.0]]), np.array([[1.0, 0.0], [0.0, 1.0]]))
    assert r.value is None and r.strategy_row is None and r.strategy_col is None
    assert r.equilibria == [] and r.metadata['error'] == 'no_equilibrium_found'


def test_robust_minimax_brackets_the_hurwicz_value_and_rejects_bad_inputs():
    low = np.array([[2.0, -2.0], [-3.0, 3.0]])
    high = np.array([[4.0, 0.0], [-1.0, 5.0]])
    for alpha in (0.0, 0.25, 0.5, 1.0):
        r = S.robust_minimax(low, high, alpha=alpha)
        lo, hi = r.robust_interval
        assert lo - 1e-9 <= r.value <= hi + 1e-9
    assert S.robust_minimax(low, high, alpha=0.0).value == pytest.approx(S.minimax(low).value)
    assert S.robust_minimax(low, high, alpha=1.0).value == pytest.approx(S.minimax(high).value)
    with pytest.raises(ValueError):
        S.robust_minimax(low, high, alpha=1.5)
    with pytest.raises(ValueError):
        S.robust_minimax(high, low)
    with pytest.raises(ValueError):
        S.robust_minimax(low, high[:1])
