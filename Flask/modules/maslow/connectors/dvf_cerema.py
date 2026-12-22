"""
Flask/modules/maslow/connectors/dvf_cerema.py
Connecteur DVF Cerema — accessibilite immobiliere.
Endpoints publics (pas de JWT) mais potentiel blocage IP.
Graceful degradation si 403.
"""

import logging
import statistics
import requests

logger = logging.getLogger(__name__)

# Seuils normalisation prix/m2 France
_PRICE_LOW = 3000.0     # €/m² — zone accessible
_PRICE_HIGH = 12000.0   # €/m² — zone tres chere


class DVFCeremaConnector:
    BASE_URL = 'https://apidf-preprod.cerema.fr'
    TIMEOUT = 30

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/1.0 (maslow-dvf-connector)',
            'Accept': 'application/json',
        })

    def get_affordability(self, code_departement='75') -> dict:
        """
        Calcule l'accessibilite immobiliere pour un departement.
        Strategie: indicateurs agreges > mutations brutes > None.
        Retourne: {affordability_score, median_price_sqm, n_transactions, source}
        """
        # Strategie 1: endpoint indicateurs accessibilite (agrege)
        result = self._try_indicators_endpoint(code_departement)
        if result:
            return result

        # Strategie 2: endpoint mutations brutes (calcul local)
        result = self._try_mutations_endpoint(code_departement)
        if result:
            return result

        logger.warning("[DVF] API inaccessible (403?) — graceful degradation")
        return None

    def _try_indicators_endpoint(self, code_dep: str) -> dict:
        """GET /indicateurs/dv3f/prix/annuel/ — prix agreges."""
        url = f'{self.BASE_URL}/indicateurs/dv3f/prix/annuel/'
        params = {'code_departement': code_dep}
        try:
            resp = self.session.get(url, params=params, timeout=self.TIMEOUT)
            if resp.status_code == 403:
                return None
            resp.raise_for_status()
            data = resp.json()
            results = data.get('results', data) if isinstance(data, dict) else data
            if isinstance(results, list) and results:
                latest = results[0]
                median = latest.get('prix_median_m2') or latest.get('prix_median')
                if median:
                    score = self._compute_score(float(median))
                    return {
                        'affordability_score': score,
                        'median_price_sqm': round(float(median), 0),
                        'n_transactions': latest.get('nb_transactions'),
                        'source': 'cerema_indicators',
                    }
        except requests.exceptions.HTTPError:
            return None
        except Exception as e:
            logger.debug("[DVF] indicators error: %s", e)
        return None

    def _try_mutations_endpoint(self, code_dep: str) -> dict:
        """GET /dvf_opendata/mutations/ — transactions brutes, calcul median local."""
        url = f'{self.BASE_URL}/dvf_opendata/mutations/'
        params = {
            'code_departement': code_dep,
            'nature_mutation': 'Vente',
            'page_size': 500,
        }
        try:
            resp = self.session.get(url, params=params, timeout=self.TIMEOUT)
            if resp.status_code == 403:
                return None
            resp.raise_for_status()
            data = resp.json()
            results = data.get('results', [])
            if not results:
                return None

            prices_sqm = []
            for r in results:
                prix = r.get('valeur_fonciere')
                surface = r.get('surface_reelle_bati')
                if prix and surface and float(surface) > 10:
                    prices_sqm.append(float(prix) / float(surface))

            if len(prices_sqm) < 10:
                return None

            # Filtrage IQR
            prices_sqm.sort()
            q1_idx = len(prices_sqm) // 4
            q3_idx = 3 * len(prices_sqm) // 4
            q1 = prices_sqm[q1_idx]
            q3 = prices_sqm[q3_idx]
            iqr = q3 - q1
            low = q1 - 1.5 * iqr
            high = q3 + 1.5 * iqr
            filtered = [p for p in prices_sqm if low <= p <= high]

            if not filtered:
                return None

            median = statistics.median(filtered)
            score = self._compute_score(median)
            return {
                'affordability_score': round(score, 1),
                'median_price_sqm': round(median, 0),
                'n_transactions': len(filtered),
                'source': 'cerema_mutations',
            }
        except requests.exceptions.HTTPError:
            return None
        except Exception as e:
            logger.debug("[DVF] mutations error: %s", e)
        return None

    def _compute_score(self, median_price_sqm: float) -> float:
        """Score 0-100 : 100 = tres accessible, 0 = inabordable."""
        ratio = (median_price_sqm - _PRICE_LOW) / (_PRICE_HIGH - _PRICE_LOW)
        ratio = max(0.0, min(1.0, ratio))
        return round((1.0 - ratio) * 100.0, 1)

    def test_connection(self) -> bool:
        """Teste la connectivite a l'API Cerema."""
        try:
            resp = self.session.get(f'{self.BASE_URL}/schema/', timeout=10)
            return resp.status_code == 200
        except Exception:
            return False
