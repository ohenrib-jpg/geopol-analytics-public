# -*- coding: utf-8 -*-
"""
Métriques Prometheus pour le module Flux Stratégiques.

Pattern répliqué depuis Flask/rag_metrics.py :
- Registry Prometheus séparée
- Fallback gracieux si prometheus_client absent
- Export Prometheus text + JSON
"""

import time
import threading
import logging
from typing import Any, Dict, Optional
from collections import defaultdict

try:
    from prometheus_client import (
        Counter, Histogram, Gauge, CollectorRegistry, generate_latest,
    )
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logging.warning(
        "[FLUX_METRICS] prometheus_client non installé — fallback compteurs Python"
    )

logger = logging.getLogger(__name__)


class FluxMetricsCollector:
    """Collecteur de métriques pour le module Flux Stratégiques."""

    def __init__(self):
        self._lock = threading.Lock()
        self._start_time = time.time()

        # Compteurs internes (toujours actifs)
        self._counters: Dict[str, Dict] = {
            "api_calls": defaultdict(int),       # (source, material, status) -> count
            "alerts": defaultdict(int),           # (material, severity) -> count
        }
        self._latencies: list = []               # list of (source, material, latency)
        self._risk_scores: Dict[str, Dict] = {}  # material -> {indicator: score}
        self._freshness: Dict[str, float] = {}   # (material, source) -> timestamp

        if not PROMETHEUS_AVAILABLE:
            logger.info("[FLUX_METRICS] Mode fallback (compteurs Python)")
            return

        # Registry Prometheus séparée
        self.registry = CollectorRegistry()

        self.prom_api_calls = Counter(
            "flux_api_calls_total",
            "Appels API par source/matériau/status",
            ["source", "material", "status"],
            registry=self.registry,
        )
        self.prom_risk_score = Gauge(
            "flux_risk_score",
            "Score de risque par matériau/indicateur",
            ["material", "region", "indicator"],
            registry=self.registry,
        )
        self.prom_latency = Histogram(
            "flux_data_latency_seconds",
            "Latence collecte données par source",
            ["source", "material"],
            buckets=[0.1, 0.5, 1, 2, 5, 10, 30],
            registry=self.registry,
        )
        self.prom_alerts = Counter(
            "flux_alerts_total",
            "Alertes par matériau/sévérité",
            ["material", "severity"],
            registry=self.registry,
        )
        self.prom_freshness = Gauge(
            "flux_data_freshness_hours",
            "Ancienneté des données par matériau/source",
            ["material", "source"],
            registry=self.registry,
        )

        logger.info("[FLUX_METRICS] Métriques Prometheus initialisées")

    # ------------------------------------------------------------------
    # Enregistrement
    # ------------------------------------------------------------------

    def record_api_call(
        self, source: str, material: str, status: str = "success", latency: float = 0
    ):
        with self._lock:
            key = (source, material, status)
            self._counters["api_calls"][key] += 1
            if latency > 0:
                self._latencies.append((source, material, latency))
            if PROMETHEUS_AVAILABLE:
                self.prom_api_calls.labels(
                    source=source, material=material, status=status
                ).inc()
                if latency > 0:
                    self.prom_latency.labels(
                        source=source, material=material
                    ).observe(latency)

    def record_risk_score(
        self, material: str, region: str, indicator: str, score: float
    ):
        with self._lock:
            self._risk_scores.setdefault(material, {})[indicator] = score
            if PROMETHEUS_AVAILABLE:
                self.prom_risk_score.labels(
                    material=material, region=region, indicator=indicator
                ).set(score)

    def record_alert(self, material: str, severity: str):
        with self._lock:
            self._counters["alerts"][(material, severity)] += 1
            if PROMETHEUS_AVAILABLE:
                self.prom_alerts.labels(
                    material=material, severity=severity
                ).inc()

    def record_freshness(self, material: str, source: str, hours: float):
        with self._lock:
            self._freshness[(material, source)] = hours
            if PROMETHEUS_AVAILABLE:
                self.prom_freshness.labels(
                    material=material, source=source
                ).set(hours)

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def get_prometheus_text(self) -> str:
        if PROMETHEUS_AVAILABLE:
            return generate_latest(self.registry).decode("utf-8")
        return self._fallback_prometheus_text()

    def get_json(self) -> Dict[str, Any]:
        with self._lock:
            uptime = time.time() - self._start_time
            return {
                "uptime_seconds": round(uptime, 1),
                "api_calls": {
                    f"{s}:{m}:{st}": c
                    for (s, m, st), c in self._counters["api_calls"].items()
                },
                "alerts": {
                    f"{m}:{sev}": c
                    for (m, sev), c in self._counters["alerts"].items()
                },
                "risk_scores": dict(self._risk_scores),
                "freshness": {
                    f"{m}:{s}": h for (m, s), h in self._freshness.items()
                },
                "latency_samples": len(self._latencies),
                "prometheus_available": PROMETHEUS_AVAILABLE,
            }

    def _fallback_prometheus_text(self) -> str:
        lines = [
            "# HELP flux_api_calls_total Appels API",
            "# TYPE flux_api_calls_total counter",
        ]
        with self._lock:
            for (s, m, st), c in self._counters["api_calls"].items():
                lines.append(
                    f'flux_api_calls_total{{source="{s}",material="{m}",status="{st}"}} {c}'
                )
            lines.append("# HELP flux_risk_score Score de risque")
            lines.append("# TYPE flux_risk_score gauge")
            for mat, indicators in self._risk_scores.items():
                for ind, score in indicators.items():
                    lines.append(
                        f'flux_risk_score{{material="{mat}",indicator="{ind}"}} {score}'
                    )
        return "\n".join(lines) + "\n"


# Singleton
_collector: Optional[FluxMetricsCollector] = None


def get_flux_metrics_collector() -> FluxMetricsCollector:
    global _collector
    if _collector is None:
        _collector = FluxMetricsCollector()
    return _collector
