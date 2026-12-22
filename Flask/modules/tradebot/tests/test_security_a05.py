"""
A05 (audit du 14 octobre 2026 ; plan T3 du 15 octobre 2026) : sécurité et robustesse du Trade-Bot.

- PostgreSQL : un pool par processus (recréé après un fork), 5 s pour se connecter et par requête ; jamais une
  connexion cassée rendue au pool ; pool plein : connexion directe avec les mêmes délais.
- Journal d'audit : une écriture échouée part en file de reprise, rejouée dans l'ordre à l'écriture suivante.
- Routes publiques : 20 requêtes par minute et par adresse, courbe au jour, plus de valeurs inventées en cas d'erreur.
- Jeton interne absent : dit une fois, au lieu d'appels internes refusés en silence.
- XML du FMI : un document avec DTD est refusé.
"""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import audit, pg


# ── Pool PostgreSQL ───────────────────────────────────────────────────────────────────────────────────────────────────

class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError('base indisponible')
        self.conn.executed.append((sql, params))


class FakeConn:
    def __init__(self, fail_on=None):
        self.executed, self.closed, self.commits, self.fail_on = [], 0, 0, fail_on

    def cursor(self, cursor_factory=None):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        self.closed = 1


class PoolError(Exception):
    pass


class FakePool:
    created = []

    def __init__(self, minconn, maxconn, dsn, **kw):
        self.kw, self.returned, self.conn, self.full = kw, [], FakeConn(), False
        FakePool.created.append(self)

    def getconn(self):
        if self.full:
            raise PoolError('pool plein')
        return self.conn

    def putconn(self, conn, close=False):
        self.returned.append(close)


@pytest.fixture
def fake_pool(monkeypatch):
    """psycopg2 simulé (absent des dépendances de la CI) : le pool, son erreur et la fabrique de curseurs."""
    import sys
    import types
    root, pool_mod, extras = (types.ModuleType(n) for n in ('psycopg2', 'psycopg2.pool', 'psycopg2.extras'))
    pool_mod.ThreadedConnectionPool, pool_mod.PoolError = FakePool, PoolError
    extras.RealDictCursor = object
    root.pool, root.extras = pool_mod, extras
    for name, mod in (('psycopg2', root), ('psycopg2.pool', pool_mod), ('psycopg2.extras', extras)):
        monkeypatch.setitem(sys.modules, name, mod)
    FakePool.created = []
    monkeypatch.setenv('DATABASE_URL', 'postgresql://test/db')
    monkeypatch.setattr(pg, '_pool', None)
    monkeypatch.setattr(pg, '_pool_pid', None)
    return FakePool


def test_the_pool_bounds_connection_and_statement_time_and_is_rebuilt_after_a_fork(fake_pool, monkeypatch):
    with pg.cursor() as cur:
        cur.execute('SELECT 1')
    pool = fake_pool.created[0]
    assert pool.kw == {'connect_timeout': 5, 'options': '-c statement_timeout=5000'}
    assert pool.conn.commits == 1 and pool.returned == [False]
    with pg.cursor(statement_timeout_ms=pg.EXPORT_TIMEOUT_MS) as cur:
        cur.execute('SELECT 2')
    assert pool.conn.executed[1] == ('SET LOCAL statement_timeout = %s', (30000,))
    assert len(fake_pool.created) == 1
    monkeypatch.setattr(os, 'getpid', lambda: -42)                  # processus enfant d'un fork
    with pg.cursor() as cur:
        cur.execute('SELECT 3')
    assert len(fake_pool.created) == 2


def test_a_broken_connection_is_never_given_back_and_a_full_pool_falls_back(fake_pool, monkeypatch):
    with pg.cursor() as cur:
        pass
    pool = fake_pool.created[0]
    pool.conn.closed = 1
    with pytest.raises(RuntimeError):
        with pg.cursor() as cur:
            raise RuntimeError('requête interrompue')
    assert pool.returned[-1] is True
    pool.full, direct = True, FakeConn()
    monkeypatch.setattr(pg, 'connect', lambda: direct)
    with pg.cursor() as cur:
        cur.execute('SELECT 4')
    assert direct.executed == [('SELECT 4', ())] and direct.closed == 1


