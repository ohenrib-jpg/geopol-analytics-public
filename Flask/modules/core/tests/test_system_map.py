"""
Carte du système (addendum 87) : elle trouve ce que cette session a cherché à tâtons, et la recherche y mène.

Cas réels du 06/11/2026, vérifiés sur le dépôt lui-même (pas de doublure) : scores régionaux et table des acteurs
trouvés en fouillant, `DEPENDENCY_CHAINS` signalé par l'auteur, instantané Celery de la page d'accueil manqué, cycles de
Turchin rappelés par l'auteur, colonne `rss_feeds.country` ajoutée par une migration (exemple de REGLES_DU_PROJET.md). Module
nouveau : aucun ancien comportement à faire échouer. La dérive par rapport à la carte versionnée est signalée, sans
faire échouer la CI (test de contrat indulgent, décision de l'auteur du 06/11).
"""

import json
import os
import warnings

import pytest

from Flask.lib import system_map as sm


@pytest.fixture(scope='module')
def smap():
    return sm.scan()


def test_the_map_holds_what_this_session_had_to_dig_for(smap):
    routes = {(r['path'], r['file']) for r in smap['routes']}
    assert ('/api/system-stats', 'Flask/modules/core/routes.py') in routes
    keys = {k['key']: k for k in smap['redis']}
    assert keys['snapshot:homepage']['writers'] == ['Flask/tasks/snapshot_tasks.py']
    assert 'Flask/modules/misc_routes/__init__.py' in keys['snapshot:homepage']['readers']
    assert keys['flux:risk:*:*']['partial']
    tables = {t['table']: t for t in smap['tables']}
    assert any(c.startswith('country (') for c in tables['rss_feeds']['columns_added'])
    assert tables['series_archive']['created_in'] == ['Flask/modules/archive/store.py']
    refs = {r['name'] for r in smap['references']}
    assert {'REGION_SCORES', 'ACTORS_CRITICALITY', 'DEPENDENCY_CHAINS', 'CYCLES', 'MEMBERS'} <= refs
    assert any(b['name'] == 'batch-yfinance' for b in smap['beat'])
    assert any('cadataapi.state.gov' in c['hosts'] for c in smap['connectors'])


# Relevé du serveur du 06/11/2026 (soir) : 59 clés présentes que la première version de la carte disait sans écrivain.
# Chaque forme d'écriture manquée, par un cas réel.
@pytest.mark.parametrize('key, writer', [
    ('investo:conflict_index', 'Flask/tasks/investo_tasks.py'),            # svc._redis_write(ci.REDIS_KEY, ...)
    ('wgi:scores:*', 'Flask/fluxStrategiques/data_collector.py'),          # _rs(f"wgi:scores:{code}", ...)
    ('ts:fng_market', 'Flask/tasks/scheduled_tasks.py'),                   # redis_key='ts:fng_market'
    ('flux:macro:fred:carry_rates', 'Flask/tasks/scheduled_tasks.py'),     # for redis_key, g in groups
    ('tradebot:portfolio:equity_history', 'Flask/modules/tradebot/portfolio_manager.py'),   # equity_history_key()
    ('relations:status', 'Flask/modules/relations/runner.py'),             # sink(KEY_STATUS, ...)
    ('llm:usage:*', 'Flask/services/llm_usage.py'),                        # key = KEY.format(day=...)
])
def test_the_writing_forms_the_first_map_missed_are_read(smap, key, writer):
    entry = {k['key']: k for k in smap['redis']}[key]
    assert writer in entry['writers']                                     # avant (première version) : aucun


def test_a_read_pattern_or_template_is_covered_by_what_writes_it(smap):
    keys = {k['key']: k for k in smap['redis']}
    assert 'maslow:*:pyramid' in keys['maslow:fr:pyramid']['writers_via_pattern']
    assert 'flux:risk:*:*' in keys['flux:risk:*']['writers_via_pattern']


