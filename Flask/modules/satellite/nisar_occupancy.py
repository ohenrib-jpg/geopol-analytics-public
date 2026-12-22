"""
Occupation des postes à quai mesurée sur un passage du radar NISAR (bande L), selon le protocole
`protocols/nisar_ports.md` (P2 à P5 ; choix C1 à C8 validés par l'auteur le 09/12/2026 ; étalonnage prospectif, Q23).

Ce qui est mesuré, pour un port et un produit GCOV validé :
1. lecture partielle du produit sur l'emprise du port, marge de 200 m (lecteur de `nisar_p0`, jeton Earthdata) ;
2. pixels valides seulement (conventions relevées en P0) : sous-fauchée valide, aucune anomalie, HH et HV entièrement
   focalisés, valeurs finies et positives ;
3. masques d'eau du moteur Sentinel-1 (bassin, eau permanente), lus dans son cache et reprojetés sur la grille NISAR au
   plus proche voisin ; postes réels recalculés à l'espacement de NISAR (20 à 80 m du bord, C5) ;
4. filtre du chatoiement selon la médiane du nombre de vues sur les postes (C2) ;
5. référence de l'eau : médiane de HH, en dB, sur l'eau permanente ;
6. pour chaque seuil de la grille (3 à 12 dB, P6) : composantes d'au moins 800 m² (C4), puis occupation des postes
   réels par la fonction du moteur.

Ce qui est publié (P5) : l'occupation à chaque seuil, la référence, le filtre, la part observable, le passage et sa
trace. Tant que le seuil n'est pas fixé par l'étalonnage (`CALIBRATED_THRESHOLD_DB`), `occupancy` est absente, avec la
raison `awaiting_calibration` : aucune valeur n'est choisie à la place. La série n'entre dans aucun indice (P5, P8).

Une mesure impossible est absente, avec sa raison, jamais 0 : masque du moteur absent, produit illisible, jeton refusé,
emprise hors de la trace, vue insuffisante, référence de l'eau insuffisante.
"""

import logging
import time
from typing import Dict, Optional

import numpy as np

from . import port_engine as engine
from . import utm

logger = logging.getLogger(__name__)

THRESHOLDS_DB = tuple(3.0 + 0.5 * i for i in range(19))     # P6 : 3 à 12 dB par pas de 0,5 dB
CALIBRATED_THRESHOLD_DB: Optional[float] = None              # fixé par l'étalonnage (P6), jamais avant
BERTH_MIN_M, BERTH_MAX_M = 20.0, 80.0                        # C5 : bande des postes, le premier pas écarté
SHIP_MIN_AREA_M2 = 800.0                                     # C4 : 2 pixels à 20 m, 8 à 10 m
LOOKS_NO_FILTER = 4.0                                        # C2 : médiane des vues sur les postes réels valides
MIN_REFERENCE_PX = 50                                        # pixels d'eau permanente pour une référence
WINDOW_MARGIN_M = 200.0                                      # P4, étape 1
MAX_MERIDIAN_OFFSET_DEG = 9.0                                # au-delà, la projection de la trace ne vaut plus rien
VALID_HH, VALID_HV = 256, 512                                # bits de validité d'`inputDataExceptionMask` (P0)
EXCEPTION_FILL, MASK_FILL = 65535, 255
GROUP = '/science/LSAR/GCOV/grids/frequencyA'
METHOD = 'nisar_postes_reels_v1'


# ── Masques du moteur sur la grille NISAR ───────────────────────────────────────────────────────────────────────────

def mask_indices(bbox, shape, lon, lat):
    """Indices (ligne, colonne) de la grille des masques du moteur (EPSG:4326, `shape` sur `bbox`, ligne 0 au nord)
    pour des longitudes et latitudes ; -1 hors de la grille."""
    w, s, e, n = bbox
    h, wd = shape
    col = np.floor((np.asarray(lon) - w) / (e - w) * wd).astype(int)
    row = np.floor((n - np.asarray(lat)) / (n - s) * h).astype(int)
    out = (col < 0) | (col >= wd) | (row < 0) | (row >= h)
    return np.where(out, -1, row), np.where(out, -1, col)


