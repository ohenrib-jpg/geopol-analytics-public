"""
Service spécialisé pour les données BCE (Banque Centrale Européenne)
"""
import logging
import requests
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class ECBService:
    """Service pour la récupération et le traitement des données BCE"""

    def __init__(self, db_manager):
        self.db = db_manager
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

    def fetch_ecb_data(self, flow_ref: str, key: str = None) -> List[Dict]:
        """
        Récupère des données BCE
        Ex: EXR (taux de change), ICP (inflation)
        """
        try:
            base_url = "https://data-api.ecb.europa.eu/service/data"
            url = f"{base_url}/{flow_ref}"

            if key:
                url += f"/{key}"

            params = {
                'format': 'jsondata',
                'detail': 'dataonly'
            }

            logger.info(f"[BANK] BCE: {flow_ref}")
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            data = response.json()
            return self._parse_ecb_response(data, flow_ref)

        except requests.exceptions.RequestException as e:
            logger.error(f"Erreur BCE {flow_ref}: {e}")
            return []
        except Exception as e:
            logger.error(f"Erreur parsing BCE: {e}")
            return []

    def _parse_ecb_response(self, data: Dict, flow_ref: str) -> List[Dict]:
        """Parse la réponse BCE (format SDMX-JSON)"""
        results = []

        try:
            if 'dataSets' not in data or not data['dataSets']:
                return results

            dataset = data['dataSets'][0]
            structure = data.get('structure', {})
            dimensions = structure.get('dimensions', {}).get('series', [])

            # Récupérer les observations
            if 'series' in dataset:
                for series_key, series_data in dataset['series'].items():
                    observations = series_data.get('observations', {})

                    for time_idx, obs_list in observations.items():
                        value = obs_list[0] if obs_list else None

                        if value is not None:
                            results.append({
                                'indicator_id': flow_ref,
                                'country_code': 'EU',
                                'country_name': 'Zone Euro',
                                'value': float(value),
                                'year': 2024,  # À améliorer avec le parsing du temps
                                'source': 'ecb',
                                'category': self._get_category(flow_ref),
                                'unit': 'index'
                            })

            logger.info(f"[OK] BCE: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse BCE: {e}")
            return results

    def _get_category(self, flow_ref: str) -> str:
        """Détermine la catégorie d'un flux BCE"""
        economy_flows = ['EXR', 'ICP', 'IRT', 'YLD']
        financial_flows = ['FM', 'MM', 'ST']

        if flow_ref in economy_flows:
            return 'economy'
        elif flow_ref in financial_flows:
            return 'finance'
        else:
            return 'unknown'

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs BCE en base de données"""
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
                logger.error(f"Erreur stockage indicateur BCE {ind.get('indicator_id')}: {e}")

        return stored

    def get_available_flows(self) -> List[Dict]:
        """Liste des flux BCE disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT indicator_id, COUNT(*) as records,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE source = 'ecb'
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

    def get_flow_name(self, flow_id: str) -> str:
        """Retourne un nom lisible pour un flux BCE"""
        flow_names = {
            'EXR': 'Taux de change',
            'ICP': 'Indice des prix à la consommation',
            'IRT': 'Taux d\'intérêt',
            'YLD': 'Rendement des obligations',
            'FM': 'Marchés financiers',
            'MM': 'Marché monétaire',
            'ST': 'Statistiques',
        }

        return flow_names.get(flow_id, flow_id)