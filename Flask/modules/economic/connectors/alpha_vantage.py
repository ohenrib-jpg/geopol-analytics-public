"""
Alpha Vantage Connector pour FluxStrategiques
Donnees financieres: commodites, metaux, taux de change
API gratuite avec limite de 25 requetes/jour
"""

import os
import requests
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from Flask.modules.core.shared.connectors import ConnectorBase

try:
    from ...optimized import BatchAPICaller, BatchRequest
except ImportError:
    BatchAPICaller = None
    BatchRequest = None

logger = logging.getLogger(__name__)


class AlphaVantageConnector(ConnectorBase):
    """Connecteur vers l'API Alpha Vantage"""

    CONNECTOR_NAME = 'alpha_vantage'
    BASE_URL = "https://www.alphavantage.co/query"
    REQUIRED_CONFIG = ['api_key']
    TIMEOUT_DEFAULT = 10

    # Rate Limiting - Plans Alpha Vantage:
    # - Free: 25 requêtes/jour (soit ~1 req/heure sur 24h)
    # - Premium: 75-600+ requêtes/jour selon plan
    # Configurez REQUESTS_PER_DAY dans config pour votre plan
    REQUESTS_PER_DAY_FREE = 25
    REQUESTS_PER_DAY_PREMIUM_75 = 75       # Plan Premium (75/jour)
    REQUESTS_PER_DAY_PREMIUM_150 = 150     # Plan Premium (150/jour)
    REQUESTS_PER_DAY_PREMIUM_600 = 600     # Plan Premium (600/jour)

    # Mapping materiaux -> symboles Alpha Vantage
    COMMODITY_SYMBOLS = {
        "COPPER": "COPPER",
        "ALUMINUM": "ALUMINUM",
        "WHEAT": "WHEAT",
        "CORN": "CORN",
        "COTTON": "COTTON",
        "SUGAR": "SUGAR",
        "COFFEE": "COFFEE",
        "WTI": "WTI",           # Petrole WTI
        "BRENT": "BRENT",       # Petrole Brent
        "NATURAL_GAS": "NATURAL_GAS",
    }

    # ETFs pour les metaux/materiaux non disponibles directement
    MATERIAL_ETFS = {
        "LITHIUM": "LIT",       # Global X Lithium ETF
        "RARE_EARTHS": "REMX",  # VanEck Rare Earth ETF
        # URANIUM: retiré — URA géré par yfinance (Alpha Vantage échoue sur ETFs)
        "COBALT": "BATT",       # Amplify Lithium & Battery ETF
        "SILICON": "SOXX",      # iShares Semiconductor ETF
        "NEODYMIUM": "REMX",    # Proxy via Rare Earth ETF
        "GALLIUM": "SOXX",      # Proxy via Semiconductor ETF
        "GERMANIUM": "SOXX",    # Proxy via Semiconductor ETF
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Initialise le connecteur Alpha Vantage

        Args:
            config: Dict avec api_key et autres paramètres
                - api_key: Clé API Alpha Vantage
                - requests_per_day: Limite de requêtes par jour (défaut: 25 pour plan gratuit)
                  Valeurs suggérées:
                    * 25 (gratuit)
                    * 75, 150, 600 (premium)
        """
        # Extraire api_key de config ou environnement
        api_key = config.get('api_key') if config else None
        api_key = api_key or os.getenv("ALPHA_VANTAGE_API_KEY")

        # Mettre à jour config avec api_key
        config = config or {}
        config['api_key'] = api_key

        # Configuration du rate limiting (requêtes par jour)
        self.requests_per_day = config.get('requests_per_day', self.REQUESTS_PER_DAY_FREE)
        self.requests_per_minute = max(1, self.requests_per_day // (24 * 60))  # Conversion en req/min
        self.min_delay_seconds = 60 / max(1, self.requests_per_minute)  # Délai min entre requêtes

        # Tracking des requêtes pour respecter le quota journalier
        self.daily_request_count = 0
        self.last_reset_date = datetime.now().date()

        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        self.session = requests.Session()
        self.batch_caller = None  # Initialisé si BatchAPICaller disponible

        if not api_key:
            self.logger.warning("[ALPHA_VANTAGE] Clé API non configurée")
        else:
            plan_type = "GRATUIT" if self.requests_per_day <= 25 else f"PREMIUM ({self.requests_per_day} req/jour)"
            self.logger.info(f"[ALPHA_VANTAGE] Connecteur initialisé - Plan: {plan_type}")
            self.logger.info(f"[ALPHA_VANTAGE] Rate limit: {self.requests_per_day} req/jour (~{self.requests_per_minute} req/min)")

    def _check_daily_quota(self) -> bool:
        """
        Vérifie si le quota journalier est dépassé.
        Réinitialise le compteur si on change de jour.

        Returns:
            True si quota disponible, False si quota épuisé
        """
        current_date = datetime.now().date()

        # Réinitialiser le compteur si nouveau jour
        if current_date > self.last_reset_date:
            self.logger.info(f"[ALPHA_VANTAGE] Nouveau jour - Reset quota (précédent: {self.daily_request_count}/{self.requests_per_day})")
            self.daily_request_count = 0
            self.last_reset_date = current_date

        # Vérifier quota
        if self.daily_request_count >= self.requests_per_day:
            remaining_time = datetime.combine(current_date + timedelta(days=1), datetime.min.time()) - datetime.now()
            hours_remaining = remaining_time.total_seconds() / 3600
            self.logger.warning(f"[ALPHA_VANTAGE] Quota journalier épuisé ({self.daily_request_count}/{self.requests_per_day}). "
                              f"Réinitialisation dans {hours_remaining:.1f}h")
            return False

        return True

    def _increment_daily_count(self):
        """Incrémente le compteur de requêtes journalières"""
        self.daily_request_count += 1
        remaining = self.requests_per_day - self.daily_request_count

        # Log tous les 5 requêtes ou si proche de la limite
        if self.daily_request_count % 5 == 0 or remaining <= 5:
            self.logger.info(f"[ALPHA_VANTAGE] Requêtes aujourd'hui: {self.daily_request_count}/{self.requests_per_day} "
                           f"(reste: {remaining})")

    def get_quota_stats(self) -> Dict[str, Any]:
        """
        Retourne les statistiques d'utilisation du quota

        Returns:
            Dict avec statistiques du quota
        """
        current_date = datetime.now().date()
        quota_available = self._check_daily_quota()

        remaining_requests = max(0, self.requests_per_day - self.daily_request_count)
        usage_percent = (self.daily_request_count / self.requests_per_day * 100) if self.requests_per_day > 0 else 0

        return {
            'requests_today': self.daily_request_count,
            'requests_limit': self.requests_per_day,
            'remaining_requests': remaining_requests,
            'usage_percent': round(usage_percent, 2),
            'quota_available': quota_available,
            'current_date': current_date.isoformat(),
            'last_reset_date': self.last_reset_date.isoformat(),
            'plan_type': 'free' if self.requests_per_day <= 25 else 'premium'
        }

    def test_connection(self) -> bool:
        """Teste la connexion à l'API Alpha Vantage"""
        if not self.config.get('api_key'):
            return False

        try:
            self._apply_rate_limit()
            self._log_request('GET', '?function=PING', {})

            params = {
                "function": "PING",
                "apikey": self.config['api_key']
            }

            response = self.session.get(self.BASE_URL, params=params, timeout=self.TIMEOUT_DEFAULT)
            data = response.json()

            return response.status_code == 200 and "note" in data

        except Exception as e:
            self.logger.error(f"[ALPHA_VANTAGE] Erreur test connexion: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        return {
            'status': 'healthy' if self.test_connection() else 'unhealthy',
            'service': 'Alpha Vantage',
            'api_key_configured': bool(self.config.get('api_key')),
            'base_url': self.BASE_URL
        }

    def get_commodity_price(self, commodity: str, interval: str = "monthly") -> Optional[Dict]:
        """
        Recupere les prix d'une commodite

        Args:
            commodity: Code commodite (COPPER, ALUMINUM, WTI, etc.)
            interval: daily, weekly, monthly

        Returns:
            Dict avec prix et metadata
        """
        if not self.config.get('api_key'):
            error = {
                'success': False,
                'error': 'API key not configured',
                'error_type': 'config'
            }
            self.logger.error("[ALPHA_VANTAGE] Cle API non configuree")
            return error

        commodity = commodity.upper()
        cache_key = f"commodity_{commodity}_{interval}"

        # Vérifier le cache centralisé
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[ALPHA_VANTAGE] Cache hit: {cache_key}")
            return cached

        # Vérifier le quota journalier
        if not self._check_daily_quota():
            return {
                'success': False,
                'error': 'Daily quota exceeded',
                'error_type': 'quota_exceeded',
                'quota_stats': self.get_quota_stats()
            }

        if commodity not in self.COMMODITY_SYMBOLS:
            error_msg = f"Commodite {commodity} non supportee"
            self.logger.warning(f"[ALPHA_VANTAGE] {error_msg}")
            return self._handle_error(Exception(error_msg), f"get_commodity_price({commodity})")

        try:
            self._apply_rate_limit()
            self._increment_daily_count()  # Incrémenter le compteur journalier
            self._log_request('GET', f'?function={commodity}', {'interval': interval})

            params = {
                "function": commodity,
                "interval": interval,
                "apikey": self.config['api_key']
            }

            resp = self.session.get(self.BASE_URL, params=params, timeout=self.TIMEOUT_DEFAULT)
            data = resp.json()

            if "data" in data and data["data"]:
                result = {
                    "commodity": commodity,
                    "interval": interval,
                    "unit": data.get("unit", "USD"),
                    "latest_date": data["data"][0]["date"],
                    "latest_value": float(data["data"][0]["value"]),
                    "data_points": len(data["data"]),
                    "history": data["data"][:12]  # 12 derniers points
                }
                self._set_cache(cache_key, result, ttl=3600)
                return result
            elif "Note" in data:
                error = {
                    'success': False,
                    'error': data["Note"],
                    'error_type': 'rate_limit'
                }
                self.logger.warning("[ALPHA_VANTAGE] Limite API atteinte")
                return error
            else:
                error_msg = f"No data returned for {commodity}"
                self.logger.error(f"[ALPHA_VANTAGE] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_commodity_price({commodity})")

        except Exception as e:
            return self._handle_error(e, f"get_commodity_price({commodity})")

    def get_etf_quote(self, symbol: str) -> Optional[Dict]:
        """
        Recupere le cours d'un ETF

        Args:
            symbol: Symbole ETF (LIT, REMX, URA, etc.)

        Returns:
            Dict avec prix et variation
        """
        if not self.config.get('api_key'):
            error = {
                'success': False,
                'error': 'API key not configured',
                'error_type': 'config'
            }
            self.logger.error("[ALPHA_VANTAGE] Cle API non configuree")
            return error

        cache_key = f"etf_{symbol}"
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[ALPHA_VANTAGE] Cache hit: {cache_key}")
            return cached

        # Vérifier le quota journalier
        if not self._check_daily_quota():
            return {
                'success': False,
                'error': 'Daily quota exceeded',
                'error_type': 'quota_exceeded',
                'quota_stats': self.get_quota_stats()
            }

        try:
            self._apply_rate_limit()
            self._increment_daily_count()  # Incrémenter le compteur journalier
            self._log_request('GET', '?function=GLOBAL_QUOTE', {'symbol': symbol})

            params = {
                "function": "GLOBAL_QUOTE",
                "symbol": symbol,
                "apikey": self.config['api_key']
            }

            resp = self.session.get(self.BASE_URL, params=params, timeout=self.TIMEOUT_DEFAULT)
            data = resp.json()

            if "Global Quote" in data and data["Global Quote"]:
                quote = data["Global Quote"]
                result = {
                    "symbol": symbol,
                    "price": float(quote.get("05. price", 0)),
                    "change": float(quote.get("09. change", 0)),
                    "change_percent": quote.get("10. change percent", "0%"),
                    "volume": int(quote.get("06. volume", 0)),
                    "latest_trading_day": quote.get("07. latest trading day"),
                    "previous_close": float(quote.get("08. previous close", 0))
                }
                self._set_cache(cache_key, result, ttl=3600)
                return result
            elif "Note" in data:
                error = {
                    'success': False,
                    'error': "Rate limit reached",
                    'error_type': 'rate_limit'
                }
                self.logger.warning("[ALPHA_VANTAGE] Limite API atteinte")
                return error
            else:
                error_msg = f"No quote data for {symbol}"
                self.logger.error(f"[ALPHA_VANTAGE] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_etf_quote({symbol})")

        except Exception as e:
            return self._handle_error(e, f"get_etf_quote({symbol})")

    def get_material_price_proxy(self, material_code: str) -> Optional[Dict]:
        """
        Recupere un proxy de prix pour un materiau strategique

        Args:
            material_code: Code materiau (LITHIUM, NEODYMIUM, etc.)

        Returns:
            Dict avec prix proxy et source
        """
        material_code = material_code.upper()

        # D'abord essayer commodite directe
        if material_code in self.COMMODITY_SYMBOLS:
            data = self.get_commodity_price(material_code)
            if data and "error" not in data and data.get("latest_value"):
                return {
                    "material": material_code,
                    "source": "commodity",
                    "price": data["latest_value"],
                    "unit": data.get("unit", "USD"),
                    "date": data["latest_date"]
                }

        # Sinon utiliser ETF proxy
        if material_code in self.MATERIAL_ETFS:
            etf = self.MATERIAL_ETFS[material_code]
            data = self.get_etf_quote(etf)
            if data and "error" not in data and data.get("price"):
                return {
                    "material": material_code,
                    "source": f"etf_proxy:{etf}",
                    "price": data["price"],
                    "change_percent": data["change_percent"],
                    "date": data["latest_trading_day"]
                }

        error_msg = f"No data available for {material_code}"
        self.logger.error(f"[ALPHA_VANTAGE] {error_msg}")
        return self._handle_error(Exception(error_msg), f"get_material_price_proxy({material_code})")

    def get_exchange_rate(self, from_currency: str, to_currency: str = "USD") -> Optional[Dict]:
        """
        Recupere un taux de change

        Args:
            from_currency: Devise source (EUR, CNY, etc.)
            to_currency: Devise cible (USD par defaut)

        Returns:
            Dict avec taux de change
        """
        if not self.config.get('api_key'):
            error = {
                'success': False,
                'error': 'API key not configured',
                'error_type': 'config'
            }
            self.logger.error("[ALPHA_VANTAGE] Cle API non configuree")
            return error

        cache_key = f"fx_{from_currency}_{to_currency}"
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[ALPHA_VANTAGE] Cache hit: {cache_key}")
            return cached

        # Vérifier le quota journalier
        if not self._check_daily_quota():
            return {
                'success': False,
                'error': 'Daily quota exceeded',
                'error_type': 'quota_exceeded',
                'quota_stats': self.get_quota_stats()
            }

        try:
            self._apply_rate_limit()
            self._increment_daily_count()  # Incrémenter le compteur journalier
            self._log_request('GET', '?function=CURRENCY_EXCHANGE_RATE', {'from': from_currency, 'to': to_currency})

            params = {
                "function": "CURRENCY_EXCHANGE_RATE",
                "from_currency": from_currency,
                "to_currency": to_currency,
                "apikey": self.config['api_key']
            }

            resp = self.session.get(self.BASE_URL, params=params, timeout=self.TIMEOUT_DEFAULT)
            data = resp.json()

            if "Realtime Currency Exchange Rate" in data:
                rate_data = data["Realtime Currency Exchange Rate"]
                result = {
                    "from": from_currency,
                    "to": to_currency,
                    "rate": float(rate_data.get("5. Exchange Rate", 0)),
                    "last_refreshed": rate_data.get("6. Last Refreshed")
                }
                self._set_cache(cache_key, result, ttl=3600)
                return result
            else:
                error_msg = f"No FX data for {from_currency}/{to_currency}"
                self.logger.error(f"[ALPHA_VANTAGE] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_exchange_rate({from_currency}/{to_currency})")

        except Exception as e:
            return self._handle_error(e, f"get_exchange_rate({from_currency}/{to_currency})")

    # ============================================================================
    # MÉTHODES BATCH (Phase 3)
    # ============================================================================

    def get_commodities_prices_batch(self, commodities: List[str], interval: str = "monthly") -> Dict[str, Any]:
        """
        Récupère les prix de plusieurs commodités en utilisant BatchAPICaller.

        Args:
            commodities: Liste des codes commodités
            interval: daily, weekly, monthly

        Returns:
            Dict mapping commodity -> résultat de get_commodity_price
        """
        if not self.batch_caller or not BatchAPICaller:
            # Fallback: appels individuels
            self.logger.info(f"[ALPHA_VANTAGE] Fallback individuel pour {len(commodities)} commodités")
            results = {}
            for commodity in commodities:
                results[commodity] = self.get_commodity_price(commodity, interval)
            return results

        try:
            # Exécuter la méthode asynchrone
            return asyncio.run(self._get_commodities_prices_batch_async(commodities, interval))
        except Exception as e:
            self.logger.error(f"[ALPHA_VANTAGE] Erreur batch: {e}")
            # Fallback individuel
            results = {}
            for commodity in commodities:
                results[commodity] = self.get_commodity_price(commodity, interval)
            return results

    async def _get_commodities_prices_batch_async(self, commodities: List[str], interval: str = "monthly") -> Dict[str, Any]:
        """
        Version asynchrone de la récupération batch de commodités.
        """
        if not self.batch_caller:
            return {}

        # Préparer les requêtes batch
        requests = []
        for commodity in commodities:
            request = {
                'key': commodity,
                'commodity': commodity,
                'interval': interval,
                'request_type': 'commodity'
            }
            requests.append(request)

        # Créer la requête batch
        batch_request = BatchRequest(
            api_type='alpha_vantage',
            requests=requests,
            batch_key=f'alpha_vantage_commodities_batch_{len(commodities)}_{interval}'
        )

        # Exécuter le batch
        batch_result = await self.batch_caller.call_batch(batch_request)

        if not batch_result.success:
            self.logger.warning("[ALPHA_VANTAGE] Batch échoué, fallback individuel")
            return {}

        # Transformer les résultats bruts en format standard
        results = {}
        for commodity in commodities:
            raw_data = batch_result.data.get(commodity)
            if not raw_data:
                results[commodity] = None
                continue

            # Convertir le format batch en format standard
            results[commodity] = {
                "commodity": commodity,
                "interval": interval,
                "unit": raw_data.get("unit", "USD"),
                "latest_date": raw_data.get("latest_date"),
                "latest_value": raw_data.get("latest_value", 0),
                "data_points": raw_data.get("data_points", 0),
                "history": raw_data.get("history", []),
                "from_batch": True
            }

        self.logger.info(f"[ALPHA_VANTAGE] Batch traité: {len(results)} commodités")
        return results

    def get_etfs_quotes_batch(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Récupère les cours de plusieurs ETFs en utilisant BatchAPICaller.
        """
        if not self.batch_caller or not BatchAPICaller:
            self.logger.info(f"[ALPHA_VANTAGE] Fallback individuel pour {len(symbols)} ETFs")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_etf_quote(symbol)
            return results

        try:
            return asyncio.run(self._get_etfs_quotes_batch_async(symbols))
        except Exception as e:
            self.logger.error(f"[ALPHA_VANTAGE] Erreur batch ETFs: {e}")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_etf_quote(symbol)
            return results

    async def _get_etfs_quotes_batch_async(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Version asynchrone de la récupération batch d'ETFs.
        """
        if not self.batch_caller:
            return {}

        requests = []
        for symbol in symbols:
            request = {
                'key': symbol,
                'symbol': symbol,
                'request_type': 'etf'
            }
            requests.append(request)

        batch_request = BatchRequest(
            api_type='alpha_vantage',
            requests=requests,
            batch_key=f'alpha_vantage_etfs_batch_{len(symbols)}'
        )

        batch_result = await self.batch_caller.call_batch(batch_request)

        if not batch_result.success:
            self.logger.warning("[ALPHA_VANTAGE] Batch ETFs échoué")
            return {}

        results = {}
        for symbol in symbols:
            raw_data = batch_result.data.get(symbol)
            if not raw_data:
                results[symbol] = None
                continue

            results[symbol] = {
                'symbol': symbol,
                'price': raw_data.get('price', 0),
                'change_percent': raw_data.get('change_percent', 0),
                'volume': raw_data.get('volume', 0),
                'last_refreshed': raw_data.get('last_refreshed'),
                'from_batch': True
            }

        self.logger.info(f"[ALPHA_VANTAGE] Batch traité: {len(results)} ETFs")
        return results