# -*- coding: utf-8 -*-
"""
APIMetricsCollector - Collecte et agrégation des métriques API
Phase 2 : Monitoring FluxStrategiques

Métriques collectées :
- Temps de réponse par API
- Taux de succès/échec
- Utilisation cache
- Performance par tier
"""

from __future__ import annotations

import logging
import time
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class APICallMetric:
    """Métrique d'un appel API individuel"""
    api_name: str
    timestamp: float
    response_time: float
    success: bool
    from_cache: bool = False
    error: Optional[str] = None
    tier: int = 2


@dataclass
class APIAggregatedMetrics:
    """Métriques agrégées pour une API"""
    api_name: str
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    cache_hits: int = 0
    total_response_time: float = 0.0
    min_response_time: float = float('inf')
    max_response_time: float = 0.0
    last_call_time: Optional[float] = None
    last_error: Optional[str] = None

    @property
    def avg_response_time(self) -> float:
        """Temps de réponse moyen"""
        if self.total_calls == 0:
            return 0.0
        return self.total_response_time / self.total_calls

    @property
    def success_rate(self) -> float:
        """Taux de succès"""
        if self.total_calls == 0:
            return 1.0
        return self.successful_calls / self.total_calls

    @property
    def cache_hit_rate(self) -> float:
        """Taux de cache hit"""
        if self.total_calls == 0:
            return 0.0
        return self.cache_hits / self.total_calls

    def to_dict(self) -> Dict[str, Any]:
        """Convertit en dictionnaire pour API JSON"""
        return {
            "api_name": self.api_name,
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "cache_hits": self.cache_hits,
            "avg_response_time_ms": round(self.avg_response_time * 1000, 2),
            "min_response_time_ms": round(self.min_response_time * 1000, 2) if self.min_response_time != float('inf') else 0,
            "max_response_time_ms": round(self.max_response_time * 1000, 2),
            "success_rate": round(self.success_rate, 3),
            "cache_hit_rate": round(self.cache_hit_rate, 3),
            "last_call_time": self.last_call_time,
            "last_error": self.last_error,
        }


