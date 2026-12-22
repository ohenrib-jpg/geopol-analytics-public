"""Lecture du corpus et archive des rapports sur PostgreSQL réel (mêmes requêtes qu'en production : LEFT(), json_agg,
make_interval, ON CONFLICT … RETURNING). INVESTO_TEST_PG_URL doit désigner une base jetable (tables créées et supprimées)."""

import os
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import report_archive as ra, report_corpus as rc, report_document as rd

PG_URL = os.environ.get('INVESTO_TEST_PG_URL')
pytestmark = pytest.mark.skipif(not PG_URL, reason='INVESTO_TEST_PG_URL non defini')


@pytest.fixture
def db():
    import psycopg2
    from Flask.database_pg import PostgresDatabaseManager

    conn = psycopg2.connect(PG_URL)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS theme_analyses; DROP TABLE IF EXISTS articles; DROP TABLE IF EXISTS themes; "
                "DROP TABLE IF EXISTS rss_feeds; DROP TABLE IF EXISTS ia_reports")
    cur.execute("""CREATE TABLE themes (id TEXT PRIMARY KEY, name TEXT NOT NULL, keywords TEXT, color TEXT, description TEXT,
        active INTEGER DEFAULT 1, created_at TIMESTAMP DEFAULT NOW())""")
    cur.execute("""CREATE TABLE articles (id SERIAL PRIMARY KEY, title TEXT, content TEXT, link TEXT UNIQUE, pub_date TIMESTAMP,
        sentiment_type TEXT, sentiment_score REAL, detailed_sentiment TEXT, roberta_score REAL, analysis_model TEXT,
        feed_url TEXT, sentiment_confidence REAL DEFAULT 0.5)""")
    cur.execute("CREATE TABLE theme_analyses (id SERIAL PRIMARY KEY, article_id INTEGER REFERENCES articles(id), theme_id TEXT REFERENCES themes(id), confidence REAL)")
    cur.execute("CREATE TABLE rss_feeds (id SERIAL PRIMARY KEY, url TEXT UNIQUE, name TEXT, category TEXT DEFAULT 'general')")
    cur.execute("INSERT INTO themes (id, name) VALUES ('eco', 'Économie'), ('sport', 'Sport')")
    cur.execute("INSERT INTO rss_feeds (url, name, category) VALUES ('https://f.example/eco', 'Flux Éco', 'Économie')")
    now = datetime.utcnow()
    rows = [
        ('Résultats trimestriels', 'Contenu a', 'https://x/1', now - timedelta(hours=2), 'https://f.example/eco', 'deferred', 0.0, 0.0, 0.0),
        ('Pétrole et sanctions', 'Contenu b', 'https://x/2', now - timedelta(hours=5), 'https://g.example/rss', 'roberta', -0.4, -0.4, 0.8),
        ('Vieux article', 'Contenu c', 'https://x/3', now - timedelta(hours=200), 'https://f.example/eco', 'roberta', 0.1, 0.1, 0.7),
        ('Futur', 'Contenu d', 'https://x/4', now + timedelta(days=3), 'https://f.example/eco', 'roberta', 0.1, 0.1, 0.7),
    ]
    for t, c, l, d, f, m, s, r, conf in rows:
        cur.execute("INSERT INTO articles (title, content, link, pub_date, feed_url, analysis_model, sentiment_score, roberta_score, sentiment_confidence) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", (t, c, l, d, f, m, s, r, conf))
    cur.execute("INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (1, 'eco', 0.6), (1, 'sport', 0.2), (2, 'eco', 0.9)")
    conn.commit()
    conn.close()
    manager = PostgresDatabaseManager.__new__(PostgresDatabaseManager)
    manager.db_url = PG_URL
    ra._table_ready = False
    yield manager
    conn = psycopg2.connect(PG_URL)
    conn.cursor().execute("DROP TABLE IF EXISTS ia_reports; DROP TABLE IF EXISTS theme_analyses; DROP TABLE IF EXISTS articles; "
                          "DROP TABLE IF EXISTS themes; DROP TABLE IF EXISTS rss_feeds")
    conn.commit()
    conn.close()
    ra._table_ready = False


