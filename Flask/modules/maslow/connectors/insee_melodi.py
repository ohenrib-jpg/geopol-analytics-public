"""
Flask/modules/maslow/connectors/insee_melodi.py
Connecteur INSEE Melodi (SDMX JSON) — etat civil (nuptialite, natalite).
Sans auth, donnees publiques.

Phase 2B: fallback sur valeurs INSEE 2023.
Les dataflows etat civil seront affines dans une iteration future.
"""

import logging
import requests

logger = logging.getLogger(__name__)

# Valeurs INSEE 2023 (FALLBACK STATIQUE — si API Melodi indisponible)
_FALLBACK_ETAT_CIVIL = {
    'marriages_rate': 3.5,    # mariages pour 1000 habitants — reference INSEE 2023
    'births_rate': 10.7,      # naissances pour 1000 habitants — reference INSEE 2023
    'year': 2023,
    'source': 'fallback_insee_2023',
    'donnees_reelles': False,
}

# Dataflows connus pour l'etat civil (a affiner)
_DATAFLOW_NATALITE = 'NATALITE-COMMUNE'
_DATAFLOW_NUPTIALITE = 'ETAT-CIVIL-MARIAGES'


class INSEEMelodiConnector:
    BASE_URL = 'https://api.insee.fr/melodi/donnees/v1'
    TIMEOUT = 30

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/1.0 (maslow-connector)',
            'Accept': 'application/json',
        })

    def get_etat_civil(self) -> dict:
        """
        Recupere les taux de nuptialite et natalite via INSEE Melodi.
        Retourne: {marriages_rate, births_rate, year, source}
        Fallback: valeurs INSEE 2023 hardcodees si l'API echoue.
        """
        result = dict(_FALLBACK_ETAT_CIVIL)

        # Tentative natalite
        births = self._fetch_dataflow(_DATAFLOW_NATALITE)
        if births is not None:
            result['births_rate'] = births
            result['source'] = 'melodi_api'

        # Tentative nuptialite
        marriages = self._fetch_dataflow(_DATAFLOW_NUPTIALITE)
        if marriages is not None:
            result['marriages_rate'] = marriages
            result['source'] = 'melodi_api'

        return result

    def _fetch_dataflow(self, dataflow_id: str) -> float:
        """Recupere la derniere valeur d'un dataflow SDMX."""
        url = f'{self.BASE_URL}/{dataflow_id}'
        params = {'detail': 'full', 'format': 'json'}
        try:
            resp = self.session.get(url, params=params, timeout=self.TIMEOUT)
            if resp.status_code != 200:
                logger.debug("[INSEE] Dataflow %s HTTP %d", dataflow_id, resp.status_code)
                return None
            data = resp.json()
            return self._parse_sdmx_last_value(data)
        except Exception as e:
            logger.debug("[INSEE] Dataflow %s error: %s", dataflow_id, e)
            return None

    def _parse_sdmx_last_value(self, data: dict) -> float:
        """Extrait la derniere observation d'une reponse SDMX JSON."""
        try:
            datasets = data.get('data', {}).get('dataSets', [])
            if not datasets:
                return None
            series = datasets[0].get('series', {})
            if not series:
                return None
            # Prendre la premiere serie disponible
            first_series = next(iter(series.values()))
            observations = first_series.get('observations', {})
            if not observations:
                return None
            # Derniere observation (cle max)
            last_key = max(observations.keys(), key=int)
            values = observations[last_key]
            if values and len(values) > 0 and values[0] is not None:
                return float(values[0])
        except Exception as e:
            logger.debug("[INSEE] SDMX parse error: %s", e)
        return None

    def test_connection(self) -> bool:
        """Teste la connectivite a l'API INSEE Melodi."""
        try:
            resp = self.session.head(self.BASE_URL, timeout=10)
            return resp.status_code < 500
        except Exception:
            return False
