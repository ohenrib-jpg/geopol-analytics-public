"""
Shared Redis + SQLite Tier-2 + PostgreSQL Tier-3 cache utility.
Replaces all scattered _redis_set/_redis_get/_redis_conn helpers.

Write side (Celery tasks):
    from Flask.utils.redis_cache import redis_set, redis_conn, persist_indicator
    redis_set('sec:threats:apt', data, ttl=21600)
    persist_indicator('cascade_index', {'score': 0.72, 'signals': [...]})

Read side (routes):
    from Flask.utils.redis_cache import redis_get
    data = redis_get('sec:threats:apt')  # Redis first, SQLite fallback

Tier-3 timeseries (OMEGA/Archiviste):
    from Flask.utils.redis_cache import get_indicator_history
    series = get_indicator_history('facteur_z', days=30)
"""

import json
import logging
import os
import sqlite3
import threading
import time

logger = logging.getLogger(__name__)

# ── Redis connection (lazy singleton) ──────────────────────────────────────

_redis_client = None
_redis_lock = threading.Lock()


_redis_last_check = 0.0
_REDIS_CHECK_INTERVAL = 30  # ping toutes les 30s max, pas à chaque appel


def redis_conn():
    """Return a shared Redis connection. None if unavailable.

    Ping toutes les 30s max pour éviter un aller-retour réseau par appel.
    Reconnexion automatique si la connexion est perdue.
    """
    global _redis_client, _redis_last_check
    now = time.time()

    if _redis_client is not None:
        # Ping périodique (pas à chaque appel)
        if now - _redis_last_check < _REDIS_CHECK_INTERVAL:
            return _redis_client
        try:
            _redis_client.ping()
            _redis_last_check = now
            return _redis_client
        except Exception:
            _redis_client = None

    with _redis_lock:
        if _redis_client is not None:
            return _redis_client
        try:
            import redis
            _redis_client = redis.Redis(
                host='localhost', port=6379, db=0,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            _redis_client.ping()
            _redis_last_check = now
            return _redis_client
        except Exception:
            _redis_client = None
            return None


# ── SQLite Tier-2 (lazy singleton, WAL) ───────────────────────────────────

_INSTANCE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'instance')
_DB_PATH = os.path.join(_INSTANCE_DIR, 'redis_tier2.db')
_sqlite_local = threading.local()


