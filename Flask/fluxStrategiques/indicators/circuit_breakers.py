"""
Circuit Breaker et Retry pour connecteurs FluxStrategiques

Implémentation légère sans dépendance externe (pybreaker) pour éviter
les cascades de failures sur les APIs externes (GDELT, World Bank, etc.)

Pattern: Circuit Breaker avec states CLOSED → OPEN → HALF_OPEN → CLOSED
"""

import time
import threading
import requests  # Pour requests.RequestException dans GDELTCircuitBreaker
from datetime import datetime, timedelta
from typing import Callable, Any, Optional
import logging

logger = logging.getLogger(__name__)


class CircuitBreakerError(Exception):
    """Exception levée quand le circuit breaker est ouvert"""
    pass


# =============================================================================
# EXCEPTIONS GDELT - Définies ici pour éviter dépendances circulaires
# =============================================================================

class GDELTError(Exception):
    """Exception de base pour toutes les erreurs GDELT"""
    pass


class GDELTRateLimitError(GDELTError):
    """Erreur de rate limit GDELT (429)"""
    pass


class GDELTValidationError(GDELTError):
    """Erreur de validation de la réponse GDELT (schema invalide)"""
    pass


class GDELTTimeoutError(GDELTError):
    """Timeout lors de la requête GDELT"""
    pass


class GDELTNoDataError(GDELTError):
    """Aucune donnée retournée par GDELT"""
    pass


class CircuitBreaker:
    """
    Circuit breaker simple avec fallback

    States:
    - CLOSED: Fonctionne normalement
    - OPEN: Échecs consécutifs > threshold, bypass direct
    - HALF_OPEN: Test après timeout, Allows limited requests
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        expected_exception: tuple = (Exception,)
    ):
        """
        Args:
            failure_threshold: Nombre d'échecs consécutifs avant d'ouvrir le circuit
            recovery_timeout: Secondes avant de passer en HALF_OPEN
            expected_exception: Tuple d'exceptions qui déclenchent le failure count
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception

        self._failure_count = 0
        self._last_failure_time: Optional[datetime] = None
        self._state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
        self._lock = threading.RLock()

    @property
    def state(self) -> str:
        """État actuel du circuit breaker"""
        with self._lock:
            return self._state

    @property
    def is_open(self) -> bool:
        """True si le circuit est ouvert (doit bypass, backoff exponentiel)"""
        with self._lock:
            if self._state == "OPEN":
                # Backoff exponentiel : 60s, 120s, 240s... plafonné à 3600s
                consecutive_opens = max(0, self._failure_count - self.failure_threshold)
                backoff = min(self.recovery_timeout * (2 ** consecutive_opens), 3600)
                if self._last_failure_time and \
                   datetime.now() - self._last_failure_time >= timedelta(seconds=backoff):
                    self._transition_to_half_open()
                return self._state == "OPEN"
            return False

    def _transition_to_open(self):
        """Transition vers OPEN state"""
        with self._lock:
            if self._state != "OPEN":
                logger.warning(f"[CircuitBreaker] État → OPEN (échecs: {self._failure_count})")
                self._state = "OPEN"
                self._last_failure_time = datetime.now()

    def _transition_to_half_open(self):
        """Transition vers HALF_OPEN state"""
        with self._lock:
            if self._state == "OPEN":
                logger.info("[CircuitBreaker] État → HALF_OPEN (test de recovery)")
                self._state = "HALF_OPEN"

    def _transition_to_closed(self):
        """Transition vers CLOSED state (rétabli)"""
        with self._lock:
            if self._state != "CLOSED":
                logger.info("[CircuitBreaker] État → CLOSED (service rétabli)")
                self._state = "CLOSED"
                self._failure_count = 0
                self._last_failure_time = None

    def record_success(self):
        """Enregistre un succès (reset failure count)"""
        with self._lock:
            if self._state == "HALF_OPEN":
                self._transition_to_closed()
            elif self._state == "CLOSED":
                self._failure_count = 0

    def record_failure(self):
        """Enregistre un échec (incrémente failure count)"""
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = datetime.now()

            if self._state == "CLOSED" and self._failure_count >= self.failure_threshold:
                self._transition_to_open()
            elif self._state == "HALF_OPEN":
                # Échec pendant HALF_OPEN → retour à OPEN
                self._transition_to_open()

    def reset(self):
        """Reset manuel du circuit breaker"""
        with self._lock:
            self._transition_to_closed()


def gdelt_retry(max_attempts: int = 3):
    """
    Décorateur de retry avec exponential backoff pour GDELT

    Args:
        max_attempts: Nombre maximum de tentatives (défaut: 3)
    """
    def decorator(func: Callable) -> Callable:
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None

            for attempt in range(1, max_attempts + 1):
                try:
                    result = func(*args, **kwargs)
                    if attempt > 1:
                        logger.info(f"[Retry] {func.__name__} réussi après {attempt} tentatives")
                    return result
                except Exception as e:
                    last_exception = e

                    if attempt == max_attempts:
                        logger.error(f"[Retry] {func.__name__} échoué après {max_attempts} tentatives: {e}")
                        raise

                    # Exponential backoff: 2^attempt secondes (2, 4, 8...)
                    backoff_seconds = min(2 ** attempt, 10)  # Cap à 10s max
                    logger.warning(f"[Retry] Tentative {attempt}/{max_attempts} échouée, retry dans {backoff_seconds}s")
                    time.sleep(backoff_seconds)

            raise last_exception

        return wrapper
    return decorator


class GDELTCircuitBreaker(CircuitBreaker):
    """Circuit breaker spécialisé pour GDELT"""

    def __init__(self):
        super().__init__(
            failure_threshold=5,      # 5 erreurs consécutives → OPEN
            recovery_timeout=60,      # 60s avant test HALF_OPEN
            expected_exception=(requests.RequestException, ValueError, KeyError)
        )


# Convenience function pour créer un circuit breaker GDELT
def create_gdelt_circuit_breaker() -> GDELTCircuitBreaker:
    """Crée et retourne un circuit breaker configuré pour GDELT"""
    return GDELTCircuitBreaker()