def reproject_nearest(mask, bbox, xs, ys, zone, south):
    """Masque du moteur (longitude, latitude) → grille NISAR (`xs` colonnes, `ys` lignes, mètres UTM), au plus proche
    voisin : chaque pixel NISAR prend la valeur du pixel du masque qui contient son centre ; hors du masque, False."""
    gx, gy = np.meshgrid(np.asarray(xs, dtype=float), np.asarray(ys, dtype=float))
    lon, lat = utm.from_utm(gx, gy, zone, south)
    r, c = mask_indices(bbox, mask.shape, lon, lat)
    inside = r >= 0
    out = np.zeros(gx.shape, dtype=bool)
    out[inside] = np.asarray(mask, dtype=bool)[r[inside], c[inside]]
    return out


def nisar_zones(basin, permanent, spacing_m):
    """Postes réels, eau analysée, eau du large et eau permanente à l'espacement de NISAR : la définition du moteur
    (`port_engine.berth_zones`), distances en mètres (C5)."""
    from scipy.ndimage import distance_transform_edt
    dist = distance_transform_edt(basin) * spacing_m
    water = basin & (dist > BERTH_MIN_M)
    return {
        'berth': water & (dist <= BERTH_MAX_M) & ~permanent,
        'open': water & (dist > BERTH_MAX_M),
        'water': water,
        'permanent': water & permanent,
    }


# ── Pixels valides, filtre, détection ───────────────────────────────────────────────────────────────────────────────

def valid_pixels(mask, exceptions, hh, hv, n_subswaths):
    """Conventions relevées en P0 (09/12/2026) : `mask` entre 1 et `numberOfSubSwaths` ; `inputDataExceptionMask`
    sans code d'anomalie (bits inférieurs à 256), bits HH et HV allumés, hors remplissage ; HH et HV finis et
    positifs."""
    mask = np.asarray(mask)
    exc = np.asarray(exceptions).astype(np.int64)
    ok = (mask >= 1) & (mask <= int(n_subswaths)) & (mask != MASK_FILL)
    ok &= (exc != EXCEPTION_FILL) & ((exc & 0xFF) == 0) & ((exc & VALID_HH) != 0) & ((exc & VALID_HV) != 0)
    with np.errstate(invalid='ignore'):
        ok &= np.isfinite(hh) & np.isfinite(hv) & (hh > 0) & (hv > 0)
    return ok


def _components(ships, min_px):
    """Composantes d'au moins `min_px` pixels : (masque, nombre)."""
    from scipy.ndimage import label
    labels, n = label(ships)
    if n == 0:
        return ships, 0
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_px
    keep[0] = False
    return keep[labels], int(keep.sum())


def measure_arrays(hh, hv, mask, exceptions, looks, n_subswaths, zones, spacing_m) -> Dict:
    """Cœur de P4 sur des tableaux déjà lus et des zones sur la grille NISAR (sans réseau, testable)."""
    valid = valid_pixels(mask, exceptions, hh, hv, n_subswaths)
    berth_valid = zones['berth'] & valid
    out = {'spacing_m': float(spacing_m), 'berth_px': int(zones['berth'].sum()),
           'valid_berth_share': round(float(berth_valid.sum()) / max(int(zones['berth'].sum()), 1), 3)}
    observed = float((zones['water'] & valid).sum()) / max(int(zones['water'].sum()), 1)
    out['observed_pct'] = round(observed * 100, 1)
    looks_berth = np.asarray(looks, dtype=float)[berth_valid]
    looks_berth = looks_berth[np.isfinite(looks_berth)]
    if looks_berth.size == 0 or observed < engine.MIN_VALID_FRACTION:      # règle du moteur, avant tout seuil
        return {**out, 'occupancy': None, 'error': 'insufficient_view'}
    out['looks_median'] = round(float(np.median(looks_berth)), 2)
    with np.errstate(divide='ignore', invalid='ignore'):
        db = 10 * np.log10(np.asarray(hh, dtype=float))
    ref_px = db[zones['permanent'] & valid]
    if ref_px.size < MIN_REFERENCE_PX:
        return {**out, 'occupancy': None, 'error': 'insufficient_reference', 'reference_px': int(ref_px.size)}
    reference = float(np.median(ref_px))
    out['reference_px'] = int(ref_px.size)
    if out['looks_median'] > LOOKS_NO_FILTER:
        filtered, out['speckle_filter'] = db, 'none'
    else:
        filled = np.where(valid, db, reference)             # le filtre ne lit aucune valeur hors des pixels valides
        filtered, out['speckle_filter'] = engine.lee_filter(filled), 'lee'
    out['water_reference_db'] = round(reference, 2)
    min_px = max(1, int(round(SHIP_MIN_AREA_M2 / spacing_m ** 2)))
    out['ship_min_px'] = min_px
    zone = zones['water'] & valid
    by_threshold = {}
    for t in THRESHOLDS_DB:
        ships, count = _components((filtered >= reference + t) & zone, min_px)      # P4 : « au moins » T dB
        metrics = engine.occupancy_metrics(ships, valid, zones)
        by_threshold[f'{t:.1f}'] = {'occupancy': metrics.get('occupancy'), 'ship_count': count,
                                    'anchorage_ships': metrics.get('anchorage_ships'),
                                    'observed_pct': metrics.get('observed_pct'), 'error': metrics.get('error')}
    out['by_threshold'] = by_threshold
    if CALIBRATED_THRESHOLD_DB is None:
        return {**out, 'occupancy': None, 'threshold_db': None, 'error': 'awaiting_calibration'}
    chosen = by_threshold[f'{CALIBRATED_THRESHOLD_DB:.1f}']
    return {**out, 'occupancy': chosen['occupancy'], 'threshold_db': CALIBRATED_THRESHOLD_DB,
            'ship_count': chosen['ship_count'], 'error': chosen['error']}


