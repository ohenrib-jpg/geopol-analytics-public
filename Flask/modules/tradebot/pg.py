"""
Connexions PostgreSQL directes du Trade-Bot (A05, audit du 14 octobre 2026 ; plan T3 du 15 octobre 2026).

Les routes, le journal d'audit et le dossier de decision ouvraient une connexion psycopg2 par appel, sans aucun delai :
une base lente ou saturee bloquait sans fin le processus (worker web ou Celery). Desormais :
- un pool par processus, recree apres un fork (gunicorn et Celery forkent apres l'import des modules) ;
- 5 s pour se connecter, 5 s par requete (statement_timeout, transactionnel), plus long sur demande (exports) ;
- pool plein : une connexion directe avec les memes delais plutot qu'une attente ;
- une connexion cassee n'est jamais rendue au pool.
"""

import logging
import os
import threading
from contextlib import contextmanager

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 5
STATEMENT_TIMEOUT_MS = 5000
EXPORT_TIMEOUT_MS = 30000
POOL_MIN, POOL_MAX = 1, 8

_lock = threading.Lock()
_pool = None
_pool_pid = None


def dsn() -> str:
    url = os.environ.get('DATABASE_URL', '')
    if not url:
        raise RuntimeError('DATABASE_URL not configured')
    return url


def connect_kwargs() -> dict:
    return {'connect_timeout': CONNECT_TIMEOUT_S, 'options': f'-c statement_timeout={STATEMENT_TIMEOUT_MS}'}


def _get_pool():
    global _pool, _pool_pid
    pid = os.getpid()
    with _lock:
        if _pool is None or _pool_pid != pid:
            from psycopg2.pool import ThreadedConnectionPool
            _pool = ThreadedConnectionPool(POOL_MIN, POOL_MAX, dsn(), **connect_kwargs())
            _pool_pid = pid
        return _pool


def connect():
    """Connexion directe, avec les memes delais que le pool."""
    import psycopg2
    return psycopg2.connect(dsn(), **connect_kwargs())


@contextmanager
def cursor(dict_rows: bool = True, statement_timeout_ms: int = STATEMENT_TIMEOUT_MS):
    """Curseur dans une transaction : commit a la sortie, rollback sur exception."""
    import psycopg2.extras
    from psycopg2.pool import PoolError

    pool = None
    try:
        pool = _get_pool()
        conn = pool.getconn()
    except PoolError:
        logger.warning("[TRADEBOT-PG] Pool plein (%d connexions) : connexion directe", POOL_MAX)
        pool, conn = None, connect()
    broken = False
    try:
        factory = psycopg2.extras.RealDictCursor if dict_rows else None
        with conn.cursor(cursor_factory=factory) as cur:
            if statement_timeout_ms != STATEMENT_TIMEOUT_MS:
                cur.execute('SET LOCAL statement_timeout = %s', (int(statement_timeout_ms),))
            yield cur
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            broken = True
        raise
    finally:
        broken = broken or bool(getattr(conn, 'closed', 0))
        if pool is not None:
            pool.putconn(conn, close=broken)
        else:
            conn.close()
