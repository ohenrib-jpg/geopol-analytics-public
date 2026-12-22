"""
Service International Amélioré avec Métriques de Performance et Monitoring
Intègre les connecteurs optimisés avec caching avancé et monitoring complet
"""
import logging
import time
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta

from .base_service import BaseEconomicService
from ..config import EconomicConfig

logger = logging.getLogger(__name__)


class InternationalServiceEnhanced(BaseEconomicService):
    """Service international amélioré avec monitoring et caching avancé"""

    # Noms des catégories pour l'affichage
    CATEGORY_NAMES = {
        'macro': 'Stabilite Macro-Financiere',
        'forex': 'Systemes Monetaires',
        'debt': 'Dette Souveraine',
        'commodities': 'Matieres Premieres',
        'indices': 'Indices Boursiers',
        'safe_haven': 'Valeurs Refuges',
        'synthetic': 'Indicateurs Synthetiques'
    }

    def __init__(self, db_manager, cache_manager, batch_caller=None, enable_monitoring=True):
        """
        Initialise le service international amélioré

        Args:
            db_manager: Gestionnaire de base de données
            cache_manager: Gestionnaire de cache avancé
            batch_caller: Instance BatchAPICaller pour requêtes groupées
            enable_monitoring: Active le monitoring des performances
        """
        super().__init__(db_manager)
        self.cache_manager = cache_manager
        self.batch_caller = batch_caller
        self.enable_monitoring = enable_monitoring

        # Initialisation centralisée des connecteurs - utiliser les versions améliorées
        self.yfinance_connector = None
        self.fred_connector = None
        self.akshare_connector = None
        self.alpha_vantage_connector = None  # Utilisera la version améliorée
        self.comtrade_connector = None
        self.coingecko_connector = None
        self.coincap_connector = None  # Nouveau connecteur gratuit (remplace CoinGecko)

        # Initialiser les connecteurs avec monitoring et caching avancé
        self._initialize_connectors()

        # Charger la configuration des indicateurs
        self.indicators_config = EconomicConfig.INTERNATIONAL_INDICATORS
        self.categories = EconomicConfig.INTERNATIONAL_CATEGORIES
        self.default_widgets = EconomicConfig.DEFAULT_INTERNATIONAL_WIDGETS
        self.alert_indicators = EconomicConfig.INTERNATIONAL_ALERT_INDICATORS

        logger.info(f"[INTERNATIONAL_ENHANCED] Service initialisé avec {self._count_indicators()} indicateurs")
        logger.info(f"[INTERNATIONAL_ENHANCED] Monitoring: {'activé' if enable_monitoring else 'désactivé'}")

    def _initialize_connectors(self):
        """Initialise les connecteurs avec les versions améliorées"""
        try:
            # Utiliser le connecteur yFinance standard (pas de version améliorée encore)
            from Flask.modules.economic.connectors import YFinanceConnector
            self.yfinance_connector = YFinanceConnector(batch_caller=self.batch_caller)
            logger.info("[INTERNATIONAL_ENHANCED] YFinanceConnector initialisé")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import YFinanceConnector: {e}")

        try:
            # Utiliser le connecteur FRED standard
            from Flask.modules.economic.connectors import FREDConnector
            self.fred_connector = FREDConnector(batch_caller=self.batch_caller)
            logger.info("[INTERNATIONAL_ENHANCED] FREDConnector initialisé")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import FREDConnector: {e}")

        try:
            # Utiliser le connecteur AKShare standard avec cache unifié
            from Flask.modules.economic.connectors import AKShareConnector
            self.akshare_connector = AKShareConnector(cache_manager=self.cache_manager)
            logger.info("[INTERNATIONAL_ENHANCED] AKShareConnector initialisé (cache unifié)")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import AKShareConnector: {e}")

        try:
            # Utiliser le connecteur AlphaVantage AMÉLIORÉ avec cache unifié et monitoring
            from Flask.modules.economic.connectors import AlphaVantageConnector
            self.alpha_vantage_connector = AlphaVantageEnhancedConnector(
                cache_manager=self.cache_manager,
                batch_caller=self.batch_caller,
                enable_monitoring=self.enable_monitoring
            )
            logger.info("[INTERNATIONAL_ENHANCED] AlphaVantageEnhancedConnector initialisé (cache unifié)")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import AlphaVantageEnhancedConnector: {e}")
            # Fallback: utiliser la version standard
            try:
                from Flask.modules.economic.connectors import AlphaVantageConnector
                self.alpha_vantage_connector = AlphaVantageConnector(
                    cache_manager=self.cache_manager,
                    batch_caller=self.batch_caller
                )
                logger.warning("[INTERNATIONAL_ENHANCED] Fallback vers AlphaVantageConnector standard (cache unifié)")
            except ImportError:
                logger.error("[INTERNATIONAL_ENHANCED] Impossible de charger AlphaVantageConnector")

        try:
            # Utiliser le connecteur Comtrade standard avec cache unifié
            from Flask.modules.economic.connectors import ComtradeConnector
            self.comtrade_connector = ComtradeConnector(cache_manager=self.cache_manager)
            logger.info("[INTERNATIONAL_ENHANCED] ComtradeConnector initialisé (cache unifié)")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import ComtradeConnector: {e}")

        try:
            # Utiliser le connecteur CoinGecko standard (fallback)
            from Flask.modules.economic.connectors import CoinGeckoConnector
            self.coingecko_connector = CoinGeckoConnector()
            logger.info("[INTERNATIONAL_ENHANCED] CoinGeckoConnector initialisé (fallback)")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import CoinGeckoConnector: {e}")

        try:
            # Utiliser le connecteur CoinCap (prioritaire - gratuit sans clé API)
            from Flask.modules.economic.connectors import CoinCapConnector
            self.coincap_connector = CoinCapConnector(cache_manager=self.cache_manager)
            logger.info("[INTERNATIONAL_ENHANCED] CoinCapConnector initialisé (gratuit, sans clé)")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import CoinCapConnector: {e}")

        try:
            from Flask.modules.economic.connectors import CoinMarketCapConnector
            self.cmc_connector = CoinMarketCapConnector(cache_manager=self.cache_manager)
            logger.info("[INTERNATIONAL_ENHANCED] CoinMarketCapConnector initialisé")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import CoinMarketCapConnector: {e}")

        try:
            from Flask.modules.economic.connectors import StockDataConnector
            self.stockdata_connector = StockDataConnector(cache_manager=self.cache_manager)
            logger.info("[INTERNATIONAL_ENHANCED] StockDataConnector initialisé")
        except ImportError as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Echec import StockDataConnector: {e}")

    def _count_indicators(self) -> int:
        """Compte le nombre total d'indicateurs"""
        return sum(len(indicators) for indicators in self.indicators_config.values())

    def _build_flat_indicators_list(self) -> List[Dict[str, Any]]:
        """Construit une liste plate de tous les indicateurs"""
        flat_list = []
        for category, indicators in self.indicators_config.items():
            for ind in indicators:
                flat_list.append({
                    **ind,
                    'category_name': self.CATEGORY_NAMES.get(category, category)
                })
        return flat_list

    def get_available_indicators(self) -> List[Dict[str, Any]]:
        """Retourne la liste des indicateurs internationaux disponibles"""
        return self._build_flat_indicators_list()

    def get_indicators_by_category(self, category: str) -> List[Dict[str, Any]]:
        """Retourne les indicateurs d'une catégorie spécifique"""
        if category not in self.indicators_config:
            return []
        return self.indicators_config[category]

    def get_categories(self) -> List[Dict[str, str]]:
        """Retourne la liste des catégories avec leurs noms"""
        return [
            {'id': cat, 'name': self.CATEGORY_NAMES.get(cat, cat)}
            for cat in self.categories
        ]

    def get_indicator_by_id(self, indicator_id: str, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """
        Récupère un indicateur par son ID avec support des connecteurs améliorés

        Args:
            indicator_id: ID de l'indicateur
            force_refresh: Forcer le rafraîchissement

        Returns:
            Données de l'indicateur ou None
        """
        # Trouver la config de l'indicateur
        indicator_config = None
        for indicators in self.indicators_config.values():
            for ind in indicators:
                if ind['id'] == indicator_id:
                    indicator_config = ind
                    break
            if indicator_config:
                break

        if not indicator_config:
            logger.warning(f"[INTERNATIONAL_ENHANCED] Indicateur {indicator_id} non trouvé")
            return None

        # Router vers la bonne source
        source = indicator_config.get('source', 'yfinance')

        if source == 'yfinance':
            return self._get_yfinance_indicator(indicator_config, force_refresh)
        elif source == 'fred':
            return self._get_fred_indicator(indicator_config, force_refresh)
        elif source == 'akshare':
            return self._get_akshare_indicator(indicator_config, force_refresh)
        elif source == 'alpha_vantage':
            return self._get_alpha_vantage_indicator(indicator_config, force_refresh)
        else:
            logger.warning(f"[INTERNATIONAL_ENHANCED] Source {source} non supportée")
            return None

    def _get_yfinance_indicator(self, config: Dict, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Récupère un indicateur depuis yFinance"""
        if not self.yfinance_connector:
            return self._get_demo_data(config)

        cache_key = f"intl_{config['id']}"
        symbol = config.get('symbol', '')

        def fetch():
            try:
                import yfinance as yf
                ticker = yf.Ticker(symbol)
                hist = ticker.history(period="5d")

                if len(hist) >= 2:
                    current_price = float(hist['Close'].iloc[-1])
                    previous_price = float(hist['Close'].iloc[-2])
                    change_percent = ((current_price - previous_price) / previous_price) * 100

                    return {
                        'id': config['id'],
                        'name': config['name'],
                        'value': round(current_price, 2),
                        'change_percent': round(change_percent, 2),
                        'unit': config.get('unit', ''),
                        'category': config.get('category', ''),
                        'source': 'yfinance',
                        'symbol': symbol,
                        'timestamp': datetime.now().isoformat()
                    }
            except Exception as e:
                logger.error(f"[INTERNATIONAL_ENHANCED] Erreur yFinance {symbol}: {e}")
            return None

        result = self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='yfinance',
            data_type='international',
            expiry_hours=2,
            force_refresh=force_refresh
        )

        if result is None:
            return self._get_demo_data(config)

        return result

    def _get_fred_indicator(self, config: Dict, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Récupère un indicateur depuis FRED"""
        if not self.fred_connector:
            return self._get_demo_data(config)

        cache_key = f"intl_fred_{config['id']}"
        series = config.get('series', '')

        def fetch():
            try:
                result = self.fred_connector.get_series(series, limit=2)
                if result and result.get('latest_value') is not None:
                    observations = result.get('observations', [])
                    change_percent = 0
                    if len(observations) >= 2 and observations[0]['value'] and observations[1]['value']:
                        prev_val = observations[1]['value']
                        curr_val = observations[0]['value']
                        if prev_val != 0:
                            change_percent = ((curr_val - prev_val) / abs(prev_val)) * 100

                    return {
                        'id': config['id'],
                        'name': config['name'],
                        'value': round(result['latest_value'], 2),
                        'change_percent': round(change_percent, 2),
                        'unit': config.get('unit', ''),
                        'category': config.get('category', ''),
                        'source': 'fred',
                        'series': series,
                        'period': result.get('latest_date', ''),
                        'timestamp': datetime.now().isoformat()
                    }
            except Exception as e:
                logger.error(f"[INTERNATIONAL_ENHANCED] Erreur FRED {series}: {e}")
            return None

        result = self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='fred',
            data_type='international',
            expiry_hours=6,
            force_refresh=force_refresh
        )

        if result is None:
            return self._get_demo_data(config)

        return result

    def _get_akshare_indicator(self, config: Dict, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Récupère un indicateur depuis AkShare"""
        if not self.akshare_connector:
            return self._get_demo_data(config)

        cache_key = f"intl_akshare_{config['id']}"
        symbol = config.get('symbol', '')

        def fetch():
            try:
                result = self.akshare_connector.get_index_data(symbol, use_cache=not force_refresh)

                if result.get('success'):
                    return {
                        'id': config['id'],
                        'name': config['name'],
                        'value': round(result['current_price'], 2),
                        'change_percent': round(result['change_percent'], 2),
                        'unit': config.get('unit', ''),
                        'category': config.get('category', ''),
                        'source': 'akshare',
                        'symbol': symbol,
                        'exchange': result.get('exchange', ''),
                        'date': result.get('date', ''),
                        'timestamp': datetime.now().isoformat()
                    }
            except Exception as e:
                logger.error(f"[INTERNATIONAL_ENHANCED] Erreur AkShare {symbol}: {e}")
            return None

        result = self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='akshare',
            data_type='international',
            expiry_hours=1,
            force_refresh=force_refresh
        )

        if result is None:
            return self._get_demo_data(config)

        return result

    def _get_alpha_vantage_indicator(self, config: Dict, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Récupère un indicateur depuis AlphaVantage avec le connecteur amélioré"""
        if not self.alpha_vantage_connector:
            return self._get_demo_data(config)

        cache_key = f"intl_av_{config['id']}"
        commodity = config.get('commodity', '')

        def fetch():
            try:
                # Utiliser le connecteur amélioré avec métriques et caching
                result = self.alpha_vantage_connector.get_commodity_price(commodity, "monthly")

                if result and "error" not in result:
                    # Ajouter des métriques spécifiques si le monitoring est activé
                    metrics = {}
                    if self.enable_monitoring and hasattr(self.alpha_vantage_connector, 'get_health_status'):
                        health = self.alpha_vantage_connector.get_health_status()
                        metrics = {
                            'av_health_score': health.get('health_score', 0),
                            'av_source': result.get('source', 'unknown'),
                            'av_response_time_ms': result.get('response_time_ms', 0)
                        }

                    return {
                        'id': config['id'],
                        'name': config['name'],
                        'value': round(result['latest_value'], 2),
                        'change_percent': 0,  # AlphaVantage ne fournit pas de change_percent pour les commodités
                        'unit': result.get('unit', ''),
                        'category': config.get('category', ''),
                        'source': 'alpha_vantage',
                        'commodity': commodity,
                        'date': result.get('latest_date', ''),
                        'data_points': result.get('data_points', 0),
                        'timestamp': datetime.now().isoformat(),
                        **metrics  # Ajouter les métriques si disponibles
                    }
            except Exception as e:
                logger.error(f"[INTERNATIONAL_ENHANCED] Erreur AlphaVantage {commodity}: {e}")
            return None

        result = self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='alpha_vantage',
            data_type='international',
            expiry_hours=4,  # Plus long TTL pour les données AlphaVantage
            force_refresh=force_refresh
        )

        # Pas de fallback demo — donnee reelle ou rien
        return result

    def get_selected_indicators(self, indicator_ids: List[str], force_refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Récupère plusieurs indicateurs par leurs IDs

        Args:
            indicator_ids: Liste des IDs d'indicateurs
            force_refresh: Forcer le rafraîchissement

        Returns:
            Liste des indicateurs avec leurs données
        """
        results = []
        for indicator_id in indicator_ids[:8]:  # Max 8 widgets
            data = self.get_indicator_by_id(indicator_id, force_refresh)
            if data:
                results.append(data)
        return results

    def get_dashboard_summary(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Récupère un résumé pour le bandeau d'alerte rapide

        Returns:
            Dict avec les indicateurs clés
        """
        summary = {
            'indicators': [],
            'timestamp': datetime.now().isoformat()
        }

        for indicator_id in self.alert_indicators:
            data = self.get_indicator_by_id(indicator_id, force_refresh)
            if data:
                summary['indicators'].append({
                    'id': data['id'],
                    'name': data['name'],
                    'value': data['value'],
                    'change_percent': data.get('change_percent', 0),
                    'unit': data.get('unit', ''),
                    'source': data.get('source', '')
                })

        return summary

    def get_historical_data(self, indicator_id: str, period: str = '1m') -> Dict[str, Any]:
        """
        Récupère les données historiques d'un indicateur

        Args:
            indicator_id: ID de l'indicateur
            period: Période ('1d', '7d', '1m', '3m', '6m', '1y')

        Returns:
            Données historiques avec timestamps et valeurs
        """
        # Trouver la config de l'indicateur
        indicator_config = None
        for indicators in self.indicators_config.values():
            for ind in indicators:
                if ind['id'] == indicator_id:
                    indicator_config = ind
                    break
            if indicator_config:
                break

        if not indicator_config:
            return {'success': False, 'error': f'Indicateur {indicator_id} non trouvé'}

        source = indicator_config.get('source', 'yfinance')

        if source == 'yfinance':
            return self._get_yfinance_historical(indicator_config, period)
        elif source == 'fred':
            return self._get_fred_historical(indicator_config, period)
        elif source == 'alpha_vantage':
            return self._get_alpha_vantage_historical(indicator_config, period)
        else:
            return {'success': False, 'error': f'Source {source} non supportée'}

    def _get_yfinance_historical(self, config: Dict, period: str) -> Dict[str, Any]:
        """Récupère les données historiques depuis yFinance"""
        if not self.yfinance_connector:
            return {'success': False, 'error': 'yFinance non disponible'}

        symbol = config.get('symbol', '')

        # Mapping des périodes
        period_mapping = {
            '1d': '1d',
            '7d': '5d',
            '1m': '1mo',
            '3m': '3mo',
            '6m': '6mo',
            '1y': '1y'
        }

        yf_period = period_mapping.get(period, '1mo')

        try:
            result = self.yfinance_connector.get_historical_data(symbol, period=yf_period, timeout=15)

            if result.get('success'):
                data = result.get('data', [])

                return {
                    'success': True,
                    'id': config['id'],
                    'name': config['name'],
                    'symbol': symbol,
                    'period': period,
                    'data': data,
                    'last_value': data[-1]['close'] if data else None,
                    'first_value': data[0]['close'] if data else None,
                    'change_percent': round(((data[-1]['close'] - data[0]['close']) / data[0]['close']) * 100, 2) if data and len(data) >= 2 else 0,
                    'records': len(data),
                    'timestamp': datetime.now().isoformat()
                }

            return result

        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur historique {symbol}: {e}")
            return {'success': False, 'error': str(e)}

    def _get_fred_historical(self, config: Dict, period: str) -> Dict[str, Any]:
        """Récupère les données historiques depuis FRED"""
        if not self.fred_connector:
            return {'success': False, 'error': 'FRED non disponible'}

        series = config.get('series', '')

        # Mapping des périodes vers nombre d'observations
        period_limits = {
            '1d': 2,
            '7d': 10,
            '1m': 30,
            '3m': 90,
            '6m': 180,
            '1y': 365
        }

        limit = period_limits.get(period, 30)

        try:
            result = self.fred_connector.get_series(series, limit=limit)

            if result and result.get('observations'):
                observations = result['observations']
                # Inverser pour avoir l'ordre chronologique
                observations = list(reversed(observations))

                data = [
                    {
                        'date': obs['date'],
                        'close': obs['value']
                    }
                    for obs in observations if obs['value'] is not None
                ]

                return {
                    'success': True,
                    'id': config['id'],
                    'name': config['name'],
                    'series': series,
                    'period': period,
                    'data': data,
                    'last_value': data[-1]['close'] if data else None,
                    'first_value': data[0]['close'] if data else None,
                    'change_percent': round(((data[-1]['close'] - data[0]['close']) / data[0]['close']) * 100, 2) if data and len(data) >= 2 and data[0]['close'] != 0 else 0,
                    'records': len(data),
                    'timestamp': datetime.now().isoformat()
                }

            return {'success': False, 'error': 'Pas de données FRED'}

        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur historique FRED {series}: {e}")
            return {'success': False, 'error': str(e)}

    def _get_alpha_vantage_historical(self, config: Dict, period: str) -> Dict[str, Any]:
        """Récupère les données historiques depuis AlphaVantage"""
        if not self.alpha_vantage_connector:
            return {'success': False, 'error': 'AlphaVantage non disponible'}

        commodity = config.get('commodity', '')

        # Mapping des périodes pour AlphaVantage
        period_mapping = {
            '1d': 'daily',
            '7d': 'daily',
            '1m': 'monthly',
            '3m': 'monthly',
            '6m': 'monthly',
            '1y': 'monthly'
        }

        av_interval = period_mapping.get(period, 'monthly')

        try:
            result = self.alpha_vantage_connector.get_commodity_price(commodity, av_interval)

            if result and "error" not in result:
                # Convertir en format historique
                history = result.get('history', [])
                data = [
                    {
                        'date': item['date'],
                        'close': item['value']
                    }
                    for item in history
                ]

                return {
                    'success': True,
                    'id': config['id'],
                    'name': config['name'],
                    'commodity': commodity,
                    'period': period,
                    'data': data,
                    'last_value': result['latest_value'],
                    'first_value': data[0]['close'] if data else None,
                    'change_percent': round(((result['latest_value'] - data[0]['close']) / data[0]['close']) * 100, 2) if data and len(data) >= 2 and data[0]['close'] != 0 else 0,
                    'records': len(data),
                    'unit': result.get('unit', ''),
                    'timestamp': datetime.now().isoformat()
                }

            return {'success': False, 'error': result.get('error', 'Données non disponibles')}

        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur historique AlphaVantage {commodity}: {e}")
            return {'success': False, 'error': str(e)}

    def fetch_with_cache(
        self,
        cache_key: str,
        fetch_func: callable,
        data_source: str,
        data_type: str,
        expiry_hours: Optional[int] = None,
        force_refresh: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Récupère des données avec gestion intelligente du cache
        Version améliorée utilisant notre CacheManager avancé

        Args:
            cache_key: Clé unique du cache
            fetch_func: Fonction de récupération des données
            data_source: Source des données
            data_type: Type de données
            expiry_hours: Durée de validité (heures)
            force_refresh: Forcer rafraîchissement

        Returns:
            Dictionnaire avec données ou None
        """
        # Calculer la durée d'expiration
        if expiry_hours is None:
            expiry_hours = 2  # Valeur par défaut

        # Si force_refresh, appeler directement la fonction
        if force_refresh:
            start_time = time.time()
            result = fetch_func()
            response_time = time.time() - start_time

            if result:
                # Stocker dans le cache
                self._set_cache_data(cache_key, result, data_source, data_type, expiry_hours)
                result['fresh'] = True
                result['cached_at'] = datetime.now().isoformat()
                result['source'] = data_source
                result['response_time_ms'] = round(response_time * 1000, 2)

                # Log activité
                self._log_activity('api_call', data_source, 'success', response_time)
            else:
                # Log erreur
                self._log_activity('api_call', data_source, 'failure', response_time)

            return result

        # Vérifier le cache d'abord
        cached = self._get_cache_data(cache_key)

        if cached and cached['is_fresh']:
            # Données fraîches trouvées
            result = cached['data']
            result['fresh'] = True
            result['cached_at'] = cached['cached_at']
            result['source'] = data_source

            # Log activité
            self._log_activity('cache_hit', data_source, 'success', 0)

            return result

        # Données non fraîches ou non trouvées, appeler la fonction
        start_time = time.time()
        result = fetch_func()
        response_time = time.time() - start_time

        if result:
            # Stocker dans le cache
            self._set_cache_data(cache_key, result, data_source, data_type, expiry_hours)
            result['fresh'] = True
            result['cached_at'] = datetime.now().isoformat()
            result['source'] = data_source
            result['response_time_ms'] = round(response_time * 1000, 2)

            # Log activité
            self._log_activity('api_call', data_source, 'success', response_time)
        else:
            # Log erreur
            self._log_activity('api_call', data_source, 'failure', response_time)

        return result

    def _get_cache_data(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """
        Récupère les données du cache avancé

        Args:
            cache_key: Clé du cache

        Returns:
            Dict avec données et métadonnées ou None
        """
        try:
            if not self.cache_manager:
                return None

            # Utiliser la méthode get_cached_data du CacheManager économique
            cached_data = self.cache_manager.get_cached_data(
                cache_key=cache_key,
                max_age_hours=2,  # 2 heures par défaut
                allow_stale=True   # Autoriser données périmées en fallback
            )

            if cached_data:
                return {
                    'data': cached_data['data'],
                    'is_fresh': cached_data.get('is_fresh', True),
                    'cached_at': cached_data.get('cached_at', datetime.now().isoformat())
                }

            return None
        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur _get_cache_data: {e}")
            return None

    def _set_cache_data(self, cache_key: str, data: Dict[str, Any], data_source: str, data_type: str, expiry_hours: int):
        """
        Stocke les données dans le cache avancé

        Args:
            cache_key: Clé du cache
            data: Données à stocker
            data_source: Source des données
            data_type: Type de données
            expiry_hours: Durée de validité
        """
        try:
            if not self.cache_manager:
                return

            # Utiliser la méthode set_cached_data du CacheManager économique
            self.cache_manager.set_cached_data(
                cache_key=cache_key,
                data=data,
                data_source=data_source,
                data_type=data_type,
                expiry_hours=expiry_hours,
                metadata={'international_enhanced': True}
            )

        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur _set_cache_data: {e}")

    def _log_activity(self, activity_type: str, data_source: str, status: str, response_time: float = 0):
        """
        Journalise l'activité pour le monitoring

        Args:
            activity_type: Type d'activité (cache_hit, api_call, etc.)
            data_source: Source des données
            status: Statut (success, failure, etc.)
            response_time: Temps de réponse en secondes
        """
        try:
            # Log basique pour l'instant
            logger.info(f"[INTERNATIONAL_ENHANCED] {activity_type}: {data_source} - {status} ({response_time*1000:.2f}ms)")
        except Exception as e:
            logger.error(f"[INTERNATIONAL_ENHANCED] Erreur _log_activity: {e}")

    def get_all_indicators(self, force_refresh: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        """
        Récupère tous les indicateurs groupés par catégorie

        Returns:
            Dict avec les indicateurs par catégorie
        """
        all_data = {}

        for category in self.categories:
            category_indicators = self.get_indicators_by_category(category)
            all_data[category] = []

            for config in category_indicators:
                data = self.get_indicator_by_id(config['id'], force_refresh)
                if data:
                    all_data[category].append(data)

        return all_data

    def get_health_status(self) -> Dict[str, Any]:
        """
        Récupère le statut de santé global du service

        Returns:
            Dict avec les statistiques de santé
        """
        health_data = {
            'service': 'InternationalServiceEnhanced',
            'status': 'operational',
            'timestamp': datetime.now().isoformat(),
            'connectors': {},
            'indicators': {
                'total': self._count_indicators(),
                'categories': len(self.categories)
            }
        }

        # Vérifier chaque connecteur
        connectors = [
            ('yfinance', self.yfinance_connector),
            ('fred', self.fred_connector),
            ('akshare', self.akshare_connector),
            ('alpha_vantage', self.alpha_vantage_connector),
            ('comtrade', self.comtrade_connector),
            ('coingecko', self.coingecko_connector),
            ('coincap', self.coincap_connector)
        ]

        for name, connector in connectors:
            if connector:
                health_data['connectors'][name] = {
                    'status': 'active',
                    'type': type(connector).__name__,
                    'has_monitoring': hasattr(connector, 'get_health_status')
                }

                # Si le connecteur a des métriques, les ajouter
                if hasattr(connector, 'get_health_status'):
                    try:
                        connector_health = connector.get_health_status()
                        health_data['connectors'][name]['health_score'] = connector_health.get('health_score', 0)
                        health_data['connectors'][name]['status'] = connector_health.get('status', 'unknown')
                    except:
                        pass
            else:
                health_data['connectors'][name] = {'status': 'inactive'}

        # Calculer le score global
        active_connectors = sum(1 for c in health_data['connectors'].values() if c['status'] == 'active')
        total_connectors = len(health_data['connectors'])
        health_score = (active_connectors / total_connectors * 100) if total_connectors > 0 else 0

        health_data['health_score'] = round(health_score, 1)

        # Déterminer le statut global
        if health_score >= 80:
            health_data['status'] = 'excellent'
        elif health_score >= 60:
            health_data['status'] = 'good'
        elif health_score >= 40:
            health_data['status'] = 'degraded'
        else:
            health_data['status'] = 'critical'

        return health_data

    def get_cache_stats(self) -> Dict[str, Any]:
        """
        Récupère les statistiques du cache

        Returns:
            Dict avec les statistiques de cache
        """
        if self.cache_manager:
            return self.cache_manager.get_stats()
        return {'status': 'cache_manager_not_available'}


# Export pour compatibilité
window_InternationalServiceEnhanced = InternationalServiceEnhanced