# ── Lecture d'un produit ────────────────────────────────────────────────────────────────────────────────────────────

def engine_masks(port: Dict, cache_get) -> Optional[Dict[str, np.ndarray]]:
    """Bassin et eau permanente du moteur Sentinel-1, lus dans son cache (aucune requête à Copernicus), s'ils ont passé
    le contrôle contre WorldCover (`port_engine.check_water_mask`, Q24) ; sinon None."""
    data = cache_get(f"port:watermask:{port['code']}")
    masks = engine._cached_masks(data, engine._bbox_key(port['bbox']))
    check = cache_get(f"port:watermask_check:{port['code']}")
    if masks is None or not (isinstance(check, dict) and check.get('validated')
                             and check.get('mask_built_at') == (data or {}).get('built_at')):
        return None
    return {'basin': masks['basin'], 'permanent': masks['permanent']}


def _pass_header(product: Dict, port: Dict) -> Dict:
    return {'port': port['code'], 'product': product.get('sceneName'), 'collection': product.get('collectionName'),
            'acquired_at': product.get('startTime'), 'method': METHOD,
            'track': f"{product.get('flightDirection')} {product.get('pathNumber')}/{product.get('frameNumber')}",
            'class': 'mesurée, méthode en validation'}


def _description(ds) -> Optional[str]:
    v = ds.attrs.get('description')
    if v is None:
        return None
    v = v.decode('utf-8', 'replace') if isinstance(v, bytes) else str(v)
    return v[:200]


