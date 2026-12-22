"""
Recherche de Yahoo, seconde source de la recherche de tickers (décision de l'auteur du 28/11/2026, addendum 121).

Constat : la recherche ne lisait que le catalogue de la SEC ; ni les places étrangères ni une introduction que la SEC ne
porte pas encore (Anthropic, ANT) n'étaient trouvables, ni candidates pour le Trade-Bot.

Doublures : yfinance (module remplacé, `Search` rendant des réponses calquées sur celles de la recherche publique de
Yahoo relevées le 28/11/2026 : symboles, types et places) et Redis. Elles prouvent la logique (fusion, candidature,
échecs déclarés, plafonds), pas les réponses de Yahoo. Contrôle sur le serveur (yfinance 1.2.0) :
`.venv/bin/python3 -c "from Flask.modules.economic.services import yahoo_search as y; print(y.search('Anthropic'))"`.
"""

import json
import sys
import types
from datetime import datetime, timezone

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.economic.services import ticker_catalogue as tc

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
SEC = {str(i): {'cik_str': 1000 + i, 'ticker': t, 'title': n}
       for i, (t, n) in enumerate([('NVDA', 'NVIDIA CORP'), ('AAPL', 'Apple Inc.'), ('MSFT', 'MICROSOFT CORP')])}
ANTHROPIC = [
    {'symbol': 'ANT', 'quoteType': 'EQUITY', 'exchange': 'NMS', 'exchDisp': 'NASDAQ', 'longname': 'Anthropic, PBC',
     'shortname': 'Anthropic, PBC', 'isYahooFinance': True},
    {'symbol': 'ANUU', 'quoteType': 'ETF', 'exchange': 'BTS', 'exchDisp': 'BATS Trading',
     'longname': 'Leverage Shares 2X Long Anthropic Daily ETF', 'isYahooFinance': True},
]
LVMH = [
    {'symbol': 'MC.PA', 'quoteType': 'EQUITY', 'exchange': 'PAR', 'exchDisp': 'Paris', 'longname': 'LVMH',
     'isYahooFinance': True},
    {'symbol': 'MC.VI', 'quoteType': 'EQUITY', 'exchange': 'VIE', 'exchDisp': 'Vienna', 'longname': 'LVMH',
     'isYahooFinance': True},
    {'symbol': 'LVMH.TO', 'quoteType': 'ETF', 'exchange': 'TOR', 'exchDisp': 'Toronto', 'longname': 'LVMH ETF',
     'isYahooFinance': True},
]
NVIDIA = [{'symbol': 'NVDA', 'quoteType': 'EQUITY', 'exchange': 'NMS', 'exchDisp': 'NASDAQ', 'longname': 'NVIDIA Corp',
           'isYahooFinance': True}]
NOISE = [
    {'symbol': 'ANT261218C00100000', 'quoteType': 'OPTION', 'isYahooFinance': True},
    {'symbol': 'BTC-USD', 'quoteType': 'CRYPTOCURRENCY', 'isYahooFinance': True},
    {'symbol': 'XYZ', 'isYahooFinance': True},                                     # type absent
    {'symbol': 'PRIV', 'quoteType': 'EQUITY', 'isYahooFinance': False},
]
ANSWERS = {'anthropic': ANTHROPIC, 'ant': ANTHROPIC, 'lvmh': LVMH, 'mc.vi': LVMH, 'nvidia': NVIDIA, 'noise': NOISE}


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def incr(self, key):
        self.store[key] = int(self.store.get(key) or 0) + 1
        return self.store[key]

    def expire(self, key, ttl):
        pass


class User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


