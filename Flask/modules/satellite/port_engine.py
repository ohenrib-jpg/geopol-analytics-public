"""
Moteur d'occupation portuaire par l'API Process de Copernicus (CDSE Sentinel Hub).

Remplace l'analyse des couleurs d'images WMS (rendu visuel, non des mesures) par
des valeurs physiques, demandées uniquement sur la bbox de chaque port :

  1. Masque d'eau fixe (Sentinel-2, 60 jours) : fréquence à laquelle chaque pixel
     est de l'eau (classe SCL 6 ou MNDWI > 0,1) parmi les observations claires.
     Eau >= 25 % du temps = bassin (un poste à quai occupé une partie du temps reste
     de l'eau). Le sable et les quais n'y entrent pas : c'est ce qui manquait aux
     ports désertiques comme Khalifa. Mis en cache 14 jours.
  2. Radar Sentinel-1 GRD (sigma0 VV, orthorectifié côté serveur), indépendant des
     nuages : filtre de Lee (speckle), puis seuil d'Otsu borné par
     « médiane de l'eau + 6 dB » ; les navires sont les composantes brillantes sur
     l'eau.
  3. Optique Sentinel-2 L2A (scène la moins nuageuse des 7 derniers jours) : dans le
     masque d'eau, un pixel clair qui n'est plus de l'eau (MNDWI < 0) est un navire.

Indicateur (méthode « postes réels », addendum 67) : part des postes réels couverte par des navires. Les postes réels
sont la bande d'eau longeant les quais (20 à 80 m du bord ; la première bande de 20 m est écartée à cause de l'écho
brillant des murs de quai) où l'historique de 60 jours a déjà vu autre chose que de l'eau (eau moins de 95 % du temps).
Le rivage où aucun navire n'accoste (digues, rives, chenaux) n'entre pas dans le calcul : il diluait l'occupation
d'autant plus que l'emprise en contenait (relevé du 02/11/2026 : 92 % de la bande à Houston, 91 % à Ningbo). Le bassin
compte tout pixel d'eau au moins 5 % du temps : un poste occupé plus de 75 % du temps n'en sort plus. Les navires plus
au large sont comptés à part (« en rade »).

Valeur publiée : le radar seul. L'optique (proche infrarouge B08, 10 m, contre l'eau permanente du port) est mesurée et
publiée à part, en validation : elle n'entre pas dans l'occupation tant que son accord avec le radar n'est pas établi
(essai du 02/11/2026 : écarts de ±30 points au même port, pour l'indice MNDWI comme pour le proche infrarouge). La
valeur de l'ancienne méthode (bande entière, fusion radar et optique) est publiée à côté pendant la comparaison.

Pas de nouvelle dépendance : requests, numpy, scipy et Pillow sont déjà installés.
Taille des réponses : quelques centaines de pixels de côté, aucun fichier de scène.
"""

import base64
import hashlib
import io
import json
import logging
import math
import os
import tarfile
import zlib
from datetime import datetime, timedelta
from typing import Callable, Dict, Optional, Tuple

import numpy as np
import requests

logger = logging.getLogger(__name__)

PROCESS_URL = os.getenv('CDSE_PROCESS_URL', 'https://sh.dataspace.copernicus.eu/api/v1/process')
RESOLUTION_M = 10
MAX_SIDE_PX = 1500

# Masques d'eau : construction B du protocole `protocols/port_water_masks.md` (décision Q24 de l'auteur, 10/12/2026)
MASK_DAYS = 120               # une seule fenêtre ; la saison des nuages y est comprise (Santos : 10 vues claires)
MASK_TTL_S = 14 * 86400
MASK_WATER_FREQ = 25          # % des observations claires : ancienne bande (méthode publiée à côté)
MASK_MIN_CLEAR = 8            # observations claires minimales d'un pixel ; en dessous, pixel inconnu
MASK_MAX_UNKNOWN = 0.20       # au-delà de cette part de pixels inconnus, pas de masque (port sans valeur)
MASK_MIN_BASIN_PX = 100       # bassin plus petit : pas de masque
MASK_CLEAN_MIN_PART = 0.005   # taches d'eau sous cette part de l'emprise retirées (la terre n'est jamais comblée)
MASK_ABSENT_TTL_S = 86400     # absence de masque gardée un jour : un nouvel essai par jour, pas à chaque balayage
MEASURE_DAYS = 7
# Un cycle de Sentinel-1 (12 jours) et une marge : les ports relevés le 08/12/2026 y ont un ou deux passages (audit
# satellite, § 7.4). Sans passage sur MEASURE_DAYS, le dernier passage du cycle est publié à part (`last_cycle`)
CYCLE_DAYS = 13
RESULT_TTL_S = 20 * 3600      # une mesure par jour suffit (revisite de plusieurs jours)

