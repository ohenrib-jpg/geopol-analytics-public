"""
Cœur statistique des signaux faibles. Oracles indépendants : numpy (médiane, MAD, atanh), comptages directs, simulations
gaussiennes à graine fixe (le facteur 0,6745 doit redonner des écarts de variance 1), valeurs calculées à la main.
"""

import math
from datetime import date, timedelta

import numpy as np
import pytest

from Flask.modules.weak_signals import detect, stats

D0 = date(2026, 10, 8)


def days_back(values, end=D0):
    """{jour: valeur} pour des valeurs rangées du plus ancien au plus récent, la dernière valeur étant la veille de `end`."""
    n = len(values)
    return {end - timedelta(days=n - i): v for i, v in enumerate(values)}


# --- médiane, MAD, référence ------------------------------------------------------------------------------------------------

def test_median_and_mad_match_numpy_on_random_samples():
    rng = np.random.default_rng(7)
    for size in (1, 2, 5, 14, 28, 101):
        sample = rng.normal(50, 12, size).tolist()
        assert stats.median(sample) == pytest.approx(float(np.median(sample)))
        assert stats.mad(sample) == pytest.approx(float(np.median(np.abs(np.array(sample) - np.median(sample)))))


def test_reference_by_hand():
    ref = stats.reference([1, 2, 3, 4, 5], floor_rel=0.0)
    assert (ref.n, ref.median, ref.mad, ref.mad_effective, ref.floored) == (5, 3.0, 1.0, 1.0, False)
    assert stats.robust_z(8, ref) == pytest.approx(0.6744897501960817 * 5 / 1)
    assert stats.robust_z(3, ref) == 0.0 and stats.robust_z(-2, ref) == pytest.approx(-stats.robust_z(8, ref))


def test_reference_ignores_non_finite_values_and_booleans():
    ref = stats.reference([1, None, 2, float('nan'), 3, float('inf'), True, 4, 5, 'x'], floor_rel=0.0)
    assert (ref.n, ref.median) == (5, 3.0)
    assert stats.reference([None, float('nan')]) is None and stats.reference([]) is None


def test_the_floor_prevents_giant_z_on_an_almost_constant_series():
    constant = [100.0] * 20
    ref = stats.reference(constant, floor_rel=0.01)
    assert (ref.mad, ref.mad_effective, ref.floored) == (0.0, 1.0, True)
    assert stats.robust_z(110, ref) == pytest.approx(0.6744897501960817 * 10 / 1.0)
    assert stats.robust_z(100.4, ref) < 0.3                           # 0,4 % d'écart ne devient pas un signal


def test_without_dispersion_the_z_is_not_defined_rather_than_infinite():
    ref = stats.reference([0.0] * 20, floor_rel=0.01)                   # médiane nulle : le plancher relatif ne sert à rien
    assert ref.mad_effective == 0.0 and stats.robust_z(5.0, ref) is None
    assert stats.robust_z(5.0, stats.reference([0.0] * 20, floor_abs=0.5)) == pytest.approx(0.6744897501960817 * 10)


@pytest.mark.parametrize('bad', [None, float('nan'), float('inf'), True, 'x'])
def test_robust_z_of_a_non_value_is_none(bad):
    assert stats.robust_z(bad, stats.reference([1, 2, 3, 4, 5])) is None


# --- calibration ------------------------------------------------------------------------------------------------------------

def test_the_factor_makes_the_robust_z_a_standard_deviation_for_a_normal_law():
    """Sans le facteur 0,6745 (Φ⁻¹(3/4)), le z d'une loi normale n'aurait pas une variance de 1. Référence très grande : l'erreur
    de la MAD d'un petit échantillon déplacerait les taux (c'est mesuré à part, dans les tests de bruit pur)."""
    rng = np.random.default_rng(42)
    ref = stats.reference(rng.normal(0, 1, 200000).tolist(), floor_rel=0.0)
    draws = rng.normal(0, 1, 500000)
    z = stats.Z_FACTOR * (draws - ref.median) / ref.mad_effective                  # la formule de robust_z, en bloc
    assert [stats.robust_z(float(x), ref) for x in draws[:500]] == pytest.approx(z[:500].tolist())
    assert z.std() == pytest.approx(1.0, abs=0.01)
    assert np.mean(np.abs(z) > 2.5) == pytest.approx(0.0124, abs=0.0008)         # 2·(1 − Φ(2,5))
    assert np.mean(np.abs(z) > 3.5) == pytest.approx(0.00047, abs=0.00015)       # 2·(1 − Φ(3,5))


