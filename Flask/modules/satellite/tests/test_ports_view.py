"""
Vue des ports dans le panneau satellite (protocole C de `protocols/port_water_masks.md`, S35) : `routes_ports.py`.

Fonction nouvelle : sur l'ancien code, ces routes n'existent pas (404) et chaque test y échoue.

Doublures : un cache en mémoire au format du moteur (`encode_mask`, mêmes clés), un catalogue d'ASF simulé. Elles
prouvent ce que la vue lit et montre (zones, verdict, raisons, aucune requête à Copernicus), pas les masques réels : sur
le serveur, après le premier balayage du moteur S33, `/satellite/api/ports` les donne (audit, § 8.6).
"""

import io
import time

import numpy as np
import pytest
from flask import Flask
from PIL import Image

from Flask.modules.satellite import port_engine as pe
from Flask.modules.satellite import routes_ports as rp
from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS

PORTS = {p['code']: p for p in STRATEGIC_PORTS}
H, W = 60, 80
BUILT = '2026-12-11T05:41:00'


def masks():
    """Terre à l'ouest (colonnes 0 à 29), bassin à l'est ; eau permanente au-delà de la colonne 60."""
    basin = np.zeros((H, W), bool)
    basin[:, 30:] = True
    permanent = np.zeros((H, W), bool)
    permanent[:, 60:] = True
    return {'legacy': basin, 'basin': basin, 'permanent': permanent}


def cached(code, version=pe.MASK_VERSION, built_at=BUILT, **extra):
    m = masks()
    return {**{k: pe.encode_mask(v) for k, v in m.items()}, 'bbox_key': pe._bbox_key(PORTS[code]['bbox']),
            'version': version, 'window_days': 120, 'built_at': built_at, **extra}


CHECK_OK = {'validated': True, 'reason': None, 'T_p': 0.04, 'T_b': 0.01, 'T_r': 0.0, 'E_m': 0.07,
            'reference': 'ESA WorldCover 2021 (v2.0.0)', 'checked_at': '2026-12-11T05:42:00', 'mask_built_at': BUILT}
CHECK_BAD = dict(CHECK_OK, validated=False, reason='T_p 51% > 25%; T_b 19% > 10%', T_p=0.51, T_b=0.19)


@pytest.fixture
def store():
    return {
        'port:watermask:CNSHA': cached('CNSHA'), 'port:watermask_check:CNSHA': CHECK_OK,
        'port:watermask:SGSIN': cached('SGSIN'), 'port:watermask_check:SGSIN': CHECK_BAD,
        'port:watermask:BEANR': {'absent': True, 'bbox_key': pe._bbox_key(PORTS['BEANR']['bbox']),
                                 'version': pe.MASK_VERSION, 'built_at': BUILT},
        'port:watermask:DEHAM': cached('DEHAM', version=2),
        'port:watermask:KRPUS': cached('KRPUS'),                      # contrôle absent
        'port:watermask:NLRTM': cached('NLRTM'),
        'port:watermask_check:NLRTM': dict(CHECK_OK, mask_built_at='2026-11-02T21:30:00'),   # autre masque
    }


@pytest.fixture
def client(store, monkeypatch):
    def no_copernicus(*a, **k):
        raise AssertionError('la vue ne fait aucune requête à Copernicus')
    monkeypatch.setattr(pe, 'process', no_copernicus)
    monkeypatch.setattr(pe, 'fetch_water_masks', no_copernicus)
    calls = []

    def asf(port):
        calls.append(port['code'])
        return {'success': True, 'source': "catalogue public d'ASF (NISAR, GCOV)",
                'passes': [{'at': '2026-12-08T22:14:05+00:00', 'date': '2026-12-08',
                            'collections': ['NISAR_L2_GCOV_V1']}]}
    app = Flask(__name__)
    app.register_blueprint(rp.create_ports_blueprint(store.get, lambda k, v, ttl: store.__setitem__(k, v), nisar=asf))
    c = app.test_client()
    c.asf_calls = calls
    return c


def test_the_list_says_the_state_of_each_engine_mask(client):
    body = client.get('/satellite/api/ports').get_json()
    states = {p['code']: p['mask'] for p in body['ports']}
    assert body['success'] and len(states) == len(STRATEGIC_PORTS)
    assert states['CNSHA']['state'] == 'ready' and states['CNSHA']['check']['validated'] is True
    assert states['SGSIN']['check'] == dict({k: CHECK_BAD.get(k) for k in states['SGSIN']['check']})
    assert states['BEANR']['state'] == 'absent' and 'vues claires' in states['BEANR']['reason']
    assert states['DEHAM']['state'] == 'outdated' and 'version 2' in states['DEHAM']['reason']
    assert states['ZADUR']['state'] == 'missing'
    assert 'masks' not in states['CNSHA']                                   # rien d'interne n'est publié


def test_a_check_is_shown_only_for_the_mask_it_judged(client):
    assert client.get('/satellite/api/ports/KRPUS').get_json()['mask']['check'] is None
    nl = client.get('/satellite/api/ports/NLRTM').get_json()['mask']
    assert nl['check'] is None and 'autre masque' in nl['check_reason']


