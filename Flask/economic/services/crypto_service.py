"""
Service pour les données cryptomonnaies
Sources: yFinance (prix temps réel), CoinCap (données marché - prioritaire), CoinGecko (fallback)
Note: CoinCap est utilisé en priorité car gratuit sans clé API (200 req/min)
      CoinGecko nécessite une clé API depuis mi-2024
"""
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta

from .base_service import BaseEconomicService

logger = logging.getLogger(__name__)


class CryptoService(BaseEconomicService):
    """Service pour les données cryptomonnaies"""

    # Cryptomonnaies surveillées (limité à 3)
    TRACKED_CRYPTOS = [
        {'id': 'bitcoin', 'symbol': 'BTC-USD', 'name': 'Bitcoin', 'max_supply': 21000000},
        {'id': 'ethereum', 'symbol': 'ETH-USD', 'name': 'Ethereum', 'max_supply': None},
        {'id': 'solana', 'symbol': 'SOL-USD', 'name': 'Solana', 'max_supply': None},
        {'id': 'cardano', 'symbol': 'ADA-USD', 'name': 'Cardano', 'max_supply': 45000000000},
        {'id': 'ripple', 'symbol': 'XRP-USD', 'name': 'Ripple', 'max_supply': 100000000000},
        {'id': 'polkadot', 'symbol': 'DOT-USD', 'name': 'Polkadot', 'max_supply': None},
        {'id': 'binance', 'symbol': 'BNB-USD', 'name': 'Binance Coin', 'max_supply': 200000000},
    ]

    # Mapping des IDs internes vers les IDs CoinGecko
    COINGECKO_IDS = {
        'bitcoin': 'bitcoin',
        'ethereum': 'ethereum',
        'solana': 'solana',
        'cardano': 'cardano',
        'ripple': 'ripple',
        'polkadot': 'polkadot',
        'binance': 'binancecoin',  # Note: CoinGecko utilise 'binancecoin'
    }

    def __init__(self, db_manager, yfinance_connector, coingecko_connector=None, coincap_connector=None):
        super().__init__(db_manager)
        self.yfinance = yfinance_connector
        self.coingecko = coingecko_connector
        self.coincap = coincap_connector
        logger.info("[CRYPTO] Service initialisé avec les connecteurs injectés")

        if not self.yfinance:
            logger.warning("[CRYPTO] Connecteur yFinance non fourni à l'initialisation")
        if not self.coincap:
            logger.warning("[CRYPTO] Connecteur CoinCap non fourni - données marché limitées")
        if not self.coingecko:
            logger.info("[CRYPTO] Connecteur CoinGecko non fourni (fallback désactivé)")

    def get_crypto_data(self, crypto_id: str) -> Dict[str, Any]:
        """
        Récupère les données d'une cryptomonnaie

        Args:
            crypto_id: ID de la cryptomonnaie (bitcoin, ethereum, etc.)

        Returns:
            Données de la cryptomonnaie
        """
        crypto_config = next((c for c in self.TRACKED_CRYPTOS if c['id'] == crypto_id), None)
        if not crypto_config:
            return {'success': False, 'error': f'Cryptomonnaie {crypto_id} non supportée'}

        if not self.yfinance:
            return {'success': False, 'error': 'Connecteur yFinance non disponible'}

        try:
            # Utiliser yFinance pour les données en temps réel
            symbol = crypto_config['symbol']
            result = self.yfinance.get_index_data(symbol)

            if result.get('success'):
                # Données de base depuis yFinance
                crypto_data = {
                    'success': True,
                    'id': crypto_id,
                    'symbol': symbol,
                    'name': crypto_config['name'],
                    'current_price': result['current_price'],
                    'change_percent': result['change_percent'],
                    'trend': result['trend'],
                    'max_supply': crypto_config['max_supply'],
                    'timestamp': datetime.now().isoformat(),
                    'source': 'yFinance'
                }

                # Enrichir avec CoinCap (prioritaire - gratuit sans clé API)
                enriched = False
                if self.coincap:
                    cc_data = self.coincap.get_coin_data(crypto_id)
                    if cc_data.get('success'):
                        crypto_data['market_cap'] = cc_data.get('market_cap', 0)
                        crypto_data['volume_24h'] = cc_data.get('total_volume', 0)
                        crypto_data['high_24h'] = cc_data.get('high_24h', 0)
                        crypto_data['low_24h'] = cc_data.get('low_24h', 0)
                        crypto_data['price_change_24h'] = cc_data.get('price_change_24h', 0)
                        crypto_data['price_change_percentage_24h'] = cc_data.get('price_change_percentage_24h', 0)
                        crypto_data['rank'] = cc_data.get('rank', 0)
                        crypto_data['circulating_supply'] = cc_data.get('circulating_supply', 0)
                        crypto_data['source'] = 'yFinance + CoinCap'
                        enriched = True
                        logger.debug(f"[CRYPTO] Données enrichies via CoinCap pour {crypto_id}")

                # Fallback sur CoinGecko si CoinCap non disponible ou échoue
                if not enriched and self.coingecko:
                    coingecko_id = self.COINGECKO_IDS.get(crypto_id)
                    if coingecko_id:
                        cg_data = self.coingecko.get_coin_data(coingecko_id)
                        if cg_data.get('success'):
                            crypto_data['market_cap'] = cg_data.get('market_cap', 0)
                            crypto_data['volume_24h'] = cg_data.get('total_volume', 0)
                            crypto_data['high_24h'] = cg_data.get('high_24h', 0)
                            crypto_data['low_24h'] = cg_data.get('low_24h', 0)
                            crypto_data['price_change_24h'] = cg_data.get('price_change_24h', 0)
                            crypto_data['price_change_percentage_24h'] = cg_data.get('price_change_percentage_24h', 0)
                            crypto_data['source'] = 'yFinance + CoinGecko'
                            enriched = True

                if not enriched:
                    crypto_data['market_cap'] = 0
                    crypto_data['volume_24h'] = 0

                return crypto_data
            else:
                return result

        except Exception as e:
            logger.error(f"[CRYPTO] Erreur données {crypto_id}: {e}")
            return {'success': False, 'error': str(e)}

    def get_all_cryptos(self, limit: int = 3) -> Dict[str, Any]:
        """
        Récupère les données des cryptomonnaies surveillées (limité à 3)

        Args:
            limit: Nombre maximum de cryptomonnaies à retourner

        Returns:
            Liste des cryptomonnaies
        """
        if not self.yfinance:
            return {'success': False, 'error': 'Connecteur yFinance non disponible'}

        try:
            cryptos = []
            for crypto in self.TRACKED_CRYPTOS[:limit]:
                data = self.get_crypto_data(crypto['id'])
                if data.get('success'):
                    cryptos.append(data)

            return {
                'success': True,
                'cryptos': cryptos,
                'count': len(cryptos),
                'limit': limit,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"[CRYPTO] Erreur toutes cryptos: {e}")
            return {'success': False, 'error': str(e)}

    def get_crypto_historical_data(self, crypto_id: str, period: str = '1m') -> Dict[str, Any]:
        """
        Récupère les données historiques d'une cryptomonnaie pour le graphique

        Args:
            crypto_id: ID de la cryptomonnaie
            period: Période ('1d', '7d', '1m', '3m', '6m', '1y')

        Returns:
            Données historiques
        """
        crypto_config = next((c for c in self.TRACKED_CRYPTOS if c['id'] == crypto_id), None)
        if not crypto_config:
            return {'success': False, 'error': f'Cryptomonnaie {crypto_id} non supportée'}

        if not self.yfinance:
            return {'success': False, 'error': 'Connecteur yFinance non disponible'}

        try:
            symbol = crypto_config['symbol']
            result = self.yfinance.get_historical_data(symbol, period=self._map_period(period))

            if result.get('success'):
                # Adapter le format pour correspondre aux attentes des graphiques
                data = result.get('data', [])
                return {
                    'success': True,
                    'id': crypto_id,
                    'symbol': symbol,
                    'name': crypto_config['name'],
                    'period': period,
                    'data': data,
                    'last_value': data[-1]['close'] if data else None,
                    'first_value': data[0]['close'] if data else None,
                    'change_percent': round(((data[-1]['close'] - data[0]['close']) / data[0]['close']) * 100, 2) if data and len(data) >= 2 else 0,
                    'records': len(data),
                    'timestamp': datetime.now().isoformat()
                }
            else:
                return result

        except Exception as e:
            logger.error(f"[CRYPTO] Erreur historique {crypto_id}: {e}")
            return {'success': False, 'error': str(e)}

    def get_crypto_market_overview(self) -> Dict[str, Any]:
        """
        Récupère une vue d'ensemble du marché des cryptomonnaies

        Returns:
            Vue d'ensemble du marché
        """
        try:
            # Utiliser CoinCap en priorité (gratuit sans clé API)
            if self.coincap:
                cc_data = self.coincap.get_market_overview(limit=100)
                if cc_data.get('success'):
                    return {
                        'success': True,
                        'total_market_cap': cc_data.get('total_market_cap', 0),
                        'total_volume_24h': cc_data.get('total_volume_24h', 0),
                        'btc_dominance': cc_data.get('btc_dominance', 0),
                        'fear_greed_index': 0,  # Non disponible via CoinCap
                        'active_cryptos': cc_data.get('active_cryptos', len(self.TRACKED_CRYPTOS)),
                        'top_coins': cc_data.get('top_coins', []),
                        'timestamp': datetime.now().isoformat(),
                        'source': 'CoinCap'
                    }
                else:
                    logger.warning("[CRYPTO] CoinCap market overview échoué")

            # Fallback sur CoinGecko si CoinCap non disponible
            if self.coingecko:
                cg_data = self.coingecko.get_market_overview(limit=100)
                if cg_data.get('success'):
                    return {
                        'success': True,
                        'total_market_cap': cg_data.get('total_market_cap', 0),
                        'total_volume_24h': cg_data.get('total_volume_24h', 0),
                        'btc_dominance': cg_data.get('btc_dominance', 0),
                        'fear_greed_index': 0,
                        'active_cryptos': cg_data.get('active_cryptos', len(self.TRACKED_CRYPTOS)),
                        'top_coins': cg_data.get('top_coins', []),
                        'timestamp': datetime.now().isoformat(),
                        'source': 'CoinGecko'
                    }
                else:
                    logger.warning("[CRYPTO] CoinGecko market overview échoué")

            # Données par défaut (fallback)
            return {
                'success': True,
                'total_market_cap': 0,
                'total_volume_24h': 0,
                'btc_dominance': 0,
                'fear_greed_index': 0,
                'active_cryptos': len(self.TRACKED_CRYPTOS),
                'timestamp': datetime.now().isoformat(),
                'note': 'Aucune source de données disponible'
            }

        except Exception as e:
            logger.error(f"[CRYPTO] Erreur market overview: {e}")
            return {'success': False, 'error': str(e)}

    def get_crypto_news(self, limit: int = 5) -> Dict[str, Any]:
        """
        Récupère les actualités récentes sur les cryptomonnaies

        Args:
            limit: Nombre maximum d'actualités

        Returns:
            Liste d'actualités
        """
        try:
            # TODO: Implémenter avec une API d'actualités
            return {
                'success': True,
                'news': [],
                'count': 0,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"[CRYPTO] Erreur news: {e}")
            return {'success': False, 'error': str(e)}

    def _map_period(self, period: str) -> str:
        """
        Mappe les périodes du frontend vers les périodes yFinance

        Args:
            period: Période frontend ('1d', '7d', '1m', '3m', '6m', '1y')

        Returns:
            Période yFinance
        """
        mapping = {
            '1d': '1d',
            '7d': '5d',
            '1m': '1mo',
            '3m': '3mo',
            '6m': '6mo',
            '1y': '1y'
        }
        return mapping.get(period, '1mo')

    def validate_crypto_limit(self, current_count: int) -> Dict[str, Any]:
        """
        Vérifie si la limite de cryptomonnaies surveillées est atteinte

        Args:
            current_count: Nombre actuel de cryptomonnaies surveillées

        Returns:
            Statut de validation
        """
        max_limit = 3  # Limite configurable
        return {
            'success': True,
            'current_count': current_count,
            'max_limit': max_limit,
            'can_add': current_count < max_limit,
            'remaining': max(max_limit - current_count, 0)
        }