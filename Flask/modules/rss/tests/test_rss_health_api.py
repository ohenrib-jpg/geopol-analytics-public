"""API de santé des flux, nettoyage sur confirmation et entretien quotidien (Flask/routes_feeds.py, scheduled_tasks)."""

import contextlib
import sqlite3
from datetime import timedelta

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask import rss_health as h

ADMIN, USER = {'X-Test-User': 'admin'}, {'X-Test-User': 'user'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id, self.is_superadmin = uid, superadmin


class FakeDb:
    def __init__(self, path):
        self.path = path
        self.feeds = []
        self.deleted = []

    def get_connection(self):
        return sqlite3.connect(self.path)

    def get_rss_feeds(self, enabled_only=False):
        return [dict(f) for f in self.feeds if f['enabled'] or not enabled_only]

    def delete_rss_feed(self, feed_id):
        self.deleted.append(feed_id)
        self.feeds = [f for f in self.feeds if f['id'] != feed_id]
        return True

    def update_rss_feed(self, feed_id, **kw):
        for f in self.feeds:
            if f['id'] == feed_id:
                f.update(kw)
                return True
        return False


@pytest.fixture
def db(tmp_path):
    h._state_table_ready = False
    d = FakeDb(str(tmp_path / 'rss.db'))
    conn = d.get_connection()
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, feed_url TEXT, created_at TIMESTAMP)")
    conn.commit()
    conn.close()
    now = h.utc_now()
    d.feeds = [
        {'id': 1, 'url': 'http://sain', 'name': 'sain', 'enabled': True, 'is_default': False},
        {'id': 2, 'url': 'http://mort', 'name': 'mort', 'enabled': False, 'is_default': False},
        {'id': 3, 'url': 'http://recent', 'name': 'recent', 'enabled': False, 'is_default': True},
        {'id': 4, 'url': 'http://revenu', 'name': 'revenu', 'enabled': False, 'is_default': False},
    ]
    h.save_state(d, 'http://sain', dict(h.new_state(), last_new_article_at=now))
    h.save_state(d, 'http://mort', dict(h.new_state(), status='auto_disabled', auto_disabled_at=now - timedelta(days=120), last_error='http_404'))
    h.save_state(d, 'http://recent', dict(h.new_state(), status='auto_disabled', auto_disabled_at=now - timedelta(days=5), next_retry_at=now + timedelta(days=2)))
    h.save_state(d, 'http://revenu', dict(h.new_state(), status='auto_disabled', auto_disabled_at=now - timedelta(days=120), recovered_at=now))
    yield d
    h._state_table_ready = False


@pytest.fixture
def client(db):
    from Flask.routes_feeds import create_feeds_blueprint
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        who = req.headers.get('X-Test-User')
        return _User(who, superadmin=(who == 'admin')) if who else None
    app.register_blueprint(create_feeds_blueprint(db))
    return app.test_client()


def test_health_lists_every_feed_with_its_state_and_the_thresholds(client):
    body = client.get('/api/feeds/health').get_json()
    assert body['success'] is True and len(body['feeds']) == 4
    rows = {r['id']: r for r in body['feeds']}
    assert rows[1]['status'] == 'ok' and rows[2]['status'] == 'auto_disabled' and rows[2]['last_error'] == 'http_404'
    assert rows[2]['delete_candidate'] == 'panne_prolongee'
    assert rows[3]['delete_candidate'] is None, 'écarté depuis 5 jours seulement'
    assert rows[4]['recovered'] is True and rows[4]['delete_candidate'] is None
    assert body['thresholds']['disable_after_days'] == 14 and body['totals']['delete_candidates'] == 1


def test_purge_is_admin_only(client):
    assert client.post('/api/feeds/health/purge', json={}).status_code == 401
    assert client.post('/api/feeds/health/purge', json={}, headers=USER).status_code == 403


def test_purge_is_a_simulation_by_default_and_deletes_nothing(client, db):
    body = client.post('/api/feeds/health/purge', json={}, headers=ADMIN).get_json()
    assert body['dry_run'] is True and [c['id'] for c in body['candidates']] == [2] and body['deleted'] == []
    assert db.deleted == []


