from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import logging

class ConnectorException(Exception):
    """Exception de base pour tous les connecteurs"""
    pass

class RateLimitException(ConnectorException):
    """Exception rate limit"""
    pass

class ConfigException(ConnectorException):
    """Exception configuration"""
    pass

class ConnectorBase(ABC):
    """
    Classe de base abstraite pour tous les connecteurs API

    Responsabilités :
    - Interface commune (contrat)
    - Config management
    - Error handling standardisé
    - Logging cohérent
    - Test connection
    """

    # À implémenter par sous-classe
    CONNECTOR_NAME: str = None          # 'fred', 'acled', etc.
    REQUIRED_CONFIG: list = []          # Clés config requises
    BASE_URL: str = None                # URL de base API
    TIMEOUT_DEFAULT: int = 30           # Timeout par défaut

    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 cache_manager=None, rate_limiter=None):
        """
        Initialise le connecteur

        Args:
            config: Configuration {api_key, endpoint, etc}
            cache_manager: Gestionnaire de cache centralisé (tous types supportés)
            rate_limiter: Limiteur de taux centralisé
        """
        self.config = config or {}
        self.rate_limiter = rate_limiter
        self.logger = logging.getLogger(f"{__name__}.{self.CONNECTOR_NAME}")

        # Adapter le cache_manager si nécessaire pour unifier l'interface
        if cache_manager is not None:
            from .cache_adapter import CacheManagerAdapter
            # Détecter si c'est déjà un adaptateur
            if isinstance(cache_manager, CacheManagerAdapter):
                self.cache_manager = cache_manager
            else:
                # Créer un adaptateur avec le nom du connecteur comme source
                self.cache_manager = CacheManagerAdapter(
                    cache_manager,
                    cache_source=self.CONNECTOR_NAME or 'connectors'
                )
                self.logger.debug(f"[{self.CONNECTOR_NAME}] Cache adapté via CacheManagerAdapter")
        else:
            self.cache_manager = None

        self._validate_config()

        self.logger.info(f"[{self.CONNECTOR_NAME}] Connecteur initialisé")

    def _validate_config(self):
        """Valide la configuration"""
        for key in self.REQUIRED_CONFIG:
            if key not in self.config:
                raise ConfigException(
                    f"Config manquante pour {self.CONNECTOR_NAME}: {key}"
                )

    @abstractmethod
    def test_connection(self) -> bool:
        """Teste la connexion à l'API - À implémenter"""
        pass

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé de l'API"""
        pass

    # ========================================================================
    # Méthodes utilitaires communes
    # ========================================================================

    def _get_cached(self, key: str) -> Optional[Any]:
        """Récupère depuis le cache centralisé"""
        if not self.cache_manager:
            return None
        return self.cache_manager.get(key)

    def _set_cache(self, key: str, value: Any, ttl: int = 3600):
        """Stocke dans le cache centralisé"""
        if not self.cache_manager:
            return
        self.cache_manager.set(key, value, ttl=ttl)

    def _apply_rate_limit(self):
        """Applique rate limiting centralisé"""
        if not self.rate_limiter:
            return
        self.rate_limiter.acquire(self.CONNECTOR_NAME)

    def _log_request(self, method: str, endpoint: str, params: dict = None):
        """Log standardisé de requête"""
        self.logger.debug(
            f"[{self.CONNECTOR_NAME}] {method} {endpoint} "
            f"params={params or {}}"
        )

    def _handle_error(self, error: Exception, context: str = "") -> Dict:
        """Gestion d'erreur standardisée"""
        error_msg = str(error)

        if isinstance(error, RateLimitException):
            self.logger.warning(f"[{self.CONNECTOR_NAME}] Rate limit: {context}")
            return {
                'success': False,
                'error_type': 'rate_limit',
                'error': error_msg,
                'retry_after': getattr(error, 'retry_after', None)
            }

        elif isinstance(error, ConfigException):
            self.logger.error(f"[{self.CONNECTOR_NAME}] Config error: {context}")
            return {
                'success': False,
                'error_type': 'config',
                'error': error_msg
            }

        else:
            self.logger.error(
                f"[{self.CONNECTOR_NAME}] Error: {context}",
                exc_info=error
            )
            return {
                'success': False,
                'error_type': 'api',
                'error': error_msg
            }