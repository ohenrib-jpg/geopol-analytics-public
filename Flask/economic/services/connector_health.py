"""
ConnectorHealthMonitor — Circuit breaker et monitoring de santé des connecteurs.

Pattern circuit breaker à 3 états :
  CLOSED    → appels normaux, échecs trackés dans une fenêtre glissante
  OPEN      → appels bloqués pendant COOLDOWN_SECONDS (évite d'attendre en vain)
  HALF_OPEN → un seul cycle fetch autorisé pour tester si le connecteur est revenu

Singleton partagé entre tous les services économiques via get_health_monitor().
Thread-safe : chaque modification passe par un lock.
"""
import time
import threading
import logging
from enum import Enum
from collections import deque

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class ConnectorHealthMonitor:
    # Seuil en échecs consécutifs avant ouverture du circuit
    FAILURE_THRESHOLD = 5
    # Durée de la période OPEN avant passage en HALF_OPEN (secondes)
    COOLDOWN_SECONDS = 60
    # Taille de la fenêtre glissante pour le calcul du taux d'échec
    WINDOW_SIZE = 10
    # Taux d'échec sur la fenêtre qui déclenche l'ouverture du circuit
    FAILURE_RATE_THRESHOLD = 0.8

    def __init__(self):
        self._connectors = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Enregistrement des résultats
    # ------------------------------------------------------------------

    def record_success(self, connector_name: str, latency_ms: float = 0):
        """Enregistre un appel réussi. Réinitialise les échecs consécutifs."""
        state = self._get_or_create(connector_name)
        with self._lock:
            state['consecutive_failures'] = 0
            state['results'].append(True)
            state['latencies'].append(latency_ms)
            state['last_success'] = time.time()
            if state['circuit_state'] == CircuitState.HALF_OPEN:
                state['circuit_state'] = CircuitState.CLOSED
                logger.info(f"[HEALTH] {connector_name}: circuit fermé (test réussi)")

    def record_failure(self, connector_name: str):
        """Enregistre un échec. Ouvre le circuit si seuil atteint."""
        state = self._get_or_create(connector_name)
        with self._lock:
            state['consecutive_failures'] += 1
            state['results'].append(False)
            state['last_failure'] = time.time()

            # Déjà ouvert → rien à faire
            if state['circuit_state'] == CircuitState.OPEN:
                return

            # Seuil consécutif
            if state['consecutive_failures'] >= self.FAILURE_THRESHOLD:
                state['circuit_state'] = CircuitState.OPEN
                state['circuit_opened_at'] = time.time()
                logger.warning(
                    f"[HEALTH] {connector_name}: circuit OUVERT "
                    f"({self.FAILURE_THRESHOLD} échecs consécutifs)"
                )
                return

            # Taux sur fenêtre glissante
            if self._failure_rate_unlocked(state) >= self.FAILURE_RATE_THRESHOLD:
                state['circuit_state'] = CircuitState.OPEN
                state['circuit_opened_at'] = time.time()
                logger.warning(
                    f"[HEALTH] {connector_name}: circuit OUVERT "
                    f"(taux d'échec {self._failure_rate_unlocked(state):.0%} sur fenêtre)"
                )

    # ------------------------------------------------------------------
    # Disponibilité
    # ------------------------------------------------------------------

    def is_available(self, connector_name: str) -> bool:
        """
        Vérifie si un connecteur peut être appelé.
        - CLOSED  → True
        - OPEN    → False, sauf si le cooldown est écoulé (transition vers HALF_OPEN)
        - HALF_OPEN → True (un test est autorisé)
        """
        state = self._get_or_create(connector_name)
        with self._lock:
            return self._is_available_unlocked(state, connector_name)

    def _is_available_unlocked(self, state: dict, connector_name: str) -> bool:
        """Même logique, à appeler avec self._lock déjà tenu."""
        if state['circuit_state'] == CircuitState.CLOSED:
            return True
        if state['circuit_state'] == CircuitState.OPEN:
            elapsed = time.time() - (state.get('circuit_opened_at') or 0)
            if elapsed >= self.COOLDOWN_SECONDS:
                state['circuit_state'] = CircuitState.HALF_OPEN
                logger.info(
                    f"[HEALTH] {connector_name}: demi-ouvert "
                    f"(cooldown écoulé, test autorisé)"
                )
                return True
            return False
        # HALF_OPEN
        return True

    # ------------------------------------------------------------------
    # Statut / reporting
    # ------------------------------------------------------------------

    def get_status(self, connector_name: str) -> dict:
        """Retourne un snapshot du statut d'un connecteur."""
        state = self._get_or_create(connector_name)
        with self._lock:
            latencies = list(state['latencies'])
            results = list(state['results'])
            return {
                'name': connector_name,
                'circuit_state': state['circuit_state'].value,
                'available': self._is_available_unlocked(state, connector_name),
                'consecutive_failures': state['consecutive_failures'],
                'failure_rate': round(self._failure_rate_unlocked(state), 2),
                'avg_latency_ms': round(sum(latencies) / len(latencies), 1) if latencies else 0,
                'calls_total': len(results),
                'calls_success': sum(results),
                'last_success': state.get('last_success'),
                'last_failure': state.get('last_failure'),
            }

    def get_all_status(self) -> dict:
        """Retourne le statut de tous les connecteurs enregistrés."""
        with self._lock:
            names = list(self._connectors.keys())
        return {name: self.get_status(name) for name in names}

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_or_create(self, name: str) -> dict:
        if name not in self._connectors:
            with self._lock:
                if name not in self._connectors:
                    self._connectors[name] = {
                        'circuit_state': CircuitState.CLOSED,
                        'consecutive_failures': 0,
                        'results': deque(maxlen=self.WINDOW_SIZE),
                        'latencies': deque(maxlen=20),
                        'last_success': None,
                        'last_failure': None,
                        'circuit_opened_at': None,
                    }
        return self._connectors[name]

    @staticmethod
    def _failure_rate_unlocked(state: dict) -> float:
        results = list(state['results'])
        if not results:
            return 0.0
        return 1.0 - (sum(results) / len(results))


# ---------------------------------------------------------------------------
# Singleton au niveau du module
# ---------------------------------------------------------------------------
_monitor_instance = None
_monitor_lock = threading.Lock()


def get_health_monitor() -> ConnectorHealthMonitor:
    """Retourne l'instance singleton du ConnectorHealthMonitor."""
    global _monitor_instance
    if _monitor_instance is None:
        with _monitor_lock:
            if _monitor_instance is None:
                _monitor_instance = ConnectorHealthMonitor()
    return _monitor_instance
