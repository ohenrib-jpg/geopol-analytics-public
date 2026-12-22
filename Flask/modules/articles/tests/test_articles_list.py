"""
GET /api/articles (Flask/modules/articles/routes.py).

Régression : un flux RSS mal horodaté (article « daté » trois semaines dans le
futur) prenait la première place de tous les « derniers articles » du dashboard
(Veille RSS, bandeau d'actualités), puisque la liste est triée par date décroissante.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from flask import Flask

from Flask.database import DatabaseManager
from Flask.modules.articles.routes import create_articles_blueprint


def _ts(days_ago):
    return (datetime.now() - timedelta(days=days_ago)).strftime('%Y-%m-%d %H:%M:%S')


@pytest.fixture
def client(tmp_path):
    db = DatabaseManager(str(tmp_path / 'articles.db'))
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO themes (id, name, color) VALUES ('t1', 'Theme', '#fff')")
    for title, days_ago in (('recent', 0), ('older', 2), ('future', -20)):
        cur.execute("INSERT INTO articles (title, content, link, pub_date) VALUES (?, ?, ?, ?)",
                    (title, title, 'http://x/' + title, _ts(days_ago)))
        cur.execute("INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, 't1', 0.9)",
                    (cur.lastrowid,))
    conn.commit()
    conn.close()

    app = Flask(__name__)
    app.config['TESTING'] = True
    app.register_blueprint(create_articles_blueprint(SimpleNamespace(db_manager=db)), url_prefix='/api')
    return app.test_client()


def titles(resp):
    return [a['title'] for a in resp.get_json()['articles']]


def test_future_dated_articles_are_not_listed(client):
    assert titles(client.get('/api/articles?limit=10')) == ['recent', 'older']


def test_future_dated_articles_are_not_listed_for_a_theme(client):
    assert titles(client.get('/api/articles?limit=10&theme=t1')) == ['recent', 'older']
