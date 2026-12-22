"""
Port Occupancy Tracker — estimation d'activité portuaire par satellite.

Méthode géométrique par différenciation SWIR (pas de ML) :
  1. Bbox serré sur le bassin portuaire (coords GPS)
  2. Snapshot Sentinel-2 SWIR (infrarouge, quotidien, perce les nuages)
     Résolution 1024px pour zoom max sur la zone de quai
  3. En SWIR : eau = quasi-noir (absorbe l'IR), métal/navires = clair (réfléchit)
     → contraste binaire bien plus net qu'en visible RGB
  4. Mesure de la surface "non-eau" dans la zone bassin, rapportée à la
     surface géométrique connue du bassin (calibrée sur capacité TEU publique)
  5. Fallback TRUE_COLOR puis FALSE_COLOR si SWIR indisponible

Produit :
  - Redis `port:occupancy:{code}` par port (TTL 24h)
  - Redis `port:occupancy:all` agrégé (TTL 6h)
  - Historique `port:occupancy:history` (90 jours)
"""

import logging
import os
import math
from datetime import datetime, timedelta
from io import BytesIO
from typing import Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════
# RÉFÉRENTIEL DES PORTS STRATÉGIQUES
# ═══════════════════════════════════════════════════════════════════════════
# bbox = [lon_min, lat_min, lon_max, lat_max] — resserré sur le bassin opérationnel
# capacity_teu = capacité annuelle en milliers de TEU (source: Upply 2025)
# basin_ratio = proportion d'eau dans le bbox (calibré par imagerie de référence)
# basin_area_km2 = surface géométrique du bassin d'eau (pour calibration TEU/km²)
# bbox_review = bbox recentrée d'après les coordonnées publiques des terminaux, à
#               valider visuellement (aperçu : /economic/api/macro/quant/ports/<code>/preview)

STRATEGIC_PORTS = [
    # ── Asie ──────────────────────────────────────────────────────────
    # Yangshan (terminaux en eau profonde, ~la moitié du trafic de Shanghai). L'ancienne
    # bbox [121.78, 31.33, 121.87, 31.40] visait l'estuaire du Yangtsé / l'île de Changxing.
    {'code': 'CNSHA', 'name': 'Shanghai',      'country': 'CN', 'region': 'asie',
     'bbox': [122.02, 30.60, 122.12, 30.655], 'capacity_teu': 49_000, 'basin_ratio': 0.55, 'basin_area_km2': 4.2,
     'bbox_review': True},
    {'code': 'SGSIN', 'name': 'Singapour',     'country': 'SG', 'region': 'asie',
     'bbox': [103.78, 1.255, 103.835, 1.285], 'capacity_teu': 39_000, 'basin_ratio': 0.55, 'basin_area_km2': 2.8},
    {'code': 'CNNGB', 'name': 'Ningbo-Zhoushan', 'country': 'CN', 'region': 'asie',
     'bbox': [121.90, 29.90, 122.00, 29.96], 'capacity_teu': 35_000, 'basin_ratio': 0.55, 'basin_area_km2': 3.5},
    {'code': 'KRPUS', 'name': 'Busan',         'country': 'KR', 'region': 'asie',
     'bbox': [128.79, 35.06, 128.835, 35.085], 'capacity_teu': 22_000, 'basin_ratio': 0.55, 'basin_area_km2': 1.5},
    {'code': 'TWKHH', 'name': 'Kaohsiung',     'country': 'TW', 'region': 'asie',
     'bbox': [120.28, 22.59, 120.32, 22.63], 'capacity_teu': 9_500, 'basin_ratio': 0.55, 'basin_area_km2': 1.2},
    # ── Europe ────────────────────────────────────────────────────────
    {'code': 'NLRTM', 'name': 'Rotterdam',     'country': 'NL', 'region': 'europe',
     'bbox': [4.01, 51.94, 4.06, 51.965], 'capacity_teu': 14_500, 'basin_ratio': 0.50, 'basin_area_km2': 1.8},
    {'code': 'BEANR', 'name': 'Anvers',        'country': 'BE', 'region': 'europe',
     'bbox': [4.27, 51.30, 4.33, 51.34], 'capacity_teu': 14_000, 'basin_ratio': 0.45, 'basin_area_km2': 1.6},
    {'code': 'DEHAM', 'name': 'Hambourg',      'country': 'DE', 'region': 'europe',
     'bbox': [9.93, 53.51, 9.98, 53.535], 'capacity_teu': 8_700, 'basin_ratio': 0.50, 'basin_area_km2': 1.0},
    # Quais à conteneurs II et III (Neo Ikonio). L'ancienne bbox [23.60, 37.94, 23.65, 37.96]
    # couvrait surtout le port passagers central.
    {'code': 'GRPIR', 'name': 'Le Pirée',      'country': 'GR', 'region': 'europe',
     'bbox': [23.565, 37.94, 23.615, 37.965], 'capacity_teu': 5_400, 'basin_ratio': 0.45, 'basin_area_km2': 0.8,
     'bbox_review': True},
    {'code': 'MAPTM', 'name': 'Tanger Med',    'country': 'MA', 'region': 'europe',
     'bbox': [-5.52, 35.875, -5.485, 35.895], 'capacity_teu': 7_200, 'basin_ratio': 0.60, 'basin_area_km2': 0.6},
    # ── Amériques ─────────────────────────────────────────────────────
    {'code': 'USLAX', 'name': 'Los Angeles/Long Beach', 'country': 'US', 'region': 'ameriques',
     'bbox': [-118.27, 33.735, -118.22, 33.765], 'capacity_teu': 17_200, 'basin_ratio': 0.50, 'basin_area_km2': 2.0},
    # Terminal à conteneurs de Barbours Cut (Morgan's Point). L'ancienne bbox
    # [-94.99, 29.725, -94.955, 29.755] visait le secteur de Baytown (raffinerie).
    {'code': 'USHOU', 'name': 'Houston',       'country': 'US', 'region': 'ameriques',
     'bbox': [-95.01, 29.67, -94.975, 29.695], 'capacity_teu': 4_000, 'basin_ratio': 0.45, 'basin_area_km2': 0.8,
     'bbox_review': True},
    {'code': 'BRSSZ', 'name': 'Santos',        'country': 'BR', 'region': 'ameriques',
     'bbox': [-46.34, -23.965, -46.305, -23.94], 'capacity_teu': 4_800, 'basin_ratio': 0.50, 'basin_area_km2': 0.7},
    {'code': 'PACLN', 'name': 'Colón',         'country': 'PA', 'region': 'ameriques',
     'bbox': [-79.91, 9.355, -79.88, 9.38], 'capacity_teu': 5_000, 'basin_ratio': 0.70, 'basin_area_km2': 0.6},
    # ── Moyen-Orient ──────────────────────────────────────────────────
    {'code': 'AEJEA', 'name': 'Jebel Ali',     'country': 'AE', 'region': 'mena',
     'bbox': [55.03, 24.98, 55.08, 25.02], 'capacity_teu': 14_000, 'basin_ratio': 0.55, 'basin_area_km2': 2.0},
    {'code': 'AEKHL', 'name': 'Khalifa',       'country': 'AE', 'region': 'mena',
     'bbox': [54.64, 24.80, 54.67, 24.835], 'capacity_teu': 5_000, 'basin_ratio': 0.35, 'basin_area_km2': 0.8},
    # ── Afrique ───────────────────────────────────────────────────────
    {'code': 'ZADUR', 'name': 'Durban',        'country': 'ZA', 'region': 'afrique',
     'bbox': [31.02, -29.89, 31.05, -29.865], 'capacity_teu': 2_800, 'basin_ratio': 0.70, 'basin_area_km2': 0.6},
    # Terminal à conteneurs de Doraleh. L'ancienne bbox [43.13, 11.59, 43.16, 11.615]
    # visait l'ancien port (marchandises diverses).
    {'code': 'DJJIB', 'name': 'Djibouti',      'country': 'DJ', 'region': 'afrique',
     'bbox': [43.06, 11.58, 43.10, 11.61], 'capacity_teu': 1_200, 'basin_ratio': 0.50, 'basin_area_km2': 0.4,
     'bbox_review': True},
    # ── Méditerranée orientale ────────────────────────────────────────
    # Haïfa (port historique et Bayport), ajouté le 02/11/2026 (décision de l'auteur). Emprise candidate contrôlée par
    # l'essai du 02/11/2026 (44 % d'eau, 5 005 pixels de postes réels, radar mesuré). Capacité non sourcée : le port est
    # mesuré et publié, mais n'entre pas dans l'indice pondéré tant qu'elle ne l'est pas.
    {'code': 'ILHFA', 'name': 'Haïfa',         'country': 'IL', 'region': 'mena',
     'bbox': [34.98, 32.80, 35.06, 32.84], 'capacity_teu': None, 'basin_ratio': 0.45, 'basin_area_km2': None,
     'bbox_review': True},
]