def test_a_loop_variable_does_not_spread_writes_across_a_file(smap):
    keys = {k['key']: k for k in smap['redis']}
    # rag_indexer parcourt ces clés pour les lire : il n'en est pas l'écrivain (défaut d'une portée au fichier entier)
    assert 'Flask/rag_indexer.py' not in keys['economic:eu_measures:active']['writers']
    assert keys['economic:eu_measures:active']['writers'] == ['Flask/tasks/eu_measures_tasks.py']


def test_xml_namespaces_and_message_prefixes_are_not_redis_keys(smap):
    keys = {k['key'] for k in smap['redis']}
    assert not {'georss:point', 'gdacs:alertlevel', 'oai:header', 'assistant:', 'sqlite:omega_timeseries'} & keys


def test_a_legacy_key_no_longer_written_stays_without_writer(smap):
    # OSoME, lots 1 et 2 (04/10/2026) : l'ancien suivi Redis n'est plus écrit, il n'est lu qu'une fois (migration)
    entry = {k['key']: k for k in smap['redis']}['osome:watermark:last_analyzed']
    assert entry['writers'] == [] and not entry['writers_via_pattern']


@pytest.mark.parametrize('query, expected', [
    ('dépendance importations région', 'REGION_SCORES'),
    ('acteurs matériaux rôle', 'ACTORS_CRITICALITY'),
    ('usages applications matériaux', 'DEPENDENCY_CHAINS'),
    ('cycles Turchin', 'CYCLES'),
    ('États membres ONU', 'MEMBERS'),
])
def test_a_question_in_french_leads_to_the_existing_table(smap, query, expected):
    top = [r['name'].split(' ')[0] for r in sm.find(smap, query)[:2]]
    assert expected in top


def test_what_the_system_does_not_have_is_answered_by_nothing(smap):
    # Molybdène, zirconium, chrome : ni acteurs, ni matériaux stratégiques (relevé du 07/11/2026, positions de REMX)
    assert sm.find(smap, 'molybdène zirconium chrome') == []


def test_what_the_system_gained_is_found(smap):
    # La composition des fonds (addendum 95), absente jusqu'au 07/11/2026 : la question menait à rien
    assert sm.find(smap, 'composition fonds ETF holdings')[0]['name'] == 'funds:holdings:*'


def test_drift_from_the_committed_map_is_reported_not_failed(smap):
    path = os.path.join(sm.ROOT, sm.JSON_PATH)
    committed = json.load(open(path, encoding='utf-8'))
    changes = sm.drift(smap, committed)
    if changes:
        warnings.warn('carte du système à régénérer (python -m Flask.lib.system_map --write) : '
                      + '; '.join(f'{k}: {len(v)}' for k, v in changes.items()))
    assert sm.drift(committed, committed) == {}


class FakeRedis:
    def __init__(self, keys):
        self.keys = keys

    def exists(self, key):
        return key in self.keys

    def type(self, key):
        return 'string' if key in self.keys else 'none'

    def ttl(self, key):
        return 600 if key in self.keys else -2

    def scan_iter(self, match=None, count=None):
        import fnmatch
        return iter([k for k in self.keys if fnmatch.fnmatch(k, match)])


def test_the_server_state_reads_presence_ttl_and_pattern_counts():
    smap = {'redis': [{'key': 'snapshot:homepage', 'partial': False}, {'key': 'flux:risk:*:*', 'partial': True},
                      {'key': 'dead:key', 'partial': False}]}
    state = sm.server_state(smap, FakeRedis({'snapshot:homepage', 'flux:risk:GALLIUM:EU27', 'flux:risk:NI:US'}))
    assert state['snapshot:homepage'] == {'present': True, 'type': 'string', 'ttl': 600}
    assert state['flux:risk:*:*'] == {'matches': 2, 'capped': False}
    assert state['dead:key']['present'] is False
