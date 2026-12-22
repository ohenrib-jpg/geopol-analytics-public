"""
Base Security Connector

Abstract base class for all security connectors
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
import logging
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class BaseSecurityConnector(ConnectorBase):
    """
    Abstract base class for security connectors

    Args:
        context: SecurityContext instance
        config: Configuration dict
    """

    CONNECTOR_NAME: str = None
    REQUIRED_CONFIG: list = []

    def __init__(self, context: Any, config: Optional[Dict[str, Any]] = None, **kwargs):
        self.context = context
        # Merge context config with provided config
        context_config = self._load_config_from_context()
        merged_config = {**context_config, **(config or {})}

        # Initialize parent ConnectorBase
        super().__init__(merged_config, **kwargs)

    def _load_config_from_context(self) -> Dict:
        """Load connector-specific configuration from context"""
        # Get from security context config or create default
        connector_name = self.__class__.__name__.replace('Connector', '').lower()
        return self.context.config.get(connector_name, {}) if self.context.config else {}

    def get_required_config(self) -> list:
        """Get list of required configuration keys"""
        return self.REQUIRED_CONFIG

    def get_db_manager(self) -> Any:
        """Get database manager from context"""
        return self.context.get_db_manager()

    def get_app(self) -> Any:
        """Get Flask app from context"""
        return self.context.get_app()


class CachedSecurityConnector(BaseSecurityConnector):
    """
    Base class for connectors with caching support

    Args:
        context: SecurityContext instance
    """

    def __init__(self, context: Any):
        super().__init__(context)
        self.cache = {}
        self.cache_ttl = self.config.get('cache_ttl', 3600)  # 1 hour default

    def _get_from_cache(self, cache_key: str) -> Optional[Any]:
        """Get data from cache if available and not expired"""
        cached_data = self.cache.get(cache_key)
        if cached_data and 'timestamp' in cached_data:
            import time
            if time.time() - cached_data['timestamp'] < self.cache_ttl:
                return cached_data['data']
        return None

    def _set_cache(self, cache_key: str, data: Any):
        """Store data in cache"""
        import time
        self.cache[cache_key] = {
            'data': data,
            'timestamp': time.time()
        }

    def clear_cache(self):
        """Clear all cached data"""
        self.cache = {}

    def get_cached(self, cache_key: str, fetch_func: callable) -> Any:
        """
        Get data from cache or fetch if not available

        Args:
            cache_key: Cache key
            fetch_func: Function to call if data not in cache

        Returns:
            Cached or freshly fetched data
        """
        cached_data = self._get_from_cache(cache_key)
        if cached_data is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return cached_data

        logger.debug(f"Cache miss for {cache_key}, fetching fresh data")
        fresh_data = fetch_func()
        self._set_cache(cache_key, fresh_data)
        return fresh_data