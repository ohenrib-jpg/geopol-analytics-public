"""Stockage (mémoire ; PostgreSQL si RELATIONS_TEST_DATABASE_URL est défini), relevé complet, API, document RAG."""

import json
import os
from datetime import date, datetime, timedelta

import pytest
from flask import Flask

from Flask.modules.relations import runner
from Flask.modules.relations.collectors.common import CollectResult
from Flask.modules.relations.model import RelationEvent, rag_document, row_to_dict
from Flask.modules.relations.routes import create_relations_blueprint
from Flask.modules.relations.store import MemoryStore, PgStore

TODAY = date.today()


def ev(source_id='A1', actor='US', target='CA', layer='trade', kind='tariff', stance='tighten', severity=3,
       days_ago=5, source='federal_register', title='Tariff on Canada', **kw):
    return RelationEvent(source=source, source_id=source_id, layer=layer, kind=kind, actor=actor,
                         event_date=TODAY - timedelta(days=days_ago), title=title, target=target, stance=stance,
                         severity=severity, **kw)


def seeded(store):
    store.insert_many([
        ev('A1'), ev('A2', target='CN', severity=2, stance='ease', days_ago=20),
        ev('B1', actor='GB', target='RU', layer='sanction', kind='designation', source='uk_sanctions', days_ago=2),
        ev('C1', actor='EU', target='*', layer='sanction', kind='regime', severity=1, source='eu_sanctions_map',
           days_ago=400),
    ])
    return store


# ---- stockage ----------------------------------------------------------------------------------------------------

def stores():
    out = [pytest.param(lambda: MemoryStore(), id='memoire')]
    url = os.environ.get('RELATIONS_TEST_DATABASE_URL')
    if url:
        def make():
            import psycopg2
            PgStore._ready = False
            store = PgStore(connect=lambda: psycopg2.connect(url))
            store.ensure()
            conn = psycopg2.connect(url)
            conn.cursor().execute('TRUNCATE relation_events RESTART IDENTITY')
            conn.commit(); conn.close()
            return store
        out.append(pytest.param(make, id='postgresql'))
    return out


@pytest.fixture(params=stores())
def store(request):
    return request.param()


def test_insert_ignores_duplicates_by_source_id_actor_target(store):
    assert store.insert_many([ev('A1'), ev('A1'), ev('A1', target='MX')]) == 2        # autre cible : autre ligne
    assert store.insert_many([ev('A1'), ev('A1', target='MX')]) == 0
    assert store.insert_many([]) == 0


def test_query_filters_and_orders_newest_first(store):
    seeded(store)
    since = TODAY - timedelta(days=90)
    rows = store.query(since=since)
    assert [r['source_id'] for r in rows] == ['B1', 'A1', 'A2']                       # plus récent d'abord ; C1 hors fenêtre
    assert [r['source_id'] for r in store.query(actor='US', since=since)] == ['A1', 'A2']
    assert [r['source_id'] for r in store.query(target='RU')] == ['B1']
    assert [r['source_id'] for r in store.query(layers=['sanction'], since=since)] == ['B1']
    assert [r['source_id'] for r in store.query(kinds=['tariff'], stances=['ease'], since=since)] == ['A2']
    assert [r['source_id'] for r in store.query(min_severity=3, since=since)] == ['B1', 'A1']
    assert [r['source_id'] for r in store.query(until=TODAY - timedelta(days=10))] == ['A2', 'C1']
    assert len(store.query(limit=2)) == 2


def test_rows_are_serialisable_with_iso_dates_and_decoded_payload(store):
    store.insert_many([ev('A1', payload={'doc': 'x', 'agencies': ['eop']}, url='https://x', summary='résumé')])
    row = store.query()[0]
    assert row['event_date'] == (TODAY - timedelta(days=5)).isoformat()
    assert row['payload'] == {'doc': 'x', 'agencies': ['eop']} and row['summary'] == 'résumé'
    json.dumps(row)


def test_latest_date_source_counts_and_pairs(store):
    seeded(store)
    assert store.latest_date('uk_sanctions') == TODAY - timedelta(days=2)
    assert store.latest_date('inconnue') is None
    counts = store.source_counts()
    assert counts['federal_register']['events'] == 2 and counts['uk_sanctions']['events'] == 1
    pairs = store.pairs(since=TODAY - timedelta(days=90))
    us_ca = next(p for p in pairs if (p['actor'], p['target']) == ('US', 'CA'))
    assert (us_ca['n'], us_ca['max_severity'], us_ca['tighten'], us_ca['ease']) == (1, 3, 1, 0)
    assert not any(p['actor'] == 'EU' for p in pairs)


