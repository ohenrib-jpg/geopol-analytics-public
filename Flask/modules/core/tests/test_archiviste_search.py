"""
Archiviste : périodes de Turchin, sources choisies par les années qu'elles couvrent,
recherche unifiée (bases du système, puis archives externes diffusées source par
source), mémoire de toutes les recherches.
"""

import asyncio
import json
import re
import time
from datetime import datetime

import pytest
from flask import Flask

from Flask.archiviste_v4 import periods
from Flask.archiviste_v4.app_integration import ArchivisteV4Service
from Flask.archiviste_v4.config import SOURCES_CONFIG
from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core.archiviste_metrics import get_archiviste_metrics
from Flask.archiviste_v4.core.cache_manager import AdaptiveCache
from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
from Flask.archiviste_v4.core.document_ingester import ingest_text_article
from Flask.archiviste_v4.core.research_engine import ResilientResearchEngine
from Flask.archiviste_v4.core.resilient_archivist import MultiSourceResilientArchivist
from Flask.archiviste_v4.core.search_utils import filter_semantic_results, pg_word_filter


# ── Périodes : cycles séculaires de Turchin, dynasties chinoises ──────────────

def test_periods_follow_turchin_and_the_chinese_dynasties():
    p = periods.PERIODS
    assert (p['france_valois_crise']['start'], p['france_valois_crise']['end']) == (1570, 1600)
    assert (p['angleterre_plantagenet']['start'], p['angleterre_plantagenet']['end']) == (1150, 1485)
    assert (p['rome_republicain_stagflation']['start'], p['rome_republicain_stagflation']['end']) == (-180, -130)
    assert p['russie_romanov_crise']['reference'].endswith('ch. 9')
    assert p['etats_unis_actuel_desintegrative']['ongoing'] and p['etats_unis_actuel']['start'] == 1930
    assert sum(1 for v in p.values() if v['society'] == 'Chine') == 9
    assert (p['chine_han']['start'], p['chine_han']['end']) == (-206, 220)
    assert p['rome_republicain']['name'].startswith('Cycle républicain (350 av. J.-C.')
    # Anciennes décennies encore reconnues ; clé vide : toutes époques
    assert periods.resolve_period('1970-1980')['start'] == 1970
    assert periods.resolve_period('')['start'] == periods.EARLIEST_YEAR
    assert periods.resolve_period('inconnue') is None
    assert periods.clamp_to_coverage(-350, -30, (1770, 1963)) is None
    assert periods.clamp_to_coverage(1900, 2026, (1770, 1963)) == (1900, 1963)


# ── Archiviste multi-sources avec de faux clients ────────────────────────────

class _FakeClient:
    def __init__(self, articles=None, delay=0.0, blocking=False, fail=False):
        self.articles, self.delay, self.blocking, self.fail = articles or [], delay, blocking, fail
        self.calls = []

    async def search_by_period_theme(self, start_year, end_year, keywords, max_results=50):
        self.calls.append((start_year, end_year, list(keywords)))
        if self.blocking:
            time.sleep(self.delay)          # appel réseau bloquant (Hérodote, Persée)
        elif self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError('source en panne')
        return [dict(a) for a in self.articles]


@pytest.fixture
def arch_db(tmp_path, monkeypatch):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    seed_all_chains(db)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    return db


def _archivist(db, sources):
    archivist = MultiSourceResilientArchivist.__new__(MultiSourceResilientArchivist)
    archivist.database = db
    archivist.research_engine = ResilientResearchEngine(db)
    archivist.sentiment_analyzer = None
    archivist.sources = sources
    archivist.source_reliability = {name: SOURCES_CONFIG[name]['reliability'] for name in sources}
    archivist.search_times, archivist.success_rates, archivist.last_search_times = {}, {}, {}
    archivist.source_health = {}
    archivist.metrics = get_archiviste_metrics()
    return archivist


