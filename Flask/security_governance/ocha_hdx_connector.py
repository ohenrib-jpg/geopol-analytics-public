"""
Connecteur UN OCHA / HDX (Humanitarian Data Exchange)
API publique sans authentification requise
Source: https://data.humdata.org

Données disponibles:
- Crises humanitaires
- Conflits armés
- Déplacements de population
- Accès humanitaire
- Indicateurs de vulnérabilité
"""

import requests
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import json

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method
    CACHE_ENABLED = True
    logger.debug(f"[OCHA HDX] Cache intelligent activé")
except ImportError as e:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func
    logger.warning(f"[OCHA HDX] Cache intelligent désactivé: {e}")


class OchaHdxConnector:
    """
    Connecteur pour l'API UN OCHA HDX
    Récupère données sur crises, conflits, humanitaire
    """

    BASE_URL = "https://data.humdata.org/api/3"
    SHOWCASE_URL = "https://data.humdata.org"

    # Configuration
    DEFAULT_TIMEOUT = 15
    MAX_RETRIES = 2

    def __init__(self, timeout: int = None, max_retries: int = None):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://github.com/geopol)',
            'Accept': 'application/json'
        })
        self.timeout = timeout or self.DEFAULT_TIMEOUT
        self.max_retries = max_retries or self.MAX_RETRIES
        self.circuit_breaker = {'failures': 0, 'last_failure': None, 'open': False}

    def _request_with_retry(self, url: str, params: Dict = None) -> requests.Response:
        """
        Effectue une requête avec retry et backoff exponentiel.

        Args:
            url: URL à requêter
            params: Paramètres de requête

        Returns:
            Response object

        Raises:
            requests.exceptions.RequestException après épuisement des retries
        """
        import time as _time
        last_exception = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()
                return response
            except requests.exceptions.RequestException as e:
                last_exception = e
                if attempt < self.max_retries:
                    backoff = 2 ** attempt  # 1s, 2s
                    logger.warning(f"[OCHA HDX] Tentative {attempt + 1} échouée, retry dans {backoff}s: {e}")
                    _time.sleep(backoff)
                else:
                    logger.error(f"[OCHA HDX] Toutes les tentatives échouées après {self.max_retries + 1} essais")
        raise last_exception

    @cached_connector_method('ocha_hdx')
    def search_datasets(self, query: str = "crisis", limit: int = 20) -> Dict[str, Any]:
        """
        Recherche de datasets sur HDX
        """
        try:
            url = f"{self.BASE_URL}/action/package_search"
            params = {
                'q': query,
                'rows': limit,
                'sort': 'metadata_modified desc'
            }

            response = self.session.get(url, params=params, timeout=self.timeout)
            response.raise_for_status()

            data = response.json()

            if not data.get('success'):
                logger.error("HDX API returned success=false")
                return {'success': False, 'datasets': []}

            result = data.get('result', {})
            datasets = []

            for package in result.get('results', []):
                dataset = {
                    'id': package.get('id'),
                    'name': package.get('name'),
                    'title': package.get('title'),
                    'notes': package.get('notes', '')[:500],  # Description
                    'organization': package.get('organization', {}).get('title'),
                    'dataset_date': package.get('dataset_date'),
                    'updated': package.get('metadata_modified'),
                    'tags': [tag.get('name') for tag in package.get('tags', [])],
                    'resources_count': len(package.get('resources', [])),
                    'url': f"{self.SHOWCASE_URL}/dataset/{package.get('name')}"
                }
                datasets.append(dataset)

            logger.info(f"[OK] HDX search: {len(datasets)} datasets found")

            return {
                'success': True,
                'count': result.get('count', 0),
                'datasets': datasets,
                'query': query,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"[ERROR] HDX search error: {e}")
            return {
                'success': False,
                'error': str(e),
                'datasets': []
            }

    @cached_connector_method('ocha_hdx')
    def get_crisis_data(self) -> Dict[str, Any]:
        """
        Récupère les données sur les crises en cours
        """
        try:
            # Rechercher datasets liés aux crises
            crisis_keywords = [
                'crisis', 'conflict', 'emergency', 'humanitarian',
                'displacement', 'refugees', 'violence'
            ]

            all_datasets = []

            for keyword in crisis_keywords[:3]:  # Limiter pour performance
                result = self.search_datasets(query=keyword, limit=10)
                if result.get('success'):
                    all_datasets.extend(result.get('datasets', []))

            # Dédupliquer par ID
            unique_datasets = {ds['id']: ds for ds in all_datasets}
            datasets = list(unique_datasets.values())

            # Analyser les tags pour extraire les pays affectés
            countries = set()
            crisis_types = set()

            for ds in datasets:
                tags = ds.get('tags', [])
                for tag in tags:
                    tag_lower = tag.lower()
                    # Détecter types de crises
                    if any(word in tag_lower for word in ['conflict', 'war', 'violence']):
                        crisis_types.add('armed_conflict')
                    elif any(word in tag_lower for word in ['displacement', 'refugees', 'idp']):
                        crisis_types.add('displacement')
                    elif any(word in tag_lower for word in ['food', 'famine', 'nutrition']):
                        crisis_types.add('food_security')
                    elif any(word in tag_lower for word in ['health', 'disease', 'covid']):
                        crisis_types.add('health')

            logger.info(f"[OK] Crisis data: {len(datasets)} datasets, {len(crisis_types)} crisis types")

            return {
                'success': True,
                'datasets_count': len(datasets),
                'crisis_types': list(crisis_types),
                'datasets': datasets[:20],  # Top 20
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX'
            }

        except Exception as e:
            logger.error(f"[ERROR] Crisis data error: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_conflict_data(self) -> Dict[str, Any]:
        """
        Récupère les données sur les conflits armés
        """
        try:
            result = self.search_datasets(
                query='armed conflict OR violence OR war',
                limit=30
            )

            if not result.get('success'):
                return result

            datasets = result.get('datasets', [])

            # Analyser par région
            regions = {}
            for ds in datasets:
                org = ds.get('organization', 'Unknown')
                if org not in regions:
                    regions[org] = []
                regions[org].append(ds)

            logger.info(f"[OK] Conflict data: {len(datasets)} datasets, {len(regions)} regions")

            return {
                'success': True,
                'datasets_count': len(datasets),
                'regions': list(regions.keys()),
                'datasets': datasets,
                'by_region': regions,
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX'
            }

        except Exception as e:
            logger.error(f"[ERROR] Conflict data error: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_displacement_data(self) -> Dict[str, Any]:
        """
        Récupère les données sur les déplacements de population
        """
        try:
            result = self.search_datasets(
                query='displacement OR refugees OR IDP OR migration',
                limit=30
            )

            if not result.get('success'):
                return result

            datasets = result.get('datasets', [])

            logger.info(f"[OK] Displacement data: {len(datasets)} datasets")

            return {
                'success': True,
                'datasets_count': len(datasets),
                'datasets': datasets,
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX'
            }

        except Exception as e:
            logger.error(f"[ERROR] Displacement data error: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    # HPC HNO dataset ID (stable) et resource IDs par annee (fallback si API CKAN echoue)
    _HNO_DATASET_ID = '8326ed53-8f3a-47f9-a2aa-83ab4ecee476'
    _HNO_RESOURCES_FALLBACK = {
        2026: 'edb91329-0e6b-4ebc-b6cb-051b2a11e536',
        2025: '22093993-e23b-45c8-b84f-61e4a414ebbb',
        2024: '8e3931a5-452b-4583-9d02-2247a34e397b',
    }

    def _resolve_hno_resources(self) -> Dict[int, str]:
        """
        Recupere dynamiquement les resource IDs HNO via CKAN package_show.
        Fallback sur les IDs hardcodes si l'API echoue.
        """
        try:
            url = f"{self.BASE_URL}/action/package_show"
            resp = self._request_with_retry(url, params={'id': self._HNO_DATASET_ID})
            data = resp.json()
            if not data.get('success'):
                raise ValueError("package_show returned success=False")

            resources = data.get('result', {}).get('resources', [])
            hno_map = {}
            import re
            for res in resources:
                name = (res.get('name') or res.get('description') or '').lower()
                res_url = res.get('url', '')
                # Chercher l'annee dans le nom du fichier (hpc_hno_2026.csv) ou le nom de la resource
                for match in re.findall(r'(20[2-3]\d)', f"{name} {res_url}"):
                    year = int(match)
                    fmt = (res.get('format') or '').upper()
                    if fmt in ('CSV', '') and year not in hno_map:
                        hno_map[year] = res['id']

            if hno_map:
                logger.info(f"[OCHA HDX] HNO resources resolues dynamiquement: {list(hno_map.keys())}")
                return hno_map

        except Exception as e:
            logger.warning(f"[OCHA HDX] Echec resolution dynamique HNO: {e}")

        logger.info("[OCHA HDX] Utilisation des resource IDs HNO fallback")
        return dict(self._HNO_RESOURCES_FALLBACK)

    def get_humanitarian_access(self) -> Dict[str, Any]:
        """
        Recupere les donnees HNO (Humanitarian Needs Overview) depuis HDX.
        Source: https://data.humdata.org/dataset/global-hpc-hno
        CSV structure: Country ISO3, Description, Cluster, Category,
                       Population, In Need, Targeted, Affected, Reached, Info
        """
        import csv
        import io

        try:
            # Resoudre les resource IDs dynamiquement (fallback sur hardcodes)
            hno_resources = self._resolve_hno_resources()

            # Determiner l'annee courante et l'annee precedente comme fallback
            current_year = datetime.now().year
            years_to_try = [current_year, current_year - 1]

            hno_data = None
            used_year = None

            for year in years_to_try:
                res_id = hno_resources.get(year)
                if not res_id:
                    continue
                url = (f"{self.SHOWCASE_URL}/dataset/{self._HNO_DATASET_ID}"
                       f"/resource/{res_id}/download/hpc_hno_{year}.csv")
                try:
                    resp = self._request_with_retry(url)
                    if resp.status_code == 200 and not resp.text.startswith('<!'):
                        hno_data = resp.text
                        used_year = year
                        break
                except Exception as e:
                    logger.warning(f"[OCHA HDX] HNO {year} fetch failed: {e}")
                    continue

            if not hno_data:
                # Fallback: recherche metadata comme avant
                result = self.search_datasets(
                    query='humanitarian access OR aid OR relief', limit=20)
                return {
                    'success': result.get('success', False),
                    'datasets_count': len(result.get('datasets', [])),
                    'datasets': result.get('datasets', []),
                    'timestamp': datetime.now().isoformat(),
                    'source': 'UN OCHA HDX',
                    'note': 'metadata only — CSV download failed',
                }

            # Parser le CSV HNO
            reader = csv.DictReader(io.StringIO(hno_data))
            countries = {}
            total_in_need = 0
            total_targeted = 0

            for row in reader:
                iso3 = row.get('Country ISO3', '').strip()
                cluster = row.get('Cluster', '').strip()
                if not iso3:
                    continue

                in_need = self._parse_int(row.get('In Need'))
                targeted = self._parse_int(row.get('Targeted'))
                affected = self._parse_int(row.get('Affected'))
                reached = self._parse_int(row.get('Reached'))
                population = self._parse_int(row.get('Population'))

                if iso3 not in countries:
                    countries[iso3] = {
                        'iso3': iso3,
                        'population': population,
                        'in_need': 0,
                        'targeted': 0,
                        'affected': 0,
                        'reached': 0,
                        'clusters': [],
                    }

                if cluster == 'ALL':
                    countries[iso3]['in_need'] = in_need or 0
                    countries[iso3]['targeted'] = targeted or 0
                    countries[iso3]['affected'] = affected or 0
                    countries[iso3]['reached'] = reached or 0
                    countries[iso3]['population'] = population or countries[iso3]['population']
                    total_in_need += in_need or 0
                    total_targeted += targeted or 0
                elif cluster:
                    countries[iso3]['clusters'].append({
                        'cluster': cluster,
                        'in_need': in_need,
                        'targeted': targeted,
                    })

            sorted_countries = sorted(
                countries.values(), key=lambda c: c.get('in_need', 0), reverse=True)

            logger.info(f"[OK] HNO {used_year}: {len(countries)} pays, "
                        f"{total_in_need:,} personnes in need")

            return {
                'success': True,
                'year': used_year,
                'countries_count': len(countries),
                'total_in_need': total_in_need,
                'total_targeted': total_targeted,
                'countries': sorted_countries,
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX — HPC HNO',
            }

        except Exception as e:
            logger.error(f"[ERROR] Humanitarian access error: {e}")
            return {'success': False, 'error': str(e)}

    @staticmethod
    def _parse_int(val) -> Optional[int]:
        """Parse une valeur entiere depuis le CSV, retourne None si vide."""
        if val is None or val == '':
            return None
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return None

    def get_country_data(self, country: str) -> Dict[str, Any]:
        """
        Récupère toutes les données pour un pays spécifique
        """
        try:
            # Rechercher datasets pour le pays
            result = self.search_datasets(
                query=f'groups:{country.lower()}',
                limit=50
            )

            if not result.get('success'):
                return result

            datasets = result.get('datasets', [])

            # Catégoriser par type
            categories = {
                'conflict': [],
                'displacement': [],
                'humanitarian': [],
                'health': [],
                'food_security': [],
                'other': []
            }

            for ds in datasets:
                tags = ' '.join(ds.get('tags', [])).lower()
                title = ds.get('title', '').lower()
                text = f"{tags} {title}"

                if any(word in text for word in ['conflict', 'violence', 'war']):
                    categories['conflict'].append(ds)
                elif any(word in text for word in ['displacement', 'refugees', 'idp']):
                    categories['displacement'].append(ds)
                elif any(word in text for word in ['humanitarian', 'aid', 'relief']):
                    categories['humanitarian'].append(ds)
                elif any(word in text for word in ['health', 'disease', 'covid']):
                    categories['health'].append(ds)
                elif any(word in text for word in ['food', 'nutrition', 'famine']):
                    categories['food_security'].append(ds)
                else:
                    categories['other'].append(ds)

            logger.info(f"[OK] Country data for {country}: {len(datasets)} datasets")

            return {
                'success': True,
                'country': country,
                'datasets_count': len(datasets),
                'categories': {k: len(v) for k, v in categories.items()},
                'datasets': datasets,
                'by_category': categories,
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX'
            }

        except Exception as e:
            logger.error(f"[ERROR] Country data error for {country}: {e}")
            return {
                'success': False,
                'error': str(e),
                'country': country
            }

    @cached_connector_method('ocha_hdx')
    def get_summary(self) -> Dict[str, Any]:
        """
        Récupère un résumé global des crises et conflits actuels
        """
        try:
            crisis_data = self.get_crisis_data()
            conflict_data = self.get_conflict_data()
            displacement_data = self.get_displacement_data()

            summary = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'UN OCHA HDX',
                'statistics': {
                    'total_crisis_datasets': crisis_data.get('datasets_count', 0),
                    'total_conflict_datasets': conflict_data.get('datasets_count', 0),
                    'total_displacement_datasets': displacement_data.get('datasets_count', 0),
                    'crisis_types': crisis_data.get('crisis_types', []),
                    'affected_regions': conflict_data.get('regions', [])
                },
                'latest_updates': []
            }

            # Combiner les dernières mises à jour
            all_datasets = []
            if crisis_data.get('success'):
                all_datasets.extend(crisis_data.get('datasets', []))
            if conflict_data.get('success'):
                all_datasets.extend(conflict_data.get('datasets', []))
            if displacement_data.get('success'):
                all_datasets.extend(displacement_data.get('datasets', []))

            # Trier par date de mise à jour
            all_datasets.sort(key=lambda x: x.get('updated', ''), reverse=True)

            # Top 10 dernières mises à jour
            summary['latest_updates'] = all_datasets[:10]

            logger.info("[OK] HDX summary generated")

            return summary

        except Exception as e:
            logger.error(f"[ERROR] Summary error: {e}")
            return {
                'success': False,
                'error': str(e)
            }


def get_ocha_hdx_connector() -> OchaHdxConnector:
    """Factory pour obtenir le connecteur"""
    return OchaHdxConnector()


__all__ = ['OchaHdxConnector', 'get_ocha_hdx_connector']
