"""
Profils de capacité et détecteur de vague (décisions de l'auteur du 11/11/2026, addendum 105).

Ces tests échouent sur l'ancien code : modules absents, carnets sans profil (plafonds fixes de 12 et 50 %), analyse
technique sans SMA20. Séries, carnets et Redis sont des doublures : ils prouvent la logique, pas la vague réelle ni l'état
des carnets du serveur (commandes de contrôle dans la PR).
"""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.archive import technical
from Flask.modules.tradebot import market_wave as mw
from Flask.modules.tradebot import profiles, wave_study
from Flask.modules.tradebot.risk_manager import RiskManager, layer_caps
from Flask.modules.tradebot.risk_v2 import RiskManagerV2

OFFENSIVE_UP = {'profile': 'offensif', 'wave': 'haussiere', 'status': 'regle'}


def _ta(price=110.0, sma20=100.0, support=-4.0, resistance=8.0):
    return {'price': price, 'sma20': sma20, 'support_resistance': {
        'nearest_support': {'price': price * (1 + support / 100), 'distance_pct': support},
        'nearest_resistance': {'price': price * (1 + resistance / 100), 'distance_pct': resistance}}}


class FakePM:
    def __init__(self, n=0, value=3000.0):
        self.positions = [{'asset_id': f'A{i}', 'layer': ('fast', 'medium', 'slow')[i % 3], 'position_value': value}
                          for i in range(n)]

    def get_state(self):
        return {'cash': 100_000.0, 'total_value': 100_000.0, 'drawdown_pct': 0.0, 'circuit_breaker': False}

    def get_open_positions(self):
        return list(self.positions)


class FakeRedis:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def setex(self, key, ttl, value):
        self.data[key] = value


# ── Profils ──────────────────────────────────────────────────────────────────

def test_without_a_setting_the_books_stay_in_equilibrium_and_say_so():
    assert profiles.read(FakeRedis()) == {'profile': 'equilibre', 'wave': None, 'set_at': None, 'set_by': None,
                                          'status': 'non_regle'}
    assert profiles.read(FakeRedis({profiles.KEY: '{"profile": "offensif"}'}))['status'] == 'illisible'
    with pytest.raises(ValueError):
        profiles.write(FakeRedis(), 'offensif', None, 'admin')                  # offensif sans vague : refusé


def test_the_offensive_capacity_serves_only_exploitable_bets_in_the_wave():
    up = profiles.limits(OFFENSIVE_UP, 'BUY', lambda: _ta())
    assert (up['max_positions'], up['max_invested_pct'], up['profile']) == (16, 0.75, 'offensif')
    against = profiles.limits(OFFENSIVE_UP, 'SELL', lambda: _ta())
    assert (against['max_positions'], against['max_invested_pct']) == (12, 0.50)
    below_sma = profiles.limits(OFFENSIVE_UP, 'BUY', lambda: _ta(price=95.0))
    assert below_sma['profile'] == 'equilibre' and 'SMA20' in below_sma['why']
    poor_ratio = profiles.limits(OFFENSIVE_UP, 'BUY', lambda: _ta(support=-6.0, resistance=4.0))
    assert poor_ratio['profile'] == 'equilibre' and 'ratio' in poor_ratio['why']
    no_level = _ta()
    no_level['support_resistance'] = {'nearest_support': None, 'nearest_resistance': None}
    assert profiles.limits(OFFENSIVE_UP, 'BUY', lambda: no_level)['profile'] == 'equilibre'       # règle 8
    assert profiles.limits(OFFENSIVE_UP, 'BUY', lambda: None)['profile'] == 'equilibre'


