"""
Flask/modules/pattern_engine/analogues.py
Méthode des analogues sur l'espace de marché (P1, phase 2, décisions du 17/10/2026) : pour une situation, les séances
passées les plus proches et ce qui les a suivies ; puis l'évaluation glissante qui dit si cette méthode prévoit mieux
qu'une référence naïve.

Règles, toutes fixées a priori (avant tout calcul sur les données) :
- distance masquée, comme concordance.masked_similarity : 1 − écart absolu moyen sur les dimensions mesurées des deux
  côtés ; comparaison seulement si ces dimensions communes pèsent au moins la moitié de l'espace ;
- seules comptent les séances dont la suite était connue AVANT le jour considéré (aucune fuite d'information) ;
- les 90 jours qui précèdent sont exclus : on cherche des analogues historiques, pas la persistance de la veille ;
- un analogue par épisode : deux analogues retenus sont espacés d'au moins max(30 jours, horizon), sinon un même
  épisode compterait vingt fois ;
- référence : la « climatologie », distribution de toutes les suites connues à la même date, sans condition, récentes
  comprises (la référence n'est pas affaiblie) ;
- score : Brier sur trois issues du S&P (baisse < −1 %, neutre, hausse > +1 %, même seuil que outcome_tracker), et
  écart absolu de la médiane ; habileté = 1 − score des analogues / score de la référence (> 0 : meilleur).

Aucun lecteur : le résultat n'entre dans aucune décision, aucun rapport ni aucun contexte LLM (injection suspendue
jusqu'à preuve, décision du 17/10/2026). L'évaluation est cette preuve, ou son absence.
"""

from bisect import bisect_left, insort
from datetime import date
from typing import Dict, List, Optional

import numpy as np

from .market_space import FEATURE_NAMES, HORIZONS, MIN_SPACE_COVERAGE, WEIGHTS

K = 20
MIN_SPACING_DAYS = 30
EXCLUDE_RECENT_DAYS = 90
SIGNIFICANT_MOVE = 1.0
CLASSES = ('down', 'neutral', 'up')
OUTCOME_FIELDS = ('spy', 'vix', 'tnx', 'gold', 'btc')

EVAL_START = date(2007, 1, 1)           # la bibliothèque a alors six ans ; 2008 est dans l'évaluation
EVAL_STEP = 5                           # une séance évaluée sur cinq
PERIODS = (('2007-2015', date(2007, 1, 1), date(2015, 12, 31)), ('2016-', date(2016, 1, 1), date(2100, 1, 1)))
CALM_VIX, STRESS_VIX, RATE_PRESSURE_PP = 15.0, 25.0, 1.0
SUBSETS = {
    'all': lambda v: True,
    'calm': lambda v: _lt(v.get('vix_level'), CALM_VIX),
    'calm_rate_pressure': lambda v: _lt(v.get('vix_level'), CALM_VIX) and _ge(v.get('y10_change_1y'), RATE_PRESSURE_PP),
    'stress': lambda v: _ge(v.get('vix_level'), STRESS_VIX),
}
SUBSET_LABELS = {
    'all': 'toutes les séances évaluées',
    'calm': f'marché calme (VIX < {CALM_VIX:g})',
    'calm_rate_pressure': f'calme, taux à 10 ans en hausse d\'au moins {RATE_PRESSURE_PP:g} point sur un an',
    'stress': f'stress (VIX ≥ {STRESS_VIX:g})',
}


def _lt(x, t):
    return x is not None and x < t


def _ge(x, t):
    return x is not None and x >= t


def classify(change: Optional[float]) -> Optional[str]:
    if change is None:
        return None
    return 'down' if change < -SIGNIFICANT_MOVE else 'up' if change > SIGNIFICANT_MOVE else 'neutral'


def percentiles(values, qs=(10, 25, 50, 75, 90)) -> Dict[str, Optional[float]]:
    if not len(values):
        return {f'p{q}': None for q in qs}
    arr = np.asarray(values, dtype=float)
    return {f'p{q}': round(float(np.percentile(arr, q)), 3) for q in qs}


