# Flask/oecd_connector.py
"""
Connecteur OECD pour données socio-démographiques
API SDMX-JSON sans authentification
Documentation: https://data.oecd.org/api/sdmx-json-documentation/
"""

import requests
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
import json
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class OECDIndicator:
    """Structure pour un indicateur OECD"""
    indicator_id: str
    country_code: str
    country_name: str
    value: float
    period: str  # Format: 2023, 2023-Q1, etc.
    unit: str
    source: str = 'OECD'
    category: str = 'unknown'
    last_update: str = None


class OECDConnector:
    """
    Connecteur pour l'API OECD SDMX-JSON
    Sources de données socio-démographiques sans authentification
    """

    # Base URLs OECD
    BASE_URL = "https://sdmx.oecd.org/public/rest/data"
    METADATA_URL = "https://sdmx.oecd.org/public/rest/dataflow"

    # Datasets clés pour indicateurs socio-démographiques
    DEMOGRAPHIC_DATASETS = {
        # Population
        'population': {
            'code': 'POPULA',
            'name': 'Population Statistics',
            'category': 'population',
            'indicators': {
                'POP': 'Total Population',
                'POP_DENS': 'Population Density',
                'POP_GROW': 'Population Growth Rate'
            }
        },

        # Santé
        'health': {
            'code': 'HEALTH_STAT',
            'name': 'Health Statistics',
            'category': 'health',
            'indicators': {
                'HEALTH_DOCTORS': 'Physicians per 1000',
                'HEALTH_BEDS': 'Hospital beds per 1000',
                'LIFE_EXP': 'Life expectancy at birth'
            }
        },

        # Éducation
        'education': {
            'code': 'EAG',
            'name': 'Education at a Glance',
            'category': 'education',
            'indicators': {
                'EDU_ATTAIN': 'Educational attainment',
                'EDU_SPEND': 'Education expenditure',
                'GRAD_RATE': 'Graduation rates'
            }
        },

        # Marché du travail
        'labour': {
            'code': 'LFS',
            'name': 'Labour Force Statistics',
            'category': 'social',
            'indicators': {
                'UNR': 'Unemployment rate',
                'LF': 'Labour force',
                'EMP': 'Employment rate'
            }
        },

        # Inégalités
        'inequality': {
            'code': 'IDD',
            'name': 'Income Distribution Database',
            'category': 'social',
            'indicators': {
                'GINI': 'Gini coefficient',
                'POVRATE': 'Poverty rate',
                'INCSHARE': 'Income share'
            }
        },

        # Bien-être
        'wellbeing': {
            'code': 'BLI',
            'name': 'Better Life Index',
            'category': 'social',
            'indicators': {
                'SW_LIFS': 'Life satisfaction',
                'HS_LEB': 'Life expectancy',
                'JE_EMPL': 'Employment rate'
            }
        },

        # Migration
        'migration': {
            'code': 'MIG',
            'name': 'International Migration Database',
            'category': 'population',
            'indicators': {
                'IMMIG': 'Immigration flows',
                'EMIG': 'Emigration flows',
                'FOR_BORN': 'Foreign-born population'
            }
        },

        # Famille et enfants
        'family': {
            'code': 'FAMILY',
            'name': 'Family Database',
            'category': 'social',
            'indicators': {
                'FERTILITY': 'Fertility rate',
                'MARR_AGE': 'Marriage age',
                'CHILD_CARE': 'Childcare enrollment'
            }
        }
    }

    # Mapping codes pays OECD
    COUNTRY_CODES = {
        'FR': 'FRA', 'DE': 'DEU', 'IT': 'ITA', 'ES': 'ESP',
        'UK': 'GBR', 'US': 'USA', 'JP': 'JPN', 'CA': 'CAN',
        'AU': 'AUS', 'KR': 'KOR', 'MX': 'MEX', 'CH': 'CHE',
        'NL': 'NLD', 'BE': 'BEL', 'SE': 'SWE', 'NO': 'NOR',
        'PL': 'POL', 'AT': 'AUT', 'DK': 'DNK', 'FI': 'FIN',
        'IE': 'IRL', 'PT': 'PRT', 'GR': 'GRC', 'CZ': 'CZE',
        'NZ': 'NZL', 'TR': 'TUR', 'IS': 'ISL', 'LU': 'LUX'
    }

    def __init__(self, cache_dir: str = 'instance/cache/oecd'):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json',
            'Accept-Language': 'en'
        })

        # Cache en mémoire
        self.memory_cache = {}
        self.cache_expiry = {}

        logger.info("[OK] OECD Connector initialisé (SDMX-JSON)")

    def get_data(self, dataset_code: str, country: str = 'FRA',
                 indicator: str = None, start_year: int = 2010) -> Optional[Dict]:
        """
        Récupère des données depuis l'API OECD

        Args:
            dataset_code: Code du dataset (ex: 'LFS', 'IDD', 'HEALTH_STAT')
            country: Code pays ISO (ex: 'FR', 'US')
            indicator: Code indicateur spécifique (optionnel)
            start_year: Année de départ

        Returns:
            Données formatées ou None
        """
        cache_key = f"{dataset_code}_{country}_{indicator}_{start_year}"

        # Vérifier le cache
        cached = self._get_from_cache(cache_key)
        if cached:
            logger.debug(f"Cache hit pour {cache_key}")
            return cached

        try:
            # Convertir code pays
            oecd_country = self.COUNTRY_CODES.get(country.upper(), country.upper())

            # Construire l'URL
            # Format: https://sdmx.oecd.org/public/rest/data/{dataset}/{filter}?startPeriod={year}&format=jsondata
            filters = [oecd_country]
            if indicator:
                filters.append(indicator)

            filter_str = '.'.join(filters)
            url = f"{self.BASE_URL}/{dataset_code}/{filter_str}"

            params = {
                'startPeriod': start_year,
                'format': 'jsondata',
                'dimensionAtObservation': 'AllDimensions'
            }

            logger.info(f"[SEARCH] OECD API: {url}")

            response = self.session.get(url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                parsed = self._parse_sdmx_json(data, dataset_code, country)

                if parsed:
                    # Mettre en cache (1 jour)
                    self._save_to_cache(cache_key, parsed)
                    logger.info(f"[OK] OECD: {len(parsed.get('observations', []))} observations récupérées")
                    return parsed
                else:
                    logger.warning(f"[WARN]  Parsing OECD échoué pour {dataset_code}")
            else:
                logger.warning(f"[WARN]  OECD API statut {response.status_code}")

        except Exception as e:
            logger.error(f"[ERROR] Erreur OECD API: {e}")

        return None

    def _parse_sdmx_json(self, data: Dict, dataset_code: str, country: str) -> Optional[Dict]:
        """Parse le format SDMX-JSON de l'OECD"""
        try:
            # Structure SDMX-JSON complexe
            datasets = data.get('data', {}).get('dataSets', [])
            if not datasets:
                return None

            dataset = datasets[0]
            observations = dataset.get('observations', {})

            # Récupérer les dimensions (structure, series, observation)
            structure = data.get('data', {}).get('structure', {})
            dimensions = structure.get('dimensions', {})

            # Parser les observations
            parsed_observations = []

            for obs_key, obs_values in observations.items():
                if not isinstance(obs_values, list) or len(obs_values) == 0:
                    continue

                # La valeur est typiquement le premier élément
                value = obs_values[0]

                # Extraire la période (dépend de la structure, souvent dans obs_key)
                # Format typique: "0:0:0:5" où le dernier chiffre est l'index temporel
                try:
                    indices = obs_key.split(':')
                    time_index = int(indices[-1]) if indices else 0

                    # Récupérer la période réelle depuis les dimensions temporelles
                    time_dim = dimensions.get('observation', [])
                    period = None

                    for dim in time_dim:
                        if dim.get('id') == 'TIME_PERIOD' and 'values' in dim:
                            time_values = dim['values']
                            if time_index < len(time_values):
                                period = time_values[time_index].get('id')
                            break

                    if not period:
                        # Fallback: extraire depuis les dimensions series
                        series_dims = dimensions.get('series', [])
                        for dim in series_dims:
                            if dim.get('id') == 'TIME_PERIOD':
                                period = '2023'  # Default si introuvable
                                break

                    parsed_observations.append({
                        'value': float(value) if value is not None else None,
                        'period': period or 'unknown',
                        'raw_key': obs_key
                    })

                except Exception as e:
                    logger.debug(f"Erreur parsing observation {obs_key}: {e}")
                    continue

            # Trier par période
            parsed_observations.sort(key=lambda x: x.get('period', ''), reverse=True)

            # Métadonnées
            dataset_info = self.DEMOGRAPHIC_DATASETS.get(dataset_code, {})

            result = {
                'dataset_code': dataset_code,
                'country': country,
                'observations': parsed_observations,
                'count': len(parsed_observations),
                'category': dataset_info.get('category', 'unknown'),
                'dataset_name': dataset_info.get('name', dataset_code),
                'source': 'OECD',
                'retrieved_at': datetime.now().isoformat()
            }

            return result

        except Exception as e:
            logger.error(f"Erreur parsing SDMX-JSON: {e}")
            return None

    def get_demographic_indicators(self, country: str = 'FR') -> Dict[str, Any]:
        """
        Récupère un ensemble d'indicateurs socio-démographiques pour un pays

        Args:
            country: Code pays (FR, US, etc.)

        Returns:
            Dictionnaire avec tous les indicateurs disponibles
        """
        results = {
            'success': False,
            'country': country,
            'indicators': {},
            'summary': {
                'total_datasets': 0,
                'successful': 0,
                'failed': 0
            },
            'timestamp': datetime.now().isoformat()
        }

        # Parcourir les datasets clés
        for dataset_key, dataset_info in self.DEMOGRAPHIC_DATASETS.items():
            try:
                logger.info(f"[DATA] Récupération {dataset_key} pour {country}...")

                data = self.get_data(
                    dataset_code=dataset_info['code'],
                    country=country,
                    start_year=2010
                )

                if data and data.get('observations'):
                    # Prendre la dernière observation
                    latest = data['observations'][0]

                    results['indicators'][dataset_key] = {
                        'name': dataset_info['name'],
                        'category': dataset_info['category'],
                        'value': latest.get('value'),
                        'period': latest.get('period'),
                        'unit': '',  # À enrichir avec métadonnées
                        'source': 'OECD',
                        'observations_count': data['count']
                    }

                    results['summary']['successful'] += 1
                    logger.info(f"[OK] {dataset_key}: {latest.get('value')} ({latest.get('period')})")
                else:
                    results['summary']['failed'] += 1
                    logger.warning(f"[WARN]  {dataset_key}: Pas de données")

                results['summary']['total_datasets'] += 1

            except Exception as e:
                logger.error(f"[ERROR] Erreur {dataset_key}: {e}")
                results['summary']['failed'] += 1
                results['summary']['total_datasets'] += 1

        results['success'] = results['summary']['successful'] > 0

        return results

    def search_datasets(self, keyword: str = None) -> List[Dict]:
        """
        Recherche les datasets OECD disponibles

        Args:
            keyword: Mot-clé de recherche (optionnel)

        Returns:
            Liste des datasets trouvés
        """
        datasets = []

        for key, info in self.DEMOGRAPHIC_DATASETS.items():
            if keyword:
                if (keyword.lower() in info['name'].lower() or
                    keyword.lower() in info['category'].lower()):
                    datasets.append({
                        'key': key,
                        'code': info['code'],
                        'name': info['name'],
                        'category': info['category']
                    })
            else:
                datasets.append({
                    'key': key,
                    'code': info['code'],
                    'name': info['name'],
                    'category': info['category']
                })

        logger.info(f"[SEARCH] {len(datasets)} datasets trouvés" + (f" pour '{keyword}'" if keyword else ""))

        return datasets

    def _get_from_cache(self, cache_key: str) -> Optional[Dict]:
        """Récupère depuis le cache"""
        # Cache mémoire
        if cache_key in self.memory_cache:
            expiry = self.cache_expiry.get(cache_key)
            if expiry and datetime.now() < expiry:
                return self.memory_cache[cache_key]

        # Cache fichier
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.json")
        if os.path.exists(cache_file):
            cache_age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))
            if cache_age < timedelta(days=1):
                try:
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)

                    # Mettre en cache mémoire
                    self.memory_cache[cache_key] = data
                    self.cache_expiry[cache_key] = datetime.now() + timedelta(hours=6)

                    return data
                except:
                    pass

        return None

    def _save_to_cache(self, cache_key: str, data: Dict):
        """Sauvegarde dans le cache"""
        # Cache mémoire
        self.memory_cache[cache_key] = data
        self.cache_expiry[cache_key] = datetime.now() + timedelta(hours=6)

        # Cache fichier
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.json")
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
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
            self.cache_expiry.clear()

            logger.info(f"[OK] Cache OECD nettoyé (> {older_than_days} jours)")
        except Exception as e:
            logger.error(f"Erreur nettoyage cache: {e}")


# Test du connecteur
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("="*60)
    print("🧪 TEST OECD CONNECTOR - Données Socio-Démographiques")
    print("="*60)

    connector = OECDConnector()

    # Test 1: Recherche datasets
    print("\n1⃣  RECHERCHE DATASETS DISPONIBLES")
    print("-"*40)
    datasets = connector.search_datasets()
    for ds in datasets[:5]:
        print(f"   {ds['code']}: {ds['name']} ({ds['category']})")
    print(f"\n   Total: {len(datasets)} datasets")

    # Test 2: Récupération indicateurs pour France
    print("\n2⃣  RÉCUPÉRATION INDICATEURS FRANCE")
    print("-"*40)
    data = connector.get_demographic_indicators('FR')

    if data.get('success'):
        print(f"[OK] {data['summary']['successful']}/{data['summary']['total_datasets']} datasets récupérés\n")

        for key, indicator in list(data['indicators'].items())[:5]:
            print(f"{indicator['name']}:")
            print(f"   Valeur: {indicator['value']}")
            print(f"   Période: {indicator['period']}")
            print(f"   Catégorie: {indicator['category']}\n")
    else:
        print("[ERROR] Échec récupération")

    print("="*60)
