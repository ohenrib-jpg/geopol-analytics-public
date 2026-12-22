"""
Métriques Prometheus spécifiques au connecteur GDELT

Collecte et expose les métriques de performance, erreurs, et utilisation
pour le monitoring opérationnel de GDELT dans FluxStrategiques.
"""

import logging
from typing import Optional, Dict, Any
from datetime import datetime

# Prometheus client - import conditionnel pour éviter erreur si non installé
try:
    from prometheus_client import (
        Counter,
        Histogram,
        Gauge,
        Summary,
        REGISTRY
    )
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger = logging.getLogger(__name__)
    logger.warning("[Metrics] prometheus_client non disponible - métriques désactivées")
    # Définir des stubs pour éviter les erreurs
    Counter = lambda *args, **kwargs: None
    Histogram = lambda *args, **kwargs: None
    Gauge = lambda *args, **kwargs: None
    Summary = lambda *args, **kwargs: None

logger = logging.getLogger(__name__)


# =============================================================================
# MÉTRIQUES GDELT - Définition
# =============================================================================

if PROMETHEUS_AVAILABLE:
    # Requests total (Counter)
    gdelt_requests_total = Counter(
        'gdelt_requests_total',
        'Total number of GDELT API requests',
        ['material', 'endpoint', 'status']  # labels
    )

    # Request duration (Histogram - buckets pour p50/p95/p99)
    gdelt_request_duration_seconds = Histogram(
        'gdelt_request_duration_seconds',
        'GDELT API request duration in seconds',
        ['endpoint'],
        buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)  # buckets adaptés GDELT
    )

    # Articles fetched (Gauge - valeur instantanée)
    gdelt_articles_fetched = Gauge(
        'gdelt_articles_fetched',
        'Number of articles fetched per request',
        ['material']
    )

    # Cache hits (Counter)
    gdelt_cache_hits_total = Counter(
        'gdelt_cache_hits_total',
        'Total number of cache hits'
    )

    # Cache miss (Counter)
    gdelt_cache_misses_total = Counter(
        'gdelt_cache_misses_total',
        'Total number of cache misses'
    )

    # Errors (Counter)
    gdelt_errors_total = Counter(
        'gdelt_errors_total',
        'Total number of GDELT errors',
        ['error_type', 'material']  # error_type: timeout, http_error, json_error, etc.
    )

    # Circuit breaker state (Gauge: 0=closed, 1=half_open, 2=open)
    gdelt_circuit_breaker_state = Gauge(
        'gdelt_circuit_breaker_state',
        'Current state of GDELT circuit breaker (0=closed, 1=half_open, 2=open)'
    )

    # Failure count (Gauge)
    gdelt_failure_count = Gauge(
        'gdelt_failure_count',
        'Current failure count in circuit breaker'
    )

    # Quota remaining estimation (Gauge) - estimé car GDELT pas de quota documenté
    gdelt_quota_remaining = Gauge(
        'gdelt_quota_remaining',
        'Estimated remaining requests per minute (rate limit)'
    )

    # Data freshness (Gauge) - temps depuis dernière données (en minutes)
    gdelt_data_freshness_minutes = Gauge(
        'gdelt_data_freshness_minutes',
        'Minutes since last successful data fetch',
        ['material']
    )

    # Average tone (Gauge) - tonalité moyenne articles
    gdelt_avg_tone = Gauge(
        'gdelt_avg_tone',
        'Average tone of articles (-10 à +10)',
        ['material']
    )

    # Alerts triggered (Counter) - nombre d'alertes détectées
    gdelt_alerts_triggered_total = Counter(
        'gdelt_alerts_triggered_total',
        'Total number of supply chain alerts triggered',
        ['material', 'severity']  # severity: CRITICAL, HIGH, MEDIUM, LOW
    )

