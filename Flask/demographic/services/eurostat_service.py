"""
Service spécialisé pour les données Eurostat
"""
import logging
import requests
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class EurostatService:
    """Service pour la récupération et le traitement des données Eurostat"""

    def __init__(self, db_manager):
        self.db = db_manager
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

    def fetch_eurostat_data(self, dataset_code: str, filters: Dict = None) -> List[Dict]:
        """
        Récupère des données Eurostat
        Ex: demo_pjan (population), nama_10_gdp (PIB)
        """
        try:
            base_url = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
            url = f"{base_url}/{dataset_code}"

            params = {
                'format': 'JSON',
                'lang': 'EN'
            }

            if filters:
                params.update(filters)

            logger.info(f"[DATA] Eurostat: {dataset_code}")
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            data = response.json()
            return self._parse_eurostat_response(data, dataset_code)

        except requests.exceptions.RequestException as e:
            logger.error(f"Erreur Eurostat {dataset_code}: {e}")
            return []
        except Exception as e:
            logger.error(f"Erreur parsing Eurostat: {e}")
            return []

    def _parse_eurostat_response(self, data: Dict, dataset_code: str) -> List[Dict]:
        """Parse la réponse complexe d'Eurostat"""
        results = []

        try:
            # Structure Eurostat: data.value contient les valeurs
            if 'value' not in data or 'dimension' not in data:
                return results

            values = data['value']
            dimensions = data['dimension']

            # Récupérer les dimensions (pays, temps)
            geo_dim = dimensions.get('geo', {}).get('category', {}).get('label', {})
            time_dim = dimensions.get('time', {}).get('category', {}).get('label', {})

            # Parcourir les valeurs
            for key, value in values.items():
                if value is None:
                    continue

                # Décoder la clé (format: "index_geo_time")
                parts = key.split('_') if '_' in key else [key]

                if len(parts) >= 2:
                    geo_code = parts[-2] if len(parts) > 2 else parts[0]
                    year_str = parts[-1]

                    try:
                        year = int(year_str)
                        country_name = geo_dim.get(geo_code, geo_code)

                        results.append({
                            'indicator_id': dataset_code,
                            'country_code': geo_code,
                            'country_name': country_name,
                            'value': float(value),
                            'year': year,
                            'source': 'eurostat',
                            'category': self._get_category(dataset_code),
                            'unit': data.get('extension', {}).get('datasetId', '')
                        })
                    except (ValueError, TypeError):
                        continue

            logger.info(f"[OK] Eurostat: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse Eurostat: {e}")
            return results

    def _get_category(self, dataset_code: str) -> str:
        """Détermine la catégorie d'un dataset Eurostat"""
        population_datasets = ['demo_pjan', 'demo_gind', 'demo_r_d2jan', 'demo_find', 'demo_magec']
        economy_datasets = ['nama_10_gdp', 'tec00115', 'tec00118']
        social_datasets = ['une_rt_a', 'une_rt_m', 'une_rt_f']
        health_datasets = ['hlth_rs_prshp', 'hlth_rs_beds']
        education_datasets = ['educ_uoe_enra', 'educ_uoe_enrs']

        if dataset_code in population_datasets:
            return 'population'
        elif dataset_code in economy_datasets:
            return 'economy'
        elif dataset_code in social_datasets:
            return 'social'
        elif dataset_code in health_datasets:
            return 'health'
        elif dataset_code in education_datasets:
            return 'education'
        else:
            return 'unknown'

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs Eurostat en base de données"""
        if not indicators:
            return 0

        stored = 0
        for ind in indicators:
            try:
                success = self.db.execute_update("""
                    INSERT OR REPLACE INTO demographic_data
                    (indicator_id, country_code, country_name, value, year,
                     source, category, unit, metadata, last_update)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (
                    ind.get('indicator_id'),
                    ind.get('country_code'),
                    ind.get('country_name'),
                    ind.get('value'),
                    ind.get('year'),
                    ind.get('source'),
                    ind.get('category', 'unknown'),
                    ind.get('unit'),
                    json.dumps(ind.get('metadata', {}))
                ))
                if success:
                    stored += 1
            except Exception as e:
                logger.error(f"Erreur stockage indicateur Eurostat {ind.get('indicator_id')}: {e}")

        return stored

    def get_available_datasets(self) -> List[Dict]:
        """Liste des datasets Eurostat disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT indicator_id, COUNT(*) as records,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE source = 'eurostat'
            GROUP BY indicator_id
            ORDER BY indicator_id
        """)

        return [
            {
                'id': row[0],
                'records': row[1],
                'latest_year': row[2],
                'category': self._get_category(row[0])
            }
            for row in results
        ]