"""Entrées partagées d'un cycle de rapports (corpus + instantané de marché, rangées dans Redis pour la seconde langue).
Une entrée construite par une ancienne logique de sélection ne doit jamais être réutilisée après un déploiement."""

import json

import pytest

from Flask.services import report_corpus as rc
from Flask.tasks import ia_tasks


class StubGenerator:
    def __init__(self):
        self.selected = 0

    def _select_corpus(self, articles, domain, provider, model, pool_info, filter_domain):
        self.selected += 1
        self.pool_info = pool_info
        return {'articles': [{'id': 1, 'title': 'Pétrole', 'content': 'x', 'ref': 1, 'extract_chars': 10}],
                'stats': {'selected': 1}, 'adaptive': {}}


class App:
    config = {'db_manager': object()}


@pytest.fixture
def env(monkeypatch):
    store = {}
    import Flask.utils.redis_cache as cache
    # comme le vrai Redis : ce qui est rangé est sérialisé, ce qui est lu est une copie
    monkeypatch.setattr(cache, 'redis_get', lambda k: json.loads(store[k]) if k in store else None)
    monkeypatch.setattr(cache, 'redis_set', lambda k, v, ttl=0: store.__setitem__(k, json.dumps(v, default=str)))
    monkeypatch.setattr(rc, 'fetch_pool', lambda db, hours=72, **kw: {
        'articles': [{'id': 1, 'title': 'Pétrole', 'content': 'x', 'pub_date': '2026-10-09 10:00:00'}],
        'themes': {}, 'feed_categories': {}, 'truncated': True})
    import Flask.services.data_snapshot as snap
    monkeypatch.setattr(snap, 'collect_market_snapshot', lambda: {'snapshot_at': '2026-10-09T10:00:00+00:00'})
    return store


def test_second_language_reuses_the_cycle_inputs(env):
    gen = StubGenerator()
    first = ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    second = ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    assert first['shared'] is False and second['shared'] is True
    assert gen.selected == 1                                       # corpus construit une seule fois pour les deux langues
    assert first['version'] == ia_tasks.INPUTS_VERSION


def test_inputs_built_by_an_older_selection_logic_are_ignored(env):
    gen = StubGenerator()
    ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    key = 'ia:report_inputs:economique-strategique'
    stale = json.loads(env[key])
    stale['version'] = ia_tasks.INPUTS_VERSION - 1                 # entrée laissée par la version déployée avant
    env[key] = json.dumps(stale)
    again = ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    assert again['shared'] is False and gen.selected == 2
    legacy = json.loads(env[key])
    legacy.pop('version')                                          # entrée antérieure à tout numéro de version
    env[key] = json.dumps(legacy)
    ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    assert gen.selected == 3


def test_truncated_pool_is_passed_on_so_the_report_can_say_so(env):
    gen = StubGenerator()
    ia_tasks._prepare_inputs(App, 'economique-strategique', 'gemini', '', gen)
    assert gen.pool_info['truncated'] is True
