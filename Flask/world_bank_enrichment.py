# Flask/world_bank_enrichment.py
"""
Module d'enrichissement amélioré des données avec World Bank API
Version améliorée : gestion de cache, validation, et intégration transparente
"""

import logging
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timedelta
import json
import os
import re
import requests
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)

# Configuration
CACHE_DURATION_HOURS = 24
MAX_RETRIES = 3
REQUEST_TIMEOUT = 15

# Mapping étendu des indicateurs Eurostat vers World Bank
EUROSTAT_TO_WB_MAPPING = {
    # Macroéconomie
    'gdp': {
        'wb_indicator': 'NY.GDP.MKTP.CD',  # PIB en USD courants
        'wb_indicator_growth': 'NY.GDP.MKTP.KD.ZG',  # Croissance PIB
        'unit_conversion': 1e9,  # Convertir en milliards
        'category': 'macro'
    },
    'gdp_growth': {
        'wb_indicator': 'NY.GDP.MKTP.KD.ZG',
        'unit': '%',
        'category': 'macro'
    },
    
    # Marché du travail
    'unemployment': {
        'wb_indicator': 'SL.UEM.TOTL.ZS',
        'unit': '%',
        'category': 'employment'
    },
    'employment_rate': {
        'wb_indicator': 'SL.EMP.TOTL.SP.ZS',
        'unit': '%',
        'category': 'employment'
    },
    
    # Prix et inflation
    'hicp': {
        'wb_indicator': 'FP.CPI.TOTL.ZG',
        'unit': '%',
        'category': 'prices'
    },
    'inflation': {
        'wb_indicator': 'FP.CPI.TOTL.ZG',
        'unit': '%',
        'category': 'prices'
    },
    
    # Commerce extérieur
    'trade_balance': {
        'wb_indicator': 'NE.RSB.GNFS.CD',
        'unit_conversion': 1e6,  # Convertir en millions
        'category': 'trade'
    },
    'exports': {
        'wb_indicator': 'NE.EXP.GNFS.CD',
        'unit_conversion': 1e6,
        'category': 'trade'
    },
    'imports': {
        'wb_indicator': 'NE.IMP.GNFS.CD',
        'unit_conversion': 1e6,
        'category': 'trade'
    },
    
    # Inégalités et pauvreté
    'gini': {
        'wb_indicator': 'SI.POV.GINI',
        'unit': 'points',
        'category': 'inequality'
    },
    'poverty_rate': {
        'wb_indicator': 'SI.POV.NAHC',
        'unit': '%',
        'category': 'inequality'
    },
    
    # Dette publique
    'public_debt': {
        'wb_indicator': 'GC.DOD.TOTL.GD.ZS',
        'unit': '% of GDP',
        'category': 'finance'
    },
    
    # Dépenses santé/éducation
    'health_expenditure': {
        'wb_indicator': 'SH.XPD.CHEX.GD.ZS',
        'unit': '% of GDP',
        'category': 'social'
    },
    'education_expenditure': {
        'wb_indicator': 'SE.XPD.TOTL.GD.ZS',
        'unit': '% of GDP',
        'category': 'social'
    }
}

# Mapping des codes pays/régions
COUNTRY_CODE_MAPPING = {
    # Europe
    'EU27_2020': 'EUU',  # European Union dans World Bank
    'EU28': 'EUU',
    'FR': 'FRA',
    'DE': 'DEU',
    'IT': 'ITA',
    'ES': 'ESP',
    'UK': 'GBR',
    'GB': 'GBR',
    'NL': 'NLD',
    'BE': 'BEL',
    'SE': 'SWE',
    'PL': 'POL',
    
    # Amériques
    'US': 'USA',
    'CA': 'CAN',
    'BR': 'BRA',
    'MX': 'MEX',
    
    # Asie
    'CN': 'CHN',
    'JP': 'JPN',
    'IN': 'IND',
    'KR': 'KOR',
    'AU': 'AUS',
    
    # Afrique
    'ZA': 'ZAF',
    'NG': 'NGA',
    'EG': 'EGY'
}

