"""
Service de base pour le module economique
Fournit cache intelligent, retry logic et logging
"""
import logging
import time
from typing import Any, Callable, Dict, Optional
from datetime import datetime

from ..config import EconomicConfig
from ..utils.cache_manager import CacheManager

logger = logging.getLogger(__name__)

class BaseEconomicService:
    """Service de base avec cache intelligent et retry logic"""

    def __init__(self, db_manager):
        """
        Initialise le service de base

        Args:
            db_manager: Instance du DatabaseManager
        """
        self.db_manager = db_manager
        self.cache_manager = CacheManager(db_manager)
        self.config = EconomicConfig

    def fetch_with_cache(
        self,
        cache_key: str,
        fetch_func: Callable,
        data_source: str,
        data_type: str,
        expiry_hours: Optional[int] = None,
        force_refresh: bool = False,
        cache_only: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere des donnees avec gestion intelligente du cache

        Args:
            cache_key: Cle unique du cache
            fetch_func: Fonction de recuperation des donnees
            data_source: Source des donnees (yfinance, eurostat, etc.)
            data_type: Type de donnees (index, commodity, etc.)
            expiry_hours: Duree de validite (heures)
            force_refresh: Forcer rafraichissement
            cache_only: Si True, retourne le cache (même périmé) sans appeler d'API externe

        Returns:
            Dictionnaire avec donnees ou None
        """
        # Determiner duree de cache
        if expiry_hours is None:
            expiry_hours = self.config.get_cache_duration(data_source)

        # Tenter cache d'abord (si pas force_refresh)
        if not force_refresh:
            allow_stale = cache_only or self.config.USE_STALE_CACHE_ON_ERROR
            # En mode résilience (cache_only ou stale autorisé), utiliser la fenêtre maximale
            # pour accepter des données vieilles de plusieurs jours (sinon max_age_hours=2h
            # coupe les données de la veille via timedelta.days entier)
            effective_max_age = (self.config.MAX_STALE_CACHE_DAYS * 24
                                 if allow_stale else expiry_hours)
            cached = self.cache_manager.get_cached_data(
                cache_key,
                max_age_hours=effective_max_age,
                allow_stale=allow_stale
            )

            if cached and (cached['is_fresh'] or cache_only):
                # Données trouvées (fraîches ou stale en mode cache_only)
                result = cached['data']
                result['fresh'] = cached['is_fresh']
                result['cached_at'] = cached['cached_at']
                result['source'] = data_source
                return result

        # Mode cache_only : pas d'appel API, retourner None si rien en cache
        if cache_only:
            return None

        # Vérifier circuit breaker avant appel API
        from .connector_health import get_health_monitor
        health_monitor = get_health_monitor()

        if not health_monitor.is_available(data_source):
            # Circuit ouvert : pas de tentative API, droit au cache expiré
            logger.warning(f"[{data_source.upper()}] Circuit OUVERT — skip fetch {cache_key}")
            self._log_activity('circuit_break', data_source, 'warning',
                              f"Circuit ouvert — {cache_key}")
        else:
            # Tenter de recuperer depuis l'API avec monitoring latence
            start_time = time.time()
            try:
                logger.info(f"[{data_source.upper()}] Fetching fresh data: {cache_key}")
                data = self._fetch_with_retry(fetch_func)
                latency_ms = (time.time() - start_time) * 1000

                if data:
                    health_monitor.record_success(data_source, latency_ms)

                    # Stocker dans le cache
                    self.cache_manager.set_cached_data(
                        cache_key,
                        data,
                        data_source,
                        data_type,
                        expiry_hours
                    )

                    # Enrichir les donnees
                    data['fresh'] = True
                    data['last_updated'] = datetime.now().isoformat()
                    data['source'] = data_source

                    self._log_activity('data_fetch', data_source, 'success',
                                      f"Fresh data fetched - {cache_key}")
                    return data
                else:
                    health_monitor.record_failure(data_source)

            except Exception as e:
                health_monitor.record_failure(data_source)
                logger.error(f"[{data_source.upper()}] Erreur fetch {cache_key}: {e}")
                self._log_activity('data_fetch', data_source, 'error', str(e))

        # Fallback sur cache expire si autorise
        if self.config.USE_STALE_CACHE_ON_ERROR:
            cached = self.cache_manager.get_cached_data(
                cache_key,
                max_age_hours=self.config.MAX_STALE_CACHE_DAYS * 24,
                allow_stale=True
            )

            if cached:
                logger.warning(f"[{data_source.upper()}] Using stale cache - {cache_key}")
                result = cached['data']
                result['fresh'] = False
                result['cached_at'] = cached['cached_at']
                result['source'] = data_source
                self._log_activity('cache_fallback', data_source, 'warning',
                                  f"Using stale cache - {cache_key}")
                return result

        # Aucune donnee disponible
        self._log_activity('data_fetch', data_source, 'error',
                          f"No data available - {cache_key}")
        return None

    def _fetch_with_retry(
        self,
        fetch_func: Callable,
        max_attempts: Optional[int] = None
    ) -> Any:
        """
        Execute une fonction avec retry logic

        Args:
            fetch_func: Fonction a executer
            max_attempts: Nombre max de tentatives

        Returns:
            Resultat de la fonction

        Raises:
            Exception si toutes les tentatives echouent
        """
        if max_attempts is None:
            max_attempts = self.config.API_RETRY_ATTEMPTS

        last_error = None

        for attempt in range(1, max_attempts + 1):
            try:
                result = fetch_func()
                if result:
                    return result
            except Exception as e:
                last_error = e
                if attempt < max_attempts:
                    # Backoff exponentiel
                    sleep_time = self.config.API_RETRY_BACKOFF ** attempt
                    logger.warning(f"[RETRY] Attempt {attempt}/{max_attempts} failed. "
                                 f"Retrying in {sleep_time}s... Error: {e}")
                    time.sleep(sleep_time)
                else:
                    logger.error(f"[RETRY] All {max_attempts} attempts failed.")

        raise last_error if last_error else Exception("Fetch failed")

    def _log_activity(
        self,
        activity_type: str,
        data_source: str,
        status: str,
        message: str,
        metadata: Optional[Dict] = None
    ):
        """
        Enregistre une activite dans les logs

        Args:
            activity_type: Type d'activite (data_fetch, cache_hit, etc.)
            data_source: Source concernee
            status: Statut (success, error, warning)
            message: Message descriptif
            metadata: Metadonnees additionnelles
        """
        try:
            import json

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO economic_activity_logs (
                    activity_type, data_source, status, message, metadata, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                activity_type,
                data_source,
                status,
                message,
                json.dumps(metadata or {}),
                datetime.now().isoformat()
            ))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[LOG] Erreur enregistrement log: {e}")

    def get_recent_logs(self, limit: int = 100) -> list:
        """Recupere les logs recents"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT activity_type, data_source, status, message, created_at
                FROM economic_activity_logs
                ORDER BY created_at DESC
                LIMIT ?
            """, (limit,))

            logs = []
            for row in cursor.fetchall():
                logs.append({
                    'activity_type': row[0],
                    'data_source': row[1],
                    'status': row[2],
                    'message': row[3],
                    'created_at': row[4]
                })

            conn.close()
            return logs

        except Exception as e:
            logger.error(f"[LOG] Erreur recuperation logs: {e}")
            return []

    def _get_cached_data(
        self,
        cache_key: str,
        ttl_seconds: Optional[int] = None
    ) -> Optional[Any]:
        """
        Helper pour récupérer directement les données du cache

        Args:
            cache_key: Clé de cache
            ttl_seconds: TTL en secondes (converti en heures)

        Returns:
            Données du cache ou None
        """
        max_age_hours = ttl_seconds / 3600 if ttl_seconds else None

        cached = self.cache_manager.get_cached_data(
            cache_key,
            max_age_hours=max_age_hours,
            allow_stale=True
        )

        if cached and cached.get('data'):
            return cached['data']

        return None

    def _set_cached_data(
        self,
        cache_key: str,
        data: Any,
        data_source: str,
        data_type: str,
        ttl_seconds: Optional[int] = None
    ) -> bool:
        """
        Helper pour stocker des données dans le cache

        Args:
            cache_key: Clé de cache
            data: Données à stocker
            data_source: Source des données
            data_type: Type de données
            ttl_seconds: TTL en secondes (converti en heures)

        Returns:
            True si succès
        """
        expiry_hours = ttl_seconds / 3600 if ttl_seconds else 12

        return self.cache_manager.set_cached_data(
            cache_key,
            data,
            data_source,
            data_type,
            expiry_hours=int(expiry_hours)
        )

    def _cache_data(
        self,
        cache_key: str,
        data: Any,
        ttl_seconds: Optional[int] = None
    ) -> bool:
        """
        Helper simple pour stocker des données dans le cache
        Extrait automatiquement source et type de la clé

        Args:
            cache_key: Clé de cache (format: source_type_...)
            data: Données à stocker
            ttl_seconds: TTL en secondes

        Returns:
            True si succès
        """
        # Extraire source et type de la clé
        parts = cache_key.split('_', 2)
        data_source = parts[0] if len(parts) > 0 else 'unknown'
        data_type = parts[1] if len(parts) > 1 else 'unknown'

        return self._set_cached_data(
            cache_key,
            data,
            data_source,
            data_type,
            ttl_seconds
        )

    def invalidate_cache(self, cache_key: str) -> bool:
        """Invalide une entree de cache"""
        return self.cache_manager.invalidate_cache(cache_key)

    def get_cache_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques du cache"""
        return self.cache_manager.get_cache_stats()
