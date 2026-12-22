"""
Mesure de l'occupation des postes sur NISAR (S31 ; protocole `protocols/nisar_ports.md`, P2 à P6, C1 à C8 ; étalonnage
prospectif, décision Q23 de l'auteur du 09/12/2026).

Nouveaux fichiers (`nisar_occupancy.py`, `utm.py`) : il n'existe rien à quoi les comparer sur l'ancien code (`fb88522`).
Les scènes radar sont fabriquées : elles prouvent la logique (validité des pixels selon les conventions relevées en P0,
reprojection des masques du moteur, bande des postes à l'espacement de NISAR, filtre selon les vues, détection à chaque
seuil, absence tant que le seuil n'est pas étalonné), pas ce que mesure NISAR sur un vrai port. Les valeurs de référence
de la conversion UTM ont été calculées par pyproj 3.7.2 le 09/12/2026 (pyproj n'est pas une dépendance du projet).
"""

import io
import json

import h5py
import numpy as np
import pytest

from Flask.modules.satellite import nisar_occupancy as no
from Flask.modules.satellite import port_engine as engine
from Flask.modules.satellite import utm

VALID_EXC = no.VALID_HH | no.VALID_HV


# ── Conversion UTM ──────────────────────────────────────────────────────────────────────────────────────────────────

UTM_REFERENCE = {          # (EPSG, longitude, latitude, x, y), pyproj 3.7.2, 09/12/2026
    'CNSHA': (32651, 122.02, 30.6, 406052.803, 3385682.271),
    'ZADUR': (32736, 31.02, -29.89, 308804.03, 6691756.703),
    'NLRTM': (32631, 4.01, 51.94, 569428.852, 5754846.718),
}


def test_la_conversion_utm_dans_les_deux_sens_rend_les_valeurs_de_reference():
    for code, (epsg, lon, lat, x, y) in UTM_REFERENCE.items():
        zone = utm.utm_zone_of(epsg)
        gx, gy = utm.to_utm(lon, lat, *zone)
        assert abs(gx - x) < 0.01 and abs(gy - y) < 0.01, code
        glon, glat = utm.from_utm(x, y, *zone)
        assert abs(glon - lon) < 1e-7 and abs(glat - lat) < 1e-7, code     # moins d'un centimètre


def test_hors_utm_aucune_zone():
    assert utm.utm_zone_of(3413) is None and utm.utm_zone_of(32631) == (31, False)
    assert utm.utm_zone_of(32736) == (36, True)


# ── Masques du moteur sur la grille NISAR ───────────────────────────────────────────────────────────────────────────

BBOX = [4.01, 51.94, 4.06, 51.965]                         # Rotterdam, emprise du moteur


def nisar_grid(spacing=20.0):
    """Coordonnées (centres des pixels) d'une grille NISAR qui couvre l'emprise avec la marge de 200 m."""
    xs, ys = utm.to_utm(np.array([BBOX[0], BBOX[2]]), np.array([BBOX[1], BBOX[3]]), 31, False)
    x = np.arange(xs.min() - 200, xs.max() + 200, spacing)
    y = np.arange(ys.max() + 200, ys.min() - 200, -spacing)
    return x, y


