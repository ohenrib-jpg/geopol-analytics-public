# Nouveau fichier: data_unifier.py

class MaterialDataUnifier:
    """
    Unifie les données provenant de multiples sources pour un matériau.
    Priorité: Données réelles > Référence > Simulées
    """
    
    def __init__(self, data_collector, hhi_calculator, price_calculator):
        self.collector = data_collector
        self.hhi_calc = hhi_calculator
        self.price_calc = price_calculator
        
    def get_unified_material_data(self, material_code: str, region: str = "EU27"):
        """
        Récupère TOUTES les données disponibles pour un matériau.
        """
        
        from .materials import STRATEGIC_MATERIALS
        
        material_info = STRATEGIC_MATERIALS.get(material_code.upper())
        if not material_info:
            return None
        
        result = {
            'material_code': material_code,
            'timestamp': datetime.now().isoformat(),
            'region': region,
            'data_quality': {},
            'sources': {}
        }
        
        # 1. Données de production (pour HHI)
        production_data = self.collector.get_mineral_production_data(
            material_code,
            wb_indicator=material_info.get('world_bank_indicator'),
            countries=material_info.get('main_producers', [])
        )
        
        if production_data:
            hhi_dynamic = self.hhi_calc.calculate_hhi_from_production_data(material_code)
            if hhi_dynamic:
                result['hhi'] = hhi_dynamic
                result['data_quality']['hhi'] = 'REAL'
                result['sources']['hhi'] = 'WORLD_BANK'
        
        # 2. Données de prix
        price_data = self.collector.get_price_history(
            material_info.get('yfinance_proxies', []),
            days=365
        )
        
        if price_data:
            # Calculer volatilité
            volatility_data = self.price_calc.calculate_volatility(
                price_data,
                material_code=material_code
            )
            result['price'] = {
                'data': price_data,
                'volatility': volatility_data,
                'last_update': datetime.now().isoformat()
            }
            result['data_quality']['price'] = 'REAL'
            result['sources']['price'] = 'YFINANCE'
        
        # 3. Données de commerce
        trade_data = self.collector.get_trade_data(
            cn_code=material_info.get('eurostat_cn_code'),
            region_code=region
        )
        
        if trade_data:
            result['trade'] = trade_data
            result['data_quality']['trade'] = 'REAL'
            result['sources']['trade'] = 'EUROSTAT'
        
        # 4. Données gouvernance
        if material_info.get('main_producers'):
            governance_data = self.collector.get_wgi_governance_scores(
                material_info['main_producers']
            )
            if governance_data:
                result['governance'] = governance_data
                result['data_quality']['governance'] = 'REAL'
                result['sources']['governance'] = 'WORLD_BANK_WGI'
        
        # 5. Compléter avec données catalogue si manquantes
        self._add_catalog_fallback_data(result, material_info)
        
        return result
    
    def _add_catalog_fallback_data(self, result, material_info):
        """
        Ajoute des données de fallback du catalogue si données réelles manquantes.
        """
        
        if 'hhi' not in result:
            result['hhi'] = {
                'hhi': material_info.get('supply_concentration_hhi', 0.5),
                'data_source': 'CATALOG_FALLBACK',
                'note': 'Données de référence CRM Act 2023'
            }
            result['data_quality']['hhi'] = 'FALLBACK'
            
        if 'price' not in result:
            volatility_level = material_info.get('price_volatility_index', 'MEDIUM')
            volatility_map = {
                'LOW': 15,
                'MEDIUM': 30,
                'HIGH': 50,
                'VERY_HIGH': 70,
                'EXTREME': 90
            }
            
            result['price'] = {
                'volatility': {
                    'annual_volatility': volatility_map.get(volatility_level, 30),
                    'max_drawdown': 25,
                    'risk_level': volatility_level
                },
                'data_source': 'CATALOG_FALLBACK',
                'note': 'Volatilité estimée basée sur catégorie'
            }
            result['data_quality']['price'] = 'ESTIMATED'