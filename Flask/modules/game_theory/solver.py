"""
Von Neumann Game Theory Solver
==============================
Phase 1 — Pure mathematical foundations.

Three solver modes:
1. Minimax (zero-sum 2-player) via linear programming
2. Nash equilibrium (general-sum) via support enumeration
3. Robust minimax on interval-valued payoffs [Bel, Pl] (Dempster-Shafer ready)

All methods work on numpy arrays. No external data dependency.
"""

import numpy as np
from scipy.optimize import linprog
from itertools import combinations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# Tolérance du critère d'équilibre : aucune stratégie pure ne rapporte plus que la stratégie mixte jouée
NASH_TOL = 1e-8


@dataclass
class GameResult:
    """Result of a game theory computation.

    En cas d'échec (programme linéaire infaisable, aucun équilibre trouvé), `value` et les stratégies valent None et
    `metadata['error']` dit pourquoi : jamais une valeur 0,0 ni des stratégies uniformes inventées.
    """
    method: str
    value: Optional[float]                # game value (minimax) or row payoff at the primary Nash equilibrium
    strategy_row: Optional[np.ndarray]    # mixed strategy player 1 (row)
    strategy_col: Optional[np.ndarray]    # mixed strategy player 2 (col)
    equilibria: list = field(default_factory=list)  # multiple Nash equilibria if found
    robust_interval: Optional[tuple] = None         # (lower, upper) for robust minimax
    metadata: dict = field(default_factory=dict)


