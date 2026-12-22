"""
Routes /api/osome/* : une seule définition par (URL, méthode), et la définition qui répond est la bonne.

Régression (audit OSoME, C8) : les routes existaient en trois exemplaires, Flask sert la première
enregistrée, donc `persist`, `max_nodes` et l'envoi unique des nœuds, corrigés dans une copie
« morte », restaient inactifs en production. Le test précédent enregistrait un blueprint seul et ne
pouvait pas voir l'ombrage : celui-ci enregistre tout ce qui répond sous /api/osome et /api/social.
"""

import ast
import os
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.osome.routes import create_osome_blueprint
from Flask.modules.osome.routes_social import create_social_blueprint
from .test_pipeline import Db, FakeDetector, add_post

FLASK_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
WATCHED_PREFIXES = ('/api/osome', '/api/social')
USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class FakeAnalyzer:
    """Renvoie un réseau de 40 cascades de 3 nœuds ; enregistre les arguments reçus."""
    def __init__(self):
        self.calls = []

    def create_osome_network(self, topic='general', days=7, persist=True):
        self.calls.append({'topic': topic, 'days': days, 'persist': persist})
        nodes, edges = [], []
        for c in range(40):
            ids = ['c%d_%d' % (c, i) for i in range(3)]
            for i, nid in enumerate(ids):
                nodes.append({'id': nid, 'in_degree': 0 if i == 0 else 1, 'out_degree': 1 if i < 2 else 0, 'engagement': c})
            edges += [{'from': ids[0], 'to': ids[1]}, {'from': ids[1], 'to': ids[2]}]
        return {'success': True, 'network': {
            'topic': topic, 'nodes': nodes, 'edges': edges,
            'metrics': {'node_count': len(nodes), 'edge_count': len(edges), 'density': 1.0}}}


def _app(ctx):
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        who = req.headers.get('X-Test-User')
        return _User(who, superadmin=(who == 'admin')) if who else None

    # Ordre de production : modules/osome enregistre /api/osome puis /api/social
    app.register_blueprint(create_osome_blueprint(ctx))
    app.register_blueprint(create_social_blueprint(ctx))
    return app


@pytest.fixture
def analyzer():
    return FakeAnalyzer()


@pytest.fixture
def client(analyzer, tmp_path):
    ctx = MagicMock()
    ctx.db_manager = Db(str(tmp_path / 'osome.db'))
    ctx.osome_analyzer = analyzer
    ctx.osome_scheduler = None
    return _app(ctx).test_client()


# ── Unicité des routes ───────────────────────────────────────────────────────

def _declared_routes():
    """(URL complète, méthode, fichier) de chaque route déclarée sous /api/osome ou /api/social,
    dans tout le code du serveur (pas seulement les blueprints actuellement enregistrés)."""
    found = []
    for root, dirs, files in os.walk(FLASK_DIR):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', 'tests', 'venv', '.venv', 'node_modules')]
        for name in files:
            if not name.endswith('.py'):
                continue
            path = os.path.join(root, name)
            try:
                tree = ast.parse(open(path, encoding='utf-8').read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            prefixes = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                    fn = node.value.func
                    if (getattr(fn, 'id', None) or getattr(fn, 'attr', None)) == 'Blueprint':
                        pref = next((k.value.value for k in node.value.keywords
                                     if k.arg == 'url_prefix' and isinstance(k.value, ast.Constant)), '')
                        for t in node.targets:
                            if isinstance(t, ast.Name):
                                prefixes[t.id] = pref
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for dec in node.decorator_list:
                    if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                            and dec.func.attr == 'route' and dec.args
                            and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str)):
                        continue
                    base = prefixes.get(getattr(dec.func.value, 'id', ''), '')
                    url = base + dec.args[0].value
                    if not url.startswith(WATCHED_PREFIXES):
                        continue
                    methods = ['GET']
                    for k in dec.keywords:
                        if k.arg == 'methods' and isinstance(k.value, (ast.List, ast.Tuple)):
                            methods = [e.value.upper() for e in k.value.elts if isinstance(e, ast.Constant)]
                    for m in methods:
                        found.append((url, m, os.path.relpath(path, FLASK_DIR)))
    return found