def test_sources_are_chosen_by_the_years_they_cover(arch_db):
    names = ['herodote', 'chronicling_america', 'nber', 'wikidata_events', 'wayback_machine', 'persee']
    archivist = _archivist(arch_db, {n: _FakeClient() for n in names})
    planned, skipped = archivist.plan_sources(-350, -30)           # cycle républicain
    assert {n for n, _c, _r in planned} == {'herodote', 'wikidata_events', 'persee'}
    assert {s['source'] for s in skipped} == {'chronicling_america', 'nber', 'wayback_machine'}
    planned, _ = archivist.plan_sources(1900, 2026)
    ranges = {n: r for n, _c, r in planned}
    assert ranges['chronicling_america'] == (1900, 1963) and ranges['nber'] == (1973, 2026)


def test_a_blocking_or_slow_source_no_longer_holds_the_others(arch_db, monkeypatch):
    monkeypatch.setitem(SOURCES_CONFIG['wikidata_events'], 'timeout', 0.5)
    fast = _FakeClient([{'title': 'Fast', 'url': 'https://a', 'year': -100}])
    archivist = _archivist(arch_db, {
        'herodote': _FakeClient(delay=1.0, blocking=True),
        'persee': fast,
        'wikidata_events': _FakeClient(delay=3.0),
    })
    order = []
    t0 = time.time()
    results, _ = asyncio.run(archivist.search_sources(
        ['Délos'], ['Délos'], -350, -30, 10, on_source=lambda n, a, i: order.append((n, i['status']))))
    assert order[0] == ('persee', 'ok')                      # n'attend plus Hérodote
    assert results['wikidata_events'][1]['status'] == 'timeout'
    assert results['herodote'][1]['status'] == 'empty'
    assert time.time() - t0 < 2.5
    assert archivist.source_health['persee']['count'] == 1


def test_scholarly_works_are_not_filtered_by_publication_year(arch_db):
    archivist = _archivist(arch_db, {})
    merged = archivist._merge_source_results({
        'persee': [{'title': 'La crise capétienne du XIVe siècle', 'url': 'https://persee/1', 'year': 1990,
                    'relevance_score': 0.8, 'keywords_found': ['crise']}],
        'chronicling_america': [{'title': 'A newspaper of 1920', 'url': 'https://ca/1', 'year': 1920,
                                 'relevance_score': 0.9, 'keywords_found': ['crise']}],
    }, None, periods.PERIODS['france_capetien_crise'])
    assert [a['url'] for a in merged] == ['https://persee/1']
    assert merged[0]['id'].startswith('persee:')              # sans id, la sélection l'écartait


# ── Recherche sémantique : plancher et confirmation lexicale ─────────────────

def test_semantic_neighbours_of_a_rare_word_are_dropped():
    docs = [
        {'title': 'Mélenchon, le seul capable…', 'text': 'quartiers populaires', 'relevance_score': 0.58, 'domain': 'rss'},
        {'title': 'A New Tool for Matching Water Solutions', 'text': 'community needs', 'relevance_score': 0.55, 'domain': 'rss'},
        {'title': 'La ligue de Délos', 'text': 'trésor fédéral', 'relevance_score': 0.41, 'domain': 'archive'},
    ]
    kept, rejected = filter_semantic_results(docs, ['Delos'])
    assert [d['title'] for d in kept] == ['La ligue de Délos']
    assert len(rejected) == 2 and rejected[0]['reason'] == 'sans terme de la requête'
    # Équivalents français/anglais : « oil » retient un document sur le pétrole
    kept, _ = filter_semantic_results([{'title': 'Le prix du pétrole', 'text': '', 'relevance_score': 0.3}], ['oil'])
    assert len(kept) == 1
    # Requête longue : le plancher suffit ; l'actualité respecte sa fenêtre
    long_query = ['crise', 'énergie', 'Europe', 'hiver']
    kept, rejected = filter_semantic_results([
        {'title': 'Tension sur les réseaux', 'text': '', 'relevance_score': 0.62, 'domain': 'economic'},
        {'title': 'Autre', 'text': '', 'relevance_score': 0.31, 'domain': 'economic'},
        {'title': 'Ancienne dépêche', 'text': 'crise', 'relevance_score': 0.7, 'domain': 'rss', 'date': '2026-01-01'},
    ], long_query, days=30, now=datetime(2026, 10, 2))
    assert [d['title'] for d in kept] == ['Tension sur les réseaux']
    assert {r['reason'] for r in rejected} == {'score 0.31 < 0.5', 'hors de la fenêtre de dates'}