# Index par code
_PORT_BY_CODE = {p['code']: p for p in STRATEGIC_PORTS}


# ═══════════════════════════════════════════════════════════════════════════
# COUCHES SATELLITE — SWIR prioritaire (meilleur contraste eau/métal)
# ═══════════════════════════════════════════════════════════════════════════
# SWIR (B11/B12) : eau = quasi-noir, métal = blanc → contraste binaire idéal
#   + quotidien, perce partiellement les nuages
# TRUE_COLOR (10m) : fallback visuel, moins contrasté
# FALSE_COLOR (B08 NIR) : eau absorbe NIR, navires le réfléchissent
# MOISTURE_INDEX (B8A-B11)/(B8A+B11) : eau = clair (valeurs élevées),
#   sable/terre = sombre → masque eau/terre fiable pour ports désertiques

LAYER_PROFILES = {
    'SWIR': {
        'wms_layer': 'SWIR',
        'water_threshold': 30,       # eau absorbe quasi-totalement le SWIR → très noir
        'cloud_threshold': 180,      # nuages moins brillants en SWIR
        'cloud_max_pct': 85,         # SWIR tolère plus de nuages (perce partiellement)
        'label': 'Infrarouge SWIR',
    },
    'MOISTURE_INDEX': {
        'wms_layer': 'MOISTURE_INDEX',
        'water_threshold': 140,      # eau apparait claire dans MOISTURE_INDEX (>140/255)
        'cloud_threshold': 240,
        'cloud_max_pct': 80,
        'label': 'Moisture Index (B8A/B11)',
    },
    'FALSE_COLOR': {
        'wms_layer': 'FALSE_COLOR',
        'water_threshold': 45,       # eau très sombre en NIR
        'cloud_threshold': 200,
        'cloud_max_pct': 75,
        'label': 'Fausses couleurs NIR',
    },
    'TRUE_COLOR': {
        'wms_layer': 'TRUE_COLOR',
        'water_threshold': 70,
        'cloud_threshold': 220,
        'cloud_max_pct': 65,
        'label': 'Visible RGB',
    },
}

# SWIR d'abord : contraste eau/métal maximal, quotidien
LAYER_PRIORITY = ['SWIR', 'FALSE_COLOR', 'TRUE_COLOR']

# Résolution d'acquisition (pixels) — zoom max pour meilleure discrimination
WMS_WIDTH = 1024

# Sentinel-2 ne repasse que tous les 2 à 5 jours selon la latitude : demander
# l'image du jour même renvoyait une image vide la plupart des jours (lue comme
# « 100 % d'eau », donc 0 % d'occupation). On prend la plus récente des N derniers jours.
ACQUISITION_WINDOW_DAYS = 10
MAX_SCENE_CLOUD_PCT = 60       # couverture nuageuse max de la scène (filtre catalogue)
NODATA_MAX_FRACTION = 0.5      # au-delà : pas d'acquisition exploitable


# ═══════════════════════════════════════════════════════════════════════════
# ANALYSE D'IMAGE — seuillage géométrique simple
# ═══════════════════════════════════════════════════════════════════════════

def _time_window(days: int = ACQUISITION_WINDOW_DAYS) -> str:
    end = datetime.utcnow()
    return f"{(end - timedelta(days=days)).strftime('%Y-%m-%d')}/{end.strftime('%Y-%m-%d')}"


def _fetch_wms_image(port: Dict, token: str, layer: str, width: int = 512,
                     bbox: Optional[List[float]] = None, days: int = ACQUISITION_WINDOW_DAYS,
                     max_cloud: int = MAX_SCENE_CLOUD_PCT) -> Optional[bytes]:
    """Récupère un snapshot WMS Sentinel-2 (scène la plus récente de la fenêtre).
    PNG transparent : les zones sans acquisition ont un alpha nul (voir _nodata_mask)."""
    instance_id = (os.getenv('COPERNICUS_WMS_INSTANCE_ID') or '').strip()
    if not instance_id:                     # aucune valeur par défaut dans le code (Q14 de l'audit satellite)
        logger.warning('[PORT] instance Copernicus absente (COPERNICUS_WMS_INSTANCE_ID) : aucune image demandée')
        return None
    bbox = bbox or port['bbox']

    lon_range = bbox[2] - bbox[0]
    lat_range = bbox[3] - bbox[1]
    lat_mid = (bbox[1] + bbox[3]) / 2
    cos_lat = math.cos(math.radians(lat_mid))
    aspect = (lat_range) / (lon_range * cos_lat) if lon_range > 0 else 1.0
    height = int(width * aspect)

    url = f"https://sh.dataspace.copernicus.eu/ogc/wms/{instance_id}"
    params = {
        'SERVICE': 'WMS',
        'VERSION': '1.3.0',
        'REQUEST': 'GetMap',
        'LAYERS': layer,
        'CRS': 'EPSG:4326',
        'BBOX': f"{bbox[1]},{bbox[0]},{bbox[3]},{bbox[2]}",
        'WIDTH': width,
        'HEIGHT': height,
        'FORMAT': 'image/png',
        'TRANSPARENT': 'TRUE',
        'TIME': _time_window(days),
        'PRIORITY': 'mostRecent',
        'MAXCC': max_cloud,
    }
    headers = {'Authorization': f'Bearer {token}'}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=30)
        if resp.status_code == 200 and resp.headers.get('content-type', '').startswith('image'):
            return resp.content
        logger.warning("[PORT] WMS %s/%s: HTTP %s", port['code'], layer, resp.status_code)
        return None
    except Exception as e:
        logger.warning("[PORT] WMS %s/%s: %s", port['code'], layer, e)
        return None


