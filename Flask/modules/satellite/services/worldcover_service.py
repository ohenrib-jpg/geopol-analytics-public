"""
ESA WorldCover 2021 servie par le Microsoft Planetary Computer (audit satellite de décembre 2026, 0.7 ; défaut B10).

Avant : la couche lisait le WMS de Terrascope (`services.terrascope.be`) à travers le proxy du serveur. La source ne
répond plus : le 07/12/2026 et le 08/12/2026, « Remote end closed connection » depuis le serveur, coupure HTTP/2 depuis
l'environnement d'essai. Chaque tuile rendait 500, avec le texte brut de l'exception, pendant que le panneau affichait
« Couche chargée (proxy) ».

Désormais la même donnée (ESA WorldCover v2.0.0, année 2021, 10 m, licence CC BY 4.0) vient du Planetary Computer, sans
clé. Essais du 08/12/2026 :
- `mosaic/register` rend un identifiant de mosaïque ;
- les tuiles PNG portent exactement les couleurs de la légende officielle, avec la mer transparente ;
- le centre de Paris est « bâti » à 84 % au zoom 12 ;
- sous le zoom 6, la source refuse (400, « below the minimum zoom level 6 »).

Le navigateur lit les tuiles directement chez la source : le serveur (2 workers de 4 threads) ne relaie aucune tuile. Il
fournit seulement l'adresse, après avoir vérifié qu'une tuile connue répond, avec les couleurs de la légende. Une source
qui échoue rend la couche « non disponible », avec sa raison, au lieu d'une couche vide présentée comme chargée.
"""

import logging
import re
import threading
import time
from datetime import datetime, timezone
from io import BytesIO
from typing import Optional

import requests

logger = logging.getLogger(__name__)

PC_DATA_API = 'https://planetarycomputer.microsoft.com/api/data/v1'
REGISTER_URL = f'{PC_DATA_API}/mosaic/register'
# Version 2.0.0 = carte de 2021 (la 1.0.0 est celle de 2020)
SEARCH = {'collections': ['esa-worldcover'], 'filter-lang': 'cql2-json',
          'filter': {'op': '=', 'args': [{'property': 'esa_worldcover:product_version'}, '2.0.0']}}
TILE_QUERY = 'collection=esa-worldcover&assets=map&colormap_name=esa-worldcover'
SOURCE_MIN_ZOOM = 6            # refus de la source en dessous (400, relevé du 08/12/2026)
PROBE_TILE = (9, 259, 176)     # région parisienne : terre, plusieurs classes (relevé du 08/12/2026)
# L'identifiant de mosaïque contient l'heure d'enregistrement + 24 h (deux enregistrements du 08/12/2026), sans doute
# son expiration : l'adresse est renouvelée toutes les 6 h, bien avant.
TTL_OK_S = 6 * 3600
TTL_FAIL_S = 600
_SEARCH_ID = re.compile(r'^[A-Za-z0-9._-]{1,128}$')

VINTAGE = 2021
VERSION = '2.0.0'
ATTRIBUTION = ('© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by '
               'ESA WorldCover consortium · CC BY 4.0 · tuiles Microsoft Planetary Computer')

# Légende officielle ESA WorldCover (valeur, classe, couleur)
LEGEND = (
    (10, 'Couvert arboré', '#006400'),
    (20, 'Arbustes', '#ffbb22'),
    (30, 'Prairies', '#ffff4c'),
    (40, 'Cultures', '#f096ff'),
    (50, 'Bâti', '#fa0000'),
    (60, 'Sol nu ou végétation clairsemée', '#b4b4b4'),
    (70, 'Neige et glace', '#f0f0f0'),
    (80, 'Eaux permanentes', '#0064c8'),
    (90, 'Zones humides herbacées', '#0096a0'),
    (95, 'Mangroves', '#00cf75'),
    (100, 'Mousses et lichens', '#fae6a0'),
)
PALETTE = {tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for _, _, c in LEGEND}
MIN_PALETTE_SHARE = 0.99       # part des pixels opaques aux couleurs de la légende exigée sur la tuile témoin


def _iso(t: datetime) -> str:
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def probe_colours(png: bytes) -> tuple:
    """(pixels opaques, part de ces pixels aux couleurs de la légende) d'une tuile PNG ; (0, None) si illisible."""
    try:
        from PIL import Image
        im = Image.open(BytesIO(png)).convert('RGBA')
    except Exception:
        return 0, None
    opaque = [p[:3] for p in im.getdata() if p[3] == 255]
    if not opaque:
        return 0, None
    return len(opaque), sum(p in PALETTE for p in opaque) / len(opaque)


class WorldCoverService:
    def __init__(self):
        self._lock = threading.Lock()
        self._cached: Optional[tuple] = None      # (heure, résultat)

    def get_tile_template(self) -> dict:
        """Adresse des tuiles vérifiée, ou échec avec sa raison. Mis en cache 6 h (succès) ou 10 min (échec)."""
        with self._lock:
            if self._cached:
                at, result = self._cached
                if time.time() - at < (TTL_OK_S if result['success'] else TTL_FAIL_S):
                    return result
        result = self._resolve()
        with self._lock:
            self._cached = (time.time(), result)
        if not result['success']:
            logger.warning(f"[WorldCover] source non disponible : {result['error']}")
        return result

    def _resolve(self) -> dict:
        now = datetime.now(timezone.utc)
        out = {'success': False, 'error': None, 'checked_at': _iso(now), 'url_template': None, 'vintage': VINTAGE,
               'version': VERSION, 'source_min_zoom': SOURCE_MIN_ZOOM, 'attribution': ATTRIBUTION,
               'source': 'Microsoft Planetary Computer (collection esa-worldcover)'}
        try:
            r = requests.post(REGISTER_URL, json=SEARCH, timeout=15)
            if r.status_code != 200:
                out['error'] = f'enregistrement de la mosaïque refusé (HTTP {r.status_code})'
                return out
            search_id = (r.json() or {}).get('searchid')
            if not isinstance(search_id, str) or not _SEARCH_ID.match(search_id):
                out['error'] = 'réponse sans identifiant de mosaïque lisible'
                return out
            template = f'{PC_DATA_API}/mosaic/{search_id}/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}.png?{TILE_QUERY}'
            z, x, y = PROBE_TILE
            t = requests.get(template.format(z=z, x=x, y=y), timeout=20)
        except requests.RequestException as e:
            out['error'] = f'source injoignable ({e.__class__.__name__})'
            return out
        except ValueError:
            out['error'] = "réponse d'enregistrement illisible"
            return out
        if t.status_code != 200:
            out['error'] = f'tuile témoin refusée (HTTP {t.status_code})'
            return out
        opaque, share = probe_colours(t.content)
        if not opaque:
            out['error'] = 'tuile témoin vide ou illisible sur une zone de terre'
            return out
        if share < MIN_PALETTE_SHARE:
            out['error'] = f'tuile témoin hors de la légende officielle ({share:.0%} des pixels aux couleurs ESA)'
            return out
        out.update(success=True, url_template=template)
        return out
