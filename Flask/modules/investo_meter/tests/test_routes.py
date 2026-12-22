"""
Tests des routes Investo-meter et du registre de tickers : validation des
entrees, controles d'acces (401/403), quotas (429).
"""

import types

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.investo_meter.routes import create_investo_meter_blueprint
from Flask.modules.economic.routes_tickers import create_tickers_blueprint


class User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class FakeCounterRedis:
    def __init__(self):
        self.counts = {}

    def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def expire(self, key, ttl):
        pass

    def ttl(self, key):
        return 3600


class FakeService:
    def __init__(self):
        self.calls = []
        self._redis = None

    def _redis_read(self, key):
        return None

    def get_asset_detail(self, ticker):
        self.calls.append(('asset', ticker))
        return {'ticker': ticker}

    def get_supply_chain_graph(self, ticker):
        return {'success': True, 'ticker': ticker}

    def generate_investment_report(self, **kw):
        self.calls.append(('report', kw))
        return {'success': True, 'report': {'id': 'r1'}}


@pytest.fixture
def client(monkeypatch):
    counter = FakeCounterRedis()
    monkeypatch.setattr('Flask.utils.rate_limit.redis_conn', lambda: counter)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        if role == 'user':
            return User(1)
        if role == 'admin':
            return User(2, superadmin=True)
        return None

    svc = FakeService()
    app.register_blueprint(create_investo_meter_blueprint(types.SimpleNamespace(), svc))
    app.register_blueprint(create_tickers_blueprint(types.SimpleNamespace()))
    c = app.test_client()
    c.service = svc
    return c


def test_invalid_ticker_is_404_without_compute(client):
    resp = client.get('/investo-meter/api/asset/%3Cscript%3E')
    assert resp.status_code == 404
    assert client.service.calls == []


def test_asset_ticker_is_normalised(client):
    assert client.get('/investo-meter/api/asset/aapl').status_code == 200
    assert client.service.calls == [('asset', 'AAPL')]


def test_bad_limit_is_not_a_500(client):
    assert client.get('/investo-meter/api/alerts?limit=abc').status_code == 200


def test_unknown_country_and_sector_404(client):
    assert client.get('/investo-meter/api/country/XX').status_code == 404
    assert client.get('/investo-meter/api/sector/nope').status_code == 404


def test_report_requires_login_and_quota(client):
    assert client.post('/investo-meter/api/report/generate', json={}).status_code == 401
    headers = {'X-Test-User': 'user'}
    for _ in range(5):
        assert client.post('/investo-meter/api/report/generate', json={}, headers=headers).status_code == 200
    resp = client.post('/investo-meter/api/report/generate', json={}, headers=headers)
    assert resp.status_code == 429 and resp.get_json()['code'] == 'QUOTA_EXCEEDED'
    # super-admin : pas de quota
    for _ in range(6):
        assert client.post('/investo-meter/api/report/generate', json={},
                           headers={'X-Test-User': 'admin'}).status_code == 200


def test_report_id_validated(client):
    assert client.get('/investo-meter/api/reports/..%2F..%2Fetc').status_code == 404


def test_registry_admin_routes(client):
    body = {'ticker': 'AAPL'}
    assert client.delete('/economic/api/tickers/unregister', json=body).status_code == 401
    assert client.delete('/economic/api/tickers/unregister', json=body,
                         headers={'X-Test-User': 'user'}).status_code == 403
    assert client.post('/economic/api/tickers/reclassify', json=body,
                       headers={'X-Test-User': 'user'}).status_code == 403
    assert client.get('/economic/api/tickers/classify?ticker=AAPL').status_code == 401


def test_register_validation_and_rate_limit(client, monkeypatch):
    registered = []

    def fake_register(ticker, **kw):
        registered.append((ticker, kw))
        return {'success': True, 'ticker': ticker, 'already_registered': True, 'status': 'active'}

    monkeypatch.setattr('Flask.modules.economic.services.ticker_registry.register_ticker', fake_register)
    monkeypatch.setattr('Flask.modules.economic.services.ticker_catalogue.get_ticker_info',
                        lambda t: None, raising=False)
    # Inconnu aussi de la seconde source (Yahoo, addendum 121)
    monkeypatch.setattr('Flask.modules.economic.services.yahoo_search.ticker_info', lambda t: (None, None),
                        raising=False)
    assert client.post('/economic/api/tickers/register', json={'ticker': 42}).status_code == 400
    assert client.post('/economic/api/tickers/register', json={'ticker': '<b>'}).status_code == 400
    # champs de classification manuelle ignores pour un visiteur
    resp = client.post('/economic/api/tickers/register',
                       json={'ticker': 'nvda', 'sector': 'energy', 'country_expo': 'US'})
    assert resp.status_code == 200
    assert registered[-1][0] == 'NVDA' and 'sector' not in registered[-1][1]
    for _ in range(19):
        client.post('/economic/api/tickers/register', json={'ticker': 'NVDA'})
    assert client.post('/economic/api/tickers/register', json={'ticker': 'NVDA'}).status_code == 429