def fetch_port_snapshot(port: Dict, token: str, width: int = None) -> Tuple[Optional[bytes], str]:
    """Récupère un snapshot satellite avec fallback multi-couches.

    Priorité : SWIR (meilleur contraste eau/métal, quotidien) → FALSE_COLOR → TRUE_COLOR.
    Résolution par défaut : WMS_WIDTH (1024px) pour zoom max.
    Retourne (image_bytes, layer_used) ou (None, '').
    """
    if width is None:
        width = WMS_WIDTH

    for layer_key in LAYER_PRIORITY:
        profile = LAYER_PROFILES[layer_key]
        img_bytes = _fetch_wms_image(port, token, profile['wms_layer'], width)
        if not img_bytes:
            continue

        # Vérification rapide de la couverture nuageuse avant analyse complète
        cloud_pct = _quick_cloud_check(img_bytes, profile['cloud_threshold'])
        if cloud_pct <= profile['cloud_max_pct']:
            logger.info("[PORT] %s: couche %s retenue (nuages %.0f%%)",
                        port['code'], layer_key, cloud_pct)
            return img_bytes, layer_key

        logger.info("[PORT] %s: %s rejeté (nuages %.0f%% > seuil %d%%), fallback...",
                    port['code'], layer_key, cloud_pct, profile['cloud_max_pct'])

    # Aucune couche exploitable — retourner SWIR quand même (meilleur effort)
    img_bytes = _fetch_wms_image(port, token, 'SWIR', width)
    return img_bytes, 'SWIR'


def fetch_dual_band_snapshot(port: Dict, token: str, width: int = None
                             ) -> Tuple[Optional[bytes], Optional[bytes], str]:
    """Compat wrapper — appelle fetch_multi_band_snapshot, ignore moisture."""
    primary, nir, _moisture, layer = fetch_multi_band_snapshot(port, token, width)
    return primary, nir, layer


def fetch_multi_band_snapshot(port: Dict, token: str, width: int = None
                              ) -> Tuple[Optional[bytes], Optional[bytes], Optional[bytes], str]:
    """Récupère SWIR + MOISTURE_INDEX + NIR pour discrimination croisée eau/sable/métal.

    Bandes acquises (3 appels WMS max) :
      - SWIR (1.6-2.2 um) : eau=noir, sable=clair, metal=tres clair → image primaire
      - MOISTURE_INDEX (B8A-B11)/(B8A+B11) : eau=clair, sable=sombre → masque eau/terre
      - NIR (B08, FALSE_COLOR) : fallback discrimination si MOISTURE_INDEX absent

    Le MOISTURE_INDEX resout le probleme des ports desertiques (Khalifa, Jebel Ali)
    ou le sable de remblai a une signature SWIR identique au metal des navires.

    Retourne (primary_bytes, nir_bytes, moisture_bytes, layer_key).
    """
    if width is None:
        width = WMS_WIDTH

    swir_bytes = _fetch_wms_image(port, token, 'SWIR', width)
    if swir_bytes:
        cloud_pct = _quick_cloud_check(swir_bytes, LAYER_PROFILES['SWIR']['cloud_threshold'])
        if cloud_pct <= LAYER_PROFILES['SWIR']['cloud_max_pct']:
            # SWIR exploitable — acquérir MOISTURE_INDEX (masque eau/terre)
            moisture_bytes = _fetch_wms_image(port, token, 'MOISTURE_INDEX', width)
            if moisture_bytes:
                logger.info("[PORT] %s: tri-band SWIR+MOISTURE acquis", port['code'])
            # NIR en fallback si MOISTURE_INDEX échoue
            nir_bytes = None
            if not moisture_bytes:
                nir_bytes = _fetch_wms_image(port, token, 'FALSE_COLOR', width)
                if nir_bytes:
                    logger.info("[PORT] %s: dual-band SWIR+NIR acquis (fallback)", port['code'])
            return swir_bytes, nir_bytes, moisture_bytes, 'SWIR'

    # Fallback single-band (SWIR trop nuageux ou indisponible)
    img, layer = fetch_port_snapshot(port, token, width)
    return img, None, None, layer


def _otsu_threshold(brightness, cloud_threshold: int, fallback: int = 30) -> int:
    """Seuil adaptatif Otsu — trouve la frontiere eau/objet dans l'histogramme.

    Minimise la variance intra-classe sur les pixels non-nuageux.
    Retourne le seuil optimal entre 10 et cloud_threshold-20.
    """
    import numpy as np
    # Exclure les nuages de l'analyse
    valid = brightness[brightness <= cloud_threshold].flatten()
    if len(valid) < 100:
        return fallback

    total = len(valid)
    best_t = fallback
    best_score = float('inf')

    # Plafonner Otsu a 3x le seuil statique — evite que sable/sediments
    # poussent le seuil a 130+ et classent tout en "eau" (→ 0% occupancy)
    otsu_cap = min(int(cloud_threshold - 20), fallback * 3)
    lo, hi = max(10, int(valid.min())), min(otsu_cap, int(valid.max()))
    for t in range(lo, hi, 2):
        below = valid[valid < t]
        above = valid[valid >= t]
        if len(below) < total * 0.005 or len(above) < total * 0.005:
            continue
        w0 = len(below) / total
        w1 = len(above) / total
        score = w0 * below.var() + w1 * above.var()
        if score < best_score:
            best_score = score
            best_t = t

    return best_t


def _nodata_mask(image_bytes: bytes):
    """Pixels sans acquisition : alpha nul (PNG transparent) ou noir absolu."""
    from PIL import Image
    import numpy as np
    img = Image.open(BytesIO(image_bytes))
    if img.mode in ('RGBA', 'LA') or 'transparency' in img.info:
        alpha = np.array(img.convert('RGBA'))[:, :, 3]
        return alpha == 0
    rgb = np.array(img.convert('RGB'))
    return (rgb == 0).all(axis=2)


def _quick_cloud_check(image_bytes: bytes, cloud_threshold: int) -> float:
    """Estimation rapide du % de nuages dans une image."""
    try:
        from PIL import Image
        import numpy as np
        img = Image.open(BytesIO(image_bytes)).convert('RGB')
        arr = np.array(img, dtype=np.float32)
        brightness = arr.mean(axis=2)
        cloud_pct = (brightness > cloud_threshold).sum() / brightness.size * 100
        return cloud_pct
    except Exception:
        return 0.0


