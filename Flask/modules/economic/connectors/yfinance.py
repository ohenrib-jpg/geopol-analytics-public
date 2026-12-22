"""
YFinance Connector pour données financières en temps réel
Sources: Yahoo Finance API via yfinance library
- Indices boursiers
- Matériaux stratégiques (commodités + actions)
- Actions tech
- Taux de change
"""

import logging
import yfinance as yf
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import time
import asyncio
from Flask.modules.core.shared.connectors import ConnectorBase
from Flask.modules.economic.services.yf_last_bar import bar_date, newest

try:
    from ...optimized import BatchAPICaller, BatchRequest
except ImportError:
    BatchAPICaller = None
    BatchRequest = None

logger = logging.getLogger(__name__)


def price_round(value: float) -> float:
    """Arrondi d'un cours selon sa grandeur. Deux décimales pour tout effaçaient les mouvements des devises et des actifs
    à petit prix (EUR/USD 1,1234 publié 1,12 : 0,9 % d'écart, stops et évaluations faussés, audit du 21/10/2026)."""
    magnitude = abs(value)
    return round(value, 2 if magnitude >= 100 else 4 if magnitude >= 1 else 6)


class YFinanceConnector(ConnectorBase):
    """Connecteur pour yFinance avec données matériaux stratégiques"""

    CONNECTOR_NAME = 'yfinance'
    BASE_URL = "https://query1.finance.yahoo.com"
    REQUIRED_CONFIG = []  # Pas de clé API requise pour yfinance
    TIMEOUT_DEFAULT = 15

    # Indices surveillés
    TRACKED_INDICES = {
        '^FCHI': {'name': 'CAC 40', 'country': 'France', 'region': 'Europe'},
        '^GDAXI': {'name': 'DAX', 'country': 'Allemagne', 'region': 'Europe'},
        '^FTSE': {'name': 'FTSE 100', 'country': 'Royaume-Uni', 'region': 'Europe'},
        '^GSPC': {'name': 'S&P 500', 'country': 'Etats-Unis', 'region': 'Amerique'},
        '^DJI': {'name': 'Dow Jones', 'country': 'Etats-Unis', 'region': 'Amerique'},
        '^IXIC': {'name': 'NASDAQ', 'country': 'Etats-Unis', 'region': 'Amerique'},
        '^N225': {'name': 'Nikkei 225', 'country': 'Japon', 'region': 'Asie'},
        '000001.SS': {'name': 'Shanghai Composite', 'country': 'Chine', 'region': 'Asie'},
        '000300.SS': {'name': 'CSI 300', 'country': 'Chine', 'region': 'Asie'},
        '399001.SZ': {'name': 'Shenzhen Component', 'country': 'Chine', 'region': 'Asie'},
        '^HSI': {'name': 'Hang Seng', 'country': 'Hong Kong', 'region': 'Asie'},
        # Devises
        'EURUSD=X': {'name': 'EUR/USD', 'country': 'Global', 'region': 'Forex'},
        'EURGBP=X': {'name': 'EUR/GBP', 'country': 'Global', 'region': 'Forex'},
        'EURJPY=X': {'name': 'EUR/JPY', 'country': 'Global', 'region': 'Forex'},
        # Cryptomonnaies
        'BTC-USD': {'name': 'Bitcoin', 'country': 'Global', 'region': 'Crypto'},
        'ETH-USD': {'name': 'Ethereum', 'country': 'Global', 'region': 'Crypto'},
        'BNB-USD': {'name': 'Binance Coin', 'country': 'Global', 'region': 'Crypto'},
        'XRP-USD': {'name': 'Ripple', 'country': 'Global', 'region': 'Crypto'},
        'ADA-USD': {'name': 'Cardano', 'country': 'Global', 'region': 'Crypto'},
        'SOL-USD': {'name': 'Solana', 'country': 'Global', 'region': 'Crypto'},
        'DOT-USD': {'name': 'Polkadot', 'country': 'Global', 'region': 'Crypto'}
    }

    # Matériaux stratégiques - Commodités
    STRATEGIC_COMMODITIES = {
        # Métaux précieux
        'GC=F': {'name': 'Or', 'unit': 'USD/oz', 'category': 'Métaux précieux'},
        'SI=F': {'name': 'Argent', 'unit': 'USD/oz', 'category': 'Métaux précieux'},
        'PL=F': {'name': 'Platine', 'unit': 'USD/oz', 'category': 'Métaux précieux'},
        'PA=F': {'name': 'Palladium', 'unit': 'USD/oz', 'category': 'Métaux précieux'},
        # Métaux industriels
        'HG=F': {'name': 'Cuivre', 'unit': 'USD/lb', 'category': 'Métaux industriels'},
        # NI=F (Nickel LME) délisté sur Yahoo Finance depuis 2024 — retiré
        # Énergie
        'CL=F': {'name': 'Pétrole WTI', 'unit': 'USD/barrel', 'category': 'Énergie'},
        'BZ=F': {'name': 'Pétrole Brent', 'unit': 'USD/barrel', 'category': 'Énergie'},
        'NG=F': {'name': 'Gaz naturel', 'unit': 'USD/MMBtu', 'category': 'Énergie'},
        'URA': {'name': 'Uranium ETF', 'unit': 'USD/share', 'category': 'Énergie'},
        # Terres rares & Batteries
        'LIT': {'name': 'Lithium ETF', 'unit': 'USD', 'category': 'Terres rares & Batteries'},
        'REMX': {'name': 'Terres rares ETF', 'unit': 'USD', 'category': 'Terres rares & Batteries'},
        'BATT': {'name': 'Battery Metals ETF', 'unit': 'USD', 'category': 'Terres rares & Batteries'},
        'COPX': {'name': 'Copper Miners ETF', 'unit': 'USD', 'category': 'Terres rares & Batteries'},
        # Agricole - Céréales (CBOT)
        'ZW=F': {'name': 'Blé', 'unit': 'USD/bushel', 'category': 'Agricole'},
        'ZC=F': {'name': 'Maïs', 'unit': 'USD/bushel', 'category': 'Agricole'},
        'ZS=F': {'name': 'Soja', 'unit': 'USD/bushel', 'category': 'Agricole'},
        'ZO=F': {'name': 'Avoine', 'unit': 'USD/bushel', 'category': 'Agricole'},
        'KE=F': {'name': "Blé d'hiver (Kansas)", 'unit': 'USD/bushel', 'category': 'Agricole'},
        'ZM=F': {'name': 'Tourteau de soja', 'unit': 'USD/short ton', 'category': 'Agricole'},
        'ZL=F': {'name': 'Huile de soja', 'unit': 'USD/lb', 'category': 'Agricole'},
        # Agricole - Softs (ICE/CBOT)
        'CC=F': {'name': 'Cacao', 'unit': 'USD/metric ton', 'category': 'Agricole'},
        'KC=F': {'name': 'Café Arabica', 'unit': 'USD/lb', 'category': 'Agricole'},
        'CT=F': {'name': 'Coton', 'unit': 'USD/lb', 'category': 'Agricole'},
        'SB=F': {'name': 'Sucre #11', 'unit': 'USD/lb', 'category': 'Agricole'},
        'OJ=F': {'name': 'Jus d\'orange', 'unit': 'USD/lb', 'category': 'Agricole'},
        # LBS=F (Lumber) délisté sur Yahoo Finance depuis 2024 — retiré
    }

    # Entreprises matériaux stratégiques
    STRATEGIC_STOCKS = {
        'MP': {'name': 'MP Materials (Terres rares USA)', 'country': 'USA'},
        'LYSDY': {'name': 'Lynas Rare Earths', 'country': 'Australie'},
        'ALB': {'name': 'Albemarle (Lithium)', 'country': 'USA'},
        'SQM': {'name': 'SQM (Lithium Chili)', 'country': 'Chili'},
        'TSM': {'name': 'TSMC (Semiconducteurs)', 'country': 'Taiwan'},
        'ASML': {'name': 'ASML (Semiconducteurs)', 'country': 'Pays-Bas'},
        'NVDA': {'name': 'NVIDIA (GPU/AI)', 'country': 'USA'},
        'INTC': {'name': 'Intel (Semiconducteurs)', 'country': 'USA'}
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """Initialise le connecteur yFinance"""
        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        self.batch_caller = None  # Initialisé si BatchAPICaller disponible
        self.logger.info("[YFINANCE] Connecteur initialisé")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API yFinance"""
        try:
            # Tester avec un indice connu
            result = self.get_index_data('^GSPC')
            return result.get('success', False)
        except Exception as e:
            self.logger.error(f"[YFINANCE] Erreur test connexion: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        return {
            'status': 'healthy' if self.test_connection() else 'unhealthy',
            'service': 'Yahoo Finance',
            'base_url': self.BASE_URL,
            'indices_count': len(self.TRACKED_INDICES),
            'commodities_count': len(self.STRATEGIC_COMMODITIES),
            'stocks_count': len(self.STRATEGIC_STOCKS)
        }

    # ========================================================================
    # BATCH FETCH — 1 requete HTTP pour N symboles via yf.download()
    # ========================================================================

    def batch_fetch_prices(self, symbols: List[str] = None,
                           include_indices: bool = True,
                           include_commodities: bool = True,
                           include_stocks: bool = True,
                           extra_symbols: List[str] = None) -> Dict[str, Dict[str, Any]]:
        """
        Recupere les prix de N symboles en 1 seule requete HTTP via yf.download().
        Peuple le cache individuel de chaque symbole (cle yfinance_any_{symbol}).

        Args:
            symbols: Liste explicite de symboles (prioritaire sur include_*)
            include_indices: Inclure TRACKED_INDICES
            include_commodities: Inclure STRATEGIC_COMMODITIES
            include_stocks: Inclure STRATEGIC_STOCKS
            extra_symbols: Symboles supplementaires a ajouter

        Returns:
            Dict {symbol: {success, current_price, change_percent, ...}}
        """
        if symbols is None:
            symbols = []
            if include_indices:
                symbols.extend(self.TRACKED_INDICES.keys())
            if include_commodities:
                symbols.extend(self.STRATEGIC_COMMODITIES.keys())
            if include_stocks:
                symbols.extend(self.STRATEGIC_STOCKS.keys())
        if extra_symbols:
            symbols.extend(extra_symbols)

        # Dedup
        symbols = list(dict.fromkeys(symbols))
        if not symbols:
            return {}

        self.logger.info(f"[YFINANCE] Batch fetch: {len(symbols)} symboles en 1 requete")
        self._apply_rate_limit()
        self._log_request('GET', '/batch/download', {'count': len(symbols)})

        results = {}
        try:
            # yf.download() fait 1 seule requete HTTP pour tous les symboles
            df = yf.download(symbols, period='5d', group_by='ticker',
                             threads=False, progress=False)

            if df is None or df.empty:
                self.logger.warning("[YFINANCE] Batch download: DataFrame vide")
                return {}

            now_iso = datetime.now().isoformat()
            single_ticker = len(symbols) == 1

            for symbol in symbols:
                try:
                    # yf.download multi-ticker: df[symbol]['Close']
                    # yf.download single-ticker: df['Close']
                    if single_ticker:
                        close_series = df['Close'].dropna()
                    else:
                        if symbol not in df.columns.get_level_values(0):
                            continue
                        close_series = df[symbol]['Close'].dropna()

                    if close_series.empty or len(close_series) < 2:
                        continue

                    current_price = float(close_series.iloc[-1])
                    previous_price = float(close_series.iloc[-2])
                    if previous_price == 0:
                        continue

                    change_percent = round(
                        (current_price - previous_price) / previous_price * 100, 2
                    )
                    # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
                    as_of, current_price, change_percent = newest(
                        symbol, bar_date(close_series), current_price, change_percent)

                    # Resoudre le nom depuis les catalogues
                    name = symbol
                    meta = {}
                    for catalog_name, catalog in [
                        ('index', self.TRACKED_INDICES),
                        ('commodity', self.STRATEGIC_COMMODITIES),
                        ('stock', self.STRATEGIC_STOCKS),
                    ]:
                        if symbol in catalog:
                            entry = catalog[symbol]
                            name = entry.get('name', symbol)
                            meta = entry
                            break

                    result = {
                        'success': True,
                        'symbol': symbol,
                        'name': name,
                        'current_price': price_round(current_price),
                        'change_percent': change_percent,
                        'as_of': as_of,
                        'trend': 'up' if change_percent > 0 else (
                            'down' if change_percent < 0 else 'stable'),
                        'timestamp': now_iso,
                        'source': 'Yahoo Finance',
                        'data_source': {
                            'type': 'real_api',
                            'api': 'Yahoo Finance (yfinance batch)',
                            'symbol': symbol,
                            'confidence': 'high',
                            'last_update': now_iso
                        }
                    }

                    # Enrichir avec les metadonnees du catalogue
                    if 'country' in meta:
                        result['country'] = meta['country']
                    if 'region' in meta:
                        result['region'] = meta['region']
                    if 'unit' in meta:
                        result['unit'] = meta['unit']
                    if 'category' in meta:
                        result['category'] = meta['category']

                    results[symbol] = result

                    # Ecrire dans le cache individuel (meme cle que get_any_symbol_price)
                    self._set_cache(f"yfinance_any_{symbol}", result, ttl=1800)
                    # Aussi dans les caches specifiques pour compatibilite
                    if symbol in self.TRACKED_INDICES:
                        self._set_cache(f"yfinance_index_{symbol}", result, ttl=1800)
                    elif symbol in self.STRATEGIC_COMMODITIES:
                        self._set_cache(f"yfinance_commodity_{symbol}", result, ttl=1800)
                    elif symbol in self.STRATEGIC_STOCKS:
                        self._set_cache(f"yfinance_stock_{symbol}", result, ttl=1800)

                except Exception as e:
                    self.logger.debug(f"[YFINANCE] Batch parse {symbol}: {e}")
                    continue

        except Exception as e:
            self.logger.error(f"[YFINANCE] Batch download error: {e}", exc_info=True)

        self.logger.info(
            f"[OK] [YFINANCE] Batch: {len(results)}/{len(symbols)} symboles recuperes"
        )
        return results

    def get_index_data(self, symbol: str) -> Dict[str, Any]:
        """Récupère les données d'un indice avec badge de source"""
        cache_key = f"yfinance_index_{symbol}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[YFINANCE] Cache hit: {cache_key}")
            return cached

        try:
            self.logger.debug(f"[YFINANCE] get_index_data: symbol={symbol}, TRACKED_INDICES keys: {list(self.TRACKED_INDICES.keys())}")
            if symbol not in self.TRACKED_INDICES:
                # Tentative de récupération via méthode générique
                self.logger.warning(f"[YFINANCE] Symbole {symbol} non dans TRACKED_INDICES, tentative via get_any_symbol_price")
                return self.get_any_symbol_price(symbol)
                # Note: get_any_symbol_price retourne un format similaire mais sans infos country/region
                # Si nécessaire, on pourrait adapter

            self._apply_rate_limit()
            self._log_request('GET', f'/v8/finance/chart/{symbol}', {})

            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")

            if hist is None or hist.empty:
                return self._handle_error(Exception("Données indisponibles"), f"get_index_data({symbol})")

            if len(hist) >= 2:
                current_price = float(hist['Close'].iloc[-1])
                previous_price = float(hist['Close'].iloc[-2])
                change_percent = ((current_price - previous_price) / previous_price * 100) if previous_price != 0 else 0.0
                # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
                as_of, current_price, change_percent = newest(symbol, bar_date(hist), current_price, change_percent)

                result = {
                    'success': True,
                    'symbol': symbol,
                    'name': self.TRACKED_INDICES[symbol]['name'],
                    'current_price': price_round(current_price),
                    'change_percent': round(change_percent, 2),
                    'as_of': as_of,
                    'trend': 'up' if change_percent > 0 else 'down',
                    'timestamp': datetime.now().isoformat(),
                    'source': 'Yahoo Finance',
                    'country': self.TRACKED_INDICES[symbol]['country'],
                    'region': self.TRACKED_INDICES[symbol]['region'],
                    'data_source': {
                        'type': 'real_api',
                        'api': 'Yahoo Finance (yfinance)',
                        'symbol': symbol,
                        'confidence': 'high',
                        'last_update': datetime.now().isoformat()
                    }
                }

                # Mettre en cache pour 5 minutes
                self._set_cache(cache_key, result, ttl=1800)
                return result

            error_msg = "Données insuffisantes"
            self.logger.error(f"[YFINANCE] {error_msg} pour {symbol}")
            return self._handle_error(Exception(error_msg), f"get_index_data({symbol})")

        except Exception as e:
            return self._handle_error(e, f"get_index_data({symbol})")

    def get_commodity_data(self, symbol: str) -> Dict[str, Any]:
        """Récupère les données d'une commodité (matériaux stratégiques)"""
        cache_key = f"yfinance_commodity_{symbol}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[YFINANCE] Cache hit: {cache_key}")
            return cached

        try:
            if symbol not in self.STRATEGIC_COMMODITIES:
                error_msg = f"Commodité {symbol} non supportée"
                self.logger.error(f"[YFINANCE] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_commodity_data({symbol})")

            self._apply_rate_limit()
            self._log_request('GET', f'/v8/finance/chart/{symbol}', {})

            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")

            if hist is None or hist.empty:
                return self._handle_error(Exception("Données indisponibles"), f"get_commodity_data({symbol})")

            if len(hist) >= 2:
                current_price = float(hist['Close'].iloc[-1])
                previous_price = float(hist['Close'].iloc[-2])
                change_percent = ((current_price - previous_price) / previous_price * 100) if previous_price != 0 else 0.0
                # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
                as_of, current_price, change_percent = newest(symbol, bar_date(hist), current_price, change_percent)

                commodity_info = self.STRATEGIC_COMMODITIES[symbol]

                result = {
                    'success': True,
                    'symbol': symbol,
                    'name': commodity_info['name'],
                    'current_price': price_round(current_price),
                    'change_percent': round(change_percent, 2),
                    'as_of': as_of,
                    'trend': 'up' if change_percent > 0 else 'down',
                    'unit': commodity_info['unit'],
                    'category': commodity_info['category'],
                    'timestamp': datetime.now().isoformat(),
                    'source': 'Yahoo Finance',
                    'data_source': {
                        'type': 'real_api',
                        'api': 'Yahoo Finance (yfinance)',
                        'symbol': symbol,
                        'confidence': 'high',
                        'last_update': datetime.now().isoformat()
                    }
                }

                # Mettre en cache pour 5 minutes
                self._set_cache(cache_key, result, ttl=1800)
                return result

            error_msg = "Données insuffisantes"
            self.logger.error(f"[YFINANCE] {error_msg} pour {symbol}")
            return self._handle_error(Exception(error_msg), f"get_commodity_data({symbol})")

        except Exception as e:
            return self._handle_error(e, f"get_commodity_data({symbol})")

    def get_strategic_stock_data(self, symbol: str) -> Dict[str, Any]:
        """Récupère les données d'une action matériau stratégique"""
        cache_key = f"yfinance_stock_{symbol}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[YFINANCE] Cache hit: {cache_key}")
            return cached

        try:
            if symbol not in self.STRATEGIC_STOCKS:
                error_msg = f"Action {symbol} non supportée"
                self.logger.error(f"[YFINANCE] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_strategic_stock_data({symbol})")

            self._apply_rate_limit()
            self._log_request('GET', f'/v8/finance/chart/{symbol}', {})

            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")

            if hist is None or hist.empty:
                return self._handle_error(Exception("Données indisponibles"), f"get_strategic_stock_data({symbol})")

            if len(hist) >= 2:
                current_price = float(hist['Close'].iloc[-1])
                previous_price = float(hist['Close'].iloc[-2])
                change_percent = ((current_price - previous_price) / previous_price * 100) if previous_price != 0 else 0.0
                # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
                as_of, current_price, change_percent = newest(symbol, bar_date(hist), current_price, change_percent)

                stock_info = self.STRATEGIC_STOCKS[symbol]

                result = {
                    'success': True,
                    'symbol': symbol,
                    'name': stock_info['name'],
                    'current_price': price_round(current_price),
                    'change_percent': round(change_percent, 2),
                    'as_of': as_of,
                    'trend': 'up' if change_percent > 0 else 'down',
                    'country': stock_info['country'],
                    'timestamp': datetime.now().isoformat(),
                    'source': 'Yahoo Finance',
                    'data_source': {
                        'type': 'real_api',
                        'api': 'Yahoo Finance (yfinance)',
                        'symbol': symbol,
                        'confidence': 'high',
                        'last_update': datetime.now().isoformat()
                    }
                }

                # Mettre en cache pour 5 minutes
                self._set_cache(cache_key, result, ttl=1800)
                return result

            error_msg = "Données insuffisantes"
            self.logger.error(f"[YFINANCE] {error_msg} pour {symbol}")
            return self._handle_error(Exception(error_msg), f"get_strategic_stock_data({symbol})")

        except Exception as e:
            return self._handle_error(e, f"get_strategic_stock_data({symbol})")

    def get_any_symbol_price(self, symbol: str) -> Dict[str, Any]:
        """
        Récupère le prix actuel d'un symbole quelconque (ETF, action, indice, future)
        sans restriction de whitelist.
        """
        cache_key = f"yfinance_any_{symbol}"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/v8/finance/chart/{symbol}', {})

            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="5d")

            if hist is None or hist.empty or 'Close' not in hist.columns:
                return {'success': False, 'error': f'Aucune donnée pour {symbol}'}

            # Filtrer les NaN avant d'indexer
            close_series = hist['Close'].dropna()
            if close_series.empty:
                return {'success': False, 'error': f'Prix indisponible pour {symbol}'}

            try:
                last_close = close_series.iloc[-1]
            except (IndexError, TypeError):
                return {'success': False, 'error': f'Prix indisponible pour {symbol}'}
            if last_close is None or (isinstance(last_close, float) and last_close != last_close):  # NaN check
                return {'success': False, 'error': f'Prix indisponible pour {symbol}'}

            try:
                current_price = float(last_close)
            except (ValueError, TypeError):
                return {'success': False, 'error': f'Prix non valide pour {symbol}'}

            if len(close_series) >= 2:
                try:
                    previous_price = float(close_series.iloc[-2])
                    change_percent = round(((current_price - previous_price) / previous_price * 100) if previous_price != 0 else 0.0, 2)
                except (ValueError, TypeError, IndexError):
                    change_percent = 0.0
            else:
                change_percent = 0.0
            # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
            as_of, current_price, change_percent = newest(
                symbol, bar_date(close_series), current_price, change_percent)

            # Résoudre le nom depuis les catalogues connus
            name = symbol
            for catalog in (self.TRACKED_INDICES, self.STRATEGIC_COMMODITIES, self.STRATEGIC_STOCKS):
                if symbol in catalog:
                    entry = catalog[symbol]
                    name = entry.get('name', symbol)
                    break

            result = {
                'success': True,
                'symbol': symbol,
                'name': name,
                'current_price': price_round(current_price),
                'change_percent': change_percent,
                'as_of': as_of,
                'trend': 'up' if change_percent > 0 else ('down' if change_percent < 0 else 'stable'),
                'timestamp': datetime.now().isoformat(),
                'source': 'Yahoo Finance',
                'data_source': {
                    'type': 'real_api',
                    'api': 'Yahoo Finance (yfinance)',
                    'symbol': symbol,
                    'confidence': 'high',
                    'last_update': datetime.now().isoformat()
                }
            }

            self._set_cache(cache_key, result, ttl=1800)
            return result

        except Exception as e:
            self.logger.error(f"[YFINANCE] Erreur get_any_symbol_price({symbol}): {e}")
            return {'success': False, 'error': str(e)}

    def get_all_strategic_materials(self) -> Dict[str, Any]:
        """Récupère toutes les données des matériaux stratégiques"""
        self.logger.info("[YFINANCE] Récupération matériaux stratégiques complets")

        commodities = {}
        stocks = {}

        # Récupérer toutes les commodités
        for symbol in self.STRATEGIC_COMMODITIES.keys():
            data = self.get_commodity_data(symbol)
            if data.get('success'):
                commodities[symbol] = data
            time.sleep(0.1)  # Rate limiting

        # Récupérer toutes les actions
        for symbol in self.STRATEGIC_STOCKS.keys():
            data = self.get_strategic_stock_data(symbol)
            if data.get('success'):
                stocks[symbol] = data
            time.sleep(0.1)  # Rate limiting

        result = {
            'success': True,
            'commodities': commodities,
            'stocks': stocks,
            'stats': {
                'commodities_count': len(commodities),
                'stocks_count': len(stocks),
                'total': len(commodities) + len(stocks)
            },
            'timestamp': datetime.now().isoformat(),
            'data_source': {
                'type': 'real_api',
                'api': 'Yahoo Finance (yfinance)',
                'confidence': 'high',
                'last_update': datetime.now().isoformat()
            }
        }

        # Mettre en cache pour 10 minutes
        self._set_cache("yfinance_all_materials", result, ttl=3600)
        return result

    def get_all_indices(self) -> Dict[str, Any]:
        """Récupère tous les indices"""
        results = {}
        success_count = 0

        for symbol, info in self.TRACKED_INDICES.items():
            data = self.get_index_data(symbol)
            if data.get('success'):
                results[symbol] = data
                success_count += 1
            time.sleep(0.1)  # Rate limiting

        return {
            'success': success_count > 0,
            'indices': results,
            'timestamp': datetime.now().isoformat(),
            'stats': {
                'total': len(self.TRACKED_INDICES),
                'successful': success_count,
                'failed': len(self.TRACKED_INDICES) - success_count
            }
        }

    def get_historical_data(self, symbol: str, period: str = '6mo', start_date: str = None, end_date: str = None, timeout: int = 15, interval: str = '1d') -> Dict[str, Any]:
        """
        Données historiques avec support timeout

        Args:
            symbol: Symbole du ticker
            period: Période (ex: '6mo', '1y') - ignoré si start_date et end_date fournis
            start_date: Date de début (format 'YYYY-MM-DD')
            end_date: Date de fin (format 'YYYY-MM-DD')
            timeout: Timeout en secondes (défaut: 10s)
            interval: Intervalle ('1d' daily, '1wk' weekly, '1mo' monthly)
        """
        cache_key = f"yfinance_historical_{symbol}_{period}_{start_date}_{end_date}_{interval}"

        # Vérifier le cache
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[YFINANCE] Cache hit: {cache_key}")
            return cached

        import concurrent.futures

        def _fetch_data():
            ticker = yf.Ticker(symbol)

            # Utiliser start_date/end_date si fournis, sinon period
            if start_date and end_date:
                hist = ticker.history(start=start_date, end=end_date, interval=interval)
            else:
                hist = ticker.history(period=period, interval=interval)

            if hist.empty:
                return None

            data = []
            for date, row in hist.iterrows():
                data.append({
                    'date': date.strftime('%Y-%m-%d'),
                    'open': price_round(float(row['Open'])) if 'Open' in row else 0,
                    'high': price_round(float(row['High'])) if 'High' in row else 0,
                    'low': price_round(float(row['Low'])) if 'Low' in row else 0,
                    'close': price_round(float(row['Close'])) if 'Close' in row else 0,
                    'volume': int(row['Volume']) if 'Volume' in row else 0
                })

            return data

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/v8/finance/chart/{symbol}', {'period': period})

            # Exécuter avec timeout. Le délai est tenu : à son expiration, l'appel bloqué finit en arrière-plan et
            # sa réponse est ignorée. Le bloc « with » d'avant attendait sa fin à la sortie (shutdown(wait=True)) :
            # 5 à 16 minutes pour un délai de 15 s (relevé A10 du 12/12/2026, addendum 145).
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(_fetch_data)
                try:
                    data = future.result(timeout=timeout)

                    if data is None:
                        error_msg = "Aucune donnée historique disponible"
                        self.logger.error(f"[YFINANCE] {error_msg} pour {symbol}")
                        return self._handle_error(Exception(error_msg), f"get_historical_data({symbol})")

                    # Nom du symbole (essayer de le récupérer du catalogue)
                    symbol_name = symbol
                    if symbol in self.TRACKED_INDICES:
                        symbol_name = self.TRACKED_INDICES[symbol]['name']
                    elif symbol in self.STRATEGIC_COMMODITIES:
                        symbol_name = self.STRATEGIC_COMMODITIES[symbol]['name']
                    elif symbol in self.STRATEGIC_STOCKS:
                        symbol_name = self.STRATEGIC_STOCKS[symbol]['name']

                    result = {
                        'success': True,
                        'symbol': symbol,
                        'name': symbol_name,
                        'period': f"{start_date} to {end_date}" if start_date and end_date else period,
                        'data': data,
                        'records': len(data)
                    }

                    # Mettre en cache pour 1 heure
                    self._set_cache(cache_key, result, ttl=3600)
                    return result

                except concurrent.futures.TimeoutError:
                    error_msg = f"Timeout après {timeout}s"
                    self.logger.warning(f"[YFINANCE] {error_msg} pour {symbol}")
                    return self._handle_error(concurrent.futures.TimeoutError(error_msg), f"get_historical_data({symbol})")
            finally:
                executor.shutdown(wait=False)

        except Exception as e:
            return self._handle_error(e, f"get_historical_data({symbol})")

    # ============================================================================
    # MÉTHODES BATCH (Phase 3)
    # ============================================================================

    def get_indices_data_batch(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Récupère les données de plusieurs indices en utilisant BatchAPICaller.

        Args:
            symbols: Liste des symboles d'indices

        Returns:
            Dict mapping symbol -> résultat de get_index_data
        """
        if not self.batch_caller or not BatchAPICaller:
            # Fallback: appels individuels
            self.logger.info(f"[YFINANCE] Fallback individuel pour {len(symbols)} indices")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_index_data(symbol)
            return results

        try:
            # Exécuter la méthode asynchrone
            return asyncio.run(self._get_indices_data_batch_async(symbols))
        except Exception as e:
            self.logger.error(f"[YFINANCE] Erreur batch: {e}")
            # Fallback individuel
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_index_data(symbol)
            return results

    async def _get_indices_data_batch_async(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Version asynchrone de la récupération batch d'indices.
        """
        if not self.batch_caller:
            return {}

        # Préparer les requêtes batch
        requests = []
        for symbol in symbols:
            request = {
                'key': symbol,
                'symbol': symbol,
                'request_type': 'index'
            }
            requests.append(request)

        # Créer la requête batch
        batch_request = BatchRequest(
            api_type='yfinance',
            requests=requests,
            batch_key=f'yfinance_indices_batch_{len(symbols)}'
        )

        # Exécuter le batch
        batch_result = await self.batch_caller.call_batch(batch_request)

        if not batch_result.success:
            self.logger.warning("[YFINANCE] Batch échoué, fallback individuel")
            return {}

        # Transformer les résultats bruts en format standard
        results = {}
        for symbol in symbols:
            raw_data = batch_result.data.get(symbol)
            if not raw_data:
                results[symbol] = None
                continue

            # Convertir le format batch en format standard
            # Note: le format batch actuel est simplifié, besoin d'adaptation
            # Pour l'instant, on retourne les données brutes
            results[symbol] = {
                'success': True,
                'symbol': symbol,
                'name': raw_data.get('name', symbol),
                'current_price': raw_data.get('current_price', 0),
                'change_percent': raw_data.get('change_percent', 0),
                'trend': raw_data.get('trend', 'stable'),
                'timestamp': raw_data.get('timestamp', datetime.now().isoformat()),
                'source': 'Yahoo Finance',
                'from_batch': True
            }

        self.logger.info(f"[YFINANCE] Batch traité: {len(results)} indices")
        return results

    def get_commodities_data_batch(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Récupère les données de plusieurs commodités en utilisant BatchAPICaller.
        """
        if not self.batch_caller or not BatchAPICaller:
            self.logger.info(f"[YFINANCE] Fallback individuel pour {len(symbols)} commodités")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_commodity_data(symbol)
            return results

        try:
            return asyncio.run(self._get_commodities_data_batch_async(symbols))
        except Exception as e:
            self.logger.error(f"[YFINANCE] Erreur batch commodités: {e}")
            results = {}
            for symbol in symbols:
                results[symbol] = self.get_commodity_data(symbol)
            return results

    async def _get_commodities_data_batch_async(self, symbols: List[str]) -> Dict[str, Any]:
        """
        Version asynchrone de la récupération batch de commodités.
        """
        if not self.batch_caller:
            return {}

        requests = []
        for symbol in symbols:
            request = {
                'key': symbol,
                'symbol': symbol,
                'request_type': 'commodity'
            }
            requests.append(request)

        batch_request = BatchRequest(
            api_type='yfinance',
            requests=requests,
            batch_key=f'yfinance_commodities_batch_{len(symbols)}'
        )

        batch_result = await self.batch_caller.call_batch(batch_request)

        if not batch_result.success:
            self.logger.warning("[YFINANCE] Batch commodités échoué")
            return {}

        results = {}
        for symbol in symbols:
            raw_data = batch_result.data.get(symbol)
            if not raw_data:
                results[symbol] = None
                continue

            results[symbol] = {
                'success': True,
                'symbol': symbol,
                'name': raw_data.get('name', symbol),
                'current_price': raw_data.get('current_price', 0),
                'change_percent': raw_data.get('change_percent', 0),
                'trend': raw_data.get('trend', 'stable'),
                'timestamp': raw_data.get('timestamp', datetime.now().isoformat()),
                'source': 'Yahoo Finance',
                'category': 'commodity',
                'from_batch': True
            }

        self.logger.info(f"[YFINANCE] Batch traité: {len(results)} commodités")
        return results