def test_the_z_does_not_change_under_an_affine_change_of_unit():
    rng = np.random.default_rng(3)
    sample = rng.normal(80, 9, 28).tolist()
    for a, b in ((2.5, 0.0), (1.0, 1000.0), (0.01, -3.0)):
        z1 = stats.robust_z(95.0, stats.reference(sample, floor_rel=0.0))
        z2 = stats.robust_z(a * 95.0 + b, stats.reference([a * v + b for v in sample], floor_rel=0.0))
        assert z2 == pytest.approx(z1)
    z_flipped = stats.robust_z(-95.0, stats.reference([-v for v in sample], floor_rel=0.0))
    assert z_flipped == pytest.approx(-stats.robust_z(95.0, stats.reference(sample, floor_rel=0.0)))


def test_an_extreme_value_in_the_reference_barely_moves_the_z():
    """C'est la raison d'être de la médiane et de la MAD : une moyenne et un écart-type seraient écrasés."""
    rng = np.random.default_rng(5)
    sample = rng.normal(100, 5, 27).tolist()
    clean = stats.robust_z(120.0, stats.reference(sample + [101.0], floor_rel=0.0))
    dirty = stats.robust_z(120.0, stats.reference(sample + [1e6], floor_rel=0.0))
    assert dirty == pytest.approx(clean, rel=0.08)
    z_classic = (120.0 - np.mean(sample + [1e6])) / np.std(sample + [1e6])
    assert abs(z_classic) < 1                                          # le z classique, lui, ne voit plus rien


# --- percentile -------------------------------------------------------------------------------------------------------------

def test_percentile_rank_by_hand_and_against_a_direct_count():
    assert stats.percentile_rank(3, [1, 2, 3, 3, 4]) == 60.0            # (2 + 0,5·2) / 5
    assert stats.percentile_rank(0, [1, 2, 3]) == 0.0 and stats.percentile_rank(9, [1, 2, 3]) == 100.0
    rng = np.random.default_rng(11)
    sample = rng.normal(0, 1, 250)
    for x in (-2.0, 0.0, 0.7, 2.5):
        direct = 100.0 * (np.sum(sample < x) + 0.5 * np.sum(sample == x)) / sample.size
        assert stats.percentile_rank(x, sample.tolist()) == pytest.approx(direct)
    assert stats.percentile_rank(1, []) is None and stats.percentile_rank(float('nan'), [1, 2]) is None


# --- corrélations -----------------------------------------------------------------------------------------------------------

def test_fisher_difference_by_hand_and_against_numpy():
    expected = (np.arctanh(0.5) - np.arctanh(0.1)) / np.sqrt(1 / 18 + 1 / 60)
    assert stats.fisher_z_difference(0.5, 21, 0.1, 63) == pytest.approx(float(expected))
    assert stats.fisher_z_difference(0.5, 21, 0.1, 63) == pytest.approx(1.6707, abs=1e-3)


def test_fisher_difference_is_antisymmetric_zero_for_equal_and_needs_enough_points():
    a = stats.fisher_z_difference(0.6, 21, -0.2, 63)
    assert a > 0
    assert stats.fisher_z_difference(-0.2, 63, 0.6, 21) == pytest.approx(-a)      # l'erreur-type est symétrique en n₁ et n₂
    assert stats.fisher_z_difference(-0.2, 21, 0.6, 63) == pytest.approx(-a)
    assert stats.fisher_z_difference(0.3, 40, 0.3, 40) == 0.0
    assert stats.fisher_z_difference(0.4, 3, 0.1, 63) is None and stats.fisher_z_difference(0.4, 21, 0.1, 2) is None
    assert stats.fisher_z_difference(float('nan'), 21, 0.1, 63) is None
    assert math.isfinite(stats.fisher_z_difference(1.0, 21, -1.0, 63))                    # corrélation parfaite : bornée, pas infinie


def test_fisher_noise_calibration_two_independent_windows_of_the_same_law():
    """Deux fenêtres disjointes d'une même loi (ρ = 0,3) : l'écart de Fisher est de variance ≈ 1."""
    rng = np.random.default_rng(21)
    cov = [[1, 0.3], [0.3, 1]]
    zs = []
    for _ in range(3000):
        a = rng.multivariate_normal([0, 0], cov, 21)
        b = rng.multivariate_normal([0, 0], cov, 63)
        zs.append(stats.fisher_z_difference(np.corrcoef(a.T)[0, 1], 21, np.corrcoef(b.T)[0, 1], 63))
    assert np.std(zs) == pytest.approx(1.0, abs=0.07) and abs(np.mean(zs)) < 0.07


def test_log1p_count():
    assert stats.log1p_count(0) == 0.0
    assert stats.log1p_count(math.e - 1) == pytest.approx(1.0)
    for bad in (-1, None, True, float('nan'), float('inf'), 'x'):
        assert stats.log1p_count(bad) is None