BERTH_MIN_PX = 2              # 20 m : écho des murs de quai écarté
BERTH_MAX_PX = 8              # 80 m : largeur d'un navire à quai
MIN_SHIP_PX = 4               # composante minimale (400 m2)
SHIP_COUNT_PX = 15            # composante comptée comme navire (1 500 m2)
SAR_MIN_CONTRAST_DB = 6.0     # navire = au moins 6 dB au-dessus de l'eau
DB_MIN, DB_MAX, DB_SCALE = -30.0, 10.0, 6.25   # codage UINT8 du sigma0 en dB
MIN_VALID_FRACTION = 0.5      # part du masque d'eau observable pour une mesure
FUSION_MAX_GAP_DAYS = 2      # ancienne méthode seulement (valeur publiée à côté pendant la comparaison)

# Méthode de l'occupation publiée : postes réels (addendum 67), sur des masques construits avec le proche infrarouge et
# contrôlés contre WorldCover avant usage (Q24, 10/12/2026). Le changement de nom coupe les séries des consommateurs
# (Oracle, signaux faibles, normales du fret, estimations par les passages connus).
METHOD = 'postes_reels_controles'
MASK_VERSION = 3              # masques en cache : ancienne bande, bassin, eau permanente (construction B)
EVER_WATER_FREQ = 10          # % du temps : bassin, postes occupés jusqu'à 90 % du temps compris (décision du 10/12)
MIN_WATER_VIEWS = 2           # vues en eau minimales d'un pixel du bassin : une fausse détection isolée n'y suffit pas
PERMANENT_WATER_FREQ = 95     # % du temps : eau où aucun navire n'a été vu (rivage sans poste, chenal)
NIR_MIN = 0.08                # réflectance B08 minimale d'un navire
NIR_K = 6.0                   # navire : au moins 6 écarts robustes au-dessus de l'eau permanente
NIR_SCALE = 500               # codage UINT8 de la réflectance B08 (0 à 0,51)

S2_CLOUD_CLASSES = (0, 1, 3, 8, 9, 10)  # sans donnée, saturé, ombre, nuages, cirrus

# ═══════════════════════════════════════════════════════════════════════════
# EVALSCRIPTS
# ═══════════════════════════════════════════════════════════════════════════

_DATES_METADATA = """
function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  var tiles = (scenes && scenes.tiles) ? scenes.tiles : [];
  outputMetadata.userData = {dates: tiles.map(function (t) { return t.date; })};
}
"""

EVALSCRIPT_WATER_FREQ = """//VERSION=3
function setup() {
  return {input: [{bands: ["SCL", "B03", "B08", "B11", "dataMask"]}],
          output: {bands: 3, sampleType: "UINT8"}, mosaicking: "ORBIT"};
}
function evaluatePixel(samples) {
  var clear = 0, water = 0;
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (!s.dataMask) continue;
    var c = s.SCL;
    if (c == 0 || c == 1 || c == 3 || c == 8 || c == 9 || c == 10) continue;
    clear++;
    var mndwi = (s.B03 - s.B11) / (s.B03 + s.B11 + 1e-6);
    // L'eau, même turbide, est plus sombre en proche infrarouge qu'en vert ; les conteneurs peints et les toits que le
    // MNDWI prend pour de l'eau ne le sont pas (audit satellite, § 37.12)
    if ((c == 6 || mndwi > 0.1) && s.B03 > s.B08) water++;
  }
  return [clear ? Math.round(water / clear * 100) : 0, Math.min(clear, 250), 0];
}
"""

EVALSCRIPT_S2 = """//VERSION=3
function setup() {
  return {input: [{bands: ["SCL", "B03", "B08", "B11", "dataMask"]}],
          output: {bands: 3, sampleType: "UINT8"}};
}
function evaluatePixel(s) {
  if (!s.dataMask) return [0, 0, 0];
  var mndwi = (s.B03 - s.B11) / (s.B03 + s.B11 + 1e-6);
  mndwi = Math.max(-1, Math.min(1, mndwi));
  return [s.SCL, Math.round(mndwi * 100 + 100), Math.min(255, Math.round(s.B08 * %(nir)s))];
}
""" % {'nir': NIR_SCALE} + _DATES_METADATA

