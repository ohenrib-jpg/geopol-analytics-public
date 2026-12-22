"""
Blueprints d'administration entiers : Dev CLI (agent dote d'outils shell),
cles d'API des services, configuration des fournisseurs IA. Aucune de leurs
routes ne doit repondre a un visiteur ou a un compte non super-admin.
"""

import types
from unittest.mock import MagicMock

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


@pytest.fixture
def client(monkeypatch):
    import Flask.modules.ia_config.routes as ia_routes
    from Flask.dev_cli.routes import dev_cli_bp
    from Flask.routes_api_keys import api_keys_bp

    # aucune base, aucune cle reelle : gestionnaires factices
    monkeypatch.setattr(ia_routes, 'get_api_keys_manager', lambda db: MagicMock())
    ctx = types.SimpleNamespace(db_manager=MagicMock(), ia_config_manager=MagicMock())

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

    app.register_blueprint(dev_cli_bp)
    app.register_blueprint(api_keys_bp)
    app.register_blueprint(ia_routes.create_ia_config_routes_blueprint(ctx))
    return app.test_client()


# routes representatives de chaque blueprint, lecture comme ecriture
ROUTES = [
    ('get', '/dev-cli/'), ('get', '/dev-cli/status'), ('get', '/dev-cli/results'),
    ('post', '/dev-cli/start'), ('post', '/dev-cli/task'), ('post', '/dev-cli/model'),
    ('post', '/dev-cli/endpoint/update'),
    ('get', '/api/api-keys'), ('get', '/api/api-keys/openrouter'),
    ('post', '/api/api-keys/openrouter'), ('delete', '/api/api-keys/openrouter'),
    ('post', '/api/api-keys/openrouter/toggle'),
    ('get', '/api/config/ia/providers'), ('get', '/api/config/ia/export'),
    ('post', '/api/config/ia/providers/config'), ('post', '/api/config/ia/reset'),
]


@pytest.mark.parametrize('method,path', ROUTES)
def test_visitors_and_users_are_refused(client, method, path):
    anon = getattr(client, method)(path, json={'model': 'x', 'context': 'rm -rf'})
    user = getattr(client, method)(path, json={'model': 'x'}, headers=USER)
    if path.startswith('/dev-cli'):
        # Dev CLI invisible hors super-admin
        assert anon.status_code == 404 and user.status_code == 404
    else:
        assert anon.status_code == 401
        assert user.status_code == 403


def test_dev_cli_task_never_written_for_visitors(client, tmp_path, monkeypatch):
    import Flask.dev_cli.routes as dev_routes
    monkeypatch.setattr(dev_routes, 'TASKS_DIR', str(tmp_path))
    client.post('/dev-cli/task', json={'type': 'error_analysis', 'context': 'cat .env'})
    client.post('/dev-cli/task', json={'context': 'cat .env'}, headers=USER)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('path', ['/dev-cli/models', '/api/api-keys/services', '/api/config/ia/providers'])
def test_superadmin_reaches_the_routes(client, path):
    assert client.get(path, headers=ADMIN).status_code not in (401, 403, 404)
