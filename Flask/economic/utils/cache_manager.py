"""
Gestionnaire de cache intelligent pour le module economique
Gestion cache SQLite avec expiration et fallback automatique
"""
import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
import hashlib

logger = logging.getLogger(__name__)

class CacheManager:
    """Gestionnaire de cache intelligent avec expiration et fallback"""

    def __init__(self, db_manager):
        """
        Initialise le gestionnaire de cache

        Args:
            db_manager: Instance du DatabaseManager
        """
        self.db_manager = db_manager
        self._init_metrics_tables()

    def _init_metrics_tables(self):
        """Initialise les tables de métriques de cache si elles n'existent pas"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Table des métriques de cache
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cache_source TEXT NOT NULL,
                    cache_type TEXT NOT NULL,

                    hits INTEGER DEFAULT 0,
                    misses INTEGER DEFAULT 0,
                    sets INTEGER DEFAULT 0,
                    invalidations INTEGER DEFAULT 0,

                    avg_response_time_ms REAL DEFAULT 0,
                    total_response_time_ms REAL DEFAULT 0,
                    request_count INTEGER DEFAULT 0,

                    total_size_bytes INTEGER DEFAULT 0,
                    entry_count INTEGER DEFAULT 0,

                    period_start DATETIME DEFAULT CURRENT_TIMESTAMP,
                    period_end DATETIME DEFAULT CURRENT_TIMESTAMP,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP,

                    UNIQUE(cache_source, cache_type, period_start)
                )
            """)

            # Index pour requêtes rapides
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_metrics_source
                    ON economic_cache_metrics(cache_source)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_metrics_type
                    ON economic_cache_metrics(cache_type)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_metrics_updated
                    ON economic_cache_metrics(last_updated)
            """)

            # Table d'agrégation journalière
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics_daily (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    metric_date DATE NOT NULL,
                    cache_source TEXT NOT NULL,
                    cache_type TEXT NOT NULL,

                    total_hits INTEGER DEFAULT 0,
                    total_misses INTEGER DEFAULT 0,
                    total_sets INTEGER DEFAULT 0,
                    total_invalidations INTEGER DEFAULT 0,

                    hit_rate REAL DEFAULT 0,
                    avg_response_time_ms REAL DEFAULT 0,

                    total_size_bytes INTEGER DEFAULT 0,
                    entry_count INTEGER DEFAULT 0,

                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

                    UNIQUE(metric_date, cache_source, cache_type)
                )
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_metrics_daily_date
                    ON economic_cache_metrics_daily(metric_date)
            """)

            # Vue pour statistiques globales
            cursor.execute("""
                CREATE OR REPLACE VIEW v_cache_stats_summary AS
                SELECT
                    cache_source,
                    cache_type,
                    SUM(hits) as total_hits,
                    SUM(misses) as total_misses,
                    SUM(sets) as total_sets,
                    SUM(invalidations) as total_invalidations,
                    CASE
                        WHEN SUM(hits + misses) > 0 THEN
                            CAST(SUM(hits) AS REAL) / (SUM(hits) + SUM(misses)) * 100
                        ELSE 0
                    END as hit_rate_percent,
                    AVG(avg_response_time_ms) as avg_response_time_ms,
                    SUM(total_size_bytes) / 1024.0 / 1024.0 as total_size_mb,
                    SUM(entry_count) as total_entries,
                    MAX(last_updated) as last_updated
                FROM economic_cache_metrics
                GROUP BY cache_source, cache_type
            """)

            conn.commit()
            conn.close()
            logger.info("[CACHE] Tables de métriques initialisées")

        except Exception as e:
            logger.error(f"[CACHE] Erreur initialisation tables métriques: {e}")

    def get_cached_data(
        self,
        cache_key: str,
        max_age_hours: Optional[int] = None,
        allow_stale: bool = True
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere des donnees du cache

        Args:
            cache_key: Cle unique du cache
            max_age_hours: Age maximum acceptable (heures)
            allow_stale: Autoriser donnees expirees en fallback

        Returns:
            Dictionnaire avec les donnees ou None
            Format: {
                'data': {...},
                'is_fresh': True/False,
                'cached_at': timestamp,
                'source': 'yfinance',
                'metadata': {...}
            }
        """
        start_time = datetime.now()

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Tenter de recuperer donnees valides
            cursor.execute("""
                SELECT data_value, data_source, data_type, is_fresh, timestamp, metadata, expiry_datetime
                FROM economic_cache
                WHERE cache_key = ?
                ORDER BY created_at DESC
                LIMIT 1
            """, (cache_key,))

            row = cursor.fetchone()
            conn.close()

            if not row:
                # Enregistrer MISS
                response_time_ms = (datetime.now() - start_time).total_seconds() * 1000
                # Extraire source et type de la clé (format: source_type_...)
                parts = cache_key.split('_', 2)
                cache_source = parts[0] if len(parts) > 0 else 'unknown'
                cache_type = parts[1] if len(parts) > 1 else 'unknown'
                self._record_metric(cache_source, cache_type, 'miss', response_time_ms)

                logger.debug(f"[CACHE] Aucune donnee trouvee pour cle: {cache_key}")
                return None

            data_value, data_source, data_type, is_fresh, timestamp, metadata, expiry_datetime = row

            # Parser les donnees JSON
            try:
                data = json.loads(data_value)
                meta = json.loads(metadata) if metadata else {}
            except json.JSONDecodeError as e:
                logger.error(f"[CACHE] Erreur decodage JSON pour {cache_key}: {e}")
                return None

            # Verifier expiration (PostgreSQL retourne datetime, SQLite retourne str)
            def _to_dt(val):
                if val is None:
                    return datetime.now()
                if hasattr(val, 'year'):
                    return val.replace(tzinfo=None)
                return datetime.fromisoformat(str(val))

            expiry = _to_dt(expiry_datetime)
            now = datetime.now()
            is_expired = now > expiry

            # Calculer temps de réponse
            response_time_ms = (datetime.now() - start_time).total_seconds() * 1000

            if not is_expired:
                # Donnees valides - Enregistrer HIT
                self._record_metric(data_source, data_type, 'hit', response_time_ms)
                logger.info(f"[CACHE] HIT (fresh) - {cache_key}")
                return {
                    'data': data,
                    'is_fresh': True,
                    'cached_at': str(timestamp)[:19] if timestamp else '',
                    'source': data_source,
                    'metadata': meta
                }

            # Donnees expirees - verifier si fallback autorise
            if allow_stale:
                # Verifier age maximum
                cached_at = _to_dt(timestamp)
                age_days = (now - cached_at).days

                max_days = 7  # Par defaut 7 jours
                if max_age_hours:
                    max_days = max_age_hours / 24

                if age_days <= max_days:
                    # Enregistrer HIT (stale)
                    self._record_metric(data_source, data_type, 'hit', response_time_ms)
                    # Niveau INFO, comme un HIT frais : la donnée rendue porte `is_fresh: False` et sa date, ce n'est pas
                    # une anomalie. En avertissement, ce message faisait 40 000 lignes en 30 jours dans le journal du
                    # site (relevé A18, audit fonctionnel du 18/12/2026, lot 5) et noyait les vrais avertissements.
                    logger.info(f"[CACHE] HIT (stale) - {cache_key} (age: {age_days} jours)")
                    return {
                        'data': data,
                        'is_fresh': False,
                        'cached_at': timestamp,
                        'source': data_source,
                        'metadata': meta
                    }

            # Enregistrer MISS (expired)
            self._record_metric(data_source, data_type, 'miss', response_time_ms)
            logger.debug(f"[CACHE] MISS (expired) - {cache_key}")
            return None

        except Exception as e:
            logger.error(f"[CACHE] Erreur recuperation cache {cache_key}: {e}")
            return None

    def set_cached_data(
        self,
        cache_key: str,
        data: Any,
        data_source: str,
        data_type: str,
        expiry_hours: int = 12,
        metadata: Optional[Dict] = None
    ) -> bool:
        """
        Stocke des donnees dans le cache

        Args:
            cache_key: Cle unique du cache
            data: Donnees a cacher (dict ou serialisable JSON)
            data_source: Source des donnees (yfinance, eurostat, etc.)
            data_type: Type de donnees (index, commodity, crypto, etc.)
            expiry_hours: Duree de validite en heures
            metadata: Metadonnees supplementaires

        Returns:
            True si succes, False sinon
        """
        try:
            # Serialiser les donnees
            data_value = json.dumps(data, ensure_ascii=False)
            metadata_value = json.dumps(metadata or {}, ensure_ascii=False)

            # Calculer expiration
            now = datetime.now()
            expiry = now + timedelta(hours=expiry_hours)

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Inserer ou mettre a jour
            cursor.execute("""
                INSERT INTO economic_cache (
                    cache_key, data_source, data_type, data_value, metadata,
                    timestamp, expiry_datetime, is_fresh, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    data_value = excluded.data_value,
                    data_source = excluded.data_source,
                    data_type = excluded.data_type,
                    metadata = excluded.metadata,
                    timestamp = excluded.timestamp,
                    expiry_datetime = excluded.expiry_datetime,
                    is_fresh = 1,
                    updated_at = excluded.updated_at
            """, (
                cache_key, data_source, data_type, data_value, metadata_value,
                now.isoformat(), expiry.isoformat(), now.isoformat(), now.isoformat()
            ))

            conn.commit()
            conn.close()

            # Enregistrer métrique SET
            data_size_bytes = len(data_value.encode('utf-8'))
            self._record_metric(data_source, data_type, 'set', data_size_bytes=data_size_bytes)

            logger.info(f"[CACHE] SET - {cache_key} (expiry: {expiry_hours}h, size: {data_size_bytes} bytes)")
            return True

        except Exception as e:
            logger.error(f"[CACHE] Erreur stockage cache {cache_key}: {e}")
            return False

    def invalidate_cache(self, cache_key: str) -> bool:
        """Invalide une entree de cache"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Récupérer data_source et data_type avant suppression
            cursor.execute("""
                SELECT data_source, data_type
                FROM economic_cache
                WHERE cache_key = ?
                LIMIT 1
            """, (cache_key,))
            row = cursor.fetchone()

            cursor.execute("DELETE FROM economic_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
            deleted = cursor.rowcount > 0
            conn.close()

            if deleted:
                # Enregistrer métrique INVALIDATION
                if row:
                    data_source, data_type = row
                    self._record_metric(data_source, data_type, 'invalidation')
                logger.info(f"[CACHE] INVALIDATE - {cache_key}")
            return deleted

        except Exception as e:
            logger.error(f"[CACHE] Erreur invalidation cache {cache_key}: {e}")
            return False

    def invalidate_by_pattern(self, pattern: str) -> Dict[str, Any]:
        """
        Invalide plusieurs entrées de cache correspondant à un pattern

        Args:
            pattern: Pattern SQL LIKE (ex: 'commodity_%', 'index_%', 'yfinance_index_%')

        Returns:
            Dictionnaire avec le nombre d'entrées supprimées et les détails
            Format: {
                'deleted_count': int,
                'by_source': {source: count},
                'by_type': {type: count},
                'keys_deleted': [list of keys]
            }
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Récupérer les entrées qui vont être supprimées pour les métriques
            cursor.execute("""
                SELECT cache_key, data_source, data_type
                FROM economic_cache
                WHERE cache_key LIKE ?
            """, (pattern,))

            rows = cursor.fetchall()

            if not rows:
                conn.close()
                logger.info(f"[CACHE] INVALIDATE_PATTERN - Aucune entrée trouvée pour pattern: {pattern}")
                return {
                    'deleted_count': 0,
                    'by_source': {},
                    'by_type': {},
                    'keys_deleted': []
                }

            # Agréger les stats
            by_source = {}
            by_type = {}
            keys_deleted = []

            for cache_key, data_source, data_type in rows:
                keys_deleted.append(cache_key)
                by_source[data_source] = by_source.get(data_source, 0) + 1
                by_type[data_type] = by_type.get(data_type, 0) + 1

                # Enregistrer métrique INVALIDATION pour chaque entrée
                self._record_metric(data_source, data_type, 'invalidation')

            # Supprimer les entrées
            cursor.execute("DELETE FROM economic_cache WHERE cache_key LIKE ?", (pattern,))
            conn.commit()
            deleted_count = cursor.rowcount
            conn.close()

            logger.info(f"[CACHE] INVALIDATE_PATTERN - {deleted_count} entrées supprimées pour pattern: {pattern}")
            logger.debug(f"[CACHE] INVALIDATE_PATTERN - Clés supprimées: {keys_deleted[:10]}...")  # Log premières 10 clés

            return {
                'deleted_count': deleted_count,
                'by_source': by_source,
                'by_type': by_type,
                'keys_deleted': keys_deleted
            }

        except Exception as e:
            logger.error(f"[CACHE] Erreur invalidation pattern {pattern}: {e}")
            return {
                'deleted_count': 0,
                'by_source': {},
                'by_type': {},
                'keys_deleted': [],
                'error': str(e)
            }

    def invalidate_by_source(self, data_source: str) -> Dict[str, Any]:
        """
        Invalide toutes les entrées de cache d'une source donnée

        Args:
            data_source: Source des données (yfinance, eurostat, coingecko, etc.)

        Returns:
            Dictionnaire avec le nombre d'entrées supprimées et les détails
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Récupérer les entrées qui vont être supprimées
            cursor.execute("""
                SELECT cache_key, data_source, data_type
                FROM economic_cache
                WHERE data_source = ?
            """, (data_source,))

            rows = cursor.fetchall()

            if not rows:
                conn.close()
                logger.info(f"[CACHE] INVALIDATE_SOURCE - Aucune entrée trouvée pour source: {data_source}")
                return {
                    'deleted_count': 0,
                    'by_type': {},
                    'keys_deleted': []
                }

            # Agréger les stats
            by_type = {}
            keys_deleted = []

            for cache_key, _, data_type in rows:
                keys_deleted.append(cache_key)
                by_type[data_type] = by_type.get(data_type, 0) + 1

                # Enregistrer métrique INVALIDATION
                self._record_metric(data_source, data_type, 'invalidation')

            # Supprimer les entrées
            cursor.execute("DELETE FROM economic_cache WHERE data_source = ?", (data_source,))
            conn.commit()
            deleted_count = cursor.rowcount
            conn.close()

            logger.info(f"[CACHE] INVALIDATE_SOURCE - {deleted_count} entrées supprimées pour source: {data_source}")

            return {
                'deleted_count': deleted_count,
                'by_type': by_type,
                'keys_deleted': keys_deleted
            }

        except Exception as e:
            logger.error(f"[CACHE] Erreur invalidation source {data_source}: {e}")
            return {
                'deleted_count': 0,
                'by_type': {},
                'keys_deleted': [],
                'error': str(e)
            }

    def invalidate_by_type(self, data_type: str) -> Dict[str, Any]:
        """
        Invalide toutes les entrées de cache d'un type donné

        Args:
            data_type: Type de données (index, commodity, crypto, trade, etc.)

        Returns:
            Dictionnaire avec le nombre d'entrées supprimées et les détails
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Récupérer les entrées qui vont être supprimées
            cursor.execute("""
                SELECT cache_key, data_source, data_type
                FROM economic_cache
                WHERE data_type = ?
            """, (data_type,))

            rows = cursor.fetchall()

            if not rows:
                conn.close()
                logger.info(f"[CACHE] INVALIDATE_TYPE - Aucune entrée trouvée pour type: {data_type}")
                return {
                    'deleted_count': 0,
                    'by_source': {},
                    'keys_deleted': []
                }

            # Agréger les stats
            by_source = {}
            keys_deleted = []

            for cache_key, data_source, _ in rows:
                keys_deleted.append(cache_key)
                by_source[data_source] = by_source.get(data_source, 0) + 1

                # Enregistrer métrique INVALIDATION
                self._record_metric(data_source, data_type, 'invalidation')

            # Supprimer les entrées
            cursor.execute("DELETE FROM economic_cache WHERE data_type = ?", (data_type,))
            conn.commit()
            deleted_count = cursor.rowcount
            conn.close()

            logger.info(f"[CACHE] INVALIDATE_TYPE - {deleted_count} entrées supprimées pour type: {data_type}")

            return {
                'deleted_count': deleted_count,
                'by_source': by_source,
                'keys_deleted': keys_deleted
            }

        except Exception as e:
            logger.error(f"[CACHE] Erreur invalidation type {data_type}: {e}")
            return {
                'deleted_count': 0,
                'by_source': {},
                'keys_deleted': [],
                'error': str(e)
            }

    def cleanup_old_cache(self, days: int = 30) -> int:
        """
        Nettoie les entrees de cache anciennes

        Args:
            days: Supprimer entrees plus vieilles que X jours

        Returns:
            Nombre d'entrees supprimees
        """
        try:
            cutoff = datetime.now() - timedelta(days=days)

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                DELETE FROM economic_cache
                WHERE created_at < ?
            """, (cutoff.isoformat(),))

            conn.commit()
            deleted = cursor.rowcount
            conn.close()

            logger.info(f"[CACHE] CLEANUP - {deleted} entrees supprimees (>{days} jours)")
            return deleted

        except Exception as e:
            logger.error(f"[CACHE] Erreur cleanup cache: {e}")
            return 0

    def get_cache_stats(self) -> Dict[str, Any]:
        """Retourne des statistiques sur le cache (ancien format - compatibilité)"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Total entrees
            cursor.execute("SELECT COUNT(*) FROM economic_cache")
            total = cursor.fetchone()[0]

            # Entrees fraiches
            cursor.execute("SELECT COUNT(*) FROM economic_cache WHERE expiry_datetime > ?",
                          (datetime.now().isoformat(),))
            fresh = cursor.fetchone()[0]

            # Par source
            cursor.execute("""
                SELECT data_source, COUNT(*) as count
                FROM economic_cache
                GROUP BY data_source
            """)
            by_source = dict(cursor.fetchall())

            # Par type
            cursor.execute("""
                SELECT data_type, COUNT(*) as count
                FROM economic_cache
                GROUP BY data_type
            """)
            by_type = dict(cursor.fetchall())

            conn.close()

            return {
                'total_entries': total,
                'fresh_entries': fresh,
                'stale_entries': total - fresh,
                'by_source': by_source,
                'by_type': by_type
            }

        except Exception as e:
            logger.error(f"[CACHE] Erreur stats cache: {e}")
            return {}

    def get_metrics(
        self,
        cache_source: Optional[str] = None,
        cache_type: Optional[str] = None,
        days: int = 7
    ) -> Dict[str, Any]:
        """
        Retourne les métriques de performance du cache

        Args:
            cache_source: Filtrer par source (optionnel)
            cache_type: Filtrer par type (optionnel)
            days: Nombre de jours à inclure

        Returns:
            Dictionnaire avec les métriques
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cutoff = datetime.now() - timedelta(days=days)

            # Statistiques globales via la vue
            if cache_source and cache_type:
                cursor.execute("""
                    SELECT * FROM v_cache_stats_summary
                    WHERE cache_source = ? AND cache_type = ?
                """, (cache_source, cache_type))
            elif cache_source:
                cursor.execute("""
                    SELECT * FROM v_cache_stats_summary
                    WHERE cache_source = ?
                """, (cache_source,))
            elif cache_type:
                cursor.execute("""
                    SELECT * FROM v_cache_stats_summary
                    WHERE cache_type = ?
                """, (cache_type,))
            else:
                cursor.execute("SELECT * FROM v_cache_stats_summary")

            stats = []
            for row in cursor.fetchall():
                stats.append({
                    'cache_source': row[0],
                    'cache_type': row[1],
                    'total_hits': row[2],
                    'total_misses': row[3],
                    'total_sets': row[4],
                    'total_invalidations': row[5],
                    'hit_rate_percent': round(row[6], 2) if row[6] else 0,
                    'avg_response_time_ms': round(row[7], 2) if row[7] else 0,
                    'total_size_mb': round(row[8], 2) if row[8] else 0,
                    'total_entries': row[9],
                    'last_updated': row[10]
                })

            # Historique journalier
            query = """
                SELECT
                    metric_date, cache_source, cache_type,
                    total_hits, total_misses, hit_rate,
                    avg_response_time_ms
                FROM economic_cache_metrics_daily
                WHERE metric_date >= ?
            """
            params = [cutoff.date().isoformat()]

            if cache_source:
                query += " AND cache_source = ?"
                params.append(cache_source)
            if cache_type:
                query += " AND cache_type = ?"
                params.append(cache_type)

            query += " ORDER BY metric_date DESC"

            cursor.execute(query, params)

            daily = []
            for row in cursor.fetchall():
                daily.append({
                    'date': row[0],
                    'cache_source': row[1],
                    'cache_type': row[2],
                    'hits': row[3],
                    'misses': row[4],
                    'hit_rate': round(row[5], 2) if row[5] else 0,
                    'avg_response_time_ms': round(row[6], 2) if row[6] else 0
                })

            conn.close()

            return {
                'summary': stats,
                'daily_history': daily,
                'period_days': days
            }

        except Exception as e:
            logger.error(f"[CACHE] Erreur récupération métriques: {e}")
            return {
                'summary': [],
                'daily_history': [],
                'error': str(e)
            }

    def _record_metric(
        self,
        cache_source: str,
        cache_type: str,
        metric_type: str,
        response_time_ms: float = 0,
        data_size_bytes: int = 0
    ):
        """
        Enregistre une métrique de cache

        Args:
            cache_source: Source des données (yfinance, eurostat, etc.)
            cache_type: Type de données (index, commodity, etc.)
            metric_type: Type de métrique (hit, miss, set, invalidation)
            response_time_ms: Temps de réponse en millisecondes
            data_size_bytes: Taille des données en bytes
        """
        # Validation des paramètres
        if not cache_source or not cache_type:
            logger.warning(f"[CACHE] Métrique ignorée - source ou type vide: {cache_source}/{cache_type}")
            return

        if metric_type not in ['hit', 'miss', 'set', 'invalidation']:
            logger.warning(f"[CACHE] Type de métrique invalide: {metric_type}")
            return

        # Valider et normaliser les valeurs numériques
        try:
            response_time_ms = max(0, float(response_time_ms))
            data_size_bytes = max(0, int(data_size_bytes))
        except (ValueError, TypeError) as e:
            logger.warning(f"[CACHE] Valeurs métriques invalides: {e}")
            return

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Obtenir ou créer l'entrée de métrique pour aujourd'hui
            today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

            cursor.execute("""
                INSERT INTO economic_cache_metrics (
                    cache_source, cache_type, period_start, period_end
                )
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_source, cache_type, period_start) DO NOTHING
            """, (cache_source, cache_type, today_start.isoformat(), datetime.now().isoformat()))

            # Mettre à jour les compteurs
            if metric_type == 'hit':
                now_iso = datetime.now().isoformat()
                cursor.execute("""
                    UPDATE economic_cache_metrics
                    SET hits = hits + 1,
                        request_count = request_count + 1,
                        total_response_time_ms = total_response_time_ms + ?,
                        avg_response_time_ms = CASE
                            WHEN request_count + 1 > 0
                            THEN (total_response_time_ms + ?) / (request_count + 1)
                            ELSE 0
                        END,
                        period_end = ?,
                        last_updated = ?
                    WHERE cache_source = ? AND cache_type = ? AND period_start = ?
                """, (
                    response_time_ms, response_time_ms,
                    now_iso, now_iso,
                    cache_source, cache_type, today_start.isoformat()
                ))

            elif metric_type == 'miss':
                now_iso = datetime.now().isoformat()
                cursor.execute("""
                    UPDATE economic_cache_metrics
                    SET misses = misses + 1,
                        request_count = request_count + 1,
                        total_response_time_ms = total_response_time_ms + ?,
                        avg_response_time_ms = CASE
                            WHEN request_count + 1 > 0
                            THEN (total_response_time_ms + ?) / (request_count + 1)
                            ELSE 0
                        END,
                        period_end = ?,
                        last_updated = ?
                    WHERE cache_source = ? AND cache_type = ? AND period_start = ?
                """, (
                    response_time_ms, response_time_ms,
                    now_iso, now_iso,
                    cache_source, cache_type, today_start.isoformat()
                ))

            elif metric_type == 'set':
                now_iso = datetime.now().isoformat()
                # Calculer le nombre réel d'entrées dans le cache pour cette source/type
                cursor.execute("""
                    SELECT COUNT(*)
                    FROM economic_cache
                    WHERE data_source = ? AND data_type = ?
                """, (cache_source, cache_type))
                actual_entry_count = cursor.fetchone()[0]

                cursor.execute("""
                    UPDATE economic_cache_metrics
                    SET sets = sets + 1,
                        entry_count = ?,
                        total_size_bytes = total_size_bytes + ?,
                        period_end = ?,
                        last_updated = ?
                    WHERE cache_source = ? AND cache_type = ? AND period_start = ?
                """, (
                    actual_entry_count,
                    data_size_bytes,
                    now_iso, now_iso,
                    cache_source, cache_type, today_start.isoformat()
                ))

            elif metric_type == 'invalidation':
                now_iso = datetime.now().isoformat()
                # Calculer le nombre réel d'entrées dans le cache pour cette source/type
                cursor.execute("""
                    SELECT COUNT(*)
                    FROM economic_cache
                    WHERE data_source = ? AND data_type = ?
                """, (cache_source, cache_type))
                actual_entry_count = cursor.fetchone()[0]

                cursor.execute("""
                    UPDATE economic_cache_metrics
                    SET invalidations = invalidations + 1,
                        entry_count = ?,
                        period_end = ?,
                        last_updated = ?
                    WHERE cache_source = ? AND cache_type = ? AND period_start = ?
                """, (
                    actual_entry_count,
                    now_iso, now_iso,
                    cache_source, cache_type, today_start.isoformat()
                ))

            # Vérifier si l'UPDATE a réussi
            if cursor.rowcount == 0:
                logger.warning(
                    f"[CACHE] Aucune ligne mise à jour pour métrique {metric_type} "
                    f"({cache_source}/{cache_type}/{today_start.date()}). "
                    f"L'INSERT initial a peut-être échoué."
                )

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(
                f"[CACHE] Erreur enregistrement métrique {metric_type} "
                f"pour {cache_source}/{cache_type}: {e}",
                exc_info=True
            )

    @staticmethod
    def generate_cache_key(prefix: str, *args) -> str:
        """
        Genere une cle de cache unique

        Args:
            prefix: Prefixe (ex: 'yfinance', 'eurostat')
            *args: Arguments additionnels pour unicite

        Returns:
            Cle de cache unique
        """
        components = [prefix] + [str(arg) for arg in args]
        key = '_'.join(components)
        return key
