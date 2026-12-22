"""
Lecture d'une couche GIBS en un point par sa table de couleurs officielle (audit satellite de décembre 2026, 3.8 ; S24).

GIBS publie, pour chaque produit coloré, la table qui associe une couleur à un intervalle de valeurs (ou à une classe) :
https://gibs.earthdata.nasa.gov/colormaps/v1.3/<table>.xml. Une couleur lue dans une tuile donne donc un intervalle,
publié comme tel (règle 7 de la vérité des données), jamais un nombre inventé au milieu.

Essais du 09/12/2026 (audit, § 32) : les tuiles des 17 produits retenus sont des PNG à palette dont tous les pixels
opaques ont exactement une couleur de la table, au niveau natif comme aux niveaux inférieurs ; la bande jour/nuit (91 %)
et l'infrarouge de Himawari (74 à 92 %, image RVBA) ne le sont pas et ne se lisent pas : aucune couleur « la plus
proche » n'est cherchée. Dans une table, une couleur partagée par des intervalles contigus (SO₂ OMPS, six couleurs)
donne leur réunion ; partagée par des valeurs non contiguës, elle n'est pas lue.

Ce que la lecture ne dit pas : un pixel transparent est soit une absence de donnée, soit une valeur que la table ne
colore pas (NDVI sous 0,0001 : eau, neige, nuages) ; les deux sont indiscernables, et la réponse le dit. La valeur est
celle du pixel au niveau natif de la couche (sa taille au sol est donnée), pas une moyenne de la vue. Aucune valeur lue
n'entre dans un calcul du système : elle est affichée.
"""

import io
import logging
import math
import re
import threading
import time
import xml.etree.ElementTree as ET
from typing import Callable, Optional

logger = logging.getLogger(__name__)

COLORMAP_URL = 'https://gibs.earthdata.nasa.gov/colormaps/v1.3/{name}.xml'
TABLE_TTL_S = 24 * 3600
TILE_TTL_S = 600
TILE_CACHE_MAX = 64
TIMEOUT = (5, 15)
TILE_PX = 256
EARTH_CIRCUMFERENCE_M = 40075016.686

_NUM = r'([+-]?(?:INF|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))'
_INTERVAL = re.compile(r'^\s*([\[(])\s*' + _NUM + r'\s*(?:,\s*' + _NUM + r'\s*)?([\])])\s*$')


def parse_interval(text: Optional[str]) -> Optional[dict]:
    """`[a,b)`, `(a,b]`, `[a]`, avec `-INF` / `+INF` → {'min', 'max', 'min_closed', 'max_closed'} (None : sans borne) ;
    None si le texte ne se lit pas."""
    m = _INTERVAL.match(text or '')
    if not m:
        return None
    left, lo, hi, right = m.groups()
    if hi is None:                                   # une seule valeur : [a]
        hi = lo
    num = lambda v: None if v.upper().lstrip('+-') == 'INF' else float(v)   # noqa: E731
    return {'min': num(lo), 'max': num(hi), 'min_closed': left == '[', 'max_closed': right == ']'}


def _contiguous(intervals: list) -> Optional[dict]:
    """Réunion d'intervalles qui se touchent (triés), ou None s'ils laissent un trou."""
    ordered = sorted(intervals, key=lambda i: (float('-inf') if i['min'] is None else i['min']))
    out = dict(ordered[0])
    for nxt in ordered[1:]:
        if out['max'] is None or nxt['min'] is None or nxt['min'] != out['max']:
            return None
        out['max'], out['max_closed'] = nxt['max'], nxt['max_closed']
    return out


