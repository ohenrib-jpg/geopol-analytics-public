"""
Contrôle des masques d'eau des ports contre WorldCover (`port_masks.py`, protocole `protocols/port_water_masks.md`, A).

Module nouveau : aucun ancien code auquel le confronter. Les tuiles WorldCover sont fabriquées aux couleurs de la
légende officielle ; elles prouvent la lecture des couleurs, l'échantillonnage sur la grille du moteur, les quatre parts
et la règle, pas ce que valent les vrais masques (commande dans l'audit, § 37.11).
"""


import numpy as np
import pytest

from Flask.modules.satellite import port_engine as engine
from Flask.modules.satellite import port_masks as pm

BBOX = [103.78, 1.255, 103.835, 1.285]
SHAPE = (60, 100)
COAST_LAT = 1.27                                     # terre au nord, mer au sud


def rgba(rgb, alpha=255):
    return np.array([[list(rgb) + [alpha]]], dtype=np.uint8)


def test_couleurs_de_la_legende_transparence_et_inconnu():
    assert pm.classes_from_rgba(rgba((0, 100, 200)))[0, 0] == 80
    assert pm.classes_from_rgba(rgba((250, 0, 0)))[0, 0] == 50
    assert pm.classes_from_rgba(rgba((0, 0, 0), 0))[0, 0] == pm.TRANSPARENT
    assert pm.classes_from_rgba(rgba((1, 2, 3)))[0, 0] == pm.UNKNOWN


def test_centres_de_la_grille_du_moteur():
    lon, lat = pm.grid_lonlat(BBOX, SHAPE)
    assert lon[0, 0] == pytest.approx(103.78 + 0.055 / 200) and lat[0, 0] == pytest.approx(1.285 - 0.03 / 120)
    assert lat[-1, 0] == pytest.approx(1.255 + 0.03 / 120)


def fake_worldcover(z=pm.WC_ZOOM, sea=(0, 100, 200), sea_alpha=255):
    """Tuiles fabriquées : bâti au nord de COAST_LAT, mer au sud."""
    n = 256 * 2 ** z

    def get(url):
        parts = url.split('?')[0].split('/')
        tz, ty = int(parts[-3]), int(parts[-1].split('.')[0])
        assert tz == z
        rows = (ty * 256 + np.arange(256) + 0.5)
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * rows / n))))
        tile = np.zeros((256, 256, 4), np.uint8)
        north = lat >= COAST_LAT
        tile[north] = [250, 0, 0, 255]
        tile[~north] = list(sea) + [sea_alpha]
        return tile
    return get


def truth_water():
    _, lat = pm.grid_lonlat(BBOX, SHAPE)
    return lat < COAST_LAT


def test_worldcover_echantillonne_sur_la_grille_du_moteur():
    wc = pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', BBOX, SHAPE)
    water = wc == 80
    _, lat = pm.grid_lonlat(BBOX, SHAPE)
    far = np.abs(lat - COAST_LAT) > 0.0002                   # à plus de 20 m de la côte
    assert (water[far] == truth_water()[far]).all() and (wc[~water] == 50).all()


def test_la_mer_transparente_compte_comme_eau():
    wc = pm.sample_worldcover(fake_worldcover(sea_alpha=0), 'https://x/{z}/{x}/{y}.png?q', BBOX, SHAPE)
    m = pm.mask_metrics(truth_water(), np.zeros(SHAPE, bool), wc)
    assert m['E_m'] <= 0.05 and m['pixels']['wc_water'] > 0


def test_un_masque_juste_est_valide():
    wc = pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', BBOX, SHAPE)
    basin = truth_water()
    permanent = np.zeros(SHAPE, bool)
    permanent[45:, :] = True
    m = pm.mask_metrics(basin, permanent, wc)
    assert m['T_b'] <= 0.05 and m['T_p'] == 0.0 and m['T_r'] == 0.0 and m['E_m'] <= 0.05
    assert pm.verdict(m) == {'validated': True, 'reason': None}


def test_un_terre_plein_range_dans_l_eau_n_est_pas_valide():
    """Le défaut de Singapour (§ 37.10) : un terre-plein classé en eau, loin de tout bord, tombe en rade."""
    wc = pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', BBOX, SHAPE)
    basin = truth_water().copy()
    basin[5:25, 20:80] = True                                # 20 × 60 pixels de terre comptés comme eau
    m = pm.mask_metrics(basin, np.zeros(SHAPE, bool), wc)
    v = pm.verdict(m)
    assert not v['validated'] and 'T_b' in v['reason'] and m['T_r'] > pm.MAX_T_OPEN


def test_une_part_non_calculable_ne_valide_pas():
    v = pm.verdict({'T_p': None, 'T_b': 0.0, 'T_r': 0.0, 'E_m': 0.0})
    assert v == {'validated': False, 'reason': 'non calculable : T_p'}