def test_query_can_be_limited_to_some_sources_and_combined_with_the_other_filters(store):
    seeded(store)
    assert [r['source_id'] for r in store.query(sources=['uk_sanctions', 'eu_sanctions_map'])] == ['B1', 'C1']
    assert [r['source_id'] for r in store.query(sources=['federal_register'], since=TODAY - timedelta(days=10))] == ['A1']
    assert store.query(sources=['uk_sanctions'], layers=['trade']) == []                  # les filtres s'ajoutent (ET)
    assert store.query(sources=['inconnue']) == []
    assert len(store.query(sources=[])) == 4                                              # liste vide = pas de filtre, comme les autres


def test_act_counts_count_acts_not_rows_per_layer_source_and_day(store):
    """Un texte qui vise trois pays occupe trois lignes mais fait UN acte ; deux textes le même jour en font deux."""
    day = TODAY - timedelta(days=3)
    other = TODAY - timedelta(days=1)
    store.insert_many([
        ev('FR-1', target='CN', days_ago=3), ev('FR-1', target='RU', days_ago=3), ev('FR-1', target='IR', days_ago=3),
        ev('FR-2', target='CN', days_ago=3),                                              # second acte du même jour
        ev('FR-3', target='CN', days_ago=1),                                              # autre jour
        ev('OF-1', actor='US', target='RU', layer='sanction', kind='designation', source='ofac_actions', days_ago=3),
        ev('OF-1', actor='US', target='BY', layer='sanction', kind='designation', source='ofac_actions', days_ago=3),
        ev('UN-1', actor='UN', target='HT', layer='diplomacy', kind='un_resolution', source='un_sc_resolutions', days_ago=3),
        ev('TR-1', actor='US', target='CA', layer='travel', kind='advisory', source='travel_advisory', days_ago=3),
    ])
    got = {(r['layer'], r['source'], r['day']): r['n'] for r in store.act_counts(['trade', 'sanction'])}
    assert got == {('trade', 'federal_register', day.isoformat()): 2, ('trade', 'federal_register', other.isoformat()): 1,
                   ('sanction', 'ofac_actions', day.isoformat()): 1}
    assert all(type(r['n']) is int for r in store.act_counts(['trade']))
    assert [r['day'] for r in store.act_counts(['trade'])] == [day.isoformat(), other.isoformat()]      # ordre chronologique
    assert {(r['layer'], r['source'], r['day']): r['n'] for r in store.act_counts(['trade'], until=day)} == {
        ('trade', 'federal_register', day.isoformat()): 2}                               # `until` est inclus, le jour suivant exclu
    assert store.act_counts(['finance']) == [] and store.act_counts([]) == []


def test_act_counts_keep_the_same_act_reported_by_two_sources_apart(store):
    """La clé d'un acte est (source, identifiant) : deux sources qui parlent de la même chose restent deux actes."""
    store.insert_many([ev('X1', source='federal_register', days_ago=2), ev('X1', source='uk_sanctions', layer='trade', days_ago=2)])
    assert sorted((r['source'], r['n']) for r in store.act_counts(['trade'])) == [('federal_register', 1), ('uk_sanctions', 1)]


def test_fetch_after_id_is_incremental_for_the_rag(store):
    seeded(store)
    first = store.fetch_after_id(0, limit=2)
    assert len(first) == 2 and first[0]['id'] < first[1]['id']
    rest = store.fetch_after_id(first[-1]['id'], limit=10)
    assert len(rest) == 2 and all(r['id'] > first[-1]['id'] for r in rest)
    assert store.fetch_after_id(rest[-1]['id']) == []


# ---- RAG ---------------------------------------------------------------------------------------------------------

def test_rag_document_has_readable_text_and_the_serialised_json():
    store = MemoryStore()
    store.insert_many([ev('A1', payload={'document_number': '2026-19001', 'agencies': ['eop']}, summary='Droits modifiés',
                          url='https://x')])
    doc = rag_document(store.fetch_after_id(0)[0])
    assert doc['_row_id'] == 1 and doc['theme'] == 'relations' and doc['source'] == 'federal_register'
    assert 'US -> CA' in doc['text'] and 'trade/tariff' in doc['text'] and 'Droits modifiés' in doc['text']
    assert '"document_number": "2026-19001"' in doc['text']                  # JSON sérialisé, relisible par le modèle
    assert doc['url'] == 'https://x' and doc['date'] == (TODAY - timedelta(days=5)).isoformat()


def test_rag_document_for_a_general_measure():
    doc = rag_document({'id': 7, 'actor': 'US', 'target': '*', 'layer': 'travel', 'kind': 'entry_restriction',
                        'stance': 'tighten', 'severity': 3, 'event_date': '2026-09-23', 'title': 'Restriction on Entry',
                        'payload': '{"a": 1}'})
    assert 'US (mesure générale)' in doc['text'] and doc['_row_id'] == 7


