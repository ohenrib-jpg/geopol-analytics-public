"""Cache des réponses du réseau OSoME (audit OSoME, A5).

Avant : la page `/osome` reconstruisait le réseau complet quatre fois par chargement (réseau, influenceurs, patterns, flux),
et chaque ouverture ou clic sur ↺ recommençait. Désormais la réponse est gardée jusqu'à la fin de la prochaine analyse.
"""

import pytest

from Flask import osome_cache as oc
from Flask import osome_pipeline as op
from Flask.osome_analyzer import OSoMEAnalyzer
from .test_pipeline import Db, add_post
from .test_routes import FakeAnalyzer, _app

from datetime import timedelta
from unittest.mock import MagicMock


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def incr(self, key):
        self.store[key] = int(self.store.get(key, 0)) + 1
        return self.store[key]


@pytest.fixture
def redis(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(oc, '_redis_down_until', 0.0)
    monkeypatch.setattr(oc, '_redis', lambda: r)
    return r


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ── ResponseCache ────────────────────────────────────────────────────────────

def test_a_response_is_reused_until_the_version_changes():
    cache = oc.ResponseCache(ttl=600, clock=Clock())
    cache.put(('general', 7), 3, {'x': 1})
    assert cache.get(('general', 7), 3)[0] == {'x': 1}
    assert cache.get(('general', 7), 4) is None, 'une analyse a enregistré des propagations : la réponse est périmée'
    assert cache.get(('general', 7), 3) is None, 'et elle a été retirée'
    assert cache.hits == 1 and cache.misses == 2


def test_a_response_expires_after_its_ttl_even_with_the_same_version():
    clock = Clock()
    cache = oc.ResponseCache(ttl=600, clock=clock)
    cache.put('k', 1, 'v')
    clock.t += 599
    value, age = cache.get('k', 1)
    assert value == 'v' and age == 599
    clock.t += 2
    assert cache.get('k', 1) is None, 'les fenêtres de N jours glissent avec l\'heure'


def test_without_a_shared_version_only_a_short_ttl_applies():
    clock = Clock()
    cache = oc.ResponseCache(ttl=600, clock=clock)
    cache.put('k', None, 'v')
    clock.t += oc.NO_REDIS_TTL - 1
    assert cache.get('k', None)[0] == 'v'
    clock.t += 2
    assert cache.get('k', None) is None


def test_a_response_stored_without_version_is_never_served_once_a_version_is_known():
    cache = oc.ResponseCache(clock=Clock())
    cache.put('k', None, 'v')
    assert cache.get('k', 5) is None
    cache.put('k', 5, 'w')
    assert cache.get('k', None) is None, 'Redis indisponible maintenant : pas de certitude, on recalcule'


def test_the_cache_is_bounded_and_drops_the_least_recently_used():
    cache = oc.ResponseCache(max_entries=3, clock=Clock())
    for k in 'abc':
        cache.put(k, 1, k)
    cache.get('a', 1)                                   # « a » redevient récent
    cache.put('d', 1, 'd')
    assert cache.get('b', 1) is None and cache.get('a', 1) and cache.get('c', 1) and cache.get('d', 1) and len(cache) == 3


# ── Version partagée (Redis) ─────────────────────────────────────────────────

def test_version_counter_starts_at_zero_and_is_bumped(redis):
    assert oc.get_version() == 0
    assert oc.bump_version() == 1 and oc.bump_version() == 2 and oc.get_version() == 2


def test_an_unreachable_redis_gives_no_version_and_is_not_retried_at_once(monkeypatch):
    calls = []

    def boom():
        calls.append(1)
        return None
    monkeypatch.setattr(oc, '_redis_down_until', 0.0)
    monkeypatch.setattr('Flask.utils.redis_cache.redis_conn', boom)
    assert oc.get_version() is None and oc.bump_version() is None
    assert len(calls) == 1, 'une tentative de connexion coûte plusieurs secondes : on ne la refait pas à chaque requête'


def test_a_redis_error_never_breaks_the_caller():
    class Broken:
        def get(self, k):
            raise RuntimeError('connexion perdue')

        def incr(self, k):
            raise RuntimeError('connexion perdue')
    assert oc.get_version(Broken()) is None and oc.bump_version(Broken()) is None


# ── Route /network ───────────────────────────────────────────────────────────

@pytest.fixture
def analyzer():
    return FakeAnalyzer()


@pytest.fixture
def client(analyzer, tmp_path, redis):
    ctx = MagicMock()
    ctx.db_manager = Db(str(tmp_path / 'osome.db'))
    ctx.osome_analyzer = analyzer
    ctx.osome_scheduler = None
    return _app(ctx).test_client()


def _net(client, **body):
    return client.post('/api/osome/network', json=dict({'days': 7}, **body)).get_json()['network']


def test_second_consultation_is_served_from_the_cache_without_recomputing(client, analyzer):
    first = _net(client, max_nodes=800)
    second = _net(client, max_nodes=800)
    assert len(analyzer.calls) == 1
    assert first['from_cache'] is False and second['from_cache'] is True and second['cache_age_seconds'] >= 0
    assert second['graph_data'] == first['graph_data'] and second['computed_at'] == first['computed_at']
    assert _net(client, max_nodes=800)['from_cache'] is True, 'le drapeau n\'altère pas la réponse mémorisée'


def test_each_topic_period_and_node_limit_has_its_own_entry(client, analyzer):
    _net(client)
    _net(client, days=30)
    _net(client, topic='economie')
    _net(client, max_nodes=100)
    assert len(analyzer.calls) == 4
    _net(client)
    _net(client, topic='economie')
    assert len(analyzer.calls) == 4


def test_topic_aliases_share_one_entry(client, analyzer):
    _net(client, topic='economy')
    assert _net(client, topic='economie')['from_cache'] is True and len(analyzer.calls) == 1


def test_persist_always_recomputes_and_never_reads_or_fills_the_cache(client, analyzer):
    _net(client, persist=True)
    _net(client, persist=True)
    assert len(analyzer.calls) == 2
    assert _net(client)['from_cache'] is False, 'persist n\'a rien mémorisé'


def test_an_analysis_that_saved_propagations_invalidates_the_cache(client, analyzer):
    _net(client)
    assert _net(client)['from_cache'] is True
    op.invalidate_network_cache(saved=5)
    assert _net(client)['from_cache'] is False and len(analyzer.calls) == 2


def test_a_failed_computation_is_not_cached(client, analyzer):
    real = analyzer.create_osome_network
    state = {'fail': True}

    def flaky(**kw):
        return {'success': False, 'error': 'base indisponible'} if state['fail'] else real(**kw)
    analyzer.create_osome_network = flaky
    assert client.post('/api/osome/network', json={}).status_code == 500
    state['fail'] = False
    answer = client.post('/api/osome/network', json={})
    assert answer.status_code == 200 and answer.get_json()['network']['from_cache'] is False


def test_without_redis_the_route_still_answers_and_caches_briefly(analyzer, tmp_path, monkeypatch):
    monkeypatch.setattr(oc, '_redis', lambda: None)
    ctx = MagicMock()
    ctx.db_manager = Db(str(tmp_path / 'osome.db'))
    ctx.osome_analyzer = analyzer
    ctx.osome_scheduler = None
    c = _app(ctx).test_client()
    assert c.post('/api/osome/network', json={}).status_code == 200
    assert c.post('/api/osome/network', json={}).get_json()['network']['from_cache'] is True and len(analyzer.calls) == 1


# ── Invalidation par le pipeline ─────────────────────────────────────────────

def test_invalidation_does_nothing_when_no_propagation_was_saved(redis):
    op.invalidate_network_cache(saved=0)
    assert oc.get_version() == 0
    op.invalidate_network_cache(saved=1)
    assert oc.get_version() == 1


@pytest.fixture
def pipe_db(tmp_path):
    op._state_table_ready = False
    d = Db(str(tmp_path / 'p.db'))
    conn = d.get_connection()
    conn.execute("""CREATE TABLE social_posts (id TEXT PRIMARY KEY, title TEXT, content TEXT, pub_date TIMESTAMP,
                    source TEXT, source_type TEXT, author TEXT, sentiment_score REAL, engagement TEXT, created_at TIMESTAMP)""")
    conn.execute("""CREATE TABLE social_propagation (propagation_id TEXT PRIMARY KEY, origin_post_id TEXT, node_post_id TEXT,
                    node_timestamp TIMESTAMP)""")
    conn.commit()
    conn.close()
    yield d
    op._state_table_ready = False


class _Det:
    def __init__(self, detect):
        self.detect = detect
        self.saved = 0

    def detect_propagation_chain(self, post, rss_themes=None):
        return {'node_post_id': post['id']} if self.detect else None

    def save_propagation(self, prop):
        self.saved += 1
        return True


def test_an_analysis_run_bumps_the_version_only_when_it_saved_something(pipe_db, redis, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    now = op.utc_now()
    add_post(pipe_db, 'a', now - timedelta(hours=2), now - timedelta(hours=1), 'copie')
    op.run_incremental(_Det(detect=False), pipe_db)
    assert oc.get_version() == 0
    add_post(pipe_db, 'b', now - timedelta(hours=1), now - timedelta(minutes=30), 'copie')
    out = op.run_incremental(_Det(detect=True), pipe_db)
    assert out['saved'] == 1 and oc.get_version() == 1


# ── Lecteurs en lecture seule (influenceurs, patterns, flux) ─────────────────

class _Analyzer(OSoMEAnalyzer):
    def __init__(self):
        super().__init__(db_manager=None)
        self.builds = 0
        self.ok = True

    def build_propagation_network(self, topic=None, days=7):
        self.builds += 1
        return {'success': self.ok, 'nodes': [{'id': 'a'}], 'edges': []}


def test_read_only_endpoints_share_one_network_build(redis):
    a = _Analyzer()
    for _ in range(4):                                  # influenceurs, patterns, flux, métriques
        assert a.build_propagation_network_cached(days=7)['success'] is True
    assert a.builds == 1
    a.build_propagation_network_cached(days=30)
    assert a.builds == 2
    oc.bump_version()
    a.build_propagation_network_cached(days=7)
    assert a.builds == 3


def test_a_failed_build_is_not_remembered(redis):
    a = _Analyzer()
    a.ok = False
    assert a.build_propagation_network_cached(days=7)['success'] is False
    a.ok = True
    assert a.build_propagation_network_cached(days=7)['success'] is True and a.builds == 2
