# calculators.py - Wrappers simplifiés avec calcul HHI amélioré

from typing import Dict, List, Any, Optional
import logging

from .materials.rare_earths import RARE_EARTHS_CATALOG, get_rare_earth
from .materials.semiconductors import SEMICONDUCTORS_CATALOG, get_semiconductor
from .indicators.hhi import SupplyConcentrationIndicator
from .indicators.geopolitical_risk import GeopoliticalRiskIndicator
from .indicators.price_volatility import PriceVolatilityIndicator
from .indicators.trade_dependency import TradeDependencyIndicator

logger = logging.getLogger(__name__)


class HHICalculator:
    def __init__(self, world_bank_client=None):
        self.indicator = SupplyConcentrationIndicator(world_bank_client)
        self.wb_client = world_bank_client

    def calculate(self, material_code: str, use_dynamic: bool = True) -> Dict[str, Any]:
        """
        Calcule le HHI avec priorité aux données dynamiques
        
        Args:
            material_code: Code du matériau
            use_dynamic: Essayer d'abord le calcul dynamique
            
        Returns:
            Résultats du calcul HHI
        """
        material = get_rare_earth(material_code) or get_semiconductor(material_code)

        if not material:
            return {'success': False, 'error': f'Material {material_code} not found'}

        # 1. Essayer d'abord le calcul dynamique
        if use_dynamic and self.wb_client:
            dynamic_hhi = self.indicator.calculate_hhi_from_production_data(material_code)
            
            if dynamic_hhi and 'hhi' in dynamic_hhi:
                logger.info(f"[HHI] Données dynamiques pour {material_code}: HHI={dynamic_hhi['hhi']}")
                
                return {
                    'success': True,
                    'material_code': material_code,
                    'hhi_score': dynamic_hhi['hhi'],
                    'risk_level': self.indicator.get_concentration_level(dynamic_hhi['hhi']),
                    'risk_score': self.indicator.get_risk_score(dynamic_hhi['hhi']),
                    'top_producers': self._format_producers(dynamic_hhi.get('market_shares', {})),
                    'data_source': dynamic_hhi.get('data_source', 'world_bank_dynamic'),
                    'year': dynamic_hhi.get('year', 2023),
                    'is_dynamic': True
                }

        # 2. Fallback: utiliser HHI statique du catalogue
        hhi_score = material.get('supply_concentration_hhi', 0.0)
        top_producers = material.get('top_producers', [])

        logger.info(f"[HHI] Fallback catalogue pour {material_code}: HHI={hhi_score}")

        return {
            'success': True,
            'material_code': material_code,
            'hhi_score': hhi_score,
            'risk_level': self.indicator.get_concentration_level(hhi_score),
            'risk_score': self.indicator.get_risk_score(hhi_score),
            'top_producers': top_producers,
            'data_source': 'catalog_fallback',
            'is_dynamic': False
        }

    def _format_producers(self, market_shares: Dict[str, float]) -> List[Dict]:
        """Formate les producteurs pour le frontend"""
        if not market_shares:
            return []
        
        return [
            {
                'country': country,
                'share': round(share * 100, 2),  # Convertir en pourcentage
                'absolute': None  # Non disponible dans les données dynamiques
            }
            for country, share in sorted(
                market_shares.items(), 
                key=lambda x: x[1], 
                reverse=True
            )
        ]


class GeopoliticalRiskCalculator:
    def __init__(self, world_bank_client=None):
        self.indicator = GeopoliticalRiskIndicator(world_bank_client)

    def calculate(self, material_or_country: str) -> Dict[str, Any]:
        """Calcule le risque geopolitique. Delegue a GeopoliticalRiskIndicator."""
        try:
            return self.indicator.calculate_risk_for_material(material_or_country)
        except Exception as e:
            logger.warning("[GeoRisk] Erreur calcul pour %s: %s", material_or_country, e)
            return {
                'success': False,
                'code': material_or_country,
                'error': str(e),
                'risk_score': 50,
                'data_source': 'error_fallback'
            }