def read_pass(product: Dict, port: Dict, masks: Dict, token: str, session) -> Dict:
    """Lecture d'un passage pour un port : en-tête, projection, fenêtre, couches sur la fenêtre et masques du moteur
    reprojetés (`arrays`), ou `error` avec sa raison. Aucune adresse signée ni aucun jeton dans le résultat."""
    import h5py
    from .nisar_p0 import RangeFile, index_window
    out = _pass_header(product, port)
    if product.get('collectionName') != 'NISAR_L2_GCOV_V1':
        return {**out, 'error': 'not_validated_product'}                               # C8
    if not token:
        return {**out, 'error': 'earthdata_token_missing'}
    if not masks:
        return {**out, 'error': 'engine_water_mask_missing'}
    t0 = time.time()
    try:
        f = RangeFile(product['url'], token, session)
        with h5py.File(f, 'r') as h5:
            g = h5[GROUP]
            epsg = int(g['projection'][()])
            zone = utm.utm_zone_of(epsg)
            if zone is None:
                return {**out, 'error': f'projection_not_utm:{epsg}'}
            w, s, e, n = port['bbox']
            if abs((w + e) / 2 - (6 * zone[0] - 183)) > MAX_MERIDIAN_OFFSET_DEG:
                return {**out, 'error': 'port_outside_track', 'epsg': epsg}
            xc, yc = g['xCoordinates'][()], g['yCoordinates'][()]
            spacing = float(abs(xc[1] - xc[0]))
            xs, ys = utm.to_utm(np.array([w, w, e, e]), np.array([s, n, s, n]), *zone)
            cols = index_window(xc, xs.min() - WINDOW_MARGIN_M, xs.max() + WINDOW_MARGIN_M)
            rows = index_window(yc, ys.min() - WINDOW_MARGIN_M, ys.max() + WINDOW_MARGIN_M)
            if cols is None or rows is None:
                return {**out, 'error': 'port_outside_track', 'epsg': epsg}
            (r0, r1), (c0, c1) = rows, cols
            arrays = {name: g[name][r0:r1, c0:c1] for name in
                      ('HHHH', 'HVHV', 'mask', 'inputDataExceptionMask', 'numberOfLooks')}
            arrays['n_subswaths'] = int(g['numberOfSubSwaths'][()])
            arrays['basin'] = reproject_nearest(masks['basin'], port['bbox'], xc[c0:c1], yc[r0:r1], *zone)
            arrays['permanent'] = reproject_nearest(masks['permanent'], port['bbox'], xc[c0:c1], yc[r0:r1], *zone)
            arrays['inside'] = reproject_nearest(np.ones(masks['basin'].shape, bool), port['bbox'], xc[c0:c1],
                                                 yc[r0:r1], *zone)
            arrays['x'], arrays['y'], arrays['zone'] = xc[c0:c1], yc[r0:r1], zone
            out['coordinates'] = {'x': _description(g['xCoordinates']), 'y': _description(g['yCoordinates'])}
        out.update(epsg=epsg, spacing_m=spacing, window={'rows': [r0, r1], 'cols': [c0, c1]},
                   bytes_read=f.bytes_read, requests=f.requests, arrays=arrays)
    except IOError as e:                     # lecture refusée (jeton expiré : HTTP 401), réponse incomplète
        out['error'] = f'read_failed: {str(e)[:120]}'
    except Exception as e:                   # fichier illisible ou forme inattendue
        out['error'] = f'{e.__class__.__name__}: {str(e)[:120]}'
    out['seconds'] = round(time.time() - t0, 1)
    return out


def measure_pass(product: Dict, port: Dict, masks: Dict, token: str, session) -> Dict:
    """Mesure d'un passage pour un port. `product` : propriétés du catalogue d'ASF (produit GCOV validé) ; `masks` :
    bassin et eau permanente du moteur (`engine_masks`). Aucune adresse signée ni aucun jeton dans le résultat."""
    read = read_pass(product, port, masks, token, session)
    a = read.pop('arrays', None)
    if read.get('error'):
        return {**read, 'occupancy': None}
    zones = nisar_zones(a['basin'], a['permanent'], read['spacing_m'])
    return {**read, **measure_arrays(a['HHHH'], a['HVHV'], a['mask'], a['inputDataExceptionMask'],
                                     a['numberOfLooks'], a['n_subswaths'], zones, read['spacing_m'])}


# ── Essai technique sur un vrai fichier (S31) ───────────────────────────────────────────────────────────────────────

TECHNICAL_FIELDS = ('berth_px', 'valid_berth_share', 'observed_pct', 'looks_median', 'speckle_filter',
                    'water_reference_db', 'reference_px', 'ship_min_px', 'error')


REGISTRATION_MAX_SHIFT_PX = 10         # ±200 m à 20 m, ±100 m à 10 m
REGISTRATION_BAND_PX = 2               # largeur des bandes de part et d'autre de la côte
REGISTRATION_MIN_BAND_PX = 200
REGISTRATION_MIN_PART = 0.005          # étendue d'eau (ou de terre enclavée) gardée : 0,5 % de la fenêtre au moins