@pytest.fixture
def yahoo(monkeypatch, tmp_path):
    """yfinance remplacé (Search), Redis remplacé, catalogue SEC de trois tickers sans ANT."""
    calls = []

    class Search:
        def __init__(self, query, max_results=8, enable_fuzzy_query=True):
            calls.append(query)
            if query.lower() == 'boom':
                raise ConnectionError('Yahoo injoignable')
            self.quotes = ANSWERS.get(query.lower(), [])

    monkeypatch.setitem(sys.modules, 'yfinance', types.SimpleNamespace(__version__='1.2.0', Search=Search))
    fake = FakeRedis()
    monkeypatch.setattr('Flask.utils.redis_cache.redis_conn', lambda: fake)
    monkeypatch.setattr('Flask.utils.rate_limit.redis_conn', lambda: fake)
    monkeypatch.setattr('Flask.modules.tradebot.quota_governor.may_call', lambda provider, critical=False: True)
    path = tmp_path / 'company_tickers.json'
    path.write_text(json.dumps(SEC))
    monkeypatch.setattr(tc, 'SEC_FILE', str(path))
    monkeypatch.setattr(tc, 'META_FILE', str(tmp_path / 'meta.json'), raising=False)
    monkeypatch.setattr(tc, '_catalogue', None)
    monkeypatch.setattr(tc, '_catalogue_list', None)
    return types.SimpleNamespace(calls=calls, redis=fake)


@pytest.fixture
def client(yahoo, monkeypatch):
    from Flask.modules.economic.routes_tickers import create_tickers_blueprint
    registered = []

    def fake_register(ticker, **kw):
        registered.append((ticker, kw))
        return {'success': True, 'ticker': ticker, 'already_registered': True, 'status': 'active'}

    monkeypatch.setattr('Flask.modules.economic.services.ticker_registry.register_ticker', fake_register)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        return User(2, superadmin=True) if req.headers.get('X-Test-User') == 'admin' else None

    app.register_blueprint(create_tickers_blueprint(types.SimpleNamespace()))
    c = app.test_client()
    c.registered = registered
    c.yahoo = yahoo
    return c


# ── Service ───────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_yahoo_result_carries_its_place_and_its_candidacy(yahoo):
    from Flask.modules.economic.services import yahoo_search as ys
    found = {r['ticker']: r for r in ys.search('LVMH', now=NOW)['results']}
    assert found['MC.PA']['market'] == 'euronext' and found['MC.PA']['candidate'] is True
    # Vienne et Toronto ne sont pas au calendrier du Trade-Bot : publiés, jamais candidats
    assert found['MC.VI']['market'] is None and found['MC.VI']['candidate'] is False
    assert found['LVMH.TO']['candidate'] is False
    ant = ys.search('Anthropic', now=NOW)['results'][0]
    assert (ant['ticker'], ant['source'], ant['market'], ant['exchange_name']) == ('ANT', 'Yahoo', 'us', 'NASDAQ')


def test_derivatives_currencies_untyped_and_non_yahoo_quotes_are_left_out(yahoo):
    from Flask.modules.economic.services import yahoo_search as ys
    result = ys.search('noise', now=NOW)
    assert result['success'] is True and result['results'] == []


def test_a_query_is_answered_from_redis_the_second_time(yahoo):
    from Flask.modules.economic.services import yahoo_search as ys
    first = ys.search('Anthropic', now=NOW)
    second = ys.search('anthropic ', now=NOW)
    assert yahoo.calls == ['Anthropic']
    assert second['cached'] is True and second['results'] == first['results'] and second['as_of'] == NOW.isoformat()
    assert ys.ticker_info('ANT') == ({**first['results'][0], 'seen_at': NOW.isoformat()}, None)
    assert yahoo.calls == ['Anthropic']                       # ticker vérifié sur la réponse gardée


def test_a_failed_search_says_why_and_keeps_nothing(yahoo):
    from Flask.modules.economic.services import yahoo_search as ys
    result = ys.search('boom', now=NOW)
    assert result == {'success': False, 'reason': 'ConnectionError: Yahoo injoignable', 'results': []}
    assert yahoo.redis.store == {}
    assert ys.ticker_info('boom') == (None, 'ConnectionError: Yahoo injoignable')


def test_without_yf_search_the_failure_is_explicit(yahoo, monkeypatch):
    from Flask.modules.economic.services import yahoo_search as ys
    monkeypatch.setitem(sys.modules, 'yfinance', types.SimpleNamespace(__version__='0.2.40'))
    result = ys.search('Anthropic', now=NOW)
    assert result['success'] is False and result['reason'] == 'RuntimeError: yf.Search absent de yfinance 0.2.40'


