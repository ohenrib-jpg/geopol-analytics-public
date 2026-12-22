"""Contexte temporel de l'Archiviste (lot 6 de l'audit fonctionnel, 20/12/2026).

Relevés du serveur (A18, A24) : le pré-calcul et `temporal_helper` appelaient par `test_client` une route enregistrée
dans le seul site ; dans les workers, la réponse était 404 et rien n'était calculé (« 0 computed », `success: True`).
Aucune clé `archiviste:tq:*` dans Redis. Une source en échec rendait une liste vide, qui se lit « rien trouvé ».

Doublures : base PostgreSQL absente (elle lève), Redis remplacé par un dictionnaire, base SQLite réelle de l'Archiviste
dans un fichier temporaire. Elles prouvent la logique, pas les données du serveur ; contrôle sur le serveur : la
synthèse du pré-calcul dans le journal de geopol-data-worker (« [ARCHIVISTE:PRE] Terminé : … calculées »), et
`redis-cli --scan --pattern 'archiviste:tq:*'`.
"""

import pytest
from flask import Flask

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core.document_ingester import ingest_text_article


class _NoPostgres:
    def get_connection(self):
        raise RuntimeError('PostgreSQL absent du test')


@pytest.fixture
def arch_db(tmp_path, monkeypatch):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    ingest_text_article(db, document_id='geo1', source_file='herodote:dossier-1/geo1',
                        text="La géopolitique mondiale se recompose autour des détroits. " * 4,
                        title='Géopolitique mondiale')
    return db


@pytest.fixture
def fake_cache(monkeypatch):
    import Flask.utils.redis_cache as rc
    store = {}
    monkeypatch.setattr(rc, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rc, 'redis_set', lambda key, value, ttl=None: store.__setitem__(key, value))
    return store


def _route_client(service):
    from Flask.archiviste_v4.routes.api_routes import create_archiviste_routes
    app = Flask('tq_route_test')
    app.register_blueprint(create_archiviste_routes(service), url_prefix='/archiviste-v4/api')
    return app.test_client()


class _Service:
    def __init__(self, db_manager, rag_indexer=None):
        self.db_manager = db_manager
        self.rag_indexer = rag_indexer

        class _Roberta:
            is_available = False
        self.roberta = _Roberta()


# ── La route déclare ses sources en échec ────────────────────────────────────

def test_the_temporal_query_declares_failed_and_unavailable_sources(arch_db, fake_cache, monkeypatch):
    import Flask.utils.access as access
    monkeypatch.setattr(access, '_is_internal', lambda: True)
    resp = _route_client(_Service(_NoPostgres())).post('/archiviste-v4/api/temporal-query',
                                                       json={'query': 'géopolitique mondiale', 'days': 30})
    body = resp.get_json()
    assert resp.status_code == 200 and body['success'] is True
    assert body['results']['source_documents']                     # l'Archiviste répond
    errors = body['source_errors']
    for source in ('rss', 'social', 'politico', 'patterns'):       # PostgreSQL absent : échec dit, pas une liste vide
        assert 'PostgreSQL absent' in errors[source]
    assert errors['rag'].startswith('non disponible')               # pas d'index RAG dans ce service
    assert body['partial'] is True


def test_when_every_source_fails_the_temporal_query_is_a_failure(arch_db, fake_cache, monkeypatch):
    import Flask.utils.access as access
    monkeypatch.setattr(access, '_is_internal', lambda: True)

    import Flask.utils.redis_cache as rc

    def broken(*a, **k):
        raise RuntimeError('source illisible')
    monkeypatch.setattr(arch_db, 'search_documents_text', broken)          # documents de l'Archiviste
    monkeypatch.setattr(rc, 'redis_get', broken)                           # sécurité (cache Redis)
    import Flask.fluxStrategiques.materials.rare_earths as re_mod
    monkeypatch.setattr(re_mod, 'RARE_EARTHS_CATALOG', None)               # catalogue des matériaux illisible
    resp = _route_client(_Service(_NoPostgres())).post('/archiviste-v4/api/temporal-query',
                                                       json={'query': 'zzz inconnu', 'days': 30})
    body = resp.get_json()
    assert set(body['source_errors']) >= {'rss', 'social', 'politico', 'security', 'strategic', 'patterns',
                                          'source_documents'}
    assert body['success'] is False and resp.status_code == 502
    assert body['total_results'] == 0 and 'error' in body


def test_a_soft_time_limit_inside_a_source_stops_the_caller(arch_db, fake_cache):
    from celery.exceptions import SoftTimeLimitExceeded
    from Flask.archiviste_v4.routes.api_routes import run_temporal_query

    class _Interrupted:
        def get_connection(self):
            raise SoftTimeLimitExceeded()
    with pytest.raises(SoftTimeLimitExceeded):
        run_temporal_query(_Service(_Interrupted()), 'géopolitique mondiale', use_cache=False, remember=False)


# ── Le pré-calcul calcule dans un worker, sans le blueprint du site ──────────

