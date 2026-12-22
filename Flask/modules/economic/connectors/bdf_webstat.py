"""
Connecteur Banque de France Webstat — API Opendatasoft.

Source quotidienne officielle pour :
- Courbe TEC France (1Y→30Y) — Taux de l'Échéance Constante
- Taux directeurs BCE (refi, dépôt, marginal)

API : https://webstat.banque-france.fr/api/explore/v2.1/
Auth : query param apikey (clé Opendatasoft)
"""

import logging
import os
import requests
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

BASE_URL = 'https://webstat.banque-france.fr/api/explore/v2.1/catalog/datasets/observations/exports/json/'

# Courbe TEC France — rendements quotidiens emprunts d'État
TEC_SERIES = {
    'fr_1y':  'FM.D.FR.EUR.FR2.BB.FRMOYTEC1.HSTA',
    'fr_2y':  'FM.D.FR.EUR.FR2.BB.FRMOYTEC2.HSTA',
    'fr_3y':  'FM.D.FR.EUR.FR2.BB.FRMOYTEC3.HSTA',
    'fr_5y':  'FM.D.FR.EUR.FR2.BB.FRMOYTEC5.HSTA',
    'fr_7y':  'FM.D.FR.EUR.FR2.BB.FRMOYTEC7.HSTA',
    'fr_10y': 'FM.D.FR.EUR.FR2.BB.FRMOYTEC10.HSTA',
    'fr_20y': 'FM.D.FR.EUR.FR2.BB.FRMOYTEC20.HSTA',
    'fr_25y': 'FM.D.FR.EUR.FR2.BB.FRMOYTEC25.HSTA',
    'fr_30y': 'FM.D.FR.EUR.FR2.BB.FRMOYTEC30.HSTA',
}

# Taux directeurs BCE
ECB_SERIES = {
    'ecb_refi':     'FM.D.U2.EUR.4F.KR.MRR_FR.LEV',
    'ecb_deposit':  'FM.D.U2.EUR.4F.KR.DFR.LEV',
    'ecb_marginal': 'FM.D.U2.EUR.4F.KR.MLFR.LEV',
}


def _get_api_key() -> Optional[str]:
    return os.environ.get('BDF_APIKEY')


def fetch_series(series_key: str, limit: int = 5) -> Optional[List[dict]]:
    """Récupère les dernières observations d'une série BdF Webstat.

    Returns:
        Liste d'observations [{'time_period_end': '2026-09-25', 'obs_value': 4.634, ...}]
        ou None en cas d'erreur.
    """
    api_key = _get_api_key()
    if not api_key:
        logger.warning("[BDF] BDF_APIKEY non configurée")
        return None

    try:
        resp = requests.get(BASE_URL, params={
            'refine': f'series_key:"{series_key}"',
            'order_by': '-time_period_end',
            'limit': limit,
            'apikey': api_key,
        }, timeout=15)

        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                return data
            return None
        else:
            logger.warning("[BDF] HTTP %d pour %s", resp.status_code, series_key)
            return None
    except Exception as e:
        logger.error("[BDF] Erreur fetch %s: %s", series_key, e)
        return None


def get_latest_value(series_key: str) -> Optional[dict]:
    """Récupère la dernière observation non-null d'une série.

    Returns:
        {'value': float, 'date': str} ou None.
    """
    obs_list = fetch_series(series_key, limit=5)
    if not obs_list:
        return None

    for obs in obs_list:
        val = obs.get('obs_value')
        if val is not None:
            return {
                'value': float(val),
                'date': obs.get('time_period_end', obs.get('time_period')),
            }
    return None


def get_tec_curve() -> Dict[str, dict]:
    """Récupère la courbe TEC complète (dernière valeur par maturité).

    Returns:
        {'fr_1y': {'value': 3.26, 'date': '2026-09-25'}, ...}
    """
    result = {}
    for key, series_key in TEC_SERIES.items():
        latest = get_latest_value(series_key)
        if latest:
            result[key] = latest
            logger.debug("[BDF] TEC %s = %.3f @ %s", key, latest['value'], latest['date'])
    if result:
        logger.info("[BDF] Courbe TEC: %d/%d maturités", len(result), len(TEC_SERIES))
    return result


def get_ecb_rates() -> Dict[str, dict]:
    """Récupère les taux directeurs BCE quotidiens.

    Returns:
        {'ecb_refi': {'value': 2.65, 'date': '...'}, ...}
    """
    result = {}
    for key, series_key in ECB_SERIES.items():
        latest = get_latest_value(series_key)
        if latest:
            result[key] = latest
    if result:
        logger.info("[BDF] BCE rates: %d/%d", len(result), len(ECB_SERIES))
    return result


def get_tec_history(maturity: str = '10y', days: int = 90) -> List[dict]:
    """Récupère l'historique d'une maturité TEC.

    Args:
        maturity: '1y', '2y', '3y', '5y', '7y', '10y', '20y', '25y', '30y'
        days: nombre de jours d'historique

    Returns:
        [{'date': '2026-09-25', 'value': 4.634}, ...] trié du plus récent au plus ancien.
        Les weekends (obs_value=None) sont filtrés.
    """
    key = f'fr_{maturity}'
    series_key = TEC_SERIES.get(key)
    if not series_key:
        logger.warning("[BDF] Maturité inconnue: %s", maturity)
        return []

    obs_list = fetch_series(series_key, limit=days)
    if not obs_list:
        return []

    return [
        {'date': obs.get('time_period_end', obs.get('time_period')),
         'value': float(obs['obs_value'])}
        for obs in obs_list
        if obs.get('obs_value') is not None
    ]
