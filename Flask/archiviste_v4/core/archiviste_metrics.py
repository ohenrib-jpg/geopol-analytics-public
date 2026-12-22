# Flask/archiviste_v4/core/archiviste_metrics.py
"""
Système de métriques Prometheus pour Archiviste v4
Monitoring des performances et de la qualité des sources d'archives
"""

import time
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
import threading
import json

logger = logging.getLogger(__name__)

try:
    from prometheus_client import (
        Counter, Histogram, Gauge, CollectorRegistry, generate_latest
    )
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger.warning("[ARCHIVISTE_METRICS] prometheus_client non installé - fallback compteurs Python")


class ArchivisteMetricsCollector:
    """Collecteur de métriques pour Archiviste v4"""
    
    def __init__(self):
        self._start_time = time.time()
        self._lock = threading.RLock()
        
        # Compteurs internes (toujours actifs)
        self._counters = {
            'requests_total': {},
            'errors_total': {},
            'articles_fetched': {},
            'cache_hits': {},
            'cache_misses': {},
            'relevance_scores': {},
            'source_quality': {}
        }
        
        # Histograms internes
        self._histograms = {
            'response_time_seconds': {},
            'articles_per_request': {},
            'relevance_distribution': {}
        }
        
        # Gauges internes
        self._gauges = {
            'active_sources': 0,
            'cache_size': 0,
            'memory_usage': 0,
            'last_update': time.time()
        }
        
        # Données historiques
        self._historical_data = []
        self._max_history = 1000
        
        if PROMETHEUS_AVAILABLE:
            self._init_prometheus_metrics()
        else:
            self._init_fallback_metrics()
    
    def _init_prometheus_metrics(self):
        """Initialise les métriques Prometheus"""
        self.registry = CollectorRegistry()
        
        # Compteurs Prometheus
        self.requests_total = Counter(
            'archiviste_requests_total',
            'Total number of requests by source and period',
            ['source', 'period', 'theme'],
            registry=self.registry
        )
        
        self.errors_total = Counter(
            'archiviste_errors_total',
            'Total number of errors by source and error type',
            ['source', 'error_type'],
            registry=self.registry
        )
        
        self.articles_fetched = Counter(
            'archiviste_articles_fetched_total',
            'Total number of articles fetched by source',
            ['source', 'period'],
            registry=self.registry
        )
        
        self.cache_hits = Counter(
            'archiviste_cache_hits_total',
            'Total number of cache hits by source',
            ['source'],
            registry=self.registry
        )
        
        self.cache_misses = Counter(
            'archiviste_cache_misses_total',
            'Total number of cache misses by source',
            ['source'],
            registry=self.registry
        )
        
        # Histograms Prometheus
        self.response_time_seconds = Histogram(
            'archiviste_response_time_seconds',
            'Response time in seconds by source',
            ['source'],
            registry=self.registry
        )
        
        self.articles_per_request = Histogram(
            'archiviste_articles_per_request',
            'Number of articles per request by source',
            ['source'],
            registry=self.registry
        )
        
        self.relevance_distribution = Histogram(
            'archiviste_relevance_distribution',
            'Distribution of relevance scores',
            ['source'],
            buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
            registry=self.registry
        )
        
        # Gauges Prometheus
        self.active_sources = Gauge(
            'archiviste_active_sources',
            'Number of active archive sources',
            registry=self.registry
        )
        
        self.cache_size = Gauge(
            'archiviste_cache_size',
            'Current cache size in bytes',
            registry=self.registry
        )
        
        self.memory_usage = Gauge(
            'archiviste_memory_usage_bytes',
            'Memory usage of archiviste components',
            registry=self.registry
        )
        
        self.last_update = Gauge(
            'archiviste_last_update_timestamp',
            'Timestamp of last metrics update',
            registry=self.registry
        )
        
        logger.info("[OK] Métriques Prometheus Archiviste v4 initialisées")
    
    def _init_fallback_metrics(self):
        """Initialise les compteurs fallback"""
        logger.info("[FALLBACK] Compteurs Python Archiviste v4 activés")
    
    def record_request(self, source: str, period: str, theme: str, 
                      success: bool = True, response_time: float = 0.0,
                      articles_count: int = 0, error_type: Optional[str] = None):
        """Enregistre une requête"""
        with self._lock:
            # Compteurs internes
            key = f"{source}_{period}_{theme}"
            if key not in self._counters['requests_total']:
                self._counters['requests_total'][key] = 0
            self._counters['requests_total'][key] += 1
            
            if not success and error_type:
                error_key = f"{source}_{error_type}"
                if error_key not in self._counters['errors_total']:
                    self._counters['errors_total'][error_key] = 0
                self._counters['errors_total'][error_key] += 1
            
            if articles_count > 0:
                articles_key = f"{source}_{period}"
                if articles_key not in self._counters['articles_fetched']:
                    self._counters['articles_fetched'][articles_key] = 0
                self._counters['articles_fetched'][articles_key] += articles_count
            
            # Histograms internes
            if source not in self._histograms['response_time_seconds']:
                self._histograms['response_time_seconds'][source] = []
            self._histograms['response_time_seconds'][source].append(response_time)
            
            if source not in self._histograms['articles_per_request']:
                self._histograms['articles_per_request'][source] = []
            self._histograms['articles_per_request'][source].append(articles_count)
            
            # Mettre à jour les données historiques
            self._update_historical_data(source, period, theme, success, response_time, articles_count)
            
            # Mettre à jour les gauges
            self._gauges['last_update'] = time.time()
            
            # Prometheus metrics
            if PROMETHEUS_AVAILABLE:
                self.requests_total.labels(source=source, period=period, theme=theme).inc()
                if not success and error_type:
                    self.errors_total.labels(source=source, error_type=error_type).inc()
                if articles_count > 0:
                    self.articles_fetched.labels(source=source, period=period).inc(articles_count)
                self.response_time_seconds.labels(source=source).observe(response_time)
                self.articles_per_request.labels(source=source).observe(articles_count)
    
    def record_cache_hit(self, source: str):
        """Enregistre un cache hit"""
        with self._lock:
            if source not in self._counters['cache_hits']:
                self._counters['cache_hits'][source] = 0
            self._counters['cache_hits'][source] += 1
            
            if PROMETHEUS_AVAILABLE:
                self.cache_hits.labels(source=source).inc()
    
    def record_cache_miss(self, source: str):
        """Enregistre un cache miss"""
        with self._lock:
            if source not in self._counters['cache_misses']:
                self._counters['cache_misses'][source] = 0
            self._counters['cache_misses'][source] += 1
            
            if PROMETHEUS_AVAILABLE:
                self.cache_misses.labels(source=source).inc()
    
    def record_relevance_score(self, source: str, score: float):
        """Enregistre un score de pertinence"""
        with self._lock:
            if source not in self._counters['relevance_scores']:
                self._counters['relevance_scores'][source] = []
            self._counters['relevance_scores'][source].append(score)
            
            if PROMETHEUS_AVAILABLE:
                self.relevance_distribution.labels(source=source).observe(score)
    
    def record_source_quality(self, source: str, quality: float):
        """Enregistre la qualité d'une source"""
        with self._lock:
            if source not in self._counters['source_quality']:
                self._counters['source_quality'][source] = []
            self._counters['source_quality'][source].append(quality)
    
    def update_gauges(self, active_sources: int, cache_size: int, memory_usage: int):
        """Met à jour les gauges"""
        with self._lock:
            self._gauges['active_sources'] = active_sources
            self._gauges['cache_size'] = cache_size
            self._gauges['memory_usage'] = memory_usage
            
            if PROMETHEUS_AVAILABLE:
                self.active_sources.set(active_sources)
                self.cache_size.set(cache_size)
                self.memory_usage.set(memory_usage)
                self.last_update.set(time.time())
    
    def _update_historical_data(self, source: str, period: str, theme: str, 
                               success: bool, response_time: float, articles_count: int):
        """Met à jour les données historiques"""
        data_point = {
            'timestamp': time.time(),
            'source': source,
            'period': period,
            'theme': theme,
            'success': success,
            'response_time': response_time,
            'articles_count': articles_count
        }
        
        self._historical_data.append(data_point)
        
        # Limiter la taille de l'historique
        if len(self._historical_data) > self._max_history:
            self._historical_data.pop(0)
    
    def get_prometheus_text(self) -> str:
        """Retourne les métriques au format Prometheus text."""
        if not PROMETHEUS_AVAILABLE:
            return self._fallback_prometheus_text()
        
        try:
            return generate_latest(self.registry).decode("utf-8")
        except Exception as e:
            logger.error(f"[ERROR] Erreur génération métriques Prometheus: {e}")
            return self._fallback_prometheus_text()
    
    def _fallback_prometheus_text(self) -> str:
        """Version fallback du format Prometheus text"""
        lines = [
            "# HELP archiviste_requests_total Total number of requests by source and period",
            "# TYPE archiviste_requests_total counter",
        ]
        
        for key, count in self._counters['requests_total'].items():
            source, period, theme = key.split('_', 2)
            lines.append(f'archiviste_requests_total{{source="{source}", period="{period}", theme="{theme}"}} {count}')
        
        lines.extend([
            "# HELP archiviste_errors_total Total number of errors by source and error type",
            "# TYPE archiviste_errors_total counter",
        ])
        
        for key, count in self._counters['errors_total'].items():
            source, error_type = key.split('_', 1)
            lines.append(f'archiviste_errors_total{{source="{source}", error_type="{error_type}"}} {count}')
        
        lines.extend([
            "# HELP archiviste_cache_hits_total Total number of cache hits by source",
            "# TYPE archiviste_cache_hits_total counter",
        ])
        
        for source, count in self._counters['cache_hits'].items():
            lines.append(f'archiviste_cache_hits_total{{source="{source}"}} {count}')
        
        lines.extend([
            "# HELP archiviste_active_sources Number of active archive sources",
            "# TYPE archiviste_active_sources gauge",
            f"archiviste_active_sources {self._gauges['active_sources']}",
            "# HELP archiviste_cache_size Current cache size in bytes",
            "# TYPE archiviste_cache_size gauge",
            f"archiviste_cache_size {self._gauges['cache_size']}",
            "# HELP archiviste_memory_usage_bytes Memory usage of archiviste components",
            "# TYPE archiviste_memory_usage_bytes gauge",
            f"archiviste_memory_usage_bytes {self._gauges['memory_usage']}",
            "# HELP archiviste_last_update_timestamp Timestamp of last metrics update",
            "# TYPE archiviste_last_update_timestamp gauge",
            f"archiviste_last_update_timestamp {self._gauges['last_update']}",
        ])
        
        return '\n'.join(lines)
    
    def get_json_metrics(self) -> Dict[str, Any]:
        """Retourne un dict JSON lisible avec compteurs internes."""
        with self._lock:
            # Calculer les statistiques
            stats = {}
            
            # Statistiques par source
            for source in set(k.split('_')[0] for k in self._counters['requests_total'].keys()):
                source_requests = sum(v for k, v in self._counters['requests_total'].items() if k.startswith(f"{source}_"))
                source_errors = sum(v for k, v in self._counters['errors_total'].items() if k.startswith(f"{source}_"))
                source_hits = self._counters['cache_hits'].get(source, 0)
                source_misses = self._counters['cache_misses'].get(source, 0)
                
                # Calculer le taux de succès
                total_requests = source_requests + source_errors
                success_rate = (source_requests / total_requests) if total_requests > 0 else 0
                
                # Calculer le taux de cache hit
                total_cache = source_hits + source_misses
                cache_hit_rate = (source_hits / total_cache) if total_cache > 0 else 0
                
                # Calculer le temps de réponse moyen
                response_times = self._histograms['response_time_seconds'].get(source, [])
                avg_response_time = sum(response_times) / len(response_times) if response_times else 0
                
                # Calculer le nombre moyen d'articles
                articles_counts = self._histograms['articles_per_request'].get(source, [])
                avg_articles = sum(articles_counts) / len(articles_counts) if articles_counts else 0
                
                # Calculer la pertinence moyenne
                relevance_scores = self._counters['relevance_scores'].get(source, [])
                avg_relevance = sum(relevance_scores) / len(relevance_scores) if relevance_scores else 0
                
                stats[source] = {
                    'total_requests': source_requests,
                    'total_errors': source_errors,
                    'success_rate': round(success_rate, 3),
                    'cache_hits': source_hits,
                    'cache_misses': source_misses,
                    'cache_hit_rate': round(cache_hit_rate, 3),
                    'avg_response_time': round(avg_response_time, 3),
                    'avg_articles_per_request': round(avg_articles, 1),
                    'avg_relevance_score': round(avg_relevance, 3),
                    'quality_score': round((success_rate * 0.4) + (cache_hit_rate * 0.3) + (avg_relevance * 0.3), 3)
                }
            
            return {
                'uptime_s': round(time.time() - self._start_time, 1),
                'prometheus_available': PROMETHEUS_AVAILABLE,
                'gauges': self._gauges,
                'sources': stats,
                'historical_data_points': len(self._historical_data),
                'timestamp': datetime.now().isoformat()
            }
    
    def get_health_status(self) -> Dict[str, Any]:
        """Retourne le statut de santé des sources"""
        with self._lock:
            health_status = {}
            
            for source in set(k.split('_')[0] for k in self._counters['requests_total'].keys()):
                source_stats = self.get_json_metrics()['sources'].get(source, {})
                
                # Déterminer le statut de santé
                success_rate = source_stats.get('success_rate', 0)
                avg_response_time = source_stats.get('avg_response_time', 0)
                avg_relevance = source_stats.get('avg_relevance_score', 0)
                
                if success_rate >= 0.95 and avg_response_time < 5.0 and avg_relevance >= 0.6:
                    status = 'healthy'
                elif success_rate >= 0.80 and avg_response_time < 10.0 and avg_relevance >= 0.4:
                    status = 'degraded'
                else:
                    status = 'unhealthy'
                
                health_status[source] = {
                    'status': status,
                    'success_rate': success_rate,
                    'response_time': avg_response_time,
                    'relevance': avg_relevance,
                    'quality_score': source_stats.get('quality_score', 0)
                }
            
            return {
                'status': 'healthy' if all(s['status'] == 'healthy' for s in health_status.values()) else 'degraded',
                'sources': health_status,
                'timestamp': datetime.now().isoformat()
            }
    
    def reset(self):
        """Réinitialise tous les compteurs"""
        with self._lock:
            self._counters = {k: {} for k in self._counters.keys()}
            self._histograms = {k: {} for k in self._histograms.keys()}
            self._gauges = {k: 0 for k in self._gauges.keys()}
            self._historical_data = []
            self._start_time = time.time()
            
            logger.info("[OK] Compteurs Archiviste v4 réinitialisés")


# Instance singleton
_archiviste_metrics: Optional[ArchivisteMetricsCollector] = None


def get_archiviste_metrics() -> ArchivisteMetricsCollector:
    """Retourne l'instance singleton du collecteur de métriques Archiviste v4."""
    global _archiviste_metrics
    if _archiviste_metrics is None:
        _archiviste_metrics = ArchivisteMetricsCollector()
    return _archiviste_metrics


# Exports
__all__ = [
    'ArchivisteMetricsCollector', 
    'get_archiviste_metrics',
    'PROMETHEUS_AVAILABLE'
]