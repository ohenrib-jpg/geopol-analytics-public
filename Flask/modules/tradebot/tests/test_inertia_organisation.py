"""Trade-Bot v2.2, PR A1 : inertie mesurée et modèle organisationnel (Mintzberg, école de la contingence).

Séries synthétiques à graine fixe : on sait ce que la mesure doit retrouver.
"""

import math
import random
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import engine_v2
from Flask.modules.tradebot import inertia as I
from Flask.modules.tradebot import organisation as O


def _series(rets, start=date(2025, 1, 2)):
    p, d, out = 100.0, start, [(start, 100.0)]
    for r in rets:
        d += timedelta(days=1)
        p *= math.exp(r)
        out.append((d, p))
    return out


def _ar(phi, n, seed, sd=0.01):
    rnd, r, out = random.Random(seed), 0.0, []
    for _ in range(n):
        r = phi * r + rnd.gauss(0, sd)
        out.append(r)
    return out


def _blocks(n, length, seed, drift=0.004, sd=0.01):
    rnd, out, sign = random.Random(seed), [], 1
    for i in range(n):
        if i % length == 0:
            sign = rnd.choice([-1, 1])
        out.append(sign * drift + rnd.gauss(0, sd))
    return out


# ── Inertie : base ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_series_whose_moves_persist_a_day_or_two_is_measured_fast():
    m = I.finalize(I.raw_measure(_series(_ar(0.4, 500, 1))), 'slow')
    assert m['h_star'] == 1 and m['layer_measured'] == 'fast' and m['layer_base'] == 'fast' and m['source'] == 'measured'
    assert m['momentum'] is True and 1 in m['significant']


def test_trends_lasting_weeks_give_a_horizon_of_several_sessions():
    m = I.finalize(I.raw_measure(_series(_blocks(500, 80, 4, drift=0.003))), 'fast')
    assert m['h_star'] in (5, 10, 20) and m['layer_measured'] in ('fast', 'medium')
    assert m['t_stats'][str(m['h_star'])] >= I.T_MIN


@pytest.mark.parametrize('rets', [_ar(-0.4, 500, 2), _ar(0.0, 500, 5), _ar(0.0, 500, 15)])
def test_mean_reversion_or_pure_noise_gives_no_horizon_and_keeps_the_declared_layer(rets):
    m = I.finalize(I.raw_measure(_series(rets)), 'slow')
    assert m['h_star'] is None
    assert (m['layer_base'], m['source']) == ('slow', 'declared') and 'significatif' in m['reason']
    # v2.3 (décision B1) : sans horizon significatif, un momentum éventuel n'a jamais la confiance pleine
    assert m['momentum_confidence'] is None or m['momentum_confidence'] < 1.0


def test_b1_a_weak_persistence_keeps_a_momentum_with_reduced_confidence():
    # Avant la v2.3, une persistance non significative coupait le momentum : couche tactique vide depuis le 16/10/2026
    m = I.finalize(I.raw_measure(_series(_ar(0.1, 250, 3))), 'medium')
    assert m['h_star'] is None and m['momentum'] is True
    assert m['h_momentum'] is not None and 0.0 < m['momentum_confidence'] < 1.0


def test_b1_a_significant_horizon_keeps_full_confidence_and_drives_the_momentum():
    m = I.finalize(I.raw_measure(_series(_ar(0.4, 500, 1))), 'slow')
    assert m['h_momentum'] == m['h_star'] == 1 and m['momentum_confidence'] == 1.0


def test_a_short_history_is_not_measured():
    m = I.finalize(I.raw_measure(_series(_ar(0.4, 80, 1))), 'medium')
    assert m['source'] == 'declared' and m['h_star'] is None and 'historique insuffisant' in m['reason']


def test_a_manual_pin_overrides_the_measure():
    m = I.finalize(I.raw_measure(_series(_ar(0.4, 500, 1))), 'medium', pin='slow')
    assert (m['layer_measured'], m['layer_base'], m['source'], m['pin']) == ('fast', 'slow', 'pin', 'slow')


