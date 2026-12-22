"""Santé des flux RSS (Flask/rss_health.py) et son branchement dans RSSManager.update_feeds.

Régression : une source morte coûtait son délai complet à chaque passage, indéfiniment, parce que toute erreur
était avalée (« zéro article ») et que rien n'était retenu d'un passage à l'autre.
"""

import importlib
import sqlite3
import sys
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests

from Flask import rss_health as h

NOW = datetime(2026, 10, 5, 12, 0, 0)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>a</title><link>http://x/1</link></item><item><title>b</title><link>http://x/2</link></item></channel></rss>"""
RSS_EMPTY = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title></channel></rss>"""
HTML = b"<html><body><h1>Page introuvable</h1></body></html>"


class Resp:
    def __init__(self, status=200, chunks=(), delay=0.0):
        self.status_code, self._chunks, self._delay, self.closed = status, chunks, delay, False

    def iter_content(self, chunk_size=0):
        for c in self._chunks:
            if self._delay:
                time.sleep(self._delay)
            yield c

    def close(self):
        self.closed = True


def getter(resp=None, exc=None):
    def get(url, **kw):
        if exc:
            raise exc
        return resp
    return get


# ── Classement de ce qui s'est passé ─────────────────────────────────────────

def test_a_valid_feed_is_a_success_with_its_entries():
    r = h.fetch_feed('http://f', get=getter(Resp(200, [RSS])))
    assert r.ok and r.outcome == 'ok' and len(r.entries) == 2


def test_a_valid_but_empty_feed_is_a_success_not_a_failure():
    r = h.fetch_feed('http://f', get=getter(Resp(200, [RSS_EMPTY])))
    assert r.ok and r.entries == []


@pytest.mark.parametrize('status', [404, 410, 403, 429, 500, 503])
def test_http_errors_are_failures_with_their_code(status):
    r = h.fetch_feed('http://f', get=getter(Resp(status, [HTML])))
    assert not r.ok and r.outcome == 'http_%d' % status and r.http_status == status


def test_an_html_page_served_instead_of_a_feed_is_a_failure():
    r = h.fetch_feed('http://f', get=getter(Resp(200, [HTML])))
    assert not r.ok and r.outcome == 'not_a_feed'


@pytest.mark.parametrize('exc,outcome', [
    (requests.exceptions.ConnectTimeout('délai'), 'timeout'),
    (requests.exceptions.ReadTimeout('délai'), 'timeout'),
    (requests.exceptions.SSLError('certificat'), 'ssl'),
    (requests.exceptions.ConnectionError("HTTPSConnectionPool: Max retries (Caused by NameResolutionError: Failed to resolve)"), 'dns'),
    (requests.exceptions.ConnectionError('Name or service not known'), 'dns'),
    (requests.exceptions.ConnectionError('Connection refused'), 'connection'),
    (requests.exceptions.InvalidURL('bad'), 'connection'),
])
def test_network_errors_are_told_apart(exc, outcome):
    r = h.fetch_feed('http://f', get=getter(exc=exc))
    assert not r.ok and r.outcome == outcome and r.entries == []


def test_an_oversized_response_is_refused(monkeypatch):
    monkeypatch.setattr(h, 'MAX_BYTES', 10)
    r = h.fetch_feed('http://f', get=getter(Resp(200, [b'x' * 8, b'x' * 8])))
    assert not r.ok and r.outcome == 'too_large'


def test_a_server_dripping_bytes_cannot_hold_the_collection(monkeypatch):
    """Les délais de requests s'appliquent à chaque lecture : un serveur qui goutte à goutte les contourne."""
    monkeypatch.setattr(h, 'TOTAL_DEADLINE', 0.05)
    r = h.fetch_feed('http://f', get=getter(Resp(200, [b'<rss>'] * 50, delay=0.02)))
    assert not r.ok and r.outcome == 'timeout' and r.elapsed < 1


def test_the_response_is_always_closed():
    resp = Resp(404, [HTML])
    h.fetch_feed('http://f', get=getter(resp))
    assert resp.closed


def test_fetch_many_runs_in_parallel_and_survives_a_failing_fetcher():
    def fetch(url):
        if url == 'boom':
            raise RuntimeError('inattendu')
        time.sleep(0.2)
        return h.FetchResult(url=url, ok=True, outcome='ok')
    t0 = time.monotonic()
    out = h.fetch_many(['a', 'b', 'c', 'd', 'boom'], workers=5, fetch=fetch)
    assert time.monotonic() - t0 < 0.7, 'quatre flux de 0,2 s chacun ne se téléchargent pas à la file'
    assert out['a'].ok and not out['boom'].ok and out['boom'].outcome == 'connection'


# ── Règles de transition ─────────────────────────────────────────────────────

def fail(outcome='timeout', status=None):
    return h.FetchResult(url='u', ok=False, outcome=outcome, http_status=status)


def success():
    return h.FetchResult(url='u', ok=True, outcome='ok', http_status=200)


def run(state, results, start=NOW, step=timedelta(hours=2)):
    events, now = [], start
    for r in results:
        state, ev = h.apply_outcome(state, r, 0, now)
        events.append(ev)
        now += step
    return state, events