# ── Journal d'audit et file de reprise ────────────────────────────────────────────────────────────────────────────────

class Redis:
    def __init__(self):
        self.lists = {}

    def lpush(self, k, v):
        self.lists.setdefault(k, []).insert(0, v)

    def rpush(self, k, v):
        self.lists.setdefault(k, []).append(v)

    def rpop(self, k):
        lst = self.lists.get(k) or []
        return lst.pop() if lst else None

    def ltrim(self, k, a, b):
        self.lists[k] = self.lists.get(k, [])[a:b + 1]

    def llen(self, k):
        return len(self.lists.get(k, []))


def test_a_failed_audit_write_is_queued_then_replayed_in_order(monkeypatch):
    rc, db = Redis(), {'up': False, 'rows': []}

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            if not db['up']:
                raise RuntimeError('PostgreSQL indisponible')
            db['rows'].append(params)

    monkeypatch.setattr(pg, 'cursor', lambda **kw: Cur())
    assert audit.persist('watchlist_add', 'XOM', 'ADD', {'n': 1}, rc=rc) is False
    assert audit.persist('watchlist_add', 'CCJ', 'ADD', {'n': 2}, rc=rc) is False
    assert audit.dlq_size(rc) == 2 and db['rows'] == []
    first_at = json.loads(rc.lists[audit.DLQ_KEY][-1])['at']
    db['up'] = True
    assert audit.persist('scan', None, 'SCAN', {'n': 3}, rc=rc) is True
    assert [r[1] for r in db['rows']] == [None, 'XOM', 'CCJ']               # la ligne du jour, puis la file, dans l'ordre
    assert db['rows'][1][4] == first_at                                      # date d'origine conservée
    assert audit.dlq_size(rc) == 0


def test_an_interrupted_replay_keeps_the_oldest_line_first(monkeypatch):
    rc = Redis()
    for n in range(3):
        line = {'event_type': 'e', 'ticker': f'T{n}', 'action': 'A', 'detail': {}, 'at': f'2026-10-15T0{n}:00:00+00:00'}
        rc.lpush(audit.DLQ_KEY, json.dumps(line))
    calls = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            calls.append(params[1])
            if len(calls) == 2:
                raise RuntimeError('coupure')

    monkeypatch.setattr(pg, 'cursor', lambda **kw: Cur())
    assert audit.replay(rc) == 1
    assert [json.loads(x)['ticker'] for x in reversed(rc.lists[audit.DLQ_KEY])] == ['T1', 'T2']
    # La file est bornée : au-delà de DLQ_MAX, les plus anciennes lignes tombent
    rc.lists[audit.DLQ_KEY] = [json.dumps({'x': 1})] * audit.DLQ_MAX
    monkeypatch.setattr(pg, 'cursor', lambda **kw: (_ for _ in ()).throw(RuntimeError('base indisponible')))
    assert audit.persist('scan', None, 'SCAN', {}, rc=rc) is False
    assert audit.dlq_size(rc) == audit.DLQ_MAX and json.loads(rc.lists[audit.DLQ_KEY][0])['event_type'] == 'scan'


def test_the_watchlist_and_scan_audits_go_through_the_queue(monkeypatch):
    from Flask.modules.tradebot import watchlist_manager as wm
    seen = []
    monkeypatch.setattr(audit, 'persist', lambda *a, **k: seen.append(a) or True)
    wm._persist_audit('watchlist_add', 'XOM', 'ADD', {'reason': 'test'})
    assert seen == [('watchlist_add', 'XOM', 'ADD', {'reason': 'test'})]
    pytest.importorskip('celery')
    from Flask.tasks import tradebot_tasks
    tradebot_tasks._persist_scan_audit({'global_stress': 40, 'assets': {'A': {}}, 'scanned_at': 'x'}, ['A'],
                                       {'executed_additions': 1})
    assert seen[-1][:3] == ('scan', None, 'SCAN') and seen[-1][3]['triggers'] == ['A']


