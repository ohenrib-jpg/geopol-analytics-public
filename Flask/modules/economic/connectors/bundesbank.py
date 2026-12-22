"""Rendement quotidien du Bund à 10 ans, Deutsche Bundesbank (API SDMX publique, sans clé).

Série BBSIS « D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A » : rendement à 10 ans dérivé de la courbe des taux des
titres fédéraux (coupon annuel), valeur quotidienne. C'est un taux à maturité constante tiré d'une courbe, pas le
rendement d'un emprunt de référence (même nature que le TEC 10 de la Banque de France).

Essai du 20/12/2026 depuis l'environnement de développement : réponse 200, « 2026-12-18 ; 3.23 » (dernière valeur publiée
le 18/12 à 12:36). Lot 8 de l'audit fonctionnel : le repli Eurostat des taux allemands n'a jamais fonctionné
(`EurostatAPIClient()` sans gestionnaire de cache) et le seul taux allemand lu était la moyenne MENSUELLE de l'OCDE, rapprochée
d'un taux français quotidien.
"""

import csv
import io
import logging
from typing import Dict, Optional

import requests

logger = logging.getLogger(__name__)

BBK_URL = 'https://api.statistiken.bundesbank.de/rest/data/BBSIS/{key}'
BUND_10Y_KEY = 'D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A'
SDMX_CSV = 'application/vnd.sdmx.data+csv;version=1.0.0'


def parse_sdmx_csv(text: str) -> Optional[Dict]:
    """Dernière observation chiffrée d'une réponse SDMX-CSV (séparateur « ; », point décimal). None si aucune."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip('\ufeff')), delimiter=';'))
    best = None
    for row in rows:
        period, raw = (row.get('TIME_PERIOD') or '').strip(), (row.get('OBS_VALUE') or '').strip()
        if not period or not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if best is None or period > best['date']:
            best = {'value': value, 'date': period[:10]}
    return best


def get_bund_10y(session=None, timeout: int = 20) -> Dict:
    """{'success': True, 'value', 'date', 'source', 'series'} ou {'success': False, 'error'} (jamais de valeur inventée)."""
    http = session or requests
    try:
        resp = http.get(BBK_URL.format(key=BUND_10Y_KEY), params={'lastNObservations': 5},
                        headers={'Accept': SDMX_CSV, 'User-Agent': 'GEOPOL-Analytics/1.0'}, timeout=timeout)
        if resp.status_code != 200:
            return {'success': False, 'error': f'Bundesbank HTTP {resp.status_code}'}
        point = parse_sdmx_csv(resp.text)
        if point is None:
            return {'success': False, 'error': 'Bundesbank : aucune observation chiffrée dans la réponse'}
        return {'success': True, **point, 'source': 'Deutsche Bundesbank (BBSIS)', 'series': BUND_10Y_KEY}
    except Exception as e:
        logger.warning('[BUNDESBANK] Bund 10 ans : %s', e)
        return {'success': False, 'error': f'Bundesbank : {type(e).__name__}: {e}'}