def main_water(basin, inside=None, min_px: Optional[int] = None):
    """Grandes étendues d'eau du bassin, pour le contrôle du recalage seulement (la mesure garde le bassin du
    moteur) : les taches d'eau plus petites que `min_px` sont retirées, les taches de terre enclavées plus petites
    comblées. Le bassin du moteur compte comme eau tout pixel vu en eau dans 5 % des vues claires : en ville, des ombres
    ou des toits sombres y laissent de petites taches dont les bords ne sont pas une côte."""
    from scipy.ndimage import label
    basin = np.asarray(basin, dtype=bool)
    inside = np.ones_like(basin) if inside is None else np.asarray(inside, dtype=bool)
    min_px = max(50, int(REGISTRATION_MIN_PART * inside.sum())) if min_px is None else min_px
    lab, n = label(basin)
    sizes = np.bincount(lab.ravel())
    keep = sizes >= min_px
    keep[0] = False
    water = keep[lab]
    lab_land, _ = label(~water & inside)
    land_sizes = np.bincount(lab_land.ravel())
    small_land = land_sizes < min_px
    small_land[0] = False
    water |= small_land[lab_land]
    return water, {'components': int(n), 'kept': int(keep.sum()), 'removed_px': int((basin & ~water).sum()),
                   'filled_px': int((water & ~basin).sum()), 'min_px': int(min_px)}


def _shifted(mask, dy, dx):
    """`mask` déplacé de `dy` lignes vers le sud et `dx` colonnes vers l'est, False sur ce qui entre."""
    h, w = mask.shape
    out = np.zeros_like(mask)
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = \
        mask[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return out


def water_contrast_by_shift(hh, valid, basin, inside=None, max_shift: int = REGISTRATION_MAX_SHIFT_PX,
                            band: int = REGISTRATION_BAND_PX, min_band_px: int = REGISTRATION_MIN_BAND_PX) -> Dict:
    """Contrôle du recalage des masques du moteur sur l'image NISAR, le long de la côte seulement : pour chaque
    déplacement du masque (`dy` lignes vers le sud, `dx` colonnes vers l'est), écart entre la moyenne de HH (dB) sur la
    bande de terre qui borde le bassin et sur la bande d'eau qui borde la terre (pixels valides). La terre est claire,
    l'eau sombre : un masque bien posé donne le plus grand écart sans déplacement. Le bord de l'emprise du masque
    (`inside`) n'est pas une côte et n'entre dans aucune bande. Une moyenne sur tout le bassin ne convient pas : une eau
    plus claire près des quais et plus sombre au large fait préférer un masque poussé vers le large (premier passage sur
    le serveur, 09/12/2026). Les bandes suivent les grandes étendues d'eau seulement (`main_water`) : les petites
    taches du bassin du moteur noyaient la côte (troisième passage, même jour)."""
    from scipy.ndimage import binary_dilation, binary_erosion
    with np.errstate(divide='ignore', invalid='ignore'):
        db = 10 * np.log10(np.asarray(hh, dtype=float))
    inside = np.ones(np.shape(basin), bool) if inside is None else np.asarray(inside, dtype=bool)
    basin, cleaning = main_water(basin, inside)
    land = binary_dilation(basin, iterations=band) & ~basin & inside
    water = basin & ~binary_erosion(basin | ~inside, iterations=band, border_value=1)
    scores = {}
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            lb, wb = _shifted(land, dy, dx) & valid, _shifted(water, dy, dx) & valid
            if lb.sum() >= min_band_px and wb.sum() >= min_band_px:
                scores[(dy, dx)] = float(np.mean(db[lb]) - np.mean(db[wb]))
    out = {'method': 'contraste_cote', 'max_shift_px': max_shift, 'band_px': band, 'main_water': cleaning,
           'coast_px': {'land': int(land.sum()), 'water': int(water.sum())}}
    all_land, all_water = ~basin & inside & valid & np.isfinite(db), basin & valid & np.isfinite(db)
    if all_land.any() and all_water.any():           # écart de toute la terre à toute l'eau : le plafond du contraste
        out['land_minus_water_db'] = round(float(np.median(db[all_land]) - np.median(db[all_water])), 2)
    if (0, 0) not in scores:
        return {**out, 'best_shift_px': None, 'error': 'coastline_too_short'}
    best = max(scores, key=lambda k: (round(scores[k], 3), -(k[0] ** 2 + k[1] ** 2)))
    return {**out, 'best_shift_px': list(best), 'contrast_db_at_zero': round(scores[(0, 0)], 2),
            'contrast_db_at_best': round(scores[best], 2),
            'grid': {f'{dy},{dx}': round(v, 2) for (dy, dx), v in sorted(scores.items())}}


# ── Contrôles du calage sur des tuiles publiques (même grille, Web Mercator, zoom 13) ─────────────────────────────

TILE_ZOOM = 13
TILE_PX = 256
TILE_MAX_SHIFT_PX = 10                 # ±160 à ±190 m au zoom 13
TILE_MIN_PIXELS = 2000
GIBS_NISAR_URL = ('https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/NISAR_L2_Geocoded_Polarimetric_Covariance/'
                  'default/{date}/GoogleMapsCompatible_Level13/{z}/{y}/{x}.png')
EOX_S2_URL = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg'


def merc_px(lon, lat, z=TILE_ZOOM):
    """Longitude, latitude → pixels globaux Web Mercator (EPSG:3857) au zoom `z`."""
    n = TILE_PX * 2 ** z
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    return (lon + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n


def merc_lonlat(px, py, z=TILE_ZOOM):
    n = TILE_PX * 2 ** z
    px, py = np.asarray(px, dtype=float), np.asarray(py, dtype=float)
    return px / n * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * py / n))))


