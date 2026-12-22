"""
Moteur d'occupation portuaire (API Process) : traitements sur scènes synthétiques
(quai, écho des murs de quai, navires à quai, navire en rade, nuages, sans données).
"""

import io
import json
import tarfile
from datetime import datetime

import numpy as np
import pytest
from PIL import Image

from Flask.modules.satellite import port_engine as pe

H, W, LAND = 120, 120, 40          # terre : colonnes < 40, eau au-delà
BERTH_SHIPS = [(20, 51), (70, 91)]  # navires à quai (lignes), colonnes 42-47
ANCHOR = (100, 106, 90, 101)        # navire au mouillage


def _water():
    water = np.zeros((H, W), bool)
    water[:, LAND:] = True
    return water


def _sar_scene(ships=True, seed=0):
    rng = np.random.default_rng(seed)
    lin = 10 ** (-22 / 10) * rng.gamma(4.0, 1 / 4.0, (H, W))     # eau + chatoiement
    db = 10 * np.log10(lin)
    db[:, :LAND] = -8 + rng.normal(0, 2, (H, LAND))               # terre / terminaux
    db[:, LAND:LAND + 2] = 2                                      # écho du mur de quai
    if ships:
        for r0, r1 in BERTH_SHIPS:
            db[r0:r1, LAND + 2:LAND + 8] = 3
        r0, r1, c0, c1 = ANCHOR
        db[r0:r1, c0:c1] = 3
    code = np.clip(np.round((np.clip(db, pe.DB_MIN, pe.DB_MAX) - pe.DB_MIN) * pe.DB_SCALE), 0, 255)
    return code.astype(np.uint8)


def test_sar_detects_berthed_and_anchored_ships_not_the_quay_echo():
    water, valid = _water(), np.ones((H, W), bool)
    zones = pe.water_zones(water)
    det = pe.detect_ships_sar(_sar_scene(), valid, zones['water'])
    metrics = pe.occupancy_metrics(det['ships'], valid, zones)
    expected = sum(r1 - r0 for r0, r1 in BERTH_SHIPS) / H * 100       # ~43 %
    assert metrics['occupancy'] == pytest.approx(expected, abs=6)
    assert metrics['anchorage_ships'] == 1
    assert det['count'] == 3

    empty = pe.detect_ships_sar(_sar_scene(ships=False), valid, zones['water'])
    assert pe.occupancy_metrics(empty['ships'], valid, zones)['occupancy'] < 3


def test_lee_filter_reduces_speckle_but_keeps_edges():
    rng = np.random.default_rng(1)
    img = np.where(np.arange(64)[None, :] < 32, 10.0, 50.0) * rng.gamma(4, 0.25, (64, 64))
    out = pe.lee_filter(img)
    assert out[:, 5:25].std() < img[:, 5:25].std() * 0.7
    assert out[:, 40:60].mean() - out[:, 5:25].mean() > 30


def test_optical_counts_non_water_pixels_in_the_basin_and_skips_clouds():
    water = _water()
    zones = pe.water_zones(water)
    scl = np.where(water, 6, 5).astype(np.uint8)
    mndwi = np.where(water, 150, 60).astype(np.uint8)
    for r0, r1 in BERTH_SHIPS:
        scl[r0:r1, LAND:LAND + 8] = 5
        mndwi[r0:r1, LAND:LAND + 8] = 80
    scl[:, 100:] = 9                                    # nuages sur l'eau du large
    valid = np.ones((H, W), bool)
    det = pe.detect_ships_optical(scl, mndwi, valid, zones['water'])
    metrics = pe.occupancy_metrics(det['ships'], det['clear'], zones)
    assert metrics['occupancy'] == pytest.approx(sum(r1 - r0 for r0, r1 in BERTH_SHIPS) / H * 100, abs=3)
    assert metrics['observed_pct'] < 100


def test_mostly_hidden_basin_gives_no_measurement():
    water = _water()
    zones = pe.water_zones(water)
    observed = np.zeros((H, W), bool)
    observed[:20] = True
    m = pe.occupancy_metrics(np.zeros((H, W), bool), observed, zones)
    assert m['occupancy'] is None and m['error'] == 'insufficient_view'


def test_mask_roundtrip_and_output_size():
    mask = np.random.default_rng(2).random((37, 53)) > 0.5
    assert (pe.decode_mask(pe.encode_mask(mask)) == mask).all()
    w, h = pe.output_size([54.64, 24.80, 54.67, 24.835])        # Khalifa, ~3 x 3.9 km
    assert 280 <= w <= 320 and 370 <= h <= 400
    assert max(pe.output_size([0, 0, 5, 5])) == pe.MAX_SIDE_PX


def _png(arr):
    out = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8), 'RGB').save(out, format='PNG')
    return out.getvalue()


def _tar(img, dates):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w') as tar:
        for name, data in (('default.png', _png(img)), ('userdata.json', json.dumps({'dates': dates}).encode())):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_parse_tar_response_with_dates():
    img = np.zeros((10, 12, 3))
    arr, meta = pe.parse_response(_tar(img, ['2026-09-28T05:50:00Z', '2026-09-30T05:50:00Z']),
                                  'application/x-tar')
    assert arr.shape == (10, 12, 3)
    assert pe._latest_date(meta) == '2026-09-30T05:50:00Z'