def test_row_to_dict_converts_dates_and_json_strings():
    row = row_to_dict({'event_date': date(2026, 1, 2), 'observed_at': datetime(2026, 1, 3, 4, 5), 'payload': '{"x": 1}'})
    assert row == {'event_date': '2026-01-02', 'observed_at': '2026-01-03T04:05:00', 'payload': {'x': 1}}


def test_rag_indexer_extracts_relations_incrementally(monkeypatch):
    rag_indexer = pytest.importorskip('Flask.rag_indexer')
    store = seeded(MemoryStore())
    monkeypatch.setattr('Flask.modules.relations.store.PgStore', lambda: store)
    docs = rag_indexer.RagIndexer._extract_relations(None, limit=10, since_id=0)
    assert len(docs) == 4 and all(d['theme'] == 'relations' for d in docs)
    assert len(rag_indexer.RagIndexer._extract_relations(None, limit=10, since_id=docs[1]['_row_id'])) == 2
    assert 'relations' in rag_indexer.RagIndexer.DOMAINS


def test_rag_indexer_skips_the_mirror_side_of_a_symmetric_shift(monkeypatch):
    rag_indexer = pytest.importorskip('Flask.rag_indexer')
    from Flask.modules.relations.model import is_mirror
    store = MemoryStore()
    store.insert_many([ev('A1'),
                       ev('S1', actor='AE', target='IL', layer='diplomacy', kind='bilateral_shift', source='gdelt_shift',
                          payload={'mirror': False, 'pair': ['AE', 'IL']}),
                       ev('S1', actor='IL', target='AE', layer='diplomacy', kind='bilateral_shift', source='gdelt_shift',
                          payload={'mirror': True, 'pair': ['AE', 'IL']})])
    monkeypatch.setattr('Flask.modules.relations.store.PgStore', lambda: store)
    docs = rag_indexer.RagIndexer._extract_relations(None, limit=10, since_id=0)
    assert len(docs) == 2 and not any('IL -> AE' in d['text'] for d in docs)
    assert is_mirror({'payload': {'mirror': True}}) and is_mirror({'payload': '{"mirror": true}'})
    assert not is_mirror({'payload': {'mirror': False}}) and not is_mirror({'payload': 'not json'}) and not is_mirror({})


def test_rag_router_knows_the_new_diplomacy_vocabulary():
    from Flask.rag_router import RagRouter
    assert 'relations' in RagRouter().classify('Y a-t-il une bascule diplomatique entre les Émirats et Israël ?')
    assert 'relations' in RagRouter().classify('avis aux voyageurs du Canada sur les États-Unis')


def test_rag_router_sends_trade_and_sanction_questions_to_relations():
    from Flask.rag_router import RagRouter
    assert 'relations' in RagRouter().classify('Quels droits de douane et quelles sanctions entre les États-Unis et le Canada ?')
    assert 'relations' in RagRouter().classify('travel ban and asset freeze measures')


# ---- relevé complet -----------------------------------------------------------------------------------------------

def collector(events=(), scanned=None, error=None, log=None):
    def collect(session, last_event, today=None, sleep=None):
        if log is not None:
            log.append((last_event, today))
        if error:
            raise error
        return CollectResult(events=list(events), scanned=len(events) if scanned is None else scanned, skipped=0,
                             since=date(2026, 4, 10))
    return collect


NOW = datetime(2026, 10, 7, 6, 40)


def test_run_all_isolates_a_failing_source_and_flags_a_silent_one():
    store = MemoryStore()
    collectors = {'bon': collector([ev('A1'), ev('A2', target='CN')]),
                  'panne': collector(error=RuntimeError('hors service')),
                  'muet': collector([], scanned=0)}
    summary = runner.run_all(store, session=object(), now=NOW, collectors=collectors, sleep=lambda s: None)
    s = summary['sources']
    assert s['bon']['ok'] and s['bon']['new'] == 2 and s['bon']['parsed'] == 2 and not s['bon']['suspect']
    assert not s['panne']['ok'] and 'RuntimeError: hors service' in s['panne']['error']
    assert s['muet']['ok'] and s['muet']['suspect'] is True
    assert summary['new_total'] == 2 and summary['generated_at'] == NOW.isoformat()
    again = runner.run_all(store, session=object(), now=NOW, collectors=collectors, sleep=lambda s: None)
    assert again['sources']['bon']['new'] == 0                                # rien de nouveau : doublons ignorés