def test_a_breakout_in_the_direction_of_the_wave_needs_no_ratio():
    # Décision de l'auteur du 11/11/2026 : cours au-dessus de toutes les résistances détectées dans une vague haussière
    above_all = _ta()
    above_all['support_resistance']['nearest_resistance'] = None
    lim = profiles.limits(OFFENSIVE_UP, 'BUY', lambda: above_all)
    assert lim['profile'] == 'offensif' and lim['why'].startswith('cassure')
    below_all = _ta(price=90.0, sma20=100.0)
    below_all['support_resistance']['nearest_support'] = None
    down = {'profile': 'offensif', 'wave': 'baissiere'}
    assert profiles.limits(down, 'SELL', lambda: below_all)['profile'] == 'offensif'
    # La SMA20 reste exigée : une cassure sous la moyenne de 20 séances n'est pas suivie
    assert profiles.limits(OFFENSIVE_UP, 'BUY', lambda: dict(above_all, price=95.0))['profile'] == 'equilibre'


def test_a_short_in_a_falling_wave_reads_the_ratio_the_other_way():
    down = {'profile': 'offensif', 'wave': 'baissiere'}
    ok, why = profiles.exploitable('SELL', _ta(price=90.0, sma20=100.0, support=-9.0, resistance=3.0))
    assert ok and why == 'ratio S/R 3.00'
    assert profiles.limits(down, 'SELL', lambda: _ta(price=90.0, sma20=100.0, support=-9.0, resistance=3.0))[
        'max_positions'] == 16


def test_prudent_caps_every_bet():
    lim = profiles.limits({'profile': 'prudent'}, 'BUY', None)
    assert (lim['max_positions'], lim['max_invested_pct']) == (8, 0.35)


def test_both_books_apply_the_profile_alike():
    v2 = RiskManagerV2(FakePM(12), drivers={}, profile=OFFENSIVE_UP, ta_loader=lambda a: _ta())
    assert v2.can_open('GOLD', action='BUY') == (True, 'ok')                     # avant : max_positions_12
    assert v2.can_open('GOLD', action='SELL') == (False, 'max_positions_12')     # contre la vague : l'équilibre
    v1 = RiskManager(FakePM(12), drivers={}, profile=OFFENSIVE_UP, ta_loader=lambda a: _ta())
    assert v1.can_open_position('GOLD', 'fast', 'BUY') == (True, 'ok')
    assert v1.can_open_position('GOLD', 'fast', 'SELL') == (False, 'layer_limit_fast_4')
    prudent = RiskManagerV2(FakePM(8), drivers={}, profile={'profile': 'prudent'})
    assert prudent.can_open('GOLD', action='BUY') == (False, 'max_positions_8')


def test_the_invested_share_follows_the_profile():
    rm = RiskManagerV2(FakePM(1, value=48_000.0), drivers={}, profile=OFFENSIVE_UP, ta_loader=lambda a: _ta())
    up = rm.size(100.0, 'medium', 1.0, asset_id='GOLD', action='BUY')
    against = rm.size(100.0, 'medium', 1.0, asset_id='GOLD', action='SELL')
    assert up['value'] == pytest.approx(10_000.0)                               # 75 % : la place reste
    assert against['value'] == pytest.approx(2_000.0)                           # 50 % - 48 000 investis


def test_layer_caps_scale_with_the_total():
    assert layer_caps(8) == {'fast': 3, 'medium': 4, 'slow': 2}
    assert layer_caps(12) == {'fast': 4, 'medium': 6, 'slow': 3}
    assert layer_caps(16) == {'fast': 5, 'medium': 8, 'slow': 4}


def test_the_technical_summary_publishes_its_sma20():
    bars = [{'date': (date(2026, 9, 1) + timedelta(days=i)).isoformat(), 'open': 1.0, 'high': 1.0, 'low': 1.0,
             'close': float(i + 1), 'volume': 0.0} for i in range(25)]
    summary = technical.summarize('X', bars, {})
    assert summary['sma20'] == pytest.approx(sum(range(6, 26)) / 20)              # avant : absente
    assert technical.summarize('X', bars[:19], {})['sma20'] is None


# ── Détecteur de vague ───────────────────────────────────────────────────────

def _series(values, start=date(2000, 1, 3)):
    return [(start + timedelta(days=i), float(v)) for i, v in enumerate(values)]