def test_purge_deletes_only_listed_candidates_even_if_other_ids_are_requested(client, db):
    body = client.post('/api/feeds/health/purge', json={'dry_run': False, 'ids': [1, 2, 3, 4]}, headers=ADMIN).get_json()
    assert body['deleted'] == [2] and db.deleted == [2], 'un flux sain, récent ou revenu n\'est jamais supprimé'
    assert 'http://mort' not in h.load_states(db), 'son état est oublié, ses articles restent'
    assert {f['id'] for f in db.feeds} == {1, 3, 4}


def test_purge_with_an_unknown_id_does_nothing(client, db):
    body = client.post('/api/feeds/health/purge', json={'dry_run': False, 'ids': [99]}, headers=ADMIN).get_json()
    assert body['deleted'] == [] and db.deleted == []


# ── Entretien quotidien ──────────────────────────────────────────────────────

class _App:
    def __init__(self, db):
        self.config = {'db_manager': db}

    def app_context(self):
        return contextlib.nullcontext()


def test_housekeeping_refreshes_dates_probes_disabled_feeds_and_never_deletes(db, monkeypatch):
    pytest.importorskip('celery')
    from Flask.tasks import scheduled_tasks as st
    conn = db.get_connection()
    conn.execute("INSERT INTO articles (feed_url, created_at) VALUES ('http://sain', '2026-09-01 10:00:00')")
    conn.commit()
    conn.close()
    # la sonde de « mort » et « revenu » est due ; seul « revenu » répond
    for url in ('http://mort', 'http://revenu'):
        s = h.load_states(db)[url]
        s['next_retry_at'] = h.utc_now() - timedelta(hours=1)
        h.save_state(db, url, s)
    probed = []

    def fetch_many(urls, workers=8, fetch=None):
        probed.extend(urls)
        return {u: h.FetchResult(url=u, ok=(u == 'http://revenu'), outcome='ok' if u == 'http://revenu' else 'http_404') for u in urls}
    monkeypatch.setattr(h, 'fetch_many', fetch_many)
    monkeypatch.setattr(st, '_get_app', lambda: _App(db))
    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    out = st.rss_feed_housekeeping()
    assert out['success'] is True and sorted(probed) == ['http://mort', 'http://revenu']
    states = h.load_states(db)
    assert states['http://sain']['last_new_article_at'] is not None
    assert states['http://mort']['status'] == 'auto_disabled' and states['http://mort']['consecutive_failures'] == 1
    assert states['http://revenu']['status'] == 'auto_disabled', 'jamais réactivé tout seul'
    assert states['http://revenu']['recovered_at'] is not None
    assert len(db.feeds) == 4 and db.deleted == []


# ── Sonde de tous les flux (balayage de départ) ──────────────────────────────

@pytest.fixture
def probe_env(db, monkeypatch):
    pytest.importorskip('celery')
    from Flask.tasks import scheduled_tasks as st
    db.feeds = [{'id': 1, 'url': 'http://a', 'name': 'a', 'enabled': True, 'is_default': False},
                {'id': 2, 'url': 'http://b', 'name': 'b', 'enabled': True, 'is_default': False},
                {'id': 3, 'url': 'http://off', 'name': 'off', 'enabled': False, 'is_default': False}]
    monkeypatch.setattr(h, 'fetch_many', lambda urls, workers=8, fetch=None: {
        u: (h.FetchResult(url=u, ok=True, outcome='ok') if u == 'http://a' else h.FetchResult(url=u, ok=False, outcome='http_404', http_status=404))
        for u in urls})
    monkeypatch.setattr(st, '_get_app', lambda: _App(db))
    return st


def test_probe_reports_failing_feeds_and_writes_nothing_by_default(probe_env, db):
    before = h.load_states(db)
    out = probe_env.rss_feed_probe()
    assert out['success'] is True and out['apply'] is False and out['feeds'] == 2, 'les flux décochés ne sont pas sondés'
    assert out['failing_count'] == 1 and out['failing'][0]['name'] == 'b' and out['by_outcome'] == {'http_404': 1}
    assert h.load_states(db) == before, 'lecture seule'


