"""
Flask/modules/economic/connectors/bls.py
Connecteur du Bureau of Labor Statistics (États-Unis), décision de l'auteur du projet du 17/10/2026.

Deux accès, deux usages :
- **API** (https://api.bls.gov/publicAPI/v2/timeseries/data/) pour les séries courantes (IPC, emploi, salaires…) :
  version 2 avec une clé d'enregistrement gratuite (`BLS_API_KEY` : 500 requêtes par jour, 50 séries, 20 ans),
  version 1 sans clé (25 requêtes par jour et par adresse, 25 séries, 10 ans). Quota épuisé, série inconnue ou
  réseau en panne : échec explicite (`success: False`, raison), jamais une série vide présentée comme une mesure.
- **Fichiers en vrac** (https://download.bls.gov/pub/time.series/<enquête>/) pour les enquêtes annuelles entières,
  comme l'enquête sur les dépenses des ménages (Consumer Expenditure Survey, `cx`) : sans quota d'API. Le BLS exige
  une adresse de contact dans l'en-tête User-Agent (403 sinon) : elle se lit dans `BLS_CONTACT_EMAIL`, jamais dans
  le code. Sans elle, l'accès en vrac échoue et le dit.
"""

import io
import json
import logging
import os
from typing import Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

API_V1 = 'https://api.bls.gov/publicAPI/v1/timeseries/data/'
API_V2 = 'https://api.bls.gov/publicAPI/v2/timeseries/data/'
BULK = 'https://download.bls.gov/pub/time.series'
MAX_SERIES = {1: 25, 2: 50}
TIMEOUT = 60


def _failure(reason: str, **extra) -> dict:
    return {'success': False, 'error': reason, 'series': {}, **extra}


def parse_api_response(js: dict) -> dict:
    """{'success', 'series': {id: {'AAAA-Pnn': valeur}}, 'messages'} ; échec si le BLS n'a pas traité la requête."""
    if not isinstance(js, dict) or js.get('status') != 'REQUEST_SUCCEEDED':
        messages = (js or {}).get('message') if isinstance(js, dict) else None
        return _failure('; '.join(messages or []) or f"réponse du BLS : {(js or {}).get('status')}")
    series = {}
    for item in (js.get('Results') or {}).get('series') or []:
        points = {}
        for d in item.get('data') or []:
            try:
                points[f"{d['year']}-{d['period']}"] = float(d['value'])
            except (KeyError, TypeError, ValueError):
                continue                      # « - » ou valeur non publiée : absente
        series[item.get('seriesID')] = points
    return {'success': True, 'error': None, 'series': series, 'messages': js.get('message') or []}


def fetch_api(series_ids: Iterable[str], start_year: int, end_year: int, post: Optional[Callable] = None,
              api_key: Optional[str] = None) -> dict:
    """Séries par l'API, par lots. `post(url, payload)` rend le JSON (injectable pour les tests)."""
    ids = list(dict.fromkeys(series_ids))
    key = api_key if api_key is not None else os.environ.get('BLS_API_KEY', '')
    version = 2 if key else 1
    if post is None:
        post = _requests_post
    out, messages = {}, []
    size = MAX_SERIES[version]
    for i in range(0, len(ids), size):
        payload = {'seriesid': ids[i:i + size], 'startyear': str(start_year), 'endyear': str(end_year)}
        if key:
            payload['registrationkey'] = key
        try:
            result = parse_api_response(post(API_V2 if version == 2 else API_V1, payload))
        except Exception as exc:
            return _failure(f'API BLS injoignable : {type(exc).__name__}: {exc}'[:200], api_version=version)
        if not result['success']:
            return {**result, 'api_version': version}
        out.update(result['series'])
        messages += result['messages']
    missing = [s for s in ids if not out.get(s)]
    return {'success': True, 'error': None, 'series': out, 'missing': missing, 'messages': messages,
            'api_version': version}