EVALSCRIPT_S1 = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "dataMask"]}],
          output: {bands: 3, sampleType: "UINT8"}};
}
function evaluatePixel(s) {
  var db = 10 * Math.log(Math.max(s.VV, 1e-6)) / Math.LN10;
  db = Math.max(%(dbmin)s, Math.min(%(dbmax)s, db));
  return [Math.round((db - (%(dbmin)s)) * %(scale)s), s.dataMask * 255, 0];
}
""" % {'dbmin': DB_MIN, 'dbmax': DB_MAX, 'scale': DB_SCALE} + _DATES_METADATA


# ═══════════════════════════════════════════════════════════════════════════
# TRAITEMENT D'IMAGE (pur numpy/scipy, testable sans réseau)
# ═══════════════════════════════════════════════════════════════════════════

def output_size(bbox) -> Tuple[int, int]:
    """Largeur/hauteur en pixels de RESOLUTION_M mètres pour une bbox EPSG:4326."""
    lat_mid = math.radians((bbox[1] + bbox[3]) / 2)
    w = (bbox[2] - bbox[0]) * 111320 * math.cos(lat_mid) / RESOLUTION_M
    h = (bbox[3] - bbox[1]) * 110574 / RESOLUTION_M
    scale = min(1.0, MAX_SIDE_PX / max(w, h))
    return max(16, int(round(w * scale))), max(16, int(round(h * scale)))


def lee_filter(img: np.ndarray, size: int = 5) -> np.ndarray:
    """Filtre de Lee : lisse le chatoiement (speckle) en préservant les contours."""
    from scipy.ndimage import uniform_filter
    img = img.astype(np.float64)
    mean = uniform_filter(img, size)
    sq_mean = uniform_filter(img * img, size)
    var = np.maximum(sq_mean - mean * mean, 0)
    noise = var.mean()
    weight = var / (var + noise + 1e-12)
    return mean + weight * (img - mean)


def otsu_threshold(values: np.ndarray, bins: int = 256) -> Optional[float]:
    """Seuil d'Otsu (maximise la variance inter-classes) ; None si trop peu de valeurs."""
    values = values[np.isfinite(values)]
    if values.size < 50 or values.min() == values.max():
        return None
    hist, edges = np.histogram(values, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(hist)
    w1 = w0[-1] - w0
    m0 = np.cumsum(hist * centers) / np.maximum(w0, 1)
    m1 = (np.sum(hist * centers) - np.cumsum(hist * centers)) / np.maximum(w1, 1)
    between = w0 * w1 * (m0 - m1) ** 2
    return float(centers[int(np.argmax(between))])


def water_zones(water: np.ndarray) -> Dict[str, np.ndarray]:
    """Bande des postes à quai et eau du large, selon la distance au bord."""
    from scipy.ndimage import distance_transform_edt
    dist = distance_transform_edt(water)
    return {
        'berth': water & (dist > BERTH_MIN_PX) & (dist <= BERTH_MAX_PX),
        'open': water & (dist > BERTH_MAX_PX),
        'water': water & (dist > BERTH_MIN_PX),
    }


def berth_zones(basin: np.ndarray, permanent: np.ndarray) -> Dict[str, np.ndarray]:
    """Postes réels, eau analysée et eau du large (méthode « postes réels »).

    basin : eau au moins EVER_WATER_FREQ % du temps (un poste très occupé en fait partie) ;
    permanent : eau au moins PERMANENT_WATER_FREQ % du temps (aucun navire vu sur la fenêtre du masque).
    Les postes réels sont la bande de 20 à 80 m du bord hors de l'eau permanente : le rivage sans poste n'est pas un
    poste vide."""
    from scipy.ndimage import distance_transform_edt
    dist = distance_transform_edt(basin)
    water = basin & (dist > BERTH_MIN_PX)
    return {
        'berth': water & (dist <= BERTH_MAX_PX) & ~permanent,
        'open': water & (dist > BERTH_MAX_PX),
        'water': water,
        'permanent': water & permanent,
    }


def _clean_components(mask: np.ndarray, min_px: int = MIN_SHIP_PX):
    """Retire les petites composantes ; renvoie (masque, nombre de navires)."""
    from scipy.ndimage import label
    labels, n = label(mask)
    if n == 0:
        return mask, 0
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_px
    keep[0] = False
    cleaned = keep[labels]
    ships = int(np.sum(sizes[1:] >= SHIP_COUNT_PX))
    return cleaned, ships


def detect_ships_sar(db_code: np.ndarray, valid: np.ndarray, water: np.ndarray):
    """Navires (radar) : pixels brillants sur l'eau après filtre de Lee.
    db_code : sigma0 VV codé en UINT8 (voir EVALSCRIPT_S1).
    water : eau analysée, SANS la bande de 20 m le long des quais (zones['water']) :
    l'écho brillant des murs de quai relierait sinon tous les navires à quai."""
    db = db_code.astype(np.float64) / DB_SCALE + DB_MIN
    filtered = lee_filter(db)
    zone = water & valid
    vals = filtered[zone]
    if vals.size < 50:
        return None
    floor = float(np.median(vals)) + SAR_MIN_CONTRAST_DB
    t = otsu_threshold(vals)
    threshold = max(t, floor) if t is not None else floor
    ships, count = _clean_components((filtered > threshold) & zone)
    return {'ships': ships, 'count': count, 'threshold_db': round(threshold, 1),
            'water_db': round(float(np.median(vals)), 1)}


def detect_ships_optical(scl: np.ndarray, mndwi_code: np.ndarray, valid: np.ndarray,
                         water: np.ndarray):
    """Navires (optique) : pixels du bassin qui ne sont plus de l'eau (MNDWI < 0).
    water : eau analysée, sans la bande de 20 m le long des quais (zones['water'])."""
    clear = valid & ~np.isin(scl, S2_CLOUD_CLASSES)
    zone = water & clear
    if zone.sum() < 50:
        return None
    not_water = (mndwi_code < 100) & (scl != 6)
    ships, count = _clean_components(not_water & zone)
    return {'ships': ships, 'count': count, 'clear': clear}


def detect_ships_nir(scl: np.ndarray, nir_code: np.ndarray, valid: np.ndarray, water: np.ndarray,
                     permanent: np.ndarray):
    """Navires (optique, proche infrarouge B08 à 10 m) : pixels du bassin nettement plus clairs que l'eau permanente du
    port (médiane + NIR_K écarts robustes, au moins NIR_MIN). La référence est l'eau où aucun navire n'a été vu : prise
    sur tout le bassin, elle comptait les navires eux-mêmes et le seuil s'envolait (essai du 02/11/2026 : seuils de 0,60
    à Busan et de 0,74 à Kaohsiung, aucun navire vu). None : vue ou référence insuffisante."""
    clear = valid & ~np.isin(scl, S2_CLOUD_CLASSES)
    zone = water & clear
    ref = nir_code[permanent & clear].astype(np.float64) / NIR_SCALE
    if zone.sum() < 50 or ref.size < 50:
        return None
    med = float(np.median(ref))
    mad = float(np.median(np.abs(ref - med)))
    threshold = max(NIR_MIN, med + NIR_K * 1.4826 * mad)
    ships, count = _clean_components((nir_code.astype(np.float64) / NIR_SCALE > threshold) & zone)
    return {'ships': ships, 'count': count, 'clear': clear, 'threshold': round(threshold, 3),
            'water_nir': round(med, 3)}


def occupancy_metrics(ships: np.ndarray, observed: np.ndarray, zones: Dict[str, np.ndarray]) -> Dict:
    """Taux d'occupation des postes à quai et navires en rade."""
    berth = zones['berth'] & observed
    open_water = zones['open'] & observed
    water_obs = zones['water'] & observed
    total_water = zones['water'].sum()
    observed_fraction = float(water_obs.sum()) / max(int(total_water), 1)
    if berth.sum() == 0 or observed_fraction < MIN_VALID_FRACTION:
        return {'occupancy': None, 'observed_pct': round(observed_fraction * 100, 1),
                'error': 'insufficient_view'}
    from scipy.ndimage import label
    _, anchored = label(ships & open_water)
    return {
        'occupancy': round(float((ships & berth).sum()) / float(berth.sum()) * 100, 1),
        'water_covered_pct': round(float((ships & water_obs).sum()) / max(int(water_obs.sum()), 1) * 100, 2),
        'anchorage_ships': int(anchored),
        'observed_pct': round(observed_fraction * 100, 1),
    }


def publish(s1: Optional[Dict], s2: Optional[Dict]) -> Dict:
    """Valeur publiée (méthode « postes réels ») : le radar seul. L'optique est jointe en validation, jamais mélangée :
    au même port, ses écarts au radar atteignaient ±30 points (essai du 02/11/2026). Sans radar sur la fenêtre, le port
    n'a pas de valeur (absente, avec sa raison) ; la mesure optique reste lisible à part."""
    optical = {'optical_occupancy': (s2 or {}).get('occupancy'), 'optical_acquired_at': (s2 or {}).get('acquired_at')}
    if not s1 or s1.get('occupancy') is None:
        return {'occupancy': None, 'method': None, 'error': (s1 or {}).get('error', 'no_radar'), **optical}
    return {'occupancy': s1['occupancy'], 'method': 'sar', 'acquired_at': s1.get('acquired_at'),
            'estimated_ships': s1.get('ship_count', 0), 'anchorage_ships': s1.get('anchorage_ships', 0), **optical}


def fuse_legacy(s1: Optional[Dict], s2: Optional[Dict]) -> Dict:
    """Ancienne méthode (bande entière, fusion), publiée à côté pendant la comparaison : la plus récente des deux
    mesures ; si radar et optique ont moins de FUSION_MAX_GAP_DAYS d'écart, moyenne pondérée (radar 0,6)."""
    valid = {k: v for k, v in (('sar', s1), ('optique', s2)) if v and v.get('occupancy') is not None}
    if not valid:
        return {'occupancy': None, 'method': None}
    if len(valid) == 2:
        d1, d2 = _date(s1.get('acquired_at')), _date(s2.get('acquired_at'))
        if d1 and d2 and abs((d1 - d2).days) <= FUSION_MAX_GAP_DAYS:
            return {'occupancy': round(0.6 * s1['occupancy'] + 0.4 * s2['occupancy'], 1), 'method': 'fusion'}
        method = 'sar' if (d1 or datetime.min) >= (d2 or datetime.min) else 'optique'
    else:
        method = next(iter(valid))
    return {'occupancy': valid[method]['occupancy'], 'method': method}


def _date(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).replace(tzinfo=None)
    except ValueError:
        return None


# ═══════════════════════════════════════════════════════════════════════════
# API PROCESS
# ═══════════════════════════════════════════════════════════════════════════

def _iso(dt: datetime) -> str:
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def build_request(bbox, collection: str, evalscript: str, days: int,
                  data_filter: Optional[Dict] = None, processing: Optional[Dict] = None,
                  with_dates: bool = True) -> Dict:
    end = datetime.utcnow()
    w, h = output_size(bbox)
    data = {'type': collection,
            'dataFilter': {'timeRange': {'from': _iso(end - timedelta(days=days)), 'to': _iso(end)},
                           **(data_filter or {})}}
    if processing:
        data['processing'] = processing
    responses = [{'identifier': 'default', 'format': {'type': 'image/png'}}]
    if with_dates:
        responses.append({'identifier': 'userdata', 'format': {'type': 'application/json'}})
    return {
        'input': {'bounds': {'bbox': list(bbox),
                             'properties': {'crs': 'http://www.opengis.net/def/crs/EPSG/0/4326'}},
                  'data': [data]},
        'output': {'width': w, 'height': h, 'responses': responses},
        'evalscript': evalscript,
    }


def _decode_png(content: bytes) -> np.ndarray:
    from PIL import Image
    return np.array(Image.open(io.BytesIO(content)).convert('RGB'))


def parse_response(content: bytes, content_type: str) -> Tuple[np.ndarray, Dict]:
    """Image (H, W, 3) et métadonnées (dates) d'une réponse PNG ou tar multi-réponses."""
    if 'tar' in content_type or content[257:262] == b'ustar':
        image, meta = None, {}
        with tarfile.open(fileobj=io.BytesIO(content)) as tar:
            for member in tar.getmembers():
                data = tar.extractfile(member).read() if member.isfile() else b''
                if member.name.startswith('default'):
                    image = _decode_png(data)
                elif member.name.startswith('userdata'):
                    meta = json.loads(data or b'{}')
        if image is None:
            raise ValueError('réponse sans image')
        return image, meta
    return _decode_png(content), {}


def process(token: str, payload: Dict, timeout: int = 60) -> Tuple[np.ndarray, Dict]:
    multi = len(payload['output']['responses']) > 1
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
               'Accept': 'application/x-tar' if multi else 'image/png'}
    # chaque requête envoyée compte dans le quota du compte, partagé avec les tuiles du panneau (Q13)
    from .services.copernicus_tiles import count_engine_request
    count_engine_request()
    resp = requests.post(PROCESS_URL, json=payload, headers=headers, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f'Process API HTTP {resp.status_code}: {resp.text[:200]}')
    return parse_response(resp.content, resp.headers.get('content-type', ''))