def test_le_masque_du_moteur_est_reprojete_au_plus_proche_voisin():
    shape = (280, 344)                                      # environ 10 m sur l'emprise
    mask = np.zeros(shape, bool)
    mask[:, : shape[1] // 2] = True                         # moitié ouest de l'emprise
    x, y = nisar_grid()
    out = no.reproject_nearest(mask, BBOX, x, y, 31, False)
    gx, gy = np.meshgrid(x, y)
    lon, lat = utm.from_utm(gx, gy, 31, False)
    inside = (lon > BBOX[0] + 1e-4) & (lon < BBOX[2] - 1e-4) & (lat > BBOX[1] + 1e-4) & (lat < BBOX[3] - 1e-4)
    west = lon < (BBOX[0] + BBOX[2]) / 2 - 1e-4
    east = lon > (BBOX[0] + BBOX[2]) / 2 + 1e-4
    assert out[inside & west].all() and not out[inside & east].any()
    assert not out[~((lon >= BBOX[0]) & (lon < BBOX[2]) & (lat > BBOX[1]) & (lat <= BBOX[3]))].any()   # hors : False


def test_a_10_m_la_bande_des_postes_est_celle_du_moteur():
    basin = np.zeros((80, 80), bool)
    basin[10:, :] = True
    permanent = np.zeros_like(basin)
    permanent[40:, :] = True
    ours, theirs = no.nisar_zones(basin, permanent, 10.0), engine.berth_zones(basin, permanent)
    for k in ('berth', 'open', 'water', 'permanent'):
        assert (ours[k] == theirs[k]).all(), k


def test_a_20_m_la_bande_des_postes_va_du_deuxieme_au_quatrieme_pixel():
    basin = np.zeros((60, 30), bool)
    basin[10:, :] = True                                    # quai sur les lignes 0 à 9
    zones = no.nisar_zones(basin, np.zeros_like(basin), 20.0)
    rows = sorted(set(np.nonzero(zones['berth'])[0]))
    assert rows == [11, 12, 13]                             # 40, 60 et 80 m du bord ; 20 m écarté (C5)


# ── Pixels valides ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('mask,exc,hh,ok', [
    (1, VALID_EXC, 0.01, True),
    (0, VALID_EXC, 0.01, False),                            # échantillon partiellement focalisé
    (255, VALID_EXC, 0.01, False),                          # hors de l'acquisition
    (2, VALID_EXC, 0.01, False),                            # sous-fauchée au-delà de numberOfSubSwaths = 1
    (1, VALID_EXC | 2, 0.01, False),                        # glissement d'échantillons
    (1, no.VALID_HH, 0.01, False),                          # HV non focalisé
    (1, 65535, 0.01, False),                                # remplissage
    (1, VALID_EXC, np.nan, False),
    (1, VALID_EXC, 0.0, False),
])
def test_validite_d_un_pixel_selon_les_conventions_relevees_en_p0(mask, exc, hh, ok):
    a = lambda v, t: np.array([[v]], dtype=t)                                     # noqa: E731
    got = no.valid_pixels(a(mask, 'uint8'), a(exc, 'uint16'), a(hh, 'float32'), a(0.002, 'float32'), 1)
    assert bool(got[0, 0]) is ok


# ── Mesure sur une scène fabriquée ─────────────────────────────────────────────────────────────────────────────────

def scene(looks=9.0):
    """Quai au nord (lignes 0 à 9), postes réels lignes 11 à 13 (20 m), eau permanente à partir de la ligne 30.
    Eau à -20 dB ; un navire fort (0 dB) colonnes 10 à 19, un navire faible (-10 dB) colonnes 30 à 39 ; un navire en
    rade (0 dB) lignes 40-41, colonnes 50-51."""
    shape = (60, 60)
    basin = np.zeros(shape, bool)
    basin[10:, :] = True
    permanent = np.zeros(shape, bool)
    permanent[30:, :] = True
    zones = no.nisar_zones(basin, permanent, 20.0)
    hh = np.full(shape, 0.01, 'float32')
    hh[:10, :] = 0.5                                         # quai brillant (hors de l'eau analysée)
    hh[11:14, 10:20] = 1.0
    hh[11:14, 30:40] = 0.1
    hh[40:42, 50:52] = 1.0
    hv = np.full(shape, 0.002, 'float32')
    mask = np.ones(shape, 'uint8')
    exc = np.full(shape, VALID_EXC, 'uint16')
    nlooks = np.full(shape, looks, 'float32')
    return hh, hv, mask, exc, nlooks, zones


