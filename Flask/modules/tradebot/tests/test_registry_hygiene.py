"""Hygiène du registre du Trade-Bot (audit du 10 octobre 2026, extraction du registre de production).

Constats : la découverte puisait dans 60 tickers écrits à la main (46 déjà suivis) et s'arrêtait sans secteur en stress ;
aucun retrait n'était possible (tension jamais sous 19 pour un seuil de 10, historique de 6 jours pour 14 ou 30 exigés) ;
cinq tickers sans aucun cours (GAZP.ME, ROSN.ME, ILUKA.AX, SH000001, SH000300), au statut « error », restaient évalués ;
SHANGHAI et CSI300 n'étaient plus scannés ; aucun ticker du registre n'avait de presse.
"""

import json
from datetime import datetime, timedelta

import pytest

from Flask.modules.economic.services.ticker_registry import META_PREFIX
from Flask.modules.tradebot import config
from Flask.modules.tradebot import signal_aggregator as sa
from Flask.modules.tradebot import watchlist_manager as wm


# ── Univers évalué ──────────────────────────────────────────────────────────────────────────────────────────────────

def _entry(ticker, status='active', source='intelligence', layer='medium', sector='energy', cls='stock', name=''):
    return {'ticker': ticker, 'status': status, 'source': source, 'inertia_layer': layer, 'sector': sector,
            'asset_class': cls, 'name': name or ticker, 'country_expo': []}


def test_tickers_in_error_are_not_evaluated_but_static_assets_come_back(monkeypatch):
    monkeypatch.setattr(config, '_load_registry', lambda: [
        _entry('GAZP.ME', status='error'), _entry('ILUKA.AX', status='error'),
        _entry('SH000001', status='error', source='tradebot', cls='', sector=''),
        _entry('SH000300', status='error', source='tradebot'),
        _entry('ADM', sector='agri'),
        _entry('AAPL', source='SEC', sector='tech'),          # recherche Investo-Meter : hors Trade-Bot
    ])
    tracked = config.get_tracked_assets()
    assert set(tracked) == {'SHANGHAI', 'CSI300', 'ADM'}
    assert tracked['CSI300']['class'] == 'equity_index'


def test_csi300_has_a_price_and_the_dead_symbols_are_out_of_discovery():
    from Flask.modules.archive import prices
    from Flask.modules.economic.connectors.yfinance import YFinanceConnector
    assert config.YFINANCE_REDIS_KEYS['CSI300'] == ['yfinance_index_000300.SS', 'yfinance_any_000300.SS']
    assert '000300.SS' in YFinanceConnector.TRACKED_INDICES and '000300.SS' in prices.BY_SYMBOL
    assert config.COUNTRY_PRODUCERS['RU'] == []
    assert 'ILU.AX' in config.STRATEGIC_PRODUCERS['rare'] and 'ILUKA.AX' not in config.STRATEGIC_PRODUCERS['rare']
    assert config.resolve_asset_id('SH000001') == 'SHANGHAI'


# ── Retraits et suspensions ─────────────────────────────────────────────────────────────────────────────────────────

class _Pipe:
    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def __getattr__(self, name):
        return lambda *a, **k: self.ops.append((name, a))

    def execute(self):
        for name, args in self.ops:
            getattr(self.rc, name)(*args)


class FakeRedis:
    def __init__(self, hashes=None):
        self.h = {k: dict(v) for k, v in (hashes or {}).items()}
        self.kv, self.lists = {}, {}

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def hmget(self, key, fields):
        return [self.h.get(key, {}).get(f) for f in fields]

    def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def hset(self, key, field, value):
        self.h.setdefault(key, {})[field] = value

    def delete(self, key):
        self.h.pop(key, None)

    def expire(self, key, ttl):
        pass

    def pipeline(self):
        return _Pipe(self)

    def get(self, key):
        return self.kv.get(key)

    def setex(self, key, ttl, value):
        self.kv[key] = value

    def lpush(self, key, value):
        self.lists.setdefault(key, []).insert(0, value)

    def ltrim(self, key, a, b):
        self.lists[key] = self.lists.get(key, [])[a:b + 1]


def _scan(tensions, prices=None):
    return {'assets': {a: {'tension': t} for a, t in tensions.items()},
            'prices': prices if prices is not None else {a: 1.0 for a in tensions}}


UNIVERSE = {f'T{i:02d}': 25.0 + i for i in range(20)}


def test_a_ticker_that_stays_among_the_calmest_is_retired_after_its_layer_duration(monkeypatch):
    monkeypatch.setattr(wm, '_persist_audit', lambda *a, **k: None)
    rc = FakeRedis({META_PREFIX + 'T00': {'inertia_layer': 'fast', 'source': 'intelligence'},
                    META_PREFIX + 'T01': {'inertia_layer': 'medium', 'source': 'intelligence'},
                    META_PREFIX + 'T02': {'inertia_layer': 'fast', 'source': 'seed'}})
    scan = _scan(UNIVERSE)                        # T00..T03 forment le quintile le plus calme (tension 25 à 28)
    for _ in range(239):
        streaks = wm._update_dead_streaks(rc, scan['assets'])
    assert streaks['T00'] == 239 and streaks['T10'] == 0
    assert wm._find_dead_signals(rc, scan, streaks) == []
    streaks = wm._update_dead_streaks(rc, scan['assets'])
    dead = wm._find_dead_signals(rc, scan, streaks)
    assert [d['ticker'] for d in dead] == ['T00']           # T01 : couche moyenne (14 j) ; T02 : seed protégé
    assert 'les plus calmes' in dead[0]['reason']
    # Une seule remontée hors du quintile remet le compteur à zéro
    calm_left = dict(UNIVERSE, T00=60.0)
    assert wm._update_dead_streaks(rc, _scan(calm_left)['assets'])['T00'] == 0