def analyze_occupancy(image_bytes: bytes, port: Dict, layer_key: str = 'SWIR',
                      nir_image_bytes: bytes = None,
                      moisture_image_bytes: bytes = None) -> Dict:
    """Analyse le taux d'occupation d'un port par différenciation géométrique.

    Principe (optimisé SWIR) :
      - En SWIR, l'eau absorbe l'infrarouge → pixels très sombres (< water_threshold)
      - Le métal des navires réfléchit l'IR → pixels clairs (> water_threshold)
      - La terre/quais ont une signature intermédiaire stable
      - On mesure la surface "non-eau" dans la zone d'eau attendue (basin_ratio)
      - Le ratio est calibré par la surface géométrique connue du bassin

    Méthode en 4 étapes :
      1. Classifier chaque pixel : eau / objet / nuage
      2. Compensation du biais nuageux : quand la couverture nuageuse dépasse
         15%, les nuages masquent préférentiellement les structures terrestres
         (quais, grues, bâtiments surélevés), gonflant artificiellement la
         proportion d'eau visible. Le basin_ratio attendu est re-normalisé
         en estimant que ~60% des pixels masqués sont de la terre.
      3. Calculer le déficit d'eau pure vs la surface attendue (= navires)
      4. Estimer le nombre de navires via la surface occupée et la taille
         moyenne d'un porte-conteneurs (~350m × 50m ≈ 0.0175 km²)
    """
    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        logger.error("[PORT] PIL ou numpy non disponible")
        return {'occupancy': None, 'error': 'missing_deps'}

    profile = LAYER_PROFILES.get(layer_key, LAYER_PROFILES['SWIR'])

    img = Image.open(BytesIO(image_bytes)).convert('RGB')
    arr = np.array(img, dtype=np.float32)

    # Luminosité moyenne par pixel (average RGB → grayscale)
    brightness = arr.mean(axis=2)

    h, w = brightness.shape
    total_pixels = h * w

    # ── Pas d'acquisition dans la fenêtre (ou bord de fauchée) ────────
    # Une image vide était lue comme 100 % d'eau, donc 0 % d'occupation.
    try:
        nodata_mask = _nodata_mask(image_bytes)
        if nodata_mask.shape != brightness.shape:
            nodata_mask = np.zeros_like(brightness, dtype=bool)
    except Exception:
        nodata_mask = np.zeros_like(brightness, dtype=bool)
    nodata_fraction = float(nodata_mask.sum()) / max(total_pixels, 1)
    if nodata_fraction > NODATA_MAX_FRACTION:
        return {
            'occupancy': None,
            'error': 'no_acquisition',
            'nodata_pct': round(nodata_fraction * 100, 1),
            'layer': profile['label'],
        }

    static_water_threshold = profile['water_threshold']
    cloud_threshold = profile['cloud_threshold']

    # Seuil adaptatif Otsu — remplace le seuil fixe (30) qui saturait
    # les ports dont l'eau SWIR a une luminosite > 30 (sediments, fond peu profond)
    water_threshold = _otsu_threshold(brightness[~nodata_mask], cloud_threshold,
                                      fallback=static_water_threshold)

    cloud_mask = brightness > cloud_threshold       # nuages (très clair)

    # ── Bande de brume — extension du masque nuageux ─────────────────
    # Quand >10% de nuages détectés, les brumes semi-transparentes (entre
    # 75% et 100% du seuil nuages) gonflent artificiellement les "objets".
    # On les exclut du calcul eau/objet.
    cloud_fraction = cloud_mask.sum() / total_pixels
    if cloud_fraction > 0.20:
        haze_floor = int(cloud_threshold * 0.75)
        haze_mask = (brightness > haze_floor) & ~cloud_mask
        cloud_mask = cloud_mask | haze_mask
        logger.info("[PORT] %s: haze band %d-%d applied, masked %.1f%%",
                    port['code'], haze_floor, cloud_threshold,
                    cloud_mask.sum() / total_pixels * 100)

    # ── Methode "negatif" (percentile) ────────────────────────────────
    # Si Otsu retombe sur le fallback, la distribution est trop asymetrique
    # (ex: port desertique ou l'eau est une minorite de pixels tres sombres).
    # On utilise alors le basin_ratio comme guide : les X% pixels les plus
    # sombres (hors nuages) = zone eau attendue. Le seuil = percentile
    # correspondant + marge. Comme un negatif photo : on connait la forme
    # du bassin, on cherche ce qui l'obstrue.
    basin_ratio = port.get('basin_ratio', 0.50)
    if water_threshold == static_water_threshold:
        import numpy as np
        non_cloud = brightness[~cloud_mask & ~nodata_mask].flatten()
        if len(non_cloud) > 100:
            water_percentile = np.percentile(non_cloud, basin_ratio * 100)
            # Seuil = percentile eau + 15% de marge (navires juste au-dessus)
            water_threshold = int(min(water_percentile * 1.15, cloud_threshold - 20))
            water_threshold = max(water_threshold, 10)

    # Classification par seuillage adaptatif
    water_mask = (brightness < water_threshold) & ~nodata_mask   # eau pure (sombre)
    object_mask = ~water_mask & ~cloud_mask & ~nodata_mask        # tout le reste (navires + terre)

    # ── Discrimination eau/terre par MOISTURE_INDEX ─────────────────────
    # MOISTURE_INDEX = (B8A - B11) / (B8A + B11), rendu en PNG par Copernicus :
    #   eau     → valeurs élevées (pixels clairs, >120 en moyenne RGB)
    #   sable   → valeurs basses (pixels sombres, <80)
    #   métal   → valeurs intermédiaires (~80-140)
    #
    # Approche "zone d'eau" : MOISTURE définit OÙ est l'eau (pixels clairs).
    # Les objets SWIR ne sont comptés QUE s'ils sont dans cette zone d'eau
    # (navires = bright SWIR sur eau). Tout objet SWIR HORS de la zone = sable.
    # La zone est dilatée de 3 pixels (~30m) pour couvrir les navires dont la
    # surface métallique a un MOISTURE_INDEX bas (métal sec).
    sand_excluded_pct = 0.0
    moisture_used = False
    if moisture_image_bytes is not None:
        try:
            moist_img = Image.open(BytesIO(moisture_image_bytes)).convert('RGB')
            moist_arr = np.array(moist_img, dtype=np.float32)
            moist_brightness = moist_arr.mean(axis=2)

            if moist_brightness.shape == brightness.shape:
                # Seuil Otsu sur MOISTURE pour séparer eau (clair) de terre (sombre)
                moist_water_t = _otsu_threshold(moist_brightness, 240, fallback=120)
                moist_water_t = max(moist_water_t, 80)

                moisture_water_zone = moist_brightness > moist_water_t

                # Dilater la zone d'eau de 3px (~30m à 10m/px Sentinel-2)
                # pour inclure les navires dont le métal a un MOISTURE bas
                try:
                    from scipy.ndimage import binary_dilation
                    water_zone_dilated = binary_dilation(moisture_water_zone, iterations=3)
                except ImportError:
                    # Fallback numpy : dilatation manuelle par shift
                    water_zone_dilated = moisture_water_zone.copy()
                    for _ in range(3):
                        padded = np.pad(water_zone_dilated, 1, mode='edge')
                        water_zone_dilated = (
                            padded[:-2, 1:-1] | padded[2:, 1:-1] |
                            padded[1:-1, :-2] | padded[1:-1, 2:] |
                            water_zone_dilated
                        )

                # Objets hors zone d'eau = terre/sable (pas des navires)
                sand_mask = object_mask & ~water_zone_dilated & ~cloud_mask
                sand_excluded_pct = round(sand_mask.sum() / max(total_pixels, 1) * 100, 1)

                if sand_excluded_pct > 0.5:
                    object_mask = object_mask & ~sand_mask
                    logger.info("[PORT] %s: MOISTURE zone — %.1f%% land excluded (water_t=%d)",
                                port['code'], sand_excluded_pct, moist_water_t)

                moisture_used = True
                logger.info("[PORT] %s: MOISTURE water_t=%d, water_zone=%.1f%%, dilated=%.1f%%",
                            port['code'], moist_water_t,
                            moisture_water_zone.sum() / total_pixels * 100,
                            water_zone_dilated.sum() / total_pixels * 100)
            else:
                logger.warning("[PORT] %s: MOISTURE size mismatch %s vs %s",
                               port['code'], moist_brightness.shape, brightness.shape)
        except Exception as e:
            logger.warning("[PORT] %s: MOISTURE analysis failed: %s", port['code'], e)

    # ── Fallback : discrimination SWIR × NIR ─────────────────────────
    # Si MOISTURE_INDEX absent, utiliser NIR (B08) comme avant.
    # Moins fiable pour les ports désertiques mais mieux que rien.
    if not moisture_used and nir_image_bytes is not None:
        try:
            nir_img = Image.open(BytesIO(nir_image_bytes)).convert('RGB')
            nir_arr = np.array(nir_img, dtype=np.float32)
            nir_channel = nir_arr[:, :, 0]  # Red channel of FALSE_COLOR = B08 (NIR)

            if nir_channel.shape == brightness.shape:
                nir_confirm = int(LAYER_PROFILES['FALSE_COLOR']['water_threshold'] * 1.4)
                sand_mask = object_mask & (nir_channel < nir_confirm) & ~cloud_mask
                nir_sand_pct = round(sand_mask.sum() / max(total_pixels, 1) * 100, 1)

                if nir_sand_pct > 1.0:
                    object_mask = object_mask & ~sand_mask
                    sand_excluded_pct = nir_sand_pct
                    logger.info("[PORT] %s: NIR cross-band — %.1f%% sand/land excluded",
                                port['code'], sand_excluded_pct)
            else:
                logger.warning("[PORT] %s: NIR size mismatch %s vs %s",
                               port['code'], nir_channel.shape, brightness.shape)
        except Exception as e:
            logger.warning("[PORT] %s: NIR analysis failed, SWIR-only: %s", port['code'], e)

    # Rejet si trop de nuages (les pixels sans données ne comptent pas comme valides)
    valid_pixels = total_pixels - (cloud_mask | nodata_mask).sum()
    if valid_pixels < total_pixels * 0.3:
        return {
            'occupancy': None,
            'cloud_pct': round(cloud_mask.sum() / total_pixels * 100, 1),
            'error': 'cloud_cover',
            'layer': profile['label'],
        }

    # ── Méthode par déficit d'eau ──────────────────────────────────────
    # On s'attend à basin_ratio % de pixels eau dans l'image (zone d'eau du port).
    # Si on en observe moins, la différence = surface d'eau couverte par des navires.
    water_ratio = water_mask.sum() / max(valid_pixels, 1)
    expected_water = basin_ratio

    # ── Compensation nuageuse ─────────────────────────────────────────
    # Quand cloud_pct > 15%, les nuages masquent préférentiellement la terre
    # (quais, grues, bâtiments sont surélevés → captent les nuages bas).
    # Les pixels valides restants sur-représentent l'eau → water_ratio gonfle.
    # On ajuste expected_water à la hausse pour compenser ce biais.
    # Facteur empirique : 60% du cloud_fraction est terre masquée (pas eau).
    if cloud_fraction > 0.15:
        land_ratio = 1.0 - basin_ratio
        # Fraction de terre masquée par les nuages (hypothèse : 60% terre, 40% eau)
        masked_land_frac = cloud_fraction * 0.60
        # La terre visible restante est réduite → l'eau visible est sur-représentée
        visible_land = max(0.01, land_ratio - masked_land_frac)
        visible_total = expected_water + visible_land
        expected_water = expected_water / visible_total  # re-normalise
        logger.info("[PORT] %s: cloud compensation — basin_ratio=%.2f -> expected_water=%.2f (cloud=%.1f%%)",
                    port['code'], basin_ratio, expected_water, cloud_fraction * 100)

    water_deficit = max(0.0, expected_water - water_ratio)

    if expected_water > 0:
        basin_occupancy = water_deficit / expected_water
    else:
        basin_occupancy = 0.0

    basin_occupancy = max(0.0, min(1.0, basin_occupancy))

    # ── Calibration géométrique par TEU ────────────────────────────────
    # Surface d'eau du bassin = bbox_area × basin_ratio
    # Surface occupée par navires ≈ basin_area × occupancy
    # Un grand porte-conteneurs ≈ 400m × 60m = 0.024 km²
    # Capacité : ~20 000 TEU par navire de cette taille
    basin_area_km2 = port.get('basin_area_km2', 1.0)
    occupied_area_km2 = basin_area_km2 * basin_occupancy
    avg_ship_footprint_km2 = 0.020  # porte-conteneurs moyen
    estimated_ships = occupied_area_km2 / avg_ship_footprint_km2 if avg_ship_footprint_km2 > 0 else 0

    # Capacité d'accueil simultanée ≈ longueur quais / 350m
    # Approximation : capacité TEU annuelle / 2000 rotations ≈ navires simultanés max
    capacity_teu = port.get('capacity_teu', 10_000)
    # Un port de 15M TEU/an avec ~250 jours ouvrés × 2 marées = 500 slots/an par poste
    # Nombre de postes ≈ capacity / 20000 TEU par navire / 25 rotations/an
    max_berths = max(3, capacity_teu / (20_000 * 25 / 1000))
    berth_utilization = min(1.0, estimated_ships / max_berths) if max_berths > 0 else 0

    # ── Plausibility cap ──────────────────────────────────────────────
    # Aucun port ne dépasse ~75% de remplissage réel (manoeuvre nécessaire).
    # Si ships estimés > 2× postes, l'image est contaminée (nuages/terre).
    degraded = False
    if estimated_ships > max_berths * 2 and max_berths >= 3:
        logger.warning("[PORT] %s: %.0f ships > 2x%.0f berths — capped",
                       port['code'], estimated_ships, max_berths)
        basin_occupancy = min(basin_occupancy, 0.75)
        occupied_area_km2 = basin_area_km2 * basin_occupancy
        estimated_ships = occupied_area_km2 / avg_ship_footprint_km2
        berth_utilization = min(1.0, estimated_ships / max_berths)
        degraded = True

    # ── Contamination terrestre ───────────────────────────────────────
    # Si eau observée < 15% de l'eau attendue, le bbox capture trop de terre.
    if water_ratio < expected_water * 0.15 and expected_water > 0.10:
        logger.warning("[PORT] %s: water %.1f%% << expected %.1f%% — land contamination",
                       port['code'], water_ratio * 100, expected_water * 100)
        basin_occupancy = min(basin_occupancy, 0.60)
        degraded = True

    # Score final = moyenne pondérée du déficit d'eau (70%) et utilisation quais (30%)
    final_occupancy = basin_occupancy * 0.7 + berth_utilization * 0.3
    final_occupancy = max(0.0, min(1.0, final_occupancy))

    # ── Brightness stats pour debug ────────────────────────────────────
    # Zone d'eau : brightness des pixels classés "eau"
    water_brightness = brightness[water_mask].mean() if water_mask.any() else 0
    object_brightness = brightness[object_mask].mean() if object_mask.any() else 0

    return {
        'occupancy': round(final_occupancy * 100, 1),
        'basin_occupancy_pct': round(basin_occupancy * 100, 1),
        'berth_utilization_pct': round(berth_utilization * 100, 1),
        'estimated_ships': round(estimated_ships, 1),
        'max_berths': round(max_berths, 1),
        'water_ratio': round(water_ratio * 100, 1),
        'expected_water': round(expected_water * 100, 1),
        'water_deficit_pct': round(water_deficit * 100, 1),
        'object_ratio': round(object_mask.sum() / max(valid_pixels, 1) * 100, 1),
        'cloud_pct': round(cloud_mask.sum() / total_pixels * 100, 1),
        'avg_water_brightness': round(float(water_brightness), 1),
        'avg_object_brightness': round(float(object_brightness), 1),
        'water_threshold_used': water_threshold,
        'image_size': [w, h],
        'layer': profile['label'],
        'degraded': degraded,
        'sand_excluded_pct': sand_excluded_pct,
        'discrimination': 'MOISTURE' if moisture_used else ('NIR' if nir_image_bytes else 'none'),
        'nodata_pct': round(nodata_fraction * 100, 1),
        'window_days': ACQUISITION_WINDOW_DAYS,
    }


