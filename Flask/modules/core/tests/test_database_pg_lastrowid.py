"""
PgCursor.lastrowid (Flask/database_pg.py).

Régression : lastrowid était lu avec `SELECT lastval()`, c'est-à-dire la dernière
séquence utilisée dans la session. Un trigger RAG (fn_rag_enqueue) insère dans
rag_reindex_queue après chaque INSERT sur articles / social_posts / demographic_data :
lastrowid renvoyait l'id de la file RAG au lieu de celui de l'article. L'étiquetage
thématique des nouveaux articles (RSSManager.process_article) visait alors un autre
identifiant : plus aucun article récent n'était classé par thème.

PostgreSQL requis : GEOPOL_TEST_DATABASE_URL=postgresql://... pytest ...
"""

import os

import pytest

PG_URL = os.environ.get('GEOPOL_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not PG_URL, reason='GEOPOL_TEST_DATABASE_URL non défini (PostgreSQL requis)')


@pytest.fixture
def conn():
    from Flask.database_pg import PostgresDatabaseManager
    manager = PostgresDatabaseManager(PG_URL)
    connection = manager.get_connection()
    cur = connection.cursor()
    for table in ('theme_analyses', 'articles', 'themes'):
        cur.execute(f"DELETE FROM {table}")
    connection.commit()
    yield connection
    connection.rollback()
    connection.close()


def _insert_article(cur, n):
    cur.execute("INSERT INTO articles (title, content, link, pub_date) VALUES (?, ?, ?, ?)",
                (f't{n}', 'c', f'http://x/{n}', '2026-10-04 10:00:00'))
    return cur.lastrowid


def _article_id(cur, n):
    cur.execute("SELECT id FROM articles WHERE link = ?", (f'http://x/{n}',))
    return cur.fetchone()[0]


def test_lastrowid_is_the_article_id_despite_the_rag_trigger(conn):
    cur = conn.cursor()
    # Le mécanisme du défaut, reproduit dans la transaction du test (annulée à la fin) : un déclencheur qui insère dans
    # une autre table à séquence après chaque article. La file RAG qui le faisait en production est retirée depuis le
    # 17/12/2026 (test_rag_queue_removed.py) ; lastrowid doit rester juste face à tout déclencheur de ce genre.
    cur.execute("CREATE TABLE lastrowid_side (id SERIAL PRIMARY KEY, ref TEXT)")
    cur.execute("""CREATE FUNCTION fn_lastrowid_side() RETURNS TRIGGER AS $$
                   BEGIN INSERT INTO lastrowid_side (ref) VALUES (NEW.id::TEXT); RETURN NEW; END; $$ LANGUAGE plpgsql""")
    cur.execute("CREATE TRIGGER lastrowid_side_trg AFTER INSERT ON articles FOR EACH ROW EXECUTE FUNCTION fn_lastrowid_side()")
    # Désaligne volontairement la séquence de l'autre table de celle des articles
    for _ in range(40):
        cur.execute("INSERT INTO lastrowid_side (ref) VALUES ('0')")
    ids = [_insert_article(cur, n) for n in range(3)]
    assert ids == [_article_id(cur, n) for n in range(3)]


def test_lastrowid_is_none_when_the_insert_is_ignored(conn):
    cur = conn.cursor()
    first = _insert_article(cur, 0)
    assert first is not None
    cur.execute("INSERT OR IGNORE INTO articles (title, content, link, pub_date) VALUES (?, ?, ?, ?)",
                ('again', 'c', 'http://x/0', '2026-10-04 10:00:00'))   # lien déjà présent
    assert cur.rowcount == 0 and cur.lastrowid is None


def test_lastrowid_for_a_table_without_id_serial_does_not_break(conn):
    cur = conn.cursor()
    # themes a une clé texte : pas de séquence « id », le repli ne doit pas lever d'erreur
    cur.execute("INSERT INTO themes (id, name, color) VALUES (?, ?, ?)", ('t_x', 'X', '#fff'))
    cur.execute("SELECT COUNT(*) FROM themes WHERE id = ?", ('t_x',))
    assert cur.fetchone()[0] == 1, "la transaction doit rester utilisable après le repli"