def _latest_date(meta: Dict) -> Optional[str]:
    dates = [d for d in (meta.get('dates') or []) if d]
    return max(dates) if dates else None


# ═══════════════════════════════════════════════════════════════════════════
# MESURES PAR PORT
# ═══════════════════════════════════════════════════════════════════════════

def _bbox_key(bbox) -> str:
    return hashlib.sha1(json.dumps(list(bbox)).encode()).hexdigest()[:10]


def encode_mask(mask: np.ndarray) -> Dict:
    packed = zlib.compress(np.packbits(mask.astype(np.uint8)).tobytes(), 6)
    return {'shape': list(mask.shape), 'bits': base64.b64encode(packed).decode(), 'z': True}


def decode_mask(data: Dict) -> np.ndarray:
    shape = tuple(data['shape'])
    raw = base64.b64decode(data['bits'])
    bits = np.frombuffer(zlib.decompress(raw) if data.get('z') else raw, dtype=np.uint8)
    return np.unpackbits(bits)[: shape[0] * shape[1]].reshape(shape).astype(bool)


def _remove_small_water(basin: np.ndarray) -> np.ndarray:
    """Taches d'eau plus petites que MASK_CLEAN_MIN_PART de l'emprise retirées ; la terre enclavée n'est jamais comblée
    (jetées, ducs-d'albe)."""
    from scipy.ndimage import label
    lab, n = label(basin)
    if n == 0:
        return basin
    sizes = np.bincount(lab.ravel())
    keep = sizes >= max(1, int(MASK_CLEAN_MIN_PART * basin.size))
    keep[0] = False
    return keep[lab]