def _weighted(values: Dict[str, float]) -> Dict:
    weighted_sum = total_weight = 0.0
    by_region = {}
    for code, occ in values.items():
        port = _PORT_BY_CODE.get(code) or {}
        weight = port['capacity_teu'] / 1000                      # poids en millions de TEU
        weighted_sum += occ * weight
        total_weight += weight
        region = by_region.setdefault(port.get('region', 'autre'), {'sum': 0.0, 'weight': 0.0})
        region['sum'] += occ * weight
        region['weight'] += weight
    return {
        'global_index': round(weighted_sum / total_weight, 1) if total_weight else None,
        'regional': {r: round(v['sum'] / v['weight'], 1) for r, v in by_region.items() if v['weight']},
    }


def compute_port_activity_index(occupancies: Dict[str, Dict]) -> Dict:
    """Indice global d'activité portuaire, pondéré par la capacité TEU (méthode en cours du moteur, `METHOD`).

    N'y entrent que les ports mesurés par le radar et dont la capacité est sourcée : ni l'optique en validation, ni
    l'estimation d'un port par ses passages connus (`estimate`), ni un compte AIS, ni un port sans capacité sourcée
    (Haïfa). Aucun port mesuré : indice absent (None), jamais 0. L'indice de l'ancienne méthode est publié à côté pendant la comparaison."""
    from Flask.modules.satellite.port_engine import METHOD

    def has_weight(code):
        return isinstance((_PORT_BY_CODE.get(code) or {}).get('capacity_teu'), (int, float))

    current = {c: d['occupancy'] for c, d in occupancies.items()
               if d.get('method') == 'sar' and d.get('occupancy') is not None and has_weight(c)}
    legacy = {c: (d.get('legacy') or {}).get('occupancy') for c, d in occupancies.items()}
    legacy = {c: v for c, v in legacy.items() if v is not None and has_weight(c)}
    out = _weighted(current)
    old = _weighted(legacy)
    return {
        **out,
        'method': METHOD,
        'ports_measured': len(current),
        'ports_in_index': sorted(current),
        'ports_no_radar': sorted(c for c, d in occupancies.items() if d.get('occupancy') is None),
        'ports_clouded': sum(1 for d in occupancies.values() if d.get('error') == 'cloud_cover'),
        'ports_no_image': sum(1 for d in occupancies.values() if d.get('error') == 'no_acquisition'),
        'legacy_global_index': old['global_index'],
        'legacy_regional': old['regional'],
    }