def test_probe_with_apply_records_one_pass_per_feed(probe_env, db):
    out = probe_env.rss_feed_probe(apply=True)
    assert out['apply'] is True
    states = h.load_states(db)
    assert states['http://a']['status'] == 'ok' and states['http://a']['last_success_at'] is not None
    assert states['http://b']['status'] == 'degraded' and states['http://b']['consecutive_failures'] == 1
    assert 'http://off' not in states


# ── Chercher / remplacer l'adresse d'un flux ─────────────────────────────────

GOOD = 'http://nouveau.example/rss.xml'


@pytest.fixture
def web(monkeypatch):
    """Réseau factice : seule GOOD est un flux valide ; la page « http://mort » l'annonce."""
    def fetch(url, *a, **k):
        if url == GOOD:
            return h.FetchResult(url=url, ok=True, outcome='ok', http_status=200, entries=[{'title': 'Un article'}])
        if url == 'http://vide.example/rss':
            return h.FetchResult(url=url, ok=True, outcome='ok', entries=[])
        return h.FetchResult(url=url, ok=False, outcome='http_404', http_status=404,
                             suggested_url=GOOD if url == 'http://mort' else None)
    monkeypatch.setattr(h, 'fetch_feed', fetch)
    return fetch


def test_suggest_and_replace_are_admin_only(client):
    for path in ('/api/feeds/2/suggest', '/api/feeds/2/replace-url'):
        assert client.post(path, json={}).status_code == 401
        assert client.post(path, json={}, headers=USER).status_code == 403


def test_suggest_returns_checked_proposals_and_changes_nothing(client, db, web):
    before = [dict(f) for f in db.feeds]
    body = client.post('/api/feeds/2/suggest', headers=ADMIN).get_json()
    assert body['success'] is True and body['url'] == 'http://mort'
    assert [s['url'] for s in body['suggestions']] == [GOOD] and body['suggestions'][0]['sample_title'] == 'Un article'
    assert body['suggestions'][0]['already_registered'] is False
    assert db.feeds == before, 'chercher ne modifie rien'


def test_suggest_flags_an_address_already_registered_elsewhere(client, db, web):
    db.feeds.append({'id': 9, 'url': GOOD, 'name': 'doublon', 'enabled': True, 'is_default': False})
    body = client.post('/api/feeds/2/suggest', headers=ADMIN).get_json()
    assert body['suggestions'][0]['already_registered'] is True


def test_suggest_unknown_feed_is_a_404(client):
    assert client.post('/api/feeds/99/suggest', headers=ADMIN).status_code == 404


def test_replace_swaps_the_address_reactivates_the_feed_and_forgets_its_old_health(client, db, web):
    body = client.post('/api/feeds/2/replace-url', json={'url': GOOD}, headers=ADMIN).get_json()
    assert body['success'] is True and body['old_url'] == 'http://mort' and body['new_url'] == GOOD and body['entries'] == 1
    feed = next(f for f in db.feeds if f['id'] == 2)
    assert feed['url'] == GOOD and feed['enabled'] is True
    assert 'http://mort' not in h.load_states(db), 'l\'état de l\'ancienne adresse ne suit pas la nouvelle'


@pytest.mark.parametrize('payload,status', [
    ({'url': 'http://127.0.0.1/rss'}, 400),                 # adresse privée
    ({'url': 'file:///etc/passwd'}, 400),
    ({'url': ''}, 400), ({}, 400),
    ({'url': 'http://introuvable.example/rss'}, 400),        # ne répond pas comme un flux
    ({'url': 'http://vide.example/rss'}, 400),               # flux sans aucun article
    ({'url': 'http://sain'}, 409),                           # déjà enregistrée
])
def test_replace_refuses_anything_that_is_not_a_working_feed(client, db, web, payload, status):
    before = [dict(f) for f in db.feeds]
    assert client.post('/api/feeds/2/replace-url', json=payload, headers=ADMIN).status_code == status
    assert db.feeds == before and 'http://mort' in h.load_states(db), 'un refus ne modifie rien'


def test_replace_unknown_feed_is_a_404(client, web):
    assert client.post('/api/feeds/99/replace-url', json={'url': GOOD}, headers=ADMIN).status_code == 404