def _frequency_masks(freq: np.ndarray, clear: np.ndarray) -> Tuple[Optional[Dict[str, np.ndarray]], Optional[Dict]]:
    """Masques d'une image de fréquence d'eau, ou la raison de leur absence avec les valeurs mesurées (S38 : la cause et
    les valeurs sont gardées ; les règles ne changent pas)."""
    seen = clear >= MASK_MIN_CLEAR
    unknown = 1 - float(seen.mean())
    water_views = np.rint(np.asarray(freq, dtype=float) * np.asarray(clear, dtype=float) / 100)
    basin = _remove_small_water(seen & (freq >= EVER_WATER_FREQ) & (water_views >= MIN_WATER_VIEWS))
    basin_px = int(basin.sum())
    if unknown > MASK_MAX_UNKNOWN or basin_px < MASK_MIN_BASIN_PX:
        return None, {'cause': 'clear_views' if unknown > MASK_MAX_UNKNOWN else 'basin_too_small',
                      'unknown_share': round(unknown, 3), 'max_unknown_share': MASK_MAX_UNKNOWN,
                      'min_clear_views': MASK_MIN_CLEAR, 'clear_views_median': float(np.median(clear)),
                      'basin_px': basin_px, 'min_basin_px': MASK_MIN_BASIN_PX, 'window_days': MASK_DAYS}
    masks = {'legacy': seen & (freq >= MASK_WATER_FREQ), 'basin': basin,
             'permanent': basin & (freq >= PERMANENT_WATER_FREQ)}
    return masks, None