def test_a_ticker_without_any_price_for_three_days_is_suspended(monkeypatch):
    monkeypatch.setattr(wm, '_persist_audit', lambda *a, **k: None)
    rc = FakeRedis()
    tensions = dict(UNIVERSE, **{'GAZP.ME': 30.0, 'GOLD': 30.0})
    prices = {a: 1.0 for a in UNIVERSE}
    t0 = datetime(2026, 10, 1, 12, 0)
    assert wm._find_price_suspensions(rc, _scan(tensions, prices), now=t0) == []
    later = wm._find_price_suspensions(rc, _scan(tensions, prices), now=t0 + timedelta(days=3))
    assert [s['ticker'] for s in later] == ['GAZP.ME']         # GOLD : actif statique, ses clés de prix sont configurées
    assert 'depuis le 2026-10-01' in later[0]['reason']
    # Chaîne de prix en panne pour tout l'univers : aucune suspension
    assert wm._find_price_suspensions(rc, _scan(tensions, {}), now=t0 + timedelta(days=4)) == []
    # Exécution : statut « error » au registre, journal
    assert wm._execute_suspension(rc, 'GAZP.ME', later[0]['reason'])
    assert rc.h[META_PREFIX + 'GAZP.ME']['status'] == 'error'
    assert json.loads(rc.lists[wm.WATCHLIST_LOG_KEY][0])['action'] == 'SUSPEND'


def test_a_price_seen_again_resets_the_absence():
    rc = FakeRedis()
    tensions = dict(UNIVERSE, X=30.0)
    t0 = datetime(2026, 10, 1)
    wm._find_price_suspensions(rc, _scan(tensions, {a: 1.0 for a in UNIVERSE}), now=t0)
    wm._find_price_suspensions(rc, _scan(tensions, dict({a: 1.0 for a in UNIVERSE}, X=2.0)), now=t0 + timedelta(days=1))
    out = wm._find_price_suspensions(rc, _scan(tensions, {a: 1.0 for a in UNIVERSE}), now=t0 + timedelta(days=3))
    assert out == []                                            # absent depuis 2 jours seulement


def test_discovery_no_longer_waits_for_a_stressed_sector(monkeypatch):
    from Flask.modules.tradebot import ticker_discovery
    monkeypatch.setattr(config, 'get_tracked_assets', lambda: {a: {'sector': 'energy'} for a in UNIVERSE})
    monkeypatch.setattr(ticker_discovery, 'discover_candidates', lambda rc, scan: [
        {'ticker': 'ILU.AX', 'name': 'ILU.AX', 'layer': 'medium', 'reason': 'HHI terres rares', 'priority_score': 5}])
    rc = FakeRedis()
    rc.zscore = lambda key, member: None
    candidates = wm._find_addition_candidates(rc, _scan(UNIVERSE))      # aucune moyenne sectorielle > 40
    assert [c['ticker'] for c in candidates] == ['ILU.AX']


# ── Presse des tickers du registre ──────────────────────────────────────────────────────────────────────────────────

def test_registry_tickers_get_press_through_the_unified_engine(monkeypatch):
    seen = {}

    def query(sql, params):
        if 'AVG(sentiment_score)' in sql:                   # ton de reference de l'actualite (31/10/2026)
            return [(-0.1, 100)]
        seen['pattern'] = params[1]
        m = 'roberta_multilingual'
        return [
            ('Caterpillar shares jump on data center generator demand', 'Investors cheered...', 0.6, 'positive', m),
            ('Gold steadies as investors weigh rates', 'Bullion...', 0.1, 'neutral', m),
            ('The caterpillar season in the garden', 'butterflies', 0.0, 'neutral', m),
        ]
    monkeypatch.setattr(sa.SignalAggregator, '_query_articles', staticmethod(query))
    tracked = {'CAT': {'label': 'Caterpillar Inc.'}, 'GOLD': {'label': 'Or'}}
    out = sa.SignalAggregator()._batch_rss_sentiment(tracked)
    assert out['CAT']['total'] == 1 and out['CAT']['positive'] == 1        # « caterpillar » en minuscules : pas la marque
    assert out['GOLD']['total'] == 1
    assert 'Caterpillar' in seen['pattern']


def test_a_registry_name_missing_falls_back_to_the_cached_profile():
    rc = FakeRedis()
    rc.kv['ticker:profile:ADM'] = json.dumps({'fundamentals': {'name': 'Archer-Daniels-Midland Company'}})
    texts = [t['text'] for t in sa._press_terms('ADM', 'ADM', rc)]
    assert any('Archer' in t for t in texts) and 'ADM' in texts
