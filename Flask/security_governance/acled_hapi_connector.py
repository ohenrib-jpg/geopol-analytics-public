"""
ACLED par HDX HAPI (Humanitarian API) : séries mensuelles par pays, sans téléchargement de fichier (audit, addendum 79).

Depuis le 2 ou 3 novembre 2026, HDX oppose au serveur un contrôle anti-robot sur le téléchargement des fichiers XLSX
d'ACLED (202, `x-amzn-waf-action: challenge`) ; on ne le contourne pas. HAPI est l'interface programmatique publique de
HDX : `GET /api/v2/coordination-context/conflict-events`, par pays (code ISO 3166 alpha-3) et par type d'événement
(`political_violence`, `civilian_targeting`, `demonstration`), une ligne par mois et par unité administrative, avec le
nombre d'événements et de morts. Couverture mondiale (essai du serveur, 05/11/2026 : Iran, Russie, États-Unis, France
compris), données jusqu'au mois précédent. Accès par un identifiant d'application (nom et adresse en base64), lu dans
`HDX_HAPI_APP_IDENTIFIER` ; au plus 10 000 lignes par réponse : pagination par `offset`.

Même interface que `ACLEDHDXConnector` pour l'indice de conflit : `get_monthly_totals(nom, type)` et
`data_as_of(nom, type)`. Quand HAPI échoue pour un pays, le connecteur de repli (fichiers HDX et leur cache disque daté)
sert ce pays, et le dit (`served_by`).
"""

import logging
import os
import re
import threading
import time
from datetime import datetime
from typing import Dict, Optional

import requests

logger = logging.getLogger(__name__)

HAPI_URL = 'https://hapi.humdata.org/api/v2/coordination-context/conflict-events'
PAGE_LIMIT = 10_000              # maximum d'une réponse
HISTORY_MONTHS = 30              # 24 mois de référence, 3 de durée, le mois de référence, et deux de marge
APP_IDENTIFIER_ENV = 'HDX_HAPI_APP_IDENTIFIER'
RESOURCE_URL = 'https://hapi.humdata.org/api/v2/metadata/resource'
# Débit (addendum 80) : trois requêtes à la fois, environ 150 en quelques secondes, valaient au serveur des « 429 Too
# Many Requests » pour 44 pays sur 76 le 05/11/2026. Une requête à la fois, une seconde au moins entre deux, et jusqu'à
# trois nouvelles tentatives après un 429 (délai demandé par `Retry-After`, sinon 5, 10, 20 s).
MIN_INTERVAL_SECONDS = 1.0
RETRY_DELAYS = (5, 10, 20)
_AS_OF = re.compile(r'as-of-(\d{4}-\d{2}-\d{2})')


def _first_month(now: datetime, months: int) -> str:
    y, m = now.year, now.month
    for _ in range(months - 1):
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return f'{y}-{m:02d}-01'


def monthly_totals(rows) -> Dict:
    """{(année, mois): {'events', 'fatalities'}} à partir des lignes HAPI : la somme de toutes les lignes du mois.
    Les niveaux administratifs ne s'emboîtent pas : une ligne de niveau 1 est une unité sans subdivision, pas le total
    de sa région (relevé du 05/11/2026, Ukraine, septembre : deux lignes de niveau 1 à 0 mort et 137 de niveau 2 à
    3 909, soit le total du fichier HDX). Prendre le seul niveau le plus agrégé donnait 0 (règle de la #197, corrigée
    ici). Des morts non renseignés (null) ne sont pas des zéros : le mois les compte dans `fatalities_missing`."""
    by_month: Dict = {}
    for r in rows or []:
        try:
            start = str(r['reference_period_start'])
            key = (int(start[:4]), int(start[5:7]))
        except (KeyError, TypeError, ValueError):
            continue
        by_month.setdefault(key, []).append(r)
    totals = {}
    for key, rows_at in by_month.items():
        known = [x.get('fatalities') for x in rows_at if x.get('fatalities') is not None]
        totals[key] = {'events': sum(int(x.get('events') or 0) for x in rows_at),
                       'fatalities': sum(int(f) for f in known),
                       'fatalities_missing': len(rows_at) - len(known)}
    return totals


def as_of_date(text: Optional[str]) -> Optional[str]:
    """Date de version d'un fichier ACLED (« …_as-of-2026-10-30.xlsx ») ; None si le nom n'en porte pas."""
    m = _AS_OF.search(str(text or ''))
    return m.group(1) if m else None


