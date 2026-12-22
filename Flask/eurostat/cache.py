import logging
import sqlite3
import json
import os
from datetime import datetime
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class SQLiteCache:
    """Cache SQLite pour stocker les données API avec TTL"""

    def __init__(self, db_path: str = 'instance/cache/eurostat_cache.db'):
        """Initialise le cache SQLite"""
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _connect(self):
        """Connexion optimisée WAL + busy_timeout."""
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    def _init_db(self):
        """Initialise la base de données avec la table cache"""
        with self._connect() as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS api_cache (
                    key TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    ttl INTEGER DEFAULT 86400
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_timestamp ON api_cache(timestamp)')
            conn.commit()

    def get(self, key: str) -> Optional[Dict]:
        """Récupère des données du cache si non expirées"""
        try:
            with self._connect() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute(
                    'SELECT data, timestamp, ttl FROM api_cache WHERE key = ?',
                    (key,)
                )
                row = cursor.fetchone()

                if row:
                    # Vérifier si le cache est expiré
                    timestamp = datetime.fromisoformat(row['timestamp'])
                    age = datetime.now() - timestamp
                    if age.total_seconds() < row['ttl']:
                        # Cache valide
                        return json.loads(row['data'])
                    else:
                        # Cache expiré, supprimer
                        conn.execute('DELETE FROM api_cache WHERE key = ?', (key,))
                        conn.commit()
                        logger.debug(f"Cache expiré supprimé: {key}")
                return None
        except Exception as e:
            logger.error(f"Erreur lecture cache SQLite: {e}")
            return None

    def set(self, key: str, data: Dict, ttl: int = 86400):
        """Stocke des données dans le cache avec TTL (secondes)"""
        try:
            with self._connect() as conn:
                data_json = json.dumps(data)
                conn.execute(
                    'INSERT OR REPLACE INTO api_cache (key, data, ttl) VALUES (?, ?, ?)',
                    (key, data_json, ttl)
                )
                conn.commit()
                logger.debug(f"Données mises en cache: {key} (TTL: {ttl}s)")
        except Exception as e:
            logger.error(f"Erreur écriture cache SQLite: {e}")

    def clean_expired(self):
        """Nettoie les entrées expirées du cache"""
        try:
            with self._connect() as conn:
                deleted = conn.execute(
                    'DELETE FROM api_cache WHERE timestamp < datetime("now", "-" || ttl || " seconds")'
                ).rowcount
                if deleted > 0:
                    logger.info(f"Cache nettoyé: {deleted} entrées expirées supprimées")
                conn.commit()
        except Exception as e:
            logger.error(f"Erreur nettoyage cache SQLite: {e}")