@dataclass
class WBCacheEntry:
    """Entrée de cache pour les données World Bank"""
    data: Dict
    timestamp: datetime
    indicator_id: str
    country_code: str
    years: List[int]

class EnhancedWorldBankEnrichment:
    """
    Module d'enrichissement World Bank amélioré avec cache et validation
    """
    
    def __init__(self, wb_client=None, cache_dir: str = 'instance/cache/world_bank'):
        """
        Args:
            wb_client: Instance de WorldBankConnector (optionnel)
            cache_dir: Répertoire pour le cache
        """
        self.wb_client = wb_client
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        
        # Cache en mémoire pour performance
        self.memory_cache = {}
        
        # Taux de conversion (approximatif, à mettre à jour périodiquement)
        self.exchange_rates = {
            'USD_EUR': 0.92,
            'EUR_USD': 1.09,
            'USD_GBP': 0.79,
            'GBP_USD': 1.27,
            'USD_JPY': 148.5,
            'JPY_USD': 0.0067
        }
        
        logger.info("[OK] Enhanced World Bank Enrichment initialisé")
    
    def enrich_with_world_bank(self, 
                              indicator_id: str, 
                              region: str = 'EU27_2020',
                              fallback_data: Optional[Dict] = None,
                              max_years: int = 10) -> Dict[str, Any]:
        """
        Enrichit les données avec World Bank en priorité
        
        Args:
            indicator_id: ID de l'indicateur
            region: Code région/pays
            fallback_data: Données de fallback si World Bank échoue
            max_years: Nombre max d'années à récupérer
        
        Returns:
            Données enrichies avec World Bank ou fallback
        """
        # Vérifier si l'indicateur est mappé
        if indicator_id not in EUROSTAT_TO_WB_MAPPING:
            logger.warning(f"[WARN] Indicateur {indicator_id} non mappé vers World Bank")
            return self._get_fallback_result(indicator_id, region, fallback_data)
        
        # Convertir le code région
        wb_country = self._convert_country_code(region)
        if not wb_country:
            logger.warning(f"[WARN] Code région {region} non reconnu par World Bank")
            return self._get_fallback_result(indicator_id, region, fallback_data)
        
        # Récupérer les données World Bank
        wb_config = EUROSTAT_TO_WB_MAPPING[indicator_id]
        wb_indicator = wb_config.get('wb_indicator')
        
        if not wb_indicator:
            return self._get_fallback_result(indicator_id, region, fallback_data)
        
        logger.info(f"[SEARCH] Enrichissement {indicator_id} pour {region} via World Bank...")
        
        # Essayer plusieurs stratégies
        strategies = [
            self._try_direct_wb_api,
            self._try_wb_client,
            self._try_wb_website
        ]
        
        for strategy in strategies:
            try:
                wb_data = strategy(wb_indicator, wb_country, max_years)
                if wb_data and self._validate_wb_data(wb_data, indicator_id):
                    enriched = self._process_wb_data(wb_data, indicator_id, wb_config, region)
                    if enriched:
                        logger.info(f"[OK] {indicator_id} enrichi via {strategy.__name__}")
                        return enriched
            except Exception as e:
                logger.debug(f"Stratégie {strategy.__name__} échouée: {e}")
                continue
        
        # Si tout échoue, retourner fallback
        logger.warning(f"[WARN] Toutes les stratégies World Bank échouées pour {indicator_id}")
        return self._get_fallback_result(indicator_id, region, fallback_data)
    
    def _try_direct_wb_api(self, indicator: str, country: str, years: int) -> Optional[Dict]:
        """Essaie l'API World Bank directe (sans client dédié)"""
        cache_key = f"{indicator}_{country}_{years}"
        
        # Vérifier le cache
        cached = self._get_from_cache(cache_key)
        if cached:
            logger.debug(f"Utilisation cache pour {indicator}")
            return cached
        
        try:
            # URL API World Bank (version JSON)
            url = "https://api.worldbank.org/v2/country"
            
            params = {
                'format': 'json',
                'per_page': years + 5,  # Récupérer un peu plus
                'date': f'2000:{datetime.now().year}'
            }
            
            # Construire l'URL complète
            full_url = f"{url}/{country}/indicator/{indicator}"
            
            response = requests.get(full_url, params=params, timeout=REQUEST_TIMEOUT)
            
            if response.status_code == 200:
                data = response.json()
                
                # Valider et parser
                parsed = self._parse_wb_api_response(data, indicator, country)
                if parsed:
                    # Mettre en cache
                    self._save_to_cache(cache_key, parsed)
                    return parsed
                    
        except Exception as e:
            logger.debug(f"API directe World Bank échouée: {e}")
        
        return None
    
    def _try_wb_client(self, indicator: str, country: str, years: int) -> Optional[Dict]:
        """Utilise le client World Bank dédié si disponible"""
        if not self.wb_client:
            return None
        
        try:
            # Méthode dépendante de l'implémentation du client
            if hasattr(self.wb_client, 'fetch_indicators'):
                data = self.wb_client.fetch_indicators(country, [indicator])
                return self._parse_wb_client_response(data, indicator, country)
            elif hasattr(self.wb_client, 'get_indicator'):
                data = self.wb_client.get_indicator(indicator, country, years)
                return data
        except Exception as e:
            logger.debug(f"Client World Bank échoué: {e}")
        
        return None
    
    def _try_wb_website(self, indicator: str, country: str, years: int) -> Optional[Dict]:
        """Essaie de scraper le site World Bank (fallback)"""
        try:
            # URL du site World Bank pour l'indicateur
            url = f"https://data.worldbank.org/indicator/{indicator}"
            
            response = requests.get(url, timeout=REQUEST_TIMEOUT)
            
            if response.status_code == 200:
                # Chercher des données JSON dans la page
                json_pattern = r'window\.__DATA__\s*=\s*({.*?});'
                match = re.search(json_pattern, response.text, re.DOTALL)
                
                if match:
                    try:
                        data = json.loads(match.group(1))
                        return self._parse_wb_website_data(data, indicator, country)
                    except json.JSONDecodeError:
                        pass
                
                # Fallback: chercher des données dans les tableaux
                return self._scrape_wb_tables(response.text, indicator, country)
                
        except Exception as e:
            logger.debug(f"Site World Bank échoué: {e}")
        
        return None
    
    def _parse_wb_api_response(self, data: List, indicator: str, country: str) -> Optional[Dict]:
        """Parse la réponse JSON de l'API World Bank"""
        try:
            if not data or len(data) < 2:
                return None
            
            # La structure World Bank: [metadata, data]
            metadata = data[0]
            indicators = data[1]
            
            if not indicators:
                return None
            
            # Extraire les valeurs valides
            values = []
            for item in indicators:
                if item.get('value') is not None:
                    try:
                        year = int(item.get('date', 0))
                        value = float(item.get('value'))
                        
                        # Validation basique
                        if 1900 <= year <= datetime.now().year:
                            values.append({
                                'year': year,
                                'value': value,
                                'country': item.get('countryiso3code', country)
                            })
                    except (ValueError, TypeError):
                        continue
            
            if not values:
                return None
            
            # Trier par année
            values.sort(key=lambda x: x['year'], reverse=True)
            
            # Dernière valeur
            latest = values[0]
            
            # Calculer la croissance si possible
            growth = None
            if len(values) > 1:
                previous = values[1]
                if previous['value'] != 0:
                    growth = ((latest['value'] - previous['value']) / previous['value']) * 100
            
            return {
                'indicator': indicator,
                'country': country,
                'latest_value': latest['value'],
                'latest_year': latest['year'],
                'growth': growth,
                'values': values[:10],  # 10 dernières années
                'count': len(values),
                'source': 'World Bank API',
                'retrieved_at': datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Erreur parsing API World Bank: {e}")
            return None
    
    def _parse_wb_client_response(self, data: Dict, indicator: str, country: str) -> Optional[Dict]:
        """Parse la réponse d'un client World Bank personnalisé"""
        # À adapter selon votre implémentation de client
        if not data or 'values' not in data:
            return None
        
        values = data.get('values', [])
        if not values:
            return None
        
        # Trier par année
        values.sort(key=lambda x: x.get('year', 0), reverse=True)
        
        latest = values[0]
        
        return {
            'indicator': indicator,
            'country': country,
            'latest_value': latest.get('value'),
            'latest_year': latest.get('year'),
            'values': values[:10],
            'source': 'World Bank Client',
            'retrieved_at': datetime.now().isoformat()
        }
    
    def _parse_wb_website_data(self, data: Dict, indicator: str, country: str) -> Optional[Dict]:
        """Parse les données du site World Bank"""
        # Implémentation basique - à adapter selon la structure réelle
        try:
            # Chercher les données par pays
            country_data = None
            for item in data.get('countries', []):
                if item.get('code') == country:
                    country_data = item
                    break
            
            if not country_data:
                return None
            
            # Extraire les valeurs
            values = []
            for year_str, value in country_data.get('data', {}).items():
                if value is not None:
                    try:
                        year = int(year_str)
                        float_val = float(value)
                        values.append({
                            'year': year,
                            'value': float_val
                        })
                    except (ValueError, TypeError):
                        continue
            
            if not values:
                return None
            
            values.sort(key=lambda x: x['year'], reverse=True)
            latest = values[0]
            
            return {
                'indicator': indicator,
                'country': country,
                'latest_value': latest['value'],
                'latest_year': latest['year'],
                'values': values[:10],
                'source': 'World Bank Website',
                'retrieved_at': datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Erreur parsing site World Bank: {e}")
            return None
    
    def _scrape_wb_tables(self, html: str, indicator: str, country: str) -> Optional[Dict]:
        """Scrape les tableaux HTML du site World Bank"""
        # Implémentation simplifiée
        try:
            # Chercher les tableaux de données
            table_pattern = r'<table[^>]*data-indicator-code="[^"]*"[^>]*>(.*?)</table>'
            matches = re.findall(table_pattern, html, re.DOTALL | re.IGNORECASE)
            
            if not matches:
                return None
            
            # Pour chaque tableau, extraire les données
            values = []
            
            for table_html in matches:
                # Chercher les lignes de données
                row_pattern = r'<tr[^>]*>(.*?)</tr>'
                rows = re.findall(row_pattern, table_html, re.DOTALL)
                
                for row in rows:
                    # Chercher année et valeur
                    year_match = re.search(r'(\d{4})', row)
                    value_match = re.search(r'([\d,\.]+)', row)
                    
                    if year_match and value_match:
                        try:
                            year = int(year_match.group(1))
                            value = float(value_match.group(1).replace(',', ''))
                            values.append({
                                'year': year,
                                'value': value
                            })
                        except (ValueError, TypeError):
                            continue
            
            if not values:
                return None
            
            values.sort(key=lambda x: x['year'], reverse=True)
            latest = values[0]
            
            return {
                'indicator': indicator,
                'country': country,
                'latest_value': latest['value'],
                'latest_year': latest['year'],
                'values': values[:5],  # Limiter
                'source': 'World Bank Scraping',
                'retrieved_at': datetime.now().isoformat(),
                'confidence': 'low'
            }
            
        except Exception as e:
            logger.error(f"Erreur scraping tableaux World Bank: {e}")
            return None
    
    def _validate_wb_data(self, data: Dict, indicator_id: str) -> bool:
        """Valide les données World Bank"""
        try:
            if not data or 'latest_value' not in data:
                return False
            
            value = data['latest_value']
            if value is None:
                return False
            
            # Plages de validation selon l'indicateur
            validation_rules = {
                'gdp': lambda v: 0 <= v <= 1e15,  # PIB en USD
                'gdp_growth': lambda v: -50 <= v <= 50,
                'unemployment': lambda v: 0 <= v <= 100,
                'inflation': lambda v: -50 <= v <= 500,
                'gini': lambda v: 0 <= v <= 100,
                'trade_balance': lambda v: -1e12 <= v <= 1e12,
                'default': lambda v: True
            }
            
            validator = validation_rules.get(indicator_id, validation_rules['default'])
            return validator(value)
            
        except Exception:
            return False
    
    def _process_wb_data(self, wb_data: Dict, indicator_id: str, 
                        config: Dict, region: str) -> Dict[str, Any]:
        """Traite et formate les données World Bank"""
        # Noms d'indicateurs
        indicator_names = {
            'gdp': 'Produit Intérieur Brut (PIB)',
            'gdp_growth': 'Croissance du PIB',
            'unemployment': 'Taux de chômage',
            'inflation': 'Taux d\'inflation',
            'trade_balance': 'Balance commerciale',
            'gini': 'Indice GINI (inégalités)',
            'public_debt': 'Dette publique',
            'health_expenditure': 'Dépenses de santé',
            'education_expenditure': 'Dépenses d\'éducation'
        }
        
        # Unités par défaut
        default_units = {
            'gdp': 'USD',
            'gdp_growth': '%',
            'unemployment': '%',
            'inflation': '%',
            'trade_balance': 'USD',
            'gini': 'points',
            'public_debt': '% du PIB',
            'health_expenditure': '% du PIB',
            'education_expenditure': '% du PIB'
        }
        
        # Appliquer les conversions d'unités
        value = wb_data['latest_value']
        unit = config.get('unit', default_units.get(indicator_id, ''))
        
        # Conversion monétaire si nécessaire
        if 'unit_conversion' in config:
            value = value / config['unit_conversion']
            if config['unit_conversion'] == 1e9:
                unit = 'Milliards USD'
            elif config['unit_conversion'] == 1e6:
                unit = 'Millions USD'
        
        # Conversion USD vers EUR pour l'Europe
        if region in ['EU27_2020', 'FR', 'DE', 'IT', 'ES'] and 'USD' in unit:
            value = value * self.exchange_rates.get('USD_EUR', 0.92)
            unit = unit.replace('USD', '€')
        
        # Calculer les variations si historique disponible
        change = 0
        change_percent = 0
        historical = []
        
        if 'values' in wb_data and len(wb_data['values']) > 1:
            values = wb_data['values']
            previous = values[1] if len(values) > 1 else values[0]
            
            change = value - previous['value']
            if previous['value'] != 0:
                change_percent = (change / previous['value']) * 100
            
            # Préparer l'historique
            for item in values[:5]:  # 5 dernières années
                hist_value = item['value']
                if 'unit_conversion' in config:
                    hist_value = hist_value / config['unit_conversion']
                
                historical.append({
                    'year': item['year'],
                    'value': round(hist_value, 2)
                })
        
        # Fiabilité selon la source
        source_confidence = {
            'World Bank API': 'high',
            'World Bank Client': 'high',
            'World Bank Website': 'medium',
            'World Bank Scraping': 'low'
        }
        
        confidence = source_confidence.get(wb_data.get('source', ''), 'medium')
        
        return {
            'success': True,
            'indicator_id': indicator_id,
            'indicator_name': indicator_names.get(indicator_id, indicator_id),
            'value': round(value, 3),
            'previous_value': round(value - change, 3) if change != 0 else round(value, 3),
            'change': round(change, 3),
            'change_percent': round(change_percent, 2),
            'unit': unit,
            'period': str(wb_data.get('latest_year', datetime.now().year - 1)),
            'source': f'World Bank ({wb_data.get("source", "API")})',
            'description': f'Données {indicator_names.get(indicator_id, indicator_id)} via World Bank',
            'category': config.get('category', 'unknown'),
            'reliability': confidence,
            'last_update': datetime.now().isoformat(),
            'historical': historical,
            'metadata': {
                'wb_indicator': config.get('wb_indicator'),
                'wb_country': wb_data.get('country'),
                'data_points': wb_data.get('count', 0),
                'raw_source': wb_data.get('source')
            }
        }
    
    def _convert_country_code(self, eurostat_code: str) -> Optional[str]:
        """Convertit un code Eurostat en code World Bank"""
        # Essayer le mapping direct
        wb_code = COUNTRY_CODE_MAPPING.get(eurostat_code.upper())
        
        if wb_code:
            return wb_code
        
        # Essayer de deviner
        if eurostat_code.startswith('EU'):
            return 'EUU'  # European Union
        elif len(eurostat_code) == 2:
            # Essayer comme code ISO
            return eurostat_code.upper()
        
        return None
    
    def _get_fallback_result(self, indicator_id: str, region: str, 
                           fallback_data: Optional[Dict]) -> Dict[str, Any]:
        """Retourne les données de fallback"""
        if fallback_data and fallback_data.get('success'):
            # Enrichir les données fallback existantes
            fallback_data['source'] = f"{fallback_data.get('source', 'Fallback')} (WB échoué)"
            fallback_data['reliability'] = 'low'
            return fallback_data
        
        # API World Bank indisponible — pas de données inventées
        return {
            'success': False,
            'indicator_id': indicator_id,
            'indicator_name': indicator_id.replace('_', ' ').title(),
            'value': None,
            'unit': None,
            'period': None,
            'source': 'unavailable',
            'reliability': 'unavailable',
            'last_update': datetime.now().isoformat(),
            'note': 'API World Bank temporairement indisponible'
        }
    
    def _get_from_cache(self, cache_key: str) -> Optional[Dict]:
        """Récupère depuis le cache"""
        # Cache mémoire
        if cache_key in self.memory_cache:
            entry = self.memory_cache[cache_key]
            if datetime.now() - entry.timestamp < timedelta(hours=CACHE_DURATION_HOURS):
                return entry.data
        
        # Cache fichier
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.json")
        if os.path.exists(cache_file):
            cache_age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))
            if cache_age < timedelta(hours=CACHE_DURATION_HOURS):
                try:
                    with open(cache_file, 'r') as f:
                        data = json.load(f)
                    # Mettre en cache mémoire
                    self.memory_cache[cache_key] = WBCacheEntry(
                        data=data,
                        timestamp=datetime.now(),
                        indicator_id='',
                        country_code='',
                        years=[]
                    )
                    return data
                except:
                    pass
        
        return None
    
    def _save_to_cache(self, cache_key: str, data: Dict):
        """Sauvegarde dans le cache"""
        # Cache mémoire
        self.memory_cache[cache_key] = WBCacheEntry(
            data=data,
            timestamp=datetime.now(),
            indicator_id=data.get('indicator', ''),
            country_code=data.get('country', ''),
            years=[item['year'] for item in data.get('values', [])]
        )
        
        # Cache fichier
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.json")
        try:
            with open(cache_file, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.warning(f"Erreur sauvegarde cache: {e}")
    
    def clear_cache(self, older_than_days: int = 7):
        """Nettoie le cache"""
        try:
            for filename in os.listdir(self.cache_dir):
                if filename.endswith('.json'):
                    filepath = os.path.join(self.cache_dir, filename)
                    file_age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(filepath))
                    if file_age.days > older_than_days:
                        os.remove(filepath)
            
            self.memory_cache.clear()
            logger.info(f"[OK] Cache World Bank nettoyé (> {older_than_days} jours)")
        except Exception as e:
            logger.error(f"Erreur nettoyage cache: {e}")
    
    def get_trade_data_by_country(self, country_code: str, year: int = None) -> Dict[str, Any]:
        """
        Récupère les données de commerce extérieur complètes
        
        Args:
            country_code: Code pays
            year: Année spécifique (optionnel)
        """
        wb_country = self._convert_country_code(country_code)
        if not wb_country:
            return {
                'success': False,
                'error': f'Code pays {country_code} non supporté'
            }
        
        # Récupérer exports et imports
        exports_data = self.enrich_with_world_bank('exports', country_code)
        imports_data = self.enrich_with_world_bank('imports', country_code)
        
        if not exports_data.get('success') or not imports_data.get('success'):
            return {
                'success': False,
                'error': 'Impossible de récupérer les données de commerce'
            }
        
        # Calculer la balance
        exports = exports_data.get('value', 0)
        imports = imports_data.get('value', 0)
        balance = exports - imports
        
        # Calculer le ratio de dépendance
        total_trade = exports + imports
        dependency_ratio = (imports / total_trade * 100) if total_trade > 0 else 0
        
        return {
            'success': True,
            'country': country_code,
            'year': year or exports_data.get('period', '2023'),
            'exports': round(exports, 2),
            'imports': round(imports, 2),
            'trade_balance': round(balance, 2),
            'dependency_ratio': round(dependency_ratio, 2),
            'unit': exports_data.get('unit', 'USD'),
            'source': 'World Bank',
            'data_sources': {
                'exports': exports_data.get('source'),
                'imports': imports_data.get('source')
            },
            'reliability': min(
                exports_data.get('reliability', 'medium'),
                imports_data.get('reliability', 'medium')
            )
        }