def test_les_petites_taches_sont_retirees_la_terre_enclavee_reste():
    basin = np.zeros((100, 100), bool)
    basin[50:, :] = True
    basin[70:75, 40:45] = False                              # jetée de 25 pixels dans l'eau
    basin[10, 10] = basin[20, 30] = True                     # taches d'eau sur la terre
    out = pm.remove_small_water(basin)
    assert not out[10, 10] and not out[20, 30] and not out[70:75, 40:45].any() and out[50:70, :].all()


def test_controle_d_un_port_depuis_le_cache_du_moteur():
    basin = truth_water()
    legacy = basin.copy()
    cached = {'basin': engine.encode_mask(basin), 'permanent': engine.encode_mask(np.zeros(SHAPE, bool)),
              'legacy': engine.encode_mask(legacy), 'bbox_key': engine._bbox_key(BBOX),
              'version': engine.MASK_VERSION, 'built_at': '2026-11-02T21:50:00'}
    wc_for = lambda shape: pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', BBOX, shape)  # noqa
    out = pm.check_port({'code': 'SGSIN', 'bbox': BBOX}, cached, wc_for)
    assert out['verdict']['validated'] and out['built_at'] == '2026-11-02T21:50:00'
    assert out['exploratory_legacy_25_cleaned']['T_b'] == out['current']['T_b']
    missing = pm.check_port({'code': 'SGSIN', 'bbox': BBOX}, None, wc_for)
    assert missing == {'port': 'SGSIN', 'error': 'engine_water_mask_missing'}


def test_les_tuiles_lues_sont_celles_de_l_emprise():
    asked = []

    def get(url):
        asked.append(url)
        return None
    wc = pm.sample_worldcover(get, 'https://x/{z}/{x}/{y}.png?q', BBOX, SHAPE)
    n = 2 ** pm.WC_ZOOM
    x0 = int((BBOX[0] + 180) / 360 * n)
    x1 = int((BBOX[2] + 180) / 360 * n)
    assert (wc == pm.UNKNOWN).all() and len(asked) == len(set(asked))
    assert asked and all(x0 <= int(u.split("/")[-2]) <= x1 for u in asked)


# ── Lanceur des 19 ports (port_masks_check.py) ──────────────────────────────────────────────────────────────────────

def test_le_rapport_des_ports_dit_le_verdict_et_les_echecs(tmp_path):
    from Flask.modules.satellite import port_masks_check as pmc
    basin = truth_water()
    good = {'basin': engine.encode_mask(basin), 'permanent': engine.encode_mask(np.zeros(SHAPE, bool)),
            'legacy': engine.encode_mask(basin), 'bbox_key': engine._bbox_key(BBOX),
            'version': engine.MASK_VERSION, 'built_at': '2026-11-02T21:50:00'}
    bad_basin = basin.copy()
    bad_basin[5:25, 20:80] = True
    bad = {**good, 'basin': engine.encode_mask(bad_basin)}
    cache = {'port:watermask:AAAAA': good, 'port:watermask:BBBBB': bad}

    def cache_get(key):
        return (cache.get(key), {'source': 'sqlite', 'age_days': 37.1} if key in cache else {'source': None})

    def wc_for_port(bbox):
        return lambda shape: pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', bbox, shape)
    report = pmc.run({'AAAAA': BBOX, 'BBBBB': BBOX, 'CCCCC': BBOX}, cache_get, wc_for_port,
                     out_path=str(tmp_path / 'r.json'))
    assert report['ports']['AAAAA']['verdict']['validated'] is True
    assert report['ports']['BBBBB']['verdict']['validated'] is False
    assert report['ports']['CCCCC']['error'] == 'engine_water_mask_missing'
    text = pmc.summary(report)
    assert '1 masque(s) validé(s) sur 3' in text and 'NON VALIDÉ' in text and 'CCCCC' in text
    assert 'occupancy' not in (tmp_path / 'r.json').read_text(encoding='utf-8')


def test_un_port_en_echec_n_arrete_pas_les_autres(tmp_path):
    from Flask.modules.satellite import port_masks_check as pmc
    basin = truth_water()
    good = {'basin': engine.encode_mask(basin), 'permanent': engine.encode_mask(np.zeros(SHAPE, bool)),
            'legacy': engine.encode_mask(basin), 'bbox_key': engine._bbox_key(BBOX),
            'version': engine.MASK_VERSION}

    def wc_for_port(bbox):
        def classes(shape):
            if bbox[0] < 0:
                raise IOError('tuiles injoignables')
            return pm.sample_worldcover(fake_worldcover(), 'https://x/{z}/{x}/{y}.png?q', bbox, shape)
        return classes
    other = [-1.0, 1.255, -0.945, 1.285]
    cache = {'port:watermask:AAAAA': good, 'port:watermask:ZZZZZ': {**good, 'bbox_key': engine._bbox_key(other)}}
    report = pmc.run({'ZZZZZ': other, 'AAAAA': BBOX}, lambda k: (cache.get(k), {'source': 'redis'}), wc_for_port,
                     out_path=str(tmp_path / 'r.json'))
    assert report['ports']['ZZZZZ']['error'].startswith('OSError') and report['ports']['AAAAA']['verdict']['validated']


