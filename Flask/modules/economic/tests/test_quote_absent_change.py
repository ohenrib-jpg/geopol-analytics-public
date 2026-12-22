"""
/economic/api/markets/quote/<symbole> : une variation que l'on ne peut pas calculer reste absente (null), jamais 0
(REGLES_DU_PROJET.md « Vérité des données » 1 et 4 ; constat du 26/10/2026 sur la phase 2 du dashboard).

Avant correction : `change_pct = 0.0` par défaut (clôture précédente absente) et, pour les actions A chinoises,
`_safe(...)` remplaçait une valeur absente par 0 : le dashboard affichait « +0,00 % » pour une variation inconnue.
Doublons de yfinance et d'AKShare : la logique est prouvée, pas les cours réels. Contrôle sur le serveur :
    curl -s http://127.0.0.1:5000/economic/api/markets/quote/%5EFCHI
"""

import types

import pytest
from flask import Flask

from Flask.modules.economic.routes_markets import create_markets_blueprint


class FastInfo:
    def __init__(self, last, prev):
        self.last_price, self.previous_close = last, prev
        self.currency, self.exchange = 'EUR', 'PAR'


@pytest.fixture
def client(monkeypatch):
    from Flask.modules.economic import routes_markets
    routes_markets._server_cache.clear()   # le cache des cotations (60 s) ne doit pas faire fuir un test dans l'autre
    ctx = types.SimpleNamespace(market_service=None, akshare_connector=None)
    app = Flask(__name__)
    app.register_blueprint(create_markets_blueprint(ctx))
    return app.test_client(), monkeypatch, ctx


def _quote(client, symbol='^FCHI'):
    return client[0].get('/economic/api/markets/quote/' + symbol).get_json()


def _ticker(monkeypatch, last, prev):
    import yfinance
    monkeypatch.setattr(yfinance, 'Ticker', lambda s: types.SimpleNamespace(fast_info=FastInfo(last, prev)))


def test_missing_previous_close_gives_no_change(client):
    _ticker(client[1], 7500.5, None)
    q = _quote(client)
    assert q['success'] is True and q['price'] == 7500.5
    assert q['change'] is None and q['change_pct'] is None


def test_change_is_computed_when_both_prices_are_known(client):
    _ticker(client[1], 110.0, 100.0)
    q = _quote(client)
    assert q['change'] == 10.0 and q['change_pct'] == 10.0


def test_a_real_zero_change_stays_zero(client):
    _ticker(client[1], 100.0, 100.0)
    q = _quote(client)
    assert q['change'] == 0.0 and q['change_pct'] == 0.0


def test_ashare_without_change_gives_no_change_not_zero(client):
    monkeypatch, ctx = client[1], client[2]
    ctx.akshare_connector = types.SimpleNamespace(get_stock_data=lambda code: {'success': True, 'name': 'X', 'current_price': 12.3})
    q = _quote(client, 'sh600519')
    assert q['success'] is True and q['price'] == 12.3
    assert q['change'] is None and q['change_pct'] is None