class GameSolver:
    """
    Pure game theory solver.

    Usage:
        solver = GameSolver()

        # Zero-sum minimax
        A = np.array([[3, -1], [-2, 4]])
        result = solver.minimax(A)

        # General-sum Nash
        A = np.array([[3, 0], [5, 1]])  # row player payoffs
        B = np.array([[3, 5], [0, 1]])  # col player payoffs
        result = solver.nash(A, B)

        # Robust minimax on intervals
        A_low = np.array([[2, -2], [-3, 3]])   # Bel (lower bounds)
        A_high = np.array([[4, 0], [-1, 5]])   # Pl (upper bounds)
        result = solver.robust_minimax(A_low, A_high)
    """

    # ─────────────────────────────────────────────────────────────────────
    # 1. MINIMAX — Zero-sum two-player game
    # ─────────────────────────────────────────────────────────────────────

    def minimax(self, payoff_matrix: np.ndarray) -> GameResult:
        """
        Solve a zero-sum game via LP (Von Neumann minimax theorem).

        Row player maximizes, column player minimizes.
        The LP formulation:
            max v
            s.t. A^T x >= v*1  (each col strategy yields at least v)
                 sum(x) = 1, x >= 0

        We solve the dual for computational convenience.

        Args:
            payoff_matrix: (m x n) numpy array, row player payoffs

        Returns:
            GameResult with game value and optimal mixed strategies
        """
        A = np.array(payoff_matrix, dtype=float)
        m, n = A.shape

        # Shift matrix to ensure all positive values (LP requires v > 0)
        shift = 0.0
        if A.min() <= 0:
            shift = abs(A.min()) + 1.0
        A_shifted = A + shift

        # Solve for ROW player (maximizer)
        # Variables: x_1..x_m (strategy probabilities)
        # Maximize v = 1 / sum(x_i) where A_shifted^T @ x >= 1
        # Equivalent LP: minimize sum(x_i) s.t. A_shifted^T @ x >= 1, x >= 0
        c = np.ones(m)  # minimize sum(x_i)
        A_ub = -A_shifted.T  # -A^T x <= -1 (i.e. A^T x >= 1)
        b_ub = -np.ones(n)
        bounds = [(0, None)] * m

        res_row = linprog(c, A_ub=A_ub, b_ub=b_ub, bounds=bounds, method='highs')

        # La matrice décalée est strictement positive : le programme est toujours faisable et borné. Un échec du
        # solveur est publié comme tel (aucune perturbation aléatoire, aucune valeur inventée).
        if not res_row.success:
            return GameResult(
                method='minimax', value=None, strategy_row=None, strategy_col=None,
                metadata={'error': 'lp_failed', 'status': res_row.message}
            )

        # Extract row strategy
        x_raw = res_row.x
        v = 1.0 / x_raw.sum()
        strategy_row = x_raw * v
        game_value = v - shift

        # Solve for COLUMN player (minimizer)
        # minimize sum(y_j) s.t. A_shifted @ y >= 1, y >= 0
        c_col = np.ones(n)
        A_ub_col = -A_shifted
        b_ub_col = -np.ones(m)
        bounds_col = [(0, None)] * n

        res_col = linprog(c_col, A_ub=A_ub_col, b_ub=b_ub_col,
                          bounds=bounds_col, method='highs')

        if not res_col.success:
            return GameResult(
                method='minimax', value=None, strategy_row=None, strategy_col=None,
                metadata={'error': 'lp_failed_column_player', 'status': res_col.message}
            )
        y_raw = res_col.x
        v_col = 1.0 / y_raw.sum()
        strategy_col = y_raw * v_col

        return GameResult(
            method='minimax',
            value=round(game_value, 6),
            strategy_row=np.round(strategy_row, 6),
            strategy_col=np.round(strategy_col, 6),
            metadata={'shift': shift, 'lp_status': res_row.message}
        )

    # ─────────────────────────────────────────────────────────────────────
    # 2. NASH EQUILIBRIUM — General-sum via support enumeration
    # ─────────────────────────────────────────────────────────────────────

    def nash(self, A: np.ndarray, B: np.ndarray,
             max_support_size: int = 0) -> GameResult:
        """
        Find Nash equilibria via support enumeration.

        For every pair of supports (I, J), solves the indifference conditions (each strategy of J gives the column
        player the same payoff against p, each strategy of I gives the row player the same payoff against q, both
        strategies sum to 1). A candidate is kept only if it satisfies the full Nash condition: no pure strategy of
        either player pays more than the mixed strategy played (tolerance NASH_TOL). Non-square systems (degenerate
        games) are solved by least squares, and their solution is accepted only if it passes that same test.

        Cost: (2^m - 1)(2^n - 1) supports — 0.01 s for 4x4, about 3.5 s for 8x8 (the custom scenario limit).

        In a degenerate game the equilibria may form a continuum: the method then returns some of its points, so
        `n_equilibria` counts the distinct equilibria found, not necessarily all of them.

        Args:
            A: (m x n) row player payoff matrix
            B: (m x n) column player payoff matrix
            max_support_size: limit enumeration (0 = no limit)

        Returns:
            GameResult with the primary equilibrium (highest combined payoff p·A·q + p·B·q) and all equilibria found in
            .equilibria; value = row payoff at the primary equilibrium. If none is found, value and strategies are None.
        """
        A = np.array(A, dtype=float)
        B = np.array(B, dtype=float)
        if A.ndim != 2 or A.shape != B.shape:
            raise ValueError('A and B must be matrices of the same shape')
        m, n = A.shape

        if max_support_size == 0:
            max_support_size = max(m, n)

        equilibria = []

        for k_row in range(1, min(m, max_support_size) + 1):
            for k_col in range(1, min(n, max_support_size) + 1):
                for supp_row in combinations(range(m), k_row):
                    for supp_col in combinations(range(n), k_col):
                        eq = self._solve_support(A, B, supp_row, supp_col)
                        if eq is None:
                            continue
                        if not any(np.allclose(eq[0], p, atol=1e-6) and np.allclose(eq[1], q, atol=1e-6)
                                   for p, q in equilibria):
                            equilibria.append(eq)

        if not equilibria:
            # Un équilibre existe toujours (Nash, 1950) : ne pas le trouver est un échec du calcul, publié comme tel
            return GameResult(
                method='nash', value=None, strategy_row=None, strategy_col=None,
                equilibria=[], metadata={'error': 'no_equilibrium_found', 'n_equilibria': 0}
            )

        # Primary equilibrium: highest combined payoff (documented selection rule)
        best_idx = max(range(len(equilibria)),
                       key=lambda i: equilibria[i][0] @ (A + B) @ equilibria[i][1])

        p_best, q_best = equilibria[best_idx]
        game_value = float(p_best @ A @ q_best)

        return GameResult(
            method='nash',
            value=round(game_value, 6),
            strategy_row=np.round(p_best, 6),
            strategy_col=np.round(q_best, 6),
            equilibria=[(np.round(p, 6).tolist(), np.round(q, 6).tolist())
                        for p, q in equilibria],
            metadata={'n_equilibria': len(equilibria), 'selection': 'max_combined_payoff'}
        )

    @staticmethod
    def is_equilibrium(A: np.ndarray, B: np.ndarray, p: np.ndarray, q: np.ndarray,
                       tol: float = NASH_TOL) -> bool:
        """Nash condition: no pure strategy pays either player more than the mixed strategy played."""
        A, B = np.asarray(A, dtype=float), np.asarray(B, dtype=float)
        p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
        scale = max(1.0, float(np.abs(A).max()), float(np.abs(B).max()))
        return bool((A @ q).max() <= p @ A @ q + tol * scale and (B.T @ p).max() <= p @ B @ q + tol * scale)

    @staticmethod
    def _indifferent_mix(P_sub: np.ndarray) -> Optional[np.ndarray]:
        """
        Mixed strategy x over k rows such that the k' columns of P_sub (k x k') give the same value x·P_sub[:, j].

        Solves [P_sub[:, j] - P_sub[:, 0]]·x = 0 (j = 1..k'-1) and sum(x) = 1, then checks the residual: a least
        squares solution that does not satisfy the equations is rejected (before 12/12/2026 it was accepted).
        """
        k, k2 = P_sub.shape
        M = np.ones((k2, k))
        rhs = np.zeros(k2)
        rhs[-1] = 1.0
        for j in range(k2 - 1):
            M[j, :] = P_sub[:, j + 1] - P_sub[:, 0]
        try:
            if k2 == k:
                x = np.linalg.solve(M, rhs)
            else:
                x = np.linalg.lstsq(M, rhs, rcond=None)[0]
        except np.linalg.LinAlgError:
            return None
        if not np.allclose(M @ x, rhs, atol=1e-9 * max(1.0, float(np.abs(P_sub).max()))):
            return None
        if np.any(x < -1e-10):
            return None
        x = np.maximum(x, 0.0)
        total = x.sum()
        if total < 1e-10:
            return None
        return x / total

    def _solve_support(self, A, B, supp_row, supp_col):
        """
        Candidate equilibrium for the given supports, or None.

        The row player mixes over supp_row so that the column player is indifferent over supp_col (system on B), and
        vice versa (system on A). The candidate is returned only if it satisfies the full Nash condition.
        """
        m, n = A.shape
        rows, cols = list(supp_row), list(supp_col)

        p_sub = self._indifferent_mix(B[np.ix_(rows, cols)])
        if p_sub is None:
            return None
        q_sub = self._indifferent_mix(A[np.ix_(rows, cols)].T)
        if q_sub is None:
            return None

        p_full = np.zeros(m)
        p_full[rows] = p_sub
        q_full = np.zeros(n)
        q_full[cols] = q_sub

        if not self.is_equilibrium(A, B, p_full, q_full):
            return None
        return (p_full, q_full)

    # ─────────────────────────────────────────────────────────────────────
    # 3. ROBUST MINIMAX — Interval-valued payoffs [Bel, Pl]
    # ─────────────────────────────────────────────────────────────────────

    def robust_minimax(self, A_low: np.ndarray, A_high: np.ndarray,
                       alpha: float = 0.5) -> GameResult:
        """
        Robust minimax on interval-valued payoff matrix.

        Each cell (i,j) has payoff in [A_low[i,j], A_high[i,j]].
        This models Dempster-Shafer uncertainty: Bel = lower, Pl = upper.
        Ignorance = Pl - Bel.

        The robust approach:
        - Pessimistic (alpha=0): use A_low (worst case for row player)
        - Optimistic (alpha=1): use A_high (best case for row player)
        - Hurwicz (0<alpha<1): A_alpha = alpha * A_high + (1-alpha) * A_low

        Additionally computes bounds:
        - Lower bound: minimax on A_low (guaranteed minimum)
        - Upper bound: minimax on A_high (potential maximum)
        - Interval [lower, upper] = uncertainty range on game value

        Args:
            A_low: lower bounds (Bel) of payoffs
            A_high: upper bounds (Pl) of payoffs
            alpha: Hurwicz parameter (0=pessimistic, 1=optimistic, 0.5=neutral)

        Returns:
            GameResult with robust strategy and uncertainty interval
        """
        A_low = np.array(A_low, dtype=float)
        A_high = np.array(A_high, dtype=float)

        if A_low.shape != A_high.shape:
            raise ValueError('A_low and A_high must have the same shape')
        if not np.all(A_high >= A_low - 1e-10):
            raise ValueError('upper bounds must be >= lower bounds')
        if not 0.0 <= float(alpha) <= 1.0:
            raise ValueError('alpha (Hurwicz) must lie in [0, 1]')

        # Hurwicz combination
        A_alpha = alpha * A_high + (1 - alpha) * A_low

        # Solve three games (the value of a zero-sum game is monotone in each payoff: low <= alpha <= high)
        result_low = self.minimax(A_low)
        result_high = self.minimax(A_high)
        result_alpha = self.minimax(A_alpha)

        # Ignorance metric per cell
        ignorance = A_high - A_low
        avg_ignorance = float(ignorance.mean())
        max_ignorance = float(ignorance.max())

        failed = [r.metadata.get('error') for r in (result_low, result_high, result_alpha) if r.value is None]
        if failed:
            return GameResult(
                method='robust_minimax', value=None, strategy_row=None, strategy_col=None,
                robust_interval=None,
                metadata={'alpha': alpha, 'error': failed[0],
                          'avg_ignorance': round(avg_ignorance, 4), 'max_ignorance': round(max_ignorance, 4)}
            )

        # The robust strategy is the Hurwicz solution
        return GameResult(
            method='robust_minimax',
            value=result_alpha.value,
            strategy_row=result_alpha.strategy_row,
            strategy_col=result_alpha.strategy_col,
            robust_interval=(result_low.value, result_high.value),
            metadata={
                'alpha': alpha,
                'value_pessimistic': result_low.value,
                'value_optimistic': result_high.value,
                'uncertainty_range': round(result_high.value - result_low.value, 6),
                'avg_ignorance': round(avg_ignorance, 4),
                'max_ignorance': round(max_ignorance, 4),
                'strategy_pessimistic': result_low.strategy_row.tolist(),
                'strategy_optimistic': result_high.strategy_row.tolist(),
            }
        )

    # ─────────────────────────────────────────────────────────────────────
    # 3b. QUANTAL RESPONSE EQUILIBRIUM (logit QRE, McKelvey & Palfrey 1995)
    # ─────────────────────────────────────────────────────────────────────

    # λ parcouru de 0 (hasard pur) vers la rationalité parfaite (λ → ∞ : un équilibre de Nash)
    QRE_GRID = tuple([round(0.1 * k, 1) for k in range(11)] +
                     [round(float(x), 4) for x in np.geomspace(1.2, 200.0, 60)])

    @staticmethod
    def _unit_scale(M: np.ndarray) -> np.ndarray:
        """Gains d'un joueur ramenés à [0, 1] (λ sans unité, comparable d'un jeu à l'autre)."""
        M = np.asarray(M, dtype=float)
        span = float(M.max() - M.min())
        return (M - M.min()) / span if span > 0 else np.zeros_like(M)

    @staticmethod
    def _softmax(x: np.ndarray) -> np.ndarray:
        e = np.exp(x - x.max())
        return e / e.sum()

    def qre_branch(self, A: np.ndarray, B: np.ndarray, lambdas) -> List[Tuple[float, np.ndarray, np.ndarray]]:
        """
        Branche principale du QRE logit : p ∝ exp(λ·Ã q), q ∝ exp(λ·B̃ᵀ p), gains de chaque joueur ramenés à [0, 1].

        Suivie par continuation depuis λ = 0 (stratégies uniformes) jusqu'au plus grand λ demandé, chaque point fixe
        partant du précédent (itération amortie) : c'est la branche qui relie le hasard pur à un équilibre de Nash
        (McKelvey et Palfrey, 1995). Rend [(λ, p, q)] dans l'ordre des λ croissants.
        """
        An, Bn = self._unit_scale(A), self._unit_scale(B)
        m, n = An.shape
        p, q = np.ones(m) / m, np.ones(n) / n
        out = []
        for lam in sorted(float(x) for x in lambdas):
            for _ in range(5000):
                p_new = 0.5 * p + 0.5 * self._softmax(lam * (An @ q))
                q_new = 0.5 * q + 0.5 * self._softmax(lam * (Bn.T @ p))
                done = max(np.abs(p_new - p).max(), np.abs(q_new - q).max()) < 1e-12
                p, q = p_new, q_new
                if done:
                    break
            out.append((lam, p.copy(), q.copy()))
        return out

    def qre(self, A: np.ndarray, B: np.ndarray, lam: float) -> Tuple[np.ndarray, np.ndarray]:
        """QRE logit sur la branche principale, au λ donné."""
        grid = [x for x in self.QRE_GRID if x < lam] + [float(lam)]
        _, p, q = self.qre_branch(A, B, grid)[-1]
        return p, q

    def qre_fit(self, A: np.ndarray, B: np.ndarray, observed_row: Optional[np.ndarray],
                observed_col: Optional[np.ndarray]) -> Dict:
        """
        λ du maximum de vraisemblance : le comportement observé (distributions de référence) traité comme des
        fréquences, log L(λ) = Σ o·log p(λ) sur les joueurs observés, sur la grille QRE_GRID.
        """
        rows = [(lam, p, q) for lam, p, q in self.qre_branch(A, B, self.QRE_GRID)]

        def loglik(p, q):
            ll = 0.0
            if observed_row is not None:
                ll += float(np.asarray(observed_row) @ np.log(np.maximum(p, 1e-300)))
            if observed_col is not None:
                ll += float(np.asarray(observed_col) @ np.log(np.maximum(q, 1e-300)))
            return ll
        scored = [(loglik(p, q), lam, p, q) for lam, p, q in rows]
        best = max(scored, key=lambda t: t[0])
        return {'lambda': best[1], 'log_likelihood': round(best[0], 6), 'log_likelihood_uniform': round(scored[0][0], 6),
                'row': best[2], 'col': best[3], 'at_grid_edge': best[1] == max(self.QRE_GRID)}

    # ─────────────────────────────────────────────────────────────────────
    # 4. UTILITIES
    # ─────────────────────────────────────────────────────────────────────

    def expected_payoff(self, A: np.ndarray, p: np.ndarray, q: np.ndarray) -> float:
        """Compute expected payoff p^T A q."""
        return float(np.array(p) @ np.array(A) @ np.array(q))

    def best_response(self, A: np.ndarray, opponent_strategy: np.ndarray,
                      is_row_player: bool = True) -> int:
        """
        Find pure best response to opponent's mixed strategy.

        Args:
            A: payoff matrix for the responding player
            opponent_strategy: mixed strategy of opponent
            is_row_player: True if computing BR for row player

        Returns:
            Index of the pure best response
        """
        A = np.array(A, dtype=float)
        opp = np.array(opponent_strategy, dtype=float)

        if is_row_player:
            # Row player's payoff for each pure strategy: A @ q
            payoffs = A @ opp
        else:
            # Col player's payoff for each pure strategy: A^T @ p
            payoffs = A.T @ opp

        return int(np.argmax(payoffs))

    def dominance_elimination(self, A: np.ndarray,
                              strict: bool = True) -> tuple:
        """
        Iteratively eliminate dominated strategies.

        Returns:
            (reduced_A, remaining_rows, remaining_cols)
        """
        A = np.array(A, dtype=float)
        rows = list(range(A.shape[0]))
        cols = list(range(A.shape[1]))

        changed = True
        while changed:
            changed = False

            # Eliminate dominated rows (row player maximizes)
            to_remove = []
            for i in range(len(rows)):
                for j in range(len(rows)):
                    if i == j:
                        continue
                    if strict:
                        if np.all(A[j, :] > A[i, :]):
                            to_remove.append(i)
                            break
                    else:
                        if np.all(A[j, :] >= A[i, :]) and np.any(A[j, :] > A[i, :]):
                            to_remove.append(i)
                            break
            if to_remove:
                for idx in sorted(set(to_remove), reverse=True):
                    A = np.delete(A, idx, axis=0)
                    rows.pop(idx)
                changed = True

            # Eliminate dominated cols (col player minimizes in zero-sum)
            to_remove = []
            for i in range(len(cols)):
                for j in range(len(cols)):
                    if i == j:
                        continue
                    if strict:
                        if np.all(A[:, j] < A[:, i]):
                            to_remove.append(i)
                            break
                    else:
                        if np.all(A[:, j] <= A[:, i]) and np.any(A[:, j] < A[:, i]):
                            to_remove.append(i)
                            break
            if to_remove:
                for idx in sorted(set(to_remove), reverse=True):
                    A = np.delete(A, idx, axis=1)
                    cols.pop(idx)
                changed = True

        return A, rows, cols

    def regret_matrix(self, A: np.ndarray) -> np.ndarray:
        """
        Compute minimax regret matrix (Savage criterion).
        Useful for decision under uncertainty.

        regret[i,j] = max_k(A[k,j]) - A[i,j]
        """
        A = np.array(A, dtype=float)
        col_max = A.max(axis=0)
        return col_max - A