def test_l_occupation_est_mesuree_a_chaque_seuil_sans_valeur_publiee_avant_l_etalonnage():
    hh, hv, mask, exc, nlooks, zones = scene()
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['occupancy'] is None and out['error'] == 'awaiting_calibration' and out['threshold_db'] is None
    assert out['water_reference_db'] == -20.0 and out['speckle_filter'] == 'none' and out['looks_median'] == 9.0
    assert out['ship_min_px'] == 2 and set(out['by_threshold']) == {f'{t:.1f}' for t in no.THRESHOLDS_DB}
    # Postes : 3 lignes × 60 colonnes = 180 pixels ; navire fort 30 pixels, navire faible 30 pixels
    assert out['by_threshold']['6.0']['occupancy'] == pytest.approx(33.3, abs=0.1)
    assert out['by_threshold']['10.0']['occupancy'] == pytest.approx(33.3, abs=0.1)   # « au moins » 10 dB
    assert out['by_threshold']['10.5']['occupancy'] == pytest.approx(16.7, abs=0.1)   # le navire faible sort
    assert out['by_threshold']['6.0']['anchorage_ships'] == 1


def test_avec_un_seuil_etalonne_l_occupation_est_celle_de_ce_seuil(monkeypatch):
    monkeypatch.setattr(no, 'CALIBRATED_THRESHOLD_DB', 10.5)
    hh, hv, mask, exc, nlooks, zones = scene()
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['occupancy'] == out['by_threshold']['10.5']['occupancy'] and out['threshold_db'] == 10.5
    assert out['error'] is None


def test_peu_de_vues_le_filtre_de_lee_s_applique():
    hh, hv, mask, exc, nlooks, zones = scene(looks=3.0)
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['speckle_filter'] == 'lee' and out['looks_median'] == 3.0


def test_sans_eau_permanente_lisible_la_mesure_est_absente():
    hh, hv, mask, exc, nlooks, _ = scene()
    basin = np.zeros(hh.shape, bool)
    basin[10:, :] = True
    permanent = np.zeros(hh.shape, bool)
    permanent[57:, :] = True                                 # 3 lignes d'eau permanente, toutes invalides
    zones = no.nisar_zones(basin, permanent, 20.0)
    mask[57:, :] = 0                                         # l'eau analysée reste observée à plus de 90 %
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['occupancy'] is None and out['error'] == 'insufficient_reference' and 'by_threshold' not in out


def test_des_postes_non_observes_rendent_la_mesure_absente_jamais_zero():
    hh, hv, mask, exc, nlooks, zones = scene()
    mask[10:30, :] = 255                                     # postes et eau proche hors de l'acquisition
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['occupancy'] is None and out['error'] == 'insufficient_view' and 'by_threshold' not in out


def test_moins_de_la_moitie_de_l_eau_observee_la_mesure_est_absente_comme_dans_le_moteur():
    hh, hv, mask, exc, nlooks, zones = scene()
    mask[:, 25:] = 0                                         # partiellement focalisé : 35 colonnes sur 60
    out = no.measure_arrays(hh, hv, mask, exc, nlooks, 1, zones, 20.0)
    assert out['occupancy'] is None and out['error'] == 'insufficient_view' and out['observed_pct'] < 50
    assert 'by_threshold' not in out


# ── Masques du cache du moteur ──────────────────────────────────────────────────────────────────────────────────────

def test_les_masques_sont_lus_dans_le_cache_du_moteur_sans_requete():
    port = {'code': 'NLRTM', 'bbox': BBOX}
    basin = np.zeros((20, 30), bool)
    basin[5:, :] = True
    cached = {'basin': engine.encode_mask(basin), 'permanent': engine.encode_mask(np.zeros_like(basin)),
              'legacy': engine.encode_mask(basin), 'bbox_key': engine._bbox_key(BBOX), 'version': engine.MASK_VERSION,
              'built_at': '2026-12-11T03:00:00'}
    check = {'validated': True, 'mask_built_at': '2026-12-11T03:00:00'}         # masque contrôlé (Q24)
    store = {'port:watermask:NLRTM': cached, 'port:watermask_check:NLRTM': check}
    masks = no.engine_masks(port, store.get)
    assert (masks['basin'] == basin).all() and not masks['permanent'].any()
    assert no.engine_masks(port, lambda key: None) is None
    moved = {**store, 'port:watermask:NLRTM': {**cached, 'bbox_key': 'autre'}}
    assert no.engine_masks(port, moved.get) is None


