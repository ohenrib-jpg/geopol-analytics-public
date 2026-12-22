"""
Hygiene des entrees du Trade-Bot (arbitrage du 2026-10-01) : une donnee absente
est ecartee (plus de 50 fictif), les lectures Quant-Lab faussees sont corrigees,
les mots-cles sont compares mot a mot, et une decision n'est demandee que sur
un changement significatif propre a l'actif, 4 fois par jour au plus.
"""

import pytest

from Flask.modules.tradebot import signal_aggregator as sa
from Flask.modules.tradebot.config import (
    ASSET_ALIASES, MAX_DECISIONS_PER_ASSET_PER_DAY, TENSION_WEIGHTS, TRIGGER_CONFIG,
    resolve_asset_id,
)
from Flask.modules.tradebot.utils import keyword_matcher


# ── Mots-cles mot a mot ─────────────────────────────────────────────────

def test_keyword_matcher_whole_words_only():
    oil = keyword_matcher(['oil'])
    assert oil('Brent oil jumps') and not oil('political turmoil in the region')
    ia = keyword_matcher(['ia', 'gpu'])
    assert not ia('sanctions against Russia') and ia("l'IA consomme des GPU")


def test_keyword_matcher_keeps_case_for_sigils():
    sol = keyword_matcher(['solana', 'SOL'])
    assert sol('SOL gagne 8 %') and sol('Solana rebondit')
    assert not sol('le sol est gelé')


def test_keyword_matcher_handles_punctuation_and_accents():
    m = keyword_matcher(["l'or", 'S&P 500', 'maïs'])
    assert m("La hausse de l'or se confirme") and not m("l'ordre du jour")
    assert m('le S&P 500 recule') and m('récolte de maïs') and not m('mais aussi')


# ── Donnees absentes ────────────────────────────────────────────────────

def test_missing_components_are_excluded_not_neutral():
    agg = sa.SignalAggregator()
    comps = {k: None for k in TENSION_WEIGHTS}
    assert agg._weighted_tension(comps) == (None, 0.0)

    comps['regime_stress'] = 80.0
    comps['geopolitical'] = 60.0
    tension, coverage = agg._weighted_tension(comps)
    w_r, w_g = TENSION_WEIGHTS['regime_stress'], TENSION_WEIGHTS['geopolitical']
    assert tension == pytest.approx((80 * w_r + 60 * w_g) / (w_r + w_g))
    assert coverage == pytest.approx((w_r + w_g) / sum(TENSION_WEIGHTS.values()))


def test_scorers_return_none_without_data():
    agg = sa.SignalAggregator()
    cfg = {'class': 'equity_index', 'tickers': ['^GSPC']}
    assert agg._score_price_momentum('SP500', cfg, {}) is None
    assert agg._score_technical(None, 'SP500') is None
    assert agg._score_regime({'regime_label': 'unknown'}, cfg) is None
    assert agg._score_fng({'fng_value': None}, {}, cfg) is None
    assert agg._score_media({}, {}, cfg) is None
    assert agg._score_geopolitical({}, {}, 'SP500', cfg) is None


def _shared(**over):
    base = {k: {} for k in ('carry', 'cascade', 'bonds', 'bond_equity_div', 'correlations',
                            'breadth', 'refuge_flow')}
    base.update(over)
    return base


def test_bond_equity_divergence_no_longer_saturates():
    agg = sa.SignalAggregator()
    shared = _shared(bond_equity_div={'score': 40.0, 'level': 'MODERE'})
    assert agg._score_quant_lab(shared, {'class': 'equity_index'}) == 40.0


@pytest.mark.parametrize('icr_index,expected', [
    (100, 20.0), (103, 35.0), (107, 60.0), (112, 85.0), (130, 100.0), (90, 10.0), (105, 47.5),
])
def test_real_cost_index_is_read_and_mapped_on_module_levels(icr_index, expected):
    agg = sa.SignalAggregator()
    shared = _shared(real_cost={'icr_index': icr_index, 'level': 'TENSION'})
    assert agg._score_quant_lab(shared, {'class': 'equity_index'}) == pytest.approx(expected)


