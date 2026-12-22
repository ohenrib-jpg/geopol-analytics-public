# -*- coding: utf-8 -*-
"""
PrioritizedAPICaller - Appels API stratifiés par priorité
Phase 2 : Optimisation FluxStrategiques

Architecture à 3 niveaux :
- Tier 1 : APIs temps réel (GDELT, yFinance, Alpha Vantage) - timeout 5s
- Tier 2 : APIs économiques (FRED, AKShare) - timeout 10s
- Tier 3 : APIs structurelles (World Bank, Eurostat, COMTRADE) - timeout 15s

Principe : Retour progressif des données au frontend
"""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from functools import wraps

logger = logging.getLogger(__name__)


class APITier(Enum):
    """Niveaux de priorité des APIs"""
    TIER1_REALTIME = 1    # < 2s - Données temps réel
    TIER2_ECONOMIC = 2    # < 5s - Données économiques
    TIER3_STRUCTURAL = 3  # < 15s - Données structurelles


@dataclass
class APIConfig:
    """Configuration d'une API"""
    name: str
    tier: APITier
    timeout: float
    ttl: int  # Cache TTL en secondes

    # Statistiques runtime
    avg_response_time: float = 0.0
    success_rate: float = 1.0
    call_count: int = 0
    error_count: int = 0


@dataclass
class APIResult:
    """Résultat d'un appel API"""
    api_name: str
    tier: APITier
    success: bool
    data: Any = None
    error: Optional[str] = None
    response_time: float = 0.0
    from_cache: bool = False
    timestamp: float = field(default_factory=time.time)


# Configuration des APIs par défaut
DEFAULT_API_CONFIGS: Dict[str, APIConfig] = {
    # Tier 1 - Temps réel (< 2s)
    "gdelt": APIConfig("gdelt", APITier.TIER1_REALTIME, timeout=5.0, ttl=300),
    "yfinance": APIConfig("yfinance", APITier.TIER1_REALTIME, timeout=5.0, ttl=900),
    "alpha_vantage": APIConfig("alpha_vantage", APITier.TIER1_REALTIME, timeout=5.0, ttl=900),

    # Tier 2 - Économiques (< 5s)
    "fred": APIConfig("fred", APITier.TIER2_ECONOMIC, timeout=10.0, ttl=3600),
    "akshare": APIConfig("akshare", APITier.TIER2_ECONOMIC, timeout=10.0, ttl=3600),

    # Tier 3 - Structurelles (< 30s pour COMTRADE qui peut être lent)
    "world_bank": APIConfig("world_bank", APITier.TIER3_STRUCTURAL, timeout=15.0, ttl=86400),
    "eurostat": APIConfig("eurostat", APITier.TIER3_STRUCTURAL, timeout=15.0, ttl=86400),
    "comtrade": APIConfig("comtrade", APITier.TIER3_STRUCTURAL, timeout=30.0, ttl=86400),
}

# Timeouts par tier
TIER_TIMEOUTS = {
    APITier.TIER1_REALTIME: 5.0,
    APITier.TIER2_ECONOMIC: 10.0,
    APITier.TIER3_STRUCTURAL: 15.0,
}


