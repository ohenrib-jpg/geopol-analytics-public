"""Collecte sociale : enregistrement source par source (audit OSoME, C17).

Avant : tous les posts étaient enregistrés après la collecte complète. Un dépassement de la limite de temps de la
tâche (840 s) ne laissait rien en base, et le délai global de 300 s n'en était pas un (la sortie du `with` attendait
tous les threads, sources encore en file comprises, dont les posts étaient ensuite jetés).
"""

import contextlib
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip('celery')

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'Flask'))                # social_aggregator importe `database` à plat

SocialAggregator = pytest.importorskip('Flask.social_aggregator').SocialAggregator
from celery.exceptions import SoftTimeLimitExceeded     # noqa: E402

from Flask import osome_pipeline as op                  # noqa: E402
from Flask.tasks import social_tasks as st              # noqa: E402


def _post(name, n=0):
    return {'id': '%s_%d' % (name, n), 'title': 't', 'content': 'c', 'link': 'https://x/%s/%d' % (name, n),
            'pub_date': datetime.now(timezone.utc) - timedelta(minutes=5), 'source': name, 'source_type': 'reddit',
            'author': name, 'engagement': {}}


class FakeAgg(SocialAggregator):
    """Agrégateur sans réseau : chaque source est une entrée de `plan` {nom: (délai, nombre de posts | exception)}."""

    def __init__(self, plan, global_timeout=5, default_timeout=5):
        self.plan = plan
        self.started = []
        self.default_sources = [{'name': n, 'type': t, 'enabled': True}
                                for n, t in zip(plan, ['reddit', 'mastodon', 'gab', 'telegram', 'fourchan', 'hackernews',
                                                       'bluesky', 'nitter', 'weibo', 'vkontakte'])]
        self.FETCH_GLOBAL_TIMEOUT, self.FETCH_DEFAULT_TIMEOUT = global_timeout, default_timeout
        self.FETCH_SOURCE_TIMEOUTS = {}
        for attr in ('reddit', 'mastodon', 'gab', 'telegram', 'fourchan', 'hackernews', 'bluesky', 'nitter_robust', 'weibo', 'vkontakte'):
            setattr(self, '_fetch_from_' + attr, self._fetch)       # `nitter` passe par _fetch_from_nitter_robust

    def _fetch(self, source):
        self.started.append(source['name'])
        delay, result = self.plan[source['name']]
        time.sleep(delay)
        if isinstance(result, Exception):
            raise result
        return [_post(source['name'], i) for i in range(result)]


CUTOFF = datetime.now(timezone.utc) - timedelta(days=1)


# ── fetch_recent_posts ───────────────────────────────────────────────────────

def test_each_source_is_delivered_as_soon_as_it_answers_and_the_result_is_unchanged():
    agg = FakeAgg({'a': (0, 2), 'b': (0, 3)})
    delivered = []
    posts = agg.fetch_recent_posts(CUTOFF, on_source_done=lambda name, p: delivered.append((name, len(p))))
    assert sorted(delivered) == [('a', 2), ('b', 3)] and len(posts) == 5
    assert agg.last_fetch_report == {'sources_expected': 2, 'timed_out': [], 'seconds': agg.last_fetch_report['seconds']}


def test_without_callback_the_behaviour_is_the_same_as_before():
    assert len(FakeAgg({'a': (0, 2), 'b': (0, 1)}).fetch_recent_posts(CUTOFF)) == 3


def test_a_failing_source_does_not_cost_the_others():
    agg = FakeAgg({'a': (0, RuntimeError('503')), 'b': (0, 3)})
    delivered = []
    posts = agg.fetch_recent_posts(CUTOFF, on_source_done=lambda n, p: delivered.append(n))
    assert delivered == ['b'] and len(posts) == 3


def test_an_error_in_the_callback_is_logged_and_does_not_stop_the_collection():
    agg = FakeAgg({'a': (0, 1), 'b': (0, 1)})
    seen = []

    def cb(name, posts):
        seen.append(name)
        raise ValueError('base indisponible')
    assert len(agg.fetch_recent_posts(CUTOFF, on_source_done=cb)) == 2 and sorted(seen) == ['a', 'b']


def test_a_celery_time_limit_raised_in_the_callback_is_propagated():
    agg = FakeAgg({'a': (0, 1)})

    def cb(name, posts):
        raise SoftTimeLimitExceeded()
    with pytest.raises(SoftTimeLimitExceeded):
        agg.fetch_recent_posts(CUTOFF, on_source_done=cb)


def test_the_global_timeout_is_a_real_bound_and_queued_sources_never_start():
    """8 sources de 1,5 s pour 6 places, délai global 0,3 s : on repart au bout de ~0,3 s (et non ~3 s), sans lancer les 2 en file."""
    names = ['s%d' % i for i in range(8)]
    agg = FakeAgg({n: (1.5, 1) for n in names}, global_timeout=0.3)
    t0 = time.monotonic()
    posts = agg.fetch_recent_posts(CUTOFF)
    assert time.monotonic() - t0 < 1.2, 'ne doit plus attendre la fin des threads'
    assert posts == [] and sorted(agg.last_fetch_report['timed_out']) == sorted(names)
    time.sleep(1.8)                                             # les 6 sources lancées finissent seules
    assert len(agg.started) == 6, 'les sources encore en file sont annulées, pas lancées pour rien'


