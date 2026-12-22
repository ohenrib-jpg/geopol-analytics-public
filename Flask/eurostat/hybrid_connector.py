import logging
import time
from datetime import datetime
from typing import Dict, List, Optional, Any

import requests

from Flask.eurostat.api_client import EurostatAPIClient
from Flask.eurostat.config import INDICATORS_CONFIG, EU_COUNTRIES, ISO2_TO_WB
from Flask.cache_manager import CacheManager
from Flask.modules.geopolitical.connectors import WorldBankConnector
from Flask.modules.economic.connectors import ComtradeConnector

logger = logging.getLogger(__name__)


class EurostatHybridConnector:
    """
    Connecteur hybride Eurostat avec sources multiples et fallback
    """

    def __init__(self, eurostat_api_client: EurostatAPIClient,
                 cache_manager: CacheManager,
                 world_bank_connector: Optional[WorldBankConnector] = None,
                 oecd_connector: Optional[Any] = None, # Assuming OECDConnector exists
                 comtrade_connector: Optional[ComtradeConnector] = None):
        
        self.eurostat_client = eurostat_api_client
        self.cache = cache_manager

        self.fallback_clients = {}
        if world_bank_connector:
            self.fallback_clients['world_bank'] = world_bank_connector
            logger.info("[OK] World Bank fallback disponible (via injection)")
        if oecd_connector:
            self.fallback_clients['oecd'] = oecd_connector
            logger.info("[OK] OECD fallback disponible (via injection)")

        # Configuration des indicateurs
        self.indicators_config = self._load_indicators_config()

        self.comtrade_client = comtrade_connector
        if self.comtrade_client:
            logger.info("[OK] Comtrade client initialisé pour données détaillées (via injection)")

        logger.info(f"[OK] Eurostat Hybrid Connector initialisé avec {len(self.fallback_clients)} fallbacks (injected)")

    def _load_indicators_config(self) -> Dict:
        """Charge la configuration des indicateurs"""
        return INDICATORS_CONFIG

    def get_indicator(self, indicator_id: str, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Récupère un indicateur avec stratégie de fallback
        """
        if indicator_id not in self.indicators_config:
            return {
                'success': False,
                'error': f'Indicateur {indicator_id} inconnu',
                'indicator_id': indicator_id
            }

        config = self.indicators_config[indicator_id]
        frequency = config.get('frequency')

        # Essayer Eurostat en premier
        logger.info(f"[DATA] Récupération {indicator_id} depuis Eurostat...")

        # Logique spéciale pour la balance commerciale (calcul EXP - IMP si nécessaire)
        if indicator_id == 'trade_balance':
            eurostat_data = self._get_trade_balance_from_eurostat(config.get('eurostat'))
        else:
            eurostat_data = self._get_from_eurostat(config.get('eurostat'), frequency=frequency)

        if eurostat_data and self._validate_indicator_data(eurostat_data):
            logger.info(f"[OK] {indicator_id} récupéré depuis Eurostat")
            return self._format_response(eurostat_data, 'eurostat', indicator_id)

        # Fallback 1: World Bank
        if 'world_bank' in config and 'world_bank' in self.fallback_clients:
            logger.info(f"[MIGRATION] Fallback {indicator_id} depuis World Bank...")
            wb_data = self._get_from_worldbank(config['world_bank'])
            if wb_data and self._validate_indicator_data(wb_data):
                logger.info(f"[OK] {indicator_id} récupéré depuis World Bank")
                return self._format_response(wb_data, 'world_bank', indicator_id)

        # Fallback 2: OECD
        if 'oecd' in config and 'oecd' in self.fallback_clients:
            logger.info(f"[MIGRATION] Fallback {indicator_id} depuis OECD...")
            oecd_data = self._get_from_oecd(config['oecd'])
            if oecd_data and self._validate_indicator_data(oecd_data):
                logger.info(f"[OK] {indicator_id} récupéré depuis OECD")
                return self._format_response(oecd_data, 'oecd', indicator_id)

        # Fallback final: données de référence
        logger.warning(f"[WARN] Toutes les sources échouées pour {indicator_id}, utilisation fallback")
        return self._get_fallback_data(indicator_id)

    def get_indicator_data(self, indicator_id: str, last_n: int = None) -> Dict:
        """Alias pour get_indicator avec support de last_n"""
        result = self.get_indicator(indicator_id)
        if last_n and result.get('success') and 'historical' in result:
            result['historical'] = result['historical'][-last_n:]
        return result

    def _get_from_eurostat(self, config: Dict, frequency: str = None) -> Optional[Dict]:
        """Récupère depuis Eurostat"""
        if not config:
            return None

        try:
            dataset = config['dataset']
            params = config.get('params', {})

            data = self.eurostat_client.get_data(dataset, params, frequency=frequency)
            if not data:
                return None

            latest = self.eurostat_client.get_latest_value(dataset, params, frequency=frequency)
            if not latest:
                return None

            # Récupérer les métadonnées
            metadata = self.eurostat_client.get_dataset_info(dataset)

            return {
                'value': latest['value'],
                'period': latest['period'],
                'previous_value': latest['previous_value'],
                'previous_period': latest['previous_period'],
                'change': latest['change'],
                'change_percent': latest['change_percent'],
                'metadata': metadata,
                'raw_data': data,
                'series': self.eurostat_client.parse_time_series(data)
            }

        except Exception as e:
            logger.error(f"Erreur Eurostat: {e}")
            return None

    def _get_trade_balance_from_eurostat(self, config: Dict) -> Optional[Dict]:
        """
        Récupère la balance commerciale depuis Eurostat avec fallback calculé
        Si MIO_BAL_VAL n'est pas disponible, calcule EXP - IMP
        """
        if not config:
            return None

        try:
            dataset = config['dataset']
            params = config.get('params', {}).copy()

            # 1. Essayer MIO_BAL_VAL (balance commerciale directe)
            logger.info("[TRADE] Essai balance commerciale MIO_BAL_VAL...")
            data = self.eurostat_client.get_data(dataset, params)
            latest = self.eurostat_client.get_latest_value(dataset, params) if data else None

            if latest:
                logger.info("[OK] Balance commerciale récupérée via MIO_BAL_VAL")
                metadata = self.eurostat_client.get_dataset_info(dataset)
                return {
                    'value': latest['value'],
                    'period': latest['period'],
                    'previous_value': latest['previous_value'],
                    'previous_period': latest['previous_period'],
                    'change': latest['change'],
                    'change_percent': latest['change_percent'],
                    'metadata': metadata,
                    'raw_data': data,
                    'series': self.eurostat_client.parse_time_series(data),
                    'calculation_method': 'direct_MIO_BAL_VAL'
                }

            # 2. Fallback: calculer EXP - IMP
            logger.info("[TRADE] Fallback: calcul EXP - IMP via MIO_EXP_VAL et MIO_IMP_VAL...")

            # Récupérer exports
            params_exp = params.copy()
            params_exp['indic_et'] = 'MIO_EXP_VAL'
            data_exp = self.eurostat_client.get_data(dataset, params_exp)
            latest_exp = self.eurostat_client.get_latest_value(dataset, params_exp) if data_exp else None

            # Récupérer imports
            params_imp = params.copy()
            params_imp['indic_et'] = 'MIO_IMP_VAL'
            data_imp = self.eurostat_client.get_data(dataset, params_imp)
            latest_imp = self.eurostat_client.get_latest_value(dataset, params_imp) if data_imp else None

            if latest_exp and latest_imp:
                # Vérifier que les périodes correspondent
                if latest_exp['period'] == latest_imp['period']:
                    trade_balance = latest_exp['value'] - latest_imp['value']
                    # Pour le change, utiliser les valeurs précédentes si disponibles
                    prev_exp = latest_exp.get('previous_value', latest_exp['value'])
                    prev_imp = latest_imp.get('previous_value', latest_imp['value'])
                    prev_balance = prev_exp - prev_imp
                    change = trade_balance - prev_balance
                    change_percent = (change / prev_balance * 100) if prev_balance != 0 else 0

                    logger.info(f"[OK] Balance commerciale calculée: {trade_balance:.1f} (EXP={latest_exp['value']:.1f}, IMP={latest_imp['value']:.1f})")

                    metadata = self.eurostat_client.get_dataset_info(dataset)
                    return {
                        'value': trade_balance,
                        'period': latest_exp['period'],
                        'previous_value': prev_balance,
                        'previous_period': latest_exp.get('previous_period', latest_exp['period']),
                        'change': change,
                        'change_percent': change_percent,
                        'metadata': metadata,
                        'raw_data': {'exports': data_exp, 'imports': data_imp},
                        'series': [],  # Pas de série historique pour le calcul
                        'calculation_method': 'calculated_EXP_minus_IMP',
                        'components': {
                            'exports': latest_exp['value'],
                            'imports': latest_imp['value'],
                            'exports_period': latest_exp['period'],
                            'imports_period': latest_imp['period']
                        }
                    }
                else:
                    logger.warning(f"[WARN] Périodes incohérentes: EXP={latest_exp['period']}, IMP={latest_imp['period']}")

            # 3. Si un seul des deux est disponible, utiliser celui-là avec signe opposé pour l'autre
            elif latest_exp or latest_imp:
                available = latest_exp if latest_exp else latest_imp
                component_type = 'exports' if latest_exp else 'imports'
                sign = 1 if latest_exp else -1  # Si seulement exports, balance = exports (pas d'imports). Si seulement imports, balance = -imports
                trade_balance = available['value'] * sign

                logger.warning(f"[WARN] Seulement {component_type} disponible, balance estimée: {trade_balance:.1f}")

                metadata = self.eurostat_client.get_dataset_info(dataset)
                return {
                    'value': trade_balance,
                    'period': available['period'],
                    'previous_value': available.get('previous_value', trade_balance),
                    'previous_period': available.get('previous_period', available['period']),
                    'change': available.get('change', 0),
                    'change_percent': available.get('change_percent', 0),
                    'metadata': metadata,
                    'raw_data': data_exp if latest_exp else data_imp,
                    'series': [],
                    'calculation_method': f'estimated_from_{component_type}',
                    'note': f'Seulement les {component_type} disponibles'
                }

            # 4. Aucune donnée disponible
            logger.warning("[WARN] Aucune donnée EXP/IMP disponible pour calcul balance commerciale")
            return None

        except Exception as e:
            logger.error(f"Erreur calcul balance commerciale: {e}")
            return None

    def _get_from_worldbank(self, config: Dict) -> Optional[Dict]:
        """Récupère depuis World Bank"""
        client = self.fallback_clients.get('world_bank')
        if not client:
            return None

        try:
            indicator = config['indicator']
            country = config['country']

            # Implémentation dépend de votre client World Bank
            # Ceci est un exemple générique
            data = client.fetch_indicators(country, [indicator])

            if data and len(data) > 0:
                latest = data[0]

                return {
                    'value': latest.get('value', 0),
                    'period': str(latest.get('date', '')),
                    'source': 'World Bank',
                    'raw_data': latest # Pass the whole latest dict
                }

        except Exception as e:
            logger.error(f"Erreur World Bank: {e}")

        return None

    def _get_from_oecd(self, config: Dict) -> Optional[Dict]:
        """Récupère depuis OECD"""
        client = self.fallback_clients.get('oecd')
        if not client:
            return None

        try:
            dataset = config['dataset']
            subject = config['subject']
            measure = config.get('measure', '')

            # Implémentation dépend de votre client OECD
            data = client.get_data(dataset, subject, measure, country='FRA')

            if data and 'series' in data and data['series']:
                series = data['series'][0]
                observations = series.get('observations', [])

                if len(observations) >= 2:
                    observations.sort(key=lambda x: x.get('period', ''), reverse=True)

                    latest = observations[0]
                    previous = observations[1]

                    return {
                        'value': latest.get('value', 0),
                        'period': latest.get('period', ''),
                        'previous_value': previous.get('value', 0),
                        'previous_period': previous.get('period', ''),
                        'change': latest.get('value', 0) - previous.get('value', 0),
                        'change_percent': ((latest.get('value', 0) - previous.get('value', 0)) /
                                          previous.get('value', 0) * 100 if previous.get('value', 0) != 0 else 0),
                        'source': 'OECD',
                        'raw_data': data
                    }

        except Exception as e:
            logger.error(f"Erreur OECD: {e}")

        return None

    def _validate_indicator_data(self, data: Dict) -> bool:
        """Valide les données d'un indicateur"""
        try:
            # Vérifications de base
            if not data:
                return False

            # Vérifier la présence des champs requis
            required = ['value', 'period']
            for field in required:
                if field not in data:
                    return False

            # Vérifier que la valeur est numérique
            value = data['value']
            if not isinstance(value, (int, float)):
                return False

            # Vérifier les plages raisonnables selon le type d'indicateur
            # (Ces plages sont approximatives)
            if 'inflation' in str(data.get('source', '')):
                if not (-10 <= value <= 50):  # Inflation entre -10% et 50%
                    return False
            elif 'unemployment' in str(data.get('source', '')):
                if not (0 <= value <= 30):  # Chômage entre 0% et 30%
                    return False
            elif 'gdp' in str(data.get('source', '')):
                if not (-20 <= value <= 20):  # Croissance PIB entre -20% et +20%
                    return False

            return True

        except Exception:
            return False

    def _format_response(self, data: Dict, source: str, indicator_id: str) -> Dict[str, Any]:
        """Formate la réponse standardisée"""
        # Noms des indicateurs
        indicator_names = {
            'gdp': 'Croissance du PIB',
            'inflation': 'Inflation (IPCH)',
            'unemployment': 'Taux de chômage',
            'trade_balance': 'Balance commerciale',
            'gini': 'Indice GINI (inégalités)'
        }

        # Unités par indicateur
        indicator_units = {
            'gdp': '%',
            'inflation': '%',
            'unemployment': '%',
            'trade_balance': 'Millions €',
            'gini': 'Points (0-100)'
        }

        # Descriptions
        descriptions = {
            'gdp': 'Variation trimestrielle du PIB en volume',
            'inflation': 'Indice des prix à la consommation harmonisé',
            'unemployment': 'Taux de chômage désaisonnalisé',
            'trade_balance': 'Balance commerciale (exportations - importations)',
            'gini': 'Coefficient de Gini mesurant les inégalités de revenus'
        }

        # Catégories
        categories = {
            'gdp': 'macroeconomic',
            'inflation': 'prices',
            'unemployment': 'employment',
            'trade_balance': 'trade',
            'gini': 'inequality'
        }

        # Fiabilité par source
        reliability = {
            'eurostat': 'official',
            'world_bank': 'official',
            'oecd': 'official',
            'fallback': 'estimated'
        }

        name = indicator_names.get(indicator_id, indicator_id)
        unit = indicator_units.get(indicator_id, '')
        description = descriptions.get(indicator_id, '')
        category = categories.get(indicator_id, 'other')

        response = {
            'success': True,
            'indicator_id': indicator_id,
            'indicator_name': name,
            'value': round(data['value'], 3),
            'unit': unit,
            'period': data['period'],
            'source': source.upper(),
            'description': description,
            'category': category,
            'reliability': reliability.get(source, 'unknown'),
            'last_update': datetime.now().isoformat(),
            'metadata': {
                'raw_value': data['value'],
                'raw_period': data['period']
            }
        }

        # Ajouter les données comparatives si disponibles
        if 'previous_value' in data:
            response['previous_value'] = round(data['previous_value'], 3)
            response['previous_period'] = data['previous_period']
            response['change'] = round(data.get('change', 0), 3)
            response['change_percent'] = round(data.get('change_percent', 0), 2)

        # Ajouter les séries historiques si disponibles
        if 'series' in data and data['series']:
            # Limiter à 10 points maximum
            historical = data['series'][-10:] if len(data['series']) > 10 else data['series']
            response['historical'] = [
                {
                    'period': item['period'],
                    'value': round(item['value'], 3)
                }
                for item in historical
            ]

        # Ajouter des métadonnées supplémentaires
        if 'metadata' in data:
            response['dataset_info'] = data['metadata']

        return response

    def _get_fallback_data(self, indicator_id: str) -> Dict[str, Any]:
        """Retourne N/A quand toutes les sources échouent (pas de fausses données)."""
        fb = {
            'value': None,
            'period': None,
            'previous_value': None,
            'previous_period': None,
            'change': None,
            'change_percent': None
        }
        return self._format_response(fb, 'unavailable', indicator_id)

    def get_multiple_indicators(self, indicator_ids: List[str]) -> Dict[str, Any]:
        """Récupère plusieurs indicateurs en une fois"""
        results = {}

        for indicator_id in indicator_ids:
            logger.info(f"Récupération de {indicator_id}...")
            result = self.get_indicator(indicator_id)
            results[indicator_id] = result
            time.sleep(0.5)  # Respect des rate limits

        # Statistiques
        successful = sum(1 for r in results.values() if r.get('success'))

        return {
            'success': successful > 0,
            'indicators': results,
            'summary': {
                'total': len(indicator_ids),
                'successful': successful,
                'failed': len(indicator_ids) - successful,
                'timestamp': datetime.now().isoformat()
            }
        }

    def get_all_indicators(self) -> Dict[str, Any]:
        """Récupère tous les indicateurs configurés (appelé par Celery task)"""
        all_ids = list(self.indicators_config.keys())
        return self.get_multiple_indicators(all_ids)

    def get_indicator_for_country(self, indicator_id: str, country: str) -> Dict[str, Any]:
        """
        Récupère un indicateur pour un pays spécifique.
        Clone la config de l'indicateur et substitue le code pays.
        """
        if indicator_id not in self.indicators_config:
            return {'success': False, 'error': f'Indicateur {indicator_id} inconnu'}

        import copy
        config = copy.deepcopy(self.indicators_config[indicator_id])
        frequency = config.get('frequency')

        # Substituer le pays dans la config Eurostat
        if 'eurostat' in config and 'params' in config['eurostat']:
            config['eurostat']['params']['geo'] = country

        # Substituer dans World Bank
        if 'world_bank' in config:
            wb_country = ISO2_TO_WB.get(country, country)
            config['world_bank']['country'] = wb_country

        # Essayer Eurostat
        if indicator_id == 'trade_balance':
            eurostat_data = self._get_trade_balance_from_eurostat(config.get('eurostat'))
        else:
            eurostat_data = self._get_from_eurostat(config.get('eurostat'), frequency=frequency)

        if eurostat_data and self._validate_indicator_data(eurostat_data):
            result = self._format_response(eurostat_data, 'eurostat', indicator_id)
            result['country'] = country
            return result

        # Fallback World Bank
        if 'world_bank' in config and 'world_bank' in self.fallback_clients:
            wb_data = self._get_from_worldbank(config['world_bank'])
            if wb_data and self._validate_indicator_data(wb_data):
                result = self._format_response(wb_data, 'world_bank', indicator_id)
                result['country'] = country
                return result

        # Fallback final
        result = self._get_fallback_data(indicator_id)
        result['country'] = country
        return result

    def get_eu_dashboard(self) -> Dict[str, Any]:
        """
        Récupère tous les indicateurs pour tous les pays EU configurés.
        Retourne une matrice pays × indicateurs pour le dashboard.
        """
        indicator_ids = list(self.indicators_config.keys())
        countries = list(EU_COUNTRIES.keys())
        results = {}
        total = 0
        successful = 0

        for country in countries:
            results[country] = {
                'label': EU_COUNTRIES[country],
                'indicators': {}
            }
            for indicator_id in indicator_ids:
                total += 1
                try:
                    data = self.get_indicator_for_country(indicator_id, country)
                    results[country]['indicators'][indicator_id] = data
                    if data.get('success'):
                        successful += 1
                except Exception as e:
                    logger.error(f"Erreur {indicator_id}/{country}: {e}")
                    results[country]['indicators'][indicator_id] = {
                        'success': False, 'error': str(e)
                    }
                time.sleep(0.3)  # Rate limit Eurostat

        return {
            'success': successful > 0,
            'countries': results,
            'summary': {
                'total_queries': total,
                'successful': successful,
                'failed': total - successful,
                'countries_count': len(countries),
                'indicators_count': len(indicator_ids),
                'timestamp': datetime.now().isoformat()
            }
        }

    def search_datasets(self, keyword: str = None) -> List[Dict]:
        """Recherche des datasets Eurostat"""
        try:
            # URL pour la recherche (exemple, peut nécessiter adaptation)
            search_url = "https://ec.europa.eu/eurostat/api/dissemination/catalogue"

            params = {'format': 'JSON', 'lang': 'EN'}
            if keyword:
                params['search'] = keyword

            response = requests.get(search_url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()

                datasets = []
                for item in data.get('datasets', [])[:20]:  # Limiter à 20 résultats
                    datasets.append({
                        'code': item.get('code', ''),
                        'name': item.get('name', ''),
                        'description': item.get('description', ''),
                        'last_update': item.get('lastUpdate', ''),
                        'url': item.get('url', '')
                    })

                return datasets

        except Exception as e:
            logger.error(f"Erreur recherche datasets: {e}")

        return []

    def get_trade_by_product(self, product_code: str, region: str = 'FR') -> Dict[str, Any]:
        """
        Récupère les données de commerce pour un produit spécifique

        Args:
            product_code: Code produit (CN, SITC, etc.)
            region: Code région (FR, DE, etc.)
        """
        # Audit du 16/10/2026 (F1) : `ext_lt_intratrd` était interrogé sans filtre de produit et rendait un agrégat tous
        # produits sous l'étiquette du produit demandé. Lot 7 de l'audit fonctionnel (20/12/2026) : le jeu Comext
        # ds-045409 était demandé à l'adresse générale d'Eurostat, avec les dimensions d'un autre jeu (geo, indic_et,
        # stk_flow) : 404 à chaque appel (30 864 fois en 30 jours, A18), si bien que ce repli n'a jamais rien rendu. Il
        # interroge désormais l'API de diffusion de Comext, avec les dimensions du jeu (essais des 17 et 20/12/2026).
        try:
            imports = self._comext_latest(region, product_code, flow=1)
            exports = self._comext_latest(region, product_code, flow=2)
        except Exception as e:
            logger.warning(f"[COMEXT] {product_code} ({region}) : {e}")
            imports = exports = None
        if imports or exports:
            same_period = bool(imports and exports and imports['period'] == exports['period'])
            return {
                'success': True,
                'product_code': product_code,
                'region': region,
                'imports': imports['value'] if imports else None,
                'exports': exports['value'] if exports else None,
                # solde seulement sur un même mois : deux mois différents ne se soustraient pas
                'trade_balance': exports['value'] - imports['value'] if same_period else None,
                'import_period': imports['period'] if imports else None,
                'export_period': exports['period'] if exports else None,
                'unit': 'EUR',
                'partner': self._comext_partner(region),
                'source': 'Eurostat Comext',
                'dataset': 'ds-045409',
            }

        # Fallback — aucune donnée disponible
        logger.warning(f"Pas de données commerce pour {product_code}, aucune source disponible")
        return {
            'success': False,
            'product_code': product_code,
            'region': region,
            'imports': None,
            'exports': None,
            'trade_balance': None,
            'import_period': None,
            'export_period': None,
            'source': 'unavailable',
            'note': 'API Eurostat indisponible - aucune donnée estimée'
        }

    COMEXT_URL = 'https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/ds-045409'
    COMEXT_WINDOW_MONTHS = 18

    @staticmethod
    def _comext_partner(region: str) -> str:
        """Partenaire « reste du monde » : WORLD pour un pays ; pour l'Union, le commerce extra-UE (EXT_EU27_2020),
        seul rempli quand le déclarant est EU27_2020 (essai du 20/12/2026 : WORLD n'y rend aucune valeur)."""
        return 'EXT_EU27_2020' if region.upper().startswith('EU27') else 'WORLD'

    def _comext_latest(self, region: str, product_code: str, flow: int) -> Optional[Dict[str, Any]]:
        """Dernier mois publié (valeur en euros) d'un flux Comext : 1 importations, 2 exportations. None si aucun mois
        n'est publié ; une réponse en erreur lève. `lastTimePeriod` ne rend rien (le jeu déclare des mois futurs
        vides) : la fenêtre part de `sinceTimePeriod`."""
        now = datetime.now()
        months = now.year * 12 + now.month - 1 - self.COMEXT_WINDOW_MONTHS
        since = f'{months // 12:04d}-{months % 12 + 1:02d}'
        params = {'format': 'JSON', 'lang': 'EN', 'sinceTimePeriod': since, 'reporter': region,
                  'partner': self._comext_partner(region), 'product': product_code, 'flow': flow,
                  'indicators': 'VALUE_IN_EUROS', 'freq': 'M'}
        resp = requests.get(self.COMEXT_URL, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        values = data.get('value') or {}
        index = (((data.get('dimension') or {}).get('time') or {}).get('category') or {}).get('index') or {}
        by_position = {pos: period for period, pos in index.items()}
        points = sorted((by_position[int(k)], v) for k, v in values.items()
                        if v is not None and int(k) in by_position)
        if not points:
            return None
        period, value = points[-1]
        return {'period': period, 'value': value}

    def get_trade_by_cn(self, cn_code: str, region: str = 'EU27', year: int = 2023, skip_comtrade: bool = False) -> Dict[str, Any]:
        """
        Récupère les données de commerce pour un code CN (Combined Nomenclature)
        Utilise UN Comtrade API pour des données réelles, fallback vers Eurostat si indisponible

        Args:
            cn_code: Code CN à 2-8 chiffres
            region: Code région (EU27, FR, DE, etc.)
            year: Année
            skip_comtrade: Si True, saute l'appel COMTRADE (pour éviter boucle infinie)

        Returns:
            Dict avec imports/exports (données réelles) ou fallback
        """
        logger.info(f"[DATA] Récupération commerce pour CN {cn_code}, région {region}, année {year}")

        # 1. Essayer UN Comtrade (données réelles, officielles) SAUF si skip_comtrade=True
        if self.comtrade_client and not skip_comtrade:
            try:
                logger.info(f"[COMTRADE] Appel API pour CN {cn_code}...")
                comtrade_result = self.comtrade_client.get_trade_by_cn(cn_code, region, year)

                if comtrade_result and comtrade_result.get('success'):
                    logger.info(f"[OK] Données COMTRADE réelles obtenues pour CN {cn_code}")
                    # Format compatible avec l'interface Eurostat
                    return {
                        'success': True,
                        'product_code': cn_code,
                        'cn_code': cn_code,
                        'region': region,
                        'year': year,
                        'imports': comtrade_result.get('imports', 0),
                        'exports': comtrade_result.get('exports', 0),
                        'trade_balance': comtrade_result.get('trade_balance', 0),
                        'import_period': f"{year}-12-31",
                        'export_period': f"{year}-12-31",
                        'source': 'UN Comtrade',
                        'note': 'Données officielles Nations Unies',
                        'data_source': comtrade_result.get('data_source', {}),
                        'dependency_ratio': comtrade_result.get('dependency_ratio', 0),
                        'unit': comtrade_result.get('unit', 'Millions USD')
                    }
                else:
                    logger.warning(f"[WARN] COMTRADE retourné aucun résultat pour CN {cn_code}")
            except Exception as e:
                logger.error(f"[ERROR] Erreur COMTRADE pour CN {cn_code}: {e}")

        # 2. Fallback: essayer Eurostat (peut retourner des estimations)
        logger.info(f"[FALLBACK] Essai Eurostat pour CN {cn_code}...")
        try:
            # Convertir région EU27 vers EU27_2020 si nécessaire
            eurostat_region = region
            if region.upper() == 'EU27':
                eurostat_region = 'EU27_2020'

            # Utiliser get_trade_by_product (qui peut retourner des données Eurostat ou fallback)
            eurostat_result = self.get_trade_by_product(product_code=cn_code, region=eurostat_region)

            # Ajouter l'année demandée
            eurostat_result['requested_year'] = year
            eurostat_result['cn_code'] = cn_code

            logger.info(f"[OK] Données Eurostat/fallback obtenues pour CN {cn_code}")
            return eurostat_result

        except Exception as e:
            logger.error(f"[ERROR] Erreur Eurostat fallback: {e}")

            # 3. Fallback final: aucune donnée disponible
            logger.warning(f"[FALLBACK] Aucune donnée disponible pour CN {cn_code}")
            return {
                'success': False,
                'product_code': cn_code,
                'cn_code': cn_code,
                'region': region,
                'year': year,
                'imports': None,
                'exports': None,
                'trade_balance': None,
                'import_period': None,
                'export_period': None,
                'source': 'unavailable',
                'note': 'API Eurostat et COMTRADE indisponibles',
                'data_source': {
                    'type': 'unavailable',
                    'confidence': 'none',
                    'note': 'Aucune donnée disponible'
                },
                'dependency_ratio': None,
                'unit': None
            }