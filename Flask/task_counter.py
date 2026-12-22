"""
Compteur de taches cumulees en PostgreSQL.

Source de verite du compteur "Taches cumulees" de la homepage.
Avant : celery_results = dbsize(Redis DB1) = nombre de cles de resultat
NON EXPIREES (TTL 1h) -> volumetrie volatile, pas un cumul.

Ici : table PG system_counters, incrementee ATOMIQUEMENT a chaque tache Celery
terminee (signal task_postrun enregistre dans Flask/celery_app.py), lue par le
snapshot homepage. Le cumul survit aux restarts (PG, pas Redis).

Standalone : aucune dependance Flask/Celery. psycopg2 + DATABASE_URL uniquement.
"""

import logging
import os

logger = logging.getLogger(__name__)

COUNTER_KEY = 'tasks_completed'

# Garde module : le CREATE TABLE IF NOT EXISTS ne tourne qu'une fois par process.
_table_checked = False


def _db_url():
    url = os.environ.get('DATABASE_URL', '')
    if url:
        return url
    for candidate in ('.env', '/var/www/geopol/.env'):
        if os.path.isfile(candidate):
            try:
                with open(candidate, 'r', encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith('DATABASE_URL='):
                            return line.split('=', 1)[1].strip().strip('"').strip("'")
            except Exception:
                pass
    return ''


def _connect():
    """Connexion psycopg2 (None si DATABASE_URL absent ou psycopg2 indisponible).

    Ne JAMAIS lever : appelé depuis le signal task_postrun et le snapshot —
    un compteur ne doit pas faire échouer une tâche ni un build.
    """
    try:
        import psycopg2
    except Exception as e:
        logger.warning("[TASK_COUNTER] psycopg2 indisponible: %s", e)
        return None
    url = _db_url()
    if not url:
        return None
    try:
        return psycopg2.connect(url, connect_timeout=5)
    except Exception as e:
        logger.warning("[TASK_COUNTER] connexion PG: %s", e)
        return None


def ensure_table():
    """CREATE TABLE IF NOT EXISTS — idempotent, execute au plus une fois par process."""
    global _table_checked
    if _table_checked:
        return
    conn = _connect()
    if conn is None:
        return
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS system_counters (
                    counter_key TEXT PRIMARY KEY,
                    value BIGINT NOT NULL DEFAULT 0,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
        conn.commit()
        _table_checked = True
    except Exception as e:
        logger.warning("[TASK_COUNTER] ensure_table: %s", e)
    finally:
        conn.close()


def increment_task_counter():
    """Incrémente le compteur (upsert atomique). Appelé par le signal task_postrun."""
    ensure_table()
    conn = _connect()
    if conn is None:
        return
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO system_counters (counter_key, value)
                VALUES (%s, 1)
                ON CONFLICT (counter_key)
                DO UPDATE SET value = system_counters.value + 1, updated_at = NOW()
            """, (COUNTER_KEY,))
        conn.commit()
    except Exception as e:
        logger.warning("[TASK_COUNTER] increment: %s", e)
    finally:
        conn.close()


def get_task_counter():
    """Valeur cumulee actuelle (0 si jamais incremente / table absente)."""
    ensure_table()
    conn = _connect()
    if conn is None:
        return 0
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT value FROM system_counters WHERE counter_key = %s",
                (COUNTER_KEY,)
            )
            row = cur.fetchone()
        return int(row[0]) if row else 0
    except Exception as e:
        logger.warning("[TASK_COUNTER] get: %s", e)
        return 0
    finally:
        conn.close()