def test_run_all_passes_the_last_known_event_date_and_today_to_each_collector():
    store = seeded(MemoryStore())
    log = []
    runner.run_all(store, session=object(), now=NOW, collectors={'federal_register': collector(log=log)},
                   sleep=lambda s: None)
    assert log == [(TODAY - timedelta(days=5), NOW.date())]


def test_run_all_only_runs_the_requested_sources():
    log = []
    summary = runner.run_all(MemoryStore(), session=object(), now=NOW, only=['b'],
                             collectors={'a': collector(log=log), 'b': collector(log=log)}, sleep=lambda s: None)
    assert list(summary['sources']) == ['b'] and len(log) == 1


def test_run_and_publish_writes_the_status_and_survives_a_sink_failure():
    published = []
    summary = runner.run_and_publish(MemoryStore(), session=object(), now=NOW, collectors={'a': collector([ev('A1')])},
                                     sink=lambda k, v, ttl: published.append((k, v['new_total'], ttl)))
    assert published == [('relations:status', 1, runner.TTL_STATUS)] and summary['new_total'] == 1

    def broken(key, value, ttl):
        raise RuntimeError('Redis absent')
    runner.run_and_publish(MemoryStore(), session=object(), now=NOW, collectors={'a': collector()}, sink=broken)


def test_the_five_real_collectors_are_registered():
    assert list(runner.COLLECTORS) == ['federal_register', 'ofac_actions', 'eu_sanctions_map', 'uk_sanctions',
                                       'canada_sema']


# ---- API ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def client():
    app = Flask(__name__)
    app.config['RELATIONS_STORE'] = seeded(MemoryStore())
    app.register_blueprint(create_relations_blueprint())
    return app.test_client()


def test_events_endpoint_filters(client):
    body = client.get('/relations/api/events?days=90').get_json()
    assert body['success'] and body['count'] == 3 and body['events'][0]['source_id'] == 'B1'
    assert client.get('/relations/api/events?days=90&actor=us&target=ca').get_json()['count'] == 1
    assert client.get('/relations/api/events?days=90&layers=sanction').get_json()['count'] == 1
    assert client.get('/relations/api/events?days=90&min_severity=3').get_json()['count'] == 2
    assert client.get('/relations/api/events?days=1000').get_json()['count'] == 4
    assert client.get('/relations/api/events?days=90&stances=ease').get_json()['events'][0]['source_id'] == 'A2'


def test_events_endpoint_ignores_invalid_parameters_instead_of_failing(client):
    body = client.get('/relations/api/events?actor=%27%3BDROP&days=abc&limit=99999&layers=nimporte').get_json()
    assert body['success'] and body['count'] == 3                           # filtres invalides ignorés, jours par défaut
    assert client.get('/relations/api/events?limit=1').get_json()['count'] == 1
    assert client.get('/relations/api/events?min_severity=9').get_json()['count'] == 0     # borne haute : intensité 4


def test_pairs_endpoint(client):
    body = client.get('/relations/api/pairs?days=90').get_json()
    assert body['success'] and {(p['actor'], p['target']) for p in body['pairs']} == {('US', 'CA'), ('US', 'CN'), ('GB', 'RU')}


def test_status_endpoint_merges_the_last_run_and_the_stored_counts(client, monkeypatch):
    monkeypatch.setattr('Flask.utils.redis_cache.redis_get',
                        lambda key: {'generated_at': '2026-10-07T06:40:00', 'sources': {'uk_sanctions': {'ok': True}}}
                        if key == 'relations:status' else None)
    body = client.get('/relations/api/status').get_json()
    assert body['last_run'] == '2026-10-07T06:40:00' and body['sources']['uk_sanctions']['ok']
    assert body['stored']['federal_register']['events'] == 2


def test_a_broken_store_gives_a_generic_error_not_a_traceback():
    class Broken:
        def query(self, **kw):
            raise RuntimeError('mot de passe en clair dans le message')
    app = Flask(__name__)
    app.config['RELATIONS_STORE'] = Broken()
    app.register_blueprint(create_relations_blueprint())
    resp = app.test_client().get('/relations/api/events')
    assert resp.status_code == 500 and resp.get_json() == {'success': False, 'error': 'service indisponible'}


def test_status_endpoint_also_gives_the_un_status(client, monkeypatch):
    un = {'generated_at': '2026-10-07T07:50:00', 'ok': True, 'state': {'resolution_next': 2830}}
    monkeypatch.setattr('Flask.utils.redis_cache.redis_get', lambda key: un if key == 'relations:un:status' else None)
    body = client.get('/relations/api/status').get_json()
    assert body['un'] == un and body['gdelt'] == {} and body['sources'] == {}
