"""
Script de l'étape P0 du protocole NISAR (`nisar_p0.py`, S30 ; protocole `protocols/nisar_ports.md`).

Le script se lance à la main sur le serveur (décision de l'auteur du 09/12/2026) : ces tests le vérifient hors ligne,
avec une fausse session HTTP qui sert un fichier HDF5 fabriqué à la forme décrite par le guide d'ASF (groupe
`/science/LSAR/GCOV/grids/frequencyA`), une fausse redirection vers une adresse signée, et de fausses visites au port.
Ce qu'ils gardent : lecture partielle par blocs, jeton jamais envoyé à l'adresse signée, refus d'un téléchargement
complet, fenêtre du port sur la grille, aucune valeur de rétrodiffusion rapportée (seule la part de remplissage), aucun
jeton ni adresse signée dans le rapport, comptes de visites à l'heure d'un passage. Le fichier fabriqué prouve la
logique, pas la structure réelle des produits NISAR : c'est ce que P0 relève sur le serveur.

Nouveau fichier : il n'existe rien à quoi le comparer sur l'ancien code (`e9f9a83`), où `nisar_p0.py` n'existe pas.
"""

import io
import json

import numpy as np
import pytest

import h5py                              # dépendance ajoutée par S30 (requirements.txt, requirements-ci.txt)

from Flask.modules.satellite import nisar_p0 as p0

EARTHDATA_URL = 'https://nisar.asf.earthdatacloud.nasa.gov/NISAR/X/X.h5'
SIGNED_URL = 'https://bucket.s3.us-west-2.amazonaws.com/X.h5?X-Amz-Signature=abc123'
TOKEN, GFW_TOKEN = 'SECRET-EARTHDATA-TOKEN', 'SECRET-GFW-TOKEN'


def make_h5(nx=60, ny=50, x0=500000.0, y0=3400000.0, step=20.0):
    """Fichier GCOV fabriqué : grille UTM de 20 m, x croissant, y décroissant, quelques pixels de remplissage."""
    buf = io.BytesIO()
    with h5py.File(buf, 'w') as f:
        g = f.create_group('science/LSAR/GCOV/grids/frequencyA')
        hh = np.full((ny, nx), 0.01, dtype='float32')
        hh[:5, :] = np.nan                                   # 5 lignes de remplissage
        g.create_dataset('HHHH', data=hh, chunks=(16, 16))
        g.create_dataset('HVHV', data=np.full((ny, nx), 0.002, dtype='float32'), chunks=(16, 16))
        g.create_dataset('mask', data=np.where(np.arange(nx)[None, :] < 10, 255, 1).repeat(ny, 0).astype('uint8'))
        g.create_dataset('numberOfLooks', data=np.full((ny, nx), 6.0, dtype='float32'))
        g.create_dataset('xCoordinates', data=x0 + step * np.arange(nx))
        g.create_dataset('yCoordinates', data=y0 - step * np.arange(ny))
        proj = g.create_dataset('projection', data=np.uint32(32651))
        proj.attrs['epsg_code'] = 32651
    return buf.getvalue()


class Resp:
    def __init__(self, status, content=b'', url=None, headers=None, payload=None):
        self.status_code, self.content, self.url = status, content, url
        self.headers, self._payload = headers or {}, payload

    def close(self):
        pass

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise IOError(f'HTTP {self.status_code}')


class Session:
    """Earthdata (redirection vers l'adresse signée), lecture partielle, ASF et Global Fishing Watch fabriqués."""

    def __init__(self, data, full_answer=False, products=None, events=None, expire_once=False):
        self.data, self.full, self.products, self.events = data, full_answer, products or [], events or []
        self.expire_once, self.calls, self.bodies = expire_once, [], []

    def get(self, url, params=None, headers=None, allow_redirects=True, timeout=None, stream=False):
        headers = headers or {}
        self.calls.append((url, dict(headers)))
        if url == p0.ASF_SEARCH:
            return Resp(200, payload={'features': [{'properties': p} for p in self.products]})
        if url == EARTHDATA_URL:
            assert headers.get('Authorization') == f'Bearer {TOKEN}'
            return Resp(206, b'\x89', url=SIGNED_URL, headers={'Content-Range': f'bytes 0-0/{len(self.data)}'})
        if url == SIGNED_URL:
            assert 'Authorization' not in headers                  # une adresse signée refuse un second moyen
            if self.expire_once:
                self.expire_once = False
                return Resp(403)
            if self.full:
                return Resp(200, self.data)
            lo, hi = (int(v) for v in headers['Range'].split('=')[1].split('-'))
            return Resp(206, self.data[lo:hi + 1])
        raise AssertionError(url)

    def post(self, url, params=None, json=None, headers=None, timeout=None):
        assert url == p0.GFW_EVENTS and headers['Authorization'] == f'Bearer {GFW_TOKEN}'
        self.bodies.append(json)
        off = int(params['offset'])
        page = self.events[off:off + int(params['limit'])]
        nxt = off + len(page) if off + len(page) < len(self.events) else None
        # Global Fishing Watch répond 201 à une recherche par POST (relevé sur le serveur, P0 du 09/12/2026)
        return Resp(201, payload={'entries': page, 'nextOffset': nxt})