def parse_colormap(xml_text) -> dict:
    """Table officielle (octets, ou texte) → {'colors': {(r, g, b): lecture}, 'transparent': [...]}.

    Lecture : {'kind': 'interval', 'quantity', 'units', 'min', 'max', 'min_closed', 'max_closed', 'label' (texte de la
    légende officielle, s'il y en a)} ou {'kind': 'class', 'quantity', 'label'} ; une couleur ambiguë (valeurs non
    contiguës) n'est pas retenue. `transparent` : ce que peut être un pixel transparent (pas de donnée, ou valeurs que
    la table ne colore pas). Lève ValueError si la table ne se lit pas.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ValueError(f'table de couleurs illisible ({e.__class__.__name__})')
    found, transparent = {}, []
    for cm in root.iter('ColorMap'):
        quantity, units = cm.get('title'), cm.get('units')
        legend = cm.find('Legend')
        labels = {le.get('id'): le.get('tooltip') for le in (legend.iter('LegendEntry') if legend is not None else [])}
        for e in cm.iter('ColorMapEntry'):
            label = labels.get(e.get('ref'))
            interval = parse_interval(e.get('value'))
            if e.get('transparent') == 'true':
                if e.get('nodata') == 'true':
                    transparent.append({'kind': 'nodata', 'label': label or 'pas de donnée'})
                else:
                    transparent.append({'kind': 'value', 'quantity': quantity, 'units': units, 'label': label,
                                        'interval': interval})
                continue
            try:
                rgb = tuple(int(v) for v in e.get('rgb').split(','))
            except (AttributeError, ValueError):
                continue
            if interval is not None:
                reading = {'kind': 'interval', 'quantity': quantity, 'units': units, **interval, 'label': label}
            elif label:
                reading = {'kind': 'class', 'quantity': quantity, 'label': label}
            else:
                continue
            found.setdefault(rgb, []).append(reading)
    if not found:
        raise ValueError('table de couleurs sans couleur lisible')
    colors = {}
    for rgb, readings in found.items():
        if len(readings) == 1:
            colors[rgb] = readings[0]
            continue
        same = {(r['kind'], r['quantity'], r.get('units')) for r in readings}
        if len(same) == 1 and readings[0]['kind'] == 'interval':
            merged = _contiguous(readings)
            if merged is not None:
                colors[rgb] = {**merged, 'label': None, 'merged': len(readings)}
        # sinon : couleur ambiguë, non lue
    return {'colors': colors, 'transparent': transparent}


def tile_pixel(lat: float, lon: float, z: int) -> tuple:
    """Tuile (x, y) et pixel (px, py) de 256 px au niveau z (Web Mercator) contenant le point."""
    lat = max(-85.05112878, min(85.05112878, lat))
    n = 2 ** z
    fx = (lon + 180.0) / 360.0 * n
    fy = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    x, y = min(int(fx), n - 1), min(int(fy), n - 1)
    return x, y, min(int((fx - x) * TILE_PX), TILE_PX - 1), min(int((fy - y) * TILE_PX), TILE_PX - 1)


def pixel_size_m(lat: float, z: int) -> float:
    """Côté au sol d'un pixel de 256 px au niveau z, à la latitude donnée."""
    return EARTH_CIRCUMFERENCE_M * math.cos(math.radians(lat)) / (TILE_PX * 2 ** z)


