"""
Mini-courbes du dashboard : lues dans l'archive de prix quotidiens (`series_archive`, source `prices:yfinance`), jamais en direct
chez yFinance ; un symbole non archivé reste absent (null), le jour en cours est marqué provisoire, une archive en panne est
dite en panne (REGLES_DU_PROJET.md « Vérité des données » 1 et 4).

Doublure de l'archive (MemoryArchiveStore, même contrat que PgArchiveStore) : la logique est prouvée, pas le contenu de la base.
Contrôle sur le serveur :
    curl -s 'http://127.0.0.1:5000/economic/api/markets/sparklines?symbols=%5EFCHI,%5EGSPC&sessions=20'
"""

import types
from datetime import datetime, timedelta, timezone

import pytest
from flask import Flask

from Flask.modules.archive.prices import SOURCE
from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.economic import routes_markets
from Flask.modules.economic.routes_markets import create_markets_blueprint
from Flask.modules.economic.sparklines import sparkline_from_rows

TODAY = datetime.now(timezone.utc).date()


def day_ts(back):
    d = TODAY - timedelta(days=back)
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def bar(back, close, adj=None, partial=False):
    values = {'open': close, 'high': close, 'low': close, 'close': close, 'adj_close': close if adj is None else adj, 'volume': 1}
    if partial:
        values['partial'] = True
    return Row(SOURCE, 'placeholder', day_ts(back), 'day', values)


def put(store, symbol, bars):
    store.upsert_many([r._replace(key=symbol) for r in bars])


@pytest.fixture
def env(monkeypatch):
    routes_markets._server_cache.clear()
    store = MemoryArchiveStore()
    ctx = types.SimpleNamespace(market_service=None, akshare_connector=None, archive_store=store)
    app = Flask(__name__)
    app.register_blueprint(create_markets_blueprint(ctx))
    import yfinance
    live = []
    monkeypatch.setattr(yfinance, 'Ticker', lambda s: live.append(s) or (_ for _ in ()).throw(AssertionError('appel yFinance en direct')))
    yield app.test_client(), store, live, ctx
    routes_markets._server_cache.clear()


def rows_of(*bars):
    return [{'ts': b.ts, 'granularity': 'day', 'value': b.value} for b in bars]


# ── fonction pure ─────────────────────────────────────────────────────────────

def test_the_raw_close_is_used_not_the_adjusted_close():
    s = sparkline_from_rows(rows_of(bar(2, 100.0, adj=50.0), bar(1, 110.0, adj=55.0)), 20)
    assert [p['c'] for p in s['points']] == [100.0, 110.0]


def test_the_window_keeps_the_last_sessions_in_order_and_gives_the_change_over_it():
    bars = [bar(k, 100.0 + (30 - k)) for k in range(30, 0, -1)]            # 30 séances croissantes
    s = sparkline_from_rows(list(reversed(rows_of(*bars))), 10)            # lignes données dans le désordre
    assert s['n'] == 10 and [p['c'] for p in s['points']] == [120.0 + i for i in range(10)]
    assert s['change_pct'] == pytest.approx((129.0 / 120.0 - 1) * 100)
    assert s['last_day'] == (TODAY - timedelta(days=1)).isoformat()


def test_the_current_session_is_flagged_provisional():
    s = sparkline_from_rows(rows_of(bar(2, 100.0), bar(1, 101.0), bar(0, 102.0, partial=True)), 20)
    assert s['points'][-1]['partial'] is True and s['partial_last'] is True
    assert s['points'][0]['partial'] is False


def test_a_missing_or_non_numeric_close_is_skipped_never_replaced():
    rows = rows_of(bar(3, 100.0), bar(2, 101.0))
    rows.append({'ts': day_ts(1), 'granularity': 'day', 'value': {'close': None, 'adj_close': 99.0}})
    rows.append({'ts': day_ts(0), 'granularity': 'day', 'value': {'close': 'n/a'}})
    s = sparkline_from_rows(rows, 20)
    assert [p['c'] for p in s['points']] == [100.0, 101.0]


def test_a_negative_close_is_a_valid_value():
    s = sparkline_from_rows(rows_of(bar(2, 10.0), bar(1, -37.0)), 20)       # pétrole WTI, 20 avril 2020
    assert [p['c'] for p in s['points']] == [10.0, -37.0]


def test_fewer_than_two_sessions_give_no_curve():
    assert sparkline_from_rows(rows_of(bar(1, 100.0)), 20) is None
    assert sparkline_from_rows([], 20) is None


# ── route ─────────────────────────────────────────────────────────────────────

def test_the_route_reads_the_archive_and_never_calls_yfinance(env):
    client, store, live, _ = env
    put(store, '^FCHI', [bar(3, 7400.0), bar(2, 7450.0), bar(1, 7500.0)])
    body = client.get('/economic/api/markets/sparklines?symbols=%5EFCHI').get_json()
    assert body['success'] is True and live == []
    s = body['series']['^FCHI']
    assert [p['c'] for p in s['points']] == [7400.0, 7450.0, 7500.0] and s['n'] == 3
    assert body['source'] == 'series_archive:' + SOURCE


def test_an_unarchived_symbol_is_absent_not_empty_or_zero(env):
    client, store, _, _ = env
    put(store, '^FCHI', [bar(2, 7400.0), bar(1, 7500.0)])
    body = client.get('/economic/api/markets/sparklines?symbols=%5EFCHI,XOM').get_json()
    assert body['series']['XOM'] is None
    assert body['series']['^FCHI'] is not None


def test_the_symbol_list_is_validated(env):
    client, _, _, _ = env
    for qs in ['', 'symbols=', 'symbols=%3Cscript%3E', 'symbols=' + ','.join('S%d' % i for i in range(21))]:
        resp = client.get('/economic/api/markets/sparklines?' + qs)
        assert resp.status_code == 400 and resp.get_json()['success'] is False


def test_sessions_are_bounded(env):
    client, store, _, _ = env
    put(store, 'GC=F', [bar(k, 100.0 + k) for k in range(60, 0, -1)])
    n = lambda q: client.get('/economic/api/markets/sparklines?symbols=GC%3DF' + q).get_json()['series']['GC=F']['n']
    assert n('') == 20 and n('&sessions=5') == 5 and n('&sessions=abc') == 20 and n('&sessions=9999') == 60


def test_a_broken_archive_is_reported_and_not_cached(env):
    client, store, _, ctx = env

    class Broken:
        def rows(self, *a, **k):
            raise RuntimeError('base indisponible')

    ctx.archive_store = Broken()
    resp = client.get('/economic/api/markets/sparklines?symbols=%5EFCHI')
    assert resp.status_code == 503 and resp.get_json()['success'] is False
    ctx.archive_store = store
    put(store, '^FCHI', [bar(2, 7400.0), bar(1, 7500.0)])
    assert client.get('/economic/api/markets/sparklines?symbols=%5EFCHI').get_json()['series']['^FCHI']['n'] == 2


def test_a_good_answer_is_cached(env):
    client, store, _, ctx = env
    put(store, '^FCHI', [bar(2, 7400.0), bar(1, 7500.0)])
    first = client.get('/economic/api/markets/sparklines?symbols=%5EFCHI').get_json()
    calls = []
    real = store.rows
    store.rows = lambda *a, **k: calls.append(1) or real(*a, **k)
    second = client.get('/economic/api/markets/sparklines?symbols=%5EFCHI').get_json()
    assert calls == [] and first == second