def test_the_daily_budget_of_the_search_is_its_own(yahoo, monkeypatch):
    from Flask.modules.economic.services import yahoo_search as ys
    asked = []
    monkeypatch.setattr('Flask.modules.tradebot.quota_governor.may_call',
                        lambda provider, critical=False: asked.append(provider) or False)
    result = ys.search('Anthropic', now=NOW)
    assert result['success'] is False and 'quota' in result['reason']
    assert asked == ['yahoo_search'] and yahoo.calls == []


# ── Recherche ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_listing_missing_from_the_sec_catalogue_is_found_through_yahoo(client):
    data = client.get('/economic/api/tickers/search?q=anthropic').get_json()
    assert [(r['ticker'], r['source']) for r in data['results']] == [('ANT', 'Yahoo'), ('ANUU', 'Yahoo')]
    assert data['yahoo']['success'] is True


def test_an_exact_sec_ticker_does_not_ask_yahoo(client):
    data = client.get('/economic/api/tickers/search?q=NVDA').get_json()
    assert [r['ticker'] for r in data['results']] == ['NVDA'] and data['yahoo'] is None
    assert client.yahoo.calls == []


def test_a_ticker_known_to_both_keeps_its_sec_record(client):
    data = client.get('/economic/api/tickers/search?q=nvidia').get_json()
    assert [(r['ticker'], r['source']) for r in data['results']] == [('NVDA', 'SEC')]


def test_a_visitor_over_the_hourly_cap_gets_the_sec_results_and_the_reason(client, monkeypatch):
    monkeypatch.setattr('Flask.modules.economic.routes_tickers.YAHOO_SEARCH_PER_HOUR', 1, raising=False)
    client.get('/economic/api/tickers/search?q=lvmh')
    data = client.get('/economic/api/tickers/search?q=nvidia').get_json()
    assert [r['source'] for r in data['results']] == ['SEC']
    assert data['yahoo'] == {'success': False, 'reason': 'trop de recherches, réessayez plus tard'}


# ── Inscription ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_yahoo_listing_on_a_known_place_becomes_a_search_candidate(client):
    client.get('/economic/api/tickers/search?q=anthropic')
    data = client.post('/economic/api/tickers/register', json={'ticker': 'ANT'}).get_json()
    assert client.registered == [('ANT', {'name': 'Anthropic, PBC', 'source': 'investo_search',
                                          'catalogue': 'Yahoo'})]
    assert data['catalogue'] == 'Yahoo' and 'not_candidate' not in data


def test_a_yahoo_listing_off_the_bot_calendar_is_not_a_candidate_and_says_why(client):
    data = client.post('/economic/api/tickers/register', json={'ticker': 'MC.VI'}).get_json()
    assert client.registered[0][1]['source'] == 'visitor'
    assert data['not_candidate'] == 'place de cotation hors du calendrier du Trade-Bot (Vienna)'


def test_a_registration_that_cannot_be_checked_is_refused_rather_than_downgraded(client):
    resp = client.post('/economic/api/tickers/register', json={'ticker': 'BOOM'})
    assert resp.status_code == 503 and resp.get_json()['code'] == 'CATALOGUE_UNAVAILABLE'
    assert client.registered == []
    # Le super-administrateur garde l'inscription directe ('manual'), comme pour tout ticker inconnu
    assert client.post('/economic/api/tickers/register', json={'ticker': 'BOOM'},
                       headers={'X-Test-User': 'admin'}).status_code == 200
    assert client.registered[0][1]['source'] == 'manual'


def test_the_registry_notes_where_the_search_found_the_ticker(monkeypatch):
    from Flask.modules.economic.services import ticker_registry as reg

    class Registry:
        def __init__(self):
            self.z, self.h = {}, {}

        def zscore(self, key, member):
            return self.z.get(member)

        def zcard(self, key):
            return len(self.z)

        def zadd(self, key, mapping, **kw):
            self.z.update(mapping)

        def hset(self, key, field=None, value=None, mapping=None):
            self.h.setdefault(key, {}).update(mapping or {field: value})

    fake = Registry()
    monkeypatch.setattr(reg, '_redis', lambda: fake)
    assert reg.register_ticker('ANT', name='Anthropic, PBC', catalogue='Yahoo')['success'] is True
    meta = fake.h[reg.META_PREFIX + 'ANT']
    assert meta['catalogue'] == 'Yahoo' and meta['source'] == 'investo_search' and meta['quarantine_until']
