"""
Dates d'acquisition Sentinel-2 d'une vue (audit satellite de décembre 2026, 3.1 ; S22).

Les tuiles Copernicus du panneau sont demandées pour une période et un plafond de nuages (`copernicus_tiles.py`) :
chaque point montre l'acquisition la plus récente de la période qui le couvre, sous ce plafond. Ce service dit
lesquelles : il cherche dans le catalogue STAC public du Copernicus Data Space Ecosystem les produits Sentinel-2 L2A qui
recoupent la vue, dans la période, sous le plafond.

Pourquoi ce catalogue : il est public (aucun jeton, rien ne sort du compte du site) et hors du quota de l'API Sentinel
Hub, qui reste aux tuiles (page des quotas de CDSE, relevée le 09/12/2026 : colonne « S3, OData, STAC », 2 000 requêtes
par minute, pas de plafond mensuel). Essais du 09/12/2026 (audit, § 30) : réponse en 1 s environ ; sur Paris, 17
produits du 10/11 au 08/12, de 3,5 à 100 % de nuages ; le filtre n'accepte que `cql2-json`.

Limites, dites au panneau : le catalogue décrit les produits L2A ; une couche de l'instance du site qui lirait le niveau
L1C a les mêmes acquisitions, pas forcément la même couverture nuageuse. La couverture nuageuse est celle de chaque
produit (tuile MGRS de 110 km), comme celle du plafond `MAXCC`, pas celle de la vue.
"""

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)

STAC_SEARCH = 'https://stac.dataspace.copernicus.eu/v1/search'
COLLECTION = 'sentinel-2-l2a'
LIMIT = 100
TIMEOUT = (5, 15)
CACHE_TTL_S = 3600
CACHE_MAX = 256
# Côté de la vue au plus : au zoom 10, départ des couches Copernicus, une vue de 1 920 px fait 2,6° de large, 3,9° une
# fois agrandie d'un quart de chaque côté
MAX_BBOX_DEG = 5.0


def parse_bbox(raw: Optional[str]) -> tuple:
    """`W,S,E,N` en degrés → ((W, S, E, N), None), ou (None, raison)."""
    try:
        w, s, e, n = (float(v) for v in (raw or '').split(','))
    except ValueError:
        return None, 'emprise invalide (W,S,E,N en degrés)'
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        return None, 'emprise invalide (W < E, S < N, dans les bornes du globe)'
    if e - w > MAX_BBOX_DEG or n - s > MAX_BBOX_DEG:
        return None, f'emprise de plus de {MAX_BBOX_DEG:g}° de côté : rapprocher la vue'
    return (w, s, e, n), None


class S2Acquisitions:
    """Acquisitions Sentinel-2 L2A d'une emprise, d'une période et sous un plafond de nuages (catalogue STAC public)."""

    def __init__(self, session=None, now: Optional[Callable[[], datetime]] = None,
                 clock: Callable[[], float] = time.time):
        self._session = session
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._clock = clock
        self._cache = {}
        self._lock = threading.Lock()

    def _http(self):
        if self._session is not None:
            return self._session
        import requests
        return requests

    def search(self, bbox: tuple, period: dict) -> dict:
        """
        Args:
            bbox: (W, S, E, N) en degrés ; period: {'from', 'to', 'maxcc'} lu par `parse_period`.

        Returns:
            {'success': True, 'acquisitions': [...], 'products': n, 'truncated': bool, 'read_at', 'source'} ; chaque
            acquisition est un passage (satellite et heure, à la seconde), avec les produits (tuiles MGRS) qui
            recoupent la vue et leur couverture nuageuse, du plus récent au plus ancien ;
            ou {'success': False, 'reason'} : catalogue injoignable ou réponse illisible. Aucune liste n'est inventée.
        """
        key = (tuple(round(v, 3) for v in bbox), period['from'], period['to'], period['maxcc'])
        now_s = self._clock()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now_s - hit[0] < CACHE_TTL_S:
                return dict(hit[1])
        body = {
            'collections': [COLLECTION], 'bbox': list(bbox),
            'datetime': f"{period['from']}T00:00:00Z/{period['to']}T23:59:59Z",
            'limit': LIMIT, 'filter-lang': 'cql2-json',
            'filter': {'op': '<=', 'args': [{'property': 'eo:cloud_cover'}, period['maxcc']]},
            'fields': {'include': ['id', 'properties.datetime', 'properties.eo:cloud_cover', 'properties.platform',
                                   'properties.grid:code'],
                       'exclude': ['assets', 'links', 'geometry', 'bbox']},
            'sortby': [{'field': 'properties.datetime', 'direction': 'desc'}],
        }
        try:
            resp = self._http().post(STAC_SEARCH, json=body, timeout=TIMEOUT)
        except Exception as e:
            logger.warning("[S2] Catalogue STAC injoignable : %s", e.__class__.__name__)
            return {'success': False, 'reason': f'catalogue Copernicus injoignable ({e.__class__.__name__})'}
        if resp.status_code != 200:
            return {'success': False, 'reason': f'le catalogue Copernicus a répondu {resp.status_code}'}
        try:
            features = resp.json()['features']
            products = [(f['properties']['datetime'], f['properties'].get('platform'),
                         f['properties'].get('grid:code'), f['properties']['eo:cloud_cover']) for f in features]
        except Exception:
            return {'success': False, 'reason': 'réponse du catalogue Copernicus illisible'}
        passes = {}
        for when, platform, grid, cloud in products:
            p = passes.setdefault((when[:19], platform), {
                'datetime': when[:19] + 'Z', 'date': when[:10], 'platform': platform, 'tiles': []})
            p['tiles'].append({'tile': grid, 'cloud_cover': cloud})
        acquisitions = sorted(passes.values(), key=lambda a: a['datetime'], reverse=True)
        out = {'success': True, 'acquisitions': acquisitions, 'products': len(products),
               'truncated': len(products) >= LIMIT, 'collection': COLLECTION,
               'read_at': self._now().strftime('%Y-%m-%dT%H:%M:%SZ'), 'source': 'catalogue STAC public de CDSE'}
        with self._lock:
            if len(self._cache) >= CACHE_MAX:
                self._cache.clear()
            self._cache[key] = (now_s, out)
        return dict(out)
