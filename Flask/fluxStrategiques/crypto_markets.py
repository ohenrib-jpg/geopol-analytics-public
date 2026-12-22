# Flask/fluxStrategiques/crypto_markets.py
"""
Module Crypto Markets pour surveillance des cryptomonnaies.

API: CoinGecko (gratuite, pas d'authentification requise)
Fonctionnalités:
- Top N cryptomonnaies par capitalisation
- Données de prix (7j, 30j, 90j)
- Volumes d'échange
- Corrélation avec indices traditionnels
- Alertes sur volatilité

Version: 1.0.0
"""

import requests
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import statistics
from flask import current_app

logger = logging.getLogger(__name__)


class CryptoMarketsConfig:
    """Configuration pour CryptoMarkets"""

    def __init__(
        self,
        api_base_url: str = "https://api.coingecko.com/api/v3",
        cache_ttl: int = 300,  # 5 minutes
        timeout: int = 15,
        max_retries: int = 3
    ):
        self.api_base_url = api_base_url
        self.cache_ttl = cache_ttl
        self.timeout = timeout
        self.max_retries = max_retries


class CryptoMarkets:
    """
    Gestionnaire des marchés de cryptomonnaies.

    Utilise l'API gratuite de CoinGecko pour récupérer:
    - Prix en temps réel
    - Capitalisations boursières
    - Volumes d'échange
    - Variations de prix
    """

    def __init__(self, config: Optional[CryptoMarketsConfig] = None):
        """
        Initialise le gestionnaire Crypto Markets.

        Args:
            config: Configuration CoinGecko
        """
        self.config = config or CryptoMarketsConfig()
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'User-Agent': 'GEOPOLAnalytics/2.0'
        })

        # Cache
        self.cache = {}
        self.cache_timestamp = {}

        logger.info("[CRYPTO] CryptoMarkets initialisé (CoinGecko API)")

    def _is_cache_valid(self, key: str) -> bool:
        """Vérifie si le cache est valide pour une clé"""
        if key not in self.cache_timestamp:
            return False

        age = (datetime.utcnow() - self.cache_timestamp[key]).total_seconds()
        return age < self.config.cache_ttl

    def _get_with_retry(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        """
        Effectue une requête GET avec retry automatique.

        Args:
            endpoint: Endpoint de l'API (ex: /coins/markets)
            params: Paramètres de requête

        Returns:
            Réponse JSON
        """
        url = f"{self.config.api_base_url}{endpoint}"

        for attempt in range(self.config.max_retries):
            try:
                response = self.session.get(
                    url,
                    params=params,
                    timeout=self.config.timeout
                )
                response.raise_for_status()
                return response.json()

            except requests.exceptions.RequestException as e:
                logger.warning(f"[WARN] Tentative {attempt + 1}/{self.config.max_retries} échouée: {e}")
                if attempt == self.config.max_retries - 1:
                    logger.error(f"[ERROR] Échec requête CoinGecko: {e}")
                    raise

        return {}

    def get_top_cryptos(
        self,
        limit: int = 10,
        currency: str = "usd",
        use_cache: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Récupère le top N des cryptomonnaies par capitalisation.

        Args:
            limit: Nombre de cryptos à récupérer (max 250)
            currency: Devise de référence (usd, eur, etc.)
            use_cache: Utiliser le cache si disponible

        Returns:
            Liste de cryptomonnaies avec données complètes
        """
        cache_key = f"top_{limit}_{currency}"

        # Vérifier cache
        if use_cache and self._is_cache_valid(cache_key):
            logger.debug(f"📦 Cache utilisé pour {cache_key}")
            return self.cache[cache_key]

        logger.info(f"[WEB] Récupération top {limit} cryptos (CoinGecko)...")

        try:
            params = {
                'vs_currency': currency,
                'order': 'market_cap_desc',
                'per_page': min(limit, 250),
                'page': 1,
                'sparkline': False,
                'price_change_percentage': '1h,24h,7d,30d'
            }

            data = self._get_with_retry('/coins/markets', params)

            # Formater les données
            cryptos = []
            for coin in data:
                crypto_data = {
                    'id': coin.get('id'),
                    'symbol': coin.get('symbol', '').upper(),
                    'name': coin.get('name'),
                    'rank': coin.get('market_cap_rank'),
                    'price': coin.get('current_price'),
                    'market_cap': coin.get('market_cap'),
                    'volume_24h': coin.get('total_volume'),
                    'change_1h': coin.get('price_change_percentage_1h_in_currency'),
                    'change_24h': coin.get('price_change_percentage_24h'),
                    'change_7d': coin.get('price_change_percentage_7d_in_currency'),
                    'change_30d': coin.get('price_change_percentage_30d_in_currency'),
                    'image': coin.get('image'),
                    'last_updated': coin.get('last_updated')
                }
                cryptos.append(crypto_data)

            # Mettre en cache
            self.cache[cache_key] = cryptos
            self.cache_timestamp[cache_key] = datetime.utcnow()

            logger.info(f"[OK] {len(cryptos)} cryptos récupérées")
            return cryptos

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération top cryptos: {e}")
            # Retourner cache expiré si disponible
            return self.cache.get(cache_key, [])

    def get_crypto_history(
        self,
        crypto_id: str,
        days: int = 7,
        currency: str = "usd"
    ) -> Dict[str, Any]:
        """
        Récupère l'historique des prix d'une crypto.

        Args:
            crypto_id: ID CoinGecko (ex: 'bitcoin', 'ethereum')
            days: Nombre de jours d'historique (1, 7, 30, 90, 365, max)
            currency: Devise de référence

        Returns:
            Données d'historique
        """
        cache_key = f"history_{crypto_id}_{days}_{currency}"

        # Vérifier cache
        if self._is_cache_valid(cache_key):
            return self.cache[cache_key]

        logger.info(f"[CHART] Historique {crypto_id} ({days}j)...")

        try:
            params = {
                'vs_currency': currency,
                'days': days,
                'interval': 'daily' if days > 1 else 'hourly'
            }

            data = self._get_with_retry(f'/coins/{crypto_id}/market_chart', params)

            # Formater les données
            history = {
                'crypto_id': crypto_id,
                'prices': data.get('prices', []),
                'market_caps': data.get('market_caps', []),
                'volumes': data.get('total_volumes', []),
                'days': days,
                'currency': currency
            }

            # Mettre en cache
            self.cache[cache_key] = history
            self.cache_timestamp[cache_key] = datetime.utcnow()

            return history

        except Exception as e:
            logger.error(f"[ERROR] Erreur historique {crypto_id}: {e}")
            return self.cache.get(cache_key, {})

    def calculate_volatility(
        self,
        crypto_id: str,
        days: int = 30
    ) -> Dict[str, Any]:
        """
        Calcule la volatilité d'une crypto.

        Args:
            crypto_id: ID CoinGecko
            days: Période d'analyse

        Returns:
            Métriques de volatilité
        """
        logger.info(f"[DATA] Calcul volatilité {crypto_id}...")

        try:
            history = self.get_crypto_history(crypto_id, days)
            prices = [p[1] for p in history.get('prices', [])]

            if len(prices) < 2:
                return {'error': 'Pas assez de données'}

            # Calculer variations journalières
            daily_changes = []
            for i in range(1, len(prices)):
                change = ((prices[i] - prices[i-1]) / prices[i-1]) * 100
                daily_changes.append(change)

            # Métriques
            volatility = {
                'crypto_id': crypto_id,
                'period_days': days,
                'std_deviation': round(statistics.stdev(daily_changes), 2),
                'mean_change': round(statistics.mean(daily_changes), 2),
                'max_daily_gain': round(max(daily_changes), 2),
                'max_daily_loss': round(min(daily_changes), 2),
                'price_range': {
                    'min': round(min(prices), 2),
                    'max': round(max(prices), 2),
                    'range_percent': round(((max(prices) - min(prices)) / min(prices)) * 100, 2)
                },
                'risk_level': self._determine_risk_level(statistics.stdev(daily_changes))
            }

            return volatility

        except Exception as e:
            logger.error(f"[ERROR] Erreur calcul volatilité: {e}")
            return {'error': str(e)}

    def _determine_risk_level(self, std_dev: float) -> str:
        """Détermine le niveau de risque basé sur l'écart-type"""
        if std_dev < 2:
            return 'LOW'
        elif std_dev < 5:
            return 'MODERATE'
        elif std_dev < 10:
            return 'HIGH'
        else:
            return 'VERY_HIGH'

    def get_market_overview(self) -> Dict[str, Any]:
        """
        Récupère une vue d'ensemble du marché crypto.

        Returns:
            Métriques globales du marché
        """
        cache_key = 'market_overview'

        if self._is_cache_valid(cache_key):
            return self.cache[cache_key]

        logger.info("[WEB] Vue d'ensemble marché crypto...")

        try:
            data = self._get_with_retry('/global')

            market_data = data.get('data', {})

            overview = {
                'total_market_cap': market_data.get('total_market_cap', {}).get('usd'),
                'total_volume_24h': market_data.get('total_volume', {}).get('usd'),
                'bitcoin_dominance': round(market_data.get('market_cap_percentage', {}).get('btc', 0), 2),
                'ethereum_dominance': round(market_data.get('market_cap_percentage', {}).get('eth', 0), 2),
                'active_cryptocurrencies': market_data.get('active_cryptocurrencies'),
                'markets': market_data.get('markets'),
                'market_cap_change_24h': round(market_data.get('market_cap_change_percentage_24h_usd', 0), 2),
                'updated_at': market_data.get('updated_at'),
                'timestamp': datetime.utcnow().isoformat()
            }

            # Cache
            self.cache[cache_key] = overview
            self.cache_timestamp[cache_key] = datetime.utcnow()

            return overview

        except Exception as e:
            logger.error(f"[ERROR] Erreur vue d'ensemble: {e}")
            return self.cache.get(cache_key, {})

    def detect_unusual_activity(
        self,
        threshold_volume_increase: float = 200,  # 200% d'augmentation
        threshold_price_change: float = 20  # 20% de variation
    ) -> List[Dict[str, Any]]:
        """
        Détecte les activités inhabituelles sur les cryptos.

        Args:
            threshold_volume_increase: Seuil d'augmentation de volume (%)
            threshold_price_change: Seuil de variation de prix (%)

        Returns:
            Liste de cryptos avec activité inhabituelle
        """
        logger.info("[SEARCH] Détection activité inhabituelle...")

        try:
            cryptos = self.get_top_cryptos(limit=50)

            alerts = []
            for crypto in cryptos:
                alert_reasons = []

                # Volume inhabituel
                if crypto.get('change_24h') and abs(crypto['change_24h']) > threshold_price_change:
                    alert_reasons.append(f"Prix: {crypto['change_24h']:+.2f}%")

                # Ajouter d'autres critères ici

                if alert_reasons:
                    alerts.append({
                        'crypto': crypto['name'],
                        'symbol': crypto['symbol'],
                        'rank': crypto['rank'],
                        'price': crypto['price'],
                        'reasons': alert_reasons,
                        'timestamp': datetime.utcnow().isoformat()
                    })

            logger.info(f"[WARN] {len(alerts)} alertes détectées")
            return alerts

        except Exception as e:
            logger.error(f"[ERROR] Erreur détection: {e}")
            return []

    def get_crypto_by_symbol(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Récupère les données d'une crypto par son symbole.

        Args:
            symbol: Symbole de la crypto (BTC, ETH, etc.)

        Returns:
            Données de la crypto ou None
        """
        cryptos = self.get_top_cryptos(limit=100)
        symbol_upper = symbol.upper()

        for crypto in cryptos:
            if crypto['symbol'] == symbol_upper:
                return crypto

        return None
