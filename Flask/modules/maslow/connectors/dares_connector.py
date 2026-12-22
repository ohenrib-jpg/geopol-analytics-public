"""
Flask/modules/maslow/connectors/dares_connector.py
Connecteur DARES Open Data (API OpenDataSoft v2.1) — chomage France Travail.
Sans auth, donnees publiques.
"""

import logging
import requests

logger = logging.getLogger(__name__)


class DARESConnector:
    BASE_URL = 'https://data.dares.travail-emploi.gouv.fr/api/explore/v2.1'
    DATASET_CHOMAGE = 'dares_defm_stock_regions_brut_mens'
    TIMEOUT = 30

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/1.0 (maslow-connector)',
            'Accept': 'application/json',
        })

    def get_chomage_national(self) -> dict:
        """
        Recupere le dernier stock d'inscrits France Travail cat. ABC (national).
        Retourne: {value: 5234500, date: '2026-05', category: 'ABC'}
        """
        url = f'{self.BASE_URL}/catalog/datasets/{self.DATASET_CHOMAGE}/records'
        params = {
            'where': (
                'categorie="ABC" AND sexe="Total" AND tranche_d_age="Total" '
                'AND anciennete="Total" AND code_departement="Total"'
            ),
            'order_by': 'date DESC',
            'limit': 1,
        }
        try:
            resp = self.session.get(url, params=params, timeout=self.TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
            results = data.get('results', [])
            if not results:
                logger.warning("[DARES] Aucun resultat pour chomage ABC national")
                return None
            record = results[0]
            value = record.get('nombre_de_demandeurs_d_emploi')
            date_str = record.get('date')
            if value is None:
                logger.warning("[DARES] Champ nombre_de_demandeurs_d_emploi absent")
                return None
            return {
                'value': int(value),
                'date': date_str,
                'category': 'ABC',
            }
        except Exception as e:
            logger.error("[DARES] get_chomage_national error: %s", e)
            return None

    def test_connection(self) -> bool:
        """Teste la connectivite a l'API DARES."""
        try:
            url = f'{self.BASE_URL}/catalog/datasets/{self.DATASET_CHOMAGE}'
            resp = self.session.get(url, timeout=10)
            return resp.status_code == 200
        except Exception:
            return False