class PriceVolatilityCalculator:
    def __init__(self, yfinance_client=None):
        self.indicator = PriceVolatilityIndicator(yfinance_client)
        self.yfinance_client = yfinance_client

    def calculate(self, material_code: str, period: str = '1y') -> Dict[str, Any]:
        """
        Calcule la volatilité des prix avec données réelles
        
        Args:
            material_code: Code du matériau
            period: Période d'analyse
            
        Returns:
            Résultats de volatilité
        """
        # Récupérer les proxies du matériau
        material = get_rare_earth(material_code) or get_semiconductor(material_code)
        
        if not material:
            return {'success': False, 'error': f'Material {material_code} not found'}
        
        ticker_symbols = material.get('yfinance_proxies', [])
        
        if not ticker_symbols:
            logger.warning(f"Aucun proxy yFinance pour {material_code}")
            return self._get_fallback_volatility(material_code, material)
        
        # Essayer de récupérer les données réelles
        if self.yfinance_client:
            try:
                # Importer yfinance si disponible
                import yfinance as yf
                
                # Télécharger les données pour tous les tickers
                all_data = {}
                for ticker in ticker_symbols:
                    try:
                        ticker_obj = yf.Ticker(ticker)
                        hist = ticker_obj.history(period=period)
                        
                        if not hist.empty:
                            all_data[ticker] = hist['Close'].tolist()
                            logger.debug(f"[PRICE] {ticker}: {len(hist)} jours de données")
                    except Exception as e:
                        logger.warning(f"Erreur ticker {ticker}: {e}")
                        continue
                
                if not all_data:
                    logger.warning(f"Aucune donnée yFinance pour {material_code}")
                    return self._get_fallback_volatility(material_code, material)
                
                # Calculer la moyenne des proxies
                aggregated_prices = self._aggregate_prices(all_data)
                
                if len(aggregated_prices) < 10:
                    logger.warning(f"Pas assez de données pour {material_code}")
                    return self._get_fallback_volatility(material_code, material)
                
                # Calculer la volatilité
                returns = [
                    (aggregated_prices[i] - aggregated_prices[i-1]) / aggregated_prices[i-1]
                    for i in range(1, len(aggregated_prices))
                    if aggregated_prices[i-1] > 0
                ]
                
                if not returns:
                    return self._get_fallback_volatility(material_code, material)
                
                volatility = self.indicator.calculate_volatility(aggregated_prices)
                max_dd = self.indicator.calculate_max_drawdown(aggregated_prices)
                cv = self.indicator.calculate_coefficient_variation(aggregated_prices)
                
                risk_level = "LOW"
                if volatility > 75: risk_level = "EXTREME"
                elif volatility > 50: risk_level = "VERY_HIGH"
                elif volatility > 30: risk_level = "HIGH"
                elif volatility > 15: risk_level = "MODERATE"
                
                return {
                    'success': True,
                    'material_code': material_code,
                    'period': period,
                    'annualized_volatility': round(volatility, 2),
                    'max_drawdown': round(max_dd, 2),
                    'coefficient_variation': round(cv, 2),
                    'risk_level': risk_level,
                    'data_source': 'yfinance_real',
                    'proxies_used': list(all_data.keys()),
                    'price_history': aggregated_prices[:100]  # Envoyer les 100 derniers prix
                }
                
            except ImportError:
                logger.error("yFinance non installé")
                return self._get_fallback_volatility(material_code, material)
            except Exception as e:
                logger.error(f"Erreur calcul volatilité {material_code}: {e}")
                return self._get_fallback_volatility(material_code, material)
        
        return self._get_fallback_volatility(material_code, material)

    def _aggregate_prices(self, all_data: Dict[str, List[float]]) -> List[float]:
        """Agrège les prix de plusieurs tickers"""
        # Normaliser et moyenner
        min_length = min(len(prices) for prices in all_data.values())
        
        aggregated = []
        for i in range(min_length):
            prices_at_i = [prices[i] for prices in all_data.values()]
            aggregated.append(sum(prices_at_i) / len(prices_at_i))
        
        return aggregated

    def _get_fallback_volatility(self, material_code: str, material: Dict) -> Dict[str, Any]:
        """Données de fallback quand yFinance échoue"""
        volatility_level = material.get('price_volatility_index', 'MEDIUM')
        
        volatility_map = {
            'LOW': 15,
            'MEDIUM': 30,
            'HIGH': 50,
            'VERY_HIGH': 70,
            'EXTREME': 90
        }
        
        volatility = volatility_map.get(volatility_level, 30)
        max_dd = volatility * 0.7  # Estimation
        cv = volatility * 0.5      # Estimation
        
        return {
            'success': True,
            'material_code': material_code,
            'annualized_volatility': volatility,
            'max_drawdown': max_dd,
            'coefficient_variation': cv,
            'risk_level': volatility_level,
            'data_source': 'fallback_estimate',
            'is_estimate': True,
            'donnees_reelles': False,
            'note': 'Donnees estimees (catalogue statique) — yFinance non disponible'
        }


class TradeDependencyCalculator:
    def __init__(self, eurostat_client=None, comtrade_client=None):
        self.indicator = TradeDependencyIndicator(
            eurostat_client=eurostat_client,
            comtrade_client=comtrade_client
        )