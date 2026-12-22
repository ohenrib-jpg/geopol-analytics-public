"""
StockData.org Connector
Source: StockData.org API (https://www.stockdata.org/)
Plan gratuit: 100 requetes/jour, 3 symbols/request, 1 mois EOD data
Fournit: stock prices EOD, intraday, news sentiment, entity search
"""

import logging
import requests
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class StockDataConnector(ConnectorBase):
    """
    Connecteur StockData.org API.
    Complemente yFinance avec: news sentiment par ticker,
    entity recognition dans news, prix EOD fiables.
    Limite plan gratuit: 100 req/jour, 3 symbols max/requete.
    """

    CONNECTOR_NAME = 'stockdata'
    BASE_URL = "https://api.stockdata.org/v1"
    REQUIRED_CONFIG = []  # Token lu depuis os.getenv('STOCKDATA_API_TOKEN')
    TIMEOUT_DEFAULT = 15

    REQUESTS_PER_DAY = 80  # Conservateur (limite = 100)
    CACHE_TTL_PRICES = 900      # 15 min pour prix
    CACHE_TTL_NEWS = 1800       # 30 min pour news
    CACHE_TTL_ENTITIES = 3600   # 1h pour entity recognition

    # Symbols cles pour Trade-Bot et Investo-Meter
    DEFAULT_WATCHLIST = [
        'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA',
        'META', 'TSLA', 'JPM', 'V', 'JNJ',
        'XOM', 'PG', 'UNH', 'HD', 'BAC',
    ]

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        super().__init__(config, **kwargs)

        import os
        self.api_token = (config or {}).get('STOCKDATA_API_TOKEN') or os.getenv('STOCKDATA_API_TOKEN', '')

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Geopol-Analytics/2.0',
            'Accept': 'application/json'
        })

        if self.rate_limiter:
            self.rate_limiter.set_limit(self.CONNECTOR_NAME, self.REQUESTS_PER_DAY)

        status = "OK" if self.api_token else "SANS TOKEN"
        self.logger.info(f"[STOCKDATA] Connecteur initialise - {status}")

    def test_connection(self) -> bool:
        try:
            if not self.api_token:
                self.logger.error("[STOCKDATA] Pas de token configure (STOCKDATA_API_TOKEN)")
                return False
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/data/quote",
                params={'symbols': 'AAPL', 'api_token': self.api_token},
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get('data'):
                    self.logger.info("[STOCKDATA] Connexion OK")
                    return True
            self.logger.error(f"[STOCKDATA] Connexion echouee: {resp.status_code}")
            return False
        except Exception as e:
            self.logger.error(f"[STOCKDATA] Test connexion echoue: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        try:
            is_healthy = self.test_connection()
            return {
                'success': is_healthy,
                'status': 'healthy' if is_healthy else 'unhealthy',
                'service': 'StockData.org',
                'base_url': self.BASE_URL,
                'api_key_configured': bool(self.api_token),
                'daily_limit': self.REQUESTS_PER_DAY,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            return {
                'success': False, 'status': 'unhealthy',
                'service': 'StockData.org', 'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    # ------------------------------------------------------------------
    # Stock quotes (EOD ou live selon plan)
    # ------------------------------------------------------------------

    def get_stock_quotes(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Recupere les prix pour 1-3 symbols (limite plan gratuit).
        1 requete par appel, cache 15 min.
        """
        symbols = [s.upper() for s in symbols[:3]]
        symbols_str = ','.join(symbols)
        cache_key = f"stockdata_quotes_{symbols_str}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/data/quote",
                params={'symbols': symbols_str, 'api_token': self.api_token},
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_stock_quotes')

            raw = resp.json().get('data', [])
            quotes = {}
            for item in raw:
                sym = item.get('ticker', '')
                quotes[sym] = {
                    'name': item.get('name', sym),
                    'symbol': sym,
                    'price': item.get('price'),
                    'day_high': item.get('day_high'),
                    'day_low': item.get('day_low'),
                    'day_open': item.get('day_open'),
                    'previous_close': item.get('previous_close_price'),
                    'volume': item.get('volume'),
                    'market_cap': item.get('market_cap'),
                    'day_change': item.get('day_change'),
                    'change_pct': round(item.get('change_percent', 0) or 0, 2),
                    '52_week_high': item.get('52_week_high'),
                    '52_week_low': item.get('52_week_low'),
                    'exchange': item.get('exchange_short'),
                    'last_updated': item.get('last_trade_time'),
                }

            result = {
                'success': True,
                'quotes': quotes,
                'symbols_requested': symbols,
                'timestamp': datetime.now().isoformat(),
                'source': 'StockData.org',
                'data_source': {
                    'type': 'real_api', 'api': 'StockData.org',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_PRICES)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_stock_quotes')

    # ------------------------------------------------------------------
    # EOD historical prices
    # ------------------------------------------------------------------

    def get_eod_prices(self, symbols: List[str], days: int = 30) -> Dict[str, Any]:
        """
        Historique EOD pour 1-3 symbols.
        Plan gratuit = 1 mois max.
        """
        symbols = [s.upper() for s in symbols[:3]]
        days = min(days, 30)  # Plan gratuit = 1 mois max
        symbols_str = ','.join(symbols)
        cache_key = f"stockdata_eod_{symbols_str}_{days}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        date_from = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        date_to = datetime.now().strftime('%Y-%m-%d')

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/data/eod",
                params={
                    'symbols': symbols_str,
                    'api_token': self.api_token,
                    'date_from': date_from,
                    'date_to': date_to,
                    'sort': 'asc'
                },
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_eod_prices')

            raw = resp.json().get('data', [])

            # Grouper par symbol
            by_symbol = {}
            for item in raw:
                sym = item.get('ticker', '')
                if sym not in by_symbol:
                    by_symbol[sym] = []
                by_symbol[sym].append({
                    'date': item.get('date', '')[:10],
                    'open': item.get('open'),
                    'high': item.get('high'),
                    'low': item.get('low'),
                    'close': item.get('close'),
                    'volume': item.get('volume'),
                    'adj_close': item.get('adj_close'),
                })

            result = {
                'success': True,
                'prices': by_symbol,
                'symbols': symbols,
                'date_from': date_from,
                'date_to': date_to,
                'total_points': len(raw),
                'timestamp': datetime.now().isoformat(),
                'source': 'StockData.org',
                'data_source': {
                    'type': 'real_api', 'api': 'StockData.org',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_PRICES)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_eod_prices')

    # ------------------------------------------------------------------
    # News avec sentiment par ticker
    # ------------------------------------------------------------------

    def get_news_sentiment(self, symbols: Optional[List[str]] = None,
                           limit: int = 10) -> Dict[str, Any]:
        """
        News financieres avec sentiment et entites.
        Plan gratuit: 3 symbols max, derniere page seulement.
        """
        cache_key = f"stockdata_news_{'_'.join(symbols) if symbols else 'general'}_{limit}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        params = {
            'api_token': self.api_token,
            'limit': min(limit, 10),
            'language': 'en',
        }
        if symbols:
            params['symbols'] = ','.join(s.upper() for s in symbols[:3])

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/news/all",
                params=params,
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'get_news_sentiment')

            raw = resp.json().get('data', [])
            articles = []
            sentiment_agg = {'positive': 0, 'negative': 0, 'neutral': 0}

            for item in raw:
                # StockData.org fournit entities et sentiment
                entities = item.get('entities', [])
                highlights = []
                sentiments = []
                for ent in entities:
                    highlights.append({
                        'text': ent.get('highlighted_in', ''),
                        'symbol': ent.get('symbol', ''),
                        'sentiment': ent.get('sentiment_score', 0),
                        'type': ent.get('type', ''),
                    })
                    score = ent.get('sentiment_score', 0)
                    if score and score > 0:
                        sentiments.append('positive')
                    elif score and score < 0:
                        sentiments.append('negative')
                    else:
                        sentiments.append('neutral')

                # Sentiment dominant
                if sentiments:
                    from collections import Counter
                    dominant = Counter(sentiments).most_common(1)[0][0]
                else:
                    dominant = 'neutral'

                sentiment_agg[dominant] = sentiment_agg.get(dominant, 0) + 1

                articles.append({
                    'title': item.get('title', ''),
                    'description': item.get('description', ''),
                    'url': item.get('url', ''),
                    'source': item.get('source', ''),
                    'published_at': item.get('published_at', ''),
                    'sentiment': dominant,
                    'entities': highlights[:5],
                    'symbols': [s.get('symbol') for s in entities if s.get('symbol')],
                })

            result = {
                'success': True,
                'articles': articles,
                'total': len(articles),
                'sentiment_distribution': sentiment_agg,
                'symbols_filter': symbols,
                'timestamp': datetime.now().isoformat(),
                'source': 'StockData.org',
                'data_source': {
                    'type': 'real_api', 'api': 'StockData.org',
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_NEWS)
            return result

        except Exception as e:
            return self._handle_error(e, 'get_news_sentiment')

    # ------------------------------------------------------------------
    # Entity search (trouver tickers par nom)
    # ------------------------------------------------------------------

    def search_entity(self, query: str) -> Dict[str, Any]:
        """
        Recherche de tickers/entites par nom.
        Utile pour Trade-Bot quand OMEGA detecte une entreprise par nom.
        """
        cache_key = f"stockdata_entity_{query.lower().replace(' ', '_')}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/entity/search",
                params={'search': query, 'api_token': self.api_token},
                timeout=self.TIMEOUT_DEFAULT
            )
            if resp.status_code != 200:
                return self._api_error(resp, 'search_entity')

            raw = resp.json().get('data', [])
            entities = []
            for item in raw[:10]:
                entities.append({
                    'name': item.get('name', ''),
                    'symbol': item.get('symbol', ''),
                    'exchange': item.get('exchange', ''),
                    'country': item.get('country', ''),
                    'type': item.get('type', ''),
                    'industry': item.get('industry', ''),
                })

            result = {
                'success': True,
                'entities': entities,
                'query': query,
                'total': len(entities),
                'timestamp': datetime.now().isoformat(),
                'source': 'StockData.org',
            }

            self._set_cache(cache_key, result, ttl=self.CACHE_TTL_ENTITIES)
            return result

        except Exception as e:
            return self._handle_error(e, 'search_entity')

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _api_error(self, resp, context: str) -> Dict[str, Any]:
        status = resp.status_code
        try:
            err = resp.json().get('error', {})
            msg = err.get('message', f'HTTP {status}')
            code = err.get('code', 'unknown')
        except Exception:
            msg = f'HTTP {status}'
            code = 'unknown'

        if status == 429:
            self.logger.error(f"[STOCKDATA] Rate limit atteint - {context}")
            return {'success': False, 'error': 'Daily limit reached', 'error_type': 'rate_limit'}
        elif status == 401 or status == 403:
            self.logger.error(f"[STOCKDATA] Auth error ({code}) - {context}")
            return {'success': False, 'error': msg, 'error_type': 'auth'}
        else:
            self.logger.error(f"[STOCKDATA] API error {status}: {msg} - {context}")
            return {'success': False, 'error': msg, 'error_type': 'api_error'}