def linear_xy(epsg):
    """Transformation fabriquée, linéaire : 1° = 100 km, origine (122° E, 30,6° N) au coin de la grille fabriquée."""
    return lambda lon, lat: (500000.0 + (lon - 122.0) * 1e5, 3400000.0 - (30.6 - lat) * 1e5)


# ── Correspondance avec le moteur ────────────────────────────────────────────────────────────────────────────────────

def test_les_emprises_sont_celles_du_moteur():
    from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS
    assert p0.PORTS == {p['code']: p['bbox'] for p in STRATEGIC_PORTS}


def test_les_produits_d_un_meme_passage_sont_regroupes():
    prods = [{'startTime': '2026-12-03T10:36:17Z'}, {'startTime': '2026-12-03T10:36:44Z'},
             {'startTime': '2026-12-15T10:36:17Z'}]
    assert [len(ps) for _, ps in p0.group_passes(prods)] == [2, 1]


def test_le_catalogue_compte_chaque_collection_a_part():
    prods = [{'startTime': '2026-07-08T21:10:04Z', 'collectionName': 'NISAR_L2_GCOV_PROVISIONAL_V1'},
             {'startTime': '2026-10-24T10:36:17Z', 'collectionName': 'NISAR_L2_GCOV_V1'},
             {'startTime': '2026-10-24T10:36:40Z', 'collectionName': 'NISAR_L2_GCOV_V1'}]
    out = p0.catalogue_summary(prods)
    assert out['NISAR_L2_GCOV_V1']['passes'] == 1 and out['NISAR_L2_GCOV_PROVISIONAL_V1']['passes'] == 1


# ── Lecture partielle ───────────────────────────────────────────────────────────────────────────────────────────────

def test_la_lecture_partielle_rend_les_bons_octets_sans_jeton_a_l_adresse_signee():
    data = bytes(range(256)) * 100
    s = Session(data)
    f = p0.RangeFile(EARTHDATA_URL, TOKEN, s, block=1000)
    f.seek(1500)
    assert f.read(700) == data[1500:2200]
    assert f.bytes_read == 2000 and f.size == len(data)        # deux blocs de 1 000 octets
    assert all('Authorization' not in h for u, h in s.calls if u == SIGNED_URL)


def test_un_serveur_qui_ignore_la_lecture_partielle_est_refuse():
    s = Session(b'x' * 5000, full_answer=True)
    f = p0.RangeFile(EARTHDATA_URL, TOKEN, s, block=1000)
    with pytest.raises(IOError, match='HTTP 200'):
        f.read(10)


def test_une_signature_expiree_fait_redemander_l_adresse_une_fois():
    data = b'abcdefghij' * 300
    s = Session(data, expire_once=True)
    f = p0.RangeFile(EARTHDATA_URL, TOKEN, s, block=1000)
    assert f.read(5) == b'abcde'
    assert sum(1 for u, _ in s.calls if u == EARTHDATA_URL) == 2


# ── Structure et fenêtre ────────────────────────────────────────────────────────────────────────────────────────────