# --- fenêtre de référence ---------------------------------------------------------------------------------------------------

def test_the_window_excludes_the_day_itself_and_everything_after_it():
    series = {D0 - timedelta(days=i): float(i) for i in range(-3, 40)}      # des jours futurs aussi
    values, start, end = detect.window_values(series, D0, window_days=28)
    assert end == D0 - timedelta(days=1) and start == D0 - timedelta(days=28)
    assert sorted(values) == [float(i) for i in range(1, 29)]


def test_the_window_skips_excluded_days_and_non_values():
    series = days_back([1.0, None, 3.0, float('nan'), 5.0, 6.0])
    values, _, _ = detect.window_values(series, D0, 28, exclude=[D0 - timedelta(days=1)])
    assert values == [1.0, 3.0, 5.0]


def test_the_reference_has_exactly_the_window_length():
    series = days_back(list(range(60)))                                # 60 jours, la veille = 59
    values, start, _ = detect.window_values(series, D0, 28)
    assert len(values) == 28 and start == D0 - timedelta(days=28)


# --- lecture d'un jour ------------------------------------------------------------------------------------------------------

def noisy(n, seed=0, mean=100.0, sd=5.0):
    return np.random.default_rng(seed).normal(mean, sd, n).tolist()


def test_a_short_history_is_building_never_a_signal():
    series = days_back(noisy(13))
    series[D0] = 500.0
    reading = detect.read_day(series, D0)
    assert (reading.status, reading.z, reading.n, reading.needed) == (detect.BUILDING, None, 13, 14)
    series2 = days_back(noisy(14))
    series2[D0] = 500.0
    assert detect.read_day(series2, D0).status == detect.OK                   # 14 valeurs : le minimum est atteint


def test_a_missing_value_for_the_day_is_reported_as_such():
    series = days_back(noisy(30))
    assert detect.read_day(series, D0).status == detect.NO_VALUE
    series[D0] = float('nan')
    assert detect.read_day(series, D0).status == detect.NO_VALUE


def test_a_flat_series_without_floor_has_no_dispersion():
    series = days_back([0.0] * 30)
    series[D0] = 3.0
    reading = detect.read_day(series, D0)
    assert reading.status == detect.NO_DISPERSION and reading.z is None
    assert detect.read_day(series, D0, floor_abs=1.0).z == pytest.approx(0.6744897501960817 * 3.0)


def test_the_reading_reports_its_reference_so_that_it_can_be_redone():
    sample = noisy(28, seed=2)
    series = days_back(sample)
    series[D0] = 130.0
    reading = detect.read_day(series, D0)
    oracle = stats.reference(sample)
    assert reading.status == detect.OK and reading.n == 28
    assert reading.ref.median == pytest.approx(float(np.median(sample)))
    assert reading.z == pytest.approx(0.6744897501960817 * (130.0 - reading.ref.median) / oracle.mad_effective)
    assert reading.percentile == 100.0 and reading.ref.start == D0 - timedelta(days=28) and reading.ref.end == D0 - timedelta(days=1)


def test_the_transform_applies_to_the_value_and_to_the_reference():
    counts = [40, 44, 38, 41, 43, 39, 42, 40, 45, 41, 38, 44, 40, 42, 41, 39]
    series = days_back(counts)
    series[D0] = 90
    reading = detect.read_day(series, D0, transform=stats.log1p_count)
    assert reading.value == pytest.approx(math.log1p(90)) and reading.raw == 90
    assert reading.ref.median == pytest.approx(float(np.median([math.log1p(c) for c in counts])))
    assert reading.z > 3.5


def test_a_reference_level_below_the_minimum_gives_no_z():
    """Un passage à 12 navires par jour : un navire de plus ou de moins est 8 % d'écart, pas un signal."""
    counts = [12, 11, 13, 12, 10, 12, 14, 12, 11, 13, 12, 12, 11, 13, 12, 12]
    series = days_back(counts)
    series[D0] = 30
    assert detect.read_day(series, D0, transform=stats.log1p_count).status == detect.OK
    low = detect.read_day(series, D0, transform=stats.log1p_count, min_level=20)
    assert (low.status, low.z) == (detect.LOW_LEVEL, None) and low.ref.median > 0
    assert detect.read_day(series, D0, transform=stats.log1p_count, min_level=12).status == detect.OK    # médiane 12 : seuil inclus
    assert detect.read_day(series, D0, transform=stats.log1p_count, min_level=12.5).status == detect.LOW_LEVEL


def test_the_day_read_never_leaks_into_its_own_reference():
    series = days_back(noisy(28, seed=4))
    series[D0] = 1e9
    reading = detect.read_day(series, D0)
    assert reading.ref.median < 200 and reading.z > 100


