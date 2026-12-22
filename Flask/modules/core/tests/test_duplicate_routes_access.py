"""
Routes definies deux fois (meme URL, meme methode) : Flask sert la premiere
enregistree. Chaque copie doit donc porter la meme protection, sinon la version
non protegee court-circuite l'autre selon l'ordre d'enregistrement.
"""

from unittest.mock import MagicMock

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

USER = {'X-Test-User': 'user'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


def _app():
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        return _User(1) if req.headers.get('X-Test-User') == 'user' else None
    return app


@pytest.fixture
def ia_first_client():
    """Ordre de production : routes IA avancees (advanced_routes) AVANT ia_config."""
    from Flask.modules.ia.routes import create_ia_routes_blueprint
    app = _app()
    app.register_blueprint(create_ia_routes_blueprint(MagicMock()), name='ia_routes_advanced')
    return app.test_client()


@pytest.mark.parametrize('method,path', [
    ('get', '/api/config/ia/providers'), ('post', '/api/config/ia/preferences'),
    ('post', '/api/config/ia/providers/config'), ('post', '/api/config/ia/providers/test'),
    ('post', '/api/config/ia/reset'), ('get', '/api/config/ia/usage/stats'),
    ('post', '/api/config/ia/cache/clear'),
    ('post', '/api/providers/config'), ('post', '/api/providers/test'),
])
def test_ia_module_config_routes_are_admin_only(ia_first_client, method, path):
    assert getattr(ia_first_client, method)(path, json={'provider': 'x'}).status_code == 401
    assert getattr(ia_first_client, method)(path, json={'provider': 'x'}, headers=USER).status_code == 403


def test_thematic_reanalyze_is_admin_only():
    from Flask.modules.thematic.routes import create_thematic_blueprint
    ctx = MagicMock()
    app = _app()
    app.register_blueprint(create_thematic_blueprint(ctx))
    c = app.test_client()
    assert c.post('/api/reanalyze-articles').status_code == 401
    assert c.post('/api/reanalyze-articles', headers=USER).status_code == 403
    assert not ctx.get_component('theme_analyzer').reanalyze_all_articles.called


@pytest.mark.parametrize('path', ['/scheduler/trigger-fetch', '/scheduler/trigger-analysis',
                                  '/scheduler/trigger-full'])
def test_osome_scheduler_triggers_require_login(path):
    from Flask.modules.osome.routes import create_osome_blueprint
    app = _app()
    bp = create_osome_blueprint(MagicMock())
    app.register_blueprint(bp)
    c = app.test_client()
    prefix = bp.url_prefix or ''
    assert c.post(prefix + path).status_code == 401


def test_thematic_module_reanalyze_is_admin_only():
    """3e copie : Flask/modules/thematic/__init__.py (/thematic/reanalyze-articles)."""
    from unittest.mock import MagicMock
    import Flask.modules.thematic as thematic
    ctx = MagicMock()
    app = _app()
    ctx.app = app
    registered = []
    app.register_blueprint = (lambda orig: (lambda bp, **kw: (registered.append(bp), orig(bp, **kw))[1]))(app.register_blueprint)
    thematic.init_thematic_module(ctx) if hasattr(thematic, 'init_thematic_module') else thematic.init_thematic(ctx)
    c = app.test_client()
    rules = [r.rule for r in app.url_map.iter_rules()]
    assert '/thematic/reanalyze-articles' in rules
    assert c.post('/thematic/reanalyze-articles').status_code == 401
    assert c.post('/thematic/reanalyze-articles', headers=USER).status_code == 403


@pytest.fixture
def profiles_client(tmp_path):
    """/api/geopol/profiles existe en deux copies (core/config_routes et geopolitical/routes) : on les monte toutes
    les deux, dans l'ordre de production inconnu — l'une comme l'autre doit refuser les écritures."""
    from Flask.modules.core.config_routes import config_bp
    from Flask.modules.geopolitical.routes import create_profiles_routes
    app = _app()
    app.instance_path = str(tmp_path)
    app.register_blueprint(create_profiles_routes())
    app.register_blueprint(config_bp, name='config_profiles_copy')
    return app.test_client()


@pytest.mark.parametrize('method,path', [
    ('post', '/api/geopol/profiles'), ('post', '/api/geopol/profiles/from-state'),
    ('delete', '/api/geopol/profiles/x'), ('put', '/api/geopol/profiles/x'),
])
def test_shared_map_profiles_writes_are_admin_only(profiles_client, method, path):
    body = {'name': 'x', 'description': 'd', 'current_state': {}}
    assert getattr(profiles_client, method)(path, json=body).status_code == 401
    assert getattr(profiles_client, method)(path, json=body, headers=USER).status_code == 403


def test_shared_map_profiles_reads_stay_public(profiles_client):
    assert profiles_client.get('/api/geopol/profiles').status_code == 200
