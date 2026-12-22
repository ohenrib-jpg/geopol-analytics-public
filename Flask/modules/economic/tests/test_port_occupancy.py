"""
Occupation portuaire Sentinel-2 (méthode WMS) : fenêtre d'acquisition, images
vides, bbox recentrées et aperçu de contrôle.
"""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from Flask.modules.satellite import port_occupancy as po
from Flask.modules.geopolitical.connectors.aisstream import STRATEGIC_PORT_BBOXES


def _png(arr, mode='RGB'):
    out = BytesIO()
    Image.fromarray(arr.astype('uint8'), mode).save(out, format='PNG')
    return out.getvalue()


def _harbour(h=200, w=200, ship_frac=0.0):
    """Moitié gauche terre claire, moitié droite eau sombre (+ navires clairs)."""
    arr = np.zeros((h, w, 3))
    arr[:, : w // 2] = 120
    arr[:, w // 2:] = 8
    ships = int((w // 2) * ship_frac)
    if ships:
        arr[:, w // 2: w // 2 + ships] = 150
    return arr


class _Resp:
    status_code = 200
    headers = {'content-type': 'image/png'}
    content = b'png'


def test_wms_asks_for_latest_scene_over_a_window(monkeypatch):
    # l'instance vient du `.env`, comme sur le serveur : le code n'a plus de valeur par défaut (Q14 de l'audit satellite)
    monkeypatch.setenv('COPERNICUS_WMS_INSTANCE_ID', 'instance-factice-du-test')
    seen = {}
    monkeypatch.setattr(po.requests, 'get', lambda url, params, headers, timeout: seen.update(params) or _Resp())
    assert po._fetch_wms_image(po._PORT_BY_CODE['NLRTM'], 't', 'SWIR', 512) == b'png'
    start, end = seen['TIME'].split('/')
    assert start < end
    assert seen['PRIORITY'] == 'mostRecent' and seen['TRANSPARENT'] == 'TRUE'
    assert seen['MAXCC'] == po.MAX_SCENE_CLOUD_PCT


def test_empty_image_is_no_acquisition_not_zero_occupancy():
    rgba = np.zeros((100, 100, 4))
    result = po.analyze_occupancy(_png(rgba, 'RGBA'), po._PORT_BY_CODE['NLRTM'])
    assert result['occupancy'] is None and result['error'] == 'no_acquisition'
    black = np.zeros((100, 100, 3))
    assert po.analyze_occupancy(_png(black), po._PORT_BY_CODE['NLRTM'])['error'] == 'no_acquisition'


def test_partial_swath_is_excluded_from_the_water_count():
    port = dict(po._PORT_BY_CODE['NLRTM'], basin_ratio=0.5)
    full = po.analyze_occupancy(_png(_harbour()), port)
    rgba = np.dstack([_harbour(), np.full((200, 200), 255)])
    rgba[:40, :, 3] = 0          # 20 % de l'image hors fauchée
    partial = po.analyze_occupancy(_png(rgba, 'RGBA'), port)
    assert partial['occupancy'] is not None
    assert partial['nodata_pct'] == pytest.approx(20.0)
    assert partial['water_ratio'] == pytest.approx(full['water_ratio'], abs=1.0)


def test_bboxes_are_well_formed_and_match_ais_zones():
    ais = {p['code']: p['bbox'] for p in STRATEGIC_PORT_BBOXES}
    for port in po.STRATEGIC_PORTS:
        lon0, lat0, lon1, lat1 = port['bbox']
        assert lon0 < lon1 and lat0 < lat1 and -180 <= lon0 and lon1 <= 180
        assert (lon1 - lon0) < 0.2 and (lat1 - lat0) < 0.2, port['code']
        (alat0, alon0), (alat1, alon1) = ais[port['code']]
        cx, cy = (lon0 + lon1) / 2, (lat0 + lat1) / 2
        assert alon0 <= cx <= alon1 and alat0 <= cy <= alat1, f"{port['code']} : bbox satellite hors zone AIS"


@pytest.mark.parametrize('code,lon,lat', [
    ('CNSHA', 122.07, 30.62),   # Yangshan
    ('USHOU', -94.99, 29.68),   # Barbours Cut
    ('DJJIB', 43.08, 11.595),   # Doraleh
    ('GRPIR', 23.59, 37.95),    # quais conteneurs II-III
])
def test_recentred_ports_cover_their_container_terminal(code, lon, lat):
    b = po._PORT_BY_CODE[code]['bbox']
    assert b[0] <= lon <= b[2] and b[1] <= lat <= b[3]
    assert po._PORT_BY_CODE[code]['bbox_review'] is True


def test_preview_draws_both_frames(monkeypatch):
    calls = {}

    def fake_fetch(port, token, layer, width, bbox=None, days=None, max_cloud=None):
        calls.update(layer=layer, bbox=bbox, days=days, max_cloud=max_cloud)
        return _png(np.full((300, 400, 3), 40))

    monkeypatch.setattr(po, '_fetch_wms_image', fake_fetch)
    port = po._PORT_BY_CODE['AEKHL']
    png = po.render_bbox_preview(port, 't')
    img = np.array(Image.open(BytesIO(png)).convert('RGB'))
    assert calls['layer'] == 'TRUE_COLOR' and calls['max_cloud'] == 20
    frame = calls['bbox']
    assert frame[0] < port['bbox'][0] and frame[2] > port['bbox'][2]
    red = (img[:, :, 0] > 200) & (img[:, :, 1] < 80)
    cyan = (img[:, :, 2] > 200) & (img[:, :, 0] < 40)
    assert red.sum() > 100 and cyan.sum() > 100


def test_khalifa_sans_analogie_avec_jebel_ali():
    """Décision de l'auteur du 08/12/2026 (PR S6) : un port sans mesure s'estime par ses propres passages, jamais par un
    autre port. Le « proxy » de Khalifa (Jebel Ali multiplié par un facteur de taille) est retiré, avec sa configuration ;
    une mesure radar de Khalifa reste telle quelle. Les estimations sont vérifiées dans test_port_ais_estimates.py."""
    from datetime import datetime
    assert not hasattr(po, 'apply_proxy_ports')
    assert 'proxy' not in po._PORT_BY_CODE['AEKHL']
    measured = {'AEJEA': {'occupancy': 60.0, 'method': 'sar', 'acquired_at': '2026-12-07T10:00:00Z'},
                'AEKHL': {'occupancy': 42.0, 'method': 'sar', 'acquired_at': '2026-12-07T10:00:00Z'}}
    out = po.apply_recent_estimates(measured, [], datetime(2026, 12, 8))
    assert out['AEKHL']['occupancy'] == 42.0 and out['AEKHL']['method'] == 'sar'
    assert out['AEKHL']['variation'] is None and out['AEKHL']['variation_reason'] == 'too_few_passes'