# --- niveaux ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('zs, level, direction, persistence', [
    ([0.1, 0.2, 0.3], 'none', None, (0, 3)),
    ([0, 0, 2.4], 'none', None, (0, 3)),
    ([0, 0, 2.5], 'watch', 'up', (0, 3)),
    ([0, 0, -2.6], 'watch', 'down', (0, 3)),
    ([0, 0, 3.6], 'watch', 'up', (1, 3)),                       # un seul relevé fort : pas encore actif
    ([0, 3.4, 3.4], 'watch', 'up', (0, 3)),                     # juste sous le seuil actif : jamais « actif »
    ([3.4, 3.4, 0], 'none', None, (0, 3)),
    ([3.5, 3.5, 0], 'active', 'up', (2, 3)),                    # le seuil est inclus
    ([4.99, 4.99, 0], 'active', 'up', (2, 3)),
    ([3.6, 0, 0], 'none', None, (1, 3)),
    ([3.6, 3.7, 0], 'active', 'up', (2, 3)),                    # lecture littérale : 2 relevés forts sur 3
    ([3.6, 0, 3.6], 'active', 'up', (2, 3)),
    ([-3.6, -3.5, -1.0], 'active', 'down', (2, 3)),
    ([3.6, -3.6, 0], 'none', None, (2, 3)),                     # sens opposés : ce n'est pas une persistance
    ([3.6, -3.6, -3.7], 'watch', 'down', (3, 3)),
    ([5.1, 3.6, 0], 'extreme', 'up', (2, 3)),
    ([3.6, 3.7, 4.9], 'active', 'up', (3, 3)),
    ([3.6, 3.7, 5.0], 'extreme', 'up', (3, 3)),
    ([None, 3.6, 3.6], 'active', 'up', (2, 2)),
    ([3.6, 3.6, None], 'none', None, (2, 2)),                   # pas de relevé aujourd'hui : rien à dire du dernier jour
    ([float('nan'), 3.6, 3.7], 'active', 'up', (2, 2)),
    ([9, 9, 9, 0, 0, 0.1], 'none', None, (0, 3)),              # seuls les 3 derniers relevés comptent
    ([], 'none', None, (0, 0)),
])
def test_levels(zs, level, direction, persistence):
    result = detect.classify(zs)
    assert (result.level, result.direction, result.persistence) == (level, direction, persistence)


def test_a_persistent_shift_becomes_active_and_a_single_spike_stays_a_watch():
    base = noisy(40, seed=9)
    shifted = days_back(base)
    for back in (2, 1, 0):
        shifted[D0 - timedelta(days=back)] = 140.0
    reading, cls = detect.detect(shifted, D0)
    assert cls.level in ('active', 'extreme') and cls.direction == 'up' and cls.persistence[0] >= 2
    spike = days_back(base)
    spike[D0] = 140.0
    reading2, cls2 = detect.detect(spike, D0)
    assert cls2.level == 'watch' and reading2.z > 3.5


# --- bruit pur : le taux de fausses alertes (22.4.3) ------------------------------------------------------------------------

def noise_rates(draw, n_series=60, n_days=90, **kwargs):
    start = date(2026, 1, 1)
    counts = {'watch': 0, 'active': 0, 'extreme': 0, 'total': 0}
    for s in range(n_series):
        series = {start + timedelta(days=i): float(v) for i, v in enumerate(draw(s, n_days))}
        for i in range(31, n_days):
            _, cls = detect.detect(series, start + timedelta(days=i), **kwargs)
            counts['total'] += 1
            if cls.level in counts:
                counts[cls.level] += 1
    return {k: v / counts['total'] for k, v in counts.items() if k != 'total'}


def test_false_alarm_rate_on_pure_gaussian_noise_with_a_28_day_reference():
    """Mesure, pas calcul : avec une référence de 28 valeurs, la MAD est bruitée et les queues de l'écart sont plus lourdes que
    celles de la loi normale (« surveiller » ≈ 3 % au lieu de 1,2 % ; « actif » ≈ 0,05 %)."""
    rates = noise_rates(lambda s, n: np.random.default_rng(1000 + s).normal(100, 5, n))
    assert 0.015 <= rates['watch'] <= 0.05
    assert rates['active'] + rates['extreme'] <= 0.004


def test_false_alarm_rate_stays_bounded_on_skewed_counts():
    rates = noise_rates(lambda s, n: np.random.default_rng(2000 + s).poisson(40, n).astype(float), transform=stats.log1p_count)
    assert rates['watch'] <= 0.06 and rates['active'] + rates['extreme'] <= 0.006