def _parse_at(at) -> Optional[datetime]:
    """Instant ISO du moteur ou du serveur (« …Z » ou sans fuseau, en UTC), sans fuseau ; None s'il est illisible."""
    try:
        t = datetime.fromisoformat(str(at).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return t.replace(tzinfo=None) - (t.utcoffset() or timedelta(0)) if t.tzinfo else t


# ── Passages connus d'un port, estimation et écart (audit satellite, PR S6 ; décision de l'auteur du 08/12/2026) ──────
# Un port sans mesure sur la fenêtre s'estime par la moyenne de ses propres passages radar connus les plus récents,
# jamais par un autre port ; un port mesuré porte l'écart de sa mesure à la moyenne de ses passages précédents (lecture
# des variations des flux logistiques). Un passage est une acquisition datée : l'historique quotidien le répète tant que
# la fenêtre de 7 jours le garde, il n'y compte qu'une fois. Estimation et écart sont publiés à part : ni la valeur
# publiée (`occupancy`), ni l'indice, ni la tension du fret, ni l'Oracle ne les lisent.
RECENT_PASSES = 4          # passages les plus récents retenus (deux cycles de Sentinel-1 pour un port vu deux fois par cycle)
MIN_PASSES = 3             # en dessous : ni estimation ni écart, le nombre de passages est dit
PASS_MAX_AGE_DAYS = 90     # au-delà, un passage ne décrit plus l'état du port (durée de l'historique)


def _pass_of(data) -> Optional[Tuple[str, float]]:
    """Passage radar d'un port au balayage : la mesure de la fenêtre, sinon le dernier passage du cycle (S4)."""
    if not isinstance(data, dict):
        return None
    if data.get('method') == 'sar' and data.get('occupancy') is not None and data.get('acquired_at'):
        return data['acquired_at'], float(data['occupancy'])
    cycle = data.get('last_cycle') or {}
    if cycle.get('occupancy') is not None and cycle.get('acquired_at'):
        return cycle['acquired_at'], float(cycle['occupancy'])
    return None


def history_passes(occupancies: Dict[str, Dict]) -> Dict[str, Dict]:
    """Passages du balayage, pour l'historique : {code: {'at': date d'acquisition, 'occupancy': valeur}}."""
    out = {}
    for code, data in occupancies.items():
        p = _pass_of(data)
        if p:
            out[code] = {'at': p[0], 'occupancy': p[1]}
    return out


def known_passes(history: Optional[list], code: str, method: str) -> Dict[str, float]:
    """Passages distincts d'un port dans l'historique, par date d'acquisition, pour les relevés de la méthode donnée
    (les relevés antérieurs à S6 n'en portent pas : l'estimation part des passages enregistrés depuis)."""
    out = {}
    for h in history or []:
        if not isinstance(h, dict) or h.get('method') != method:
            continue
        p = (h.get('passes') or {}).get(code)
        if isinstance(p, dict) and p.get('at') and isinstance(p.get('occupancy'), (int, float)):
            out[p['at']] = float(p['occupancy'])
    return out


def recent_mean(passes: Dict[str, float], now: datetime, before: Optional[datetime] = None) -> Dict:
    """Moyenne des RECENT_PASSES passages les plus récents (antérieurs à `before` s'il est donné), de moins de
    PASS_MAX_AGE_DAYS : {'value', 'low', 'high', 'n', 'from', 'to'} ; {'n': k} seulement s'il y en a moins de
    MIN_PASSES. Les bornes sont le plus bas et le plus haut des passages retenus."""
    horizon = now - timedelta(days=PASS_MAX_AGE_DAYS)
    dated = []
    for at, occ in passes.items():
        t = _parse_at(at)
        if t is None or t < horizon or (before is not None and t >= before):
            continue
        dated.append((t, at, occ))
    kept = sorted(dated, reverse=True)[:RECENT_PASSES]
    if len(kept) < MIN_PASSES:
        return {'n': len(kept)}
    values = [occ for _, _, occ in kept]
    return {'value': round(sum(values) / len(values), 1), 'low': min(values), 'high': max(values), 'n': len(kept),
            'from': kept[-1][1], 'to': kept[0][1]}


def apply_recent_estimates(occupancies: Dict[str, Dict], history: Optional[list], now: datetime) -> Dict[str, Dict]:
    """Ajoute à chaque port son écart à ses passages précédents (port mesuré) ou son estimation par ses passages connus
    (port sans mesure), ou la raison de leur absence. Ne change jamais `occupancy` ni `method`."""
    from Flask.modules.satellite.port_engine import METHOD
    for code, data in occupancies.items():
        if not isinstance(data, dict):
            continue
        passes = known_passes(history, code, METHOD)
        current = _pass_of(data)
        if data.get('method') == 'sar' and data.get('occupancy') is not None:
            t = _parse_at(current[0]) if current else None
            base = recent_mean(passes, now, before=t) if t is not None else {'n': 0}
            if 'value' in base:
                data['variation'] = {'points': round(float(data['occupancy']) - base['value'], 1),
                                     'baseline': base['value'], 'low': base['low'], 'high': base['high'],
                                     'n': base['n'], 'from': base['from'], 'to': base['to']}
            else:
                data.update(variation=None, variation_passes=base['n'],
                            variation_reason='too_few_passes' if t is not None else 'undated_measurement')
        else:
            if current:
                passes[current[0]] = current[1]
            est = recent_mean(passes, now)
            if 'value' in est:
                data['estimate'] = dict(est, method='mean_of_recent_passes')
            else:
                data.update(estimate=None, estimate_reason='too_few_passes', estimate_passes=est['n'])
    return occupancies


# ── Comptes AIS des ports (audit satellite, § 7.4 ; PR S6) ──────────────────────────────────────────────────────────
# Navires déclarés par AIS dans la zone de chaque port : une mesure d'une autre nature que le radar, publiée à part,
# jamais convertie en occupation ni fusionnée. Un port sans position reçue n'a pas de compte (absent, avec sa raison :
# couverture du réseau de récepteurs, pas un port vide) ; un total ne porte que sur les ports comptés, le dit, et n'est
# représentatif qu'au-delà d'une part des ports et de la capacité.
AIS_MAX_AGE_S = 1800       # même règle que les passages maritimes (ais_transit.COVERAGE_MAX_AGE_S)
AIS_MIN_SHARE = 2 / 3      # part des ports, et de leur capacité sourcée, comptés pour un total représentatif
AIS_COUNT_FIELDS = ('moored', 'at_anchor', 'in_transit', 'total', 'cargo', 'tanker', 'other')
AIS_TOTAL_FIELDS = ('moored', 'at_anchor', 'in_transit', 'total')


def _ais_zone_codes() -> set:
    from Flask.modules.geopolitical.connectors.aisstream import STRATEGIC_PORT_BBOXES
    return {p['code'] for p in STRATEGIC_PORT_BBOXES}


def ais_by_port(snapshot, now: datetime, codes, zones: Optional[set] = None) -> Dict[str, Dict]:
    """Compte AIS de chaque port, lu dans le relevé `ais:port_counts` publié par le connecteur AIS :
    {'status': 'counted', 'as_of', moored, at_anchor, in_transit, total, cargo, tanker, other, names} ou
    {'status': 'absent', 'reason', 'as_of'} (relevé absent, trop ancien, port sans zone AIS, aucune position reçue)."""
    zones = _ais_zone_codes() if zones is None else zones
    as_of = snapshot.get('timestamp') if isinstance(snapshot, dict) else None
    t = _parse_at(as_of) if as_of else None
    down = 'ais_unavailable' if t is None else ('ais_stale' if (now - t).total_seconds() > AIS_MAX_AGE_S else None)
    counted = (snapshot.get('ports') or {}) if not down else {}
    out = {}
    for code in codes:
        c = counted.get(code)
        if down:
            out[code] = {'status': 'absent', 'reason': down, 'as_of': as_of}
        elif code not in zones:
            out[code] = {'status': 'absent', 'reason': 'no_ais_zone', 'as_of': as_of}
        elif not isinstance(c, dict):
            out[code] = {'status': 'absent', 'reason': 'no_positions', 'as_of': as_of}
        else:
            out[code] = {'status': 'counted', 'as_of': as_of, **{k: c.get(k) for k in AIS_COUNT_FIELDS},
                         'names': list(c.get('names') or [])}
    return out


# Historique des relevés AIS (S30, demande de l'auteur du 09/12/2026) : l'état des postes à l'heure d'un passage radar
# passé (validation de la mesure sur NISAR, protocols/nisar_ports.md). Un relevé par tranche de 10 minutes, le dernier de
# la tranche, gardé 30 jours, sans les noms des navires. Un port absent d'un relevé reste absent à la lecture.
AIS_HISTORY_KEY = 'ais:port_counts:history'
AIS_HISTORY_STEP_S = 600
AIS_HISTORY_DAYS = 30
AIS_HISTORY_TOLERANCE_S = 900      # un relevé à plus de 15 minutes du passage ne dit pas l'état des postes à cette heure


def ais_history_append(rc, snapshot) -> bool:
    """Ajoute le relevé `ais:port_counts` à l'historique ; remplace celui de la même tranche de 10 minutes. False si le
    relevé n'a pas d'heure lisible (il n'est pas gardé)."""
    import json
    t = _parse_at(snapshot.get('timestamp')) if isinstance(snapshot, dict) else None
    if t is None:
        return False
    epoch = (t - datetime(1970, 1, 1)).total_seconds()
    bucket = epoch - epoch % AIS_HISTORY_STEP_S
    ports = {code: {k: c.get(k) for k in AIS_COUNT_FIELDS}
             for code, c in (snapshot.get('ports') or {}).items() if isinstance(c, dict)}
    member = json.dumps({'timestamp': snapshot.get('timestamp'), 'ports': ports}, sort_keys=True)
    keep = AIS_HISTORY_DAYS * 86400
    pipe = rc.pipeline(transaction=False)
    pipe.zremrangebyscore(AIS_HISTORY_KEY, bucket, bucket + AIS_HISTORY_STEP_S - 0.001)
    pipe.zadd(AIS_HISTORY_KEY, {member: epoch})
    pipe.zremrangebyscore(AIS_HISTORY_KEY, '-inf', epoch - keep)
    pipe.expire(AIS_HISTORY_KEY, keep + 86400)
    pipe.execute()
    return True


def ais_at(rc, when: datetime, codes, tolerance_s: int = AIS_HISTORY_TOLERANCE_S) -> Dict:
    """Comptes AIS de chaque port à l'heure `when` (UTC, sans fuseau) : le relevé gardé le plus proche, à `tolerance_s`
    près, lu avec les règles de `ais_by_port`. Sans relevé dans la tolérance, chaque port est absent
    (`no_snapshot_near`). Returns {'snapshot_at', 'offset_s' (relevé moins heure demandée), 'ports': {code: ...}}."""
    import json
    epoch = (when - datetime(1970, 1, 1)).total_seconds()
    rows = rc.zrangebyscore(AIS_HISTORY_KEY, epoch - tolerance_s, epoch + tolerance_s, withscores=True)
    best = min(rows, key=lambda r: abs(float(r[1]) - epoch)) if rows else None
    if best is None:
        return {'snapshot_at': None, 'offset_s': None,
                'ports': {c: {'status': 'absent', 'reason': 'no_snapshot_near', 'as_of': None} for c in codes}}
    raw = best[0].decode() if isinstance(best[0], bytes) else best[0]
    snap = json.loads(raw)
    at = _parse_at(snap.get('timestamp'))
    return {'snapshot_at': snap.get('timestamp'), 'offset_s': round(float(best[1]) - epoch),
            'ports': ais_by_port(snap, at or when, codes)}


def ais_summary(ais: Dict[str, Dict]) -> Dict:
    """Total AIS sur les seuls ports comptés, avec ce qui manque : ports comptés, ports sans compte et leur raison, part
    des ports et de la capacité sourcée couverte ; `partial` dès qu'un port manque, `representative` seulement si les
    deux parts atteignent AIS_MIN_SHARE. Aucun port compté : totaux absents (None), jamais 0. Deux totaux ne se
    comparent que sur les mêmes ports (`ports_counted`)."""
    with_zone = {c: a for c, a in ais.items() if a.get('reason') != 'no_ais_zone'}
    counted = sorted(c for c, a in with_zone.items() if a.get('status') == 'counted')
    missing = {c: a.get('reason') for c, a in with_zone.items() if a.get('status') != 'counted'}
    totals = None
    if counted:
        totals = {}
        for k in AIS_TOTAL_FIELDS:
            values = [ais[c].get(k) for c in counted]
            totals[k] = sum(values) if all(isinstance(v, (int, float)) for v in values) else None
    capacity = {c: (_PORT_BY_CODE.get(c) or {}).get('capacity_teu') for c in with_zone}
    capacity = {c: v for c, v in capacity.items() if isinstance(v, (int, float))}
    share_ports = round(len(counted) / len(with_zone), 3) if with_zone else None
    share_teu = (round(sum(capacity[c] for c in counted if c in capacity) / sum(capacity.values()), 3)
                 if capacity else None)
    representative = bool(counted) and share_ports is not None and share_teu is not None \
        and share_ports >= AIS_MIN_SHARE and share_teu >= AIS_MIN_SHARE
    as_of = next((a.get('as_of') for a in ais.values() if a.get('as_of')), None)
    return {'as_of': as_of, 'ports_with_zone': len(with_zone), 'ports_counted': counted, 'ports_missing': missing,
            'coverage_ports': share_ports, 'coverage_teu': share_teu, 'totals': totals,
            'partial': bool(missing), 'representative': representative, 'min_share': round(AIS_MIN_SHARE, 3)}


# ═══════════════════════════════════════════════════════════════════════════
# CONTRÔLE VISUEL DES BBOX
# ═══════════════════════════════════════════════════════════════════════════

def _ais_bbox(code: str) -> Optional[List[float]]:
    """Zone AIS du port, convertie au format [lon_min, lat_min, lon_max, lat_max]."""
    try:
        from Flask.modules.geopolitical.connectors.aisstream import STRATEGIC_PORT_BBOXES
    except Exception:
        return None
    for p in STRATEGIC_PORT_BBOXES:
        if p['code'] == code:
            (lat_min, lon_min), (lat_max, lon_max) = p['bbox']
            return [lon_min, lat_min, lon_max, lat_max]
    return None


def preview_frame(bbox: List[float], factor: float = 2.5, min_span: float = 0.06) -> List[float]:
    """Cadre de contexte centré sur la bbox (pour voir ce qui l'entoure)."""
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    half_w = max(bbox[2] - bbox[0], min_span) * factor / 2
    half_h = max(bbox[3] - bbox[1], min_span) * factor / 2
    return [cx - half_w, cy - half_h, cx + half_w, cy + half_h]


def render_bbox_preview(port: Dict, token: str, width: int = 900) -> Optional[bytes]:
    """Image en couleurs naturelles (scène peu nuageuse des 45 derniers jours) autour
    du port, avec la bbox satellite en rouge et la zone AIS en cyan, pour vérifier
    que les cadres visent bien les terminaux."""
    from PIL import Image, ImageDraw

    frame = preview_frame(port['bbox'])
    img_bytes = _fetch_wms_image(port, token, 'TRUE_COLOR', width, bbox=frame, days=45, max_cloud=20)
    if not img_bytes:
        return None
    img = Image.open(BytesIO(img_bytes)).convert('RGB')
    w, h = img.size
    draw = ImageDraw.Draw(img)

    def to_px(b):
        x0 = (b[0] - frame[0]) / (frame[2] - frame[0]) * w
        x1 = (b[2] - frame[0]) / (frame[2] - frame[0]) * w
        y0 = (frame[3] - b[3]) / (frame[3] - frame[1]) * h
        y1 = (frame[3] - b[1]) / (frame[3] - frame[1]) * h
        return [x0, y0, x1, y1]

    ais = _ais_bbox(port['code'])
    if ais:
        draw.rectangle(to_px(ais), outline=(0, 220, 255), width=2)
    draw.rectangle(to_px(port['bbox']), outline=(255, 40, 40), width=3)
    label = f"{port['code']} {port['name']}" + ('  [bbox a verifier]' if port.get('bbox_review') else '')
    draw.rectangle([0, 0, w, 18], fill=(0, 0, 0))
    draw.text((6, 3), label + '   rouge = satellite, cyan = AIS', fill=(255, 255, 255))

    out = BytesIO()
    img.save(out, format='PNG')
    return out.getvalue()
