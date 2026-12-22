"""
Décorateurs d'accès de Flask/utils/access.py : méthodes ciblées, quotas par compte,
limite par adresse IP et jeton des appels internes (DS_Agent).
"""

import importlib.util
import os
import stat

import pytest
from flask import Flask, jsonify
from flask_login import LoginManager, UserMixin

import Flask.utils.internal_token as internal_token
from Flask.utils.access import (login_quota, login_required_json, public_rate_limit,
                                superadmin_required)
from Flask.utils.rate_limit import client_ip

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class _Counter:
    """Remplace Redis : INCR / EXPIRE / TTL en mémoire."""
    def __init__(self):
        self.n = {}

    def incr(self, key):
        self.n[key] = self.n.get(key, 0) + 1
        return self.n[key]

    def expire(self, key, seconds):
        pass

    def ttl(self, key):
        return 1800

    def get(self, key):
        return self.n.get(key)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr('Flask.utils.rate_limit.redis_conn', lambda: _Counter.shared)
    _Counter.shared = _Counter()
    monkeypatch.setattr(internal_token, 'TOKEN_FILE', tmp_path / '.internal_api_token')
    monkeypatch.delenv(internal_token.ENV_VAR, raising=False)

    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        who = req.headers.get('X-Test-User')
        return {'user': _User(1), 'admin': _User(2, True)}.get(who)

    @app.route('/mixed', methods=['GET', 'POST'])
    @superadmin_required(methods=('POST',))
    def mixed():
        return jsonify(ok=True)

    @app.route('/admin', methods=['POST'])
    @superadmin_required
    def admin():
        return jsonify(ok=True)

    @app.route('/member', methods=['POST'])
    @login_required_json
    def member():
        return jsonify(ok=True)

    @app.route('/costly', methods=['POST'])
    @login_quota('job')
    def costly():
        return jsonify(ok=True)

    @app.route('/public', methods=['POST'])
    @public_rate_limit('test', 2, 60)
    def public():
        return jsonify(ok=True)

    @app.route('/ip')
    def ip():
        return jsonify(ip=client_ip())

    return app.test_client()


def test_superadmin_on_selected_methods_only(client):
    assert client.get('/mixed').status_code == 200
    assert client.post('/mixed').status_code == 401
    assert client.post('/mixed', headers=USER).status_code == 403
    assert client.post('/mixed', headers=ADMIN).status_code == 200


def test_bare_decorators_still_work(client):
    assert client.post('/admin').status_code == 401
    assert client.post('/admin', headers=USER).get_json()['code'] == 'FORBIDDEN'
    assert client.post('/member').get_json()['code'] == 'AUTH_REQUIRED'
    assert client.post('/member', headers=USER).status_code == 200


def test_login_quota_per_account(client):
    assert client.post('/costly').status_code == 401
    for _ in range(10):
        assert client.post('/costly', headers=USER).status_code == 200
    denied = client.post('/costly', headers=USER)
    assert denied.status_code == 429
    assert denied.get_json()['code'] == 'QUOTA_EXCEEDED'
    assert denied.headers['Retry-After'] == '1800'
    assert '30 min' in denied.get_json()['error']


def test_superadmin_is_not_subject_to_quota(client):
    for _ in range(15):
        assert client.post('/costly', headers=ADMIN).status_code == 200


def test_public_rate_limit_per_ip(client):
    ip_a = {'X-Real-IP': '203.0.113.5'}
    assert client.post('/public', headers=ip_a).status_code == 200
    assert client.post('/public', headers=ip_a).status_code == 200
    denied = client.post('/public', headers=ip_a)
    assert denied.status_code == 429 and denied.get_json()['code'] == 'RATE_LIMITED'
    assert client.post('/public', headers={'X-Real-IP': '203.0.113.6'}).status_code == 200


def test_public_rate_limit_skips_unidentified_clients(client):
    """Sans en-tête du proxy, tous les visiteurs auraient la même adresse (127.0.0.1) :
    pas de compteur commun qui bloquerait tout le monde."""
    for _ in range(5):
        assert client.post('/public').status_code == 200


def test_forwarded_for_uses_the_address_added_by_the_proxy(client):
    r = client.get('/ip', headers={'X-Forwarded-For': '1.2.3.4, 198.51.100.7'})
    assert r.get_json()['ip'] == '198.51.100.7'


def test_internal_token_file_is_private_and_stable(client):
    token = internal_token.ensure_token()
    assert len(token) >= 40
    mode = stat.S_IMODE(os.stat(internal_token.TOKEN_FILE).st_mode)
    assert mode == 0o600
    assert internal_token.ensure_token() == token


def test_internal_token_passes_admin_and_quota_checks(client):
    headers = internal_token.auth_headers()
    assert headers == {}
    internal_token.ensure_token()
    headers = internal_token.auth_headers()
    assert client.post('/admin', headers=headers).status_code == 200
    for _ in range(15):
        assert client.post('/costly', headers=headers).status_code == 200
    wrong = {internal_token.HEADER: 'x' * 43}
    assert client.post('/admin', headers=wrong).status_code == 401


def test_env_token_overrides_file(client, monkeypatch):
    internal_token.ensure_token()
    monkeypatch.setenv(internal_token.ENV_VAR, 'from-env')
    assert client.post('/admin', headers={internal_token.HEADER: 'from-env'}).status_code == 200


def test_ds_agent_reads_the_same_token(client, monkeypatch):
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
    spec = importlib.util.spec_from_file_location('ds_internal_auth',
                                                  os.path.join(root, 'DS_Agent', 'internal_auth.py'))
    ds = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ds)
    # meme emplacement par defaut que le serveur
    assert os.path.realpath(ds.TOKEN_FILE) == os.path.realpath(
        os.path.join(root, 'instance', '.internal_api_token'))
    monkeypatch.setattr(ds, 'TOKEN_FILE', str(internal_token.TOKEN_FILE))
    token = internal_token.ensure_token()
    assert ds.internal_headers() == {ds.HEADER: token}
    assert ds.HEADER == internal_token.HEADER


def test_login_failures_limited_per_ip_and_account(monkeypatch):
    """5 mots de passe erronés par (adresse, compte) ; les autres comptes de la même
    adresse (salle de classe, entreprise) peuvent toujours se connecter."""
    from Flask.modules.auth.routes import create_auth_blueprint

    counter = _Counter()
    monkeypatch.setattr('Flask.utils.rate_limit.redis_conn', lambda: counter)

    class _Account(UserMixin):
        is_active = True

        def __init__(self, email):
            self.id, self.email = email, email

        def check_password(self, pw):
            return pw == 'bon-mot-de-passe'

        def to_dict(self):
            return {'email': self.email}

    class _Users:
        def get_by_email(self, email):
            return _Account(email)

    app = Flask(__name__)
    app.secret_key = 'test'
    LoginManager(app)
    app.register_blueprint(create_auth_blueprint(_Users()))
    c = app.test_client()
    ip = {'X-Real-IP': '203.0.113.20'}

    def login(email, pw):
        return c.post('/auth/login', json={'email': email, 'password': pw}, headers=ip)

    for _ in range(5):
        assert login('a@x.fr', 'faux').status_code == 401
    blocked = login('a@x.fr', 'bon-mot-de-passe')
    assert blocked.status_code == 429 and blocked.get_json()['code'] == 'RATE_LIMITED'
    assert login('b@x.fr', 'bon-mot-de-passe').status_code == 200