# ── Passage complet sur un fichier fabriqué ─────────────────────────────────────────────────────────────────────────

EARTHDATA_URL = 'https://nisar.asf.earthdatacloud.nasa.gov/NISAR/X/X.h5'
SIGNED_URL = 'https://bucket.s3.us-west-2.amazonaws.com/X.h5?X-Amz-Signature=abc123'
TOKEN = 'SECRET-EARTHDATA-TOKEN'


def make_product_file(hh=None):
    x, y = nisar_grid()
    ny, nx = len(y), len(x)
    buf = io.BytesIO()
    with h5py.File(buf, 'w') as f:
        g = f.create_group(no.GROUP.lstrip('/'))
        g.create_dataset('HHHH', data=np.full((ny, nx), 0.01, 'float32') if hh is None else hh.astype('float32'),
                         chunks=(64, 64))
        g.create_dataset('HVHV', data=np.full((ny, nx), 0.002, 'float32'), chunks=(64, 64))
        g.create_dataset('mask', data=np.ones((ny, nx), 'uint8'))
        g.create_dataset('inputDataExceptionMask', data=np.full((ny, nx), VALID_EXC, 'uint16'))
        g.create_dataset('numberOfLooks', data=np.full((ny, nx), 9.0, 'float32'))
        g.create_dataset('xCoordinates', data=x)
        g['xCoordinates'].attrs['description'] = np.bytes_('CF compliant dimension associated with the X coordinate')
        g.create_dataset('yCoordinates', data=y)
        g.create_dataset('numberOfSubSwaths', data=np.uint8(1))
        g.create_dataset('projection', data=np.uint32(32631))
    return buf.getvalue()


class Resp:
    def __init__(self, status, content=b'', url=None, headers=None):
        self.status_code, self.content, self.url, self.headers = status, content, url, headers or {}

    def close(self):
        pass


class Session:
    def __init__(self, data):
        self.data = data

    def get(self, url, headers=None, allow_redirects=True, timeout=None, stream=False):
        if url == EARTHDATA_URL:
            return Resp(206, b'\x89', url=SIGNED_URL, headers={'Content-Range': f'bytes 0-0/{len(self.data)}'})
        lo, hi = (int(v) for v in headers['Range'].split('=')[1].split('-'))
        return Resp(206, self.data[lo:hi + 1])


def product(collection='NISAR_L2_GCOV_V1'):
    return {'sceneName': 'NISAR_L2_PR_GCOV_X', 'collectionName': collection, 'url': EARTHDATA_URL,
            'startTime': '2026-12-04T04:29:00Z', 'flightDirection': 'ASCENDING', 'pathNumber': 72, 'frameNumber': 28}


def masks_for_port():
    shape = (280, 344)
    basin = np.zeros(shape, bool)
    basin[60:, :] = True                                     # quai au nord de l'emprise
    basin[60:130, 150:180] = False                           # jetée vers le sud : une côte dans les deux sens
    permanent = np.zeros(shape, bool)
    permanent[150:, :] = True
    return {'basin': basin, 'permanent': permanent}


def test_un_passage_complet_sans_jeton_ni_adresse_signee_dans_le_resultat():
    port = {'code': 'NLRTM', 'bbox': BBOX}
    out = no.measure_pass(product(), port, masks_for_port(), TOKEN, Session(make_product_file()))
    assert out['error'] == 'awaiting_calibration', out.get('error')
    assert out['epsg'] == 32631 and out['spacing_m'] == 20.0 and out['occupancy'] is None
    assert out['by_threshold']['3.0']['occupancy'] == 0.0           # eau uniforme : aucun navire, une vraie mesure
    assert out['class'] == 'mesurée, méthode en validation' and out['bytes_read'] > 0
    text = json.dumps(out)
    assert TOKEN not in text and 'X-Amz-Signature' not in text


