"""
Adaptateur de Cache Unifié
Permet aux connecteurs d'utiliser différents types de CacheManager avec une interface unique
"""
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


class CacheManagerAdapter:
    """
    Adaptateur qui expose l'interface simple get(key)/set(key, value, ttl)
    et délègue aux différents types de CacheManager (économique, global, simple)
    """

    def __init__(self, cache_manager, cache_source: str = "connectors"):
        """
        Initialise l'adaptateur

        Args:
            cache_manager: Instance du CacheManager (économique, global ou simple)
            cache_source: Préfixe source pour le cache (ex: "connectors", "economic", "security")
        """
        self.cache_manager = cache_manager
        self.cache_source = cache_source
        self.cache_type = self._detect_cache_type()

        logger.debug(f"[CACHE_ADAPTER] Type détecté: {self.cache_type}")

    def _detect_cache_type(self) -> str:
        """
        Détecte le type de CacheManager pour savoir quelle méthode utiliser

        Returns:
            'simple' (get/set), 'economic' (get_cached_data/set_cached_data),
            'global' (get(source, identifier)/set(source, identifier, data))
        """
        if hasattr(self.cache_manager, 'get_cached_data'):
            return 'economic'
        elif hasattr(self.cache_manager, 'get'):
            # Vérifier la signature de get()
            import inspect
            sig = inspect.signature(self.cache_manager.get)
            params = list(sig.parameters.keys())

            # Exclure 'self'
            params = [p for p in params if p != 'self']

            if len(params) >= 2:
                # get(source, identifier, ...) - Cache global
                return 'global'
            else:
                # get(key) - Cache simple
                return 'simple'
        else:
            logger.warning("[CACHE_ADAPTER] Type de cache inconnu, utilisation mode simple par défaut")
            return 'simple'

    def get(self, key: str) -> Optional[Any]:
        """
        Récupère une valeur du cache
        Interface unifiée : get(key)

        Args:
            key: Clé de cache

        Returns:
            Valeur du cache ou None
        """
        try:
            if self.cache_type == 'economic':
                # CacheManager économique : get_cached_data(cache_key, max_age_hours, allow_stale)
                cached = self.cache_manager.get_cached_data(
                    cache_key=key,
                    max_age_hours=2,
                    allow_stale=True
                )
                if cached:
                    return cached.get('data')
                return None

            elif self.cache_type == 'global':
                # Cache global : get(source, identifier, ignore_expiration)
                cached = self.cache_manager.get(
                    source=self.cache_source,
                    identifier=key,
                    ignore_expiration=False
                )
                if cached:
                    return cached.get('data')
                return None

            else:  # simple
                # Cache simple : get(key)
                return self.cache_manager.get(key)

        except Exception as e:
            logger.error(f"[CACHE_ADAPTER] Erreur get({key}): {e}")
            return None

    def set(self, key: str, value: Any, ttl: int = 3600):
        """
        Stocke une valeur dans le cache
        Interface unifiée : set(key, value, ttl)

        Args:
            key: Clé de cache
            value: Valeur à stocker
            ttl: Durée de vie en secondes (défaut: 1h)
        """
        try:
            ttl_hours = ttl / 3600  # Convertir secondes en heures

            if self.cache_type == 'economic':
                # CacheManager économique : set_cached_data(cache_key, data, data_source, data_type, expiry_hours, metadata)
                # max(1, ...) : TTL sub-horaire arrondi a 1h minimum (sinon int(0.x) = 0 → expire immediatement)
                self.cache_manager.set_cached_data(
                    cache_key=key,
                    data=value,
                    data_source=self.cache_source,
                    data_type='connector',
                    expiry_hours=max(1, int(ttl_hours)),
                    metadata={'adapter': True}
                )

            elif self.cache_type == 'global':
                # Cache global : set(source, identifier, data, ttl_hours, compress)
                self.cache_manager.set(
                    source=self.cache_source,
                    identifier=key,
                    data=value,
                    ttl_hours=max(1, int(ttl_hours))
                )

            else:  # simple
                # Cache simple : set(key, value, ttl)
                self.cache_manager.set(key, value, ttl=ttl)

        except Exception as e:
            logger.error(f"[CACHE_ADAPTER] Erreur set({key}): {e}")

    def delete(self, key: str) -> bool:
        """
        Supprime une entrée du cache

        Args:
            key: Clé à supprimer

        Returns:
            True si supprimé
        """
        try:
            if self.cache_type == 'economic':
                return self.cache_manager.invalidate_cache(key)
            elif self.cache_type == 'global':
                return self.cache_manager.delete(self.cache_source, key)
            else:
                # Cache simple n'a généralement pas de méthode delete
                return False
        except Exception as e:
            logger.error(f"[CACHE_ADAPTER] Erreur delete({key}): {e}")
            return False