def test_press_search_is_whole_word_and_accent_insensitive_in_postgres():
    where, params = pg_word_filter(['Délos', 'tributs'])
    assert where == '(folded LIKE %s AND folded ~ %s) AND (folded LIKE %s AND folded ~ %s)'
    # LIKE présélectionne sur la racine, l'expression régulière exige le mot entier
    assert params == ['%delo%', r'\mdelo(s|x|es)?\M', '%tribut%', r'\mtribut(s|x|es)?\M']
    assert re.search(r'\bdelo(s|x|es)?\b', 'la ligue de delos') and not re.search(r'\bdelo(s|x|es)?\b', 'modelos')


# ── Mémoire de toutes les recherches ─────────────────────────────────────────

def test_every_search_is_remembered_and_measures_the_sources(arch_db):
    arch_db.record_search('internal', 'Délos', days=30, results=[{'source': 'rss', 'id': '1', 'title': 't'}])
    arch_db.record_search('archives', 'Délos', period_key='rome_republicain', start_year=-350, end_year=-30,
                          sources={'herodote': {'status': 'ok', 'count': 3, 'elapsed': 2.0},
                                   'wikidata_events': {'status': 'timeout', 'count': 0, 'elapsed': 25}},
                          results=[{'source': 'herodote', 'id': 'h1', 'title': 'Rome'}])
    assert [s['kind'] for s in arch_db.previous_searches('delos')] == ['archives', 'internal']
    assert arch_db.previous_searches('Délos', kind='archives', period_key='rome_republicain')[0]['total'] == 1
    assert arch_db.previous_searches('Délos', kind='archives', period_key='') == []
    health = arch_db.source_health()
    assert health['herodote']['useful'] == 1 and health['wikidata_events']['failures'] == 1


def test_resilient_memory_reuses_archived_articles(arch_db):
    article = {'id': 'a1', 'title': 'Embargo de 1973', 'url': 'https://x/1', 'year': 1973,
               'relevance_score': 0.9, 'source': 'europeana_newspapers'}
    arch_db.save_articles_batch([article])
    engine = ResilientResearchEngine(arch_db)
    engine.resilient_search(1, '1970-1980', ['petrole'], [article])          # mémoire créée
    selection, meta = engine.resilient_search(1, '1970-1980', ['petrole'], [])
    assert meta['strategy'] == 'memory_enhanced'
    assert [a['title'] for a in selection] == ['Embargo de 1973']             # plus des ids sans titre


# ── Routes ───────────────────────────────────────────────────────────────────

class _RagIndexer:
    def __init__(self, docs):
        self.docs = docs

    def search(self, query, domains=None, k=20):
        assert 'archive' in domains
        return [dict(d) for d in self.docs]

    def index_domain_incremental(self, domain):
        return 0


@pytest.fixture
def client(arch_db, monkeypatch):
    import Flask.utils.access as access
    from Flask.archiviste_v4.routes.api_routes import create_archiviste_routes
    monkeypatch.setattr(access, '_is_internal', lambda: True)
    ingest_text_article(arch_db, document_id='delos1', source_file='herodote:dossier-1/delos1',
                        text="La ligue de Délos est fondée en 478 avant J.-C. sous l'égide d'Athènes. " * 4,
                        title='La ligue de Délos')
    service = ArchivisteV4Service.__new__(ArchivisteV4Service)

    class _NoPostgres:
        def get_connection(self):
            raise RuntimeError('PostgreSQL absent du test')

    service.db_manager = _NoPostgres()
    service.resilient_db = arch_db
    service.research_engine = ResilientResearchEngine(arch_db)
    service.rag_indexer = _RagIndexer([
        {'title': 'A New Tool for Matching Water Solutions', 'text': '', 'relevance_score': 0.55, 'domain': 'rss'},
        {'title': 'Délos, île sacrée', 'text': '', 'relevance_score': 0.45, 'domain': 'archive'},
    ])
    service.cache = AdaptiveCache(max_size=10, default_ttl=60)
    service.archivist = _archivist(arch_db, {
        'herodote': _FakeClient([{'title': 'Délos et la ligue athénienne', 'url': 'https://www.herodote.net/delos',
                                  'description': "Le trésor de la ligue passe de Délos à Athènes en 454.",
                                  'year': None, 'relevance_score': 0.8, 'keywords_found': ['Délos']}]),
        'nber': _FakeClient([{'title': 'never asked', 'url': 'https://nber'}]),
    })

    class _Roberta:
        is_available = False

    service.roberta = _Roberta()
    app = Flask(__name__)
    app.register_blueprint(create_archiviste_routes(service), url_prefix='/archiviste-v4/api')
    return app.test_client()