class ACLEDHAPIConnector:
    """Séries mensuelles ACLED par HAPI, avec un connecteur de repli par pays."""

    PROVIDER = 'HDX HAPI'

    def __init__(self, app_identifier: str, iso3_by_name: Dict[str, str], fallback=None, session=None,
                 now: Optional[datetime] = None):
        self._app = app_identifier
        self._iso3 = dict(iso3_by_name)
        self._fallback = fallback
        self._now = now
        self._as_of: Dict = {}
        self._served: Dict = {}
        self._versions: Dict = {}                   # (nom, type) -> date de version du fichier ACLED servi
        self._resource_as_of: Dict = {}             # identifiant de ressource HDX -> date de version
        self._lock = threading.Lock()
        self._last_call = 0.0
        if session is None:
            session = requests.Session()
            session.headers['User-Agent'] = 'GEOPOL-Analytics/1.0'
        self._session = session

    def _get(self, url: str, params: Dict):
        """Une requête à la fois (verrou partagé par les fils de l'indice), espacées d'au moins MIN_INTERVAL_SECONDS ;
        nouvelles tentatives après un 429."""
        for attempt in range(len(RETRY_DELAYS) + 1):
            with self._lock:
                wait = self._last_call + MIN_INTERVAL_SECONDS - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                r = self._session.get(url, params=params, timeout=(10, 60))
                self._last_call = time.monotonic()
            if r.status_code != 429 or attempt == len(RETRY_DELAYS):
                return r
            retry_after = str((getattr(r, 'headers', None) or {}).get('Retry-After') or '')
            time.sleep(min(int(retry_after), 60) if retry_after.isdigit() else RETRY_DELAYS[attempt])
        return r

    def _version(self, resource_ids) -> Optional[str]:
        """Date de version (« as-of ») des fichiers ACLED d'où viennent les lignes : la plus ancienne si plusieurs."""
        dates = []
        for rid in sorted(i for i in resource_ids if i):
            if rid not in self._resource_as_of:
                found = None
                try:
                    r = self._get(RESOURCE_URL, {'app_identifier': self._app, 'resource_hdx_id': rid,
                                                 'output_format': 'json'})
                    for d in ((r.json() or {}).get('data') or []) if r.status_code == 200 else []:
                        found = as_of_date(d.get('name')) or as_of_date(d.get('download_url'))
                except Exception as e:
                    logger.info('[HAPI] version de la ressource %s illisible : %s', rid, e)
                self._resource_as_of[rid] = found
            if self._resource_as_of[rid]:
                dates.append(self._resource_as_of[rid])
        return min(dates) if dates else None

    def _fetch(self, iso3: str, kind: str):
        now = self._now or datetime.utcnow()
        rows, offset = [], 0
        while True:
            r = self._get(HAPI_URL, {
                'app_identifier': self._app, 'location_code': iso3, 'event_type': kind,
                'start_date': _first_month(now, HISTORY_MONTHS), 'output_format': 'json',
                'limit': PAGE_LIMIT, 'offset': offset})
            if r.status_code != 200:
                raise ValueError(f'HAPI {r.status_code} : {str(getattr(r, "text", ""))[:120]}')
            page = (r.json() or {}).get('data') or []
            rows += page
            if len(page) < PAGE_LIMIT:
                return monthly_totals(rows), self._version({x.get('resource_hdx_id') for x in rows})
            offset += PAGE_LIMIT

    def get_monthly_totals(self, name: str, kind: str = 'political_violence') -> Dict:
        iso3 = self._iso3.get(name)
        try:
            if not iso3:
                raise ValueError(f'pas de code ISO-3 pour {name}')
            totals, version = self._fetch(iso3, kind)
            self._as_of[(name, kind)] = (self._now or datetime.utcnow()).isoformat()
            self._versions[(name, kind)] = version
            self._served[(name, kind)] = 'hapi'
            return totals
        except Exception as e:
            if self._fallback is None:
                raise
            logger.warning('[HAPI] %s/%s indisponible (%s) : repli sur les fichiers HDX', name, kind, e)
            totals = self._fallback.get_monthly_totals(name, kind)
            dated = getattr(self._fallback, 'data_as_of', None)
            self._as_of[(name, kind)] = dated(name, kind) if callable(dated) else None
            self._served[(name, kind)] = 'hdx'
            return totals

    def data_as_of(self, name: str, kind: str = 'political_violence') -> Optional[str]:
        return self._as_of.get((name, kind))

    def served_by(self, name: str, kind: str = 'political_violence') -> Optional[str]:
        return self._served.get((name, kind))

    def data_version(self, name: str, kind: str = 'political_violence') -> Optional[str]:
        """Date de version (« as-of ») du fichier ACLED servi par HAPI ; None pour le repli (fichiers HDX)."""
        return self._versions.get((name, kind)) if self._served.get((name, kind)) == 'hapi' else None


def monthly_source(hdx_connector):
    """Source des séries ACLED de l'indice de conflit : HAPI, avec les fichiers HDX en repli, quand l'identifiant
    d'application est configuré ; sinon les fichiers HDX seuls (et leur cache daté), et le journal le dit."""
    from Flask.modules.investo_meter.conflict_index import ACLED_ISO3, ACLED_NAMES
    app = os.environ.get(APP_IDENTIFIER_ENV, '').strip()
    if not app:
        logger.warning('[HAPI] %s absent : séries ACLED par les fichiers HDX seuls', APP_IDENTIFIER_ENV)
        return hdx_connector
    iso3_by_name = {name: ACLED_ISO3[code] for code, name in ACLED_NAMES.items() if code in ACLED_ISO3}
    return ACLEDHAPIConnector(app, iso3_by_name, fallback=hdx_connector)
