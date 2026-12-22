"""
Alpha Vantage Connector pour FluxStrategiques
Donnees financieres: commodites, metaux, taux de change
API gratuite avec limite de 25 requetes/jour
"""

import os
import json
import requests
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
try:
    from ..optimized import BatchAPICaller, BatchRequest
except ImportError:
    BatchAPICaller = None
    BatchRequest = None

logger = logging.getLogger(__name__)


class AlphaVantageConnector:
    """Connecteur vers l'API Alpha Vantage"""

    BASE_URL = "https://www.alphavantage.co/query"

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

    # Produits chimiques de transformation — ETFs sectoriels proxy
    CHEMICAL_ETFS = {
        "UREA": "IYM",          # iShares US Basic Materials ETF (proxy engrais)
        "METHANOL": "XLB",      # Materials Select Sector SPDR (proxy chimie)
        "ETHYLENE": "XLB",      # Materials Select Sector SPDR (proxy pétrochimie)
        "PVC": "XLB",           # Materials Select Sector SPDR (proxy plastiques)
        "CAUSTIC_SODA": "IYM",  # iShares US Basic Materials ETF (proxy chimie lourde)
    }

    # Limite de requetes par jour (API gratuite)
    DAILY_QUOTA = 25
    QUOTA_WARNING_THRESHOLD = 20  # Avertir quand on atteint ce nombre

    def __init__(self, api_key: Optional[str] = None, cache_ttl: int = 14400,
                 batch_caller: Optional[BatchAPICaller] = None,
                 redis_client=None):
        """
        Initialise le connecteur Alpha Vantage

        Args:
            api_key: Cle API (defaut: variable d'environnement)
            cache_ttl: Duree de vie du cache en secondes (defaut 4h)
            batch_caller: Instance BatchAPICaller pour requetes groupees
            redis_client: Client Redis pour cache persistant et compteur quota

        Note: API gratuite limitee a 25 requetes/jour. Cache agressif recommande.
        """
        self.api_key = api_key or os.getenv("ALPHA_VANTAGE_API_KEY")
        self.cache = {}  # fallback mémoire
        self.cache_ttl = cache_ttl
        self.batch_caller = batch_caller
        self._rc = redis_client

        # Compteur de requetes quotidiennes (Redis-backed si disponible)
        self._request_count = 0
        self._request_date = datetime.now().date()
        if self._rc:
            self._sync_quota_from_redis()

        if not self.api_key:
            logger.warning("[ALPHA_VANTAGE] Cle API non configuree")
        else:
            if batch_caller:
                logger.info("[ALPHA_VANTAGE] Connecteur initialise avec BatchAPICaller")
            else:
                mode = "Redis" if self._rc else "mémoire"
                logger.info(f"[ALPHA_VANTAGE] Connecteur initialise (cache {mode})")
            logger.info(f"[ALPHA_VANTAGE] Quota: {self.DAILY_QUOTA} requetes/jour (cache TTL: {cache_ttl}s)")

    def _sync_quota_from_redis(self):
        """Synchronise le compteur de quota depuis Redis au démarrage."""
        if not self._rc:
            return
        try:
            val = self._rc.get('av:quota:count')
            date_str = self._rc.get('av:quota:date')
            today = datetime.now().strftime('%Y-%m-%d')
            if date_str == today and val:
                self._request_count = int(val)
                self._request_date = datetime.now().date()
                logger.info(f"[ALPHA_VANTAGE] Quota Redis sync: {self._request_count}/{self.DAILY_QUOTA}")
            else:
                self._request_count = 0
        except Exception:
            pass

    def _check_and_increment_quota(self) -> bool:
        """
        Verifie et incremente le compteur de quota.
        Retourne True si la requete peut etre effectuee, False sinon.
        Compteur persisté en Redis si disponible.
        """
        today = datetime.now().date()

        # Reset compteur si nouveau jour
        if today != self._request_date:
            self._request_count = 0
            self._request_date = today
            logger.info("[ALPHA_VANTAGE] Nouveau jour - compteur de quota reinitialise")

        # Verifier si quota depasse
        if self._request_count >= self.DAILY_QUOTA:
            logger.debug(f"[ALPHA_VANTAGE] Quota atteint ({self._request_count}/{self.DAILY_QUOTA}) - requete bloquee")
            return False

        # Avertissement si proche du quota
        if self._request_count >= self.QUOTA_WARNING_THRESHOLD:
            logger.warning(f"[ALPHA_VANTAGE] Quota presque atteint: {self._request_count}/{self.DAILY_QUOTA}")

        self._request_count += 1

        # Persister en Redis (TTL 25h pour couvrir le jour + marge)
        if self._rc:
            try:
                today_str = today.strftime('%Y-%m-%d')
                self._rc.setex('av:quota:count', 90000, str(self._request_count))
                self._rc.setex('av:quota:date', 90000, today_str)
            except Exception:
                pass

        return True

    def get_quota_status(self) -> Dict[str, Any]:
        """Retourne le statut du quota"""
        today = datetime.now().date()
        if today != self._request_date:
            return {'used': 0, 'remaining': self.DAILY_QUOTA, 'total': self.DAILY_QUOTA}
        return {
            'used': self._request_count,
            'remaining': max(0, self.DAILY_QUOTA - self._request_count),
            'total': self.DAILY_QUOTA
        }

    def _get_cached(self, cache_key: str) -> Optional[Any]:
        """Recupere une valeur du cache si valide (Redis puis mémoire)"""
        # Redis first
        if self._rc:
            try:
                val = self._rc.get(f'av:{cache_key}')
                if val:
                    return json.loads(val)
            except Exception:
                pass
        # Fallback mémoire
        if cache_key in self.cache:
            data, timestamp = self.cache[cache_key]
            if datetime.now() - timestamp < timedelta(seconds=self.cache_ttl):
                return data
        return None

    def _set_cache(self, cache_key: str, data: Any):
        """Stocke une valeur dans le cache (Redis + mémoire)"""
        self.cache[cache_key] = (data, datetime.now())
        if self._rc:
            try:
                self._rc.setex(
                    f'av:{cache_key}',
                    self.cache_ttl,
                    json.dumps(data, default=str, ensure_ascii=False)
                )
            except Exception:
                pass

    def get_commodity_price(self, commodity: str, interval: str = "monthly") -> Optional[Dict]:
        """
        Recupere les prix d'une commodite

        Args:
            commodity: Code commodite (COPPER, ALUMINUM, WTI, etc.)
            interval: daily, weekly, monthly

        Returns:
            Dict avec prix et metadata
        """
        if not self.api_key:
            return None

        commodity = commodity.upper()
        cache_key = f"commodity_{commodity}_{interval}"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        if commodity not in self.COMMODITY_SYMBOLS:
            logger.warning(f"[ALPHA_VANTAGE] Commodite {commodity} non supportee")
            return None

        try:
            # Verifier quota avant requete
            if not self._check_and_increment_quota():
                return {"error": "quota_exceeded", "message": "Quota journalier Alpha Vantage depasse (25/jour)"}

            params = {
                "function": commodity,
                "interval": interval,
                "apikey": self.api_key
            }

            resp = requests.get(self.BASE_URL, params=params, timeout=10)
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
                self._set_cache(cache_key, result)
                return result
            elif "Note" in data:
                logger.warning("[ALPHA_VANTAGE] Limite API atteinte")
                return {"error": "rate_limit", "message": data["Note"]}
            else:
                return None

        except Exception as e:
            logger.error(f"[ALPHA_VANTAGE] Erreur {commodity}: {e}")
            return None

    def get_etf_quote(self, symbol: str) -> Optional[Dict]:
        """
        Recupere le cours d'un ETF

        Args:
            symbol: Symbole ETF (LIT, REMX, URA, etc.)

        Returns:
            Dict avec prix et variation
        """
        if not self.api_key:
            return None

        cache_key = f"etf_{symbol}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            # Verifier quota avant requete
            if not self._check_and_increment_quota():
                return {"error": "quota_exceeded", "message": "Quota journalier Alpha Vantage depasse (25/jour)"}

            params = {
                "function": "GLOBAL_QUOTE",
                "symbol": symbol,
                "apikey": self.api_key
            }

            resp = requests.get(self.BASE_URL, params=params, timeout=10)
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
                self._set_cache(cache_key, result)
                return result
            elif "Note" in data:
                return {"error": "rate_limit"}
            else:
                return None

        except Exception as e:
            logger.error(f"[ALPHA_VANTAGE] Erreur ETF {symbol}: {e}")
            return None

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
            if data and "error" not in data:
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
            if data and "error" not in data:
                return {
                    "material": material_code,
                    "source": f"etf_proxy:{etf}",
                    "price": data["price"],
                    "change_percent": data["change_percent"],
                    "date": data["latest_trading_day"]
                }

        return None

    def get_chemical_price_proxy(self, chemical_code: str) -> Optional[Dict]:
        """
        Recupere un proxy de prix pour un produit chimique de transformation
        via ETF sectoriel.

        Args:
            chemical_code: Code produit (UREA, METHANOL, ETHYLENE, PVC, CAUSTIC_SODA)
        """
        chemical_code = chemical_code.upper()
        if chemical_code not in self.CHEMICAL_ETFS:
            logger.debug(f"[ALPHA_VANTAGE] Produit chimique {chemical_code} non mappé")
            return None

        etf = self.CHEMICAL_ETFS[chemical_code]
        data = self.get_etf_quote(etf)
        if data and "error" not in data:
            return {
                "chemical": chemical_code,
                "source": f"etf_proxy:{etf}",
                "price": data["price"],
                "change_percent": data["change_percent"],
                "date": data["latest_trading_day"],
                "note": f"Proxy via {etf} — pas de prix spot direct"
            }
        return None

    def get_exchange_rate(self, from_currency: str, to_currency: str = "USD") -> Optional[Dict]:
        """
        Recupere un taux de change

        Args:
            from_currency: Devise source (EUR, CNY, etc.)
            to_currency: Devise cible (USD par defaut)

        Returns:
            Dict avec taux de change
        """
        if not self.api_key:
            return None

        cache_key = f"fx_{from_currency}_{to_currency}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            # Verifier quota avant requete
            if not self._check_and_increment_quota():
                return {"error": "quota_exceeded", "message": "Quota journalier Alpha Vantage depasse (25/jour)"}

            params = {
                "function": "CURRENCY_EXCHANGE_RATE",
                "from_currency": from_currency,
                "to_currency": to_currency,
                "apikey": self.api_key
            }

            resp = requests.get(self.BASE_URL, params=params, timeout=10)
            data = resp.json()

            if "Realtime Currency Exchange Rate" in data:
                rate_data = data["Realtime Currency Exchange Rate"]
                result = {
                    "from": from_currency,
                    "to": to_currency,
                    "rate": float(rate_data.get("5. Exchange Rate", 0)),
                    "last_refreshed": rate_data.get("6. Last Refreshed")
                }
                self._set_cache(cache_key, result)
                return result
            else:
                return None

        except Exception as e:
            logger.error(f"[ALPHA_VANTAGE] Erreur FX {from_currency}/{to_currency}: {e}")
            return None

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
            logger.info(f"[ALPHA_VANTAGE] Fallback individuel pour {len(commodities)} commodités")
            results = {}
            for commodity in commodities:
                results[commodity] = self.get_commodity_price(commodity, interval)
            return results

        try:
            # Exécuter la méthode asynchrone
            return asyncio.run(self._get_commodities_prices_batch_async(commodities, interval))
        except Exception as e:
            logger.error(f"[ALPHA_VANTAGE] Erreur batch: {e}")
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
            logger.warning("[ALPHA_VANTAGE] Batch échoué, fallback individuel")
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

        logger.info(f"[ALPHA_VANTAGE] Batch traité: {len(results)} commodités")
        return results

    def get_etfs_quotes_batch(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Récupère les cours de plusieurs ETFs en utilisant BatchAPICaller.
        """
        if not self.batch_caller or not BatchAPICaller:
            logger.info(f"[ALPHA_VANTAGE] Fallback individuel pour {len(symbols)} ETFs")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_etf_quote(symbol)
            return results

        try:
            return asyncio.run(self._get_etfs_quotes_batch_async(symbols))
        except Exception as e:
            logger.error(f"[ALPHA_VANTAGE] Erreur batch ETFs: {e}")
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
            logger.warning("[ALPHA_VANTAGE] Batch ETFs échoué")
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

        logger.info(f"[ALPHA_VANTAGE] Batch traité: {len(results)} ETFs")
        return results


# Export global
window_AlphaVantageConnector = AlphaVantageConnector
