from typing import Any, Optional
from datetime import datetime, timedelta
import threading

class CacheManager:
    """
    Cache manager centralisé pour tous les connecteurs
    Support : mémoire, Redis (futur)
    """

    def __init__(self, backend: str = 'memory', ttl_default: int = 3600):
        self.backend = backend
        self.ttl_default = ttl_default
        self._cache = {}  # Pour backend=memory
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[Any]:
        """Récupère du cache"""
        with self._lock:
            if key not in self._cache:
                return None

            value, expires_at = self._cache[key]
            if datetime.now() > expires_at:
                del self._cache[key]
                return None

            return value

    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """Stocke dans le cache"""
        ttl = ttl or self.ttl_default
        expires_at = datetime.now() + timedelta(seconds=ttl)

        with self._lock:
            self._cache[key] = (value, expires_at)

    def clear(self, pattern: Optional[str] = None):
        """Vide le cache"""
        with self._lock:
            if pattern is None:
                self._cache.clear()
            else:
                # Vider les clés correspondant au pattern
                to_delete = [k for k in self._cache if pattern in k]
                for k in to_delete:
                    del self._cache[k]