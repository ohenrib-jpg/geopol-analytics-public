"""
Service pour les marches financiers internationaux
Sources: yFinance (indices mondiaux, ETFs), AkShare (marches asiatiques)
"""
import logging
from typing import Dict, List, Optional, Any

from .base_service import BaseEconomicService
from ..config import EconomicConfig

logger = logging.getLogger(__name__)

class MarketService(BaseEconomicService):
    """Service pour les marches financiers internationaux"""

    def __init__(self, db_manager, yfinance_connector, akshare_connector):
        super().__init__(db_manager)
        self.yfinance = yfinance_connector
        if not self.yfinance:
            logger.warning("[MARKET] yFinance connector non disponible (via injection)")
        self.akshare = akshare_connector
        if not self.akshare:
            logger.warning("[MARKET] AkShare connector non disponible (via injection)")

    def get_all_indices(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere tous les indices internationaux par defaut

        Args:
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement (pas d'appel API)

        Returns:
            Liste des indices
        """
        indices = []

        for index_config in EconomicConfig.DEFAULT_INTERNATIONAL_INDICES:
            index_data = self.get_index(
                index_config['symbol'],
                index_config['name'],
                index_config['region'],
                force_refresh,
                cache_only=cache_only
            )
            if index_data:
                indices.append(index_data)

        return indices

    def get_index(
        self,
        symbol: str,
        name: str,
        region: str,
        force_refresh: bool = False,
        cache_only: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere un indice boursier specifique

        Args:
            symbol: Symbole de l'indice (ex: ^GSPC)
            name: Nom de l'indice
            region: Region (USA, Europe, Asie)
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement (pas d'appel API)

        Returns:
            Donnees de l'indice
        """
        if not self.yfinance:
            return None

        cache_key = f"index_{symbol}"

        def fetch():
            try:
                result = self.yfinance.get_index_data(symbol)
                if result.get('success'):
                    return {
                        'symbol': symbol,
                        'name': name,
                        'region': region,
                        'current_price': result['current_price'],
                        'change_pct': result['change_percent'],
                        'trend': 'up' if result['change_percent'] > 0 else 'down',
                        'unit': 'points',
                        'country': result.get('country', region)
                    }
            except Exception as e:
                logger.error(f"[MARKET] Erreur index {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='yfinance',
            data_type='index',
            expiry_hours=2,
            force_refresh=force_refresh,
            cache_only=cache_only
        )

    def get_indices_by_region(
        self,
        region: str,
        force_refresh: bool = False,
        cache_only: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Recupere les indices d'une region specifique

        Args:
            region: Region (USA, Europe, Asie)
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement

        Returns:
            Liste des indices de la region
        """
        all_indices = self.get_all_indices(force_refresh, cache_only=cache_only)
        return [idx for idx in all_indices if idx.get('region') == region]

    def get_etf_data(
        self,
        symbol: str,
        name: str,
        force_refresh: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere les donnees d'un ETF

        Args:
            symbol: Symbole ETF
            name: Nom ETF
            force_refresh: Forcer rafraichissement

        Returns:
            Donnees de l'ETF
        """
        if not self.yfinance:
            return None

        cache_key = f"etf_{symbol}"

        def fetch():
            try:
                result = self.yfinance.get_index_data(symbol)
                if result.get('success'):
                    return {
                        'symbol': symbol,
                        'name': name,
                        'type': 'etf',
                        'value': result['current_price'],
                        'change_percent': result['change_percent'],
                        'trend': 'up' if result['change_percent'] > 0 else 'down',
                        'currency': 'USD'
                    }
            except Exception as e:
                logger.error(f"[MARKET] Erreur ETF {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='yfinance',
            data_type='etf',
            expiry_hours=2,
            force_refresh=force_refresh
        )

    def get_crypto_data(
        self,
        symbol: str,
        name: str,
        force_refresh: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere les donnees d'une cryptomonnaie

        Args:
            symbol: Symbole crypto (ex: BTC-USD)
            name: Nom crypto
            force_refresh: Forcer rafraichissement

        Returns:
            Donnees de la crypto
        """
        if not self.yfinance:
            return None

        cache_key = f"crypto_{symbol}"

        def fetch():
            try:
                result = self.yfinance.get_index_data(symbol)
                if result.get('success'):
                    return {
                        'symbol': symbol,
                        'name': name,
                        'type': 'crypto',
                        'value': result['current_price'],
                        'change_percent': result['change_percent'],
                        'trend': 'up' if result['change_percent'] > 0 else 'down',
                        'currency': 'USD'
                    }
            except Exception as e:
                logger.error(f"[MARKET] Erreur crypto {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='yfinance',
            data_type='crypto',
            expiry_hours=1,  # Crypto plus volatile, cache 1h
            force_refresh=force_refresh
        )

    def get_market_summary(self, force_refresh: bool = False, cache_only: bool = False) -> Dict[str, Any]:
        """
        Recupere un resume des marches mondiaux

        Args:
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement

        Returns:
            Resume avec indices par region
        """
        indices = self.get_all_indices(force_refresh, cache_only=cache_only)

        # Grouper par region
        by_region = {}
        for index in indices:
            region = index.get('region', 'Other')
            if region not in by_region:
                by_region[region] = []
            by_region[region].append(index)

        # Calculer moyennes par region
        region_summary = {}
        for region, region_indices in by_region.items():
            changes = [idx['change_percent'] for idx in region_indices if idx.get('change_percent') is not None]
            if changes:
                avg_change = sum(changes) / len(changes)
                region_summary[region] = {
                    'count': len(region_indices),
                    'avg_change': round(avg_change, 2),
                    'trend': 'up' if avg_change > 0 else 'down',
                    'indices': region_indices
                }

        return {
            'total_indices': len(indices),
            'by_region': region_summary,
            'timestamp': indices[0].get('last_updated') if indices else None
        }

    # ============================================================
    # MARCHES ASIATIQUES (AkShare)
    # ============================================================

    def get_asian_indices(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere les indices asiatiques via AkShare avec fallback dynamique vers yFinance.

        Logique de routing :
        1. Si AkShare indisponible (None) ou circuit ouvert → yFinance immédiatement
        2. Si AkShare disponible mais retourne 0 résultats → yFinance comme fallback
        3. Sinon → données AkShare

        Args:
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement (pas d'appel API)

        Returns:
            Liste des indices asiatiques
        """
        from .connector_health import get_health_monitor
        health_monitor = get_health_monitor()

        # Mapping des indices AkShare
        asian_indices = [
            # Indices principaux
            ('sh000001', 'Shanghai Composite', 'Chine'),
            ('sh000300', 'CSI 300',            'Chine'),
            ('sh000905', 'CSI 500',            'Chine'),
            ('sz399001', 'Shenzhen Component', 'Chine'),
            ('sz399006', 'ChiNext',            'Chine'),
            # Stratégiques — énergie, tech, mid-caps
            ('sh000852', 'CSI 1000',           'Chine'),
            ('sh000688', 'CSI STAR Market',    'Chine'),
            ('sh000941', 'CSI New Energy',     'Chine'),
            ('hsi',      'Hang Seng Index',    'Hong Kong'),
            ('hktech',   'Hang Seng Tech',     'Hong Kong'),
        ]

        # Vérifier disponibilité dynamique d'AkShare
        akshare_ok = self.akshare and health_monitor.is_available('akshare')

        if not akshare_ok:
            reason = "non disponible" if not self.akshare else "circuit ouvert"
            logger.warning(f"[MARKET] AkShare {reason} — fallback yFinance pour Asie")
            return self._get_asian_indices_yfinance_fallback(force_refresh, cache_only=cache_only)

        # Tenter AkShare
        indices = []
        for symbol, name, region in asian_indices:
            index_data = self._get_asian_index_akshare(symbol, name, region, force_refresh, cache_only=cache_only)
            if index_data:
                indices.append(index_data)

        # Si AkShare a retourné 0 résultats (tous les fetch ont échoué), fallback
        if not indices:
            logger.warning("[MARKET] AkShare a retourné 0 résultats — fallback yFinance")
            return self._get_asian_indices_yfinance_fallback(force_refresh, cache_only=cache_only)

        return indices

    def _get_asian_index_akshare(
        self,
        symbol: str,
        name: str,
        region: str,
        force_refresh: bool = False,
        cache_only: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Recupere un indice asiatique via AkShare"""
        if not self.akshare:
            return None

        cache_key = f"asian_index_{symbol}"

        def fetch():
            try:
                result = self.akshare.get_index_data(symbol, use_cache=not force_refresh)
                if result.get('success'):
                    return {
                        'symbol': symbol,
                        'name': name,
                        'region': region,
                        'value': result['current_price'],
                        'change_percent': result['change_percent'],
                        'trend': 'up' if result['change_percent'] > 0 else 'down',
                        'currency': 'CNY' if 'sh' in symbol or 'sz' in symbol else 'HKD',
                        'country': region,
                        'source': 'akshare',
                        'exchange': result.get('exchange', ''),
                        'date': result.get('date', '')
                    }
            except Exception as e:
                logger.error(f"[MARKET] Erreur AkShare {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='akshare',
            data_type='index',
            expiry_hours=1,
            force_refresh=force_refresh,
            cache_only=cache_only
        )

    def _get_asian_indices_yfinance_fallback(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """Fallback yFinance pour indices asiatiques si AkShare indisponible"""
        indices = []

        # Utiliser yFinance comme fallback
        fallback_indices = [
            ('000001.SS', 'Shanghai Composite', 'Chine'),
            ('399001.SZ', 'Shenzhen Component', 'Chine'),
            ('^HSI', 'Hang Seng Index', 'Hong Kong'),
            ('^N225', 'Nikkei 225', 'Japon'),
        ]

        for symbol, name, region in fallback_indices:
            index_data = self.get_index(symbol, name, region, force_refresh, cache_only=cache_only)
            if index_data:
                index_data['source'] = 'yfinance_fallback'
                indices.append(index_data)

        return indices

    def get_china_market_summary(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Resume specifique du marche chinois

        Args:
            force_refresh: Forcer rafraichissement

        Returns:
            Resume du marche chinois avec tous les indices
        """
        if not self.akshare:
            return {'success': False, 'error': 'AkShare non disponible'}

        try:
            summary = self.akshare.get_market_summary()

            return {
                'success': True,
                'timestamp': summary.get('timestamp'),
                'market_status': summary.get('market_status', 'unknown'),
                'indices': summary.get('indices', {}),
                'statistics': summary.get('statistics', {}),
                'source': 'akshare'
            }
        except Exception as e:
            logger.error(f"[MARKET] Erreur resume marche chinois: {e}")
            return {'success': False, 'error': str(e)}

    def get_asian_stock(
        self,
        symbol: str,
        force_refresh: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Recupere les donnees d'une action A-share chinoise

        Args:
            symbol: Code action (ex: '600519' pour Kweichow Moutai)
            force_refresh: Forcer rafraichissement

        Returns:
            Donnees de l'action
        """
        if not self.akshare:
            return None

        cache_key = f"asian_stock_{symbol}"

        def fetch():
            try:
                result = self.akshare.get_stock_data(symbol)
                if result.get('success'):
                    return {
                        'symbol': symbol,
                        'name': result.get('name', ''),
                        'type': 'a_share',
                        'value': result['current_price'],
                        'change_percent': result['change_percent'],
                        'change': result.get('change', 0),
                        'volume': result.get('volume', 0),
                        'high': result.get('high', 0),
                        'low': result.get('low', 0),
                        'open': result.get('open', 0),
                        'currency': 'CNY',
                        'source': 'akshare'
                    }
            except Exception as e:
                logger.error(f"[MARKET] Erreur AkShare stock {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='akshare',
            data_type='stock',
            expiry_hours=24,  # 24h — base permanente, evite les cooldowns AKShare
            force_refresh=force_refresh
        )

    def get_all_indices_with_asia(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere tous les indices mondiaux incluant les marches asiatiques detailles

        Args:
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement (pas d'appel API)

        Returns:
            Liste complete des indices (yFinance + AkShare)
        """
        # Indices standards via yFinance
        all_indices = self.get_all_indices(force_refresh, cache_only=cache_only)

        # Ajouter indices asiatiques detailles via AkShare
        asian_indices = self.get_asian_indices(force_refresh, cache_only=cache_only)

        # Fusionner en evitant les doublons
        existing_names = {idx.get('name', '').lower() for idx in all_indices}

        for asian_idx in asian_indices:
            asian_name = asian_idx.get('name', '').lower()
            # Ajouter seulement si pas deja present
            if asian_name not in existing_names:
                all_indices.append(asian_idx)

        return all_indices

    # ============================================================
    # DONNÉES HISTORIQUES (yFinance → AkShare fallback)
    # ============================================================

    # Mapping symboles yFinance → AkShare pour le fallback historique
    _YFINANCE_TO_AKSHARE = {
        '000001.SS': 'sh000001',
        '000300.SS': 'sh000300',
        '000905.SS': 'sh000905',
        '399001.SZ': 'sz399001',
        '399006.SZ': 'sz399006',
        '^HSI':      'hsi',
    }

    def get_historical_data(self, symbol: str, period: str = '1mo', days: int = 30) -> Dict[str, Any]:
        """
        Données historiques avec fallback yFinance → AkShare.

        Args:
            symbol: Symbole (format yFinance ou AkShare)
            period: Période yFinance (1mo, 3mo, 6mo, 1y)
            days: Nombre de jours (pour AkShare)

        Returns:
            {success, dates, prices, volumes, highs, lows, source}
        """
        # 1. Tenter yFinance
        if self.yfinance:
            try:
                result = self.yfinance.get_historical_data(
                    symbol=symbol, period=period, timeout=15
                )
                if result and result.get('success') and result.get('data'):
                    raw = result['data']
                    return {
                        'success': True,
                        'dates': [e['date'] for e in raw],
                        'prices': [e['close'] for e in raw],
                        'volumes': [e.get('volume', 0) for e in raw],
                        'highs': [e.get('high', 0) for e in raw],
                        'lows': [e.get('low', 0) for e in raw],
                        'symbol': result.get('symbol', symbol),
                        'name': result.get('name', symbol),
                        'records': len(raw),
                        'source': 'yfinance'
                    }
            except Exception as e:
                logger.warning(f"[MARKET] yFinance historique échoué pour {symbol}: {e}")

        # 2. Fallback AkShare pour les indices asiatiques
        ak_symbol = self._YFINANCE_TO_AKSHARE.get(symbol)
        if ak_symbol and self.akshare:
            try:
                logger.info(f"[MARKET] Fallback AkShare historique: {symbol} → {ak_symbol}")
                df = self.akshare.get_historical_data(ak_symbol, days=days)
                if df is not None and not df.empty:
                    dates = [str(d)[:10] for d in (df['date'].tolist() if 'date' in df.columns else df.index.tolist())]
                    prices = df['close'].tolist() if 'close' in df.columns else []
                    volumes = df['volume'].tolist() if 'volume' in df.columns else [0] * len(prices)
                    highs = df['high'].tolist() if 'high' in df.columns else prices
                    lows = df['low'].tolist() if 'low' in df.columns else prices

                    ak_info = self.akshare.ASIAN_INDICES.get(ak_symbol, {})
                    return {
                        'success': True,
                        'dates': dates,
                        'prices': prices,
                        'volumes': volumes,
                        'highs': highs,
                        'lows': lows,
                        'symbol': symbol,
                        'name': ak_info.get('name', symbol),
                        'records': len(prices),
                        'source': 'akshare'
                    }
            except Exception as e:
                logger.warning(f"[MARKET] AkShare historique échoué pour {ak_symbol}: {e}")

        return {
            'success': False,
            'error': f'Données historiques indisponibles pour {symbol}',
            'symbol': symbol
        }
