"""
Contrôle des masques d'eau du moteur des ports contre ESA WorldCover 2021 (protocole `protocols/port_water_masks.md`,
partie A ; règle fixée le 10/12/2026 avant tout calcul).

Pour un port : le bassin et l'eau permanente du moteur (cache), WorldCover lu au centre de chaque pixel de la grille
du masque (tuiles du Planetary Computer au zoom 14, plus proche voisin), les zones du moteur recalculées par
`port_engine.berth_zones`, puis quatre parts (T_b, T_p, T_r, E_m) et le verdict de la règle. Aucune occupation n'est
lue, aucune requête n'est faite à Copernicus.
"""

import math
from typing import Callable, Dict, Optional

import numpy as np

from . import port_engine as engine

WC_ZOOM = 14
TILE_PX = 256
WC_API = 'https://planetarycomputer.microsoft.com/api/data/v1'
WC_SEARCH = {'collections': ['esa-worldcover'], 'filter-lang': 'cql2-json',
             'filter': {'op': '=', 'args': [{'property': 'esa_worldcover:product_version'}, '2.0.0']}}
WC_QUERY = 'collection=esa-worldcover&assets=map&colormap_name=esa-worldcover'

# Légende officielle (services/worldcover_service.LEGEND) : couleur → classe
WC_COLOURS = {
    (0, 100, 0): 10, (255, 187, 34): 20, (255, 255, 76): 30, (240, 150, 255): 40, (250, 0, 0): 50,
    (180, 180, 180): 60, (240, 240, 240): 70, (0, 100, 200): 80, (0, 150, 160): 90, (0, 207, 117): 95,
    (250, 230, 160): 100,
}
WC_WATER = {80}
WC_LAND = {10, 20, 30, 40, 50, 60, 70, 100}
TRANSPARENT = -1          # mer hors des données de la carte : eau
UNKNOWN = -2              # couleur hors légende ou tuile absente : ambiguë

# Règle A (protocole, fixée le 10/12/2026)
MAX_T_BERTH = 0.25
MAX_T_BASIN = 0.10
MAX_T_OPEN = 0.05
MAX_E_MISSED = 0.15
CLEAN_MIN_PART = 0.005    # calcul exploratoire : taches d'eau de moins de 0,5 % de l'emprise retirées


def worldcover_template(session) -> str:
    """Adresse des tuiles WorldCover 2021 (enregistrement d'une mosaïque au Planetary Computer, sans clé)."""
    r = session.post(f'{WC_API}/mosaic/register', json=WC_SEARCH, timeout=30)
    r.raise_for_status()
    sid = (r.json() or {}).get('searchid')
    if not sid:
        raise IOError('WorldCover : pas d\'identifiant de mosaïque')
    return f'{WC_API}/mosaic/{sid}/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}.png?{WC_QUERY}'


def grid_lonlat(bbox, shape):
    """Longitudes et latitudes des centres des pixels de la grille d'un masque du moteur (ligne 0 au nord)."""
    w, s, e, n = bbox
    h, wd = shape
    lon = w + (np.arange(wd) + 0.5) / wd * (e - w)
    lat = n - (np.arange(h) + 0.5) / h * (n - s)
    return np.meshgrid(lon, lat)


def classes_from_rgba(rgba: np.ndarray) -> np.ndarray:
    """Classe WorldCover de chaque pixel RGBA : valeur de la légende, TRANSPARENT ou UNKNOWN."""
    rgba = np.asarray(rgba)
    out = np.full(rgba.shape[:-1], UNKNOWN, dtype=np.int16)
    code = (rgba[..., 0].astype(np.int64) << 16) | (rgba[..., 1].astype(np.int64) << 8) | rgba[..., 2]
    for (r, g, b), cls in WC_COLOURS.items():
        out[code == ((r << 16) | (g << 8) | b)] = cls
    out[rgba[..., 3] == 0] = TRANSPARENT
    return out


