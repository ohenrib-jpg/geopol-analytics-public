"""
Omega Memory — GEOPOL / EMMA Intelligence Platform
Persistance hot (3 derniers runs SQLite) + cold (archivage JSON quotidien).
Gestion de la suppression des signaux déjà alertés (decay-based).
"""
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Chemins par défaut (relatifs à instance/)
_DEFAULT_DB_PATH      = None   # résolu à l'init depuis app.instance_path
_DEFAULT_COLD_DIR     = None

HOT_MAX_RUNS = 3               # nb de runs conservés en hot memory
TIMESERIES_RETENTION_DAYS = 7  # rétention des séries temporelles
SIGNAL_DECAY = {               # durées de suppression selon nb d'occurrences
    1: 6,   # vu 1x   → supprimé 6h
    2: 12,  # vu 2x   → supprimé 12h
    3: 24,  # vu 3x+  → supprimé 24h
}
DEFAULT_DECAY_HOURS = 24


class OmegaMemory:
    """
    Gère la persistance des snapshots et le suivi des signaux alertés.

    Schéma SQLite (instance/omega.db) :
        omega_runs (id, timestamp, snapshot_json, delta_json)
        alerted_signals (signal_key, first_seen, last_alerted, count)
    """

    def __init__(self, db_path: str | None = None, cold_dir: str | None = None):
        self._db_path   = db_path
        self._cold_dir  = cold_dir
        self._lock      = threading.Lock()
        self._ready     = False

    def init_app(self, app):
        """Appel depuis app_factory après création de l'app Flask."""
        instance = Path(app.instance_path)
        self._db_path  = self._db_path  or str(instance / 'omega.db')
        self._cold_dir = self._cold_dir or str(instance / 'omega_archive')
        Path(self._cold_dir).mkdir(parents=True, exist_ok=True)
        self._create_tables()
        self._ready = True
        logger.info('[OMEGA MEM] Initialisé — %s', self._db_path)

    # ── Tables ────────────────────────────────────────────────────────────────

    def _create_tables(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS omega_runs (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    snapshot    TEXT NOT NULL,
                    delta       TEXT,
                    run_type    TEXT DEFAULT 'auto'
                );
                CREATE INDEX IF NOT EXISTS ix_or_ts ON omega_runs(timestamp);

                CREATE TABLE IF NOT EXISTS alerted_signals (
                    signal_key   TEXT PRIMARY KEY,
                    first_seen   TEXT NOT NULL,
                    last_alerted TEXT NOT NULL,
                    count        INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS omega_timeseries (
                    metric_key  TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    value       REAL NOT NULL,
                    PRIMARY KEY (metric_key, timestamp)
                );
                CREATE INDEX IF NOT EXISTS ix_ots_key_ts
                    ON omega_timeseries(metric_key, timestamp);
            """)

    def _connect(self) -> sqlite3.Connection:
        if not self._db_path:
            raise RuntimeError('OmegaMemory non initialisé — appelle init_app() d\'abord')
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    # ── Runs ──────────────────────────────────────────────────────────────────

    def save_run(
        self,
        snapshot: dict,
        delta_result=None,
        run_type: str = 'auto',
    ) -> int:
        """
        Persiste un snapshot + son delta en hot memory.
        Enregistre les valeurs dans la time-series.
        Purge les runs > HOT_MAX_RUNS et archive en cold storage si nécessaire.
        Retourne l'id du run inséré.
        """
        if not self._ready:
            return -1
        now = datetime.utcnow().isoformat()
        snap_json  = json.dumps(snapshot, ensure_ascii=False)
        delta_json = json.dumps(delta_result.to_dict(), ensure_ascii=False) if delta_result else None

        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO omega_runs (timestamp, snapshot, delta, run_type) VALUES (?,?,?,?)",
                    (now, snap_json, delta_json, run_type)
                )
                run_id = cur.lastrowid

                # Purge hot memory → cold storage
                rows = conn.execute(
                    "SELECT id, timestamp, snapshot, delta FROM omega_runs ORDER BY id ASC"
                ).fetchall()

                if len(rows) > HOT_MAX_RUNS:
                    to_archive = rows[:-HOT_MAX_RUNS]
                    self._archive_cold(to_archive)
                    ids = tuple(r['id'] for r in to_archive)
                    conn.execute(
                        f"DELETE FROM omega_runs WHERE id IN ({','.join('?'*len(ids))})", ids
                    )

        # Enregistrer chaque métrique dans la time-series
        self.save_timeseries(snapshot)
        # Purger les anciennes entrées (> 7 jours)
        self.prune_timeseries()

        return run_id

    def get_last_n_runs(self, n: int = HOT_MAX_RUNS) -> list[dict]:
        """Retourne les n derniers runs (du plus ancien au plus récent)."""
        if not self._ready:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, snapshot, delta FROM omega_runs ORDER BY id DESC LIMIT ?", (n,)
            ).fetchall()
        result = []
        for r in reversed(rows):
            try:
                snap  = json.loads(r['snapshot'])
                delta = json.loads(r['delta']) if r['delta'] else None
                result.append({'timestamp': r['timestamp'], 'snapshot': snap, 'delta': delta})
            except json.JSONDecodeError:
                pass
        return result

    def get_previous_snapshot(self) -> Optional[dict]:
        """Retourne le snapshot du run N-1 (pour calculer le delta au run suivant)."""
        runs = self.get_last_n_runs(2)
        if len(runs) >= 2:
            return runs[-2]['snapshot']
        return None

    def get_latest_delta(self) -> Optional[dict]:
        """Retourne le dernier OmegaResult sérialisé."""
        if not self._ready:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT delta FROM omega_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if row and row['delta']:
            try:
                return json.loads(row['delta'])
            except json.JSONDecodeError:
                return None
        return None

    # ── Time-series ─────────────────────────────────────────────────────────

    def save_timeseries(self, snapshot: dict):
        """
        Insère une valeur par métrique dans omega_timeseries.
        Appelé à chaque sweep. Ignore les clés internes (préfixées _).
        """
        if not self._ready:
            return
        now = datetime.utcnow().isoformat()
        rows = []
        for key, value in snapshot.items():
            if key.startswith('_'):
                continue
            try:
                rows.append((key, now, float(value)))
            except (TypeError, ValueError):
                continue
        if not rows:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO omega_timeseries (metric_key, timestamp, value) VALUES (?,?,?)",
                rows
            )
        logger.debug('[OMEGA MEM] Timeseries: %d points insérés', len(rows))

    def get_timeseries(self, metric_key: str, hours: int = 24) -> list[dict]:
        """
        Retourne les points d'une métrique sur les N dernières heures.
        Résultat : [{'t': 'ISO timestamp', 'v': float}, ...]
        Trié chronologiquement (ancien → récent).
        """
        if not self._ready:
            return []
        cutoff = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, value FROM omega_timeseries "
                "WHERE metric_key = ? AND timestamp > ? "
                "ORDER BY timestamp ASC",
                (metric_key, cutoff)
            ).fetchall()
        return [{'t': r['timestamp'], 'v': r['value']} for r in rows]

    def get_timeseries_multi(self, metric_keys: list[str], hours: int = 24) -> dict[str, list[dict]]:
        """
        Retourne les time-series de plusieurs métriques en un seul appel.
        Résultat : { 'vix': [{'t':..,'v':..}, ...], 'gold': [...], ... }
        """
        if not self._ready:
            return {}
        cutoff = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        placeholders = ','.join('?' * len(metric_keys))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT metric_key, timestamp, value FROM omega_timeseries "
                f"WHERE metric_key IN ({placeholders}) AND timestamp > ? "
                f"ORDER BY timestamp ASC",
                (*metric_keys, cutoff)
            ).fetchall()
        result: dict[str, list[dict]] = {k: [] for k in metric_keys}
        for r in rows:
            result[r['metric_key']].append({'t': r['timestamp'], 'v': r['value']})
        return result

    def prune_timeseries(self, retention_days: int = TIMESERIES_RETENTION_DAYS):
        """Supprime les entrées time-series plus anciennes que retention_days."""
        if not self._ready:
            return
        cutoff = (datetime.utcnow() - timedelta(days=retention_days)).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM omega_timeseries WHERE timestamp < ?", (cutoff,)
            )
            if cur.rowcount > 0:
                logger.info('[OMEGA MEM] Timeseries purgées: %d entrées (> %dj)', cur.rowcount, retention_days)

    # ── Cold storage ──────────────────────────────────────────────────────────

    def _archive_cold(self, rows):
        """Archive les vieux runs dans instance/omega_archive/YYYY-MM-DD.json."""
        if not self._cold_dir:
            return
        by_day: dict[str, list] = {}
        for r in rows:
            day = r['timestamp'][:10]
            by_day.setdefault(day, []).append({
                'timestamp': r['timestamp'],
                'snapshot':  json.loads(r['snapshot']) if r['snapshot'] else {},
                'delta':     json.loads(r['delta']) if r['delta'] else None,
            })
        for day, entries in by_day.items():
            path = os.path.join(self._cold_dir, day + '.json')
            existing = []
            if os.path.exists(path):
                try:
                    with open(path, encoding='utf-8') as f:
                        existing = json.load(f)
                except Exception:
                    pass
            existing.extend(entries)
            try:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(existing, f, ensure_ascii=False, separators=(',', ':'))
            except Exception as e:
                logger.warning('[OMEGA MEM] Archivage cold échoué %s : %s', day, e)

    # ── Signaux alertés ───────────────────────────────────────────────────────

    def is_signal_suppressed(self, signal_key: str) -> bool:
        """
        Retourne True si le signal a déjà été alerté récemment (decay-based).
        """
        if not self._ready:
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT last_alerted, count FROM alerted_signals WHERE signal_key = ?",
                (signal_key,)
            ).fetchone()
        if not row:
            return False
        count = row['count']
        decay_hours = SIGNAL_DECAY.get(min(count, 3), DEFAULT_DECAY_HOURS)
        last = datetime.fromisoformat(row['last_alerted'])
        return datetime.utcnow() - last < timedelta(hours=decay_hours)

    def mark_signal_alerted(self, signal_key: str):
        """Enregistre qu'un signal vient d'être alerté."""
        if not self._ready:
            return
        now = datetime.utcnow().isoformat()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT count FROM alerted_signals WHERE signal_key = ?", (signal_key,)
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE alerted_signals SET last_alerted=?, count=count+1 WHERE signal_key=?",
                    (now, signal_key)
                )
            else:
                conn.execute(
                    "INSERT INTO alerted_signals (signal_key, first_seen, last_alerted, count) VALUES (?,?,?,1)",
                    (signal_key, now, now)
                )

    def prune_old_signals(self):
        """Supprime les signaux dont le decay est expiré (> 48h)."""
        if not self._ready:
            return
        cutoff = (datetime.utcnow() - timedelta(hours=48)).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM alerted_signals WHERE last_alerted < ?", (cutoff,)
            )

    # ── Stats ─────────────────────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Retourne des statistiques sur la mémoire."""
        if not self._ready:
            return {'ready': False}
        with self._connect() as conn:
            hot_count = conn.execute("SELECT COUNT(*) FROM omega_runs").fetchone()[0]
            sig_count = conn.execute("SELECT COUNT(*) FROM alerted_signals").fetchone()[0]
            last_ts   = conn.execute(
                "SELECT timestamp FROM omega_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            # Time-series stats
            ts_count = conn.execute("SELECT COUNT(*) FROM omega_timeseries").fetchone()[0]
            ts_metrics = conn.execute(
                "SELECT COUNT(DISTINCT metric_key) FROM omega_timeseries"
            ).fetchone()[0]
            ts_oldest = conn.execute(
                "SELECT MIN(timestamp) FROM omega_timeseries"
            ).fetchone()[0]
        cold_files = len(os.listdir(self._cold_dir)) if self._cold_dir else 0
        return {
            'ready':            True,
            'hot_runs':         hot_count,
            'alerted_signals':  sig_count,
            'cold_files':       cold_files,
            'last_run':         last_ts[0] if last_ts else None,
            'timeseries_points': ts_count,
            'timeseries_metrics': ts_metrics,
            'timeseries_oldest': ts_oldest,
        }


# Singleton
omega_memory = OmegaMemory()