@pytest.mark.parametrize('prod,token,masks,error', [
    (product('NISAR_L2_GCOV_PROVISIONAL_V1'), TOKEN, True, 'not_validated_product'),     # C8
    (product(), '', True, 'earthdata_token_missing'),
    (product(), TOKEN, False, 'engine_water_mask_missing'),
])
def test_les_absences_disent_leur_raison(prod, token, masks, error):
    port = {'code': 'NLRTM', 'bbox': BBOX}
    out = no.measure_pass(prod, port, masks_for_port() if masks else None, token, Session(make_product_file()))
    assert out['occupancy'] is None and out['error'] == error


@pytest.mark.parametrize('bbox', [
    [4.28, 51.22, 4.33, 51.25],                             # même zone UTM, hors de la grille du produit
    [122.02, 30.60, 122.12, 30.655],                        # autre côté du globe : aucune projection n'est tentée
])
def test_un_port_hors_de_la_trace_est_dit(bbox):
    out = no.measure_pass(product(), {'code': 'X', 'bbox': bbox}, masks_for_port(), TOKEN,
                          Session(make_product_file()))
    assert out['occupancy'] is None and out['error'] == 'port_outside_track'


class RefusingSession(Session):
    def get(self, url, headers=None, allow_redirects=True, timeout=None, stream=False):
        return Resp(401, b'', url=url)


def test_un_jeton_refuse_rend_la_mesure_absente_avec_sa_raison():
    out = no.measure_pass(product(), {'code': 'NLRTM', 'bbox': BBOX}, masks_for_port(), TOKEN, RefusingSession(b''))
    assert out['occupancy'] is None and out['error'].startswith('read_failed') and '401' in out['error']
    assert TOKEN not in json.dumps(out)


# ── Essai technique (S31) : aucune occupation dans le résultat, recalage des masques ────────────────────────────────

def test_le_recalage_retrouve_un_masque_decale():
    hh = np.full((60, 40), 1.0)                              # terre claire (0 dB)
    hh[20:50, :] = 0.01                                      # eau sombre (-20 dB), lignes 20 à 49
    basin = np.zeros(hh.shape, bool)
    basin[18:48, :] = True                                   # masque posé deux lignes trop au nord
    out = no.water_contrast_by_shift(hh, np.ones(hh.shape, bool), basin, min_band_px=50)
    assert out['best_shift_px'] == [2, 0] and out['contrast_db_at_best'] == 20.0 and out['contrast_db_at_zero'] < 20.0
    assert len(out['grid']) == (2 * no.REGISTRATION_MAX_SHIFT_PX + 1) ** 2


def port_scene_hh(basin_engine):
    """HH d'un produit fabriqué : eau sombre là où est le bassin (reprojeté sur la grille du produit), terre claire."""
    x, y = nisar_grid()
    on_grid = no.reproject_nearest(basin_engine, BBOX, x, y, 31, False)
    return np.where(on_grid, 0.01, 0.5)


def test_l_essai_technique_ne_rend_aucune_occupation_et_trouve_les_masques_bien_poses():
    masks = masks_for_port()
    out = no.technical_check(product(), {'code': 'NLRTM', 'bbox': BBOX}, masks, TOKEN,
                             Session(make_product_file(port_scene_hh(masks['basin']))))
    text = json.dumps(out)
    for word in ('occupancy', 'by_threshold', 'ship_count', 'anchorage_ships'):
        assert word not in text, word
    assert TOKEN not in text and 'X-Amz-Signature' not in text
    assert out['error'] == 'awaiting_calibration' and out['thresholds_measured'] == len(no.THRESHOLDS_DB)
    assert out['registration']['best_shift_px'] == [0, 0] and out['speckle_filter'] == 'none'
    assert out['coordinates']['x'].startswith('CF compliant') and out['coordinates']['y'] is None
    assert out['zones_px']['berth'] > 0 and out['valid_share'] == 1.0