def masks_from_frequency(freq: np.ndarray, clear: np.ndarray) -> Optional[Dict[str, np.ndarray]]:
    """Masques d'une image de fréquence d'eau (% des observations claires, eau = SCL eau ou MNDWI > 0,1, et plus sombre
    en proche infrarouge qu'en vert) : ancienne bande (eau ≥ 25 %), bassin (≥ 10 % et au moins 2 vues en eau, petites
    taches retirées), eau permanente (≥ 95 %, dans le bassin). Un pixel vu moins de MASK_MIN_CLEAR fois est inconnu ;
    au-delà de MASK_MAX_UNKNOWN de pixels inconnus, ou avec un bassin trop petit, None (le port n'a pas de masque)."""
    return _frequency_masks(freq, clear)[0]


def mask_shortfall(freq: np.ndarray, clear: np.ndarray) -> Optional[Dict]:
    """Pourquoi ces images ne donnent pas de masque : cause (`clear_views` : trop de pixels vus moins de MASK_MIN_CLEAR
    fois ; `basin_too_small`) et valeurs mesurées ; None si un masque se construit."""
    return _frequency_masks(freq, clear)[1]


def fetch_water_masks(port: Dict, token: str) -> Dict:
    """Masques d'eau sur MASK_DAYS jours, en une requête, avec la fenêtre (`window_days`). Sans masque (trop peu de vues
    claires ou un bassin trop petit : le port n'a alors pas de valeur), `{'shortfall': …}` : la cause et les valeurs
    mesurées (S38)."""
    payload = build_request(port['bbox'], 'sentinel-2-l2a', EVALSCRIPT_WATER_FREQ, MASK_DAYS,
                            data_filter={'maxCloudCoverage': 80}, with_dates=False)
    img, _ = process(token, payload, timeout=120)
    masks, shortfall = _frequency_masks(img[:, :, 0].astype(np.int32), img[:, :, 1])
    if masks is None:
        return {'shortfall': shortfall}
    masks['window_days'] = MASK_DAYS
    return masks


def check_water_mask(port: Dict, masks: Dict[str, np.ndarray]) -> Dict:
    """Contrôle A (`protocols/port_water_masks.md`) : bassin et eau permanente du port contre ESA WorldCover 2021 ;
    parts de terre dans les postes, le bassin et la rade, eau manquée, verdict. Une source injoignable ne valide pas :
    le contrôle est refait au balayage suivant (`retry`)."""
    from . import port_masks
    now = datetime.utcnow().isoformat()
    try:
        wc = port_masks.fetch_worldcover_classes(port['bbox'], masks['basin'].shape)
    except Exception as e:
        return {'validated': False, 'reason': f'contrôle impossible : {e.__class__.__name__}', 'retry': True,
                'checked_at': now}
    m = port_masks.mask_metrics(masks['basin'], masks['permanent'], wc)
    return {**{k: m[k] for k in ('T_p', 'T_b', 'T_r', 'E_m')}, **port_masks.verdict(m),
            'reference': 'ESA WorldCover 2021 (v2.0.0)', 'checked_at': now}


def _metrics(det, observed, zones, extra: Dict) -> Dict:
    out = occupancy_metrics(det['ships'], observed, zones)
    out.update(extra, ship_count=det['count'])
    return out


def measure_s1(port: Dict, token: str, zones: Dict, legacy_zones: Dict, days: int = MEASURE_DAYS) -> Dict:
    img = meta = None
    # Double polarisation (VV+VH) presque partout ; sinon VV seule
    for polarization in ('DV', 'SV'):
        payload = build_request(
            port['bbox'], 'sentinel-1-grd', EVALSCRIPT_S1, days,
            data_filter={'acquisitionMode': 'IW', 'polarization': polarization, 'resolution': 'HIGH',
                         'mosaickingOrder': 'mostRecent'},
            processing={'backCoeff': 'SIGMA0_ELLIPSOID', 'orthorectify': True, 'demInstance': 'COPERNICUS'})
        img, meta = process(token, payload)
        if (img[:, :, 1] > 0).mean() >= 0.05:
            break
    valid = img[:, :, 1] > 0
    if valid.mean() < 0.05:
        return {'occupancy': None, 'error': 'no_acquisition', 'source': 'sentinel-1'}
    acquired = _latest_date(meta)
    det = detect_ships_sar(img[:, :, 0], valid, zones['water'])
    if det is None:
        out = {'occupancy': None, 'error': 'insufficient_view', 'source': 'sentinel-1', 'acquired_at': acquired}
    else:
        out = _metrics(det, valid, zones, {'source': 'sentinel-1', 'acquired_at': acquired,
                                           'threshold_db': det['threshold_db'], 'water_db': det['water_db']})
    old = detect_ships_sar(img[:, :, 0], valid, legacy_zones['water'])
    out['legacy'] = (_metrics(old, valid, legacy_zones, {'acquired_at': acquired}) if old
                     else {'occupancy': None, 'error': 'insufficient_view'})
    return out