def monthly_levels(series: Dict[str, Dict[str, float]]) -> Dict[str, Dict[str, float]]:
    """{série: {'AAAA-Pnn': v}} (réponse de l'API) -> {série: {'AAAA-MM': v}}, mois M01 à M12 seulement (M13 = moyenne
    annuelle, recalculée par l'appelant sur douze mois publiés)."""
    out: Dict[str, Dict[str, float]] = {}
    for sid, points in (series or {}).items():
        for key, value in points.items():
            year, _, period = key.partition('-')
            if len(period) == 3 and period[0] == 'M' and period[1:].isdigit() and 1 <= int(period[1:]) <= 12:
                out.setdefault(sid, {})[f'{year}-{period[1:]}'] = value
    return out


def _requests_post(url: str, payload: dict) -> dict:
    import requests
    resp = requests.post(url, data=json.dumps(payload), headers={'Content-type': 'application/json'}, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def bulk_url(survey: str, name: str) -> str:
    return f'{BULK}/{survey}/{name}'


def fetch_bulk(survey: str, name: str, contact: Optional[str] = None, get: Optional[Callable] = None) -> dict:
    """Un fichier en vrac (texte). {'success', 'text'} ou échec explicite (contact absent, 403, réseau)."""
    contact = contact if contact is not None else os.environ.get('BLS_CONTACT_EMAIL', '')
    if not contact:
        return {'success': False, 'error': 'BLS_CONTACT_EMAIL absent : le BLS refuse les fichiers en vrac sans '
                                           'adresse de contact dans le User-Agent', 'text': None}
    if get is None:
        get = _requests_get
    try:
        return {'success': True, 'error': None, 'text': get(bulk_url(survey, name),
                                                             f'geopolanalytics.fr (contact: {contact})')}
    except Exception as exc:
        return {'success': False, 'error': f'BLS {survey}/{name} : {type(exc).__name__}: {exc}'[:200], 'text': None}


def _requests_get(url: str, user_agent: str) -> str:
    import requests
    resp = requests.get(url, headers={'User-Agent': user_agent}, timeout=300)
    resp.raise_for_status()
    return resp.text


def parse_bulk_data(text: str, wanted: Optional[set] = None) -> Dict[str, Dict[str, float]]:
    """Fichier `<enquête>.data.*` (séparé par tabulations : series_id, year, period, value, footnote_codes) ->
    {série: {'AAAA-Pnn': valeur}}, limité à `wanted` s'il est donné. Valeur illisible : absente."""
    out: Dict[str, Dict[str, float]] = {}
    for i, line in enumerate(io.StringIO(text or '')):
        if i == 0 and line.startswith('series_id'):
            continue
        parts = line.rstrip('\n').split('\t')
        if len(parts) < 4:
            continue
        sid = parts[0].strip()
        if wanted is not None and sid not in wanted:
            continue
        try:
            value = float(parts[3].strip())
        except ValueError:
            continue
        out.setdefault(sid, {})[f'{parts[1].strip()}-{parts[2].strip()}'] = value
    return out


# ── Enquête sur les dépenses des ménages (Consumer Expenditure Survey) ────────────────────────────────────────────────
# Série : CXU + poste + LB01 (quintiles de revenu) + 01 (tous) / 02-06 (quintiles 1 à 5) + M (moyenne, dollars par
# unité de consommation et par an). Vérifié dans cx.series le 17/10/2026 (dernière année publiée : 2024).
CE_QUINTILES = {'QU1': '02', 'QU2': '03', 'QU3': '04', 'QU4': '05', 'QU5': '06'}
CE_ALL = '01'


def ce_series_id(item: str, characteristic: str) -> str:
    return f'CXU{item}LB01{characteristic}M'


def ce_series_ids(items: Iterable[str]) -> List[str]:
    return [ce_series_id(item, c) for item in items for c in [CE_ALL] + list(CE_QUINTILES.values())]