def test_the_long_history_informs_but_never_outweighs_the_2025_2026_base():
    base = {1: {'rho': 0.0, 'n_eff': 400.0}}
    long_ = {1: {'rho': 0.5, 'n_eff': 2000.0}}
    b = I.blend(base, long_, prior=None, k=0.0)
    assert b[1]['rho'] == pytest.approx(0.25) and b[1]['n'] == 800.0         # poids de l'historique long plafonné


def test_the_sector_prior_pulls_a_short_history_toward_its_sector():
    base = {5: {'rho': 0.0, 'n_eff': 4.0}}
    assert I.blend(base, None, {5: 0.6})[5]['rho'] == pytest.approx(0.4)      # (4·0 + 8·0,6) / 12


def test_sector_priors_are_the_median_profile_of_the_sector():
    raws = {'A': {'profile': {1: {'rho': 0.1}}}, 'B': {'profile': {1: {'rho': 0.3}}}, 'C': {'profile': {1: {'rho': 0.5}}},
            'D': {'profile': {1: {'rho': 0.9}}}}
    priors = I.sector_priors(raws, {'A': 'energy', 'B': 'energy', 'C': 'energy', 'D': 'tech'})
    assert priors == {'energy': {1: 0.3}, 'tech': {1: 0.9}}


def test_closes_skip_partial_sessions_prefer_the_adjusted_close_and_refuse_non_positive_prices():
    ts = lambda d: datetime(2026, 10, d, tzinfo=timezone.utc)
    rows = [{'ts': ts(5), 'value': {'close': 10.0, 'adj_close': 9.5}},
            {'ts': ts(6), 'value': {'close': 11.0, 'adj_close': None}},
            {'ts': ts(7), 'value': {'close': -1.0, 'adj_close': -1.0}},
            {'ts': ts(8), 'value': {'close': 12.0, 'adj_close': 12.0, 'partial': True}}]
    assert I.closes_from_rows(rows) == [(date(2026, 10, 5), 9.5), (date(2026, 10, 6), 11.0)]


def test_the_robust_sigma_ignores_a_few_extreme_sessions():
    calm = [0.01, -0.01] * 50
    assert I.robust_sigma(calm + [0.5, -0.6]) == pytest.approx(I.robust_sigma(calm), rel=0.05)
    assert I.robust_sigma([0.01] * 5) is None


# ── Inertie : accélérations ───────────────────────────────────────────────────────────────────────────────────────────────

def test_the_acceleration_causes_and_their_thresholds():
    assert I.vol_cause(1.4) is None and I.vol_cause(1.6)['steps'] == 1 and I.vol_cause(2.6)['steps'] == 2
    assert I.fz_cause(-1.3, None, 'energy')['steps'] == 1 and I.fz_cause(0.4, 1.1, 'semi')['cause'] == 'facteur_z'
    assert I.fz_cause(0.4, 0.2, 'semi') is None
    assert I.press_cause(9, 3.0)['cause'] == 'presse' and I.press_cause(8, 3.0) is None and I.press_cause(2, 0.5) is None
    assert I.omega_cause([1, 0.62, 0.8, 'fast'])['cause'] == 'omega' and I.omega_cause([1, 0.3, 0.8, 'fast']) is None


def test_a_cause_that_stops_stays_one_half_life_then_expires_and_a_lasting_one_becomes_durable():
    t0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
    vol = {'cause': 'volatilite', 'steps': 2, 'detail': 'x'}
    state, eff = I.update_state({}, [vol], t0, half_life=5.0)
    assert eff[0]['status'] == 'active' and not eff[0]['durable']
    state, eff = I.update_state(state, [], t0 + timedelta(days=4), half_life=5.0)
    assert eff[0]['status'] == 'residual' and eff[0]['steps'] == 2
    _, eff = I.update_state(state, [], t0 + timedelta(days=7), half_life=5.0)
    assert eff == []
    state, _ = I.update_state({}, [vol], t0, half_life=5.0)
    state, eff = I.update_state(state, [vol], t0 + timedelta(days=16), half_life=5.0)
    assert eff[0]['durable'] and eff[0]['since'] == t0.isoformat()