def measure_s2(port: Dict, token: str, zones: Dict, legacy_zones: Dict) -> Dict:
    payload = build_request(port['bbox'], 'sentinel-2-l2a', EVALSCRIPT_S2, MEASURE_DAYS,
                            data_filter={'maxCloudCoverage': 70, 'mosaickingOrder': 'leastCC'})
    img, meta = process(token, payload)
    scl, mndwi, nir = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    valid = scl > 0                                  # SCL 0 : sans donnée
    if valid.mean() < 0.05:
        return {'occupancy': None, 'error': 'no_acquisition', 'source': 'sentinel-2'}
    acquired = _latest_date(meta)
    cloud = valid & np.isin(scl, S2_CLOUD_CLASSES)
    cloud_pct = round(float(cloud.sum()) / max(int(valid.sum()), 1) * 100, 1)
    det = detect_ships_nir(scl, nir, valid, zones['water'], zones['permanent'])
    if det is None:
        out = {'occupancy': None, 'error': 'cloud_cover', 'source': 'sentinel-2', 'acquired_at': acquired,
               'cloud_pct': cloud_pct}
    else:
        out = _metrics(det, det['clear'], zones, {'source': 'sentinel-2', 'band': 'B08', 'acquired_at': acquired,
                                                  'cloud_pct': cloud_pct, 'nir_threshold': det['threshold'],
                                                  'water_nir': det['water_nir']})
    old = detect_ships_optical(scl, mndwi, valid, legacy_zones['water'])
    out['legacy'] = (_metrics(old, old['clear'], legacy_zones, {'acquired_at': acquired}) if old
                     else {'occupancy': None, 'error': 'cloud_cover'})
    return out


def last_cycle(port: Dict, token: str, zones: Dict, legacy_zones: Dict, cache_get: Callable, cache_set: Callable,
               bkey: str) -> Dict:
    """Dernier passage radar du cycle de Sentinel-1 (CYCLE_DAYS), mesuré comme la valeur publiée, quand la fenêtre de
    mesure n'en a vu aucun. Publié à part, daté, pour l'affichage seulement : jamais dans `occupancy`, que lisent la
    tension du fret, l'indice portuaire, l'Oracle, les signaux faibles et l'archive (décision Q10 de l'auteur, option A,
    08/12/2026 : leurs entrées gardent la fenêtre de MEASURE_DAYS). Gardé en cache pour la journée (RESULT_TTL_S) : une
    requête de plus par port et par jour, la fenêtre de mesure restant interrogée à chaque balayage."""
    key = f"port:engine:cycle:{port['code']}"
    cached = cache_get(key)
    if isinstance(cached, dict) and cached.get('bbox_key') == bkey and cached.get('basis') == METHOD:
        return cached
    try:
        out = measure_s1(port, token, zones, legacy_zones, days=CYCLE_DAYS)
    except Exception as e:
        logger.warning('[PORT-ENGINE] %s cycle radar: %s', port['code'], e)
        return {'occupancy': None, 'error': 'request_failed', 'source': 'sentinel-1', 'window_days': CYCLE_DAYS}
    out.pop('legacy', None)                          # l'ancienne méthode ne se compare que sur la valeur publiée
    out.update(window_days=CYCLE_DAYS, bbox_key=bkey, basis=METHOD, measured_at=datetime.utcnow().isoformat())
    if out.get('occupancy') is not None:
        cache_set(key, out, RESULT_TTL_S)
    return out


def _cached_masks(data, bkey: str) -> Optional[Dict[str, np.ndarray]]:
    if not (isinstance(data, dict) and data.get('bbox_key') == bkey and data.get('version') == MASK_VERSION):
        return None
    try:
        return {name: decode_mask(data[name]) for name in ('legacy', 'basin', 'permanent')}
    except Exception:
        return None


def no_mask_reason(shortfall: Optional[Dict]) -> str:
    """Raison d'une absence de masque, avec les valeurs mesurées quand elles ont été gardées (S38)."""
    if isinstance(shortfall, dict) and shortfall.get('cause') == 'clear_views':
        share = round(shortfall['unknown_share'] * 100)
        return (f"moins de {MASK_MIN_CLEAR} vues claires sur {share} % de l'emprise en "
                f"{MASK_DAYS} jours ({round(MASK_MAX_UNKNOWN * 100)} % au plus ; médiane : "
                f"{shortfall['clear_views_median']:g} vues claires par pixel)")
    if isinstance(shortfall, dict) and shortfall.get('cause') == 'basin_too_small':
        return (f"bassin trop petit : {shortfall['basin_px']} pixels d'eau ({MASK_MIN_BASIN_PX} au moins), sur "
                f"{MASK_DAYS} jours")
    return (f"moins de {MASK_MIN_CLEAR} vues claires sur plus de {round(MASK_MAX_UNKNOWN * 100)} % de l'emprise en "
            f"{MASK_DAYS} jours, ou bassin trop petit (cause non relevée : essai antérieur au diagnostic)")


def _no_mask(bkey: str, tried_at: Optional[str], shortfall: Optional[Dict] = None) -> Dict:
    """Port sans masque d'eau : sans valeur, avec la raison et les valeurs mesurées ; aucune requête de mesure n'est
    faite."""
    return {'occupancy': None, 'method': None, 'error': 'no_water_mask', 'reason': no_mask_reason(shortfall),
            'mask_shortfall': shortfall if isinstance(shortfall, dict) else None,
            'engine': 'process_api', 'basis': METHOD, 'bbox_key': bkey, 'mask_window_days': MASK_DAYS,
            'mask_tried_at': tried_at, 'measured_at': datetime.utcnow().isoformat()}