def test_a_steady_rise_is_bullish_once_the_average_exists():
    raw = mw.raw_states(_series(range(1, 260)))
    assert all(s is None for _d, s in raw[:219]) and raw[219][1] == 'haussier'
    falling = mw.raw_states(_series(range(400, 140, -1)))
    assert falling[-1][1] == 'baissier'


def test_confirmation_takes_five_sessions_in_balance_and_three_when_offensive():
    raw = [(i, 'haussier') for i in range(10)] + [(10 + i, 'baissier') for i in range(4)] + [(14, 'haussier')]
    five = mw.declared_states(raw, mw.CONFIRM['equilibre'])
    three = mw.declared_states(raw, mw.CONFIRM['offensif'])
    assert [s for _d, s in five][3:5] == [None, 'haussier']                       # déclaré à la 5e séance
    assert five[13][1] == 'haussier'                                              # 4 séances baissières : ignorées
    assert three[12][1] == 'baissier'                                             # 3 suffisent en offensif


def test_the_wave_needs_both_indices_on_common_days():
    a = {1: 'haussier', 2: 'haussier', 3: 'baissier', 4: None}
    b = {1: 'haussier', 2: 'neutre', 3: 'baissier', 4: 'baissier', 5: 'haussier'}
    assert mw.combine(a, b) == [(1, 'haussiere'), (2, 'aucune'), (3, 'baissiere'), (4, None)]


class FakeStore:
    def __init__(self, series):
        self.series = series

    def closes(self, source, key, until=None):
        if key not in self.series:
            raise RuntimeError('table absente')
        return self.series[key]


def test_a_missing_or_short_index_is_said_not_measured():
    short = FakeStore({'^GSPC': _series(range(1, 300)), 'ACWI': _series(range(1, 100))})
    out = mw.current(short, 'equilibre')
    assert out['success'] is False and out['reason'].startswith('ACWI : 99 séance(s)')
    assert mw.current(FakeStore({}), 'offensif')['reason'].startswith('^GSPC illisible')


def test_the_published_wave_is_one_point_a_day_and_says_it_is_an_observation():
    store = FakeStore({'^GSPC': _series(range(1, 300)), 'ACWI': _series(range(1, 300))})
    reading = mw.current(store, 'equilibre')
    assert reading['wave'] == 'haussiere' and reading['observation'] and reading['confirm'] == 5
    rc = FakeRedis()
    now = datetime(2026, 11, 12, 2, 35, tzinfo=timezone.utc)
    mw.publish(rc, reading, now)
    mw.publish(rc, reading, now + timedelta(hours=1))
    history = json.loads(rc.data[mw.HISTORY_KEY])
    assert len(history) == 1 and history[0]['date'] == reading['as_of']


# ── Étude de validation ──────────────────────────────────────────────────────

def test_switches_and_whipsaws_are_counted():
    d0 = date(2010, 1, 1)
    states = (['haussiere'] * 50 + ['aucune'] * 5 + ['haussiere'] * 50 + ['baissiere'] * 100)
    days = [(d0 + timedelta(days=i), s) for i, s in enumerate(states)]
    sw = wave_study.switches(days)
    assert sw['count'] == 3 and sw['whipsaw_share'] == pytest.approx(1 / 3, abs=1e-4)