class APIMetricsCollector:
    """
    Collecteur de métriques pour le monitoring des APIs FluxStrategiques.

    Fonctionnalités :
    - Collecte temps de réponse, succès/échec, cache hits
    - Agrégation par API et par tier
    - Historique glissant (dernière heure par défaut)
    - Export pour dashboard monitoring

    Usage:
        collector = APIMetricsCollector()

        # Enregistrer un appel
        collector.record_call("gdelt", response_time=1.2, success=True)

        # Récupérer les métriques
        metrics = collector.get_aggregated_metrics()
    """

    def __init__(
        self,
        history_duration: int = 3600,  # 1 heure par défaut
        cleanup_interval: int = 300     # Nettoyage toutes les 5 min
    ):
        self._metrics: List[APICallMetric] = []
        self._lock = threading.RLock()
        self.history_duration = history_duration
        self.cleanup_interval = cleanup_interval
        self._last_cleanup = time.time()

        # Métriques agrégées par API (cache)
        self._aggregated: Dict[str, APIAggregatedMetrics] = {}
        self._aggregated_dirty = True

        # Compteurs globaux
        self._global_stats = {
            "total_calls": 0,
            "total_cache_hits": 0,
            "total_errors": 0,
            "start_time": time.time(),
        }

        logger.info(f"APIMetricsCollector initialisé (history={history_duration}s)")

    def record_call(
        self,
        api_name: str,
        response_time: float,
        success: bool,
        from_cache: bool = False,
        error: Optional[str] = None,
        tier: int = 2
    ):
        """
        Enregistre une métrique d'appel API.

        Args:
            api_name: Nom de l'API (gdelt, yfinance, etc.)
            response_time: Temps de réponse en secondes
            success: Si l'appel a réussi
            from_cache: Si les données viennent du cache
            error: Message d'erreur si échec
            tier: Niveau de priorité (1, 2, 3)
        """
        metric = APICallMetric(
            api_name=api_name.lower(),
            timestamp=time.time(),
            response_time=response_time,
            success=success,
            from_cache=from_cache,
            error=error,
            tier=tier
        )

        with self._lock:
            self._metrics.append(metric)
            self._aggregated_dirty = True

            # Mise à jour compteurs globaux
            self._global_stats["total_calls"] += 1
            if from_cache:
                self._global_stats["total_cache_hits"] += 1
            if not success:
                self._global_stats["total_errors"] += 1

            # Nettoyage périodique
            if time.time() - self._last_cleanup > self.cleanup_interval:
                self._cleanup_old_metrics()

    def _cleanup_old_metrics(self):
        """Supprime les métriques plus vieilles que history_duration"""
        cutoff = time.time() - self.history_duration
        old_count = len(self._metrics)
        self._metrics = [m for m in self._metrics if m.timestamp > cutoff]
        removed = old_count - len(self._metrics)
        self._last_cleanup = time.time()

        if removed > 0:
            logger.debug(f"Nettoyage métriques: {removed} entrées supprimées")

    def get_aggregated_metrics(self, force_refresh: bool = False) -> Dict[str, APIAggregatedMetrics]:
        """
        Retourne les métriques agrégées par API.

        Args:
            force_refresh: Force le recalcul des agrégations

        Returns:
            Dict[api_name, APIAggregatedMetrics]
        """
        with self._lock:
            if not self._aggregated_dirty and not force_refresh:
                return self._aggregated.copy()

            # Recalculer les agrégations
            self._aggregated = {}

            for metric in self._metrics:
                api = metric.api_name

                if api not in self._aggregated:
                    self._aggregated[api] = APIAggregatedMetrics(api_name=api)

                agg = self._aggregated[api]
                agg.total_calls += 1
                agg.total_response_time += metric.response_time
                agg.min_response_time = min(agg.min_response_time, metric.response_time)
                agg.max_response_time = max(agg.max_response_time, metric.response_time)
                agg.last_call_time = metric.timestamp

                if metric.success:
                    agg.successful_calls += 1
                else:
                    agg.failed_calls += 1
                    agg.last_error = metric.error

                if metric.from_cache:
                    agg.cache_hits += 1

            self._aggregated_dirty = False
            return self._aggregated.copy()

    def get_tier_metrics(self) -> Dict[int, Dict[str, Any]]:
        """
        Retourne les métriques agrégées par tier.

        Returns:
            Dict[tier, metrics_dict]
        """
        tier_stats = {1: [], 2: [], 3: []}

        with self._lock:
            for metric in self._metrics:
                tier_stats[metric.tier].append(metric)

        result = {}
        for tier, metrics in tier_stats.items():
            if not metrics:
                result[tier] = {
                    "total_calls": 0,
                    "avg_response_time_ms": 0,
                    "success_rate": 1.0,
                }
                continue

            total = len(metrics)
            success = sum(1 for m in metrics if m.success)
            avg_time = sum(m.response_time for m in metrics) / total

            result[tier] = {
                "total_calls": total,
                "avg_response_time_ms": round(avg_time * 1000, 2),
                "success_rate": round(success / total, 3),
            }

        return result

    def get_dashboard_metrics(self) -> Dict[str, Any]:
        """
        Retourne toutes les métriques formatées pour le dashboard monitoring.

        Returns:
            Dict avec métriques globales, par API, par tier
        """
        aggregated = self.get_aggregated_metrics()
        tier_metrics = self.get_tier_metrics()

        # Calculer les métriques globales
        total_calls = self._global_stats["total_calls"]
        uptime = time.time() - self._global_stats["start_time"]

        global_success_rate = 1.0
        global_avg_time = 0.0
        if aggregated:
            total_success = sum(a.successful_calls for a in aggregated.values())
            total_time = sum(a.total_response_time for a in aggregated.values())
            total_count = sum(a.total_calls for a in aggregated.values())

            if total_count > 0:
                global_success_rate = total_success / total_count
                global_avg_time = total_time / total_count

        return {
            "timestamp": datetime.now().isoformat(),
            "uptime_seconds": round(uptime, 0),
            "global": {
                "total_calls": total_calls,
                "total_cache_hits": self._global_stats["total_cache_hits"],
                "total_errors": self._global_stats["total_errors"],
                "cache_hit_rate": round(
                    self._global_stats["total_cache_hits"] / max(total_calls, 1), 3
                ),
                "success_rate": round(global_success_rate, 3),
                "avg_response_time_ms": round(global_avg_time * 1000, 2),
            },
            "by_api": {
                name: agg.to_dict() for name, agg in aggregated.items()
            },
            "by_tier": tier_metrics,
            "health": self._calculate_health_status(aggregated),
        }

    def _calculate_health_status(
        self,
        aggregated: Dict[str, APIAggregatedMetrics]
    ) -> Dict[str, str]:
        """
        Calcule le statut de santé de chaque API.

        Returns:
            Dict[api_name, status] où status = "healthy", "degraded", "unhealthy"
        """
        health = {}

        for name, agg in aggregated.items():
            if agg.total_calls == 0:
                health[name] = "unknown"
            elif agg.success_rate >= 0.95 and agg.avg_response_time < 5.0:
                health[name] = "healthy"
            elif agg.success_rate >= 0.8 or agg.avg_response_time < 10.0:
                health[name] = "degraded"
            else:
                health[name] = "unhealthy"

        return health

    def get_recent_errors(self, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Retourne les erreurs récentes.

        Args:
            limit: Nombre max d'erreurs à retourner

        Returns:
            Liste des erreurs avec détails
        """
        with self._lock:
            errors = [
                {
                    "api_name": m.api_name,
                    "timestamp": datetime.fromtimestamp(m.timestamp).isoformat(),
                    "error": m.error,
                    "response_time_ms": round(m.response_time * 1000, 2),
                }
                for m in reversed(self._metrics)
                if not m.success
            ][:limit]

        return errors

    def reset(self):
        """Réinitialise toutes les métriques"""
        with self._lock:
            self._metrics.clear()
            self._aggregated.clear()
            self._aggregated_dirty = True
            self._global_stats = {
                "total_calls": 0,
                "total_cache_hits": 0,
                "total_errors": 0,
                "start_time": time.time(),
            }
        logger.info("Métriques réinitialisées")


# Singleton global
_default_collector: Optional[APIMetricsCollector] = None


def get_metrics_collector() -> APIMetricsCollector:
    """Récupère ou crée l'instance singleton du collecteur"""
    global _default_collector
    if _default_collector is None:
        _default_collector = APIMetricsCollector()
    return _default_collector


def record_api_call(
    api_name: str,
    response_time: float,
    success: bool,
    **kwargs
):
    """Raccourci pour enregistrer un appel API"""
    get_metrics_collector().record_call(
        api_name=api_name,
        response_time=response_time,
        success=success,
        **kwargs
    )