def _events(resp):
    return [json.loads(line) for line in resp.get_data(as_text=True).splitlines() if line.strip()]


def test_archive_search_streams_each_source_then_remembers(client, arch_db):
    resp = client.post('/archiviste-v4/api/archive-search',
                       json={'query': 'Délos', 'period_key': 'rome_republicain'})
    assert resp.status_code == 200 and resp.mimetype == 'application/x-ndjson'
    events = _events(resp)
    kinds = [e['type'] for e in events]
    assert kinds == ['start', 'source', 'done']
    start, source, done = events
    assert [s['source'] for s in start['sources']] == ['herodote'] and start['memory'] is None
    assert start['skipped'][0]['source'] == 'nber'
    assert source['status'] == 'ok' and source['articles'][0]['countries'] == ['GR']
    assert done['selection'][0]['title'] == 'Délos et la ligue athénienne' and done['search_id']
    # Deuxième recherche : les résultats mémorisés partent avec le premier événement
    again = _events(client.post('/archiviste-v4/api/archive-search',
                                json={'query': 'délos', 'period_key': 'rome_republicain'}))
    assert again[0]['memory']['results'][0]['title'] == 'Délos et la ligue athénienne'
    assert client.post('/archiviste-v4/api/archive-search', json={'query': 'x', 'period_key': 'zz'}).status_code == 400


def test_fast_search_finds_documents_chains_and_drops_noise(client):
    body = client.post('/archiviste-v4/api/temporal-query', json={'query': 'Délos', 'days': 30}).get_json()
    r = body['results']
    assert [d['section_title'] for d in r['source_documents']] == ['La ligue de Délos']
    assert r['source_documents'][0]['countries'] == ['GR']
    assert [d['title'] for d in r['rag']] == ['Délos, île sacrée']
    assert body['rag_rejected'][0]['title'].startswith('A New Tool')
    assert body['previous'] == []
    chains = client.post('/archiviste-v4/api/temporal-query', json={'query': 'oil', 'days': 7}).get_json()
    assert 'crisis_oil_1973' in [c['chain_id'] for c in chains['results']['causal_chains']]
    again = client.post('/archiviste-v4/api/temporal-query', json={'query': 'Délos', 'days': 30}).get_json()
    assert len(again['previous']) == 1


def test_omega_context_lists_the_graph_nodes_of_a_query(client, monkeypatch):
    import Flask.utils.redis_cache as rcache
    graph = {'nodes': [{'id': 'n1', 'label': 'Tension Ormuz', 'type': 'event', 'blurb': 'pétrole'},
                       {'id': 'n2', 'label': 'Brent', 'type': 'market'},
                       {'id': 'n3', 'label': 'Lithium', 'type': 'logistics'}],
             'links': [{'source': 'n1', 'target': 'n2'}], 'meta': {'generated_at': 't'}}
    monkeypatch.setattr(rcache, 'redis_get', lambda key: graph if key == 'omega:network_graph' else None)
    body = client.get('/archiviste-v4/api/omega-context?q=oil').get_json()
    assert [n['label'] for n in body['nodes']] == ['Tension Ormuz']
    assert body['nodes'][0]['neighbours'] == ['Brent'] and body['graph_nodes'] == 3
