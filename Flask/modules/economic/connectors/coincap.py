"""
CoinCap Connector pour données cryptomonnaies
Sources: CoinCap API (https://coincap.io/)
API gratuite sans clé requise - 200 requêtes/minute
Alternative pérenne à CoinGecko (qui nécessite désormais une clé API)
"""

import logging
import requests
from datetime import datetime
from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class CoinCapConnector(ConnectorBase):
    """
    Connecteur pour CoinCap API
    Récupère les données de marché des cryptomonnaies.
    API gratuite sans clé - 200 requêtes/minute
    """

    CONNECTOR_NAME = 'coincap'
    BASE_URL = "https://api.coincap.io/v2"
    REQUIRED_CONFIG = []  # Pas de clé API requise
    TIMEOUT_DEFAULT = 10

    # Rate limiting - CoinCap permet 200 req/min sans clé
    REQUESTS_PER_MINUTE = 180  # Conservateur

    # Mapping des IDs internes vers les IDs CoinCap
    COIN_MAPPING = {
        'bitcoin': 'bitcoin',
        'ethereum': 'ethereum',
        'solana': 'solana',
        'cardano': 'cardano',
        'ripple': 'ripple',
        'polkadot': 'polkadot',
        'binance': 'binance-coin',
        'dogecoin': 'dogecoin',
        'avalanche': 'avalanche',
        'chainlink': 'chainlink',
    }

    # Mapping inverse pour affichage
    COIN_NAMES = {
        'bitcoin': 'Bitcoin',
        'ethereum': 'Ethereum',
        'solana': 'Solana',
        'cardano': 'Cardano',
        'ripple': 'XRP',
        'polkadot': 'Polkadot',
        'binance-coin': 'Binance Coin',
        'dogecoin': 'Dogecoin',
        'avalanche': 'Avalanche',
        'chainlink': 'Chainlink',
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """Initialise le connecteur CoinCap"""
        super().__init__(config, **kwargs)

        self.session = requests.Session()
        headers = {
            'User-Agent': 'Geopol-Analytics/2.0',
            'Accept': 'application/json'
        }
        self.session.headers.update(headers)

        # Configurer le rate limiter pour CoinCap
        if self.rate_limiter:
            self.rate_limiter.set_limit(self.CONNECTOR_NAME, self.REQUESTS_PER_MINUTE)

        self.logger.info("[COINCAP] Connecteur initialisé - API gratuite sans clé")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API CoinCap"""
        try:
            self._apply_rate_limit()
            self.logger.info("[COINCAP] Test connexion...")

            response = self.session.get(
                f"{self.BASE_URL}/assets?limit=1",
                timeout=self.TIMEOUT_DEFAULT
            )

            if response.status_code == 200:
                data = response.json()
                if data.get('data'):
                    self.logger.info("[COINCAP] Connexion OK")
                    return True

            self.logger.error(f"[COINCAP] Connexion échouée: Status {response.status_code}")
            return False

        except requests.Timeout:
            self.logger.error("[COINCAP] Test connexion timeout")
            return False
        except requests.ConnectionError as e:
            self.logger.error(f"[COINCAP] Test connexion - erreur réseau: {e}")
            return False
        except Exception as e:
            self.logger.error(f"[COINCAP] Test connexion échoué: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        try:
            is_healthy = self.test_connection()
            return {
                'success': is_healthy,
                'status': 'healthy' if is_healthy else 'unhealthy',
                'service': 'CoinCap',
                'base_url': self.BASE_URL,
                'rate_limit': self.REQUESTS_PER_MINUTE,
                'api_key_required': False,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            self.logger.error(f"[COINCAP] health_check échoué: {e}")
            return {
                'success': False,
                'status': 'unhealthy',
                'service': 'CoinCap',
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    def get_coin_data(self, coin_id: str, currency: str = 'usd') -> Dict[str, Any]:
        """
        Récupère les données d'une cryptomonnaie spécifique

        Args:
            coin_id: ID CoinCap (ex: 'bitcoin', 'ethereum')
            currency: Devise (usd uniquement pour CoinCap)

        Returns:
            Données de la cryptomonnaie
        """
        # Mapper l'ID interne vers l'ID CoinCap
        coincap_id = self.COIN_MAPPING.get(coin_id, coin_id)
        cache_key = f"coincap_coin_{coincap_id}"

        # Vérifier le cache centralisé
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINCAP] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/assets/{coincap_id}', {})

            url = f"{self.BASE_URL}/assets/{coincap_id}"
            response = self.session.get(url, timeout=self.TIMEOUT_DEFAULT)

            if response.status_code == 200:
                data = response.json()
                coin_data = data.get('data', {})

                if not coin_data:
                    return self._handle_error(
                        Exception(f"Pas de données pour {coincap_id}"),
                        f"get_coin_data({coin_id})"
                    )

                # Calculer la variation 24h
                price_change_24h = float(coin_data.get('changePercent24Hr', 0) or 0)
                current_price = float(coin_data.get('priceUsd', 0) or 0)
                market_cap = float(coin_data.get('marketCapUsd', 0) or 0)
                volume_24h = float(coin_data.get('volumeUsd24Hr', 0) or 0)
                supply = float(coin_data.get('supply', 0) or 0)
                max_supply = float(coin_data.get('maxSupply', 0) or 0)

                result = {
                    'success': True,
                    'id': coin_id,
                    'symbol': coin_data.get('symbol', '').upper(),
                    'name': self.COIN_NAMES.get(coincap_id, coin_data.get('name', coin_id)),
                    'current_price': round(current_price, 2),
                    'price_change_24h': round(current_price * price_change_24h / 100, 4) if current_price else 0,
                    'price_change_percentage_24h': round(price_change_24h, 2),
                    'market_cap': round(market_cap, 0),
                    'total_volume': round(volume_24h, 0),
                    'high_24h': 0,  # Non disponible via CoinCap
                    'low_24h': 0,   # Non disponible via CoinCap
                    'circulating_supply': round(supply, 0),
                    'max_supply': round(max_supply, 0) if max_supply > 0 else None,
                    'rank': int(coin_data.get('rank', 0) or 0),
                    'last_updated': datetime.now().isoformat(),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinCap',
                    'data_source': {
                        'type': 'real_api',
                        'api': 'CoinCap',
                        'confidence': 'high',
                        'last_update': datetime.now().isoformat()
                    }
                }

                # Mettre en cache pour 5 minutes
                self._set_cache(cache_key, result, ttl=300)
                return result

            elif response.status_code == 429:
                error = {'success': False, 'error': 'Rate limit atteint', 'error_type': 'rate_limit'}
                self.logger.error("[COINCAP] Rate limit atteint")
                return error
            elif response.status_code == 404:
                error = {'success': False, 'error': f'Cryptomonnaie {coincap_id} non trouvée', 'error_type': 'not_found'}
                self.logger.error(f"[COINCAP] {coincap_id} non trouvé")
                return error
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINCAP] Erreur API: {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_coin_data({coin_id})")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), f"get_coin_data({coin_id})")
        except Exception as e:
            return self._handle_error(e, f"get_coin_data({coin_id})")

    def get_coin_market_chart(self, coin_id: str, days: int = 30, currency: str = 'usd') -> Dict[str, Any]:
        """
        Récupère les données historiques pour un graphique

        Args:
            coin_id: ID CoinCap
            days: Nombre de jours (1, 7, 14, 30, 90, 180, 365)
            currency: Devise

        Returns:
            Données historiques formatées
        """
        coincap_id = self.COIN_MAPPING.get(coin_id, coin_id)
        cache_key = f"coincap_chart_{coincap_id}_{days}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINCAP] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/assets/{coincap_id}/history', {'days': days})

            # CoinCap utilise des intervalles en millisecondes
            # Pour obtenir ~days jours de données, on utilise l'intervalle approprié
            interval_map = {
                1: 'm30',      # 30 min pour 1 jour
                7: 'h2',       # 2 heures pour 7 jours
                14: 'h6',      # 6 heures pour 14 jours
                30: 'd1',      # 1 jour pour 30 jours
                90: 'd1',      # 1 jour pour 90 jours
                180: 'd1',     # 1 jour pour 180 jours
                365: 'd1',     # 1 jour pour 365 jours
            }
            interval = interval_map.get(days, 'd1')

            url = f"{self.BASE_URL}/assets/{coincap_id}/history"
            params = {
                'interval': interval
            }

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                price_data = data.get('data', [])

                if not price_data:
                    return self._handle_error(
                        Exception(f"Pas de données historiques pour {coincap_id}"),
                        f"get_coin_market_chart({coin_id})"
                    )

                formatted_data = []
                # Limiter au nombre de jours demandés
                data_points = price_data[-days:] if len(price_data) > days else price_data

                for point in data_points:
                    timestamp = point.get('time', 0)
                    price = float(point.get('priceUsd', 0) or 0)

                    formatted_data.append({
                        'date': datetime.fromtimestamp(timestamp / 1000).strftime('%Y-%m-%d'),
                        'timestamp': timestamp,
                        'price': round(price, 2),
                        'market_cap': 0,  # Non disponible dans l'historique
                        'volume': 0
                    })

                result = {
                    'success': True,
                    'id': coin_id,
                    'days': days,
                    'currency': currency,
                    'data': formatted_data,
                    'records': len(formatted_data),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinCap'
                }

                # Mettre en cache pour 1 heure
                self._set_cache(cache_key, result, ttl=3600)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINCAP] Erreur chart: {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_coin_market_chart({coin_id})")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), f"get_coin_market_chart({coin_id})")
        except Exception as e:
            return self._handle_error(e, f"get_coin_market_chart({coin_id})")

    def get_market_overview(self, currency: str = 'usd', limit: int = 100) -> Dict[str, Any]:
        """
        Récupère une vue d'ensemble du marché

        Args:
            currency: Devise (usd uniquement)
            limit: Nombre de cryptomonnaies à inclure

        Returns:
            Vue d'ensemble du marché
        """
        cache_key = f"coincap_overview_{limit}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[COINCAP] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/assets', {'limit': limit})

            url = f"{self.BASE_URL}/assets"
            params = {
                'limit': min(limit, 2000)  # CoinCap max 2000
            }

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                coins = data.get('data', [])

                total_market_cap = sum(float(c.get('marketCapUsd', 0) or 0) for c in coins)
                total_volume = sum(float(c.get('volumeUsd24Hr', 0) or 0) for c in coins)

                # BTC dominance
                btc_market_cap = 0
                for coin in coins:
                    if coin.get('id') == 'bitcoin':
                        btc_market_cap = float(coin.get('marketCapUsd', 0) or 0)
                        break

                btc_dominance = (btc_market_cap / total_market_cap * 100) if total_market_cap > 0 else 0

                result = {
                    'success': True,
                    'total_market_cap': round(total_market_cap, 0),
                    'total_volume_24h': round(total_volume, 0),
                    'btc_dominance': round(btc_dominance, 2),
                    'active_cryptos': len(coins),
                    'top_coins': [
                        {
                            'id': coin.get('id'),
                            'name': self.COIN_NAMES.get(coin.get('id'), coin.get('name')),
                            'symbol': coin.get('symbol'),
                            'current_price': round(float(coin.get('priceUsd', 0) or 0), 2),
                            'market_cap': round(float(coin.get('marketCapUsd', 0) or 0), 0),
                            'price_change_percentage_24h': round(float(coin.get('changePercent24Hr', 0) or 0), 2)
                        }
                        for coin in coins[:10]  # Top 10
                    ],
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinCap'
                }

                # Mettre en cache pour 10 minutes
                self._set_cache(cache_key, result, ttl=600)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINCAP] Erreur market overview: {error_msg}")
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
        cache_key = "coincap_coin_list"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug("[COINCAP] Cache hit: coin_list")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/assets', {'limit': 2000})

            url = f"{self.BASE_URL}/assets"
            params = {'limit': 2000}

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                coins = data.get('data', [])

                formatted_coins = [
                    {
                        'id': coin.get('id'),
                        'symbol': coin.get('symbol'),
                        'name': coin.get('name'),
                        'rank': coin.get('rank')
                    }
                    for coin in coins
                ]

                result = {
                    'success': True,
                    'coins': formatted_coins,
                    'count': len(formatted_coins),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinCap'
                }

                # Mettre en cache pour 24h (changement peu fréquent)
                self._set_cache(cache_key, result, ttl=86400)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINCAP] Erreur coin list: {error_msg}")
                return self._handle_error(Exception(error_msg), "get_coin_list")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), "get_coin_list")
        except Exception as e:
            return self._handle_error(e, "get_coin_list")

    def get_global_data(self) -> Dict[str, Any]:
        """
        Récupère les données globales du marché

        Returns:
            Données globales
        """
        cache_key = "coincap_global_data"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug("[COINCAP] Cache hit: global_data")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/assets', {'limit': 100})

            # CoinCap n'a pas d'endpoint global, on calcule depuis les assets
            url = f"{self.BASE_URL}/assets"
            params = {'limit': 100}

            response = self.session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                data = response.json()
                coins = data.get('data', [])

                total_market_cap = sum(float(c.get('marketCapUsd', 0) or 0) for c in coins)
                total_volume = sum(float(c.get('volumeUsd24Hr', 0) or 0) for c in coins)

                # Calculer la dominance BTC et ETH
                btc_cap = eth_cap = 0
                for coin in coins:
                    if coin.get('id') == 'bitcoin':
                        btc_cap = float(coin.get('marketCapUsd', 0) or 0)
                    elif coin.get('id') == 'ethereum':
                        eth_cap = float(coin.get('marketCapUsd', 0) or 0)

                market_cap_percentage = {
                    'btc': round((btc_cap / total_market_cap * 100), 2) if total_market_cap > 0 else 0,
                    'eth': round((eth_cap / total_market_cap * 100), 2) if total_market_cap > 0 else 0
                }

                result = {
                    'success': True,
                    'total_market_cap': round(total_market_cap, 0),
                    'total_volume': round(total_volume, 0),
                    'market_cap_percentage': market_cap_percentage,
                    'active_cryptocurrencies': len(coins),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'CoinCap'
                }

                # Mettre en cache pour 1 heure
                self._set_cache(cache_key, result, ttl=3600)
                return result
            else:
                error_msg = f"API error {response.status_code}"
                self.logger.error(f"[COINCAP] Erreur global data: {error_msg}")
                return self._handle_error(Exception(error_msg), "get_global_data")

        except requests.Timeout:
            return self._handle_error(requests.Timeout(), "get_global_data")
        except Exception as e:
            return self._handle_error(e, "get_global_data")