def test_state_effects_measure_the_gap_to_all_days_with_an_interval():
    d0 = date(2010, 1, 1)
    days = [(d0 + timedelta(days=i), 'haussiere' if (i // 40) % 2 == 0 else 'baissiere') for i in range(400)]
    fwd = {d: (0.02 if s == 'haussiere' else -0.02) for d, s in days}
    eff = wave_study.state_effects(days, fwd, 20, draws=200)
    assert eff['haussiere']['diff'] > 0 and eff['baissiere']['diff'] < 0
    assert eff['haussiere']['ci95'][0] <= eff['haussiere']['diff'] <= eff['haussiere']['ci95'][1]
    assert eff['aucune']['n'] == 0


def test_the_verdict_automates_only_a_side_that_passes_every_criterion():
    good = {'diff': 0.01, 'ci95': [0.002, 0.02]}
    bad = {'diff': -0.001, 'ci95': [-0.01, 0.005]}
    principal = {'effects': {idx: {'60': {'haussiere': good, 'baissiere': bad}} for idx in mw.INDICES},
                 'switches': {'per_year': 2.5, 'whipsaw_share': 0.2}}
    assert wave_study.verdict(principal)['automatable'] == ['haussiere']
    principal['switches']['per_year'] = 5
    assert wave_study.verdict(principal)['automatable'] == []


# ── Un seul contrôle : l'analyse manuelle suit le profil des carnets ─────────

def test_the_manual_llm_analysis_reads_the_books_profile():
    from Flask.modules.tradebot.config import RISK_PROFILES
    assert profiles.LLM_PROFILE == {'prudent': 'conservative', 'equilibre': 'moderate', 'offensif': 'aggressive'}
    assert set(profiles.LLM_PROFILE.values()) == set(RISK_PROFILES)


def test_a_cached_decision_is_never_served_under_another_llm_profile():
    from Flask.modules.tradebot.decision_cache import fingerprint
    scan = {'tension': 55.0, 'delta': 3.0, 'layer': 'fast', 'omega_direction': 'down'}
    # Avant : même empreinte, une analyse « offensive » recevait la décision « équilibrée » en cache
    assert fingerprint('NVDA', scan, 'aggressive') != fingerprint('NVDA', scan, 'moderate')
    assert fingerprint('NVDA', scan) == fingerprint('NVDA', scan, 'moderate')        # décisions automatiques


# ── Vague sectorielle (addendum 106) ─────────────────────────────────────────

def test_the_semiconductor_wave_is_read_on_its_fund_alone():
    rising = FakeStore({'^GSPC': _series(range(400, 100, -1)), 'ACWI': _series(range(400, 100, -1)),
                        'SOXX': _series(range(1, 300))})
    reading = mw.current(rising, 'equilibre')
    assert reading['wave'] == 'baissiere'                                         # le marché baisse
    assert reading['sectors']['semi'] == {'success': True, 'fund': 'SOXX', 'as_of': str(_series(range(1, 300))[-1][0]),
                                          'close': 299.0, 'wave': 'haussiere'}     # le secteur monte : sa propre vague
    missing = mw.current(FakeStore({'^GSPC': _series(range(1, 300)), 'ACWI': _series(range(1, 300))}), 'equilibre')
    assert missing['success'] and missing['sectors']['semi']['success'] is False   # le marché reste mesuré


def test_the_study_reads_the_sector_wave_with_the_same_criteria():
    d0 = date(2002, 1, 2)
    closes = [(d0 + timedelta(days=i), 100.0 + (i % 400 if (i // 400) % 2 == 0 else 400 - i % 400)) for i in range(2400)]
    reading = wave_study.sector_reading(closes, mw.CONFIRM['equilibre'])
    assert set(reading) == {'effects', 'switches', 'verdict'}
    assert set(reading['verdict']) == {'haussiere', 'baissiere', 'switches_ok', 'whipsaw_ok', 'automatable'}
    assert reading['switches']['count'] >= 1


def test_the_falling_wave_can_no_longer_be_declared():
    # Décision de l'auteur du 11/11/2026 (addendum 105) : l'étude de validation a montré un rebond après une baisse
    # confirmée ; avant, « Offensif, vague baissière » s'écrivait et donnait plus de capacité aux ventes
    with pytest.raises(ValueError):
        profiles.write(FakeRedis(), 'offensif', 'baissiere', 'admin')
    old = FakeRedis({profiles.KEY: '{"profile": "offensif", "wave": "baissiere", "set_at": "x", "set_by": "a"}'})
    assert profiles.read(old)['profile'] == 'equilibre' and profiles.read(old)['status'] == 'illisible'
    assert profiles.write(FakeRedis(), 'offensif', 'haussiere', 'admin')['wave'] == 'haussiere'