def test_the_precompute_computes_in_a_worker_without_the_site_blueprint(arch_db, fake_cache, monkeypatch):
    import Flask.tasks.scheduled_tasks as st
    app = Flask('worker_without_archiviste_blueprint')
    app.config['db_manager'] = _NoPostgres()
    monkeypatch.setattr(st, '_get_app', lambda: app)
    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    out = st.precompute_archiviste_contexts()
    assert out['success'] is True
    assert out['computed'] >= 1                                     # « geopolitique mondiale » trouve le document
    cached = [v for k, v in fake_cache.items() if k.startswith('archiviste:tq:')]
    assert any(v.get('_tag') == 'consumer:geopolitique' for v in cached)
    assert all(v['source_errors'].get('rss') for v in cached)       # l'échec de PostgreSQL part avec la donnée
    assert out['pm_error']                                          # requête des personnalités en échec : dite
    assert st.ARCHIVISTE_RECLASSIFY_BUDGET_S < st.ARCHIVISTE_PRECOMPUTE_DEADLINE_S < 540


# ── Les consommateurs lisent le cache sans planter, sans part inventée ───────

def test_formatters_read_a_result_without_sentiment_and_publish_no_invented_share():
    from Flask.utils.temporal_helper import format_for_investo, format_for_oracle, format_for_ia_report
    tq = {'success': True, 'days': 30, 'sentiment_stats': None,
          'results': {'rss': [{'title': 'a'}, {'title': 'b'}], 'politico': [{'name': 'X', 'composite_score': 0.4}]}}
    investo = format_for_investo(tq)
    oracle = format_for_oracle(tq)
    assert '2 articles RSS' in investo and '%' not in investo
    assert 'RSS 2 art.' in oracle and '%' not in oracle
    assert 'Sentiment' not in format_for_ia_report(tq)
    measured = dict(tq, sentiment_stats={'positive': 1, 'negative': 3, 'neutral': 0, 'total': 4})
    assert '75% negatif' in format_for_investo(measured)
    assert '(75% neg)' in format_for_oracle(measured)


def test_outside_the_site_the_helper_reads_the_cache_and_says_when_it_is_missing(fake_cache, caplog):
    import hashlib
    import time
    from Flask.utils.temporal_helper import fetch_temporal_context
    key = 'archiviste:tq:' + hashlib.md5('geopolitique mondiale:30'.encode()).hexdigest()
    fake_cache[key] = {'success': True, '_cached_at': time.time(), 'results': {}}
    assert fetch_temporal_context('geopolitique mondiale', days=30) is fake_cache[key]
    with caplog.at_level('INFO'):
        assert fetch_temporal_context('autre sujet', days=30) is None
    assert 'non calculé hors du site' in caplog.text
    assert 'Fallback failed' not in caplog.text


# ── Recherche plein texte : la limite souple n'est plus une recherche vide ───

def test_a_soft_time_limit_inside_geopol_fold_is_not_an_empty_search(arch_db, monkeypatch):
    from celery.exceptions import SoftTimeLimitExceeded
    calls = {'n': 0}
    real = archiviste_db.fold_text

    def interrupted(text):
        calls['n'] += 1
        if calls['n'] >= 2:                    # 1 : le terme cherché ; 2 : la première section balayée
            raise SoftTimeLimitExceeded()
        return real(text)
    monkeypatch.setattr(archiviste_db, 'fold_text', interrupted)
    arch_db._local.conn = None                 # nouvelle connexion : la fonction SQL relit fold_text
    with pytest.raises(SoftTimeLimitExceeded):
        arch_db.search_documents(query='detroits')


# ── Étiquette de santé (audit de l'Archiviste, A5) ───────────────────────────

def test_health_names_the_module_and_the_version_its_package_declares(arch_db, monkeypatch):
    import Flask.utils.access as access
    from Flask import archiviste_v4
    monkeypatch.setattr(access, '_is_internal', lambda: True)
    body = _route_client(_Service(_NoPostgres())).get('/archiviste-v4/api/health').get_json()
    assert body['service'] == 'archiviste_v4'
    assert body['version'] == archiviste_v4.__version__


# ── Messages sociaux : la requête nommait des colonnes absentes (contrôle L6 du 20/12/2026) ──────────────────────────
# Base PostgreSQL de test réelle (GEOPOL_TEST_DATABASE_URL), schéma créé par database_pg ; sans elle, le test ne
# s'exécute pas (la requête est propre à PostgreSQL), comme test_osome_topics.py.

def test_social_posts_are_read_from_the_columns_of_the_postgres_table(arch_db, fake_cache):
    import os
    from datetime import datetime, timedelta
    pg_url = os.environ.get('GEOPOL_TEST_DATABASE_URL')
    if not pg_url:
        pytest.skip('GEOPOL_TEST_DATABASE_URL non défini (PostgreSQL requis)')
    from Flask.database_pg import PostgresDatabaseManager
    from Flask.archiviste_v4.routes.api_routes import run_temporal_query
    manager = PostgresDatabaseManager(pg_url)
    conn = manager.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM social_posts")
    cur.execute("INSERT INTO social_posts (id, content, author, source_type, pub_date, sentiment_type, sentiment_score) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                ('p1', 'Tension dans le détroit d’Ormuz ce matin', 'obs', 'bluesky',
                 datetime.now() - timedelta(days=1), 'negative', -0.6))
    conn.commit()
    conn.close()
    out = run_temporal_query(_Service(manager), 'Ormuz', days=30, use_cache=False, remember=False)
    assert 'social' not in out['source_errors'], out['source_errors'].get('social')
    assert [(p['platform'], p['sentiment_label']) for p in out['results']['social']] == [('bluesky', 'negative')]