def test_fetch_pool_on_real_postgres(db):
    pool = rc.fetch_pool(db, hours=48)
    titles = [a['title'] for a in pool['articles']]
    assert titles == ['Résultats trimestriels', 'Pétrole et sanctions']        # fenêtre 48 h, pas de date future, du plus récent
    first = pool['articles'][0]
    assert first['source'] == 'Flux Éco' and first['analysis_model'] == 'deferred'
    assert [(t['t'], t['c']) for t in first['themes']] == [('eco', pytest.approx(0.6)), ('sport', pytest.approx(0.2))]
    assert pool['articles'][1]['source'] == 'g.example'                      # repli : domaine du flux
    assert pool['themes'] == {'eco': 'Économie', 'sport': 'Sport'} and pool['feed_categories']['https://f.example/eco'] == 'Économie'


def test_domain_selection_uses_user_themes_and_marks_unscored(db):
    pool = rc.fetch_pool(db, hours=48)
    corpus = rc.select_corpus(pool['articles'], 'economique-strategique', themes=pool['themes'],
                              feed_categories=pool['feed_categories'], now=datetime.utcnow())
    got = {a['title']: a for a in corpus['articles']}
    assert set(got) == {'Résultats trimestriels', 'Pétrole et sanctions'}    # le thème « eco » rend pertinent un titre sans mot du lexique
    assert got['Résultats trimestriels']['scored'] is False and got['Pétrole et sanctions']['scored'] is True


def _doc(text=fx.REPORT_FR, when=None):
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    return rd.render_report(raw_text=text, report_type='synthese', lang='fr', corpus=corpus, snapshot=fx.SNAPSHOT,
                            model='stub', generated_at=when or datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))


def test_archive_is_idempotent_and_keeps_everything(db, tmp_path):
    doc = _doc()
    first = ra.save_report(db, domain='economique-strategique', lang='fr', html=doc['html'], document=doc, model='m', provider='p',
                           articles_used=12, rag_docs=1, snapshot=fx.SNAPSHOT, corpus_stats=doc['stats'], query='requête type', archive_dir=tmp_path)
    again = ra.save_report(db, domain='economique-strategique', lang='fr', html=doc['html'], document=doc, model='m', provider='p', archive_dir=tmp_path)
    assert first and first == again                                           # même (domaine, langue, date) : pas de doublon
    row = ra.get_report(db, first)
    assert row['html'] == doc['html'] and row['markdown'] == doc['markdown'] and row['query'] == 'requête type'
    assert row['title'] == 'Synthèse stratégique' and row['generated_at'].startswith('2026-10-08T16:00')
    assert [s['title'] for s in row['sections']][0].startswith('1.') and row['quality']['sections'] == 7
    assert row['citations'] and row['chains'] and row['snapshot']['vix']['value'] == 23.6


def test_archive_list_filters_search_neighbours_twin_latest(db, tmp_path):
    ids = {}
    for key, lang, hour in (('a', 'fr', 7), ('b', 'fr', 12), ('c', 'en', 12), ('d', 'fr', 16)):
        doc = _doc(when=datetime(2026, 10, 8, hour, 0, tzinfo=timezone.utc))
        doc['lang'] = lang
        ids[key] = ra.save_report(db, domain='economique-strategique', lang=lang, html=doc['html'], document=doc, archive_dir=tmp_path)
    other = _doc(text='## 1. Autre\nUn texte sur la mer de Chine.', when=datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc))
    ids['g'] = ra.save_report(db, domain='geopolitique-securite', lang='fr', html=other['html'], document=other, archive_dir=tmp_path)

    everything = ra.list_reports(db)
    assert everything['total'] == 5 and [i['id'] for i in everything['items']][0] == ids['d']        # du plus récent au plus ancien
    assert 'html' not in everything['items'][0]
    assert ra.list_reports(db, domain='economique-strategique', lang='fr')['total'] == 3
    assert [i['id'] for i in ra.list_reports(db, q='mer de chine')['items']] == [ids['g']]
    assert [i['id'] for i in ra.list_reports(db, limit=2, offset=2)['items']] == [ids['b'], ids['g']]     # pagination

    mid = ra.get_report(db, ids['b'])
    assert ra.neighbours(db, mid) == {'previous': ids['a'], 'next': ids['d']}
    assert ra.twin(db, mid) == {'id': ids['c'], 'lang': 'en'}                                  # même cycle, autre langue
    assert ra.twin(db, ra.get_report(db, ids['a'])) is None                                  # anglais le plus proche à 5 h : pas de faux jumeau
    assert ra.latest(db, 'economique-strategique', 'fr')['id'] == ids['d']
    assert ra.latest(db, 'economique-strategique', 'es') is None