class FakeRegistryRedis:
    def __init__(self):
        self.z, self.h = {}, {}

    def zscore(self, key, member):
        return self.z.get(member)

    def zadd(self, key, mapping, xx=False):
        for m, sc in mapping.items():
            if not xx or m in self.z:
                self.z[m] = sc

    def zcard(self, key):
        return len(self.z)

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def hset(self, key, field=None, value=None, mapping=None):
        d = self.h.setdefault(key, {})
        if mapping:
            d.update(mapping)
        else:
            d[field] = value

    def hincrby(self, key, field, n=1):
        d = self.h.setdefault(key, {})
        d[field] = int(d.get(field) or 0) + n
        return d[field]


def test_reregistering_keeps_source_and_status(monkeypatch):
    from Flask.modules.economic.services import ticker_registry as reg
    fake = FakeRegistryRedis()
    monkeypatch.setattr(reg, '_redis', lambda: fake)
    assert reg.register_ticker('GLD', name='Gold', source='tradebot')['status'] == 'pending'
    fake.h[reg.META_PREFIX + 'GLD']['status'] = 'active'
    again = reg.register_ticker('gld', name='x', source='SEC')
    assert again['already_registered'] and again['status'] == 'active'
    assert fake.h[reg.META_PREFIX + 'GLD']['source'] == 'tradebot'


# ── Univers du Trade-Bot : une inscription de visiteur n'y entre jamais (arbitrage du 14/10/2026) ───────────────────

def test_an_unknown_ticker_registered_by_a_visitor_never_reaches_the_tradebot(client, monkeypatch):
    registered = []

    def fake_register(ticker, **kw):
        registered.append((ticker, kw))
        return {'success': True, 'ticker': ticker, 'status': 'pending'}

    monkeypatch.setattr('Flask.modules.economic.services.ticker_registry.register_ticker', fake_register)
    monkeypatch.setattr('Flask.modules.economic.services.ticker_catalogue.get_ticker_info', lambda t: None, raising=False)
    # Inconnu aussi de la seconde source (Yahoo, addendum 121)
    monkeypatch.setattr('Flask.modules.economic.services.yahoo_search.ticker_info', lambda t: (None, None),
                        raising=False)
    client.post('/economic/api/tickers/register', json={'ticker': 'ZZZQ'})
    client.post('/economic/api/tickers/register', json={'ticker': 'ZZZR'}, headers={'X-Test-User': 'user'})
    client.post('/economic/api/tickers/register', json={'ticker': 'ZZZS'}, headers={'X-Test-User': 'admin'})
    sources = {t: kw['source'] for t, kw in registered}
    assert sources == {'ZZZQ': 'visitor', 'ZZZR': 'visitor', 'ZZZS': 'manual'}

    from Flask.modules.tradebot import config
    monkeypatch.setattr(config, '_load_registry', lambda: [
        {'ticker': t, 'source': s, 'status': 'active', 'inertia_layer': 'medium', 'sector': 'tech', 'asset_class': 'stock'}
        for t, s in sources.items()])
    assert set(config.get_tracked_assets()) == {'ZZZS'}


class _FullRegistryRedis(FakeRegistryRedis):
    def zrangebyscore(self, key, lo, hi):
        return [m for m, sc in self.z.items() if sc <= hi]

    def zrange(self, key, a, b):
        return list(self.z)

    def zrem(self, key, member):
        return self.z.pop(member, None) is not None

    def delete(self, key):
        self.h.pop(key, None)

    def hgetall(self, key):
        return dict(self.h.get(key, {}))


def test_the_cleanup_never_removes_seeds_or_manual_entries(monkeypatch):
    from Flask.modules.economic.services import ticker_registry as reg
    fake = _FullRegistryRedis()
    monkeypatch.setattr(reg, '_redis', lambda: fake)
    for t, src in (('GLD', 'seed'), ('ADM', 'manual'), ('OLD', 'SEC'), ('VIS', 'visitor')):
        fake.z[t] = 0.0
        fake.h[reg.META_PREFIX + t] = {'source': src}
    assert reg.cleanup_inactive(max_age_days=30) == 2
    assert set(fake.z) == {'GLD', 'ADM'}


def test_manual_entries_without_manual_classification_are_listed_for_review(monkeypatch):
    from Flask.modules.economic.services import ticker_registry as reg
    fake = _FullRegistryRedis()
    monkeypatch.setattr(reg, '_redis', lambda: fake)
    fake.z.update({'ABC': 1.0, 'XYZ': 2.0, 'CAT': 3.0})
    fake.h[reg.META_PREFIX + 'ABC'] = {'source': 'manual', 'name': 'ABC', 'registered_at': '2026-10-01'}
    fake.h[reg.META_PREFIX + 'XYZ'] = {'source': 'manual', 'classification_source': 'manual'}
    fake.h[reg.META_PREFIX + 'CAT'] = {'source': 'intelligence'}
    assert [e['ticker'] for e in reg.manual_entries_to_review()] == ['ABC']
