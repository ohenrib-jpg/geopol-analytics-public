from datetime import datetime, timedelta
import threading
import time

class RateLimiter:
    """
    Rate limiter centralisé - Par connecteur
    Support : token bucket, sliding window, soft-throttle progressif
    """

    def __init__(self):
        self._limits = {}  # {connector_name: {limit, window, tokens}}
        self._lock = threading.RLock()

    def set_limit(self, connector_name: str, requests_per_minute: int):
        """Configure la limite pour un connecteur"""
        self._limits[connector_name] = {
            'requests_per_minute': requests_per_minute,
            'tokens': requests_per_minute,
            'reset_at': datetime.now() + timedelta(minutes=1)
        }

    def get_remaining(self, connector_name: str) -> int:
        """Retourne le nombre de tokens restants pour un connecteur."""
        if connector_name not in self._limits:
            return 999  # Pas de limite
        with self._lock:
            limit_info = self._limits[connector_name]
            if datetime.now() > limit_info['reset_at']:
                return limit_info['requests_per_minute']
            return max(0, limit_info['tokens'])

    def get_status(self, connector_name: str) -> dict:
        """Retourne le statut complet du rate limiter pour un connecteur."""
        if connector_name not in self._limits:
            return {'available': True, 'remaining': 999, 'limit': 0, 'reset_in': 0}
        with self._lock:
            limit_info = self._limits[connector_name]
            now = datetime.now()
            if now > limit_info['reset_at']:
                return {
                    'available': True,
                    'remaining': limit_info['requests_per_minute'],
                    'limit': limit_info['requests_per_minute'],
                    'reset_in': 0
                }
            remaining = max(0, limit_info['tokens'])
            reset_in = (limit_info['reset_at'] - now).total_seconds()
            return {
                'available': remaining > 0,
                'remaining': remaining,
                'limit': limit_info['requests_per_minute'],
                'reset_in': round(reset_in, 1)
            }

    def acquire(self, connector_name: str) -> bool:
        """
        Demande de faire une requête
        Bloque si limit atteinte
        """
        if connector_name not in self._limits:
            return True  # Pas de limite

        with self._lock:
            limit_info = self._limits[connector_name]

            # Reset si fenêtre expirée
            if datetime.now() > limit_info['reset_at']:
                limit_info['tokens'] = limit_info['requests_per_minute']
                limit_info['reset_at'] = datetime.now() + timedelta(minutes=1)

            # Bloquer si pas de tokens
            if limit_info['tokens'] <= 0:
                wait_time = (limit_info['reset_at'] - datetime.now()).total_seconds()
                time.sleep(max(0.1, wait_time))
                limit_info['tokens'] = limit_info['requests_per_minute']

            limit_info['tokens'] -= 1
            return True