@pytest.mark.parametrize('dy,dx,expected', [
    (-4, 0, [2, 0]),                                         # masque du moteur ~40 m trop au nord : 2 pixels au sud
    (0, 4, [0, -2]),                                         # ~40 m trop à l'est : 2 pixels à l'ouest
])
def test_l_essai_technique_voit_un_masque_du_moteur_decale_de_40_m(dy, dx, expected):
    masks = masks_for_port()
    truth = masks['basin']
    shifted = no._shifted(truth, dy, dx)
    out = no.technical_check(product(), {'code': 'NLRTM', 'bbox': BBOX}, {**masks, 'basin': shifted}, TOKEN,
                             Session(make_product_file(port_scene_hh(truth))))
    assert out['registration']['best_shift_px'] == expected


def test_le_recalage_n_est_pas_trompe_par_une_eau_plus_claire_pres_des_quais():
    """Premier passage sur le serveur (09/12) : [3, -3] aux deux ports, au coin de la grille, pour 0,1 dB. Une eau plus
    claire près des quais (abri, navires) et plus sombre au large suffit à faire « préférer » un masque poussé vers le
    large à une moyenne sur tout le bassin ; le masque est pourtant bien posé."""
    hh = np.full((80, 60), 1.0)                              # terre claire au nord (lignes 0 à 19)
    rows = np.arange(80)[:, None]
    water = rows >= 20
    hh = np.where(water, 10 ** ((-8.0 - 0.25 * (rows - 20)) / 10), hh)     # -8 dB au quai, -22,75 dB au large
    basin = water & np.ones((80, 60), bool)
    out = no.water_contrast_by_shift(hh, np.ones(hh.shape, bool), basin, min_band_px=50)
    assert out['best_shift_px'] == [0, 0], out


def test_le_bord_de_l_emprise_du_masque_n_est_pas_pris_pour_une_cote():
    hh = np.full((60, 60), 0.01)                             # eau partout (-20 dB)
    hh[:20, :] = 1.0                                         # terre au nord
    inside = np.zeros(hh.shape, bool)
    inside[:, :40] = True                                    # masque défini sur les 40 premières colonnes seulement
    basin = np.zeros(hh.shape, bool)
    basin[20:, :40] = True
    out = no.water_contrast_by_shift(hh, np.ones(hh.shape, bool), basin, inside, min_band_px=50)
    assert out['best_shift_px'] == [0, 0] and out['coast_px']['water'] == 2 * 40


def test_les_petites_taches_d_eau_du_masque_ne_noient_pas_la_cote():
    """Troisième passage sur le serveur (09/12) : contraste de 0,5 à 1,4 dB, sans pic. Le bassin du moteur (eau dans au
    moins 5 % des vues claires) sème de petites taches sur la terre (ombres, toits sombres) ; leurs bords, terre des
    deux côtés, entrent dans les bandes de la côte et écrasent le contraste d'une côte pourtant bien posée."""
    rng = np.random.default_rng(7)
    hh = np.full((120, 120), 0.01)                           # eau (-20 dB) au sud
    hh[:60, :] = 10 ** (rng.uniform(-15, 5, (60, 120)) / 10)  # ville : de -15 à +5 dB
    hh[60:100, 50:65] = 10 ** (rng.uniform(-15, 5, (40, 15)) / 10)  # une jetée vers le sud
    basin = np.zeros(hh.shape, bool)
    basin[60:, :] = True
    basin[60:100, 50:65] = False
    for r, c in rng.integers(2, 55, (150, 2)):               # 150 taches d'un pixel sur la terre
        basin[r, c] = True
    out = no.water_contrast_by_shift(hh, np.ones(hh.shape, bool), basin, min_band_px=50)
    assert out['best_shift_px'] == [0, 0] and out['contrast_db_at_zero'] > 12, out['contrast_db_at_zero']


# ── Contrôles du calage sur des tuiles publiques (quatrième passage, 10/12) ────────────────────────────────────────