class PrioritizedAPICaller:
    """
    Gestionnaire d'appels API avec stratification par priorité.

    Permet un chargement progressif du dashboard :
    1. Tier 1 retourne immédiatement (données temps réel)
    2. Tier 2 complète après quelques secondes (données économiques)
    3. Tier 3 finalise avec données structurelles

    Usage:
        caller = PrioritizedAPICaller()

        # Appel simple
        result = caller.call_api("gdelt", gdelt_connector.search, args=("lithium",))

        # Appels par tier avec callback
        caller.call_tier(APITier.TIER1_REALTIME, api_calls, on_complete=update_frontend)
    """

    def __init__(
        self,
        api_configs: Optional[Dict[str, APIConfig]] = None,
        max_workers: int = 8,
        smart_cache: Optional[Any] = None
    ):
        self.api_configs = api_configs or DEFAULT_API_CONFIGS.copy()
        self.max_workers = max_workers
        self.smart_cache = smart_cache

        # Statistiques globales
        self._stats = {
            "total_calls": 0,
            "tier1_avg_time": 0.0,
            "tier2_avg_time": 0.0,
            "tier3_avg_time": 0.0,
            "cache_hits": 0,
            "errors": 0,
        }

        # Pool de threads
        self._executor = ThreadPoolExecutor(max_workers=max_workers)

        logger.info(f"PrioritizedAPICaller initialisé (max_workers={max_workers})")

    def get_api_config(self, api_name: str) -> Optional[APIConfig]:
        """Récupère la configuration d'une API"""
        return self.api_configs.get(api_name.lower())

    def get_timeout(self, api_name: str) -> float:
        """Récupère le timeout pour une API"""
        config = self.get_api_config(api_name)
        return config.timeout if config else 10.0

    def get_tier(self, api_name: str) -> APITier:
        """Récupère le tier d'une API"""
        config = self.get_api_config(api_name)
        return config.tier if config else APITier.TIER2_ECONOMIC

    def call_api(
        self,
        api_name: str,
        func: Callable,
        args: tuple = (),
        kwargs: Optional[dict] = None,
        use_cache: bool = True,
        cache_key: Optional[str] = None
    ) -> APIResult:
        """
        Appelle une API avec gestion du timeout et du cache.

        Args:
            api_name: Nom de l'API (gdelt, yfinance, etc.)
            func: Fonction à appeler
            args: Arguments positionnels
            kwargs: Arguments nommés
            use_cache: Utiliser le cache si disponible
            cache_key: Clé de cache personnalisée

        Returns:
            APIResult avec les données ou l'erreur
        """
        kwargs = kwargs or {}
        config = self.get_api_config(api_name)
        tier = config.tier if config else APITier.TIER2_ECONOMIC
        timeout = config.timeout if config else 10.0

        # Vérifier le cache
        if use_cache and self.smart_cache and cache_key:
            cached = self.smart_cache.get(cache_key, api_name)
            if cached is not None:
                self._stats["cache_hits"] += 1
                logger.debug(f"Cache hit pour {api_name}:{cache_key}")
                return APIResult(
                    api_name=api_name,
                    tier=tier,
                    success=True,
                    data=cached,
                    from_cache=True
                )

        # Appeler l'API
        start_time = time.time()
        self._stats["total_calls"] += 1

        try:
            future = self._executor.submit(func, *args, **kwargs)
            data = future.result(timeout=timeout)
            response_time = time.time() - start_time

            # Mettre à jour les stats
            self._update_api_stats(api_name, response_time, success=True)

            # Mettre en cache
            if use_cache and self.smart_cache and cache_key:
                self.smart_cache.set(cache_key, data, api_name)

            logger.debug(f"API {api_name} OK en {response_time:.2f}s")

            return APIResult(
                api_name=api_name,
                tier=tier,
                success=True,
                data=data,
                response_time=response_time
            )

        except TimeoutError:
            response_time = time.time() - start_time
            self._update_api_stats(api_name, response_time, success=False)
            self._stats["errors"] += 1

            logger.warning(f"Timeout API {api_name} après {timeout}s")

            return APIResult(
                api_name=api_name,
                tier=tier,
                success=False,
                error=f"Timeout après {timeout}s",
                response_time=response_time
            )

        except Exception as e:
            response_time = time.time() - start_time
            self._update_api_stats(api_name, response_time, success=False)
            self._stats["errors"] += 1

            logger.error(f"Erreur API {api_name}: {e}")

            return APIResult(
                api_name=api_name,
                tier=tier,
                success=False,
                error=str(e),
                response_time=response_time
            )

    def call_tier(
        self,
        tier: APITier,
        api_calls: List[Tuple[str, Callable, tuple, dict]],
        on_complete: Optional[Callable[[List[APIResult]], None]] = None
    ) -> List[APIResult]:
        """
        Appelle toutes les APIs d'un tier en parallèle.

        Args:
            tier: Niveau de priorité (TIER1, TIER2, TIER3)
            api_calls: Liste de (api_name, func, args, kwargs)
            on_complete: Callback appelé quand le tier est terminé

        Returns:
            Liste des résultats
        """
        tier_timeout = TIER_TIMEOUTS.get(tier, 10.0)
        results = []

        logger.info(f"Début appels Tier {tier.value} ({len(api_calls)} APIs, timeout={tier_timeout}s)")
        start_time = time.time()

        # Soumettre tous les appels en parallèle
        futures = {}
        for api_name, func, args, kwargs in api_calls:
            future = self._executor.submit(
                self._call_with_tier_timeout,
                api_name, func, args, kwargs, tier
            )
            futures[future] = api_name

        # Collecter les résultats
        for future in as_completed(futures, timeout=tier_timeout + 2):
            api_name = futures[future]
            try:
                result = future.result(timeout=1)
                results.append(result)
            except Exception as e:
                logger.error(f"Erreur tier {tier.value} pour {api_name}: {e}")
                results.append(APIResult(
                    api_name=api_name,
                    tier=tier,
                    success=False,
                    error=str(e)
                ))

        elapsed = time.time() - start_time
        success_count = sum(1 for r in results if r.success)

        logger.info(f"Tier {tier.value} terminé en {elapsed:.2f}s "
                   f"({success_count}/{len(results)} succès)")

        # Callback
        if on_complete:
            on_complete(results)

        return results

    def call_all_tiers_progressive(
        self,
        tier1_calls: List[Tuple[str, Callable, tuple, dict]],
        tier2_calls: List[Tuple[str, Callable, tuple, dict]],
        tier3_calls: List[Tuple[str, Callable, tuple, dict]],
        on_tier_complete: Optional[Callable[[APITier, List[APIResult]], None]] = None
    ) -> Dict[APITier, List[APIResult]]:
        """
        Appelle les 3 tiers séquentiellement avec callback progressif.

        Permet au frontend de recevoir des données partielles :
        - Tier 1 : ~2s -> Premières données affichées
        - Tier 2 : ~5s -> Données économiques ajoutées
        - Tier 3 : ~15s -> Données structurelles complétées

        Args:
            tier1_calls, tier2_calls, tier3_calls: Appels par tier
            on_tier_complete: Callback(tier, results) appelé après chaque tier

        Returns:
            Dict avec résultats par tier
        """
        all_results = {}
        total_start = time.time()

        # Tier 1 - Temps réel (priorité maximale)
        if tier1_calls:
            results = self.call_tier(APITier.TIER1_REALTIME, tier1_calls)
            all_results[APITier.TIER1_REALTIME] = results
            if on_tier_complete:
                on_tier_complete(APITier.TIER1_REALTIME, results)

        # Tier 2 - Économiques
        if tier2_calls:
            results = self.call_tier(APITier.TIER2_ECONOMIC, tier2_calls)
            all_results[APITier.TIER2_ECONOMIC] = results
            if on_tier_complete:
                on_tier_complete(APITier.TIER2_ECONOMIC, results)

        # Tier 3 - Structurelles
        if tier3_calls:
            results = self.call_tier(APITier.TIER3_STRUCTURAL, tier3_calls)
            all_results[APITier.TIER3_STRUCTURAL] = results
            if on_tier_complete:
                on_tier_complete(APITier.TIER3_STRUCTURAL, results)

        total_time = time.time() - total_start
        logger.info(f"Tous les tiers terminés en {total_time:.2f}s")

        return all_results

    def _call_with_tier_timeout(
        self,
        api_name: str,
        func: Callable,
        args: tuple,
        kwargs: dict,
        tier: APITier
    ) -> APIResult:
        """Appelle une API avec le timeout du tier"""
        config = self.get_api_config(api_name)
        timeout = config.timeout if config else TIER_TIMEOUTS.get(tier, 10.0)

        start_time = time.time()

        try:
            data = func(*args, **kwargs)
            response_time = time.time() - start_time

            self._update_api_stats(api_name, response_time, success=True)

            return APIResult(
                api_name=api_name,
                tier=tier,
                success=True,
                data=data,
                response_time=response_time
            )

        except Exception as e:
            response_time = time.time() - start_time
            self._update_api_stats(api_name, response_time, success=False)

            return APIResult(
                api_name=api_name,
                tier=tier,
                success=False,
                error=str(e),
                response_time=response_time
            )

    def _update_api_stats(self, api_name: str, response_time: float, success: bool):
        """Met à jour les statistiques d'une API"""
        config = self.api_configs.get(api_name.lower())
        if not config:
            return

        config.call_count += 1
        if not success:
            config.error_count += 1

        # Moyenne mobile exponentielle pour le temps de réponse
        alpha = 0.2
        config.avg_response_time = (
            alpha * response_time + (1 - alpha) * config.avg_response_time
        )

        # Taux de succès
        config.success_rate = 1 - (config.error_count / config.call_count)

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques globales et par API"""
        api_stats = {}
        for name, config in self.api_configs.items():
            api_stats[name] = {
                "tier": config.tier.value,
                "timeout": config.timeout,
                "ttl": config.ttl,
                "avg_response_time": round(config.avg_response_time, 3),
                "success_rate": round(config.success_rate, 3),
                "call_count": config.call_count,
                "error_count": config.error_count,
            }

        return {
            "global": self._stats.copy(),
            "apis": api_stats
        }

    def shutdown(self):
        """Arrête proprement l'executor"""
        self._executor.shutdown(wait=False)
        logger.info("PrioritizedAPICaller arrêté")


# Singleton global pour usage simple
_default_caller: Optional[PrioritizedAPICaller] = None


def get_prioritized_caller() -> PrioritizedAPICaller:
    """Récupère ou crée l'instance singleton du caller"""
    global _default_caller
    if _default_caller is None:
        _default_caller = PrioritizedAPICaller()
    return _default_caller


def with_api_priority(api_name: str, use_cache: bool = True):
    """
    Décorateur pour ajouter la gestion de priorité à une fonction.

    Usage:
        @with_api_priority("gdelt")
        def get_gdelt_news(query):
            return gdelt_connector.search(query)
    """
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            caller = get_prioritized_caller()
            cache_key = f"{api_name}:{args}:{kwargs}" if use_cache else None
            result = caller.call_api(
                api_name=api_name,
                func=func,
                args=args,
                kwargs=kwargs,
                use_cache=use_cache,
                cache_key=cache_key
            )
            if result.success:
                return result.data
            else:
                raise Exception(result.error)
        return wrapper
    return decorator