def test_the_strongest_cause_sets_the_shift_capped_at_two_layers():
    out = I.effective_layer('slow', [{'steps': 1}, {'steps': 2, 'durable': True}, {'steps': 1}])
    assert out == {'layer': 'fast', 'steps': 2, 'accelerated': True, 'durable': True}
    assert I.effective_layer('medium', [])['layer'] == 'medium' and I.shift('fast', 2) == 'fast'


def test_the_half_life_follows_the_own_horizon_in_calendar_days():
    assert I.half_life_days({'h_star': 10, 'layer_base': 'medium'}) == pytest.approx(14.0)
    assert I.half_life_days({'h_star': None, 'layer_base': 'slow'}, crypto=True) == 30.0


# ── Organisation : couplage, ajustement, cohérence ────────────────────────────────────────────────────────────────────────

def _factors(seed=1, n=400):
    rnd = random.Random(seed)
    days = [date(2025, 1, 2) + timedelta(days=i) for i in range(n)]
    sysv = [rnd.gauss(0, 0.01) for _ in days]
    f = {'sys': {d: sysv[i] for i, d in enumerate(days)},
         'vix': {d: -3 * sysv[i] + rnd.gauss(0, 0.03) for i, d in enumerate(days)},
         'hyg': {d: rnd.gauss(0, 0.003) for d in days}, 'lqd': {d: rnd.gauss(0, 0.003) for d in days},
         'tnx': {d: rnd.gauss(0, 0.05) for d in days}, 'dxy': {d: rnd.gauss(0, 0.004) for d in days}}
    sec_res = [rnd.gauss(0, 0.008) for _ in days]
    sector = {d: 0.8 * sysv[i] + sec_res[i] for i, d in enumerate(days)}
    return rnd, days, sysv, sec_res, f, sector


def test_the_coupling_finds_the_level_that_drives_the_asset():
    rnd, days, sysv, sec_res, f, sector = _factors()
    cases = {
        'systeme': {d: 1.2 * sysv[i] + rnd.gauss(0, 0.004) for i, d in enumerate(days)},
        'divisionnalisee': {d: 0.3 * sysv[i] + 1.5 * sec_res[i] + rnd.gauss(0, 0.004) for i, d in enumerate(days)},
        'professionnelle': {d: 3 * (f['hyg'][d] - f['lqd'][d]) + rnd.gauss(0, 0.004) for d in days},
        'simple': {d: rnd.gauss(0, 0.01) for d in days},
    }
    for expected, asset in cases.items():
        c = O.coupling(asset, f, sector)
        assert O.dominant(c['shares'])[0] == expected, (expected, c)
        assert sum(v for v in c['shares'].values() if v is not None) == pytest.approx(1.0, abs=1e-3)


def test_the_dimson_lag_credits_the_system_for_a_market_that_closes_later():
    rnd, days, sysv, _, f, _ = _factors(seed=3)
    late = {d: (sysv[i - 1] if i else 0.0) + rnd.gauss(0, 0.004) for i, d in enumerate(days)}
    assert O.coupling(late, f, None)['shares']['systeme'] > 0.7


def test_coupling_needs_enough_common_sessions_and_every_factor():
    _, days, sysv, _, f, _ = _factors(n=50)
    asset = {d: sysv[i] for i, d in enumerate(days)}
    assert O.coupling(asset, f) is None
    _, days, sysv, _, f, _ = _factors()
    assert O.coupling({d: sysv[i] for i, d in enumerate(days)}, dict(f, vix={})) is None


def test_a_fall_of_the_fit_marks_a_decoupling():
    assert O.fit_index({'r2': 0.6}, {'r2': 0.3})['decoupled'] is True
    assert O.fit_index({'r2': 0.15}, {'r2': 0.0})['decoupled'] is False        # ajustement de base trop faible
    assert O.fit_index(None, {'r2': 0.3}) == {'r2_base': None, 'r2_recent': 0.3, 'delta': None, 'decoupled': False}