def measure_port(port: Dict, token: str, cache_get: Callable, cache_set: Callable) -> Optional[Dict]:
    """Mesure du jour pour un port (mise en cache RESULT_TTL_S). Sans masque d'eau, ou avec un masque non validé, le
    port n'a pas de valeur et le dit (`no_water_mask`, `mask_not_validated`) ; None si une requête du moteur échoue."""
    code, bkey = port['code'], _bbox_key(port['bbox'])
    cached = cache_get(f'port:engine:{code}')
    if isinstance(cached, dict) and cached.get('bbox_key') == bkey and cached.get('basis') == METHOD:
        return cached

    mask_data = cache_get(f'port:watermask:{code}')
    if (isinstance(mask_data, dict) and mask_data.get('absent') and mask_data.get('bbox_key') == bkey
            and mask_data.get('version') == MASK_VERSION):
        return _no_mask(bkey, mask_data.get('built_at'), mask_data.get('shortfall'))
    masks = _cached_masks(mask_data, bkey)
    window = (mask_data or {}).get('window_days', MASK_DAYS) if masks is not None else None
    built_at = (mask_data or {}).get('built_at') if masks is not None else None
    if masks is None:
        try:
            masks = fetch_water_masks(port, token)
        except Exception as e:
            logger.warning('[PORT-ENGINE] %s masque d\'eau: %s', code, e)
            return None
        shortfall = masks.get('shortfall') if isinstance(masks, dict) and 'basin' not in masks else None
        if masks is None or shortfall is not None:
            logger.info('[PORT-ENGINE] %s : masque d\'eau insuffisant (%s)', code, no_mask_reason(shortfall))
            tried_at = datetime.utcnow().isoformat()
            cache_set(f'port:watermask:{code}', {'absent': True, 'bbox_key': bkey, 'version': MASK_VERSION,
                                                 'built_at': tried_at, 'shortfall': shortfall}, MASK_ABSENT_TTL_S)
            return _no_mask(bkey, tried_at, shortfall)
        window = masks.pop('window_days', MASK_DAYS)
        built_at = datetime.utcnow().isoformat()
        cache_set(f'port:watermask:{code}', {**{k: encode_mask(m) for k, m in masks.items()}, 'bbox_key': bkey,
                                             'version': MASK_VERSION, 'window_days': window,
                                             'built_at': built_at},
                  MASK_TTL_S)

    # Contrôle du masque avant tout usage (Q24) : gardé avec la date du masque qu'il contrôle, refait pour un masque
    # reconstruit ou après une source injoignable. Un masque non validé ne produit aucune valeur et coûte aucune requête
    # de mesure
    check = cache_get(f'port:watermask_check:{code}')
    if not (isinstance(check, dict) and check.get('mask_built_at') == built_at and not check.get('retry')):
        check = {**check_water_mask(port, masks), 'mask_built_at': built_at}
        cache_set(f'port:watermask_check:{code}', check, MASK_TTL_S)
    if not check.get('validated'):
        logger.info('[PORT-ENGINE] %s : masque d\'eau non validé (%s)', code, check.get('reason'))
        return {'occupancy': None, 'method': None, 'error': 'mask_not_validated', 'mask_check': check,
                'engine': 'process_api', 'basis': METHOD, 'bbox_key': bkey, 'mask_window_days': window,
                'measured_at': datetime.utcnow().isoformat()}

    zones = berth_zones(masks['basin'], masks['permanent'])
    legacy_zones = water_zones(masks['legacy'])
    measures = {}
    for name, fn in (('s1', measure_s1), ('s2', measure_s2)):
        try:
            measures[name] = fn(port, token, zones, legacy_zones)
        except Exception as e:
            logger.warning('[PORT-ENGINE] %s %s: %s', code, name, e)
            measures[name] = {'occupancy': None, 'error': 'request_failed'}

    result = publish(measures.get('s1'), measures.get('s2'))
    result['legacy'] = fuse_legacy((measures.get('s1') or {}).get('legacy'), (measures.get('s2') or {}).get('legacy'))
    # Fenêtre de mesure (7 jours) plus courte que le cycle de Sentinel-1 (12 jours) : sans passage, le dernier du cycle
    # est donné à part, daté (`last_cycle`) ; la valeur publiée reste absente, avec sa raison
    if (measures.get('s1') or {}).get('error') == 'no_acquisition':
        result['last_cycle'] = last_cycle(port, token, zones, legacy_zones, cache_get, cache_set, bkey)
    result.update(engine='process_api', basis=METHOD, bbox_key=bkey, sources=measures, mask_check=check,
                  berth_px=int(zones['berth'].sum()), water_px=int(zones['water'].sum()),
                  legacy_berth_px=int(legacy_zones['berth'].sum()), mask_window_days=window,
                  measured_at=datetime.utcnow().isoformat())
    if result.get('occupancy') is not None:
        cache_set(f'port:engine:{code}', result, RESULT_TTL_S)
    return result
