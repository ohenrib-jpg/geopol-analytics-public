"""
CoinMarketCap Connector
Source: CoinMarketCap API (https://coinmarketcap.com/api/)
Plan gratuit: 15 000 requetes/mois (~500/jour)
Fournit: top cryptos, dominance, global metrics, categories
"""

import logging
import requests
from datetime import datetime
from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class CoinMarketCapConnector(ConnectorBase):
    """
    Connecteur CoinMarketCap API v1 (Basic plan).
    Complemente CoinCap avec: global metrics, dominance BTC/ETH,
    categories, fear & greed proxy, et top 100+ coins.
    """

    CONNECTOR_NAME = 'coinmarketcap'
    BASE_URL = "https://pro-api.coinmarketcap.com/v1"
    REQUIRED_CONFIG = []  # Cle lue depuis os.getenv('CMC_API_KEY')
    TIMEOUT_DEFAULT = 15

    # Plan Basic = 333 credits/jour (10K/mois), ~30 req/jour safe
    # Chaque endpoint consomme 1+ credit selon nb resultats
    REQUESTS_PER_DAY = 300
    CACHE_TTL_QUOTES = 600       # 10 min pour quotes live
    CACHE_TTL_GLOBAL = 1800      # 30 min pour global metrics
    CACHE_TTL_LISTINGS = 3600    # 1h pour listings top 100

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        super().__init__(config, **kwargs)

        import os
        self.api_key = (config or {}).get('CMC_API_KEY') or os.getenv('CMC_API_KEY', '')

        self.session = requests.Session()
        self.session.headers.update({
            'X-CMC_PRO_API_KEY': self.api_key,
            'Accept': 'application/json',
            'User-Agent': 'Geopol-Analytics/2.0'
        })

        if self.rate_limiter:
            self.rate_limiter.set_limit(self.CONNECTOR_NAME, self.REQUESTS_PER_DAY)

        status = "OK" if self.api_key else "SANS CLE"
        self.logger.info(f"[CMC] Connecteur initialise - {status}")

    def test_connection(self) -> bool:
        try:
            if not self.api_key:
                self.logger.error("[CMC] Pas de cle API configuree (CMC_API_KEY)")
                return False
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/key/info",
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code == 200:
                data = resp.json()
                usage = data.get('data', {}).get('usage', {})
                current = usage.get('current_month', {}).get('credits_used', 0)
                limit = usage.get('current_month', {}).get('credits_left', 0)
                self.logger.info(f"[CMC] Connexion OK - credits: {current} used, {limit} left")
                return True
            self.logger.error(f"[CMC] Connexion echouee: {resp.status_code}")
            return False
        except Exception as e:
            self.logger.error(f"[CMC] Test connexion echoue: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        try:
            is_healthy = self.test_connection()
            return {
                'success': is_healthy,
                'status': 'healthy' if is_healthy else 'unhealthy',
                'service': 'CoinMarketCap',
                'base_url': self.BASE_URL,
                'api_key_configured': bool(self.api_key),
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            return {
                'success': False, 'status': 'unhealthy',
                'service': 'CoinMarketCap', 'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    # ------------------------------------------------------------------
    # Global metrics (dominance BTC, total market cap, volume 24h)
    # ------------------------------------------------------------------

    def get_global_metrics(self) -> Dict[str, Any]:
        """
        Retourne les metriques globales du marche crypto.
        1 credit/appel, cache 30 min.
        """
        cache_key = "cmc_global_metrics"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/global-metrics/quotes/latest",
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_global_metrics')

            raw = resp.json().get('data', {})
            quote = raw.get('quote', {}).get('USD', {})

            result = {
                'success': True,
                'active_cryptocurrencies': raw.get('active_cryptocurrencies', 0),
                'active_exchanges': raw.get('active_exchanges', 0),
                'btc_dominance': round(raw.get('btc_dominance', 0), 2),
                'eth_dominance': round(raw.get('eth_dominance', 0), 2),
                'defi_volume_24h': round(raw.get('defi_volume_24h', 0), 0),
                'defi_market_cap': round(raw.get('defi_market_cap', 0), 0),
                'stablecoin_volume_24h': round(raw.get('stablecoin_volume_24h', 0), 0),
                'total_market_cap': round(quote.get('total_market_cap', 0), 0),
                'total_volume_24h': round(quote.get('total_volume_24h', 0), 0),
                'total_market_cap_yesterday_pct_change': round(
                    quote.get('total_market_cap_yesterday_percentage_change', 0), 2
                ),
                'timestamp': datetime.now().isoformat(),
                'source': 'CoinMarketCap',
                'data_source': {
                    'type': 'real_api', 'api': 'CoinMarketCap',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_GLOBAL)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_global_metrics')

    # ------------------------------------------------------------------
    # Top N listings (prix, market cap, volume, variation)
    # ------------------------------------------------------------------

    def get_top_listings(self, limit: int = 20, convert: str = 'USD') -> Dict[str, Any]:
        """
        Top N cryptomonnaies par market cap.
        1 credit + 1 credit/200 resultats, cache 1h.
        """
        limit = min(limit, 100)  # cap a 100 pour le plan gratuit
        cache_key = f"cmc_listings_{limit}_{convert}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/cryptocurrency/listings/latest",
                params={'limit': limit, 'convert': convert, 'sort': 'market_cap'},
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_top_listings')

            coins = resp.json().get('data', [])
            formatted = []
            for c in coins:
                q = c.get('quote', {}).get(convert, {})
                formatted.append({
                    'id': c.get('id'),
                    'name': c.get('name'),
                    'symbol': c.get('symbol'),
                    'rank': c.get('cmc_rank', 0),
                    'price': round(q.get('price', 0), 4),
                    'market_cap': round(q.get('market_cap', 0), 0),
                    'volume_24h': round(q.get('volume_24h', 0), 0),
                    'pct_change_1h': round(q.get('percent_change_1h', 0), 2),
                    'pct_change_24h': round(q.get('percent_change_24h', 0), 2),
                    'pct_change_7d': round(q.get('percent_change_7d', 0), 2),
                    'pct_change_30d': round(q.get('percent_change_30d', 0), 2),
                    'circulating_supply': round(c.get('circulating_supply', 0) or 0, 0),
                    'max_supply': c.get('max_supply'),
                    'last_updated': q.get('last_updated'),
                })

            result = {
                'success': True,
                'coins': formatted,
                'total': len(formatted),
                'convert': convert,
                'timestamp': datetime.now().isoformat(),
                'source': 'CoinMarketCap',
                'data_source': {
                    'type': 'real_api', 'api': 'CoinMarketCap',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_LISTINGS)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_top_listings')

    # ------------------------------------------------------------------
    # Quote individuelle (1-5 symbols)
    # ------------------------------------------------------------------

    def get_quotes(self, symbols: List[str], convert: str = 'USD') -> Dict[str, Any]:
        """
        Citations live pour une liste de symbols (max 5 pour economiser credits).
        1 credit/appel, cache 10 min.
        """
        symbols = symbols[:5]
        symbols_str = ','.join(s.upper() for s in symbols)
        cache_key = f"cmc_quotes_{symbols_str}_{convert}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/cryptocurrency/quotes/latest",
                params={'symbol': symbols_str, 'convert': convert},
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_quotes')

            raw_data = resp.json().get('data', {})
            quotes = {}
            for sym, entries in raw_data.items():
                # CMC peut retourner une liste ou un dict selon le plan
                entry = entries[0] if isinstance(entries, list) else entries
                q = entry.get('quote', {}).get(convert, {})
                quotes[sym] = {
                    'name': entry.get('name'),
                    'symbol': sym,
                    'price': round(q.get('price', 0), 4),
                    'market_cap': round(q.get('market_cap', 0), 0),
                    'volume_24h': round(q.get('volume_24h', 0), 0),
                    'pct_change_24h': round(q.get('percent_change_24h', 0), 2),
                    'pct_change_7d': round(q.get('percent_change_7d', 0), 2),
                    'last_updated': q.get('last_updated'),
                }

            result = {
                'success': True,
                'quotes': quotes,
                'convert': convert,
                'timestamp': datetime.now().isoformat(),
                'source': 'CoinMarketCap',
                'data_source': {
                    'type': 'real_api', 'api': 'CoinMarketCap',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_QUOTES)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_quotes')

    # ------------------------------------------------------------------
    # Fear & Greed Index proxy (via global metrics trend)
    # ------------------------------------------------------------------

    def get_market_sentiment_proxy(self) -> Dict[str, Any]:
        """
        Proxy sentiment marche crypto via dominance BTC + volume + variation.
        Pas un vrai Fear & Greed Index, mais un signal utile.
        """
        metrics = self.get_global_metrics()
        if not metrics.get('success'):
            return metrics

        btc_dom = metrics.get('btc_dominance', 50)
        mkt_change = metrics.get('total_market_cap_yesterday_pct_change', 0)

        # Heuristique simple:
        # BTC dominance > 60% + baisse = flight to quality (fear)
        # BTC dominance < 40% + hausse = altcoin season (greed)
        if btc_dom > 55 and mkt_change < -2:
            sentiment = 'fear'
            score = max(10, 50 - abs(mkt_change) * 5)
        elif btc_dom < 45 and mkt_change > 2:
            sentiment = 'greed'
            score = min(90, 50 + mkt_change * 5)
        elif mkt_change > 3:
            sentiment = 'greed'
            score = min(85, 60 + mkt_change * 3)
        elif mkt_change < -3:
            sentiment = 'fear'
            score = max(15, 40 - abs(mkt_change) * 3)
        else:
            sentiment = 'neutral'
            score = 50 + mkt_change * 2

        return {
            'success': True,
            'sentiment': sentiment,
            'score': round(score, 1),
            'btc_dominance': btc_dom,
            'market_change_24h_pct': mkt_change,
            'method': 'dominance_volume_proxy',
            'timestamp': datetime.now().isoformat(),
            'source': 'CoinMarketCap',
            'data_source': {
                'type': 'derived', 'api': 'CoinMarketCap',
                'confidence': 'medium',
                'note': 'Proxy heuristique, pas Fear & Greed Index officiel'
            }
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _api_error(self, resp, context: str) -> Dict[str, Any]:
        status = resp.status_code
        try:
            msg = resp.json().get('status', {}).get('error_message', f'HTTP {status}')
        except Exception:
            msg = f'HTTP {status}'

        if status == 429:
            self.logger.error(f"[CMC] Rate limit atteint - {context}")
            return {'success': False, 'error': 'Rate limit CMC', 'error_type': 'rate_limit'}
        elif status == 401:
            self.logger.error(f"[CMC] Cle API invalide - {context}")
            return {'success': False, 'error': 'Invalid API key', 'error_type': 'auth'}
        else:
            self.logger.error(f"[CMC] API error {status}: {msg} - {context}")
            return {'success': False, 'error': msg, 'error_type': 'api_error'}