def test_each_osome_and_social_route_is_defined_once_in_the_code():
    seen, dupes = {}, []
    for url, method, path in _declared_routes():
        key = (url, method)
        if key in seen and seen[key] != path:
            dupes.append('%s %s : %s et %s' % (method, url, seen[key], path))
        seen.setdefault(key, path)
    assert seen, "aucune route trouvée : le balayage est cassé"
    assert not dupes, 'routes définies en double (la première enregistrée masque l\'autre) :\n' + '\n'.join(dupes)


def test_registered_url_map_has_one_rule_per_url_and_method(client):
    app = client.application
    count = {}
    for rule in app.url_map.iter_rules():
        for m in (rule.methods or set()) - {'HEAD', 'OPTIONS'}:
            count[(rule.rule, m)] = count.get((rule.rule, m), 0) + 1
    assert count
    assert [k for k, n in count.items() if n > 1] == []


def test_network_url_resolves_to_the_module_view(client):
    adapter = client.application.url_map.bind('localhost')
    endpoint, _ = adapter.match('/api/osome/network', method='POST')
    assert endpoint == 'osome.create_network'
    assert client.application.view_functions[endpoint].__module__ == 'Flask.modules.osome.routes'


# ── /network : persist, max_nodes, nœuds envoyés une seule fois ──────────────

def test_network_does_not_persist_by_default(client, analyzer):
    r = client.post('/api/osome/network', json={'days': 7})
    assert r.status_code == 200
    assert analyzer.calls[-1]['persist'] is False


def test_network_forwards_explicit_persist_and_clamps_days(client, analyzer):
    client.post('/api/osome/network', json={'days': 500, 'persist': True})
    assert analyzer.calls[-1] == {'topic': 'general', 'days': 90, 'persist': True}
    client.post('/api/osome/network', json={'days': 'abc'})
    assert analyzer.calls[-1]['days'] == 7


def test_network_sends_nodes_once_and_truncates_to_whole_cascades(client):
    net = client.post('/api/osome/network', json={'days': 7, 'persist': False, 'max_nodes': 30}).get_json()['network']
    assert 'nodes' not in net and 'edges' not in net, 'nœuds présents deux fois dans la réponse'
    nodes = net['graph_data']['nodes']
    assert len(nodes) == 30
    assert net['truncated'] == {'shown': 30, 'total': 120}
    ids = {n['id'] for n in nodes}
    for e in net['graph_data']['edges']:
        assert e['from'] in ids and e['to'] in ids
        assert (e['source'], e['target']) == (e['from'], e['to']), 'la carte (/carte) lit source/target'
    assert net['metrics']['node_count'] == 120, 'les métriques portent sur le réseau complet'
    assert all('degree' in n for n in nodes)


def test_network_without_max_nodes_is_not_truncated(client):
    net = client.post('/api/osome/network', json={'days': 7}).get_json()['network']
    assert net['truncated'] is None
    assert len(net['graph_data']['nodes']) == 120


# ── Pipeline : état, tâches, rattrapage ──────────────────────────────────────

@pytest.fixture
def status_client(tmp_path, monkeypatch):
    from Flask import osome_pipeline as op
    op._state_table_ready = False
    db = Db(str(tmp_path / 'osome.db'))
    conn = db.get_connection()
    conn.execute("""CREATE TABLE social_posts (id TEXT PRIMARY KEY, title TEXT, content TEXT, pub_date TIMESTAMP,
                    source TEXT, source_type TEXT, author TEXT, sentiment_score REAL, engagement TEXT, created_at TIMESTAMP)""")
    conn.execute("""CREATE TABLE social_propagation (propagation_id TEXT PRIMARY KEY, origin_post_id TEXT, node_post_id TEXT,
                    node_timestamp TIMESTAMP)""")
    conn.commit()
    conn.close()
    now = op.utc_now()
    add_post(db, 'p1', now - timedelta(hours=1), now - timedelta(hours=1))
    # le cache partagé (Redis / SQLite) n'a pas à être touché par un test
    store = {}
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_get', lambda k: store.get(k))
    monkeypatch.setattr(rc, 'redis_set', lambda k, v, ttl=0: store.__setitem__(k, v))
    ctx = MagicMock()
    ctx.db_manager = db
    ctx.osome_analyzer = FakeAnalyzer()
    ctx.propagation_detector = FakeDetector(db)
    ctx.osome_scheduler = None
    yield _app(ctx).test_client(), store
    op._state_table_ready = False