else:
    # Stub classes si Prometheus indisponible
    gdelt_requests_total = None
    gdelt_request_duration_seconds = None
    gdelt_articles_fetched = None
    gdelt_cache_hits_total = None
    gdelt_cache_misses_total = None
    gdelt_errors_total = None
    gdelt_circuit_breaker_state = None
    gdelt_failure_count = None
    gdelt_quota_remaining = None
    gdelt_data_freshness_minutes = None
    gdelt_avg_tone = None
    gdelt_alerts_triggered_total = None


# =============================================================================
# COLLECTEUR DE MÉTRIQUES GDELT
# =============================================================================

class GDELTMetricsCollector:
    """
    Collecteur de métriques pour GDELT.

    Encapsule l'accès aux métriques Prometheus et fournit des méthodes
    de haut niveau pour enregistrer les événements GDELT.

    Usage:
        collector = GDELTMetricsCollector()
        collector.record_request(material='NEODYMIUM', endpoint='search', status='success', duration=1.23)
        collector.record_cache_hit()
        collector.record_error('timeout', 'GALLIUM')
        collector.update_circuit_breaker_state(circuit_breaker)
    """

    def __init__(self):
        """Initialise le collecteur"""
        self._last_request_timestamps: Dict[str, datetime] = {}
        self._material_data_timestamp: Dict[str, datetime] = {}

    def record_request(
        self,
        material: str,
        endpoint: str,
        status: str,
        duration: float
    ) -> None:
        """
        Enregistre une requête GDELT

        Args:
            material: Code matériau
            endpoint: Type d'endpoint ('search', 'trend', 'batch')
            status: 'success', 'error', 'timeout', etc.
            duration: Durée en secondes
        """
        if not PROMETHEUS_AVAILABLE:
            return

        # Requests total
        gdelt_requests_total.labels(
            material=material,
            endpoint=endpoint,
            status=status
        ).inc()

        # Duration histogram
        gdelt_request_duration_seconds.labels(endpoint=endpoint).observe(duration)

        # Update last request timestamp
        key = f"{material}:{endpoint}"
        self._last_request_timestamps[key] = datetime.now()

    def record_cache_result(self, hit: bool) -> None:
        """
        Enregistre un hit/miss cache

        Args:
            hit: True si cache hit, False si miss
        """
        if not PROMETHEUS_AVAILABLE:
            return

        if hit:
            gdelt_cache_hits_total.inc()
        else:
            gdelt_cache_misses_total.inc()

    def record_articles_fetched(self, material: str, count: int) -> None:
        """
        Enregistre le nombre d'articles récupérés

        Args:
            material: Code matériau
            count: Nombre d'articles
        """
        if not PROMETHEUS_AVAILABLE:
            return

        gdelt_articles_fetched.labels(material=material).set(count)

        # Update data freshness timestamp
        self._material_data_timestamp[material] = datetime.now()

    def record_error(self, error_type: str, material: str) -> None:
        """
        Enregistre une erreur GDELT

        Args:
            error_type: Type d'erreur ('timeout', 'http_error', 'json_error', 'rate_limit', etc.)
            material: Code matériau
        """
        if not PROMETHEUS_AVAILABLE:
            return

        gdelt_errors_total.labels(
            error_type=error_type,
            material=material
        ).inc()

    def update_circuit_breaker(self, circuit_breaker) -> None:
        """
        Met à jour les métriques du circuit breaker

        Args:
            circuit_breaker: Instance CircuitBreaker
        """
        if not PROMETHEUS_AVAILABLE or not circuit_breaker:
            return

        # State (0=CLOSED, 1=HALF_OPEN, 2=OPEN)
        state_map = {"CLOSED": 0, "HALF_OPEN": 1, "OPEN": 2}
        state_value = state_map.get(circuit_breaker.state, 3)  # 3 = unknown

        gdelt_circuit_breaker_state.set(state_value)
        gdelt_failure_count.set(circuit_breaker._failure_count)

    def update_data_freshness(self) -> None:
        """
        Met à jour les métriques de fraîcheur des données.

        Calcule le temps écoulé depuis le dernier fetch pour chaque matériau.
        Doit être appelé périodiquement (ex: chaque minute) par un scheduler.
        """
        if not PROMETTHEUS_AVAILABLE:
            return

        now = datetime.now()
        for material, last_update in self._material_data_timestamp.items():
            minutes_elapsed = (now - last_update).total_seconds() / 60.0
            gdelt_data_freshness_minutes.labels(material=material).set(minutes_elapsed)

    def record_tone_metrics(self, material: str, avg_tone: float) -> None:
        """
        Enregistre les métriques de tonalité (sentiment) des articles

        Args:
            material: Code matériau
            avg_tone: Tonalité moyenne (-10 à +10)
        """
        if not PROMETHEUS_AVAILABLE:
            return

        gdelt_avg_tone.labels(material=material).set(avg_tone)

    def record_alerts(
        self,
        material: str,
        alerts: list,
        severity_mapping: Optional[Dict[str, str]] = None
    ) -> None:
        """
        Enregistre les alertes détectées

        Args:
            material: Code matériau
            alerts: Liste d'alertes (chacune avec 'severity')
            severity_mapping: Mapping pour normaliser les sévérités
        """
        if not PROMETHEUS_AVAILABLE:
            return

        if severity_mapping is None:
            severity_mapping = {
                'CRITICAL': 'CRITICAL',
                'HIGH': 'HIGH',
                'MEDIUM': 'MEDIUM',
                'LOW': 'LOW'
            }

        for alert in alerts:
            severity = alert.get('severity', 'MEDIUM')
            normalized_severity = severity_mapping.get(severity, 'MEDIUM')
            gdelt_alerts_triggered_total.labels(
                material=material,
                severity=normalized_severity
            ).inc()

    def get_metrics_summary(self) -> Dict[str, Any]:
        """
        Retourne un résumé textuel des métriques pour debugging

        Returns:
            Dict avec compteurs et valeurs actuelles
        """
        if not PROMETHEUS_AVAILABLE:
            return {"error": "Prometheus non disponible"}

        # Note: Pour récupérer les vraies valeurs, il faudrait utiliser
        # prometheus_client.REGISTRY.get_sample_value()
        # Mais cette méthode est complexe, on retourne un placeholder
        return {
            "status": "metrics_collector_active",
            "materials_tracked": list(self._material_data_timestamp.keys()),
            "metrics_available": [
                'gdelt_requests_total',
                'gdelt_request_duration_seconds',
                'gdelt_articles_fetched',
                'gdelt_cache_hits_total',
                'gdelt_cache_misses_total',
                'gdelt_errors_total',
                'gdelt_circuit_breaker_state',
                'gdelt_failure_count',
                'gdelt_data_freshness_minutes',
                'gdelt_avg_tone',
                'gdelt_alerts_triggered_total'
            ]
        }


# =============================================================================
# INSTANCE GLOBALE (singleton)
# =============================================================================

_metrics_collector: Optional[GDELTMetricsCollector] = None


def get_gdelt_metrics_collector() -> GDELTMetricsCollector:
    """
    Retourne l'instance singleton du collecteur de métriques GDELT.

    Crée l'instance si ce n'est pas déjà fait (lazy initialization).

    Returns:
        Instance GDELTMetricsCollector
    """
    global _metrics_collector
    if _metrics_collector is None:
        _metrics_collector = GDELTMetricsCollector()
    return _metrics_collector


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    'get_gdelt_metrics_collector',
    'gdelt_requests_total',
    'gdelt_request_duration_seconds',
    'gdelt_articles_fetched',
    'gdelt_cache_hits_total',
    'gdelt_cache_misses_total',
    'gdelt_errors_total',
    'gdelt_circuit_breaker_state',
    'gdelt_failure_count',
    'gdelt_quota_remaining',
    'gdelt_data_freshness_minutes',
    'gdelt_avg_tone',
    'gdelt_alerts_triggered_total',
    'PROMETHEUS_AVAILABLE'
]
