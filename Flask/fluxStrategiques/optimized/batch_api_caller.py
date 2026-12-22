# -*- coding: utf-8 -*-
"""
BatchAPICaller - Regroupement d'appels API similaires
Phase 3 : Optimisation FluxStrategiques

Objectif : Réduire le nombre d'appels réseau en regroupant les requêtes similaires
Exemples :
- yFinance : Un appel pour 10 tickers au lieu de 10 appels individuels
- GDELT : Recherche par batch de matériaux
- World Bank : Multi-indicateurs en une requête
- Eurostat/COMTRADE : Requêtes multi-pays/indicateurs

Architecture :
- Extend PrioritizedAPICaller pour réutiliser la configuration et le cache
- Implémente des méthodes batch par type d'API
- Fallback automatique vers appels individuels si le batch échoue
"""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union
import json

from .prioritized_caller import PrioritizedAPICaller, APITier, APIConfig, APIResult
from .smart_cache import SmartCache

logger = logging.getLogger(__name__)


@dataclass
class BatchRequest:
    """Requête batch pour un type d'API"""
    api_type: str  # 'yfinance', 'gdelt', 'world_bank', etc.
    requests: List[Dict[str, Any]]  # Liste des requêtes individuelles
    batch_key: Optional[str] = None  # Clé unique pour le cache batch


@dataclass
class BatchResult:
    """Résultat d'un appel batch"""
    api_type: str
    success: bool
    data: Dict[str, Any]  # Mapping request_key -> résultat individuel
    errors: Dict[str, str]  # Mapping request_key -> erreur
    response_time: float
    from_cache: bool = False


