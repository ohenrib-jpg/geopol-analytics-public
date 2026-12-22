"""
CoinGecko Connector pour données cryptomonnaies
Sources: CoinGecko API (https://www.coingecko.com/en/api)
API Demo (gratuite) : https://www.coingecko.com/en/api/pricing
Note: Depuis mi-2024, une clé demo gratuite est requise pour les endpoints
      de données. Obtenir via https://www.coingecko.com/en/api/pricing
      Configurer COINGECKO_API_KEY dans .env
"""

import logging
import os
import requests
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class CoinGeckoConnector(ConnectorBase):
    """
    Connecteur pour CoinGecko API
    Récupère les données de marché des cryptomonnaies.
    Supporte les plans Demo (gratuit), Pro et Enterprise.
    """

    CONNECTOR_NAME = 'coingecko'
    BASE_URL = "https://api.coingecko.com/api/v3"
    REQUIRED_CONFIG = []  # Clé API optionnelle (recommandée)
    TIMEOUT_DEFAULT = 10

    # Rate limiting - sera géré par RateLimiter centralisé
    REQUESTS_PER_MINUTE = 30  # Conservative pour plan demo gratuit

    # Mapping des IDs CoinGecko vers nos IDs internes
    COIN_MAPPING = {
        'bitcoin': {'id': 'bitcoin', 'symbol': 'btc', 'name': 'Bitcoin'},
        'ethereum': {'id': 'ethereum', 'symbol': 'eth', 'name': 'Ethereum'},
        'solana': {'id': 'solana', 'symbol': 'sol', 'name': 'Solana'},
        'cardano': {'id': 'cardano', 'symbol': 'ada', 'name': 'Cardano'},
        'ripple': {'id': 'ripple', 'symbol': 'xrp', 'name': 'Ripple'},
        'polkadot': {'id': 'polkadot', 'symbol': 'dot', 'name': 'Polkadot'},
        'binancecoin': {'id': 'binancecoin', 'symbol': 'bnb', 'name': 'Binance Coin'},
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """Initialise le connecteur CoinGecko"""
        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        # Récupérer la clé API depuis config ou variable d'environnement
        self.api_key = (
            self.config.get('api_key')
            or os.environ.get('COINGECKO_API_KEY', '')
        )

        self.session = requests.Session()
        headers = {
            'User-Agent': 'Geopol-Analytics/2.0',
            'Accept': 'application/json'
        }
        # Ajouter la clé API demo si disponible (header x-cg-demo-api-key)
        if self.api_key:
            headers['x-cg-demo-api-key'] = self.api_key
            self.logger.info("[COINGECKO] Clé API demo configurée")
        else:
            self.logger.warning(
                "[COINGECKO] Aucune clé API configurée. "
                "Définir COINGECKO_API_KEY dans .env pour éviter les erreurs 429. "
                "Clé gratuite sur https://www.coingecko.com/en/api/pricing"
            )

        self.session.headers.update(headers)

        # Configurer le rate limiter pour CoinGecko
        if self.rate_limiter:
            self.rate_limiter.set_limit(self.CONNECTOR_NAME, self.REQUESTS_PER_MINUTE)

        self.logger.info("[COINGECKO] Connecteur initialisé")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API CoinGecko"""
        try:
            self._apply_rate_limit()
            self.logger.info("[COINGECKO] Test connexion...")

            # Tester avec un appel simple au ping (ne requiert pas de clé API)
            response = self.session.get(
                f"{self.BASE_URL}/ping",
                timeout=self.TIMEOUT_DEFAULT
            )

            if response.status_code == 200:
                self.logger.info("[COINGECKO] Connexion OK")
                return True
            else:
                self.logger.error(f"[COINGECKO] Connexion échouée: Status {response.status_code}")
                return False

        except requests.Timeout:
            self.logger.error("[COINGECKO] Test connexion timeout")
            return False
        except requests.ConnectionError as e:
            self.logger.error(f"[COINGECKO] Test connexion - erreur réseau: {e}")
            return False
        except Exception as e:
            self.logger.error(f"[COINGECKO] Test connexion échoué: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        try:
            is_healthy = self.test_connection()
            return {
                'success': is_healthy,
                'status': 'healthy' if is_healthy else 'unhealthy',
                'service': 'CoinGecko',
                'base_url': self.BASE_URL,
                'rate_limit': self.REQUESTS_PER_MINUTE,
                'api_key_configured': bool(self.api_key),
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            self.logger.error(f"[COINGECKO] health_check échoué: {e}")
            return {
                'success': False,
                'status': 'unhealthy',
                'service': 'CoinGecko',
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    def get_coin_data(self, coin_id: str, currency: str = 'usd') -> Dict[str, Any]:
        """
        Récupère les données d'une cryptomonnaie spécifique

        Args:
            coin_id: ID CoinGecko (ex: 'bitcoin')
            currency: Devise (usd, eur, etc.)

        Returns:
            Données de la cryptomonnaie
        """
        cache_key = f"coingecko_coin_{coin_id}_{currency}"

        # Vérifier le cache centralisé
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINGECKO] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/coins/{coin_id}', {'currency': currency})

            url = f"{self.BASE_URL}/coins/{coin_id}"
            params = {
                'localization': 'false',
                'tickers': 'false',
                'market_data': 'true',
                'community_data': 'false',
                'developer_data': 'false',
                'sparkline': 'false'
            }

            response = self.session.get(url, params=params, timeout=self.TIMEOUT_DEFAULT)

            if response.status_code == 200:
                data = response.json()
                market_data = data.get('market_data', {})

                current_price = market_data.get('current_price', {}).get(currency, 0)
                price_change_24h = market_data.get('price_change_24h', 0)
                price_change_percentage_24h = market_data.get('price_change_percentage_24h', 0)
                market_cap = market_data.get('market_cap', {}).get(currency, 0)
                total_volume = market_data.get('total_volume', {}).get(currency, 0)
                high_24h = market_data.get('high_24h', {}).get(currency, 0)
                low_24h = market_data.get('low_24h', {}).get(currency, 0)

                result = {
                    'success': True,
                    'id': coin_id,
                    'symbol': data.get('symbol', '').upper(),
                    'name': data.get('name', ''),
                    'current_price': current_price,
                    'price_change_24h': price_change_24h,
                    'price_change_percentage_24h': price_change_percentage_24h,
                    'market_cap': market_cap,
                    'total_volume': total_volume,
                    'high_24h': high_24h,
                    'low_24h': low_24h,
                    'last_updated': data.get('last_updated', ''),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinGecko',
                    'data_source': {
                        'type': 'real_api',
                        'api': 'CoinGecko',
                        'confidence': 'high',
                        'last_update': datetime.now().isoformat()
                    }
                }

                # Mettre en cache
                self._set_cache(cache_key, result, ttl=300)  # 5 minutes
                return result

            elif response.status_code == 429:
                error = {'success': False, 'error': 'Rate limit atteint', 'error_type': 'rate_limit'}
                self.logger.error("[COINGECKO] Rate limit atteint")
                return error
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINGECKO] Erreur API: {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_coin_data({coin_id})")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), f"get_coin_data({coin_id})")
        except Exception as e:
            return self._handle_error(e, f"get_coin_data({coin_id})")

    def get_coin_market_chart(self, coin_id: str, days: int = 30, currency: str = 'usd') -> Dict[str, Any]:
        """
        Récupère les données historiques pour un graphique

        Args:
            coin_id: ID CoinGecko
            days: Nombre de jours (1, 7, 14, 30, 90, 180, 365, max)
            currency: Devise

        Returns:
            Données historiques formatées
        """
        cache_key = f"coingecko_chart_{coin_id}_{days}_{currency}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINGECKO] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/coins/{coin_id}/market_chart', {'days': days, 'currency': currency})

            url = f"{self.BASE_URL}/coins/{coin_id}/market_chart"
            params = {
                'vs_currency': currency,
                'days': days,
                'interval': 'daily'
            }

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                prices = data.get('prices', [])
                market_caps = data.get('market_caps', [])
                total_volumes = data.get('total_volumes', [])

                formatted_data = []
                for i in range(len(prices)):
                    timestamp, price = prices[i]
                    market_cap = market_caps[i][1] if i < len(market_caps) else 0
                    volume = total_volumes[i][1] if i < len(total_volumes) else 0

                    formatted_data.append({
                        'date': datetime.fromtimestamp(timestamp/1000).strftime('%Y-%m-%d'),
                        'timestamp': timestamp,
                        'price': price,
                        'market_cap': market_cap,
                        'volume': volume
                    })

                result = {
                    'success': True,
                    'id': coin_id,
                    'days': days,
                    'currency': currency,
                    'data': formatted_data,
                    'records': len(formatted_data),
                    'timestamp': datetime.now().isoformat()
                }

                # Mettre en cache
                self._set_cache(cache_key, result, ttl=3600)  # 1 heure
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINGECKO] Erreur chart: {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_coin_market_chart({coin_id})")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), f"get_coin_market_chart({coin_id})")
        except Exception as e:
            return self._handle_error(e, f"get_coin_market_chart({coin_id})")

    def get_market_overview(self, currency: str = 'usd', limit: int = 100) -> Dict[str, Any]:
        """
        Récupère une vue d'ensemble du marché

        Args:
            currency: Devise
            limit: Nombre de cryptomonnaies à inclure

        Returns:
            Vue d'ensemble du marché
        """
        cache_key = f"coingecko_overview_{currency}_{limit}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINGECKO] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/coins/markets', {'currency': currency, 'limit': limit})

            url = f"{self.BASE_URL}/coins/markets"
            params = {
                'vs_currency': currency,
                'order': 'market_cap_desc',
                'per_page': min(limit, 250),  # Max 250 par page
                'page': 1,
                'sparkline': 'false',
                'price_change_percentage': '24h'
            }

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                coins = response.json()

                total_market_cap = sum(coin.get('market_cap', 0) for coin in coins)
                total_volume = sum(coin.get('total_volume', 0) for coin in coins)
                btc_dominance = next((coin.get('market_cap_percentage', 0) for coin in coins if coin.get('id') == 'bitcoin'), 0)

                result = {
                    'success': True,
                    'total_market_cap': total_market_cap,
                    'total_volume_24h': total_volume,
                    'btc_dominance': btc_dominance,
                    'active_cryptos': len(coins),
                    'top_coins': [
                        {
                            'id': coin.get('id'),
                            'name': coin.get('name'),
                            'symbol': coin.get('symbol'),
                            'current_price': coin.get('current_price'),
                            'market_cap': coin.get('market_cap'),
                            'price_change_percentage_24h': coin.get('price_change_percentage_24h')
                        }
                        for coin in coins[:10]  # Top 10
                    ],
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinGecko'
                }

                # Mettre en cache
                self._set_cache(cache_key, result, ttl=600)  # 10 minutes
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINGECKO] Erreur market overview: {error_msg}")
                return self._handle_error(Exception(error_msg), "get_market_overview")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), "get_market_overview")
        except Exception as e:
            return self._handle_error(e, "get_market_overview")

    def get_coin_list(self) -> Dict[str, Any]:
        """
        Récupère la liste de toutes les cryptomonnaies supportées

        Returns:
            Liste des cryptomonnaies
        """
        cache_key = "coingecko_coin_list"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug("[COINGECKO] Cache hit: coin_list")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/coins/list', {})

            url = f"{self.BASE_URL}/coins/list"
            response = self.session.get(url, timeout=10)

            if response.status_code == 200:
                coins = response.json()
                result = {
                    'success': True,
                    'coins': coins,
                    'count': len(coins),
                    'timestamp': datetime.now().isoformat()
                }

                # Mettre en cache pour 24h (changement peu fréquent)
                self._set_cache(cache_key, result, ttl=86400)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINGECKO] Erreur coin list: {error_msg}")
                return self._handle_error(Exception(error_msg), "get_coin_list")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), "get_coin_list")
        except Exception as e:
            return self._handle_error(e, "get_coin_list")

    def get_global_data(self) -> Dict[str, Any]:
        """
        Récupère les données globales du marché (inclut fear & greed index)

        Returns:
            Données globales
        """
        cache_key = "coingecko_global_data"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug("[COINGECKO] Cache hit: global_data")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/global', {})

            url = f"{self.BASE_URL}/global"
            response = self.session.get(url, timeout=10)

            if response.status_code == 200:
                data = response.json().get('data', {})
                result = {
                    'success': True,
                    'total_market_cap': data.get('total_market_cap', {}).get('usd', 0),
                    'total_volume': data.get('total_volume', {}).get('usd', 0),
                    'market_cap_percentage': data.get('market_cap_percentage', {}),
                    'active_cryptocurrencies': data.get('active_cryptocurrencies', 0),
                    'upcoming_icos': data.get('upcoming_icos', 0),
                    'ongoing_icos': data.get('ongoing_icos', 0),
                    'ended_icos': data.get('ended_icos', 0),
                    'markets': data.get('markets', 0),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinGecko'
                }

                # Mettre en cache pour 1 heure
                self._set_cache(cache_key, result, ttl=3600)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINGECKO] Erreur global data: {error_msg}")
                return self._handle_error(Exception(error_msg), "get_global_data")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), "get_global_data")
        except Exception as e:
            return self._handle_error(e, "get_global_data")