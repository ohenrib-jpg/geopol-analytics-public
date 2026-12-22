"""
Routes systeme (Flask/modules/diagnostics/system.py) : arret des services et
statistiques. En production, gunicorn ecoute sur 127.0.0.1 derriere nginx :
toute requete a remote_addr = 127.0.0.1. L'adresse ne doit donc jamais suffire.
"""

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.diagnostics import system

ADMIN = {'X-Test-User': 'admin'}
USER = {'X-Test-User': 'user'}
# requete d'internet relayee par nginx : remote_addr local + en-tetes du proxy
VIA_NGINX = {'environ_base': {'REMOTE_ADDR': '127.0.0.1'},
             'headers': {'X-Real-IP': '203.0.113.7', 'X-Forwarded-For': '203.0.113.7'}}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


@pytest.fixture
def calls(monkeypatch):
    """Jamais d'arret reel pendant les tests."""
    done = []
    monkeypatch.setattr(system, 'shutdown_geopol_services', lambda: (done.append('shutdown'), (True, []))[1])

    class _NoThread:
        def __init__(self, *a, **k):
            pass

        def start(self):
            done.append('sigterm')
    monkeypatch.setattr(system.threading, 'Thread', _NoThread)
    return done


@pytest.fixture
def client(calls, monkeypatch):
    monkeypatch.setattr(system, 'SHUTDOWN_TOKEN', 'jeton-de-test-0123456789')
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

    app.register_blueprint(system.create_system_blueprint(), url_prefix='/api/system')
    return app.test_client()


def test_visitor_behind_proxy_cannot_shutdown(client, calls):
    resp = client.post('/api/system/shutdown', **VIA_NGINX)
    assert resp.status_code in (401, 403)
    assert calls == []


def test_loopback_address_alone_is_not_enough(client, calls):
    assert client.post('/api/system/shutdown').status_code in (401, 403)
    assert client.post('/api/system/shutdown', headers=USER).status_code in (401, 403)
    assert calls == []


def test_token_in_query_string_is_refused(client, calls):
    # un jeton dans l'URL finit dans les journaux nginx
    assert client.post('/api/system/shutdown?token=jeton-de-test-0123456789').status_code in (401, 403)
    assert calls == []


def test_superadmin_can_shutdown(client, calls):
    assert client.post('/api/system/shutdown', headers=ADMIN).status_code == 200
    assert calls == ['shutdown', 'sigterm']


def test_bearer_token_can_shutdown(client, calls):
    bad = client.post('/api/system/shutdown', headers={'Authorization': 'Bearer faux'})
    assert bad.status_code in (401, 403) and calls == []
    ok = client.post('/api/system/shutdown',
                     headers={'Authorization': 'Bearer jeton-de-test-0123456789'})
    assert ok.status_code == 200 and calls == ['shutdown', 'sigterm']


def test_empty_token_configuration_never_matches(client, calls, monkeypatch):
    monkeypatch.setattr(system, 'SHUTDOWN_TOKEN', '')
    assert client.post('/api/system/shutdown', headers={'Authorization': 'Bearer '}).status_code in (401, 403)
    assert calls == []


@pytest.mark.parametrize('path', ['/api/system/stats', '/api/system/test-auth'])
def test_diagnostics_are_admin_only(client, path):
    assert client.get(path, **VIA_NGINX).status_code in (401, 403)
    assert client.get(path, headers=USER).status_code in (401, 403)
    assert client.get(path, headers=ADMIN).status_code == 200