def test_pipeline_status_tells_the_truth_without_hard_coded_values(status_client):
    client, store = status_client
    body = client.get('/api/osome/pipeline/status').get_json()
    assert body['success'] is True
    assert body['collection']['posts_inserted_24h'] == 1
    assert body['analysis']['cursor'] is None            # jamais analysé : on le dit, on n'invente rien
    assert any(a['code'] == 'cursor_pending' for a in body['alerts'])
    keys = {l['key'] for l in body['limits']}
    assert {'single_parent', 'lexical_similarity', 'max_candidates', 'display_max_nodes'} <= keys
    assert len(body['daily']) == 46 and body['daily'][-1]['flag'] == 'partiel'
    assert 'osome:pipeline:status' in store, 'résultat mis en cache 60 s'


def test_pipeline_status_refresh_is_reserved_to_members(status_client):
    client, store = status_client
    store['osome:pipeline:status'] = {'success': True, 'marker': 'en cache'}
    assert client.get('/api/osome/pipeline/status').get_json()['marker'] == 'en cache'
    assert client.get('/api/osome/pipeline/status?refresh=1').get_json()['marker'] == 'en cache'
    fresh = client.get('/api/osome/pipeline/status?refresh=1', headers=USER).get_json()
    assert 'marker' not in fresh and 'collection' in fresh


def test_scheduler_status_reports_state_not_a_fixed_label(status_client):
    client, _ = status_client
    body = client.get('/api/osome/scheduler/status').get_json()
    assert body['success'] is True and body['mode'] == 'celery-beat'
    assert body['last_fetch'] is None and body['last_analysis'] is None


def test_task_state_requires_login_and_valid_id(client):
    assert client.get('/api/osome/tasks/8580154a-bcb0-42cc-90b8-923a3133ad52').status_code == 401
    assert client.get('/api/osome/tasks/..%2Fetc', headers=USER).status_code in (400, 404)
    assert client.get('/api/osome/tasks/x', headers=USER).status_code == 400


def test_backfill_is_admin_only_and_validates_dates(client):
    body = {'since': '2026-09-04', 'until': '2026-09-11'}
    assert client.post('/api/osome/backfill', json=body).status_code == 401
    assert client.post('/api/osome/backfill', json=body, headers=USER).status_code == 403
    assert client.post('/api/osome/backfill', json={'since': '2026-09-11', 'until': '2026-09-04'}, headers=ADMIN).status_code == 400
    assert client.post('/api/osome/backfill', json={'since': 'demain'}, headers=ADMIN).status_code == 400
    assert client.post('/api/osome/backfill', json={'since': '2026-01-01', 'until': '2026-06-01'}, headers=ADMIN).status_code == 400


# ── Origine d'un passage d'analyse lancé depuis la page ──────────────────────

def test_analysis_buttons_dispatch_with_the_manual_trigger(client, monkeypatch):
    pytest.importorskip('celery')
    from types import SimpleNamespace
    from Flask.tasks import scheduled_tasks as st
    sent = []

    monkeypatch.setattr(st.analyze_propagation, 'delay', lambda **kw: sent.append(('delay', kw)) or SimpleNamespace(id='tid'))
    for name, task in (('analyze', st.analyze_propagation), ('fetch', st.fetch_social_auto)):
        original = task.si
        monkeypatch.setattr(task, 'si', (lambda orig, label: lambda **kw: sent.append((label + '.si', kw)) or orig(**kw))(original, name))
    monkeypatch.setattr('celery.canvas._chain.apply_async', lambda self, *a, **k: SimpleNamespace(id='cid', parent=None))
    assert client.post('/api/osome/scheduler/trigger-analysis', headers=ADMIN).status_code == 202
    assert client.post('/api/osome/scheduler/trigger-full', headers=ADMIN).status_code == 202
    assert ('delay', {'trigger': 'manual'}) in sent, 'bouton ⚙ ANALYSER'
    assert ('analyze.si', {'trigger': 'manual'}) in sent, "bouton collecte + analyse : le passage d'analyse de la chaîne"
    assert ('fetch.si', {}) in sent