def test_coherence_measures_the_agreement_of_the_families():
    agree = [{'key': 'technical', 'value': 0.5, 'weight': 0.5}, {'key': 'real_rates', 'value': 0.4, 'weight': 0.35},
             {'key': 'game_theory', 'value': 0.6, 'weight': 0.35}]
    split = [{'key': 'technical', 'value': 0.5, 'weight': 0.5}, {'key': 'geo_exposure', 'value': -0.5, 'weight': 0.2}]
    assert O.coherence(agree)['value'] == 1.0
    assert O.coherence(split, {'simple': 0.5, 'pouvoir': 0.5})['value'] == 0.0
    assert O.coherence(split[:1]) is None
    assert O.coherence(agree)['families'] == {'simple': 0.5, 'professionnelle': 0.4, 'adhocratie': 0.6}


def test_every_contribution_of_the_v2_engine_belongs_to_a_family():
    keys = {k for layer in engine_v2.CONTRIBUTION_WEIGHTS.values() for k in layer}
    assert keys == set(O.CONTRIBUTION_FAMILY) and set(O.CONTRIBUTION_FAMILY.values()) <= set(O.FAMILIES)


def test_the_a_priori_exposures_come_from_the_hand_written_tables():
    brent = O.a_priori_exposure('BRENT', {'class': 'commodity_future'}, has_fz_sector=True)
    assert brent['adhocratie'] == 1.0 and brent['missionnaire'] == 0.2
    assert O.a_priori_exposure('BTC', {'class': 'crypto'}, False)['missionnaire'] == 1.0
    assert O.a_priori_exposure('CAT', {'class': 'stock', 'country_expo': ['CN']}, False)['pouvoir'] >= 0.5


def test_the_structural_rhythm_of_the_dominant_level():
    assert O.structural_rhythm('simple', 3, 10) == 3 and O.structural_rhythm('systeme', 3, 10) == 10
    assert O.structural_rhythm('divisionnalisee', 3, 10) == 63


# ── Organisation : sens des flux ──────────────────────────────────────────────────────────────────────────────────────────

def test_weekly_closes_keep_the_last_session_of_each_week_dated_friday():
    closes = [(date(2026, 10, 5), 1.0), (date(2026, 10, 8), 2.0), (date(2026, 10, 12), 3.0)]
    assert O.weekly_closes(closes) == {date(2026, 10, 9): 2.0, date(2026, 10, 16): 3.0}


def test_the_flow_turns_ascending_when_the_groups_start_to_lead_the_system():
    rnd = random.Random(2)
    weeks = [date(2000, 1, 7) + timedelta(weeks=i) for i in range(600)]
    s = [rnd.gauss(0, 0.02) for _ in weeks]
    g = {f'G{k}': [0.5 * s[i] + 0.4 * (s[i - 1] if i else 0) + rnd.gauss(0, 0.015) if i < 450 else rnd.gauss(0, 0.02)
                   for i in range(len(weeks))] for k in range(8)}
    for i in range(450, len(weeks)):
        s[i] = 1.5 * sum(g[k][i - 1] for k in g) / len(g) + rnd.gauss(0, 0.01)
    series = O.flow_series({w: s[i] for i, w in enumerate(weeks)}, {k: {w: v[i] for i, w in enumerate(weeks)} for k, v in g.items()})
    assert series[0]['asym'] < 0 and series[-1]['asym'] > 0
    regime = O.flow_regime(series)
    assert regime['regime'] == 'ascendant' and regime['h1']['share_descending'] > 0.7
    assert regime['episodes'] and regime['episodes'][-1]['end'] == series[-1]['week']


def test_a_flow_series_too_short_is_undetermined():
    assert O.flow_regime([{'week': '2026-01-02', 'asym': 0.1, 'common': 0.2}] * 10)['regime'] == 'indetermine'
    assert O.flow_series({date(2026, 1, 2): 0.01}, {}) == []
