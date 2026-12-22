"""Séries de presse de RESONANCE (lot 7 de l'audit fonctionnel, 20/12/2026).

A18 : « [RESONANCE] media_volume / media_sentiment : invalid input syntax for type interval: "%s days" », 240 + 240
fois en 30 jours. Le traducteur de PgConnection double tout % d'un littéral ; INTERVAL '%s days' arrivait tel quel à
PostgreSQL et les deux séries de presse n'entraient jamais dans les corrélations d'OMEGA. Une fois l'intervalle réparé,
les articles non analysés (`deferred`, score 0,0) seraient comptés comme neutres : ils sont écartés.

Base PostgreSQL de test réelle (GEOPOL_TEST_DATABASE_URL), connexion par PgConnection comme en production ; sans elle,
le test ne s'exécute pas (requête propre à PostgreSQL). Contrôle sur le serveur : plus de ligne « [RESONANCE] media_* »
en avertissement dans le journal de geopol-slow-worker.
"""

import os
from datetime import datetime, timedelta

import pytest

PG_URL = os.environ.get('GEOPOL_TEST_DATABASE_URL')


@pytest.fixture
def pg(monkeypatch):
    if not PG_URL:
        pytest.skip('GEOPOL_TEST_DATABASE_URL non défini (PostgreSQL requis)')
    from Flask.database_pg import PostgresDatabaseManager
    from Flask.lib import omega_resonance
    manager = PostgresDatabaseManager(PG_URL)
    conn = manager.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM theme_analyses")
    cur.execute("DELETE FROM articles")
    day = datetime.now() - timedelta(days=1)
    rows = [(f'a{i}', f'http://a/{i}', day, -0.5, -0.5, 0.9, 'roberta') for i in range(6)]          # analysés
    rows += [(f'd{i}', f'http://d/{i}', day, 0.0, 0.0, 0.0, 'deferred') for i in range(10)]         # non analysés
    for title, link, pub, score, roberta, conf, model in rows:
        cur.execute("INSERT INTO articles (title, content, link, pub_date, sentiment_score, roberta_score, "
                    "sentiment_confidence, analysis_model, sentiment_type) VALUES (%s, '', %s, %s, %s, %s, %s, %s, %s)",
                    (title, link, pub, score, roberta, conf, model, 'neutral' if model == 'deferred' else 'negative'))
    conn.commit()
    conn.close()
    monkeypatch.setattr(omega_resonance, '_get_db_connection', manager.get_connection)
    return omega_resonance


def test_press_volume_is_read_through_the_production_connection(pg):
    series = pg._extract_media_volume(days=30)
    assert [p['value'] for p in series] == [16.0]


def test_press_sentiment_leaves_out_unanalysed_articles(pg):
    series = pg._extract_media_sentiment(days=30)
    assert len(series) == 1
    assert series[0]['value'] == pytest.approx(-0.5)        # pas -0,1875 : les 10 articles non analysés sont écartés
