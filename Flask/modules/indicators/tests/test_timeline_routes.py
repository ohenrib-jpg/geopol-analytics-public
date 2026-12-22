"""
Routes /api/stats, /api/stats/timeline et /api/stats/timeline/themes
(Flask/modules/indicators/routes.py).

Régressions couvertes :
- le jour courant disparaissait de la timeline (LIMIT days en ordre croissant) ;
- la timeline filtrée par thème ignorait ?days= et codait 30 jours en dur ;
- les dates sortaient en RFC 822 avec PostgreSQL (le front ne savait pas les lire) ;
- une timeline vide était remplacée par des données inventées ;
- les articles datés dans le futur créaient un point fantôme.

Par défaut les tests tournent sur SQLite. Pour les rejouer sur PostgreSQL
(moteur de production) : GEOPOL_TEST_DATABASE_URL=postgresql://... pytest ...
"""

import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from flask import Flask

from Flask.modules.indicators.routes import create_indicators_blueprint

PG_URL = os.environ.get('GEOPOL_TEST_DATABASE_URL')


def _ts(days_ago=0, hour=12):
    d = datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
    return d.strftime('%Y-%m-%d %H:%M:%S')


@pytest.fixture
def db(tmp_path):
    if PG_URL:
        from Flask.database_pg import PostgresDatabaseManager
        manager = PostgresDatabaseManager(PG_URL)
        conn = manager.get_connection()
        cur = conn.cursor()
        for table in ('theme_analyses', 'articles', 'themes'):
            cur.execute(f"DELETE FROM {table}")
        conn.commit()
        conn.close()
    else:
        from Flask.database import DatabaseManager
        manager = DatabaseManager(str(tmp_path / 'test.db'))
    return manager


@pytest.fixture
def client(db):
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.register_blueprint(create_indicators_blueprint(SimpleNamespace(db_manager=db)), url_prefix='/api')
    return app.test_client()


def _article(cur, title, pub_date, detailed):
    cur.execute(
        "INSERT INTO articles (title, content, link, pub_date, sentiment_type, detailed_sentiment, roberta_score) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (title, title, 'http://x/' + title, pub_date, detailed.split('_')[-1], detailed, 0.1))
    return cur.lastrowid


@pytest.fixture
def seeded(db):
    conn = db.get_connection()
    cur = conn.cursor()
    for tid, name in (('t_a', 'Theme A'), ('t_b', 'Theme B')):
        cur.execute("INSERT INTO themes (id, name, color) VALUES (?, ?, ?)", (tid, name, '#fff'))
    ids = {
        'today_pos':  _article(cur, 'today_pos',  _ts(0, 8),  'positive'),
        'today_neg':  _article(cur, 'today_neg',  _ts(0, 9),  'negative'),
        'yest_neu':   _article(cur, 'yest_neu',   _ts(1),     'neutral_negative'),
        'yest_pos':   _article(cur, 'yest_pos',   _ts(1, 15), 'positive'),
        'old':        _article(cur, 'old',        _ts(40),    'negative'),
        'future':     _article(cur, 'future',     _ts(-20),   'positive'),
    }
    # today_pos : t_a ; yest_neu : t_a ET t_b (doit être compté une seule fois) ; old : t_a (hors fenêtre)
    for art, theme in (('today_pos', 't_a'), ('yest_neu', 't_a'), ('yest_neu', 't_b'), ('old', 't_a')):
        cur.execute("INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, ?, ?)",
                    (ids[art], theme, 0.8))
    conn.commit()
    conn.close()
    return ids


def _days(resp):
    return {row['date']: row for row in resp.get_json()['timeline']}


def test_global_timeline_includes_today_and_excludes_future(client, seeded):
    resp = client.get('/api/stats/timeline?days=30')
    rows = _days(resp)
    today = datetime.now().strftime('%Y-%m-%d')
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    assert today in rows, "le jour courant doit figurer dans la timeline"
    assert rows[today]['total'] == 2
    assert rows[yesterday]['total'] == 2
    # 'old' (J-40) hors fenêtre, 'future' (J+20) écarté
    assert sum(r['total'] for r in rows.values()) == 4


def test_dates_are_iso_days(client, seeded):
    for row in client.get('/api/stats/timeline?days=30').get_json()['timeline']:
        datetime.strptime(row['date'], '%Y-%m-%d')


def test_empty_timeline_is_not_fabricated(client):
    data = client.get('/api/stats/timeline?days=30').get_json()
    assert data['success'] is True
    assert data['timeline'] == []


def test_theme_timeline_counts_each_article_once(client, seeded):
    resp = client.get('/api/stats/timeline/themes?themes=t_a,t_b&days=30')
    rows = _days(resp)
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    assert rows[yesterday]['total'] == 1, "yest_neu est dans t_a ET t_b : un seul article"
    assert rows[yesterday]['neutral_negative'] == 1
    assert rows[datetime.now().strftime('%Y-%m-%d')]['positive'] == 1
    assert resp.get_json()['filtered_themes'] == ['t_a', 't_b']


def test_theme_timeline_honours_days(client, seeded):
    wide = _days(client.get('/api/stats/timeline/themes?themes=t_a&days=60'))
    narrow = _days(client.get('/api/stats/timeline/themes?themes=t_a&days=7'))
    assert sum(r['total'] for r in wide.values()) == 3      # today_pos + yest_neu + old
    assert sum(r['total'] for r in narrow.values()) == 2    # old (J-40) exclu


def test_theme_timeline_reports_stale_tagging(client, seeded, db):
    """Thème dont tous les articles classés sont anciens : courbe vide MAIS last_tagged renseigné."""
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO themes (id, name, color) VALUES (?, ?, ?)", ('t_stale', 'Stale', '#fff'))
    cur.execute("INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, ?, ?)",
                (seeded['old'], 't_stale', 0.9))
    conn.commit()
    conn.close()

    data = client.get('/api/stats/timeline/themes?themes=t_stale&days=30').get_json()
    assert data['timeline'] == []
    assert data['last_tagged'] is not None
    assert data['last_tagged'][:10] == (datetime.now() - timedelta(days=40)).strftime('%Y-%m-%d')


def test_theme_timeline_unknown_theme_is_empty(client, seeded):
    data = client.get('/api/stats/timeline/themes?themes=nope&days=30').get_json()
    assert data['timeline'] == [] and data['last_tagged'] is None


def test_theme_timeline_without_theme_falls_back_to_global(client, seeded):
    rows = _days(client.get('/api/stats/timeline/themes?days=30'))
    assert sum(r['total'] for r in rows.values()) == 4


def test_stats_theme_days_window(client, seeded):
    all_time = client.get('/api/stats').get_json()['theme_stats']
    windowed = client.get('/api/stats?theme_days=7').get_json()
    assert all_time['t_a']['article_count'] == 3
    assert windowed['theme_stats']['t_a']['article_count'] == 2
    assert windowed['theme_stats']['t_b']['article_count'] == 1
    assert windowed['theme_days'] == 7
    assert windowed['theme_last_tagged'] is not None


def test_stats_theme_days_ignores_garbage(client, seeded):
    assert client.get('/api/stats?theme_days=abc').get_json()['theme_days'] is None