def tile_mosaic(get_tile, url_template, bbox, z=TILE_ZOOM, **fmt):
    """Tuiles qui couvrent l'emprise, assemblées : (image RVB en flottants, NaN là où la tuile manque ou est
    transparente ; longitudes et latitudes des centres des pixels). `get_tile(url)` rend un tableau RGBA ou None."""
    w, s, e, n = bbox
    x0, y0 = merc_px(w, n, z)
    x1, y1 = merc_px(e, s, z)
    tx0, ty0, tx1, ty1 = int(x0 // TILE_PX), int(y0 // TILE_PX), int(x1 // TILE_PX), int(y1 // TILE_PX)
    rows = []
    for ty in range(ty0, ty1 + 1):
        row = []
        for tx in range(tx0, tx1 + 1):
            a = get_tile(url_template.format(z=z, x=tx, y=ty, **fmt))
            if a is None:
                row.append(np.full((TILE_PX, TILE_PX, 3), np.nan))
                continue
            a = np.asarray(a, dtype=float)
            rgb = a[..., :3].copy()
            if a.shape[-1] == 4:
                rgb[a[..., 3] == 0] = np.nan
            row.append(rgb)
        rows.append(np.concatenate(row, axis=1))
    img = np.concatenate(rows, axis=0)
    jj, ii = np.meshgrid(np.arange(img.shape[1]) + 0.5, np.arange(img.shape[0]) + 0.5)
    lon, lat = merc_lonlat(tx0 * TILE_PX + jj, ty0 * TILE_PX + ii, z)
    inside = (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)
    img[~inside] = np.nan
    return img, lon, lat


def _shifted_nan(a, dy, dx):
    h, w = a.shape
    out = np.full(a.shape, np.nan)
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = \
        a[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return out


def best_correlation(ref, img, max_shift=TILE_MAX_SHIFT_PX, min_pixels=TILE_MIN_PIXELS) -> Dict:
    """Corrélation (Pearson) entre `ref` et `img` déplacée de `dy` lignes vers le sud et `dx` colonnes vers l'est,
    pixels finis des deux côtés : le déplacement à appliquer à `img` pour tomber sur `ref`."""
    scores = {}
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            moved = _shifted_nan(img, dy, dx)
            ok = np.isfinite(ref) & np.isfinite(moved)
            if ok.sum() >= min_pixels and np.std(ref[ok]) > 0 and np.std(moved[ok]) > 0:
                scores[(dy, dx)] = float(np.corrcoef(ref[ok], moved[ok])[0, 1])
    if (0, 0) not in scores:
        return {'best_shift_px': None, 'error': 'too_few_pixels'}
    best = max(scores, key=lambda k: (round(scores[k], 4), -(k[0] ** 2 + k[1] ** 2)))
    m = max_shift
    return {'best_shift_px': list(best), 'corr_at_zero': round(scores[(0, 0)], 3),
            'corr_at_best': round(scores[best], 3), 'max_shift_px': m,
            'profile_ns': [round(scores.get((d, 0), float('nan')), 3) for d in range(-m, m + 1)],
            'profile_we': [round(scores.get((0, d), float('nan')), 3) for d in range(-m, m + 1)]}


def tile_checks(get_tile, product: Dict, port: Dict, a: Dict, masks: Dict) -> Dict:
    """Deux contrôles du calage, sur la grille des tuiles publiques (zoom 13, 16 à 19 m) :
    A. le passage lu ici (HH en dB, filtre médian 3 × 3), posé sur la grille par la conversion UTM du script, contre le
       même produit tel que GIBS le publie (rouge = polarisation directe) : éprouve la lecture de la fenêtre et la
       conversion ;
    B. le bassin du moteur, posé sur la grille par ses longitudes et latitudes, contre la mosaïque Sentinel-2 d'EOX
       (2025, sombre = eau) : éprouve la place des masques, sans les échos de quai du radar.
    Le contrôle de la côte sur l'image radar ne tranchait pas (passages des 09 et 10/12/2026)."""
    from scipy.ndimage import median_filter
    out = {'zoom': TILE_ZOOM}
    date = str(product.get('startTime', ''))[:10]
    gibs, lon, lat = tile_mosaic(get_tile, GIBS_NISAR_URL, port['bbox'], date=date)
    with np.errstate(divide='ignore', invalid='ignore'):
        db = median_filter(10 * np.log10(np.asarray(a['HHHH'], dtype=float)), 3)
    x, y = utm.to_utm(lon, lat, *a['zone'])
    xs, ys = np.asarray(a['x'], dtype=float), np.asarray(a['y'], dtype=float)
    col = np.rint((x - xs[0]) / (xs[1] - xs[0])).astype(int)
    row = np.rint((y - ys[0]) / (ys[1] - ys[0])).astype(int)
    ok = (col >= 0) & (col < len(xs)) & (row >= 0) & (row < len(ys))
    nisar = np.full(lon.shape, np.nan)
    nisar[ok] = db[row[ok], col[ok]]
    nisar[~np.isfinite(nisar)] = np.nan
    out['gibs_date'] = date
    out['nisar_vs_gibs'] = best_correlation(gibs[..., 0], nisar)
    eox, lon2, lat2 = tile_mosaic(get_tile, EOX_S2_URL, port['bbox'])
    r, c = mask_indices(port['bbox'], masks['basin'].shape, lon2, lat2)
    basin = np.full(lon2.shape, np.nan)
    basin[r >= 0] = np.asarray(masks['basin'], dtype=float)[r[r >= 0], c[r >= 0]]
    out['mask_vs_s2'] = best_correlation(-eox.mean(axis=2), basin)
    return out


def technical_check(product: Dict, port: Dict, masks: Dict, token: str, session, get_tile=None) -> Dict:
    """La mesure entière sur un vrai passage, sans aucune occupation ni aucun compte de navires dans le résultat (le
    protocole n'en lit aucune avant l'étalonnage, P6) : lecture, validité, zones, vues, référence de l'eau, recalage ;
    avec `get_tile`, les contrôles du calage sur les tuiles publiques (`tile_checks`)."""
    read = read_pass(product, port, masks, token, session)
    a = read.pop('arrays', None)
    if read.get('error'):
        return read
    zones = nisar_zones(a['basin'], a['permanent'], read['spacing_m'])
    full = measure_arrays(a['HHHH'], a['HVHV'], a['mask'], a['inputDataExceptionMask'], a['numberOfLooks'],
                          a['n_subswaths'], zones, read['spacing_m'])
    valid = valid_pixels(a['mask'], a['inputDataExceptionMask'], a['HHHH'], a['HVHV'], a['n_subswaths'])
    out = {**read, **{k: full[k] for k in TECHNICAL_FIELDS if k in full},
           'thresholds_measured': len(full.get('by_threshold') or {}),
           'grid_px': list(a['HHHH'].shape), 'valid_share': round(float(valid.mean()), 3),
           'zones_px': {k: int(v.sum()) for k, v in zones.items()},
           'registration': water_contrast_by_shift(a['HHHH'], valid, a['basin'], a['inside'])}
    if get_tile is not None:
        try:
            out['tile_checks'] = tile_checks(get_tile, product, port, a, masks)
        except Exception as e:                       # un contrôle qui échoue le dit, la lecture reste rapportée
            out['tile_checks'] = {'error': f'{e.__class__.__name__}: {str(e)[:120]}'}
    return out