def test_la_structure_et_la_fenetre_du_port_sans_valeur_de_retrodiffusion():
    data = make_h5()
    s = Session(data)
    product = {'sceneName': 'NISAR_L2_PR_GCOV_X', 'collectionName': 'NISAR_L2_GCOV_V1', 'url': EARTHDATA_URL,
               'startTime': '2026-12-03T10:36:17Z', 'flightDirection': 'DESCENDING', 'pathNumber': 61,
               'frameNumber': 73}
    bbox = [122.0003, 30.596, 122.0006, 30.599]                 # quelques pixels de la grille fabriquée
    out = p0.inspect_product(product, bbox, TOKEN, s, linear_xy)
    assert 'error' not in out, out.get('error')
    assert out['frequencyA'] == '/science/LSAR/GCOV/grids/frequencyA' and out['epsg'] == 32651
    assert (out['x_name'], out['y_name']) == ('xCoordinates', 'yCoordinates') and out['spacing_m'] == [20.0, 20.0]
    assert out['layers']['HHHH']['chunks'] == [16, 16] and out['layers']['HHHH']['dtype'] == 'float32'
    sub = out['subset']
    assert set(sub['HHHH']) == {'shape', 'fill_share'}         # ni moyenne ni valeur : la part de remplissage seule
    assert 0 < sub['HHHH']['fill_share'] < 1
    assert sub['number_of_looks'] == {'min': 6.0, 'median': 6.0, 'max': 6.0}
    assert out['bytes_read'] <= len(data) and out['requests'] >= 2
    text = json.dumps(out)
    assert TOKEN not in text and 'X-Amz-Signature' not in text


def test_une_emprise_hors_de_la_trace_est_dite():
    s = Session(make_h5())
    product = {'sceneName': 'X', 'url': EARTHDATA_URL, 'startTime': '2026-12-03T10:36:17Z'}
    out = p0.inspect_product(product, [10.0, 10.0, 10.1, 10.1], TOKEN, s, linear_xy)
    assert out['error'] == 'emprise du port hors de la trace'


# ── Global Fishing Watch ────────────────────────────────────────────────────────────────────────────────────────────

def visit(start, end, conf, dock):
    anchorage = {'atDock': dock, 'name': 'ROTTERDAM'}
    return {'start': start, 'end': end, 'port_visit': {'confidence': conf, 'startAnchorage': anchorage}}


def test_la_reference_resserree_a_l_emprise_et_aux_escales_longues():
    """Relevé de P0 (09/12/2026) : avec 2 km de marge et tous les types de navires, 119 à 384 navires « à quai » à
    Rotterdam et Anvers, bien plus que les postes des terminaux mesurés. La référence se resserre à l'emprise même du
    port ; les escales de plus de 14 jours sont comptées à part (une visite en cours est invisible à GFW)."""
    def at(lon, lat, dock=True):
        return {'atDock': dock, 'lon': lon, 'lat': lat}

    bbox = [4.01, 51.94, 4.06, 51.965]
    when = p0.parse_time('2026-11-01T10:36:00Z')
    events = [
        {'start': '2026-11-01T00:00:00Z', 'end': '2026-11-02T00:00:00Z',
         'port_visit': {'confidence': 4, 'durationHrs': 24, 'startAnchorage': at(4.03, 51.95)}},          # dedans
        {'start': '2026-10-01T00:00:00Z', 'end': '2026-11-20T00:00:00Z',
         'port_visit': {'confidence': 4, 'durationHrs': 1200, 'startAnchorage': at(4.04, 51.96)}},        # longue
        {'start': '2026-11-01T00:00:00Z', 'end': '2026-11-02T00:00:00Z',
         'port_visit': {'confidence': 4, 'durationHrs': 24, 'startAnchorage': at(4.07, 51.95)}},          # marge
        {'start': '2026-11-01T00:00:00Z', 'end': '2026-11-02T00:00:00Z',
         'port_visit': {'confidence': 4, 'durationHrs': 24, 'startAnchorage': at(4.03, 51.95, dock=False)}},
    ]
    out = p0.visit_counts_at(events, when, bbox)
    assert out['at_dock_3_4'] == 3 and out['at_dock_3_4_in_bbox'] == 2 and out['long_stays_in_bbox'] == 1


def test_les_visites_qui_couvrent_l_heure_du_passage():
    events = [visit('2026-11-01T00:00:00Z', '2026-11-02T00:00:00Z', 4, True),
              visit('2026-11-01T05:00:00Z', '2026-11-01T20:00:00Z', 3, False),
              visit('2026-11-01T05:00:00Z', '2026-11-01T20:00:00Z', 2, True),
              visit('2026-11-01T11:00:00Z', '2026-11-01T12:00:00Z', 4, True),     # après le passage
              {'start': '2026-11-01T01:00:00Z', 'end': None, 'port_visit': {'confidence': 4}}]
    when = p0.parse_time('2026-11-01T10:36:00Z')
    assert p0.visit_counts_at(events, when) == {'all': 3, 'confidence_3_4': 2, 'at_dock_3_4': 1}