def test_politico_meter_is_read_per_exposure_country():
    agg = sa.SignalAggregator()
    shared = {'politico_net': {'countries': {'FR': -20.0, 'US': 10.0}}}
    cfg_fr = {'country_expo': ['FR']}
    assert agg._geo_societal_stress(shared, 'CAC40', cfg_fr) == pytest.approx(56.0)
    assert agg._geo_societal_stress(shared, 'NIKKEI', {'country_expo': ['JP']}) is None


# ── Identifiants canoniques ─────────────────────────────────────────────

def test_aliases_resolve_to_one_identifier():
    for alias, canonical in (('BZ=F', 'BRENT'), ('CL=F', 'WTI'), ('GC=F', 'GOLD'),
                             ('^IXIC', 'NASDAQ'), ('EURJPY=X', 'EUR_JPY'), ('OIL_BRENT', 'BRENT')):
        assert ASSET_ALIASES[alias] == canonical
        assert resolve_asset_id(alias) == canonical
    assert resolve_asset_id('AMAT') == 'AMAT'


# ── Declenchement et cadence ────────────────────────────────────────────

def _warm_stats(mean=50.0, sigma=2.0):
    """Statistiques apres echauffement, ecart-type corrige ≈ sigma."""
    stats = None
    for i in range(400):
        stats = sa._ewma_update(stats, mean + (sigma if i % 2 else -sigma))
    return stats


def test_ewma_sigma_tracks_dispersion_with_floor():
    assert sa._ewma_sigma(_warm_stats(sigma=4.0)) == pytest.approx(4.0, rel=0.15)
    assert sa._ewma_sigma(_warm_stats(sigma=0.1)) == TRIGGER_CONFIG['sigma_floor']


def test_no_trigger_during_warmup_except_critical():
    cold = {'mean': 50.0, 'var': 0.0, 'n': 3}
    r = sa.evaluate_trigger(60.0, 1.0, 70.0, cold, None, 0)
    assert not r['triggered'] and r['blocked_by'] == 'warmup'
    r = sa.evaluate_trigger(75.0, 1.0, 70.0, cold, None, 0)
    assert r['triggered'] and r['trigger_reason'] == 'critical_threshold'


def test_trigger_on_significant_change_only():
    stats = _warm_stats(mean=50.0, sigma=2.0)
    assert not sa.evaluate_trigger(51.0, 1.0, 70.0, stats, None, 0)['triggered']
    r = sa.evaluate_trigger(56.0, 1.0, 70.0, stats, None, 0)
    assert r['triggered'] and r['trigger_reason'] == 'significant_change' and r['z'] >= 2


def test_no_repeat_without_change_since_last_decision():
    stats = _warm_stats(mean=50.0, sigma=2.0)
    r = sa.evaluate_trigger(56.0, 1.0, 70.0, stats, {'tension': 55.5}, 1)
    assert not r['triggered'] and r['blocked_by'] == 'no_change_since_last_decision'
    assert sa.evaluate_trigger(56.0, 1.0, 70.0, stats, {'tension': 52.0}, 1)['triggered']


def test_daily_cap_and_coverage():
    stats = _warm_stats(mean=50.0, sigma=2.0)
    r = sa.evaluate_trigger(58.0, 1.0, 70.0, stats, None, MAX_DECISIONS_PER_ASSET_PER_DAY)
    assert not r['triggered'] and r['blocked_by'] == 'daily_cap'
    r = sa.evaluate_trigger(58.0, 0.2, 70.0, stats, None, 0)
    assert not r['triggered'] and r['blocked_by'] == 'low_coverage'


class _Pipe:
    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def __getattr__(self, name):
        return lambda *a, **k: self.ops.append((name, a))

    def execute(self):
        for name, args in self.ops:
            getattr(self.rc, name)(*args)