def _get_sqlite():
    """Return a thread-local SQLite connection (WAL mode)."""
    conn = getattr(_sqlite_local, 'conn', None)
    if conn is not None:
        return conn
    try:
        os.makedirs(_INSTANCE_DIR, exist_ok=True)
        conn = sqlite3.connect(_DB_PATH, timeout=60, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=60000")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS kv (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                ttl   INTEGER DEFAULT 0,
                ts    REAL NOT NULL
            )
        """)
        conn.commit()
        _sqlite_local.conn = conn
        return conn
    except Exception as e:
        logger.warning("[CACHE:T2] SQLite init failed: %s", e)
        return None


# ── Public API ─────────────────────────────────────────────────────────────

def redis_set(key: str, data, ttl: int = 3600):
    """Write to Redis + SQLite tier-2 simultaneously."""
    payload = json.dumps(data, default=str, ensure_ascii=False)

    # Redis (fast path)
    try:
        r = redis_conn()
        if r:
            r.setex(key, ttl, payload)
    except Exception as e:
        logger.warning("[CACHE] Redis write %s failed: %s", key, e)

    # SQLite tier-2 (always)
    try:
        db = _get_sqlite()
        if db:
            db.execute(
                "INSERT OR REPLACE INTO kv (key, value, ttl, ts) VALUES (?, ?, ?, ?)",
                (key, payload, ttl, time.time())
            )
            db.commit()
    except Exception as e:
        logger.warning("[CACHE:T2] SQLite write %s failed: %s", key, e)
        # Recycle broken connection so next call gets a fresh one
        try:
            _sqlite_local.conn.close()
        except Exception:
            pass
        _sqlite_local.conn = None


def redis_get(key: str):
    """Read from Redis; on miss, fallback to SQLite tier-2.
    Returns parsed JSON (dict/list) or None.
    """
    # 1. Try Redis
    try:
        r = redis_conn()
        if r:
            val = r.get(key)
            if val:
                return json.loads(val)
    except Exception:
        global _redis_client
        _redis_client = None  # force reconnect au prochain appel

    # 2. Fallback to SQLite tier-2 (with staleness check)
    try:
        db = _get_sqlite()
        if db:
            row = db.execute(
                "SELECT value, ttl, ts FROM kv WHERE key = ?", (key,)
            ).fetchone()
            if row:
                age = time.time() - row[2]
                ttl = row[1] or 3600
                # Reject data older than 3x TTL — stale data is worse than no data
                max_age = ttl * 3
                if age > max_age:
                    logger.warning(
                        "[CACHE:T2] EXPIRED %s (age %.0fs > max %.0fs) — returning None",
                        key, age, max_age
                    )
                    return None
                logger.info("[CACHE:T2] Tier-2 hit for %s (age %.0fs, ttl %ds)", key, age, ttl)
                return json.loads(row[0])
    except Exception as e:
        logger.warning("[CACHE:T2] SQLite read %s failed: %s", key, e)
        try:
            _sqlite_local.conn.close()
        except Exception:
            pass
        _sqlite_local.conn = None

    return None


def tier2_read(key: str):
    """(valeur, âge en secondes) depuis le tier-2 SQLite, ou None. Même refus que redis_get au-delà de 3 × TTL ;
    l'âge rendu permet au lecteur de dire qu'une valeur est reportée (catalogue commun des sources, S3b)."""
    try:
        db = _get_sqlite()
        if not db:
            return None
        row = db.execute("SELECT value, ttl, ts FROM kv WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        age = time.time() - row[2]
        if age > (row[1] or 3600) * 3:
            return None
        return json.loads(row[0]), max(0.0, age)
    except Exception as e:
        logger.warning("[CACHE:T2] SQLite read %s failed: %s", key, e)
        return None


# ── PostgreSQL Tier-3 : timeseries persistantes ──────────────────────────────
# Historise chaque indicateur calculé pour permettre à OMEGA et l'Archiviste
# de mapper des chaînes causales sur le temps.

_pg_lock = threading.Lock()
_tier3_ready = None  # None = pas encore vérifié, True/False après


def _get_pg():
    """Return a PostgreSQL connection for Tier-3 writes."""
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url:
        return None
    try:
        import psycopg2
        return psycopg2.connect(db_url)
    except Exception as e:
        logger.warning("[CACHE:T3] PostgreSQL connect failed: %s", e)
        return None


def _ensure_tier3_table():
    """Create indicator_timeseries table if it doesn't exist (once per process)."""
    global _tier3_ready
    if _tier3_ready is not None:
        return _tier3_ready
    with _pg_lock:
        if _tier3_ready is not None:
            return _tier3_ready
        conn = _get_pg()
        if not conn:
            _tier3_ready = False
            return False
        try:
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS indicator_timeseries (
                    id         BIGSERIAL PRIMARY KEY,
                    indicator  VARCHAR(128) NOT NULL,
                    value      JSONB NOT NULL,
                    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_its_indicator_time
                ON indicator_timeseries (indicator, recorded_at DESC)
            """)
            conn.commit()
            _tier3_ready = True
            logger.info("[CACHE:T3] Table indicator_timeseries ready")
        except Exception as e:
            conn.rollback()
            logger.warning("[CACHE:T3] Table creation failed: %s", e)
            _tier3_ready = False
        finally:
            conn.close()
        return _tier3_ready


def persist_indicator(indicator: str, data, redis_key: str = None, ttl: int = 3600):
    """Write indicator data to all 3 tiers:
      T1: Redis (fast cache, TTL)
      T2: SQLite (auto via redis_set)
      T3: PostgreSQL indicator_timeseries (permanent archive)

    Args:
        indicator: nom canonique (ex: 'omega_risk', 'facteur_z', 'cascade_index')
        data: dict/list sérialisable JSON
        redis_key: clé Redis (si None, utilise 'ts:{indicator}')
        ttl: TTL Redis en secondes
    """
    key = redis_key or f'ts:{indicator}'

    # T1 + T2 (Redis + SQLite)
    redis_set(key, data, ttl)

    # T3 (PostgreSQL — archive permanente)
    if not _ensure_tier3_table():
        return
    conn = _get_pg()
    if not conn:
        return
    try:
        cur = conn.cursor()
        payload = json.dumps(data, default=str, ensure_ascii=False)
        cur.execute(
            "INSERT INTO indicator_timeseries (indicator, value) VALUES (%s, %s::jsonb)",
            (indicator, payload)
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.warning("[CACHE:T3] persist_indicator(%s) failed: %s", indicator, e)
    finally:
        conn.close()


def get_indicator_history(indicator: str, days: int = 30, limit: int = 500):
    """Read timeseries from PostgreSQL Tier-3.

    Returns list of {'value': {...}, 'recorded_at': '2026-...'} ordered by time ASC.
    """
    if not _ensure_tier3_table():
        return []
    conn = _get_pg()
    if not conn:
        return []
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT value, recorded_at
            FROM indicator_timeseries
            WHERE indicator = %s
              AND recorded_at > NOW() - INTERVAL '%s days'
            ORDER BY recorded_at ASC
            LIMIT %s
        """, (indicator, days, limit))
        rows = cur.fetchall()
        return [
            {'value': r[0] if isinstance(r[0], dict) else json.loads(r[0]),
             'recorded_at': r[1].isoformat()}
            for r in rows
        ]
    except Exception as e:
        logger.warning("[CACHE:T3] get_indicator_history(%s) failed: %s", indicator, e)
        return []
    finally:
        conn.close()
