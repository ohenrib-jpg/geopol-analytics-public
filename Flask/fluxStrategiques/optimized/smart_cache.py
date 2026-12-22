# -*- coding: utf-8 -*-
"""
SmartCache - Cache intelligent avec TTL différentiels
Phase 2 : Optimisation FluxStrategiques

Fonctionnalités :
- TTL différentiel par type d'API (5min GDELT → 24h World Bank)
- Cache multi-niveau (matériau, indicateur, dashboard)
- Compression gzip pour données volumineuses
- Statistiques et monitoring
- Persistance fichier optionnelle
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import pickle
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Callable

logger = logging.getLogger(__name__)


@dataclass
class CacheEntry:
    """Entrée de cache avec métadonnées"""
    data: Any
    api_name: str
    created_at: float
    ttl: int
    compressed: bool = False
    access_count: int = 0
    last_accessed: float = field(default_factory=time.time)

    @property
    def is_expired(self) -> bool:
        """Vérifie si l'entrée est expirée"""
        return time.time() - self.created_at > self.ttl

    @property
    def age_seconds(self) -> float:
        """Âge de l'entrée en secondes"""
        return time.time() - self.created_at

    @property
    def freshness_label(self) -> str:
        """Label de fraîcheur pour l'UI"""
        age = self.age_seconds
        if age < 60:
            return "Temps réel"
        elif age < 300:
            return f"Il y a {int(age/60)} min"
        elif age < 3600:
            return f"Il y a {int(age/60)} min"
        elif age < 86400:
            return f"Il y a {int(age/3600)} h"
        else:
            return f"Il y a {int(age/86400)} j"


# Configuration TTL par défaut (en secondes)
DEFAULT_TTL_CONFIG = {
    # Tier 1 - Temps réel
    "gdelt": 300,           # 5 minutes
    "yfinance": 900,        # 15 minutes
    "alpha_vantage": 900,   # 15 minutes

    # Tier 2 - Économiques
    "fred": 3600,           # 1 heure
    "akshare": 3600,        # 1 heure

    # Tier 3 - Structurelles
    "world_bank": 86400,    # 24 heures
    "eurostat": 86400,      # 24 heures
    "comtrade": 86400,      # 24 heures

    # Agrégations
    "material": 1800,       # 30 minutes (données composites)
    "dashboard": 1800,      # 30 minutes
    "indicator": 900,       # 15 minutes
    "precomputed": 86400,   # 24 heures (scores pré-calculés)

    # Défaut
    "default": 1800,        # 30 minutes
}