class Library:
    """Les situations de la bibliothèque sous forme de tableaux (une ligne par séance)."""

    def __init__(self, situations: List[dict]):
        self.situations = situations
        self.days = np.array([s['day'].toordinal() for s in situations], dtype=np.int64)
        self.X = np.array([[np.nan if v is None else v for v in s['vector']] for s in situations],
                          dtype=float).reshape(len(situations), len(FEATURE_NAMES))
        self.M = ~np.isnan(self.X)
        self.w = np.asarray(WEIGHTS, dtype=float)
        self.coverage = (self.M * self.w).sum(axis=1) / self.w.sum() if len(situations) else np.zeros(0)
        self.outcome = {}
        self.known_on = {}
        for h in HORIZONS:
            spy, known = [], []
            for s in situations:
                o = (s.get('outcomes') or {}).get(h) or {}
                measured = o.get('status') == 'measured' and o.get('spy') is not None and o.get('outcome_date')
                spy.append(o['spy'] if measured else np.nan)
                known.append(date.fromisoformat(o['outcome_date']).toordinal() if measured else np.iinfo(np.int64).max)
            self.outcome[h] = np.array(spy, dtype=float)
            self.known_on[h] = np.array(known, dtype=np.int64)

    def __len__(self):
        return len(self.situations)

    def known(self, day: date, horizon: int) -> np.ndarray:
        """Séances dont la suite à cet horizon était connue avant `day`."""
        return self.known_on[horizon] < day.toordinal()

    def eligible(self, day: date, horizon: int) -> np.ndarray:
        """Candidats analogues : suite connue avant `day`, hors des 90 jours qui le précèdent, situation mesurée à au
        moins la moitié."""
        return self.known(day, horizon) & (self.days <= day.toordinal() - EXCLUDE_RECENT_DAYS) & \
            (self.coverage >= MIN_SPACE_COVERAGE)

    def climatology(self, day: date, horizon: int) -> np.ndarray:
        """Référence : TOUTES les suites connues avant `day`, récentes comprises (ne pas affaiblir la référence)."""
        values = self.outcome[horizon]
        return values[self.known(day, horizon) & ~np.isnan(values)]

    def similarity(self, vector) -> tuple:
        """(ressemblance, couverture commune) de chaque séance avec `vector` (distance masquée)."""
        t = np.array([np.nan if v is None else v for v in vector], dtype=float)
        tm = ~np.isnan(t)
        shared = self.M & tm
        shared_w = (shared * self.w).sum(axis=1)
        diff = np.where(shared, np.abs(np.nan_to_num(self.X) - np.nan_to_num(t)), 0.0)
        with np.errstate(invalid='ignore', divide='ignore'):
            sim = 1.0 - (diff * self.w).sum(axis=1) / shared_w
        return sim, shared_w / self.w.sum()


def select(lib: Library, sim: np.ndarray, shared: np.ndarray, mask: np.ndarray, horizon: int, k: int = K) -> List[int]:
    """Les k séances les plus proches parmi `mask`, espacées d'au moins max(30 jours, horizon)."""
    spacing = max(MIN_SPACING_DAYS, horizon)
    candidates = np.flatnonzero(mask & (shared >= MIN_SPACE_COVERAGE) & ~np.isnan(sim))
    if not len(candidates):
        return []
    order = candidates[np.argsort(-sim[candidates], kind='stable')]
    picked, picked_days = [], []
    for idx in order:
        d = int(lib.days[idx])
        j = bisect_left(picked_days, d)
        if (j < len(picked_days) and picked_days[j] - d < spacing) or (j > 0 and d - picked_days[j - 1] < spacing):
            continue
        insort(picked_days, d)
        picked.append(int(idx))
        if len(picked) == k:
            break
    return picked


def probabilities(changes) -> Dict[str, Optional[float]]:
    labels = [classify(c) for c in changes if c is not None and not np.isnan(c)]
    if not labels:
        return {c: None for c in CLASSES}
    return {c: round(labels.count(c) / len(labels), 3) for c in CLASSES}


def brier(probs: Dict[str, float], realized: str) -> float:
    return sum((probs[c] - (1.0 if c == realized else 0.0)) ** 2 for c in CLASSES)


def analogues_for(lib: Library, situation: dict, horizon: int, k: int = K) -> dict:
    """Analogues d'une situation à un horizon, avec la référence climatologique du même jour."""
    mask = lib.eligible(situation['day'], horizon)
    sim, shared = lib.similarity(situation['vector'])
    picked = select(lib, sim, shared, mask, horizon, k)
    clim = lib.climatology(situation['day'], horizon)
    rows = []
    for idx in picked:
        s = lib.situations[idx]
        o = s['outcomes'][horizon]
        rows.append({'day': s['day'].isoformat(), 'similarity': round(float(sim[idx]), 4),
                     'shared_coverage': round(float(shared[idx]), 4),
                     **{f: o.get(f) for f in OUTCOME_FIELDS}})
    spy = [r['spy'] for r in rows]
    return {
        'horizon_days': horizon,
        'n': len(rows),
        'analogues': rows,
        'spy': percentiles(spy),
        'probabilities': probabilities(spy),
        'climatology': {'n': int(len(clim)), 'spy': percentiles(clim), 'probabilities': probabilities(clim)},
    }