def test_the_detail_gives_the_zones_of_the_measurement_with_their_areas(client):
    body = client.get('/satellite/api/ports/cnsha').get_json()
    assert body['code'] == 'CNSHA' and body['mask']['built_at'] == BUILT and body['mask']['window_days'] == 120
    zones = body['zones']
    z = pe.berth_zones(masks()['basin'], masks()['permanent'])
    assert zones['berth']['pixels'] == int(z['berth'].sum()) > 0
    assert zones['permanent']['pixels'] == int(z['permanent'].sum())
    assert sum(zones[n]['pixels'] for n, _, _ in rp.ZONES) == int(masks()['basin'].sum())      # tout le bassin
    assert [x['zone'] for x in body['legend']] == ['edge', 'open', 'permanent', 'berth']
    assert all(zones[n]['hectares'] >= 0 for n, _, _ in rp.ZONES) and len(zones['pixel_m']) == 2


def test_the_zones_image_covers_the_mask_grid_with_land_left_transparent(client):
    resp = client.get('/satellite/api/ports/SGSIN/zones.png')
    assert resp.status_code == 200 and resp.mimetype == 'image/png'
    img = np.array(Image.open(io.BytesIO(resp.data)))
    assert img.shape == (H, W, 4)
    assert img[30, 10, 3] == 0                                             # terre : transparente
    assert tuple(img[30, 30]) == rp.ZONES[0][2]                            # bord du bassin (0 à 20 m)
    assert tuple(img[30, 36]) == rp.ZONES[3][2]                            # postes réels
    assert tuple(img[30, 75]) == rp.ZONES[2][2]                            # eau permanente


@pytest.mark.parametrize('code,state', [('BEANR', 'absent'), ('DEHAM', 'outdated'), ('ZADUR', 'missing')])
def test_no_image_without_a_mask_the_engine_uses(client, code, state):
    resp = client.get(f'/satellite/api/ports/{code}/zones.png')
    assert resp.status_code == 404 and resp.get_json()['state'] == state and resp.get_json()['error']


def test_an_unknown_port_is_refused(client):
    assert client.get('/satellite/api/ports/XXXXX').status_code == 404
    assert client.get('/satellite/api/ports/XXXXX/zones.png').status_code == 404


def test_the_last_nisar_passes_are_read_once_then_kept(client, store):
    first = client.get('/satellite/api/ports/CNSHA/nisar').get_json()
    assert first['passes'][0]['date'] == '2026-12-08'
    client.get('/satellite/api/ports/CNSHA/nisar')
    assert client.asf_calls == ['CNSHA']                                   # gardé : une seule lecture du catalogue


def test_an_unreachable_catalogue_says_so(store):
    def down(port):
        raise OSError('timeout')
    app = Flask(__name__)
    app.register_blueprint(rp.create_ports_blueprint(store.get, lambda k, v, ttl: store.__setitem__(k, v), nisar=down))
    c = app.test_client()
    resp = c.get('/satellite/api/ports/CNSHA/nisar')
    assert resp.status_code == 502 and "ASF" in resp.get_json()['error'] and resp.get_json()['passes'] == []
    again = c.get('/satellite/api/ports/CNSHA/nisar')                       # échec gardé dix minutes, toujours dit
    assert again.status_code == 502 and store['port:nisar_passes:CNSHA']['fetched_at'] < time.time()


def test_the_asf_reader_groups_products_into_passes():
    class Session:
        def get(self, url, params=None, timeout=None):
            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {'features': [{'properties': {'startTime': t, 'collectionName': 'NISAR_L2_GCOV_V1'}}
                                         for t in ('2026-11-26T22:14:05Z', '2026-12-08T22:14:05Z',
                                                   '2026-12-08T22:14:40Z')]}
            return R()
    out = rp.nisar_passes(PORTS['CNSHA'], session=Session())
    assert [p['date'] for p in out['passes']] == ['2026-12-08', '2026-11-26']      # deux cadres, un passage


# ── Mesure publiée (lien avec le Quant-Lab, onglet Logistique) ────────────────────────────────────────────────────

MEASURED = {'port': 'Shanghai', 'code': 'CNSHA', 'occupancy': 62.4, 'method': 'sar', 'error': None,
            'acquired_at': '2026-12-11T09:52:13Z', 'scanned_at': '2026-12-11T13:41:02', 'anchorage_ships': 7,
            'variation': {'points': 4.1, 'baseline': 58.3, 'low': 51.0, 'high': 66.0, 'n': 4,
                          'from': '2026-11-29T09:52:10Z', 'to': '2026-12-08T09:52:11Z'},
            'ais': {'status': 'counted', 'moored': 12}, 'capacity_teu': 49000}
NOT_VALIDATED = {'port': 'Singapour', 'code': 'SGSIN', 'occupancy': None, 'method': None,
                 'error': 'mask_not_validated', 'scanned_at': '2026-12-11T13:41:02',
                 'estimate': {'value': 64.0, 'low': 60.0, 'high': 70.0, 'n': 3}}


def test_the_detail_gives_the_published_measure_as_the_quant_lab_reads_it(client, store):
    store['port:occupancy:CNSHA'] = MEASURED
    m = client.get('/satellite/api/ports/CNSHA').get_json()['measure']
    assert (m['occupancy'], m['method'], m['acquired_at']) == (62.4, 'sar', '2026-12-11T09:52:13Z')
    assert m['variation']['points'] == 4.1 and m['anchorage_ships'] == 7
    assert 'ais' not in m and 'capacity_teu' not in m                       # seulement la mesure et ses écarts


def test_a_port_without_value_says_why_and_no_scan_gives_no_measure(client, store):
    store['port:occupancy:SGSIN'] = NOT_VALIDATED
    m = client.get('/satellite/api/ports/SGSIN').get_json()['measure']
    assert m['occupancy'] is None and m['error'] == 'mask_not_validated'
    assert client.get('/satellite/api/ports/ZADUR').get_json()['measure'] is None
