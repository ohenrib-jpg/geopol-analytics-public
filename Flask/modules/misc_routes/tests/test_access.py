"""
Routes diverses (Flask/modules/misc_routes) : diagnostics et actions
d'administration reserves au super-admin, et /system/stats non bloquant.
"""

import time
import types

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

import Flask.modules.misc_routes as misc_routes

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class _Ctx(types.SimpleNamespace):
    def get_component(self, name):
        return getattr(self, name, None)

    def set_component(self, name, value):
        setattr(self, name, value)


class _Cache:
    def __init__(self):
        self.cleared = 0

    def clear(self):
        self.cleared += 1


@pytest.fixture
def client():
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        if role == 'user':
            return _User(1)
        if role == 'admin':
            return _User(2, superadmin=True)
        return None

    ctx = _Ctx(app=app, cache_manager=_Cache(), db_manager=None)
    misc_routes.init_misc_routes(ctx)
    c = app.test_client()
    c.ctx = ctx
    return c


@pytest.mark.parametrize('method,path', [
    ('get', '/system/stats'),
    ('get', '/debug/static-files'),
    ('post', '/api/cache/invalidate'),
    ('post', '/api/reanalyze-articles'),
])
def test_admin_routes_refuse_visitors_and_users(client, method, path):
    assert getattr(client, method)(path).status_code == 401
    assert getattr(client, method)(path, headers=USER).status_code == 403


def test_cache_invalidation_only_by_admin(client):
    client.post('/api/cache/invalidate')
    client.post('/api/cache/invalidate', headers=USER)
    assert client.ctx.cache_manager.cleared == 0
    assert client.post('/api/cache/invalidate', headers=ADMIN).status_code == 200
    assert client.ctx.cache_manager.cleared == 1


def test_system_stats_does_not_block(client):
    start = time.monotonic()
    resp = client.get('/system/stats', headers=ADMIN)
    assert resp.status_code == 200
    assert time.monotonic() - start < 0.5
    data = resp.get_json()
    assert set(data) >= {'cpu_usage', 'memory_usage', 'timestamp'}