def test_failures_escalate_from_degraded_to_quarantine_with_growing_delays():
    st, ev = run(h.new_state(), [fail(), fail()])
    assert st['status'] == 'degraded' and h.is_due(st, NOW + timedelta(hours=5)), 'on réessaie à chaque passage'
    st, ev = run(h.new_state(), [fail()] * 3)
    assert st['status'] == 'quarantined' and ev[2] == ['quarantined']
    third = NOW + timedelta(hours=4)
    assert st['next_retry_at'] == third + timedelta(hours=6)
    assert not h.is_due(st, third + timedelta(hours=5)) and h.is_due(st, third + timedelta(hours=6))
    delays = []
    st = h.new_state()
    for i in range(7):
        st, _ = h.apply_outcome(st, fail(), 0, NOW)
        if st['status'] == 'quarantined':
            delays.append(int((st['next_retry_at'] - NOW).total_seconds() // 3600))
    assert delays == [6, 24, 72, 168, 168], 'le délai croît puis plafonne à 7 jours'


def test_the_quarantine_event_is_reported_once():
    _, events = run(h.new_state(), [fail()] * 6)
    assert sum(ev == ['quarantined'] for ev in events) == 1


def test_one_success_resets_everything():
    st, _ = run(h.new_state(), [fail()] * 5)
    st, ev = h.apply_outcome(st, success(), 3, NOW + timedelta(days=1))
    assert st['status'] == 'ok' and st['consecutive_failures'] == 0 and st['first_failure_at'] is None
    assert st['next_retry_at'] is None and st['last_error'] is None and ev == ['recovered']
    assert st['last_new_article_at'] == NOW + timedelta(days=1)


def test_a_success_without_new_article_does_not_move_the_last_article_date():
    st = dict(h.new_state(), last_new_article_at=NOW - timedelta(days=10))
    st, _ = h.apply_outcome(st, success(), 0, NOW)
    assert st['last_new_article_at'] == NOW - timedelta(days=10) and st['last_success_at'] == NOW


def test_continuous_failure_for_14_days_disables_the_feed_with_its_reason():
    st = h.new_state()
    st, _ = h.apply_outcome(st, fail('http_404', 404), 0, NOW)
    st, ev = h.apply_outcome(st, fail('http_404', 404), 0, NOW + timedelta(days=13, hours=23))
    assert st['status'] != 'auto_disabled' and ev != ['auto_disabled']
    st, ev = h.apply_outcome(st, fail('http_404', 404), 0, NOW + timedelta(days=14))
    assert st['status'] == 'auto_disabled' and ev == ['auto_disabled']
    assert '14 jours' in st['disabled_reason'] and 'http_404' in st['disabled_reason']
    assert st['auto_disabled_at'] == NOW + timedelta(days=14)


def test_an_intermittent_feed_is_never_disabled():
    """Une panne de quelques jours, puis un succès : le compteur de 14 jours repart de zéro."""
    st, _ = run(h.new_state(), [fail()] * 40, step=timedelta(hours=8))                # ≈ 13 jours de pannes
    assert st['status'] == 'quarantined'
    st, _ = h.apply_outcome(st, success(), 0, NOW + timedelta(days=14))
    st, ev = run(st, [fail()] * 40, start=NOW + timedelta(days=14, hours=2), step=timedelta(hours=8))
    assert st['status'] == 'quarantined' and 'auto_disabled' not in sum(ev, [])


def test_a_disabled_feed_is_not_collected_but_probed_weekly_and_never_reenabled_alone():
    st = dict(h.new_state(), status='auto_disabled', auto_disabled_at=NOW, next_retry_at=NOW + timedelta(days=7))
    assert not h.is_due(st, NOW + timedelta(days=30)), 'la collecte ordinaire ne le touche plus'
    assert not h.probe_due(st, NOW + timedelta(days=6)) and h.probe_due(st, NOW + timedelta(days=7))
    st2, ev = h.apply_outcome(st, success(), 0, NOW + timedelta(days=7))
    assert st2['status'] == 'auto_disabled' and st2['recovered_at'] and ev == ['recovered']
    again, ev = h.apply_outcome(st2, success(), 0, NOW + timedelta(days=14))
    assert ev == [], 'signalé une seule fois'
    down, _ = h.apply_outcome(again, fail(), 0, NOW + timedelta(days=21))
    assert down['recovered_at'] is None and down['status'] == 'auto_disabled'


def test_silent_means_answering_but_no_new_article_for_90_days():
    ok = dict(h.new_state(), last_new_article_at=NOW - timedelta(days=100))
    assert h.silent_days(ok, NOW) == 100
    assert h.silent_days(dict(ok, last_new_article_at=NOW - timedelta(days=89)), NOW) is None
    assert h.silent_days(dict(ok, last_new_article_at=None), NOW) is None, 'inconnu : on ne conclut pas'
    assert h.silent_days(dict(ok, status='quarantined'), NOW) is None, 'un flux en panne n\'est pas « muet »'


# ── Enregistrement et vue d'ensemble ─────────────────────────────────────────

class Db:
    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


@pytest.fixture
def db(tmp_path):
    h._state_table_ready = False
    d = Db(str(tmp_path / 'rss.db'))
    conn = d.get_connection()
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, feed_url TEXT, created_at TIMESTAMP)")
    conn.commit()
    conn.close()
    yield d
    h._state_table_ready = False


def test_state_round_trips_through_the_database(db):
    st = dict(h.new_state(), status='quarantined', consecutive_failures=4, first_failure_at=NOW - timedelta(days=2),
              last_error='timeout', last_http_status=None, next_retry_at=NOW + timedelta(hours=24))
    h.save_state(db, 'http://a', st)
    h.save_state(db, 'http://a', dict(st, consecutive_failures=5))             # mise à jour, pas de doublon
    loaded = h.load_states(db)
    assert list(loaded) == ['http://a']
    assert loaded['http://a']['consecutive_failures'] == 5 and loaded['http://a']['status'] == 'quarantined'
    assert loaded['http://a']['next_retry_at'] == NOW + timedelta(hours=24)
    assert loaded['http://a']['first_failure_at'] == NOW - timedelta(days=2)


def test_an_unreadable_state_table_never_blocks_the_collection():
    class Broken:
        def get_connection(self):
            raise RuntimeError('base indisponible')
    h._state_table_ready = False
    assert h.load_states(Broken()) == {}


def test_last_article_dates_come_from_the_articles_table_and_only_move_forward(db):
    conn = db.get_connection()
    conn.executemany("INSERT INTO articles (feed_url, created_at) VALUES (?, ?)",
                     [('http://a', '2026-07-01 10:00:00'), ('http://a', '2026-08-01 10:00:00'), ('http://b', '2026-09-01 10:00:00')])
    conn.commit()
    conn.close()
    h.save_state(db, 'http://b', dict(h.new_state(), last_new_article_at=datetime(2026, 9, 20)))
    assert h.refresh_last_articles(db) == 1, 'b a déjà une date plus récente : seul a est mis à jour'
    states = h.load_states(db)
    assert states['http://a']['last_new_article_at'] == datetime(2026, 8, 1, 10)
    assert states['http://b']['last_new_article_at'] == datetime(2026, 9, 20)


def test_summary_lists_health_silent_feeds_and_deletion_candidates():
    feeds = [{'id': i, 'url': 'http://%d' % i, 'name': 'f%d' % i, 'enabled': e, 'is_default': False}
             for i, e in enumerate([True, True, True, True, False, True], 1)]
    old_off = NOW - timedelta(days=120)
    states = {
        'http://1': dict(h.new_state(), last_new_article_at=NOW - timedelta(days=2)),                                       # sain
        'http://2': dict(h.new_state(), last_new_article_at=NOW - timedelta(days=200)),                                     # muet prolongé
        'http://3': dict(h.new_state(), status='quarantined', consecutive_failures=5, last_error='dns'),                     # en panne
        'http://4': dict(h.new_state(), status='auto_disabled', auto_disabled_at=old_off, last_error='http_404'),            # panne prolongée
        'http://6': dict(h.new_state(), status='auto_disabled', auto_disabled_at=old_off, recovered_at=NOW),                 # revenu
    }
    out = h.summary(feeds, states, NOW)
    rows = {r['id']: r for r in out['feeds']}
    assert rows[2]['silent_days'] == 200 and rows[2]['delete_candidate'] == 'muet_prolonge'
    assert rows[4]['delete_candidate'] == 'panne_prolongee'
    assert rows[6]['delete_candidate'] is None and rows[6]['recovered'] is True, 'un flux revenu n\'est pas supprimé'
    assert rows[1]['delete_candidate'] is None and rows[1]['silent_days'] is None
    assert rows[5]['status'] == 'ok' and rows[5]['enabled'] is False
    t = out['totals']
    assert (t['ok'], t['quarantined'], t['auto_disabled'], t['disabled_by_hand']) == (2, 1, 2, 1)
    assert t['silent'] == 1 and t['delete_candidates'] == 2 and t['recovered'] == 1
    assert out['thresholds']['disable_after_days'] == h.DISABLE_AFTER_DAYS


# ── Branchement dans RSSManager.update_feeds ─────────────────────────────────

@pytest.fixture
def manager(monkeypatch, db):
    """RSSManager importé à plat (comme en production) avec des doublures pour la base et l'analyse thématique."""
    flask_dir = str(Path(h.__file__).parent)
    monkeypatch.syspath_prepend(flask_dir)
    for name, attr in (('database', 'DatabaseManager'), ('theme_analyzer', 'ThemeAnalyzer')):
        mod = types.ModuleType(name)
        setattr(mod, attr, type(attr, (), {'__init__': lambda self, *a, **k: None}))
        monkeypatch.setitem(sys.modules, name, mod)
    sys.modules.pop('rss_manager', None)
    rm = importlib.import_module('rss_manager')

    class FakeDb(Db):
        feeds = []
        disabled = []

        def get_rss_feeds(self, enabled_only=False):
            return list(self.feeds)

        def update_rss_feed(self, feed_id, **kw):
            self.disabled.append((feed_id, kw))
            for f in self.feeds:
                if f['id'] == feed_id:
                    f.update(kw)
            return True

    fake = FakeDb(db.path)
    fake.feeds = [{'id': 1, 'url': 'http://ok', 'name': 'ok', 'enabled': True, 'is_default': False},
                  {'id': 2, 'url': 'http://dead', 'name': 'dead', 'enabled': True, 'is_default': False}]
    fake.disabled = []
    mgr = rm.RSSManager(fake)
    mgr.process_article = lambda article, url: 1                 # l'analyse thématique n'est pas ce qu'on teste
    asked = []

    def fetch_many(urls, workers=8, fetch=None):
        asked.append(list(urls))
        return {u: (h.FetchResult(url=u, ok=True, outcome='ok', entries=[types.SimpleNamespace(title='t', link='l', summary='s')])
                    if u == 'http://ok' else h.FetchResult(url=u, ok=False, outcome='timeout', error='délai')) for u in urls}
    monkeypatch.setattr(h, 'fetch_many', fetch_many)
    mgr.asked = asked
    yield mgr
    sys.modules.pop('rss_manager', None)


URLS = ['http://ok', 'http://dead']


def test_update_feeds_records_health_and_counts_failures(manager):
    r = manager.update_feeds(URLS)
    assert r['new_articles'] == 1 and r['failed'] == 1 and r['skipped'] == 0 and 'http://dead' in r['errors'][0]
    states = h.load_states(manager.db_manager)
    assert states['http://ok']['status'] == 'ok' and states['http://ok']['last_new_article_at'] is not None
    assert states['http://dead']['status'] == 'degraded' and states['http://dead']['last_error'].startswith('timeout')


def test_a_dead_feed_is_quarantined_then_skipped_without_being_fetched(manager):
    for _ in range(3):
        manager.update_feeds(URLS)
    assert h.load_states(manager.db_manager)['http://dead']['status'] == 'quarantined'
    manager.asked.clear()
    r = manager.update_feeds(URLS)
    assert r['skipped'] == 1 and manager.asked == [['http://ok']], 'la source morte ne coûte plus rien'
    manager.asked.clear()
    r = manager.update_feeds(URLS, force=True)
    # force interroge tout ; l'ordre suit désormais l'ancienneté du dernier essai (collecte par paquets, 17/12/2026)
    assert len(manager.asked) == 1 and sorted(manager.asked[0]) == sorted(URLS) and r['skipped'] == 0, 'force interroge tout'


def test_a_feed_failing_for_14_days_is_disabled_in_the_feed_list(manager):
    h.save_state(manager.db_manager, 'http://dead', dict(h.new_state(), status='quarantined', consecutive_failures=60,
                 first_failure_at=h.utc_now() - timedelta(days=15), next_retry_at=h.utc_now() - timedelta(minutes=1)))
    r = manager.update_feeds(URLS)
    assert r['auto_disabled'] == ['http://dead']
    assert manager.db_manager.disabled == [(2, {'enabled': False})]
    st = h.load_states(manager.db_manager)['http://dead']
    assert st['status'] == 'auto_disabled' and st['disabled_reason']


def test_a_feed_reenabled_by_hand_starts_again_from_a_clean_state(manager):
    h.save_state(manager.db_manager, 'http://ok', dict(h.new_state(), status='auto_disabled', auto_disabled_at=h.utc_now() - timedelta(days=30),
                 disabled_reason='en échec depuis 14 jours (timeout)', next_retry_at=h.utc_now() + timedelta(days=5)))
    r = manager.update_feeds(URLS)                     # le flux est coché « actif » dans la liste : l'administrateur l'a réactivé
    assert r['skipped'] == 0 and r['new_articles'] == 1
    assert h.load_states(manager.db_manager)['http://ok']['status'] == 'ok'


def test_a_health_tracking_failure_never_breaks_the_collection(manager, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('base de suivi en panne')
    monkeypatch.setattr(h, 'save_state', boom)
    r = manager.update_feeds(URLS)
    assert r['new_articles'] == 1 and r['failed'] == 1


# ── Collecte par paquets, budget de temps, flux les plus anciens d'abord (audit fonctionnel du 17/12/2026, lot 2) ──
# Relevé A15 du 16/12 : 24 passages sur 24 tués à la limite de 1 800 s. Tout était téléchargé d'abord puis traité dans
# le même ordre à chaque passage : les flux de la fin de la liste risquaient de n'être jamais lus.

class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _timed_fetch(manager, monkeypatch, clock, seconds_per_chunk):
    asked = manager.asked

    def fetch_many(urls, workers=8, fetch=None):
        asked.append(list(urls))
        clock.t += seconds_per_chunk
        return {u: h.FetchResult(url=u, ok=False, outcome='timeout', error='délai') for u in urls}
    monkeypatch.setattr(h, 'fetch_many', fetch_many)


def test_feeds_are_processed_oldest_attempt_first_never_attempted_at_the_head(manager):
    now = h.utc_now()
    h.save_state(manager.db_manager, 'http://a', dict(h.new_state(), last_attempt_at=now - timedelta(hours=1)))
    h.save_state(manager.db_manager, 'http://c', dict(h.new_state(), last_attempt_at=now - timedelta(hours=5)))
    manager.update_feeds(['http://a', 'http://b', 'http://c'], chunk_size=1)
    assert manager.asked == [['http://b'], ['http://c'], ['http://a']]


def test_no_chunk_starts_once_the_budget_is_spent_and_the_rest_is_reported(manager, monkeypatch):
    clock = _Clock()
    _timed_fetch(manager, monkeypatch, clock, seconds_per_chunk=50)
    urls = [f'http://f{i}' for i in range(5)]
    r = manager.update_feeds(urls, budget_s=120, chunk_size=1, clock=clock)
    assert len(manager.asked) == 3                    # paquets commencés à 0, 50 et 100 s ; pas à 150 s
    assert r['due'] == 5 and r['processed'] == 3 and r['deferred'] == 2
    states = h.load_states(manager.db_manager)
    assert sorted(u for u in urls if u in states) == sorted(sum(manager.asked, []))   # état consigné pour les traités seuls


def test_feeds_deferred_by_the_budget_come_first_at_the_next_pass_and_all_are_read(manager, monkeypatch):
    urls = [f'http://f{i}' for i in range(6)]
    seen = []
    for _ in range(3):                                # 2 paquets d'un flux par passage
        clock = _Clock()
        _timed_fetch(manager, monkeypatch, clock, seconds_per_chunk=50)
        manager.asked.clear()
        r = manager.update_feeds(urls, budget_s=60, chunk_size=1, clock=clock)
        assert r['processed'] == 2 and r['deferred'] == 4
        seen.append(sum(manager.asked, []))
    assert sorted(sum(seen, [])) == sorted(urls), 'en trois passages, chaque flux a été lu une fois'


def test_without_a_budget_every_due_feed_is_processed(manager, monkeypatch):
    clock = _Clock()
    _timed_fetch(manager, monkeypatch, clock, seconds_per_chunk=10_000)
    r = manager.update_feeds([f'http://f{i}' for i in range(4)], chunk_size=2, clock=clock)
    assert r['processed'] == 4 and r['deferred'] == 0 and len(manager.asked) == 2


def test_the_task_gives_a_budget_under_its_soft_limit_and_reports_an_incomplete_pass(monkeypatch):
    from flask import Flask as _Flask
    import Flask.tasks.scheduled_tasks as st
    calls = []

    class _Db:
        def get_rss_feeds(self, enabled_only=False):
            return [{'url': f'http://f{i}'} for i in range(10)]

    class _Rss:
        db_manager = _Db()

        def update_feeds(self, urls, **kw):
            calls.append(kw)
            return {'new_articles': 3, 'failed': 1, 'skipped': 0, 'auto_disabled': [], 'due': 10, 'processed': 6,
                    'deferred': 4}

    app = _Flask('rss_task_test')
    app.config['RSS_MANAGER'] = _Rss()
    monkeypatch.setattr(st, '_get_app', lambda: app)
    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    out = st.fetch_rss_auto()
    assert calls == [{'budget_s': st.RSS_PASS_BUDGET_S, 'deadline_s': st.RSS_PASS_DEADLINE_S}]
    assert st.RSS_PASS_BUDGET_S + 400 <= 1500          # le dernier paquet (≤ 400 s) tient sous la limite souple
    # Lot 5 (20/12/2026) : le journal du 19/12 a démenti « le dernier paquet ≤ 400 s » (un paquet traité en 1 674 s).
    # L'échéance borne le traitement article par article, avant la limite souple, avec une marge pour l'article en cours.
    assert st.RSS_PASS_BUDGET_S < st.RSS_PASS_DEADLINE_S <= 1500 - 60
    assert out['success'] is True and out['complete'] is False
    assert out['feeds_due'] == 10 and out['feeds_processed'] == 6 and out['feeds_deferred'] == 4


# ── Sites qui refusent l'accès, pages de contrôle, flux annoncé par une page HTML ──

@pytest.mark.parametrize('outcome,kind', [
    ('ok', 'ok'), ('http_403', 'blocked'), ('http_401', 'blocked'), ('http_429', 'blocked'), ('blocked_page', 'blocked'),
    ('http_404', 'gone'), ('http_410', 'gone'), ('http_500', 'server_error'), ('http_503', 'server_error'),
    ('dns', 'network'), ('timeout', 'network'), ('ssl', 'network'), ('connection', 'network'),
    ('not_a_feed', 'not_a_feed'), ('http_418', 'client_error'),
    ('http_403: HTTP 403 — détail', 'blocked'), ('timeout: délai total dépassé', 'network'), (None, None), ('', None),
])
def test_outcomes_are_grouped_into_kinds_and_stored_errors_are_read_back(outcome, kind):
    assert h.kind_of(outcome) == kind


def test_a_bot_challenge_page_is_blocked_not_a_dead_feed():
    page = b"<html><head><title>Just a moment...</title></head><body>Enable JavaScript and cookies to continue</body></html>"
    r = h.fetch_feed('http://f', get=getter(Resp(200, [page])))
    assert not r.ok and r.outcome == 'blocked_page' and h.kind_of(r.outcome) == 'blocked'


HTML_WITH_FEED = (b'<html><head><title>Accueil</title><link rel="stylesheet" href="/s.css">'
                  b'<link rel="alternate" type="application/rss+xml" title="Flux" href="/rss/une.xml"></head><body>Bonjour</body></html>')


def test_an_html_page_announcing_its_feed_gives_the_discovered_url():
    r = h.fetch_feed('https://exemple.org/actualites', get=getter(Resp(200, [HTML_WITH_FEED])))
    assert not r.ok and r.outcome == 'not_a_feed'
    assert r.suggested_url == 'https://exemple.org/rss/une.xml', 'adresse relative résolue sur celle de la page'
    assert 'https://exemple.org/rss/une.xml' in r.error


def test_an_html_page_without_feed_gives_no_suggestion():
    r = h.fetch_feed('http://f', get=getter(Resp(200, [HTML])))
    assert r.outcome == 'not_a_feed' and r.suggested_url is None


@pytest.mark.parametrize('html,expected', [
    ("<link rel='alternate' type='application/atom+xml' href='https://x.org/atom'>", 'https://x.org/atom'),
    ('<LINK REL="Alternate" TYPE="application/RSS+xml" HREF="feed/">', 'https://base.org/dir/feed/'),
    ('<link rel="alternate" type="text/html" hreflang="en" href="/en/">', None),
    ('<link rel="alternate stylesheet" type="application/rss+xml" href="/a.xml">', '/a.xml'.replace('/a.xml', 'https://base.org/a.xml')),
    ('<link rel="canonical" href="/x">', None), ('', None),
])
def test_feed_autodiscovery(html, expected):
    assert h.discover_feed_url(html, 'https://base.org/dir/page') == expected


def test_a_feed_refused_by_the_site_is_quarantined_but_never_disabled():
    """Vivant mais fermé à ce serveur : un essai par semaine au plus, jamais passé en inactif."""
    st, _ = run(h.new_state(), [fail('http_403', 403)] * 3)
    assert st['status'] == 'quarantined'
    st, ev = h.apply_outcome(st, fail('http_403', 403), 0, NOW + timedelta(days=30))
    assert st['status'] == 'quarantined' and ev == [] and st['auto_disabled_at'] is None
    assert st['next_retry_at'] <= NOW + timedelta(days=30) + timedelta(hours=h.BACKOFF_HOURS[-1])


def test_the_refusal_rule_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(h, 'AUTO_DISABLE_BLOCKED', True)
    st, _ = h.apply_outcome(h.new_state(), fail('http_403', 403), 0, NOW)
    st, ev = h.apply_outcome(st, fail('http_403', 403), 0, NOW + timedelta(days=15))
    assert st['status'] == 'auto_disabled' and ev == ['auto_disabled']


def test_a_dead_feed_is_still_disabled_after_14_days_unlike_a_refused_one():
    st, _ = h.apply_outcome(h.new_state(), fail('http_404', 404), 0, NOW)
    st, ev = h.apply_outcome(st, fail('http_404', 404), 0, NOW + timedelta(days=15))
    assert st['status'] == 'auto_disabled' and ev == ['auto_disabled']


def test_a_refused_feed_is_never_a_deletion_candidate_and_is_counted_apart():
    feeds = [{'id': 1, 'url': 'http://refuse', 'name': 'refuse', 'enabled': True, 'is_default': False},
             {'id': 2, 'url': 'http://mort', 'name': 'mort', 'enabled': False, 'is_default': False},
             {'id': 3, 'url': 'http://refuse-desactive', 'name': 'refuse2', 'enabled': False, 'is_default': False}]
    old = NOW - timedelta(days=200)
    states = {
        'http://refuse': dict(h.new_state(), status='quarantined', consecutive_failures=9, last_error='http_403', first_failure_at=old),
        'http://mort': dict(h.new_state(), status='auto_disabled', auto_disabled_at=old, last_error='http_404'),
        'http://refuse-desactive': dict(h.new_state(), status='auto_disabled', auto_disabled_at=old, last_error='blocked_page'),
    }
    out = h.summary(feeds, states, NOW)
    rows = {r['id']: r for r in out['feeds']}
    assert rows[1]['kind'] == 'blocked' and rows[1]['delete_candidate'] is None
    assert rows[2]['kind'] == 'gone' and rows[2]['delete_candidate'] == 'panne_prolongee'
    assert rows[3]['delete_candidate'] is None, 'même désactivé à la main puis laissé en l\'état : on ne propose pas de supprimer un site vivant'
    assert out['totals']['blocked'] == 1 and out['thresholds']['auto_disable_blocked'] is False


# ── Politesse envers un même site ────────────────────────────────────────────

def test_never_two_simultaneous_requests_to_the_same_site_and_a_minimum_gap(monkeypatch):
    monkeypatch.setattr(h, 'HOST_MIN_INTERVAL', 0.05)
    import threading
    lock, running, peak, starts = threading.Lock(), {}, {}, {}

    def fetch(url):
        host = h._host(url)
        with lock:
            running[host] = running.get(host, 0) + 1
            peak[host] = max(peak.get(host, 0), running[host])
            starts.setdefault(host, []).append(time.monotonic())
        time.sleep(0.03)
        with lock:
            running[host] -= 1
        return h.FetchResult(url=url, ok=True, outcome='ok')

    urls = ['http://a.org/%d' % i for i in range(5)] + ['http://b.org/%d' % i for i in range(5)] + ['http://c%d.org/' % i for i in range(6)]
    out = h.fetch_many(urls, workers=8, fetch=fetch)
    assert set(out) == set(urls) and all(r.ok for r in out.values())
    assert peak['a.org'] == 1 and peak['b.org'] == 1, 'jamais deux requêtes simultanées vers un même site'
    gaps = [b - a for a, b in zip(starts['a.org'], starts['a.org'][1:])]
    assert min(gaps) >= 0.05 + 0.03 - 0.01, 'écart minimal entre deux requêtes vers un même site (durée de la requête comprise)'


def test_feeds_of_the_same_site_are_spread_out_not_submitted_back_to_back():
    urls = ['http://a.org/1', 'http://a.org/2', 'http://a.org/3', 'http://b.org/1', 'http://c.org/1', 'http://b.org/2']
    ordered = h._spread_by_host(urls)
    assert sorted(ordered) == sorted(urls)
    assert [h._host(u) for u in ordered[:3]] == ['a.org', 'b.org', 'c.org'], 'un premier tour avec un flux par site'
    assert not any(h._host(a) == h._host(b) for a, b in zip(ordered, ordered[1:]) if h._host(a) in ('a.org',)), 'les flux de a.org ne se suivent pas'


def test_politeness_does_not_serialise_distinct_sites(monkeypatch):
    monkeypatch.setattr(h, 'HOST_MIN_INTERVAL', 1.0)
    t0 = time.monotonic()
    h.fetch_many(['http://s%d.org/' % i for i in range(16)], workers=8,
                 fetch=lambda u: (time.sleep(0.1), h.FetchResult(url=u, ok=True, outcome='ok'))[1])
    assert time.monotonic() - t0 < 0.5, '16 sites distincts à 8 en parallèle : deux vagues de 0,1 s'


# ── Chercher le vrai flux d'un site ──────────────────────────────────────────

def _fake_site(feeds, announced=None, sleep=0.0):
    """`fetch` factice : `feeds` = {adresse: titre du premier article}. Les autres adresses répondent 404 ; `announced` est le
    flux annoncé par la page enregistrée."""
    calls = []

    def fetch(url, *a, **k):
        calls.append(url)
        if sleep:
            time.sleep(sleep)
        if url in feeds:
            return h.FetchResult(url=url, ok=True, outcome='ok', http_status=200, entries=[{'title': feeds[url]}, {'title': 'autre'}])
        return h.FetchResult(url=url, ok=False, outcome='http_404', http_status=404, suggested_url=announced if url == PAGE else None)
    fetch.calls = calls
    return fetch


PAGE = 'https://www.journal.example/topics/geopolitics/'


def test_candidate_urls_try_next_to_the_page_then_at_the_site_root_without_the_page_itself():
    c = h.candidate_urls(PAGE)
    assert c[0] == 'https://www.journal.example/topics/geopolitics/feed/'
    assert 'https://www.journal.example/rss.xml' in c and PAGE not in c and len(c) == len(set(c))
    assert h.candidate_urls('https://x.example/')[0] == 'https://x.example/feed/', 'page d\'accueil : racine seulement'


@pytest.mark.parametrize('url,ok', [
    ('https://www.lemonde.fr/rss/une.xml', True), ('http://exemple.org/feed', True),
    ('ftp://exemple.org/feed', False), ('file:///etc/passwd', False), ('javascript:alert(1)', False), ('', False), (None, False),
    ('http://localhost/feed', False), ('http://127.0.0.1:5000/feed', False), ('http://10.0.0.5/feed', False),
    ('http://192.168.1.1/rss', False), ('http://169.254.169.254/latest/meta-data/', False), ('http://[::1]/rss', False),
    ('http://serveur.local/rss', False), ('https://8.8.8.8/rss', True),
])
def test_only_public_http_addresses_are_downloadable(url, ok):
    assert h.is_public_http_url(url) is ok


def test_suggestions_start_with_the_feed_announced_by_the_page_and_carry_a_sample_title():
    ann = 'https://www.journal.example/topics/geopolitics/rss.xml'
    fetch = _fake_site({ann: 'Sanctions : le nouveau manuel', 'https://www.journal.example/rss.xml': 'Une du jour'}, announced=ann)
    out = h.suggest_feed_urls(PAGE, fetch=fetch)
    assert [x['url'] for x in out['suggestions']][:2] == [ann, 'https://www.journal.example/rss.xml']
    first = out['suggestions'][0]
    assert first['source'] == 'annoncé par la page' and first['entries'] == 2 and first['sample_title'] == 'Sanctions : le nouveau manuel'
    assert out['original']['outcome'] == 'http_404' and out['host_changes'] == []


def test_only_feeds_with_at_least_one_article_are_suggested():
    empty = 'https://www.journal.example/topics/geopolitics/feed/'
    def fetch(url, *a, **k):
        if url == empty:
            return h.FetchResult(url=url, ok=True, outcome='ok', entries=[])
        return h.FetchResult(url=url, ok=False, outcome='not_a_feed')
    out = h.suggest_feed_urls(PAGE, fetch=fetch)
    assert out['suggestions'] == [] and out['tested'] > 3, 'un flux vide ou une page HTML ne sont pas des propositions'


def test_a_feed_on_another_host_is_proposed_but_flagged():
    other = 'https://cafemom.example/feed/'

    def fetch(url, *a, **k):
        if url == other:
            return h.FetchResult(url=url, ok=True, outcome='ok', entries=[{'title': 'Top 10 mom hacks'}])
        return h.FetchResult(url=url, ok=False, outcome='not_a_feed', suggested_url=other if url == 'https://warisboring.example/' else None)
    out = h.suggest_feed_urls('https://warisboring.example/', fetch=fetch)
    assert [x['url'] for x in out['suggestions']] == [other] and out['host_changes'] == [other]


def test_suggestions_never_download_a_private_address_even_if_a_page_announces_it():
    internal = 'http://169.254.169.254/latest/meta-data/'
    fetch = _fake_site({internal: 'secret'}, announced=internal)
    out = h.suggest_feed_urls(PAGE, fetch=fetch)
    assert out['suggestions'] == [] and internal not in fetch.calls


def test_the_search_stops_after_three_proposals_and_respects_its_time_budget():
    everything = {u: 't' for u in h.candidate_urls(PAGE)}
    fetch = _fake_site(everything)
    out = h.suggest_feed_urls(PAGE, fetch=fetch)
    assert len(out['suggestions']) == 3 and len(fetch.calls) == 1 + out['tested'] and out['tested'] == 3
    slow = _fake_site({}, sleep=0.05)
    out = h.suggest_feed_urls(PAGE, fetch=slow, budget=0.12)
    assert out['suggestions'] == [] and out['tested'] < len(h.candidate_urls(PAGE)), 'le budget borne la recherche'


# ── Échéance de traitement et limite souple (audit fonctionnel du 20/12/2026, lot 5) ─────────────────────────────────
# Journal du 19/12 : un seul paquet de 64 flux traité en 1 534 à 1 674 s, 10 passages sur 12 tués à 1 800 s. Le budget
# n'était contrôlé qu'entre deux paquets, et la limite souple de Celery était avalée article par article (`except
# Exception` de process_article, save_article et de l'analyse de sentiment).

def _fetch_with_articles(manager, monkeypatch, per_feed=3):
    def fetch_many(urls, workers=8, fetch=None):
        manager.asked.append(list(urls))
        return {u: h.FetchResult(url=u, ok=True, outcome='ok',
                                 entries=[types.SimpleNamespace(title=f't{i}', link=f'{u}/{i}', summary='s')
                                          for i in range(per_feed)]) for u in urls}
    monkeypatch.setattr(h, 'fetch_many', fetch_many)


def test_processing_stops_at_the_deadline_in_the_middle_of_a_chunk(manager, monkeypatch):
    clock = _Clock()
    _fetch_with_articles(manager, monkeypatch, per_feed=3)

    def slow_article(article, url):
        clock.t += 10                                  # 10 s par article
        return 1
    manager.process_article = slow_article
    urls = [f'http://f{i}' for i in range(4)]
    r = manager.update_feeds(urls, chunk_size=4, deadline_s=65, clock=clock)
    # f0 : 0 → 30 s ; f1 : 30 → 60 s ; f2 commence à 60 s, un article, puis l'échéance (70 s ≥ 65 s) l'interrompt
    assert len(manager.asked) == 1                     # un seul paquet, interrompu en son milieu
    assert r['processed'] == 2 and r['deferred'] == 2 and r['stopped'] == 'échéance'
    assert r['new_articles'] == 7
    states = h.load_states(manager.db_manager)
    assert sorted(u for u in urls if u in states) == ['http://f0', 'http://f1']   # le flux interrompu n'est pas consigné


def test_a_soft_time_limit_ends_the_pass_cleanly_and_the_feed_comes_back_first(manager, monkeypatch):
    rm = sys.modules['rss_manager']
    _fetch_with_articles(manager, monkeypatch, per_feed=2)

    def article(article, url):
        if url == 'http://f1':
            raise rm.SoftTimeLimitExceeded()
        return 1
    manager.process_article = article
    urls = [f'http://f{i}' for i in range(3)]
    r = manager.update_feeds(urls, chunk_size=3)
    assert r['processed'] == 1 and r['deferred'] == 2 and r['stopped'] == 'limite souple'
    assert 'http://f1' not in h.load_states(manager.db_manager)


def test_process_article_and_sentiment_let_the_soft_time_limit_through(manager):
    rm = sys.modules['rss_manager']
    real = type(manager)(manager.db_manager)

    def boom(*a, **k):
        raise rm.SoftTimeLimitExceeded()
    real.save_article = boom
    with pytest.raises(rm.SoftTimeLimitExceeded):
        real.process_article({'title': 't', 'link': 'l'}, 'http://f')

    class _Analyzer:
        def analyze_sentiment_with_score(self, text):
            raise rm.SoftTimeLimitExceeded()
    with_roberta = type(manager)(manager.db_manager, sentiment_analyzer=_Analyzer())
    with pytest.raises(rm.SoftTimeLimitExceeded):
        with_roberta.analyze_article_sentiment('titre', 'texte')


def test_save_article_rolls_back_and_lets_the_soft_time_limit_through(manager):
    rm = sys.modules['rss_manager']
    log = []

    class _Cursor:
        rowcount, lastrowid = 0, None

        def execute(self, sql, params=()):
            log.append(sql.split()[0])

        def fetchone(self):
            return None                                # lien inconnu : l'article est nouveau

    class _Conn:
        def cursor(self):
            return _Cursor()

        def commit(self):
            log.append('commit')

        def rollback(self):
            log.append('rollback')

        def close(self):
            log.append('close')

    class _Db:
        def get_connection(self):
            return _Conn()

    class _Analyzer:
        def analyze_sentiment_with_score(self, text):
            raise rm.SoftTimeLimitExceeded()
    mgr = type(manager)(_Db(), sentiment_analyzer=_Analyzer())
    with pytest.raises(rm.SoftTimeLimitExceeded):
        mgr.save_article({'title': 't', 'link': 'http://x/1', 'content': 'c'}, 'http://f')
    assert log == ['SELECT', 'rollback', 'close']      # rien d'inséré, la transaction est annulée