def test_le_rapport_complet_sans_jeton_ni_adresse_signee(tmp_path):
    prods = [{'startTime': '2026-12-03T10:36:17Z', 'collectionName': 'NISAR_L2_GCOV_V1', 'url': EARTHDATA_URL,
              'sceneName': 'NISAR_L2_PR_GCOV_X'}]
    events = [visit('2026-12-03T00:00:00Z', '2026-12-04T00:00:00Z', 4, True) for _ in range(150)]
    s = Session(make_h5(), products=prods, events=events)
    out_path = tmp_path / 'p0.json'
    report = p0.run(str(out_path), session=s, env={'EARTHDATA_TOKEN': TOKEN, 'GFW_API_TOKEN': GFW_TOKEN},
                    to_xy_factory=linear_xy)
    text = out_path.read_text(encoding='utf-8') + p0.summary(report)
    assert TOKEN not in text and GFW_TOKEN not in text and 'X-Amz-Signature' not in text
    assert report['gfw']['NLRTM']['visits'] == 150 and report['gfw']['NLRTM']['truncated'] is False   # deux pages
    assert report['gfw']['NLRTM']['visits_cargo'] == 150
    assert any(b.get('vesselTypes') == ['CARGO'] for b in s.bodies)          # second appel, cargos seulement
    assert report['gfw']['NLRTM']['passes'][0]['at_dock_3_4'] == 150
    assert set(report['catalogue']) == set(p0.PORTS)


def test_sans_jetons_le_rapport_le_dit():
    s = Session(make_h5(), products=[{'startTime': '2026-12-03T10:36:17Z', 'collectionName': 'NISAR_L2_GCOV_V1',
                                      'url': EARTHDATA_URL}])
    report = p0.run('/dev/null', session=s, env={}, to_xy_factory=linear_xy)
    assert report['structure']['CNSHA']['error'] == "EARTHDATA_TOKEN absent de l'environnement"
    assert report['gfw']['NLRTM']['error'] == "GFW_API_TOKEN absent de l'environnement"


# ── Conversion en UTM (pyproj absent du serveur, relevé du 09/12/2026) ───────────────────────────────────────────────

# Coin sud-ouest de quatre emprises, converti par pyproj 3.7.2 le 09/12/2026 (référence ; pyproj n'est pas une
# dépendance du projet). Écart de la conversion écrite dans le script : 0,5 mm au plus sur les 19 emprises.
UTM_REFERENCE = {
    'CNSHA': (32651, 122.02, 30.6, 406052.803, 3385682.271),
    'ZADUR': (32736, 31.02, -29.89, 308804.03, 6691756.703),
    'NLRTM': (32631, 4.01, 51.94, 569428.852, 5754846.718),
    'USLAX': (32611, -118.27, 33.735, 382351.594, 3733498.12),
}


def test_la_conversion_utm_rend_les_valeurs_de_reference():
    for code, (epsg, lon, lat, x, y) in UTM_REFERENCE.items():
        gx, gy = p0.utm_factory(epsg)(lon, lat)
        assert abs(gx - x) < 0.01 and abs(gy - y) < 0.01, code


def test_une_projection_autre_que_utm_est_refusee_et_dite():
    with pytest.raises(ValueError, match='EPSG:3413'):
        p0.utm_factory(3413)
    s = Session(make_h5())
    product = {'sceneName': 'X', 'url': EARTHDATA_URL, 'startTime': '2026-12-03T10:36:17Z'}
    out = p0.inspect_product(product, [122.0003, 30.596, 122.0006, 30.599], TOKEN, s, lambda epsg: p0.utm_factory(3413))
    assert 'EPSG:3413' in out['error']


def test_la_partie_gfw_seule_ne_lit_aucun_fichier_nisar():
    prods = [{'startTime': '2026-12-03T10:36:17Z', 'collectionName': 'NISAR_L2_GCOV_V1', 'url': EARTHDATA_URL}]
    s = Session(make_h5(), products=prods, events=[])
    report = p0.run('/dev/null', session=s, env={'EARTHDATA_TOKEN': TOKEN, 'GFW_API_TOKEN': GFW_TOKEN},
                    to_xy_factory=linear_xy, sections=('gfw',))
    assert report['structure'] == {} and not any(u == EARTHDATA_URL for u, _ in s.calls)
    assert set(report['gfw']) == set(p0.WITNESS_PORTS)
