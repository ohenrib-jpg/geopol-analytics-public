"""
Bac à sable de théorie des jeux (lot 3 de l'audit du module, 12/12/2026).

Jeux à deux joueurs saisis à la main ou choisis parmi des jeux classiques. Aucun flux de données : le bac à sable
résout le jeu tel qu'il est écrit, pour l'enseignement et la vérification du solveur (les équilibres des jeux classiques
sont connus). Rien n'est enregistré.

Le calcul rend : tous les équilibres de Nash trouvés (purs et mixtes) avec leurs gains, l'équilibre principal selon la
règle publiée (plus forte somme des gains), les meilleures réponses de chaque joueur, les issues Pareto-optimales,
l'élimination itérée des stratégies strictement dominées, les niveaux de sécurité (maxmin) de chaque joueur et, pour un
jeu à somme nulle, la valeur du jeu (minimax de von Neumann).
"""

from typing import Dict, List

import numpy as np

from .solver import GameSolver
from .validation import MAX_PAYOFF, _number, _text

# Énumération des supports : 0,24 s en 6x6 ; au-delà le coût est exponentiel (4 s en 8x8). Le bac à sable est public.
SANDBOX_MAX_STRATEGIES = 6
TOL = 1e-9

# Gains ordinaux conventionnels des manuels (seul l'ordre des gains compte pour la nature de l'équilibre)
PRESETS: Dict[str, Dict] = {
    'prisoners_dilemma': {
        'label': 'Dilemme du prisonnier',
        'reference': 'Flood et Dresher (RAND, 1950), mis en récit par A. W. Tucker',
        'lesson': "Un seul équilibre (trahir, trahir), Pareto-dominé par (coopérer, coopérer) : la rationalité "
                  "individuelle contre l'intérêt collectif. Trahir domine strictement.",
        'row_strategies': ['Coopérer', 'Trahir'], 'col_strategies': ['Coopérer', 'Trahir'],
        'payoff_row': [[3, 0], [5, 1]], 'payoff_col': [[3, 5], [0, 1]],
    },
    'chicken': {
        'label': 'Poule mouillée (jeu du bord du gouffre)',
        'reference': 'B. Russell, Common Sense and Nuclear Warfare (1959) ; modèle courant des crises de dissuasion',
        'lesson': "Deux équilibres purs (l'un cède) et un mixte : celui qui s'engage de façon crédible l'emporte, "
                  "et le choc frontal est le pire résultat pour les deux.",
        'row_strategies': ['Céder', 'Foncer'], 'col_strategies': ['Céder', 'Foncer'],
        'payoff_row': [[0, -1], [1, -10]], 'payoff_col': [[0, 1], [-1, -10]],
    },
    'stag_hunt': {
        'label': 'Chasse au cerf',
        'reference': 'J.-J. Rousseau, Discours sur l\'inégalité (1755) ; B. Skyrms, The Stag Hunt (2004)',
        'lesson': "Deux équilibres purs : la coopération (cerf) est meilleure pour tous mais risquée ; le lièvre est "
                  "sûr. Problème de confiance et de coordination.",
        'row_strategies': ['Cerf', 'Lièvre'], 'col_strategies': ['Cerf', 'Lièvre'],
        'payoff_row': [[4, 0], [3, 3]], 'payoff_col': [[4, 3], [0, 3]],
    },
    'battle_of_sexes': {
        'label': 'Bataille des sexes (coordination)',
        'reference': 'R. D. Luce et H. Raiffa, Games and Decisions (1957)',
        'lesson': "Deux équilibres purs que chacun classe différemment, et un mixte : se coordonner compte plus que "
                  "l'issue, mais chacun préfère la sienne.",
        'row_strategies': ['Opéra', 'Match'], 'col_strategies': ['Opéra', 'Match'],
        'payoff_row': [[2, 0], [0, 1]], 'payoff_col': [[1, 0], [0, 2]],
    },
    'matching_pennies': {
        'label': 'Pile ou face (somme nulle)',
        'reference': 'J. von Neumann et O. Morgenstern, Theory of Games and Economic Behavior (1944)',
        'lesson': "Aucun équilibre pur : chaque joueur doit être imprévisible. Équilibre mixte (½, ½), valeur 0.",
        'row_strategies': ['Pile', 'Face'], 'col_strategies': ['Pile', 'Face'],
        'payoff_row': [[1, -1], [-1, 1]], 'payoff_col': [[-1, 1], [1, -1]],
    },
    'rock_paper_scissors': {
        'label': 'Pierre-feuille-ciseaux (somme nulle)',
        'reference': 'Jeu classique ; exemple standard de stratégie mixte',
        'lesson': "Aucune stratégie dominée, aucun équilibre pur : équilibre mixte uniforme (⅓, ⅓, ⅓), valeur 0.",
        'row_strategies': ['Pierre', 'Feuille', 'Ciseaux'], 'col_strategies': ['Pierre', 'Feuille', 'Ciseaux'],
        'payoff_row': [[0, -1, 1], [1, 0, -1], [-1, 1, 0]], 'payoff_col': [[0, 1, -1], [-1, 0, 1], [1, -1, 0]],
    },
    'deterrence': {
        'label': 'Dissuasion (menace et riposte, en forme normale)',
        'reference': 'Illustration pédagogique, gains ordinaux arbitraires (inspirée de T. Schelling, '
                     'The Strategy of Conflict, 1960)',
        'lesson': "Riposter coûte plus au défenseur que céder une fois l'attaque faite. Deux équilibres purs : "
                  "(statu quo, riposter) repose sur une menace non crédible, que la rétroduction en forme extensive "
                  "écarte ; seul (attaquer, céder) y résiste. Jeu dégénéré : le défenseur est indifférent quand rien "
                  "ne se passe, d'où un continuum d'équilibres mixtes dont le solveur ne montre que des points.",
        'row_strategies': ['Statu quo', 'Attaquer'], 'col_strategies': ['Céder si attaque', 'Riposter si attaque'],
        'payoff_row': [[0, 0], [2, -3]], 'payoff_col': [[0, 0], [-1, -2]],
    },
}


