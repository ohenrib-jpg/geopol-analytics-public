"""Un lien inséré par un autre passage entre la vérification et l'insertion (audit fonctionnel du 17/12/2026, lot 3).

Journal du serveur (A18) : 89 759 « [INFO] Nouvel article (ID: None) » en 30 jours. `save_article` vérifie que le lien
est absent, analyse le sentiment, puis insère avec `INSERT OR IGNORE` (`ON CONFLICT DO NOTHING` sous PostgreSQL). Quand
un autre passage a inséré le même lien entre-temps, rien n'est inséré, mais le journal annonçait un nouvel article.

Doublures : la base est SQLite, et la course est simulée par un curseur qui cache le lien à la vérification seulement.
L'insertion, elle, se heurte au vrai lien déjà présent. Ces doublures prouvent la logique, pas le comportement des deux
passages concurrents sur le serveur ; le contrôle réel : le journal de geopol-data-worker ne doit plus contenir
« Nouvel article (ID: None) » (`journalctl -u geopol-data-worker --since -1d | grep -c "Nouvel article (ID: None)"`).
"""
import importlib
import sqlite3
import sys
import types
from pathlib import Path

import pytest

from Flask import rss_health as h

SCHEMA = """CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, content TEXT, link TEXT UNIQUE, pub_date TEXT,
            feed_url TEXT, sentiment_score REAL, sentiment_type TEXT, detailed_sentiment TEXT,
            sentiment_confidence REAL, analysis_model TEXT, roberta_score REAL)"""


class _RaceCursor:
    """Cache le lien à la requête de vérification : l'autre passage n'avait pas encore validé son insertion."""

    def __init__(self, cur):
        self._cur = cur
        self._hide = False

    def execute(self, query, params=()):
        self._hide = query.strip().startswith('SELECT id FROM articles WHERE link')
        self._cur.execute(query, params)
        return self

    def fetchone(self):
        return None if self._hide else self._cur.fetchone()

    @property
    def rowcount(self):
        return self._cur.rowcount

    @property
    def lastrowid(self):
        return self._cur.lastrowid


class _RaceConn:
    def __init__(self, conn):
        self._c = conn

    def cursor(self):
        return _RaceCursor(self._c.cursor())

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    def close(self):
        self._c.close()


class _Db:
    def __init__(self, path, race):
        self.path, self.race = path, race

    def get_connection(self):
        c = sqlite3.connect(self.path)
        return _RaceConn(c) if self.race else c


@pytest.fixture
def rm(monkeypatch):
    flask_dir = str(Path(h.__file__).parent)
    monkeypatch.syspath_prepend(flask_dir)
    for name, attr in (('database', 'DatabaseManager'), ('theme_analyzer', 'ThemeAnalyzer')):
        mod = types.ModuleType(name)
        setattr(mod, attr, type(attr, (), {'__init__': lambda self, *a, **k: None}))
        monkeypatch.setitem(sys.modules, name, mod)
    sys.modules.pop('rss_manager', None)
    yield importlib.import_module('rss_manager')
    sys.modules.pop('rss_manager', None)


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / 'articles.db')
    c = sqlite3.connect(p)
    c.execute(SCHEMA)
    c.execute("INSERT INTO articles (title, link, feed_url) VALUES ('déjà là', 'https://x/1', 'http://autre-flux')")
    c.commit()
    c.close()
    return p


ARTICLE = {'title': 'Titre', 'content': 'Texte', 'link': 'https://x/1', 'pub_date': '2026-12-17 10:00:00'}


def test_a_link_inserted_meanwhile_is_not_announced_as_a_new_article(rm, path, capsys):
    mgr = rm.RSSManager(_Db(path, race=True))
    assert mgr.save_article(dict(ARTICLE), 'http://flux') is None
    out = capsys.readouterr().out
    assert 'Nouvel article' not in out
    assert 'déjà enregistré par un autre passage' in out
    c = sqlite3.connect(path)
    assert c.execute("SELECT count(*), max(title) FROM articles").fetchone() == (1, 'déjà là')   # rien n'est écrasé
    c.close()


def test_a_really_new_article_is_still_announced_with_its_id(rm, path, capsys):
    mgr = rm.RSSManager(_Db(path, race=False))
    new_id = mgr.save_article(dict(ARTICLE, link='https://x/2'), 'http://flux')
    assert new_id == 2
    assert f'Nouvel article (ID: {new_id})' in capsys.readouterr().out