def current(lib: Library, situation: dict) -> dict:
    """Analogues de la situation du jour à chaque horizon ; rien si elle est mesurée à moins de la moitié."""
    base = {'day': situation['day'].isoformat(), 'coverage': situation['coverage'],
            'values': situation['values'], 'provenance': situation['provenance']}
    if situation['coverage'] < MIN_SPACE_COVERAGE:
        return {**base, 'status': 'insufficient_coverage', 'horizons': {},
                'reason': f"situation du jour mesurée à {situation['coverage']:.0%} (minimum {MIN_SPACE_COVERAGE:.0%})"}
    horizons = {h: analogues_for(lib, situation, h) for h in HORIZONS}
    status = 'ok' if any(v['n'] for v in horizons.values()) else 'no_comparable_situation'
    return {**base, 'status': status, 'horizons': horizons}


def evaluate(lib: Library, start: date = EVAL_START, step: int = EVAL_STEP, k: int = K) -> dict:
    """Évaluation glissante : chaque séance évaluée n'est prévue qu'avec les suites connues avant elle. Rend, par
    horizon, l'habileté des analogues contre la référence, au total, par période, par sous-ensemble et par année."""
    first = bisect_left(list(lib.days), start.toordinal())
    targets = [i for i in range(first, len(lib), step) if lib.coverage[i] >= MIN_SPACE_COVERAGE]
    result = {'start': start.isoformat(), 'step': step, 'k': k, 'exclude_recent_days': EXCLUDE_RECENT_DAYS,
              'min_spacing_days': MIN_SPACING_DAYS, 'significant_move_pct': SIGNIFICANT_MOVE,
              'subsets': SUBSET_LABELS, 'horizons': {}}
    records = {h: [] for h in HORIZONS}
    for i in targets:
        s = lib.situations[i]
        sim, shared = None, None
        for h in HORIZONS:
            realized = lib.outcome[h][i]
            if np.isnan(realized):
                continue
            mask = lib.eligible(s['day'], h)
            clim = lib.climatology(s['day'], h)
            if len(clim) < k:
                continue
            if sim is None:
                sim, shared = lib.similarity(s['vector'])
            picked = select(lib, sim, shared, mask, h, k)
            if len(picked) < k:
                continue
            ana = lib.outcome[h][picked]
            label = classify(float(realized))
            records[h].append({
                'day': s['day'], 'values': s['values'],
                'bs_ana': brier(probabilities(ana), label), 'bs_clim': brier(probabilities(clim), label),
                'ae_ana': abs(float(np.median(ana)) - float(realized)),
                'ae_clim': abs(float(np.median(clim)) - float(realized)),
            })
    for h in HORIZONS:
        result['horizons'][h] = _summarise(records[h], h, step)
    return result


def _skill(records) -> dict:
    n = len(records)
    if not n:
        return {'n': 0, 'brier_skill': None, 'median_skill': None}
    bs_a, bs_c = sum(r['bs_ana'] for r in records) / n, sum(r['bs_clim'] for r in records) / n
    ae_a, ae_c = sum(r['ae_ana'] for r in records) / n, sum(r['ae_clim'] for r in records) / n
    return {'n': n, 'brier_analogues': round(bs_a, 4), 'brier_climatology': round(bs_c, 4),
            'brier_skill': round(1 - bs_a / bs_c, 4) if bs_c > 0 else None,
            'median_error_analogues': round(ae_a, 3), 'median_error_climatology': round(ae_c, 3),
            'median_skill': round(1 - ae_a / ae_c, 4) if ae_c > 0 else None}


def _summarise(records, horizon: int, step: int) -> dict:
    sessions = max(1.0, horizon * 252 / 365)
    total = _skill(records)
    # Suites qui se chevauchent : nombre approximatif de suites indépendantes
    total['n_independent'] = int(total['n'] * step / max(step, sessions))
    years = {}
    for r in records:
        years.setdefault(r['day'].year, []).append(r)
    by_year = {y: _skill(rs)['brier_skill'] for y, rs in sorted(years.items())}
    scored = [v for v in by_year.values() if v is not None]
    return {
        'overall': total,
        'periods': {name: _skill([r for r in records if lo <= r['day'] <= hi]) for name, lo, hi in PERIODS},
        'subsets': {name: _skill([r for r in records if test(r['values'])]) for name, test in SUBSETS.items()},
        'years': by_year,
        'years_better': sum(1 for v in scored if v > 0),
        'years_scored': len(scored),
    }
