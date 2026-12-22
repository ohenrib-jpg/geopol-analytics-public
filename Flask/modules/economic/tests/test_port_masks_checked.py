"""
Masques d'eau des ports contrôlés avant usage (audit satellite, § 37.10 à 37.15 ; `protocols/port_water_masks.md`, A et
B ; décisions Q24 de l'auteur du 10/12/2026 : « masque non validé » pour un port qui échoue au contrôle, bassin B avec
le proche infrarouge sur 120 jours).

Sur le moteur d'avant (`aaa82ed`), 18 cas échouent et 3 passent : ceux de l'eau turbide, des vues nuageuses et du poste
occupé 9 fois sur 10, comportements conservés. Défauts corrigés : l'evalscript comptait comme eau un terre-plein de
conteneurs peints (MNDWI > 0,1, proche infrarouge élevé) ; le bassin était l'eau de 5 % des vues claires, 3 vues
suffisaient ; la fenêtre était de 60 jours ; aucun contrôle ne précédait la mesure ; un port sans masque rendait None.
Doublures : images Copernicus et WorldCover fabriquées ; elles prouvent la règle et son application, pas ce que valent
les masques réels (commande de contrôle au § 8.6 de l'audit).
"""

import json
import shutil
import subprocess

import numpy as np
import pytest

from Flask.modules.satellite import port_engine as pe

H, W = 60, 80
PORT = {'code': 'TEST', 'bbox': [54.64, 24.80, 54.67, 24.835]}


# ── L'evalscript, exécuté tel qu'envoyé à Copernicus (Node) ────────────────────────────────────────────────────────