# ── Résilience : fichier d'abord, base ensuite ───────────────────────────────

def test_report_is_written_to_disk_then_moved_to_stored_once_in_the_database(db, tmp_path):
    doc = _doc()
    rid = ra.save_report(db, domain='economique-strategique', lang='fr', html=doc['html'], document=doc, archive_dir=tmp_path)
    assert rid
    assert not list((tmp_path / 'pending').glob('*.json.gz'))
    stored = list((tmp_path / 'stored' / '2026' / '10').glob('*.json.gz'))
    assert [p.name for p in stored] == ['economique-strategique_fr_202610081600.json.gz']
    copy = ra._read_gz(stored[0])
    assert copy['html'] == doc['html'] and copy['markdown'] == doc['markdown'] and copy['domain'] == 'economique-strategique'


def test_a_report_generated_while_the_database_is_down_is_kept_and_replayed(db, tmp_path):
    class DownDb:
        def get_connection(self):
            raise RuntimeError('connection refused')
    doc = _doc()
    assert ra.save_report(DownDb(), domain='economique-strategique', lang='fr', html=doc['html'], document=doc, archive_dir=tmp_path) is None
    pending = list((tmp_path / 'pending').glob('*.json.gz'))
    assert len(pending) == 1                                                # rien n'est perdu
    assert ra.list_reports(db)['total'] == 0
    assert ra.replay_pending(DownDb(), tmp_path) == 0 and len(list((tmp_path / 'pending').glob('*.json.gz'))) == 1   # base encore HS : on garde
    assert ra.replay_pending(db, tmp_path) == 1                             # base revenue : rejeu
    assert not list((tmp_path / 'pending').glob('*.json.gz')) and ra.list_reports(db)['total'] == 1
    assert ra.replay_pending(db, tmp_path) == 0                             # idempotent


def test_table_can_be_rebuilt_from_the_files_without_duplicates(db, tmp_path):
    import psycopg2
    for hour in (8, 12):
        doc = _doc(when=datetime(2026, 10, 8, hour, 0, tzinfo=timezone.utc))
        ra.save_report(db, domain='economique-strategique', lang='fr', html=doc['html'], document=doc, archive_dir=tmp_path)
    assert ra.verify(db, tmp_path) == {'db': 2, 'files': 2, 'pending': 0, 'missing_in_db': [], 'missing_files': []}
    conn = psycopg2.connect(PG_URL)
    conn.cursor().execute("DROP TABLE ia_reports")                          # base « perdue »
    conn.commit()
    conn.close()
    ra._table_ready = False
    lost = ra.verify(db, tmp_path)
    assert lost['db'] == 0 and len(lost['missing_in_db']) == 2
    assert ra.restore_from_files(db, tmp_path) == {'files': 2, 'inserted': 2, 'already': 0, 'unreadable': 0}
    assert ra.restore_from_files(db, tmp_path) == {'files': 2, 'inserted': 0, 'already': 2, 'unreadable': 0}   # rejouable
    assert ra.list_reports(db)['total'] == 2 and ra.verify(db, tmp_path)['missing_in_db'] == []


def test_unreadable_file_is_reported_not_fatal(db, tmp_path):
    (tmp_path / 'stored' / '2026' / '10').mkdir(parents=True)
    (tmp_path / 'stored' / '2026' / '10' / 'corrompu.json.gz').write_bytes(b'pas du gzip')
    assert ra.restore_from_files(db, tmp_path) == {'files': 1, 'inserted': 0, 'already': 0, 'unreadable': 1}
