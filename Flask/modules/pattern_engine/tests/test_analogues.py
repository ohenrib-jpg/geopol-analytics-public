"""
P1 phase 2 — méthode des analogues et évaluation glissante (décisions du 17/10/2026).

Fonctions nouvelles. Les bibliothèques sont synthétiques : elles prouvent la logique (aucune fuite d'information, un
analogue par épisode, couverture commune, et une évaluation qui trouve une dépendance réelle et n'en invente pas dans
du bruit), pas la valeur prédictive sur les vrais marchés, que seule l'évaluation sur l'archive du serveur mesure.
"""

import random
from datetime import date, timedelta

import pytest

from Flask.modules.pattern_engine import analogues
from Flask.modules.pattern_engine.analogues import Library
from Flask.modules.pattern_engine.market_space import FEATURE_NAMES, HORIZONS

D = len(FEATURE_NAMES)


def sessions(start: date, end: date):
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def situation(day, vector, spy=None, outcome_dates=None, values=None):
    outcomes = {}
    for h in HORIZONS:
        change = spy(h) if callable(spy) else spy
        known = (outcome_dates or {}).get(h, day + timedelta(days=h))
        outcomes[h] = {'status': 'measured' if change is not None else 'pending', 'spy': change,
                       'outcome_date': known.isoformat() if change is not None else None}
    measured = sum(v is not None for v in vector) / D
    return {'day': day, 'vector': list(vector), 'coverage': round(measured, 4), 'values': values or {},
            'provenance': {}, 'outcomes': outcomes}


def test_an_outcome_unknown_on_the_day_is_never_used():
    target_day = date(2020, 6, 1)
    same = [0.5] * D
    late = situation(target_day - timedelta(days=120), same, spy=4.0,
                     outcome_dates={h: target_day for h in HORIZONS})      # suite connue le jour même : pas avant
    early = situation(target_day - timedelta(days=400), [0.6] * D, spy=-2.0)
    lib = Library([early, late])
    result = analogues.analogues_for(lib, situation(target_day, same), 30)
    assert [r['day'] for r in result['analogues']] == [early['day'].isoformat()]
    assert result['climatology']['n'] == 1


def test_recent_sessions_are_excluded_and_analogues_are_one_per_episode():
    days = sessions(date(2015, 1, 1), date(2019, 12, 31))
    lib = Library([situation(d, [0.5] * D, spy=1.5) for d in days])
    target = situation(date(2020, 1, 2), [0.5] * D)
    for h in HORIZONS:
        picked = [date.fromisoformat(r['day']) for r in analogues.analogues_for(lib, target, h)['analogues']]
        assert len(picked) == analogues.K
        assert all((target['day'] - d).days >= analogues.EXCLUDE_RECENT_DAYS for d in picked)
        gaps = [(b - a).days for a, b in zip(sorted(picked), sorted(picked)[1:])]
        assert min(gaps) >= max(analogues.MIN_SPACING_DAYS, h)


def test_a_comparison_needs_half_of_the_space_in_common():
    half = D // 2
    first = [0.5] * half + [None] * (D - half)
    second = [None] * half + [0.5] * (D - half)
    old = date(2010, 1, 4)
    lib = Library([situation(old, second, spy=2.0), situation(old + timedelta(days=60), first, spy=-2.0)])
    result = analogues.analogues_for(lib, situation(date(2012, 1, 2), first), 7)
    assert [r['day'] for r in result['analogues']] == [(old + timedelta(days=60)).isoformat()]
    assert result['analogues'][0]['shared_coverage'] == pytest.approx(half / D)


def test_the_climatology_keeps_the_recent_outcomes():
    days = sessions(date(2018, 1, 1), date(2019, 12, 31))
    lib = Library([situation(d, [0.5] * D, spy=0.5) for d in days])
    target_day = date(2020, 1, 2)
    known = sum(1 for d in days if d + timedelta(days=30) < target_day)
    result = analogues.analogues_for(lib, situation(target_day, [0.5] * D), 30)
    assert result['climatology']['n'] == known                          # les 90 derniers jours comptent aussi


def test_a_situation_of_the_day_measured_below_half_is_not_compared():
    lib = Library([situation(date(2010, 1, 4), [0.5] * D, spy=1.0)])
    today = situation(date(2012, 1, 2), [0.5] * 5 + [None] * (D - 5))
    result = analogues.current(lib, today)
    assert result['status'] == 'insufficient_coverage' and result['horizons'] == {}


def _ar_library(outcome, seed=7):
    rng = random.Random(seed)
    days = sessions(date(2000, 1, 3), date(2011, 12, 30))
    x, out = 0.5, []
    for d in days:
        x = min(1.0, max(0.0, x + rng.gauss(0, 0.03)))
        vector = [min(1.0, max(0.0, x + rng.gauss(0, 0.02))) for _ in range(D)]
        out.append(situation(d, vector, spy=outcome(x, rng), values={'vix_level': 30 * (1 - x) + 10}))
    return Library(out)


def test_the_evaluation_finds_skill_when_the_outcome_follows_the_state():
    lib = _ar_library(lambda x, rng: 3.0 if x > 0.5 else -3.0)
    result = analogues.evaluate(lib, start=date(2004, 1, 1))
    for h in HORIZONS:
        overall = result['horizons'][h]['overall']
        assert overall['n'] > 100 and overall['brier_skill'] > 0.3, h


def test_the_evaluation_finds_no_skill_in_noise():
    lib = _ar_library(lambda x, rng: rng.choice((-3.0, 0.0, 3.0)))
    result = analogues.evaluate(lib, start=date(2004, 1, 1))
    for h in HORIZONS:
        assert result['horizons'][h]['overall']['brier_skill'] < 0.02, h


def test_the_evaluation_reports_periods_subsets_years_and_independent_samples():
    lib = _ar_library(lambda x, rng: 3.0 if x > 0.5 else -3.0)
    result = analogues.evaluate(lib, start=date(2004, 1, 1))
    h90 = result['horizons'][90]
    assert set(h90['periods']) == {name for name, _, _ in analogues.PERIODS}
    assert set(h90['subsets']) == set(analogues.SUBSETS)
    assert h90['years_scored'] == len([y for y, v in h90['years'].items() if v is not None])
    assert h90['overall']['n_independent'] < h90['overall']['n']        # suites à 90 jours qui se chevauchent
    assert result['k'] == analogues.K and result['exclude_recent_days'] == analogues.EXCLUDE_RECENT_DAYS