# Classe de compatibilité
class WorldBankEnrichment(EnhancedWorldBankEnrichment):
    """
    Classe de compatibilité pour l'ancien code
    """
    def enrich_indicator_data(self, eurostat_result: Dict[str, Any],
                             indicator_id: str,
                             region: str = 'EU27_2020') -> Dict[str, Any]:
        """
        Compatibilité avec l'ancienne méthode
        """
        # Si Eurostat a réussi, retourner tel quel
        if eurostat_result.get('success'):
            return eurostat_result
        
        # Sinon, enrichir avec World Bank
        return self.enrich_with_world_bank(indicator_id, region, eurostat_result)

# Exports
__all__ = [
    'EnhancedWorldBankEnrichment',
    'WorldBankEnrichment',
    'EUROSTAT_TO_WB_MAPPING',
    'COUNTRY_CODE_MAPPING'
]

# Test
if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    
    print("="*60)
    print("🧪 TEST WORLD BANK ENRICHMENT AMÉLIORÉ")
    print("="*60)
    
    enricher = EnhancedWorldBankEnrichment()
    
    # Test indicateurs
    test_indicators = ['gdp', 'unemployment', 'inflation', 'gini']
    
    for indicator in test_indicators:
        print(f"\n[SEARCH] Test {indicator} pour France...")
        data = enricher.enrich_with_world_bank(indicator, 'FR')
        
        if data.get('success'):
            print(f"[OK] {data['indicator_name']}: {data['value']} {data['unit']}")
            print(f"   Période: {data['period']}")
            print(f"   Source: {data['source']}")
            print(f"   Fiabilité: {data.get('reliability', 'N/A')}")
            
            if 'change_percent' in data:
                change_sign = '+' if data['change'] > 0 else ''
                print(f"   Variation: {change_sign}{data['change_percent']}%")
        else:
            print(f"[ERROR] Échec: {data.get('error', 'Unknown')}")
    
    # Test données de commerce
    print(f"\n[DATA] Test données commerce pour Allemagne...")
    trade_data = enricher.get_trade_data_by_country('DE')
    
    if trade_data.get('success'):
        print(f"[OK] Exports: {trade_data['exports']} {trade_data['unit']}")
        print(f"   Imports: {trade_data['imports']} {trade_data['unit']}")
        print(f"   Balance: {trade_data['trade_balance']} {trade_data['unit']}")
        print(f"   Dépendance: {trade_data['dependency_ratio']}%")
    else:
        print(f"[ERROR] Échec: {trade_data.get('error', 'Unknown')}")