def run_evalscript(samples):
    node = shutil.which('node')
    assert node, 'Node est requis pour exécuter l\'evalscript (il sert aussi aux tests JavaScript du dépôt)'
    script = pe.EVALSCRIPT_WATER_FREQ + f'\nconsole.log(JSON.stringify(evaluatePixel({json.dumps(samples)})));\n'
    out = subprocess.run([node, '-e', script], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def sample(b03, b08, b11, scl, data=1):
    return {'SCL': scl, 'B03': b03, 'B08': b08, 'B11': b11, 'dataMask': data}


def test_un_terre_plein_de_conteneurs_peints_n_est_pas_de_l_eau():
    """MNDWI = (0,12 − 0,08) / 0,20 = 0,2 > 0,1, mais le proche infrarouge (0,30) dépasse le vert (0,12) : pas d'eau."""
    freq, clear, _ = run_evalscript([sample(0.12, 0.30, 0.08, 5)] * 10)
    assert clear == 10 and freq == 0                    # avant : 100


def test_l_eau_meme_turbide_reste_de_l_eau():
    turbid = sample(0.10, 0.07, 0.02, 6)                # eau chargée : proche infrarouge plus faible que le vert
    clear_water = sample(0.06, 0.02, 0.01, 6)
    freq, clear, _ = run_evalscript([turbid] * 5 + [clear_water] * 5)
    assert (freq, clear) == (100, 10)


def test_les_nuages_ne_comptent_pas():
    freq, clear, _ = run_evalscript([sample(0.06, 0.02, 0.01, 6)] * 4 + [sample(0.5, 0.5, 0.5, 9)] * 6)
    assert (freq, clear) == (100, 4)


# ── Construction du bassin (B) ──────────────────────────────────────────────────────────────────────────────────────

def frequency(water_cols=40):
    """Terre à l'ouest, eau à l'est, quai fréquenté (eau 60 % du temps) sur les dix premières colonnes d'eau."""
    freq = np.zeros((H, W), np.int32)
    freq[:, water_cols:] = 100
    freq[:, water_cols:water_cols + 10] = 60
    return freq


def test_une_eau_vue_une_seule_fois_n_entre_pas_dans_le_bassin():
    freq = frequency()
    freq[:, 30:40] = 5                                   # vu en eau 1 fois sur 20 : ombre, toit sombre
    masks = pe.masks_from_frequency(freq, np.full((H, W), 20))
    assert not masks['basin'][:, 30:40].any()            # avant : dans le bassin (seuil de 5 %)
    clear = np.full((H, W), 20)
    clear[:, 30:40] = 8
    freq[:, 30:40] = 12                       # 1 vue en eau sur 8 (12,5 %) : au-dessus de 10 %, une seule fois
    assert not pe.masks_from_frequency(freq, clear)['basin'][:, 30:40].any()


def test_un_poste_occupe_neuf_fois_sur_dix_reste_dans_le_bassin():
    freq = frequency()
    freq[:, 30:40] = 10                                  # eau 2 fois sur 20 : poste occupé 90 % du temps
    assert pe.masks_from_frequency(freq, np.full((H, W), 20))['basin'][:, 30:40].all()


def test_trop_de_pixels_peu_vus_pas_de_masque():
    clear = np.full((H, W), 20)
    clear[:, :20] = 5                                    # un quart de l'emprise vue moins de 8 fois
    assert pe.masks_from_frequency(frequency(), clear) is None          # avant : masque construit (3 vues)
    clear[:, :20] = 8
    assert pe.masks_from_frequency(frequency(), clear) is not None


def test_les_petites_taches_d_eau_sont_retirees_la_terre_enclavee_reste():
    freq = frequency()
    freq[5:7, 5:7] = 100                                 # tache sur la terre
    freq[30:34, 50:54] = 0                               # jetée dans l'eau
    masks = pe.masks_from_frequency(freq, np.full((H, W), 20))
    assert not masks['basin'][5:7, 5:7].any() and not masks['basin'][30:34, 50:54].any()


def test_le_masque_est_construit_sur_120_jours_en_une_requete(monkeypatch):
    from datetime import datetime
    spans = []

    def process(token, payload, timeout=60):
        rng = payload['input']['data'][0]['dataFilter']['timeRange']
        spans.append((datetime.fromisoformat(rng['to'][:-1]) - datetime.fromisoformat(rng['from'][:-1])).days)
        assert 'B08' in payload['evalscript']
        return np.dstack([frequency(), np.full((H, W), 20), np.zeros((H, W))]).astype(np.uint8), {}
    monkeypatch.setattr(pe, 'process', process)
    masks = pe.fetch_water_masks(PORT, 't')
    assert spans == [120] and masks['window_days'] == 120               # avant : 60 jours d'abord


# ── Contrôle avant usage (A) et « masque non validé » ──────────────────────────────────────────────────────────────

def cached_masks():
    masks = pe.masks_from_frequency(frequency(), np.full((H, W), 20))
    return {**{k: pe.encode_mask(m) for k, m in masks.items()}, 'bbox_key': pe._bbox_key(PORT['bbox']),
            'version': pe.MASK_VERSION, 'built_at': '2026-12-11T03:00:00', 'window_days': 120}


def no_copernicus(*a, **k):
    raise AssertionError('aucune requête de mesure pour un masque non validé')


def test_un_masque_non_valide_ne_produit_aucune_valeur(monkeypatch):
    cache = {'port:watermask:TEST': cached_masks()}
    monkeypatch.setattr(pe, 'process', no_copernicus)
    monkeypatch.setattr(pe, 'check_water_mask', lambda port, masks: {
        'validated': False, 'reason': 'T_p 88% > 25%', 'T_p': 0.88, 'T_b': 0.42, 'T_r': 0.28, 'E_m': 0.01})
    out = pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert out['occupancy'] is None and out['error'] == 'mask_not_validated' and out['method'] is None
    assert out['mask_check']['reason'] == 'T_p 88% > 25%' and out['basis'] == pe.METHOD
    stored = cache['port:watermask_check:TEST']
    assert stored['validated'] is False and stored['mask_built_at'] == '2026-12-11T03:00:00'
    assert 'port:engine:TEST' not in cache                               # rien n'est gardé comme mesure


def test_le_controle_est_garde_avec_le_masque_et_n_est_pas_refait(monkeypatch):
    cache = {'port:watermask:TEST': cached_masks()}
    calls = []
    monkeypatch.setattr(pe, 'process', no_copernicus)
    monkeypatch.setattr(pe, 'check_water_mask', lambda port, masks: calls.append(1) or {
        'validated': False, 'reason': 'T_b 12% > 10%'})
    for _ in range(2):
        pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert calls == [1]
    cache['port:watermask:TEST'] = {**cached_masks(), 'built_at': '2026-12-25T03:00:00'}   # masque reconstruit
    pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert calls == [1, 1]


def test_un_controle_impossible_ne_valide_pas_et_sera_refait(monkeypatch):
    cache = {'port:watermask:TEST': cached_masks()}
    monkeypatch.setattr(pe, 'process', no_copernicus)

    def unreachable(bbox, shape, session=None):
        raise IOError('WorldCover injoignable')
    from Flask.modules.satellite import port_masks
    monkeypatch.setattr(port_masks, 'fetch_worldcover_classes', unreachable)
    out = pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert out['error'] == 'mask_not_validated' and out['mask_check']['retry'] is True
    assert out['mask_check']['reason'].startswith('contrôle impossible')
    ok = {'validated': True, 'reason': None, 'T_p': 0.0, 'T_b': 0.0, 'T_r': 0.0, 'E_m': 0.0}
    monkeypatch.setattr(pe, 'check_water_mask', lambda port, masks: ok)
    s1 = {'occupancy': 40.0, 'source': 'sentinel-1', 'acquired_at': '2026-12-11T05:50:00Z'}
    monkeypatch.setattr(pe, 'measure_s1', lambda *a, **k: s1)
    monkeypatch.setattr(pe, 'measure_s2', lambda *a, **k: {'occupancy': None, 'error': 'cloud_cover'})
    out = pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert out['occupancy'] == 40.0 and out['mask_check']['validated'] is True    # refait, puis mesuré


def test_un_port_sans_masque_le_dit_et_n_est_pas_reconstruit_a_chaque_balayage(monkeypatch):
    """Trop peu de vues claires (Anvers à l'automne, essai du 10/12/2026 : la moitié de l'emprise vue moins de 8 fois
    en 120 jours) : pas de masque. Le port le dit (`no_water_mask`, avec la raison) au lieu de « moteur indisponible »,
    et les balayages suivants (trois par jour) ne redemandent pas 120 jours d'images tant que l'absence est gardée."""
    calls = []

    def process(token, payload, timeout=60):
        calls.append(payload['input']['data'][0]['type'])
        if payload['evalscript'] != pe.EVALSCRIPT_WATER_FREQ:
            raise AssertionError('aucune requête de mesure sans masque')
        return np.dstack([frequency(), np.full((H, W), 2), np.zeros((H, W))]).astype(np.uint8), {}
    monkeypatch.setattr(pe, 'process', process)
    monkeypatch.setattr(pe, 'check_water_mask', no_copernicus)
    cache, ttls = {}, {}

    def put(k, v, ttl):
        cache[k], ttls[k] = v, ttl
    out = pe.measure_port(PORT, 't', cache.get, put)
    assert out is not None and out['occupancy'] is None and out['method'] is None      # avant : None
    assert out['error'] == 'no_water_mask' and 'vues claires' in out['reason'] and out['basis'] == pe.METHOD
    assert calls == ['sentinel-2-l2a'] and ttls['port:watermask:TEST'] == pe.MASK_ABSENT_TTL_S
    assert pe.measure_port(PORT, 't', cache.get, put)['error'] == 'no_water_mask'
    assert calls == ['sentinel-2-l2a']                                   # pas de nouvelle requête
    cache.pop('port:watermask:TEST')                                     # absence expirée : nouvel essai
    pe.measure_port(PORT, 't', cache.get, put)
    assert calls == ['sentinel-2-l2a'] * 2


def test_le_controle_reel_lit_worldcover_et_applique_la_regle_a(monkeypatch):
    from Flask.modules.satellite import port_masks
    masks = pe.masks_from_frequency(frequency(), np.full((H, W), 20))
    land = np.full((H, W), 50, np.int16)
    land[:, 40:] = 80                                    # WorldCover : bâti à l'ouest, eau à l'est, comme le masque
    monkeypatch.setattr(port_masks, 'fetch_worldcover_classes', lambda bbox, shape, session=None: land)
    check = pe.check_water_mask(PORT, masks)
    assert check['validated'] is True and check['T_p'] == 0.0 and check['reference'].startswith('ESA WorldCover')
    land[:, 40:60] = 50                                  # la moitié du bassin est de la terre pour WorldCover
    assert pe.check_water_mask(PORT, masks)['validated'] is False


def test_un_masque_de_l_ancienne_construction_est_reconstruit():
    old = {**cached_masks(), 'version': 2}
    assert pe._cached_masks(old, pe._bbox_key(PORT['bbox'])) is None


def test_la_methode_change_de_nom_les_series_sont_coupees():
    from Flask.modules.weak_signals import recorders
    assert pe.METHOD == 'postes_reels_controles'
    new = recorders._ports({'method': pe.METHOD, 'global_index': 45.0})
    former = recorders._ports({'method': 'postes_reels', 'global_index': 45.0})
    assert {m for m, _, _ in new} == {'log.port_berths_checked'}
    assert {m for m, _, _ in former} == {'log.port_berth_occupancy'}


def test_nisar_ne_lit_que_des_masques_valides():
    from Flask.modules.satellite import nisar_occupancy as no
    entry = cached_masks()
    store = {'port:watermask:TEST': entry,
             'port:watermask_check:TEST': {'validated': False, 'mask_built_at': entry['built_at']}}
    assert no.engine_masks(PORT, store.get) is None
    store['port:watermask_check:TEST'] = {'validated': True, 'mask_built_at': entry['built_at']}
    assert no.engine_masks(PORT, store.get) is not None
    store['port:watermask_check:TEST'] = {'validated': True, 'mask_built_at': 'autre'}
    assert no.engine_masks(PORT, store.get) is None


@pytest.mark.parametrize('lang', ['fr', 'en', 'es', 'zh', 'ru'])
def test_la_nouvelle_mesure_des_signaux_faibles_est_traduite(lang):
    from pathlib import Path
    root = Path(__file__).resolve().parents[4]
    text = (root / 'static' / 'i18n' / f'{lang}.json').read_text(encoding='utf-8')
    assert '"log_port_berths_checked"' in text
