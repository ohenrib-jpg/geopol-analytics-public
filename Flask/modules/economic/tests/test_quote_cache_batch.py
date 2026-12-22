"""
Cotations du dashboard : cache serveur partagé, horodatage du relevé et point d'entrée par lot
(phase 3 de PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md).

Avant : /quote/<symbole> appelait yFinance en direct à chaque requête (aucun cache) et ne disait pas quand le cours avait été
relevé ; l'onglet Marchés du dashboard déclenchait jusqu'à 9 appels par clic et par visiteur. Désormais : un cours réussi est
gardé 60 s pour tous les visiteurs, il porte `fetched_at` (UTC), un échec n'est jamais gardé, et /quotes?symbols=A,B,C en lit
jusqu'à 20 d'un coup. Doublures de yfinance : la logique est prouvée, pas les cours réels. Contrôle sur le serveur :
    curl -s 'http://127.0.0.1:5000/economic/api/markets/quotes?symbols=%5EFCHI,CL%3DF'
"""

import types
from datetime import datetime

import pytest
from flask import Flask

from Flask.modules.economic import routes_markets
from Flask.modules.economic.routes_markets import create_markets_blueprint


class FastInfo:
    def __init__(self, last, prev):
        self.last_price, self.previous_close = last, prev
        self.currency, self.exchange = 'USD', 'NYM'


@pytest.fixture
def env(monkeypatch):
    routes_markets._server_cache.clear()
    calls = []
    prices = {}

    def ticker(symbol):
        calls.append(symbol)
        last, prev = prices.get(symbol, (100.0, 99.0))
        return types.SimpleNamespace(fast_info=FastInfo(last, prev))

    import yfinance
    monkeypatch.setattr(yfinance, 'Ticker', ticker)
    app = Flask(__name__)
    app.register_blueprint(create_markets_blueprint(types.SimpleNamespace(market_service=None, akshare_connector=None)))
    yield app.test_client(), calls, prices
    routes_markets._server_cache.clear()


def test_a_successful_quote_is_cached_for_every_visitor(env):
    client, calls, _ = env
    first = client.get('/economic/api/markets/quote/CL=F').get_json()
    second = client.get('/economic/api/markets/quote/CL=F').get_json()
    assert calls == ['CL=F']                       # yFinance n'est appelé qu'une fois
    assert first['fetched_at'] == second['fetched_at']


def test_the_quote_says_when_it_was_read(env):
    client, _, _ = env
    q = client.get('/economic/api/markets/quote/GC=F').get_json()
    stamp = datetime.fromisoformat(q['fetched_at'])
    assert stamp.tzinfo is not None                # UTC explicite : pas d'ambiguïté de fuseau
    assert abs((datetime.now(stamp.tzinfo) - stamp).total_seconds()) < 30


def test_a_failure_is_never_cached(env):
    client, calls, prices = env
    prices['BAD'] = (None, None)
    assert client.get('/economic/api/markets/quote/BAD').get_json()['success'] is False
    prices['BAD'] = (50.0, 49.0)
    assert client.get('/economic/api/markets/quote/BAD').get_json()['success'] is True
    assert calls == ['BAD', 'BAD']


def test_batch_reads_every_symbol_once_and_shares_the_cache(env):
    client, calls, _ = env
    client.get('/economic/api/markets/quote/CL=F')
    body = client.get('/economic/api/markets/quotes?symbols=CL=F,GC=F,CL=F,^TNX').get_json()
    assert body['success'] is True and body['count'] == 3
    assert set(body['quotes']) == {'CL=F', 'GC=F', '^TNX'}
    assert sorted(calls) == ['CL=F', 'GC=F', '^TNX']   # CL=F déjà en cache, doublon ignoré
    assert all(q['success'] and q['fetched_at'] for q in body['quotes'].values())


def test_batch_keeps_a_failed_symbol_visible_instead_of_dropping_it(env):
    client, _, prices = env
    prices['BAD'] = (None, None)
    body = client.get('/economic/api/markets/quotes?symbols=GC=F,BAD').get_json()
    assert body['quotes']['GC=F']['success'] is True
    assert body['quotes']['BAD']['success'] is False


@pytest.mark.parametrize('qs', ['', 'symbols=', 'symbols=%3Cscript%3E', 'symbols=' + ','.join('S%d' % i for i in range(21)), 'symbols=' + 'A' * 40])
def test_batch_rejects_empty_invalid_or_too_many_symbols(env, qs):
    client, calls, _ = env
    resp = client.get('/economic/api/markets/quotes?' + qs)
    assert resp.status_code == 400 and resp.get_json()['success'] is False
    assert calls == []