def test_web_mercator_aller_retour():
    px, py = no.merc_px(4.0333, 51.9512)
    lon, lat = no.merc_lonlat(px, py)
    assert abs(lon - 4.0333) < 1e-9 and abs(lat - 51.9512) < 1e-9


def test_la_correlation_retrouve_un_deplacement_connu():
    rng = np.random.default_rng(3)
    ref = rng.normal(size=(120, 120))
    from scipy.ndimage import gaussian_filter
    ref = gaussian_filter(ref, 2)
    img = no._shifted_nan(ref, -3, 2)                        # image posée 3 lignes au nord et 2 colonnes à l'est
    out = no.best_correlation(ref, img, min_pixels=500)
    assert out['best_shift_px'] == [3, -2] and out['corr_at_best'] > 0.99 > out['corr_at_zero']


def fake_tiles(basin, shift=(0, 0), radar=True):
    """Tuiles fabriquées au zoom 13 sur l'emprise : radar (terre claire) ou optique (eau sombre), tirées du bassin par
    ses longitudes et latitudes (sans passer par l'UTM), contenu déplacé de `shift` pixels (sud, est)."""
    w, s, e, n = BBOX
    x0, y0 = no.merc_px(w, n)
    x1, y1 = no.merc_px(e, s)
    tx0, ty0, tx1, ty1 = int(x0 // 256), int(y0 // 256), int(x1 // 256), int(y1 // 256)
    H, W = (ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256
    jj, ii = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    lon, lat = no.merc_lonlat(tx0 * 256 + jj, ty0 * 256 + ii)
    r, c = no.mask_indices(BBOX, basin.shape, lon, lat)
    water = np.zeros(lon.shape, bool)
    water[r >= 0] = basin[r[r >= 0], c[r >= 0]]
    value = np.where(water, 40, 220) if radar else np.where(water, 30, 160)
    value = no._shifted_nan(value.astype(float), *shift)
    value = np.nan_to_num(value, nan=0).astype(np.uint8)
    tiles = {}
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            block = value[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256]
            rgba = np.dstack([block, block, block, np.full(block.shape, 255, np.uint8)])
            tiles[(tx, ty)] = rgba
    return tiles


def tile_getter(gibs, eox):
    def get(url):
        z, y, x = url.rsplit('.', 1)[0].split('/')[-3:]
        return (gibs if 'gibs' in url else eox).get((int(x), int(y)))
    return get


@pytest.mark.parametrize('gibs_shift,eox_shift', [((0, 0), (0, 0)), ((3, 0), (0, -2))])
def test_les_controles_sur_tuiles_voient_un_decalage_connu(gibs_shift, eox_shift):
    masks = masks_for_port()
    get = tile_getter(fake_tiles(masks['basin'], gibs_shift), fake_tiles(masks['basin'], eox_shift, radar=False))
    out = no.technical_check(product(), {'code': 'NLRTM', 'bbox': BBOX}, masks, TOKEN,
                             Session(make_product_file(port_scene_hh(masks['basin']))), get_tile=get)
    tc = out['tile_checks']
    # A : un pixel NISAR de 20 m couvre près de deux pixels de tuile ici (12 m) ; précision d'un pixel de tuile
    assert max(abs(a - b) for a, b in zip(tc['nisar_vs_gibs']['best_shift_px'], gibs_shift)) <= 1, tc['nisar_vs_gibs']
    assert tc['mask_vs_s2']['best_shift_px'] == list(eox_shift), tc['mask_vs_s2']    # B : même grille, exact
    assert tc['nisar_vs_gibs']['corr_at_best'] > 0.8 and tc['gibs_date'] == '2026-12-04'


def test_une_tuile_illisible_ne_fait_pas_tomber_l_essai():
    masks = masks_for_port()

    def broken(url):
        raise IOError('réseau coupé')
    out = no.technical_check(product(), {'code': 'NLRTM', 'bbox': BBOX}, masks, TOKEN,
                             Session(make_product_file(port_scene_hh(masks['basin']))), get_tile=broken)
    assert out['tile_checks']['error'].startswith('OSError') and out['error'] == 'awaiting_calibration'
