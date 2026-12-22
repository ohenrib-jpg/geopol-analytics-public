"""
File RAG PostgreSQL retirée (audit fonctionnel du 17/12/2026, B1.4 ; Flask/database_pg.py).

Six déclencheurs (`rag_trg_*`, fonction `fn_rag_enqueue`) ajoutaient une ligne à `rag_reindex_queue` à chaque insertion
et à chaque mise à jour d'un article, d'un message social ou d'une donnée démographique. Depuis la migration vers
PostgreSQL, rien ne lisait cette table ; le relevé A15 du 16/12/2026 lui comptait 8 084 731 lignes.

Ces tests tournent sur une vraie base PostgreSQL, comme `test_database_pg_lastrowid.py` :
GEOPOL_TEST_DATABASE_URL=postgresql://... pytest ...
Ils prouvent le comportement du schéma ; l'état du serveur se contrôle par la commande donnée dans la PR.
"""

import os
import threading
import time

import pytest

PG_URL = os.environ.get('GEOPOL_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not PG_URL, reason='GEOPOL_TEST_DATABASE_URL non défini (PostgreSQL requis)')

TRIGGERS = {f'rag_trg_{table}_{event}': table
            for table in ('articles', 'demographic_data', 'social_posts') for event in ('insert', 'update')}


def _raw():
    import psycopg2
    return psycopg2.connect(PG_URL)


def _leftovers(cur):
    cur.execute("SELECT tgname FROM pg_trigger WHERE tgname LIKE 'rag_trg_%%'")
    triggers = sorted(r[0] for r in cur.fetchall())
    cur.execute("SELECT to_regclass('rag_reindex_queue') IS NOT NULL")
    table = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM pg_proc WHERE proname = 'fn_rag_enqueue'")
    function = cur.fetchone()[0] > 0
    return triggers, table, function


def _install_old_queue():
    """La file telle que le schéma la créait jusqu'au 16/12/2026 (table, fonction, six déclencheurs)."""
    conn = _raw()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS rag_reindex_queue (
                       id SERIAL PRIMARY KEY, domain TEXT NOT NULL, record_id TEXT, table_name TEXT NOT NULL,
                       operation TEXT NOT NULL DEFAULT 'insert', status TEXT NOT NULL DEFAULT 'pending',
                       queued_at TIMESTAMP DEFAULT NOW(), processed_at TIMESTAMP, error_msg TEXT)""")
    cur.execute("""CREATE OR REPLACE FUNCTION fn_rag_enqueue() RETURNS TRIGGER AS $$
                   BEGIN
                       INSERT INTO rag_reindex_queue (domain, record_id, table_name, operation)
                       VALUES (TG_ARGV[0], NEW.id::TEXT, TG_TABLE_NAME, LOWER(TG_OP));
                       RETURN NEW;
                   END; $$ LANGUAGE plpgsql""")
    for name, table in TRIGGERS.items():
        event = name.rsplit('_', 1)[1].upper()
        cur.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
        cur.execute(f"CREATE TRIGGER {name} AFTER {event} ON {table} FOR EACH ROW EXECUTE FUNCTION fn_rag_enqueue('x')")
    conn.commit()
    conn.close()


def _manager():
    from Flask.database_pg import PostgresDatabaseManager
    return PostgresDatabaseManager(PG_URL)


def test_the_schema_does_not_create_the_rag_queue():
    manager = _manager()
    conn = _raw()
    cur = conn.cursor()
    assert _leftovers(cur) == ([], False, False)
    conn.close()
    assert manager is not None


def test_starting_up_removes_a_queue_left_by_the_old_schema():
    _manager()                          # schéma en place (tables articles, social_posts, demographic_data)
    _install_old_queue()
    conn = _raw()
    cur = conn.cursor()
    assert _leftovers(cur) == (sorted(TRIGGERS), True, True)        # l'état du serveur avant correction
    conn.close()

    _manager()                          # un démarrage

    conn = _raw()
    cur = conn.cursor()
    assert _leftovers(cur) == ([], False, False)
    conn.close()


def test_inserting_and_updating_an_article_writes_nothing_else():
    manager = _manager()
    conn = manager.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO articles (title, content, link, pub_date) VALUES (?, ?, ?, ?)",
                ('t', 'c', 'http://rag-test/1', '2026-12-17 10:00:00'))
    article_id = cur.lastrowid
    cur.execute("UPDATE articles SET sentiment_type = ? WHERE id = ?", ('neutral', article_id))
    conn.commit()
    raw = _raw()
    rcur = raw.cursor()
    rcur.execute("SELECT to_regclass('rag_reindex_queue') IS NOT NULL")
    assert rcur.fetchone()[0] is False
    rcur.execute("DELETE FROM articles WHERE link = 'http://rag-test/1'")
    raw.commit()
    raw.close()
    conn.close()


def test_a_busy_table_delays_the_removal_without_blocking_startup():
    manager = _manager()
    _install_old_queue()
    holder = _raw()
    hcur = holder.cursor()
    hcur.execute("LOCK TABLE articles IN ACCESS SHARE MODE")      # une lecture en cours sur articles
    started = time.monotonic()
    try:
        done = manager._drop_rag_queue()
        waited = time.monotonic() - started
        assert done is False                                      # rien n'est levé : le démarrage continue
        assert waited < 15                                        # attente bornée (5 s par verrou demandé)
        conn = _raw()
        cur = conn.cursor()
        assert _leftovers(cur) == (sorted(TRIGGERS), True, True)  # transaction annulée : rien de partiel
        conn.close()
    finally:
        holder.rollback()
        holder.close()
    assert manager._drop_rag_queue() is True                      # verrou libéré : le démarrage suivant réussit
    conn = _raw()
    cur = conn.cursor()
    assert _leftovers(cur) == ([], False, False)
    conn.close()