def list_presets() -> List[Dict]:
    return [{'id': pid, **preset} for pid, preset in PRESETS.items()]


def clean_game(payload: Dict) -> Dict:
    """Valide un jeu saisi : 2 à 6 stratégies par joueur, gains finis dans [-1000, 1000], libellés bornés."""
    if not isinstance(payload, dict):
        raise ValueError('Objet JSON attendu')
    preset = payload.get('preset')
    if preset is not None:
        if preset not in PRESETS:
            raise ValueError('Jeu classique inconnu')
        payload = {**PRESETS[preset], **{k: v for k, v in payload.items() if k != 'preset'}}

    out = {}
    for key in ('row_strategies', 'col_strategies'):
        strategies = payload.get(key)
        if not isinstance(strategies, list) or not 2 <= len(strategies) <= SANDBOX_MAX_STRATEGIES:
            raise ValueError(f'{key} : 2 à {SANDBOX_MAX_STRATEGIES} stratégies')
        cleaned = [_text(s, f'{key} (stratégie)', 40, min_len=1) for s in strategies]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError(f'{key} : stratégies en double')
        out[key] = cleaned
    m, n = len(out['row_strategies']), len(out['col_strategies'])
    for key in ('payoff_row', 'payoff_col'):
        matrix = payload.get(key)
        if not isinstance(matrix, list) or len(matrix) != m:
            raise ValueError(f'{key} doit avoir {m} lignes')
        rows = []
        for i, line in enumerate(matrix):
            if not isinstance(line, list) or len(line) != n:
                raise ValueError(f'{key}[{i}] doit avoir {n} colonnes')
            rows.append([_number(v, f'{key}[{i}][{j}]', -MAX_PAYOFF, MAX_PAYOFF) for j, v in enumerate(line)])
        out[key] = rows
    return out