# ── Routes publiques ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_public_curve_has_one_value_per_utc_day():
    from Flask.modules.tradebot.routes import daily_equity
    t0 = datetime(2026, 10, 13, 22, tzinfo=timezone.utc)
    points = [{'total_value': 100_000 + i, 'timestamp': (t0 + timedelta(minutes=30 * i)).isoformat()} for i in range(8)]
    raw = [json.dumps(p) for p in reversed(points)] + ['pas du json']            # Redis : le plus récent en tête
    out = daily_equity(raw)
    assert out['resolution'] == 'day' and out['equity_curve'] == [
        {'timestamp': '2026-10-13', 'total_value': 100_003.0}, {'timestamp': '2026-10-14', 'total_value': 100_007.0}]


@pytest.fixture
def client(monkeypatch):
    from unittest.mock import MagicMock
    from flask import Flask
    from flask_login import LoginManager
    from Flask.modules.tradebot import routes
    import Flask.utils.rate_limit as rl

    counters = {}

    class R:
        def incr(self, k):
            counters[k] = counters.get(k, 0) + 1
            return counters[k]

        def expire(self, *a):
            return True

        def ttl(self, k):
            return 42

        def lrange(self, *a):
            return []

        def get(self, k):
            return None

    monkeypatch.setattr(rl, 'redis_conn', lambda: R())
    monkeypatch.setattr(routes, '_get_redis', lambda: R())
    ctx = MagicMock()
    ctx.get_component.return_value = None
    app = Flask(__name__)
    app.secret_key = 'test'
    LoginManager(app).request_loader(lambda req: None)
    app.register_blueprint(routes.create_tradebot_blueprint(ctx, MagicMock(), MagicMock(), MagicMock()))
    return app.test_client()


def test_public_routes_allow_twenty_requests_a_minute_per_address(client):
    visitor = {'REMOTE_ADDR': '203.0.113.7'}
    codes = [client.get('/tradebot/api/public/equity-curve', environ_base=visitor).status_code for _ in range(20)]
    assert codes == [200] * 20
    over = client.get('/tradebot/api/public-performance', environ_base=visitor)    # compteur commun aux trois routes
    assert over.status_code == 429 and over.headers['Retry-After'] == '42'
    other = client.get('/tradebot/api/public/equity-curve', environ_base={'REMOTE_ADDR': '198.51.100.9'})
    assert other.status_code == 200


def test_public_performance_says_it_is_unavailable_instead_of_inventing_values(client):
    r = client.get('/tradebot/api/public-performance', environ_base={'REMOTE_ADDR': '203.0.113.8'})
    assert r.status_code == 503 and 'total_value' not in r.get_json()


# ── Jeton interne, XML, requêtes paramétrées ──────────────────────────────────────────────────────────────────────────

def test_a_missing_internal_token_is_reported_once(monkeypatch, caplog):
    from Flask.utils import internal_token as it
    monkeypatch.setattr(it, 'get_token', lambda: '')
    monkeypatch.setattr(it, '_warned', False)
    with caplog.at_level('ERROR'):
        assert it.auth_headers() == {} and it.auth_headers() == {}
    assert sum('Aucun jeton interne' in r.message for r in caplog.records) == 1


def test_an_imf_document_with_a_dtd_is_refused():
    from Flask.modules.economic.connectors.imf_connector import IMFConnector
    bomb = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><root><Obs TIME_PERIOD="2025" OBS_VALUE="&lol;"/></root>'
    assert IMFConnector._parse_sdmx_xml(bomb) == []
    ok = '<root><Series><Obs TIME_PERIOD="2025" OBS_VALUE="1.5"/></Series></root>'
    assert IMFConnector._parse_sdmx_xml(ok) != []


def test_chain_reliabilities_are_read_with_one_array_parameter():
    from Flask.modules.tradebot.causal_learning import get_chains_reliability_batch

    class DB:
        def execute_query(self, sql, params):
            self.sql, self.params = sql, params
            return [{'chain_id': 'c1', 'reliability': 0.7}]

    db = DB()
    assert get_chains_reliability_batch(db, ['c1', "c2'; DROP TABLE x;--"]) == {'c1': 0.7}
    assert 'ANY(%s)' in db.sql and db.params == (['c1', "c2'; DROP TABLE x;--"],)