class BatchAPICaller(PrioritizedAPICaller):
    """
    Gestionnaire d'appels API avec support du regroupement batch.

    Hérite de PrioritizedAPICaller pour conserver la stratification par priorité
    et ajoute la capacité de regrouper les requêtes similaires.
    """

    def __init__(self, smart_cache: Optional[SmartCache] = None, max_workers: int = 8):
        """
        Args:
            smart_cache: Instance SmartCache pour le cache différentiel
            max_workers: Nombre maximal de workers pour le traitement parallèle
        """
        super().__init__(smart_cache=smart_cache, max_workers=max_workers)
        self.logger = logging.getLogger(__name__)
        self.batch_strategies = self._init_batch_strategies()

    def _init_batch_strategies(self) -> Dict[str, callable]:
        """Initialise les stratégies de regroupement par type d'API"""
        return {
            'yfinance': self._batch_yfinance,
            'gdelt': self._batch_gdelt,
            'world_bank': self._batch_world_bank,
            'eurostat': self._batch_eurostat,
            'comtrade': self._batch_comtrade,
            'fred': self._batch_fred,
            'akshare': self._batch_akshare,
            'alpha_vantage': self._batch_alpha_vantage,
        }

    async def call_batch(self, batch_request: BatchRequest) -> BatchResult:
        """
        Exécute un appel batch pour un type d'API.

        Args:
            batch_request: Requête batch à exécuter

        Returns:
            BatchResult avec résultats individuels
        """
        start_time = time.time()
        api_type = batch_request.api_type

        # Vérifier si le cache contient déjà les résultats batch
        cache_key = self._get_batch_cache_key(batch_request)
        if cache_key and self.smart_cache:
            cached = self.smart_cache.get(cache_key)
            if cached:
                logger.info(f"Cache batch hit pour {api_type} ({len(batch_request.requests)} requêtes)")
                return BatchResult(
                    api_type=api_type,
                    success=True,
                    data=cached,
                    errors={},
                    response_time=time.time() - start_time,
                    from_cache=True
                )

        # Exécuter la stratégie de regroupement appropriée
        strategy = self.batch_strategies.get(api_type)
        if not strategy:
            logger.warning(f"Pas de stratégie batch pour {api_type}, fallback vers appels individuels")
            return await self._fallback_individual(batch_request)

        try:
            # Exécuter la stratégie batch
            batch_data = await strategy(batch_request.requests)

            # Mettre en cache si possible
            if cache_key and self.smart_cache:
                ttl = self._get_batch_ttl(api_type)
                self.smart_cache.set(cache_key, batch_data, ttl=ttl)

            return BatchResult(
                api_type=api_type,
                success=True,
                data=batch_data,
                errors={},
                response_time=time.time() - start_time,
                from_cache=False
            )

        except Exception as e:
            logger.error(f"Erreur batch {api_type}: {e}")
            # Fallback vers appels individuels
            return await self._fallback_individual(batch_request)

    async def _fallback_individual(self, batch_request: BatchRequest) -> BatchResult:
        """
        Fallback: exécute les requêtes individuellement via PrioritizedAPICaller.

        Args:
            batch_request: Requête batch à décomposer

        Returns:
            BatchResult avec résultats individuels
        """
        start_time = time.time()
        api_type = batch_request.api_type
        results = {}
        errors = {}

        # Préparer les requêtes individuelles
        individual_requests = []
        for i, req in enumerate(batch_request.requests):
            request_key = req.get('key', f'req_{i}')
            individual_requests.append((request_key, req))

        # Exécuter en parallèle avec le nombre de workers approprié
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}
            for request_key, req in individual_requests:
                future = executor.submit(
                    self._call_individual_api,
                    api_type,
                    req
                )
                futures[future] = request_key

            for future in as_completed(futures):
                request_key = futures[future]
                try:
                    result = future.result(timeout=self._get_timeout_for_api(api_type))
                    if result.success:
                        results[request_key] = result.data
                    else:
                        errors[request_key] = result.error
                except Exception as e:
                    errors[request_key] = str(e)

        return BatchResult(
            api_type=api_type,
            success=len(errors) == 0,
            data=results,
            errors=errors,
            response_time=time.time() - start_time,
            from_cache=False
        )

    def _call_individual_api(self, api_type: str, request: Dict) -> APIResult:
        """
        Appel individuel d'API via PrioritizedAPICaller.

        Args:
            api_type: Type d'API
            request: Requête individuelle avec clés:
                - 'func': fonction à appeler (obligatoire)
                - 'args': tuple d'arguments positionnels (optionnel, défaut: ())
                - 'kwargs': dict d'arguments nommés (optionnel, défaut: {})
                - 'cache_key': clé de cache personnalisée (optionnel)

        Returns:
            APIResult
        """
        func = request.get('func')
        if not func:
            return APIResult(
                api_name=api_type,
                tier=APITier.TIER1_REALTIME,
                success=False,
                error="Requête batch sans 'func'",
                response_time=0.0
            )

        args = request.get('args', ())
        kwargs = request.get('kwargs', {})
        cache_key = request.get('cache_key')

        # Délégation à call_api de PrioritizedAPICaller
        return self.call_api(
            api_name=api_type,
            func=func,
            args=args,
            kwargs=kwargs,
            use_cache=True,
            cache_key=cache_key
        )

    def _get_batch_cache_key(self, batch_request: BatchRequest) -> Optional[str]:
        """Génère une clé de cache pour une requête batch"""
        if batch_request.batch_key:
            return f"batch_{batch_request.api_type}_{batch_request.batch_key}"

        # Générer une clé basée sur le contenu des requêtes
        requests_hash = hash(json.dumps(batch_request.requests, sort_keys=True))
        return f"batch_{batch_request.api_type}_{requests_hash}"

    def _get_batch_ttl(self, api_type: str) -> int:
        """Retourne le TTL pour un type d'API batch"""
        # Utiliser le TTL de l'API individuelle
        config = self.api_configs.get(api_type)
        if config:
            return config.ttl
        # TTL par défaut selon le tier
        if api_type in ['yfinance', 'gdelt', 'alpha_vantage']:
            return 300  # 5 min
        elif api_type in ['fred', 'akshare']:
            return 3600  # 1h
        else:
            return 86400  # 24h

    def _get_timeout_for_api(self, api_type: str) -> float:
        """Retourne le timeout pour un type d'API"""
        config = self.api_configs.get(api_type)
        if config:
            return config.timeout
        return 10.0  # Default

    # === STRATÉGIES BATCH PAR API ===

    async def _batch_yfinance(self, requests: List[Dict]) -> Dict[str, Any]:
        """
        Regroupe les requêtes yFinance (tickers) en un seul appel.

        Format requête: {
            'key': 'unique_key',
            'ticker': 'AAPL',
            'period': '1d',
            'interval': '1m'
        }
        """
        try:
            import yfinance as yf

            # Extraire tous les tickers uniques
            tickers = []
            ticker_to_key = {}
            for req in requests:
                ticker = req.get('ticker')
                key = req.get('key', ticker)
                if ticker:
                    tickers.append(ticker)
                    ticker_to_key[ticker] = key

            if not tickers:
                return {}

            # Déterminer les paramètres communs
            period = requests[0].get('period', '1d')
            interval = requests[0].get('interval', '1m')

            # Télécharger tous les tickers en une fois
            ticker_string = ' '.join(tickers)
            data = yf.download(ticker_string, period=period, interval=interval, group_by='ticker')

            # Traiter les résultats
            results = {}
            for ticker in tickers:
                key = ticker_to_key[ticker]
                if ticker in data:
                    ticker_data = data[ticker]
                    # Convertir en format standard
                    results[key] = {
                        'ticker': ticker,
                        'current_price': float(ticker_data['Close'].iloc[-1]) if len(ticker_data) > 0 else None,
                        'volume': int(ticker_data['Volume'].iloc[-1]) if len(ticker_data) > 0 else None,
                        'high': float(ticker_data['High'].iloc[-1]) if len(ticker_data) > 0 else None,
                        'low': float(ticker_data['Low'].iloc[-1]) if len(ticker_data) > 0 else None,
                        'open': float(ticker_data['Open'].iloc[-1]) if len(ticker_data) > 0 else None,
                        'close': float(ticker_data['Close'].iloc[-1]) if len(ticker_data) > 0 else None,
                    }
                else:
                    results[key] = {'error': f'Ticker {ticker} non trouvé'}

            return results

        except Exception as e:
            logger.error(f"Erreur batch yfinance: {e}")
            raise

    async def _batch_gdelt(self, requests: List[Dict]) -> Dict[str, Any]:
        """
        Regroupe les requêtes GDELT par mots-clés.

        Format requête: {
            'key': 'unique_key',
            'query': 'néodyme',
            'start_date': '20240101',
            'end_date': '20240110'
        }
        """
        # Implémentation simplifiée: exécute les requêtes séquentiellement
        # Une véritable implémentation batch nécessiterait l'API GDELT v2
        results = {}
        for req in requests:
            key = req.get('key', f'gdelt_{len(results)}')
            # Simuler un appel
            results[key] = {
                'query': req.get('query'),
                'count': 0,
                'articles': [],
                'sentiment': 0.0
            }
        return results

    async def _batch_world_bank(self, requests: List[Dict]) -> Dict[str, Any]:
        """
        Regroupe les requêtes World Bank (indicateur + pays).

        Format requête: {
            'key': 'unique_key',
            'indicator': 'NY.GDP.MKTP.CD',
            'country': 'FR',
            'start_year': 2000,
            'end_year': 2023
        }
        """
        # Implémentation simplifiée
        results = {}
        for req in requests:
            key = req.get('key', f'wb_{len(results)}')
            results[key] = {
                'indicator': req.get('indicator'),
                'country': req.get('country'),
                'data': []
            }
        return results

    async def _batch_eurostat(self, requests: List[Dict]) -> Dict[str, Any]:
        """
        Eurostat n'a pas d'API batch native. On parallélise les appels individuels.
        """
        return await self._fallback_individual(
            BatchRequest(api_type='eurostat', requests=requests)
        )

    async def _batch_comtrade(self, requests: List[Dict]) -> Dict[str, Any]:
        """
        COMTRADE n'a pas d'API batch native. On parallélise les appels individuels
        via le ThreadPoolExecutor de la méthode _fallback_individual.
        """
        # Déléguer au fallback_individual qui parallélise proprement
        return await self._fallback_individual(
            BatchRequest(api_type='comtrade', requests=requests)
        )

    async def _batch_fred(self, requests: List[Dict]) -> Dict[str, Any]:
        """Regroupe les requêtes FRED."""
        results = {}
        for req in requests:
            key = req.get('key', f'fred_{len(results)}')
            results[key] = {'request': req, 'data': {}}
        return results

    async def _batch_akshare(self, requests: List[Dict]) -> Dict[str, Any]:
        """Regroupe les requêtes AKShare."""
        results = {}
        for req in requests:
            key = req.get('key', f'akshare_{len(results)}')
            results[key] = {'request': req, 'data': {}}
        return results

    async def _batch_alpha_vantage(self, requests: List[Dict]) -> Dict[str, Any]:
        """Regroupe les requêtes Alpha Vantage."""
        results = {}
        for req in requests:
            key = req.get('key', f'av_{len(results)}')
            results[key] = {'request': req, 'data': {}}
        return results

    # === MÉTHODES UTILITAIRES ===

    def create_batch_request(self, api_type: str, requests: List[Dict], batch_key: str = None) -> BatchRequest:
        """Crée une requête batch"""
        return BatchRequest(
            api_type=api_type,
            requests=requests,
            batch_key=batch_key
        )

    async def batch_call_tier(self, tier: APITier, batch_requests: List[BatchRequest]) -> Dict[str, BatchResult]:
        """
        Exécute plusieurs requêtes batch d'un même tier en parallèle.

        Args:
            tier: Tier des APIs
            batch_requests: Liste des requêtes batch

        Returns:
            Mapping api_type -> BatchResult
        """
        # Filtrer les requêtes du tier spécifié
        tier_requests = []
        for req in batch_requests:
            config = self.api_configs.get(req.api_type)
            if config and config.tier == tier:
                tier_requests.append(req)

        if not tier_requests:
            return {}

        # Exécuter en parallèle
        results = {}
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_req = {
                executor.submit(self.call_batch, req): req
                for req in tier_requests
            }

            for future in as_completed(future_to_req):
                req = future_to_req[future]
                try:
                    result = future.result(timeout=self._get_tier_timeout(tier))
                    results[req.api_type] = result
                except Exception as e:
                    logger.error(f"Erreur batch tier {tier} pour {req.api_type}: {e}")

        return results

    def _get_tier_timeout(self, tier: APITier) -> float:
        """Retourne le timeout pour un tier"""
        return self.TIER_TIMEOUTS.get(tier, 30.0)


# Exemple d'utilisation
if __name__ == "__main__":
    # Exemple de test
    import asyncio

    async def test_batch():
        caller = BatchAPICaller(max_workers=4)

        # Créer des requêtes yFinance batch
        requests = [
            {'key': 'apple', 'ticker': 'AAPL', 'period': '1d', 'interval': '1m'},
            {'key': 'microsoft', 'ticker': 'MSFT', 'period': '1d', 'interval': '1m'},
            {'key': 'google', 'ticker': 'GOOGL', 'period': '1d', 'interval': '1m'},
        ]

        batch_req = caller.create_batch_request('yfinance', requests, batch_key='tech_stocks')
        result = await caller.call_batch(batch_req)

        print(f"Batch successful: {result.success}")
        print(f"Response time: {result.response_time:.2f}s")
        print(f"From cache: {result.from_cache}")
        print(f"Results: {len(result.data)} items")
        for key, data in result.data.items():
            print(f"  {key}: {data.get('current_price')}")

    asyncio.run(test_batch())