class GIBSColormapReader:
    """Valeur d'une couche GIBS en un point : couleur du pixel au niveau natif, lue dans la table officielle."""

    def __init__(self, gibs_service, session=None, clock: Callable[[], float] = time.time):
        self._gibs, self._session, self._clock = gibs_service, session, clock
        self._tables, self._tiles = {}, {}
        self._lock = threading.Lock()

    def _http(self):
        if self._session is not None:
            return self._session
        import requests
        return requests

    def table(self, name: str) -> dict:
        """Table officielle, lue au plus une fois par jour ; seule une lecture réussie est gardée."""
        now = self._clock()
        with self._lock:
            hit = self._tables.get(name)
            if hit and now - hit[0] < TABLE_TTL_S:
                return hit[1]
        url = COLORMAP_URL.format(name=name)
        try:
            resp = self._http().get(url, timeout=TIMEOUT)
        except Exception as e:
            raise RuntimeError(f'table de couleurs de GIBS injoignable ({e.__class__.__name__})')
        if resp.status_code != 200:
            raise RuntimeError(f'table de couleurs refusée par GIBS ({resp.status_code})')
        try:
            parsed = parse_colormap(resp.content)        # octets : le XML dit son encodage (UTF-8), pas l'en-tête HTTP
        except ValueError as e:
            raise RuntimeError(str(e))
        entry = {**parsed, 'name': name, 'url': url,
                 'read_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))}
        with self._lock:
            self._tables[name] = (now, entry)
        return entry

    def _tile(self, url: str) -> bytes:
        now = self._clock()
        with self._lock:
            hit = self._tiles.get(url)
            if hit and now - hit[0] < TILE_TTL_S:
                return hit[1]
        try:
            resp = self._http().get(url, timeout=TIMEOUT)
        except Exception as e:
            raise RuntimeError(f'tuile GIBS injoignable ({e.__class__.__name__})')
        if resp.status_code != 200 or not (resp.headers or {}).get('Content-Type', 'image/png').startswith('image/'):
            raise RuntimeError(f'tuile refusée par GIBS ({resp.status_code})')
        with self._lock:
            if len(self._tiles) >= TILE_CACHE_MAX:
                self._tiles.clear()
            self._tiles[url] = (now, resp.content)
        return resp.content

    def read(self, layer_id: str, layer: dict, lat: float, lon: float, date: Optional[str] = None) -> dict:
        """
        Returns:
            {'success': True, 'state': 'value' | 'transparent', 'reading' (state 'value'), 'transparent' (ce que peut
            être un pixel transparent), 'date' (image servie), 'served_check', 'zoom', 'pixel_m', 'colormap': {name,
            url, read_at}, 'layer', 'product'} ;
            ou {'success': False, 'error_code', 'reason'} : couche sans table exacte, image absente, source en échec,
            couleur absente de la table. Aucune valeur n'est mise à la place d'une lecture impossible.
        """
        name = layer.get('gibs_colormap')
        if not name:
            return {'success': False, 'error_code': 'not_readable', 'reason': (
                "pas de table de couleurs exacte pour ce produit : l'image se regarde, elle ne se lit pas")}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return {'success': False, 'error_code': 'invalid_point',
                    'reason': 'point invalide (lat −90 à 90, lon −180 à 180)'}
        served = self._gibs.get_wmts_url_for_layer(layer, date)
        if served.get('error'):
            return {'success': False, 'error_code': served['error'], 'reason': served.get('message')}
        try:
            table = self.table(name)
        except RuntimeError as e:
            return {'success': False, 'error_code': 'source_unavailable', 'reason': str(e)}
        z = layer.get('gibs_max_zoom')
        x, y, px, py = tile_pixel(lat, lon, z)
        url = served['url_template'].replace('{z}', str(z)).replace('{x}', str(x)).replace('{y}', str(y))
        try:
            body = self._tile(url)
        except RuntimeError as e:
            return {'success': False, 'error_code': 'source_unavailable', 'reason': str(e)}
        try:
            from PIL import Image
            rgba = Image.open(io.BytesIO(body)).convert('RGBA').getpixel((px, py))
        except Exception as e:
            return {'success': False, 'error_code': 'source_unavailable',
                    'reason': f'tuile GIBS illisible ({e.__class__.__name__})'}
        out = {'success': True, 'layer': layer_id, 'product': layer.get('gibs_product'), 'date': served.get('date'),
               'served_check': served.get('served_check'), 'unverified_reason': served.get('unverified_reason'),
               'vintage_label': served.get('vintage_label'), 'zoom': z, 'pixel_m': round(pixel_size_m(lat, z)),
               'colormap': {k: table[k] for k in ('name', 'url', 'read_at')}}
        if rgba[3] == 0:
            return {**out, 'state': 'transparent', 'transparent': table['transparent']}
        if rgba[3] != 255:
            return {'success': False, 'error_code': 'unknown_color',
                    'reason': 'pixel semi-transparent : couleur absente de la table, aucune valeur lue'}
        reading = table['colors'].get(tuple(rgba[:3]))
        if reading is None:
            return {'success': False, 'error_code': 'unknown_color',
                    'reason': f'couleur {tuple(rgba[:3])} absente de la table officielle {name} : aucune valeur lue'}
        return {**out, 'state': 'value', 'reading': reading}