def _iterated_strict_dominance(A: np.ndarray, B: np.ndarray) -> List[Dict]:
    """Élimination itérée des stratégies pures strictement dominées par une stratégie pure (A pour le joueur en
    ligne, B pour le joueur en colonne). Rend l'ordre des éliminations."""
    rows, cols = list(range(A.shape[0])), list(range(A.shape[1]))
    steps = []
    changed = True
    while changed:
        changed = False
        for i in list(rows):
            dom = next((k for k in rows if k != i and np.all(A[k, cols] > A[i, cols] + TOL)), None)
            if dom is not None and len(rows) > 1:
                rows.remove(i)
                steps.append({'player': 'row', 'removed': i, 'dominated_by': dom})
                changed = True
        for j in list(cols):
            dom = next((k for k in cols if k != j and np.all(B[rows, k] > B[rows, j] + TOL)), None)
            if dom is not None and len(cols) > 1:
                cols.remove(j)
                steps.append({'player': 'col', 'removed': j, 'dominated_by': dom})
                changed = True
    return steps


def analyze_game(game: Dict) -> Dict:
    """Résout un jeu validé par clean_game."""
    A = np.array(game['payoff_row'], dtype=float)
    B = np.array(game['payoff_col'], dtype=float)
    solver = GameSolver()
    nash = solver.nash(A, B)

    equilibria = []
    for p, q in nash.equilibria:
        p, q = np.array(p), np.array(q)
        equilibria.append({
            'row': np.round(p, 4).tolist(), 'col': np.round(q, 4).tolist(),
            'pure': bool(np.isclose(p.max(), 1.0) and np.isclose(q.max(), 1.0)),
            'payoff_row': round(float(p @ A @ q), 4), 'payoff_col': round(float(p @ B @ q), 4),
        })
    primary = None
    if nash.strategy_row is not None:
        primary = next((k for k, e in enumerate(equilibria)
                        if np.allclose(e['row'], nash.strategy_row, atol=1e-4)
                        and np.allclose(e['col'], nash.strategy_col, atol=1e-4)), None)

    # Meilleures réponses pures : pour chaque colonne, les lignes qui maximisent A ; pour chaque ligne, les colonnes
    # qui maximisent B. Une case meilleure réponse des deux côtés est un équilibre pur.
    best_row = (A >= A.max(axis=0, keepdims=True) - TOL)
    best_col = (B >= B.max(axis=1, keepdims=True) - TOL)

    # Issues pures Pareto-optimales : aucune autre case n'améliore un joueur sans dégrader l'autre
    m, n = A.shape
    pareto = np.ones((m, n), dtype=bool)
    for i in range(m):
        for j in range(n):
            better = (A >= A[i, j] - TOL) & (B >= B[i, j] - TOL) & ((A > A[i, j] + TOL) | (B > B[i, j] + TOL))
            pareto[i, j] = not better.any()

    zero_sum = bool(np.allclose(A + B, 0.0, atol=1e-9))
    # Niveaux de sécurité (maxmin en stratégies mixtes) : le gain que chaque joueur peut se garantir
    sec_row = solver.minimax(A)
    sec_col = solver.minimax(B.T)

    return {
        'row_strategies': game['row_strategies'],
        'col_strategies': game['col_strategies'],
        'payoff_row': A.tolist(),
        'payoff_col': B.tolist(),
        'equilibria': equilibria,
        'primary_equilibrium': primary,
        'selection': 'max_combined_payoff',
        'equilibrium_error': nash.metadata.get('error'),
        'best_response_row': best_row.tolist(),
        'best_response_col': best_col.tolist(),
        'pareto_optimal': pareto.tolist(),
        'dominance_steps': _iterated_strict_dominance(A, B),
        'zero_sum': zero_sum,
        'security_level_row': sec_row.value,
        'security_strategy_row': None if sec_row.strategy_row is None else np.round(sec_row.strategy_row, 4).tolist(),
        'security_level_col': sec_col.value,
        'security_strategy_col': None if sec_col.strategy_row is None else np.round(sec_col.strategy_row, 4).tolist(),
        # Jeu à somme nulle : la valeur de von Neumann est le niveau de sécurité du joueur en ligne
        'minimax_value': sec_row.value if zero_sum else None,
    }