# ── Essai des règles du bassin (port_masks_explore.py) ──────────────────────────────────────────────────────────────

def scene(b3, b8, b11, scl, shape=(20, 20)):
    return np.stack([np.full(shape, v, float) for v in (b3, b8, b11, scl, 1)])


def test_le_proche_infrarouge_ecarte_un_terre_plein_que_le_mndwi_prend_pour_de_l_eau():
    """Conteneurs peints : vert > infrarouge moyen (MNDWI > 0,1) mais proche infrarouge élevé ; eau : sombre partout."""
    from Flask.modules.satellite import port_masks_explore as px
    shape = (20, 20)
    yard = scene(0.12, 0.30, 0.08, 5)                    # MNDWI = 0,2 ; B08 > B03
    water = scene(0.08, 0.03, 0.01, 6)
    scenes = []
    for k in range(10):
        a = water.copy()
        a[:, :, :10] = yard[:, :, :10]                    # moitié ouest : terre-plein
        scenes.append(a)
    acc = px.accumulate(scenes, shape)
    r = px.rules(acc)
    assert r['moteur'][0][:, :10].all() and r['B'][0][:, :10].all()          # le MNDWI seul le prend pour de l'eau
    assert not r['B + proche infrarouge'][0][:, :10].any() and r['B + proche infrarouge'][0][:, 10:].all()


def test_une_vue_nuageuse_ne_compte_pas_et_trop_peu_de_vues_ne_fait_pas_d_eau():
    from Flask.modules.satellite import port_masks_explore as px
    water = scene(0.08, 0.03, 0.01, 6)
    cloud = scene(0.5, 0.5, 0.5, 9)
    acc = px.accumulate([water] * 5 + [cloud] * 5, (20, 20))
    assert (acc['clear'] == 5).all()
    r = px.rules(acc)
    assert r['moteur'][0].all() and not r['B'][0].any()   # 5 vues claires : moins que les 8 exigées par B


# ── Lecture des tuiles par le moteur (S33) ────────────────────────────────────────────────────────────────────────────

class FakeResponse:
    def __init__(self, status, content=b'', payload=None):
        self.status_code, self.content, self._payload = status, content, payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise IOError(f'HTTP {self.status_code}')

    def json(self):
        return self._payload


class FakeSession:
    """Planetary Computer simulé : `status(x)` donne le code HTTP de la tuile de colonne x (200 : tuile de
    `fake_worldcover` en PNG ; 404 : « No assets found », réponse réelle hors de l'emprise de WorldCover, essayée le
    10/12/2026 en plein Pacifique et en mer du Nord)."""

    def __init__(self, status):
        self.status, self.tiles = status, fake_worldcover()

    def post(self, url, json=None, timeout=None):
        return FakeResponse(200, payload={'searchid': 'abc'})

    def get(self, url, timeout=None):
        import io
        from PIL import Image
        x = int(url.split('?')[0].split('/')[-2])
        code = self.status(x)
        if code != 200:
            return FakeResponse(code, b'{"error":{"code":"ResourceNotFound","message":"No assets found"}}')
        buf = io.BytesIO()
        Image.fromarray(self.tiles(url)).save(buf, format='PNG')
        return FakeResponse(200, buf.getvalue())


def _tile_columns():
    lon, _ = pm.grid_lonlat(BBOX, SHAPE)
    return (((lon + 180) / 360 * 256 * 2 ** pm.WC_ZOOM) // 256).astype(int)


def test_une_tuile_hors_de_worldcover_laisse_ses_pixels_inconnus_sans_arreter_le_controle():
    cols = _tile_columns()
    first = int(cols.min())
    assert len(set(cols.ravel().tolist())) > 1                   # l'emprise couvre plusieurs tuiles
    wc = pm.fetch_worldcover_classes(BBOX, SHAPE, session=FakeSession(lambda x: 404 if x == first else 200))
    assert (wc[cols == first] == pm.UNKNOWN).all()
    _, lat = pm.grid_lonlat(BBOX, SHAPE)
    far = (np.abs(lat - COAST_LAT) > 0.0002) & (cols != first)
    assert ((wc[far] == 80) == truth_water()[far]).all()


def test_une_erreur_du_serveur_rend_le_controle_impossible():
    first = int(_tile_columns().min())
    with pytest.raises(IOError):
        pm.fetch_worldcover_classes(BBOX, SHAPE, session=FakeSession(lambda x: 503 if x == first else 200))


def test_aucune_tuile_rend_le_controle_impossible():
    with pytest.raises(IOError):
        pm.fetch_worldcover_classes(BBOX, SHAPE, session=FakeSession(lambda x: 404))