class SmartCache:
    """
    Cache intelligent avec gestion TTL différentielle par type de données.

    Optimisé pour FluxStrategiques :
    - Cache mémoire rapide avec TTL automatique
    - Compression pour données > 10KB
    - Persistance fichier optionnelle
    - Statistiques détaillées pour monitoring

    Usage:
        cache = SmartCache()

        # Stocker avec TTL automatique basé sur l'API
        cache.set("lithium_gdelt", gdelt_data, api_name="gdelt")

        # Récupérer
        data = cache.get("lithium_gdelt", api_name="gdelt")

        # Avec fraîcheur
        data, freshness = cache.get_with_freshness("lithium_gdelt", "gdelt")
    """

    def __init__(
        self,
        ttl_config: Optional[Dict[str, int]] = None,
        max_size: int = 1000,
        compression_threshold: int = 10240,  # 10KB
        persist_path: Optional[str] = None
    ):
        self._cache: Dict[str, CacheEntry] = {}
        self._lock = threading.RLock()
        self.ttl_config = ttl_config or DEFAULT_TTL_CONFIG.copy()
        self.max_size = max_size
        self.compression_threshold = compression_threshold
        self.persist_path = persist_path

        # Statistiques
        self._stats = {
            "hits": 0,
            "misses": 0,
            "sets": 0,
            "evictions": 0,
            "compressions": 0,
            "expirations": 0,
        }

        # Charger depuis le disque si configuré
        if persist_path:
            self._load_from_disk()

        logger.info(f"SmartCache initialisé (max_size={max_size}, "
                   f"compression_threshold={compression_threshold})")

    def get_ttl(self, api_name: str) -> int:
        """Récupère le TTL pour un type d'API"""
        return self.ttl_config.get(api_name.lower(), self.ttl_config.get("default", 1800))

    def _make_key(self, key: str, api_name: str) -> str:
        """Crée une clé unique combinant la clé et le type d'API"""
        return f"{api_name}:{key}"

    def get(self, key: str, api_name: str = "default") -> Optional[Any]:
        """
        Récupère une valeur du cache.

        Args:
            key: Clé de cache
            api_name: Type d'API pour TTL

        Returns:
            Données ou None si absent/expiré
        """
        cache_key = self._make_key(key, api_name)

        with self._lock:
            entry = self._cache.get(cache_key)

            if entry is None:
                self._stats["misses"] += 1
                return None

            if entry.is_expired:
                self._stats["expirations"] += 1
                self._stats["misses"] += 1
                del self._cache[cache_key]
                logger.debug(f"Cache expiré: {cache_key}")
                return None

            # Mettre à jour les stats d'accès
            entry.access_count += 1
            entry.last_accessed = time.time()
            self._stats["hits"] += 1

            # Décompresser si nécessaire
            data = entry.data
            if entry.compressed:
                data = self._decompress(data)

            logger.debug(f"Cache hit: {cache_key} (âge: {entry.age_seconds:.0f}s)")
            return data

    def get_with_freshness(
        self,
        key: str,
        api_name: str = "default"
    ) -> tuple[Optional[Any], Optional[Dict]]:
        """
        Récupère une valeur avec ses informations de fraîcheur.

        Returns:
            (data, freshness_info) ou (None, None) si absent
        """
        cache_key = self._make_key(key, api_name)

        with self._lock:
            entry = self._cache.get(cache_key)

            if entry is None or entry.is_expired:
                return None, None

            entry.access_count += 1
            entry.last_accessed = time.time()
            self._stats["hits"] += 1

            data = entry.data
            if entry.compressed:
                data = self._decompress(data)

            freshness = {
                "age_seconds": entry.age_seconds,
                "label": entry.freshness_label,
                "ttl": entry.ttl,
                "remaining_seconds": max(0, entry.ttl - entry.age_seconds),
                "api_source": entry.api_name,
                "created_at": entry.created_at,
            }

            return data, freshness

    def set(
        self,
        key: str,
        data: Any,
        api_name: str = "default",
        ttl: Optional[int] = None
    ) -> bool:
        """
        Stocke une valeur dans le cache.

        Args:
            key: Clé de cache
            data: Données à stocker
            api_name: Type d'API pour TTL automatique
            ttl: TTL personnalisé (optionnel)

        Returns:
            True si stocké avec succès
        """
        if data is None:
            return False

        cache_key = self._make_key(key, api_name)
        effective_ttl = ttl or self.get_ttl(api_name)

        # Compresser si volumineux
        compressed = False
        stored_data = data
        try:
            serialized = json.dumps(data)
            if len(serialized) > self.compression_threshold:
                stored_data = self._compress(data)
                compressed = True
                self._stats["compressions"] += 1
        except (TypeError, ValueError):
            # Données non sérialisables JSON, stocker tel quel
            pass

        entry = CacheEntry(
            data=stored_data,
            api_name=api_name,
            created_at=time.time(),
            ttl=effective_ttl,
            compressed=compressed
        )

        with self._lock:
            # Éviction si nécessaire
            if len(self._cache) >= self.max_size:
                self._evict_lru()

            self._cache[cache_key] = entry
            self._stats["sets"] += 1

        logger.debug(f"Cache set: {cache_key} (TTL={effective_ttl}s, "
                    f"compressed={compressed})")
        return True

    def delete(self, key: str, api_name: str = "default") -> bool:
        """Supprime une entrée du cache"""
        cache_key = self._make_key(key, api_name)

        with self._lock:
            if cache_key in self._cache:
                del self._cache[cache_key]
                return True
            return False

    def clear(self, api_name: Optional[str] = None):
        """
        Vide le cache.

        Args:
            api_name: Si spécifié, ne vide que les entrées de ce type
        """
        with self._lock:
            if api_name:
                keys_to_delete = [
                    k for k, v in self._cache.items()
                    if v.api_name == api_name
                ]
                for k in keys_to_delete:
                    del self._cache[k]
                logger.info(f"Cache vidé pour {api_name} ({len(keys_to_delete)} entrées)")
            else:
                count = len(self._cache)
                self._cache.clear()
                logger.info(f"Cache entièrement vidé ({count} entrées)")

    def cleanup_expired(self) -> int:
        """
        Nettoie les entrées expirées.

        Returns:
            Nombre d'entrées supprimées
        """
        with self._lock:
            expired_keys = [
                k for k, v in self._cache.items()
                if v.is_expired
            ]
            for k in expired_keys:
                del self._cache[k]

            self._stats["expirations"] += len(expired_keys)

        if expired_keys:
            logger.debug(f"Nettoyage: {len(expired_keys)} entrées expirées supprimées")

        return len(expired_keys)

    def _evict_lru(self):
        """Éviction LRU (Least Recently Used)"""
        if not self._cache:
            return

        # Trouver l'entrée la moins récemment utilisée
        lru_key = min(
            self._cache.keys(),
            key=lambda k: self._cache[k].last_accessed
        )
        del self._cache[lru_key]
        self._stats["evictions"] += 1
        logger.debug(f"Éviction LRU: {lru_key}")

    def _compress(self, data: Any) -> bytes:
        """Compresse les données avec gzip"""
        serialized = json.dumps(data).encode('utf-8')
        return gzip.compress(serialized)

    def _decompress(self, data: bytes) -> Any:
        """Décompresse les données gzip"""
        decompressed = gzip.decompress(data)
        return json.loads(decompressed.decode('utf-8'))

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques du cache"""
        with self._lock:
            total_requests = self._stats["hits"] + self._stats["misses"]
            hit_rate = (
                self._stats["hits"] / total_requests
                if total_requests > 0 else 0
            )

            # Stats par API
            api_stats = {}
            for key, entry in self._cache.items():
                api = entry.api_name
                if api not in api_stats:
                    api_stats[api] = {"count": 0, "total_age": 0}
                api_stats[api]["count"] += 1
                api_stats[api]["total_age"] += entry.age_seconds

            for api in api_stats:
                count = api_stats[api]["count"]
                api_stats[api]["avg_age"] = (
                    api_stats[api]["total_age"] / count if count > 0 else 0
                )
                del api_stats[api]["total_age"]

            return {
                "size": len(self._cache),
                "max_size": self.max_size,
                "hit_rate": round(hit_rate, 3),
                "stats": self._stats.copy(),
                "by_api": api_stats,
            }

    def get_freshness_report(self) -> Dict[str, Any]:
        """
        Génère un rapport de fraîcheur pour l'UI.

        Returns:
            Dict avec infos de fraîcheur par type de données
        """
        report = {}

        with self._lock:
            for key, entry in self._cache.items():
                api = entry.api_name
                if api not in report:
                    report[api] = {
                        "oldest_seconds": 0,
                        "newest_seconds": float('inf'),
                        "count": 0,
                        "ttl": self.get_ttl(api),
                    }

                age = entry.age_seconds
                report[api]["count"] += 1
                report[api]["oldest_seconds"] = max(
                    report[api]["oldest_seconds"], age
                )
                report[api]["newest_seconds"] = min(
                    report[api]["newest_seconds"], age
                )

        # Ajouter labels
        for api in report:
            oldest = report[api]["oldest_seconds"]
            report[api]["oldest_label"] = self._format_age(oldest)
            if report[api]["newest_seconds"] == float('inf'):
                report[api]["newest_seconds"] = 0
            report[api]["newest_label"] = self._format_age(
                report[api]["newest_seconds"]
            )

        return report

    def _format_age(self, seconds: float) -> str:
        """Formate un âge en label lisible"""
        if seconds < 60:
            return "Temps réel"
        elif seconds < 3600:
            return f"{int(seconds/60)} min"
        elif seconds < 86400:
            return f"{int(seconds/3600)} h"
        else:
            return f"{int(seconds/86400)} j"

    def _load_from_disk(self):
        """Charge le cache depuis le disque"""
        if not self.persist_path:
            return

        cache_file = Path(self.persist_path) / "smart_cache.pkl"
        if cache_file.exists():
            try:
                with open(cache_file, 'rb') as f:
                    loaded = pickle.load(f)
                    # Filtrer les entrées expirées
                    self._cache = {
                        k: v for k, v in loaded.items()
                        if not v.is_expired
                    }
                logger.info(f"Cache chargé: {len(self._cache)} entrées")
            except Exception as e:
                logger.warning(f"Erreur chargement cache: {e}")

    def save_to_disk(self):
        """Sauvegarde le cache sur le disque"""
        if not self.persist_path:
            return

        cache_file = Path(self.persist_path) / "smart_cache.pkl"
        try:
            os.makedirs(self.persist_path, exist_ok=True)
            with self._lock:
                with open(cache_file, 'wb') as f:
                    pickle.dump(self._cache, f)
            logger.info(f"Cache sauvegardé: {len(self._cache)} entrées")
        except Exception as e:
            logger.error(f"Erreur sauvegarde cache: {e}")


# Singleton global
_default_cache: Optional[SmartCache] = None


def get_smart_cache(persist_path: Optional[str] = None) -> SmartCache:
    """Récupère ou crée l'instance singleton du cache"""
    global _default_cache
    if _default_cache is None:
        _default_cache = SmartCache(persist_path=persist_path)
    return _default_cache


def cached(api_name: str = "default", ttl: Optional[int] = None):
    """
    Décorateur pour mettre en cache le résultat d'une fonction.

    Usage:
        @cached(api_name="gdelt", ttl=300)
        def get_gdelt_news(material_code):
            return gdelt_connector.search(material_code)
    """
    def decorator(func: Callable):
        def wrapper(*args, **kwargs):
            cache = get_smart_cache()

            # Créer une clé unique basée sur la fonction et ses arguments
            key_parts = [func.__name__] + [str(a) for a in args]
            key_parts += [f"{k}={v}" for k, v in sorted(kwargs.items())]
            cache_key = hashlib.md5(":".join(key_parts).encode()).hexdigest()

            # Vérifier le cache
            cached_result = cache.get(cache_key, api_name)
            if cached_result is not None:
                return cached_result

            # Appeler la fonction
            result = func(*args, **kwargs)

            # Mettre en cache
            cache.set(cache_key, result, api_name, ttl)

            return result
        return wrapper
    return decorator