def test_posts_of_sources_that_answered_before_the_timeout_are_delivered():
    agg = FakeAgg({'fast': (0, 2), 'slow': (1.5, 1)}, global_timeout=0.4)
    delivered = []
    posts = agg.fetch_recent_posts(CUTOFF, on_source_done=lambda n, p: delivered.append(n))
    assert delivered == ['fast'] and len(posts) == 2 and agg.last_fetch_report['timed_out'] == ['slow']


# ── Tâche fetch_and_analyze ──────────────────────────────────────────────────

class _App:
    config = {'db_manager': object()}

    def app_context(self):
        return contextlib.nullcontext()


class TaskAgg:
    """Simule fetch_recent_posts : livre des sources puis, au choix, se termine ou lève une exception."""

    def __init__(self, sources, then=None, report=None):
        self.sources, self.then, self.last_fetch_report = sources, then, report
        self.saved_batches = []

    def fetch_recent_posts(self, cutoff, on_source_done=None):
        for name, n in self.sources:
            on_source_done(name, [_post(name, i) for i in range(n)])
        if self.then:
            raise self.then
        return []

    def save_social_posts(self, posts):
        self.saved_batches.append(posts)
        return len(posts)


@pytest.fixture
def task_env(monkeypatch):
    calls = {'chain': [], 'record': [], 'redis': []}
    monkeypatch.setattr(st, '_get_app', lambda: _App())
    monkeypatch.setattr(op, 'record_fetch', lambda db, fetched, saved, trigger='beat': calls['record'].append((fetched, saved)))
    monkeypatch.setattr(st.reanalyze_neutral_loop, 'apply_async', lambda **kw: calls['chain'].append(kw))
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_set', lambda *a, **k: calls['redis'].append(a[0]))

    def install(agg):
        monkeypatch.setattr(st, '_get_social_aggregator', lambda: agg)
        return calls
    return install


def test_the_task_saves_every_source_as_neutral_and_chains_the_analysis(task_env):
    agg = TaskAgg([('reddit', 3), ('rss', 2)])
    calls = task_env(agg)
    out = st.fetch_and_analyze.run()
    assert out == {'fetched': 5, 'saved': 5}
    assert [len(b) for b in agg.saved_batches] == [3, 2], 'un enregistrement par source, au fil de l\'eau'
    assert all(p['sentiment_type'] == 'neutral' and p['sentiment_score'] == 0.0 for b in agg.saved_batches for p in b)
    assert calls['record'] == [(5, 5)] and len(calls['chain']) == 1 and calls['chain'][0]['queue'] == 'slow'


def test_a_time_limit_in_the_middle_keeps_what_is_saved_and_still_chains_the_analysis(task_env):
    agg = TaskAgg([('reddit', 3), ('rss', 2)], then=SoftTimeLimitExceeded())
    calls = task_env(agg)
    out = st.fetch_and_analyze.run()
    assert out['partial'] is True and out['fetched'] == 5 and out['saved'] == 5 and out['interrupted'] == 'SoftTimeLimitExceeded'
    assert calls['record'] == [(5, 5)], 'la collecte partielle est enregistrée comme telle dans l\'état du pipeline'
    assert len(calls['chain']) == 1, 'ce qui est enregistré reçoit quand même son analyse de sentiment'


def test_slow_sources_are_reported_as_a_partial_collection(task_env):
    agg = TaskAgg([('reddit', 3)], report={'timed_out': ['nitter', 'weibo'], 'sources_expected': 3})
    task_env(agg)
    out = st.fetch_and_analyze.run()
    assert out['partial'] is True and out['timed_out'] == ['nitter', 'weibo'] and out['saved'] == 3


def test_nothing_saved_and_a_real_error_is_a_failure_as_before(task_env):
    task_env(TaskAgg([], then=RuntimeError('toutes les sources en panne')))
    with pytest.raises(RuntimeError):
        st.fetch_and_analyze.run()


def test_an_error_after_some_sources_were_saved_is_not_retried_from_scratch(task_env):
    agg = TaskAgg([('reddit', 3)], then=RuntimeError('source 2 : erreur inattendue'))
    calls = task_env(agg)
    out = st.fetch_and_analyze.run()
    assert out['saved'] == 3 and len(calls['chain']) == 1


def test_no_post_at_all_records_an_empty_run_and_does_not_chain(task_env):
    agg = TaskAgg([])
    calls = task_env(agg)
    out = st.fetch_and_analyze.run()
    assert out['fetched'] == 0 and calls['record'] == [(0, 0)] and calls['chain'] == []