def sample_worldcover(get_tile: Callable, template: str, bbox, shape, z: int = WC_ZOOM) -> np.ndarray:
    """Classes WorldCover au centre de chaque pixel de la grille du masque (plus proche voisin sur les tuiles du zoom
    `z`). `get_tile(url)` rend un tableau RGBA ou None (tuile absente : pixels UNKNOWN)."""
    lon, lat = grid_lonlat(bbox, shape)
    n = TILE_PX * 2 ** z
    px = (lon + 180) / 360 * n
    py = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n
    tx, ty = (px // TILE_PX).astype(int), (py // TILE_PX).astype(int)
    out = np.full(lon.shape, UNKNOWN, dtype=np.int16)
    for x, y in set(zip(tx.ravel().tolist(), ty.ravel().tolist())):
        tile = get_tile(template.format(z=z, x=x, y=y))
        if tile is None:
            continue
        cls = classes_from_rgba(tile)
        sel = (tx == x) & (ty == y)
        col = np.clip((px[sel] - x * TILE_PX).astype(int), 0, TILE_PX - 1)
        row = np.clip((py[sel] - y * TILE_PX).astype(int), 0, TILE_PX - 1)
        out[sel] = cls[row, col]
    return out


def fetch_worldcover_classes(bbox, shape, session=None) -> np.ndarray:
    """Classes WorldCover sur la grille d'un masque du moteur (tuiles lues une fois chacune). Une tuile hors de
    l'emprise de WorldCover (HTTP 404 « No assets found », réponse du Planetary Computer en pleine mer, essayée le
    10/12/2026) laisse ses pixels inconnus, donc ambigus (règle A). Toute autre réponse en échec, ou aucune tuile lue,
    lève l'exception : le contrôle n'est alors pas fait, jamais réputé réussi."""
    import io
    import requests
    from PIL import Image
    session = session or requests.Session()
    template = worldcover_template(session)
    cache = {}

    def get_tile(url):
        if url not in cache:
            r = session.get(url, timeout=60)
            if r.status_code == 404:
                cache[url] = None
            elif r.status_code != 200:
                raise IOError(f'WorldCover : HTTP {r.status_code}')
            else:
                cache[url] = np.array(Image.open(io.BytesIO(r.content)).convert('RGBA'))
        return cache[url]
    out = sample_worldcover(get_tile, template, bbox, shape)
    if all(v is None for v in cache.values()):
        raise IOError('WorldCover : aucune tuile sur l\'emprise')
    return out


def _share(part: np.ndarray, of: np.ndarray) -> Optional[float]:
    n = int(of.sum())
    return round(float((part & of).sum()) / n, 3) if n else None


def mask_metrics(basin, permanent, wc_classes) -> Dict:
    """Parts de la règle A pour un bassin et son eau permanente, contre les classes WorldCover de la même grille."""
    basin = np.asarray(basin, dtype=bool)
    permanent = np.asarray(permanent, dtype=bool)
    wc = np.asarray(wc_classes)
    water = np.isin(wc, list(WC_WATER)) | (wc == TRANSPARENT)
    land = np.isin(wc, list(WC_LAND))
    known = water | land
    z = engine.berth_zones(basin, permanent)
    return {
        'T_b': _share(land, basin & known), 'T_p': _share(land, z['berth'] & known),
        'T_r': _share(land, z['open'] & known), 'E_m': _share(~basin, water),
        'pixels': {'basin': int(basin.sum()), 'berth': int(z['berth'].sum()), 'open': int(z['open'].sum()),
                   'wc_water': int(water.sum()), 'wc_land': int(land.sum()), 'ambiguous': int((~known).sum())},
    }


def verdict(m: Dict) -> Dict:
    """Règle A : validé si T_p ≤ 25 %, T_b ≤ 10 %, T_r ≤ 5 % et E_m ≤ 15 % ; une part non calculable ne valide
    pas (la raison est dite)."""
    limits = (('T_p', MAX_T_BERTH), ('T_b', MAX_T_BASIN), ('T_r', MAX_T_OPEN), ('E_m', MAX_E_MISSED))
    missing = [k for k, _ in limits if m.get(k) is None]
    if missing:
        return {'validated': False, 'reason': 'non calculable : ' + ', '.join(missing)}
    failed = [f"{k} {m[k]:.0%} > {lim:.0%}" for k, lim in limits if m[k] > lim]
    return {'validated': not failed, 'reason': '; '.join(failed) or None}


def remove_small_water(basin, min_part: float = CLEAN_MIN_PART) -> np.ndarray:
    """Calcul exploratoire (construction B) : taches d'eau de moins de `min_part` de l'emprise retirées ; la terre
    enclavée n'est jamais comblée (jetées, ducs-d'albe)."""
    from scipy.ndimage import label
    basin = np.asarray(basin, dtype=bool)
    lab, n = label(basin)
    if n == 0:
        return basin
    sizes = np.bincount(lab.ravel())
    keep = sizes >= max(1, int(min_part * basin.size))
    keep[0] = False
    return keep[lab]


def check_port(port: Dict, cached: Optional[Dict], wc_classes_for) -> Dict:
    """Contrôle d'un port : `cached` = valeur du cache `port:watermask:<code>` ; `wc_classes_for(shape)` rend les
    classes WorldCover sur la grille du masque. Le masque `legacy` (eau ≥ 25 % des vues), nettoyé, est mesuré à part,
    pour information (il ne décide rien)."""
    out = {'port': port['code']}
    masks = engine._cached_masks(cached, engine._bbox_key(port['bbox']))
    if masks is None:
        return {**out, 'error': 'engine_water_mask_missing'}
    out['built_at'] = (cached or {}).get('built_at')
    wc = wc_classes_for(masks['basin'].shape)
    m = mask_metrics(masks['basin'], masks['permanent'], wc)
    out.update(current=m, verdict=verdict(m))
    legacy = remove_small_water(masks['legacy'])
    out['exploratory_legacy_25_cleaned'] = mask_metrics(legacy, masks['permanent'] & legacy, wc)
    return out