class FakeRedis:
    def __init__(self):
        self.kv, self.h = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def mget(self, keys):
        return [self.kv.get(k) for k in keys]

    def setex(self, k, ttl, v):
        self.kv[k] = v

    def expire(self, k, ttl):
        pass

    def hgetall(self, k):
        return dict(self.h.get(k, {}))

    def hset(self, k, f, v):
        self.h.setdefault(k, {})[f] = v

    def hincrby(self, k, f, n):
        self.h.setdefault(k, {})[f] = int(self.h.get(k, {}).get(f, 0)) + n

    def lrange(self, *a):
        return []

    def pipeline(self):
        return _Pipe(self)


@pytest.fixture
def scan_env(monkeypatch):
    assets = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast',
                       'tickers': ['GC=F']}}
    monkeypatch.setattr(sa, 'get_tracked_assets', lambda: assets)
    monkeypatch.setattr(sa.SignalAggregator, '_batch_rss_sentiment', lambda self, t, rc=None: {})
    from Flask.modules.tradebot import cache_contract
    monkeypatch.setattr(cache_contract, 'batch_read_contracted', lambda rc, keys: {})
    return FakeRedis()


def test_display_scans_do_not_overwrite_state(scan_env):
    rc = scan_env
    rc.kv['tradebot:tension_last:GOLD'] = '10.0'
    agg = sa.SignalAggregator()
    agg._compute_components = lambda *a: {'regime_stress': 40.0}
    res = agg.scan(rc)                       # tableau de bord : lecture seule
    assert res['assets']['GOLD']['delta'] == pytest.approx(res['assets']['GOLD']['tension'] - 10.0)
    assert rc.kv['tradebot:tension_last:GOLD'] == '10.0'
    assert 'tradebot:tension_stats:GOLD' not in rc.kv

    agg.scan(rc, persist=True)               # scan periodique
    assert rc.kv['tradebot:tension_last:GOLD'] != '10.0'
    assert 'tradebot:tension_stats:GOLD' in rc.kv


def test_record_dispatch_feeds_the_cadence(scan_env):
    rc = scan_env
    sa.record_dispatch(rc, 'GOLD', 61.0)
    sa.record_dispatch(rc, 'GOLD', 63.0)
    assert sa.SignalAggregator._read_hash_int(rc, sa._today_key()) == {'GOLD': 2}
    assert sa.SignalAggregator._read_hash_json(rc, sa._LAST_DECIDED_KEY)['GOLD']['tension'] == 63.0


def test_periodic_scan_returns_raw_observation_for_the_archive(scan_env):
    """Archive du moteur v2 : valeurs brutes, sans signe suppose, au seul scan periodique."""
    import json
    rc = scan_env
    rc.kv['game_theory:taiwan:latest'] = json.dumps(
        {'escalation_belief': 0.2, 'escalation_plausibility': 0.4, 'ds_ignorance': 0.1})
    rc.kv['oracle:latest'] = json.dumps({'ds_bel_tension': 0.3, 'ds_bel_stable': 0.5})
    agg = sa.SignalAggregator()
    agg._compute_components = lambda *a: {'regime_stress': 40.0, 'geopolitical': 22.0}

    assert agg.scan(rc)['v2_observation'] is None          # tableau de bord : rien a archiver

    obs = agg.scan(rc, persist=True)['v2_observation']
    taiwan = obs['readings']['scenarios']['taiwan']
    assert (taiwan['belief'], taiwan['plausibility']) == (0.2, 0.4)
    assert taiwan['p'] == pytest.approx(0.3)
    assert (obs['readings']['oracle_bel_tension'], obs['readings']['oracle_bel_stable']) == (0.3, 0.5)
    gold = obs['assets']['GOLD']
    assert gold['geo'] == 22.0 and gold['tension'] is not None
    assert set(gold) >= {'price', 'change_pct', 'ta_trend', 'news_total', 'news_sentiment'}
    assert not any(k in json.dumps(obs) for k in ('"value"', 'contributions', 'conviction'))
    json.dumps(obs)
