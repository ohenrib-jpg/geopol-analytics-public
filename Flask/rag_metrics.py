"""
Collecteur de metriques Prometheus pour le pipeline RAG.

Pattern identique a satellite/monitoring/metrics_collector.py :
- Registry Prometheus separe
- Fallback gracieux si prometheus_client absent
- Export Prometheus text + JSON
"""

import time
import threading
import logging
from typing import Dict, Any, List, Optional
from collections import defaultdict

try:
    from prometheus_client import Counter, Histogram, Gauge, CollectorRegistry, generate_latest
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logging.warning("[RAG_METRICS] prometheus_client non installe - fallback compteurs Python")

logger = logging.getLogger(__name__)


class RagMetricsCollector:
    """Collecteur de metriques pour le pipeline RAG v2."""

    def __init__(self):
        self._lock = threading.Lock()
        self._start_time = time.time()

        # Compteurs internes (toujours actifs, meme sans prometheus_client)
        self._counters = {
            'queries': defaultdict(int),          # (domain, method) -> count
            'router_activations': defaultdict(int),  # domain -> count
            'llm_requests': defaultdict(int),     # (provider, status) -> count
        }
        self._latencies = {
            'search': [],      # list of (method, latency)
            'llm': [],         # list of (provider, latency)
        }
        self._index_gauges = {}  # domain -> {size, freshness_hours}
        self._total_results = 0

        if not PROMETHEUS_AVAILABLE:
            logger.info("[RAG_METRICS] Mode fallback (compteurs Python)")
            return

        # Registry Prometheus separee
        self.registry = CollectorRegistry()

        # Compteurs
        self.prom_queries_total = Counter(
            'rag_queries_total',
            'Nombre total de recherches RAG',
            ['domain', 'method'],
            registry=self.registry
        )

        self.prom_router_activations = Counter(
            'rag_router_activations_total',
            'Activations du router par domaine',
            ['domain'],
            registry=self.registry
        )

        self.prom_llm_requests = Counter(
            'llm_requests_total',
            'Appels LLM (local/remote x success/error)',
            ['provider', 'status'],
            registry=self.registry
        )

        # Histogrammes
        self.prom_retrieval_latency = Histogram(
            'rag_retrieval_latency_seconds',
            'Latence des recherches RAG',
            ['method'],
            buckets=(0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0),
            registry=self.registry
        )

        self.prom_llm_latency = Histogram(
            'llm_latency_seconds',
            'Latence des appels LLM',
            ['provider'],
            buckets=(0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0),
            registry=self.registry
        )

        # Gauges
        self.prom_index_size = Gauge(
            'rag_index_size_docs',
            'Nombre de vecteurs par index',
            ['domain'],
            registry=self.registry
        )

        self.prom_index_freshness = Gauge(
            'rag_index_freshness_hours',
            'Fraicheur de chaque index en heures',
            ['domain'],
            registry=self.registry
        )

        logger.info("[RAG_METRICS] Collecteur Prometheus initialise")

    def record_search(
        self,
        domains: List[str],
        method: str,
        latency: float,
        results_count: int
    ):
        """Enregistre une recherche RAG."""
        try:
            with self._lock:
                for domain in domains:
                    self._counters['queries'][(domain, method)] += 1
                self._latencies['search'].append((method, latency))
                self._total_results += results_count

            if PROMETHEUS_AVAILABLE:
                for domain in domains:
                    self.prom_queries_total.labels(domain=domain, method=method).inc()
                self.prom_retrieval_latency.labels(method=method).observe(latency)

        except Exception as e:
            logger.error(f"[RAG_METRICS] Erreur record_search: {e}")

    def record_router_activation(self, domains: List[str]):
        """Enregistre une activation du router semantique."""
        try:
            with self._lock:
                for domain in domains:
                    self._counters['router_activations'][domain] += 1

            if PROMETHEUS_AVAILABLE:
                for domain in domains:
                    self.prom_router_activations.labels(domain=domain).inc()

        except Exception as e:
            logger.error(f"[RAG_METRICS] Erreur record_router: {e}")

    def record_llm_call(self, provider: str, status: str, latency: float):
        """Enregistre un appel LLM (provider: local/remote, status: success/error)."""
        try:
            with self._lock:
                self._counters['llm_requests'][(provider, status)] += 1
                self._latencies['llm'].append((provider, latency))

            if PROMETHEUS_AVAILABLE:
                self.prom_llm_requests.labels(provider=provider, status=status).inc()
                self.prom_llm_latency.labels(provider=provider).observe(latency)

        except Exception as e:
            logger.error(f"[RAG_METRICS] Erreur record_llm_call: {e}")

    def update_index_gauges(self, health_data: Dict[str, Any]):
        """Met a jour taille/fraicheur depuis rag_indexer.get_health()."""
        try:
            indexes = health_data.get('indexes', {})
            with self._lock:
                for domain, info in indexes.items():
                    self._index_gauges[domain] = {
                        'size': info.get('size', 0),
                        'freshness_hours': info.get('freshness_hours'),
                    }

            if PROMETHEUS_AVAILABLE:
                for domain, info in indexes.items():
                    size = info.get('size', 0)
                    freshness = info.get('freshness_hours')
                    self.prom_index_size.labels(domain=domain).set(size)
                    if freshness is not None:
                        self.prom_index_freshness.labels(domain=domain).set(freshness)

        except Exception as e:
            logger.error(f"[RAG_METRICS] Erreur update_index_gauges: {e}")

    def get_prometheus_metrics(self) -> bytes:
        """Retourne les metriques au format Prometheus text."""
        if not PROMETHEUS_AVAILABLE:
            return b"# prometheus_client not installed\n"

        try:
            return generate_latest(self.registry)
        except Exception as e:
            logger.error(f"[RAG_METRICS] Erreur generation Prometheus: {e}")
            return b"# Error generating metrics\n"

    def get_json_metrics(self) -> Dict[str, Any]:
        """Retourne un dict JSON lisible avec compteurs internes."""
        with self._lock:
            # Compteurs queries par domaine
            queries_by_domain = defaultdict(int)
            queries_by_method = defaultdict(int)
            for (domain, method), count in self._counters['queries'].items():
                queries_by_domain[domain] += count
                queries_by_method[method] += count

            total_queries = sum(queries_by_method.values())

            # Latences moyennes search
            search_latencies = self._latencies['search']
            avg_search_latency = 0.0
            if search_latencies:
                avg_search_latency = sum(l for _, l in search_latencies) / len(search_latencies)

            # Latences moyennes LLM par provider
            llm_stats = {}
            llm_by_provider = defaultdict(list)
            for provider, latency in self._latencies['llm']:
                llm_by_provider[provider].append(latency)
            for provider, lats in llm_by_provider.items():
                llm_stats[provider] = {
                    'count': len(lats),
                    'avg_latency_s': round(sum(lats) / len(lats), 4),
                    'max_latency_s': round(max(lats), 4),
                }

            # LLM requests par (provider, status)
            llm_requests = {}
            for (provider, status), count in self._counters['llm_requests'].items():
                if provider not in llm_requests:
                    llm_requests[provider] = {}
                llm_requests[provider][status] = count

            return {
                'uptime_s': round(time.time() - self._start_time, 1),
                'prometheus_available': PROMETHEUS_AVAILABLE,
                'queries': {
                    'total': total_queries,
                    'by_domain': dict(queries_by_domain),
                    'by_method': dict(queries_by_method),
                    'avg_latency_s': round(avg_search_latency, 4),
                    'total_results_returned': self._total_results,
                },
                'router': {
                    'activations_by_domain': dict(self._counters['router_activations']),
                },
                'llm': {
                    'requests': llm_requests,
                    'latency': llm_stats,
                },
                'indexes': dict(self._index_gauges),
            }


# ── Singleton ─────────────────────────────────────────────────────────────────

_rag_metrics: Optional[RagMetricsCollector] = None


def get_rag_metrics() -> RagMetricsCollector:
    """Retourne l'instance singleton du collecteur de metriques RAG."""
    global _rag_metrics
    if _rag_metrics is None:
        _rag_metrics = RagMetricsCollector()
    return _rag_metrics