def test_requests_target_the_right_collections():
    s1 = pe.build_request([1, 2, 1.05, 2.04], 'sentinel-1-grd', pe.EVALSCRIPT_S1, 7,
                          data_filter={'polarization': 'DV'}, processing={'orthorectify': True})
    data = s1['input']['data'][0]
    assert data['type'] == 'sentinel-1-grd' and data['processing']['orthorectify']
    assert data['dataFilter']['timeRange']['from'] < data['dataFilter']['timeRange']['to']
    assert [r['identifier'] for r in s1['output']['responses']] == ['default', 'userdata']
    assert 'VV' in pe.EVALSCRIPT_S1 and 'updateOutputMetadata' in pe.EVALSCRIPT_S1
    assert 'mosaicking: "ORBIT"' in pe.EVALSCRIPT_WATER_FREQ


def test_legacy_fusion_is_kept_for_the_comparison():
    """Ancienne méthode (bande entière, fusion), publiée à côté de la nouvelle pendant la comparaison (addendum 67)."""
    s1 = {'occupancy': 40.0, 'acquired_at': '2026-09-30T05:00:00Z', 'ship_count': 6}
    s2 = {'occupancy': 30.0, 'acquired_at': '2026-09-29T10:00:00Z', 'ship_count': 5}
    f = pe.fuse_legacy(s1, s2)
    assert f['method'] == 'fusion' and f['occupancy'] == 36.0
    old_s2 = dict(s2, acquired_at='2026-09-20T10:00:00Z')
    assert pe.fuse_legacy(s1, old_s2)['method'] == 'sar'
    assert pe.fuse_legacy(None, s2)['method'] == 'optique'
    assert pe.fuse_legacy({'occupancy': None, 'error': 'no_acquisition'}, None)['occupancy'] is None


def _freq_image(freq):
    return np.dstack([freq, np.full(freq.shape, 20), np.zeros(freq.shape)]).astype(np.uint8)


def test_measure_port_uses_cached_masks_and_caches_result(monkeypatch):
    port = {'code': 'TEST', 'bbox': [54.64, 24.80, 54.67, 24.835]}
    cache = {}
    water = _water()
    zeros = np.zeros((H, W), np.uint8)
    full = np.full((H, W), 255, np.uint8)
    s2 = np.dstack([np.where(water, 6, 5), np.where(water, 150, 60), np.where(water, 10, 60)])
    responses = {
        'sentinel-1-grd': (np.dstack([_sar_scene(), full, zeros]), {'dates': ['2026-09-30T05:50:00Z']}),
        'sentinel-2-l2a': (s2, {'dates': ['2026-09-30T10:20:00Z']}),
    }
    calls = []

    def fake_process(token, payload, timeout=60):
        kind = payload['input']['data'][0]['type']
        calls.append(kind)
        return responses[kind]

    monkeypatch.setattr(pe, 'process', fake_process)
    freq = np.where(water, 100, 0)
    freq[:, LAND:LAND + 10] = 60                                    # quai fréquenté sur toute sa longueur
    masks = pe.masks_from_frequency(freq, np.full((H, W), 20))
    bkey = pe._bbox_key(port['bbox'])
    cache['port:watermask:TEST'] = {**{k: pe.encode_mask(m) for k, m in masks.items()}, 'bbox_key': bkey,
                                    'version': pe.MASK_VERSION, 'built_at': '2026-12-11T03:00:00'}
    # Masque contrôlé et validé (Q24, 10/12/2026 : sans contrôle validé, aucune mesure ; vérifié à part par
    # test_port_masks_checked.py)
    cache['port:watermask_check:TEST'] = {'validated': True, 'reason': None, 'mask_built_at': '2026-12-11T03:00:00'}

    result = pe.measure_port(port, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert result['method'] == 'sar' and result['occupancy'] > 20 and result['basis'] == pe.METHOD
    assert result['sources']['s1']['source'] == 'sentinel-1'
    assert calls == ['sentinel-1-grd', 'sentinel-2-l2a']          # masques lus en cache
    # Deuxième appel du jour : mesure servie par le cache, aucune nouvelle requête
    assert pe.measure_port(port, 't', cache.get, lambda *a: None) == result
    assert len(calls) == 2
    moved = dict(port, bbox=[54.60, 24.80, 54.63, 24.835])          # bbox déplacée : tout est recalculé
    monkeypatch.setattr(pe, 'fetch_water_masks', lambda p, t: None)
    # Sans masque sur la nouvelle emprise : pas de valeur, et la raison (audit satellite, § 37.13 ; avant : None,
    # publié « moteur indisponible » par le balayage)
    out = pe.measure_port(moved, 't', cache.get, lambda *a: None)
    assert out['occupancy'] is None and out['error'] == 'no_water_mask' and len(calls) == 2


def test_a_mask_of_the_former_format_is_rebuilt():
    """Le masque d'avant (une seule eau, sans version) ne sert plus : il ne dit ni le bassin ni l'eau permanente."""
    old = {**pe.encode_mask(_water()), 'bbox_key': 'k'}
    assert pe._cached_masks(old, 'k') is None
