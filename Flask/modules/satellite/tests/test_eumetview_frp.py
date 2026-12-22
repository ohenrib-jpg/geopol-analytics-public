"""
Points chauds EUMETView, Sentinel-3 SLSTR et MTG (audit satellite de décembre 2026, 0.9) : service, route, catalogue.

Constat sur l'ancien code : aucune source thermique indépendante de la NASA ; ces tests échouent (module, route et
couches absents).

La fausse API applique le comportement du WFS d'EUMETView relevé le 08/12/2026 sur des données réelles : filtre
`time AFTER` sur l'heure du granule (jusqu'à une orbite avant l'heure d'observation `Datetime`) ; `BBOX` lu en latitude,
longitude sans système de référence, en longitude, latitude avec 'EPSG:4326' ; `sortBy=time D` ; `count` qui plafonne ;
exception GeoServer en XML. Les détections reprennent les champs et des valeurs de réponses réelles du même jour. C'est
une doublure : elle prouve la logique ; les vraies valeurs se contrôlent sur le site (audit, § 8.6).
"""

import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.satellite.services import eumetview_frp_service as ev
from Flask.modules.satellite.services.eumetview_frp_service import EUMETViewFRPService

NOW = datetime(2026, 12, 8, 20, 16, tzinfo=timezone.utc)
S3A = 'copernicus:sentinel3a_slstr_level2_frp'
S3B = 'copernicus:sentinel3b_slstr_level2_frp'
MTG = 'mtg_fd:frp'
XML_EXCEPTION = ('<?xml version="1.0" encoding="UTF-8"?><ows:ExceptionReport><ows:Exception exceptionCode="NoApplicableCode">'
                 '<ows:ExceptionText>Could not parse CQL filter list.</ows:ExceptionText></ows:Exception></ows:ExceptionReport>')


def _z(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def slstr(lon, lat, granule, observed, sat='S3A', **over):
    """Détection SLSTR : champs et valeurs d'une réponse réelle (S3A, 30/07/2025, Afrique du Sud)."""
    props = {'Lat': lat, 'Lon': lon, 'FRP': 19.983934, 'FRPerr': 4.923866, 'UsedChannel': 'S7', 'Confidence': 100,
             'BT': 298.82, 'SZA': 159.961227, 'AcrossSize': 1.647207, 'AlongSize': 2.7944, 'Satellite': sat,
             'Datetime': observed.strftime('%Y-%m-%dT%H:%M:%S'), 'time': _z(granule)}
    props.update(over)
    return {'type': 'Feature', 'id': f'x.{lon}.{lat}', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'geometry_name': 'geom', 'properties': props}


def mtg(lon, lat, granule, observed, **over):
    """Détection MTG : champs et valeurs d'une réponse réelle (23/07/2026, Madagascar) ; `Datetime` avec une espace."""
    props = {'Lat': lat, 'Lon': lon, 'FRP': 10.07, 'FRPerr': 3.54, 'Confidence': 83, 'BT_mir_k': 310.21,
             'BT_tir_k': 293.88, 'SZA': 56.05, 'VZA': 57.51, 'Datetime': observed.strftime('%Y-%m-%d %H:%M:%S'),
             'time': _z(granule)}
    props.update(over)
    return {'type': 'Feature', 'id': f'm.{lon}.{lat}', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'geometry_name': 'geom', 'properties': props}


class Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text

    def json(self):
        return json.loads(self.text)


def _t(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


class FakeWfs:
    """WFS d'EUMETView : layers[typename] = détections ; fail[typename] = (statut, texte) ; raise_for[typename]."""

    def __init__(self):
        self.layers, self.fail, self.raise_for, self.calls = {}, {}, {}, []

    def get(self, url, params=None, timeout=None):
        params = dict(params or {})
        self.calls.append(params)
        assert url == 'https://view.eumetsat.int/geoserver/ows'
        tn = params['typeNames']
        if tn in self.raise_for:
            raise self.raise_for[tn]
        if tn in self.fail:
            return Resp(*self.fail[tn])
        cql = params.get('CQL_FILTER', '')
        m = re.search(r'time AFTER (\S+)', cql)
        if not m:
            return Resp(200, XML_EXCEPTION)
        after = _t(m.group(1))
        feats = [f for f in self.layers.get(tn, []) if _t(f['properties']['time']) > after]
        b = re.search(r"BBOX\(geom,([^,]+),([^,]+),([^,]+),([^,)]+)(,'EPSG:4326')?\)", cql)
        if b:
            x1, y1, x2, y2 = (float(b.group(i)) for i in range(1, 5))
            if b.group(5):           # longitude, latitude
                feats = [f for f in feats if x1 <= f['geometry']['coordinates'][0] <= x2
                         and y1 <= f['geometry']['coordinates'][1] <= y2]
            else:                    # sans système de référence : latitude, longitude (relevé du 08/12/2026)
                feats = [f for f in feats if x1 <= f['geometry']['coordinates'][1] <= x2
                         and y1 <= f['geometry']['coordinates'][0] <= y2]
        if params.get('sortBy') == 'time D':
            feats = sorted(feats, key=lambda f: f['properties']['time'], reverse=True)
        feats = feats[:int(params.get('count', 10 ** 9))]
        return Resp(200, json.dumps({'type': 'FeatureCollection', 'features': feats, 'numberReturned': len(feats)}))


@pytest.fixture
def wfs(monkeypatch):
    import requests
    fake = FakeWfs()
    monkeypatch.setattr(requests, 'get', fake.get)
    monkeypatch.setattr(ev, '_utcnow', lambda: NOW)
    return fake


AFRICA = '10,-20,40,10'
H = timedelta(hours=1)
M = timedelta(minutes=1)


# ── Fenêtre, emprise, satellites ─────────────────────────────────────────────

def test_the_window_counts_on_the_observation_time_not_on_the_granule_time(wfs):
    """`time` précède l'observation d'une orbite (98 à 102 min) pour la plupart des détections réelles."""
    wfs.layers[S3B] = [
        slstr(25.0, -5.0, NOW - 24 * H - 90 * M, NOW - 24 * H + 10 * M, 'S3B'),    # observée dans la fenêtre
        slstr(26.0, -4.0, NOW - 24 * H + 2 * M, NOW - 24 * H - 3 * M, 'S3B'),      # observée avant la fenêtre
    ]
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert r['success'] is True
    assert [f['properties']['observed_at'] for f in r['features']] == [_z(NOW - 24 * H + 10 * M)]
    assert r['metadata']['window_hours'] == 24 and r['metadata']['window_start'] == _z(NOW - 24 * H)


def test_the_bbox_is_sent_in_longitude_latitude_with_its_reference_system(wfs):
    """Sans 'EPSG:4326', le WFS lit l'emprise en latitude, longitude : l'Afrique centrale devient le Sahel."""
    wfs.layers[S3A] = [slstr(25.0, -5.0, NOW - 2 * H, NOW - 2 * H, 'S3A'),          # Congo : dans l'emprise
                       slstr(-5.0, 25.0, NOW - 2 * H, NOW - 2 * H, 'S3A')]          # Sahara : hors de l'emprise
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert [f['geometry']['coordinates'] for f in r['features']] == [[25.0, -5.0]]
    assert "BBOX(geom,10,-20,40,10,'EPSG:4326')" in wfs.calls[0]['CQL_FILTER']


def test_sentinel_3a_and_3b_are_both_read_and_each_keeps_its_satellite(wfs):
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - 3 * H, NOW - 3 * H, 'S3A')]
    wfs.layers[S3B] = [slstr(21.0, 0.0, NOW - 5 * H, NOW - 5 * H, 'S3B')]
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert sorted(c['typeNames'] for c in wfs.calls) == [S3A, S3B]
    assert sorted(f['properties']['satellite'] for f in r['features']) == ['Sentinel-3A', 'Sentinel-3B']
    sats = r['metadata']['satellites']
    assert sats['S3A']['count'] == 1 and sats['S3A']['latest_observation'] == _z(NOW - 3 * H)
    assert r['metadata']['partial'] is False and r['metadata']['status'] == 'operational'


def test_one_failing_satellite_leaves_the_other_and_says_which(wfs):
    wfs.layers[S3B] = [slstr(21.0, 0.0, NOW - 5 * H, NOW - 5 * H, 'S3B')]
    wfs.fail[S3A] = (503, 'Service Unavailable')
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert r['success'] is True and r['metadata']['partial'] is True and len(r['features']) == 1
    st = r['metadata']['satellites']['S3A']
    assert st['success'] is False and st['count'] == 0 and 'HTTP 503' in st['error']


def test_all_satellites_failing_is_a_failure_with_reasons_never_an_empty_success(wfs):
    import requests
    wfs.fail[S3A] = (200, XML_EXCEPTION)                    # exception GeoServer, servie avec un statut 200
    wfs.raise_for[S3B] = requests.exceptions.ConnectTimeout('délai dépassé')
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert r['success'] is False and r['features'] == []
    assert 'Could not parse CQL filter list.' in r['error'] and 'ConnectTimeout' in r['error']


def test_a_published_value_that_is_absent_stays_absent_never_zero(wfs):
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - H, NOW - H, 'S3A', FRP=None, Confidence='n/a', BT=float('nan'))]
    del wfs.layers[S3A][0]['properties']['FRPerr']
    p = EUMETViewFRPService().get_hotspots('slstr', AFRICA)['features'][0]['properties']
    assert p['frp'] is None and p['frp_err'] is None and p['confidence'] is None and p['bt_k'] is None


def test_the_radiative_power_keeps_its_published_uncertainty(wfs):
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - H, NOW - H, 'S3A')]
    p = EUMETViewFRPService().get_hotspots('slstr', AFRICA)['features'][0]['properties']
    assert (p['frp'], p['frp_err'], p['confidence'], p['channel']) == (19.983934, 4.923866, 100.0, 'S7')


def test_a_detection_without_a_readable_observation_time_is_counted_and_dropped(wfs):
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - H, NOW - H, 'S3A', Datetime='inconnue'),
                       slstr(21.0, 0.0, NOW - H, NOW - H, 'S3A')]
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    assert len(r['features']) == 1 and r['metadata']['satellites']['S3A']['undated_dropped'] == 1


def test_a_capped_answer_keeps_the_newest_and_says_the_window_is_incomplete(wfs, monkeypatch):
    monkeypatch.setitem(ev.PRODUCTS['slstr'], 'max_features', 2)
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - k * H, NOW - k * H, 'S3A') for k in (2, 6, 10)]
    r = EUMETViewFRPService().get_hotspots('slstr', AFRICA)
    st = r['metadata']['satellites']['S3A']
    assert [f['properties']['observed_at'] for f in r['features']] == [_z(NOW - 2 * H), _z(NOW - 6 * H)]
    assert st['truncated'] is True and st['granules_since'] == _z(NOW - 6 * H) and r['metadata']['truncated'] is True


# ── MTG ──────────────────────────────────────────────────────────────────────

def test_mtg_reads_its_space_separated_observation_time_and_says_demonstration(wfs):
    wfs.layers[MTG] = [mtg(25.0, -5.0, NOW - 30 * M, NOW - 27 * M)]
    r = EUMETViewFRPService().get_hotspots('mtg', AFRICA)
    p = r['features'][0]['properties']
    assert p['observed_at'] == _z(NOW - 27 * M) and (p['frp'], p['frp_err']) == (10.07, 3.54)
    assert (p['bt_mir_k'], p['bt_tir_k']) == (310.21, 293.88) and 'channel' not in p
    assert r['metadata']['status'] == 'demonstration' and r['metadata']['window_hours'] == 1


@pytest.mark.parametrize('bbox', ['150,-10,170,10', '-179,-30,-100,30', '-60,-90,60,-85'])
def test_a_bbox_outside_the_mtg_disk_is_refused_without_a_request(wfs, bbox):
    r = EUMETViewFRPService().get_hotspots('mtg', bbox)
    assert r['success'] is False and r['metadata']['outside_disk'] is True and 'disque' in r['error']
    assert wfs.calls == []


@pytest.mark.parametrize('bbox', ['60,0,100,20', '-180,-90,180,90', '-80,-20,-60,0'])
def test_a_bbox_that_reaches_the_mtg_disk_is_requested(wfs, bbox):
    r = EUMETViewFRPService().get_hotspots('mtg', bbox)
    assert r['success'] is True and len(wfs.calls) == 1 and 'outside_disk' not in r['metadata']


def test_hours_are_bounded_by_the_product(wfs):
    s = EUMETViewFRPService()
    assert s.get_hotspots('mtg', AFRICA, hours=48)['metadata']['window_hours'] == 3
    assert s.get_hotspots('slstr', AFRICA, hours=0)['metadata']['window_hours'] == 1


# ── Cache ────────────────────────────────────────────────────────────────────

def test_a_success_is_cached_a_failure_is_not(wfs):
    s = EUMETViewFRPService()
    wfs.fail[S3A] = wfs.fail[S3B] = (502, 'Bad Gateway')
    s.get_hotspots('slstr', AFRICA)
    s.get_hotspots('slstr', AFRICA)
    assert len(wfs.calls) == 4
    wfs.fail.clear()
    s.get_hotspots('slstr', AFRICA)
    s.get_hotspots('slstr', AFRICA)
    assert len(wfs.calls) == 6


# ── Santé ────────────────────────────────────────────────────────────────────

def test_health_gives_the_latest_observation_of_each_layer_and_calls_a_silent_one_silent(wfs):
    """Le WFS trie par granule, pas par observation (sortBy=Datetime n'y change rien, essai du 08/12/2026) : la plus
    récente observation peut venir d'un granule plus ancien, observé une orbite après son heure (cas réel : S3A, granule
    de 16:50 observé à 16:51, granule plus ancien observé à 17:30)."""
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - 4 * H, NOW - 4 * H + M, 'S3A'),              # dernier granule
                       slstr(21.0, 0.0, NOW - 5 * H, NOW - 5 * H + 100 * M, 'S3A'),        # observé plus tard
                       slstr(22.0, 0.0, NOW - 11 * H, NOW - 11 * H + 100 * M, 'S3A')]      # trop ancien pour compter
    wfs.layers[MTG] = [mtg(25.0, -5.0, NOW - 20 * M, NOW - 18 * M), mtg(25.0, -5.0, NOW - 30 * M, NOW - 21 * M)]
    h = EUMETViewFRPService().get_health()['layers']
    assert h['S3A']['success'] is True and h['S3A']['latest_observation'] == _z(NOW - 3 * H - 20 * M)   # avant : 3 h 59
    assert h['S3A']['age_minutes'] == 200
    assert h['MTG']['latest_observation'] == _z(NOW - 18 * M) and h['MTG']['age_minutes'] == 18
    assert h['S3B']['success'] is False and 'muette' in h['S3B']['error']
    assert all('BBOX' not in c['CQL_FILTER'] for c in wfs.calls)


# ── Route ────────────────────────────────────────────────────────────────────

def _client():
    from flask import Flask
    from Flask.modules.satellite.routes_eumetview import create_eumetview_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_eumetview_blueprint(EUMETViewFRPService()))
    return app.test_client()


def test_the_route_serves_the_firms_shape_with_the_attribution_of_the_year(wfs):
    wfs.layers[S3A] = [slstr(20.0, 0.0, NOW - H, NOW - H, 'S3A')]
    r = _client().get('/satellite/api/eumetview/frp?product=slstr&bbox=' + AFRICA)
    body = r.get_json()
    assert r.status_code == 200 and body['success'] is True and body['count'] == 1
    assert body['data']['type'] == 'FeatureCollection'
    assert body['metadata']['attribution'].startswith('Contains modified Copernicus Sentinel data 2026')


def test_the_route_says_a_failure_with_its_reason(wfs):
    wfs.fail[S3A] = wfs.fail[S3B] = (503, 'Service Unavailable')
    r = _client().get('/satellite/api/eumetview/frp?product=slstr&bbox=' + AFRICA)
    assert r.status_code == 502 and r.get_json()['success'] is False and 'HTTP 503' in r.get_json()['error']


def test_the_route_says_outside_the_disk_without_calling_it_a_server_failure(wfs):
    r = _client().get('/satellite/api/eumetview/frp?product=mtg&bbox=150,-10,170,10')
    assert r.status_code == 200 and r.get_json()['success'] is False and r.get_json()['metadata']['outside_disk']


@pytest.mark.parametrize('query', ['product=viirs&bbox=0,0,10,10', 'product=slstr', 'product=slstr&bbox=0,50,10,40',
                                   'product=slstr&bbox=a,b,c,d'])
def test_the_route_refuses_an_unknown_product_or_a_bad_bbox_before_any_request(wfs, query):
    assert _client().get('/satellite/api/eumetview/frp?' + query).status_code == 400 and wfs.calls == []


def test_leaflet_bounds_beyond_the_antimeridian_are_brought_back_to_the_world(wfs):
    _client().get('/satellite/api/eumetview/frp?product=slstr&bbox=-270.5,-95,270.5,95')
    assert "BBOX(geom,-180,-90,180,90,'EPSG:4326')" in wfs.calls[0]['CQL_FILTER']


# ── Catalogue ────────────────────────────────────────────────────────────────

def test_the_panel_offers_both_layers_with_their_status_and_attribution():
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    layers = LayerCatalog().get_all_layers()
    s3, mt = layers['eumetview_slstr_frp'], layers['eumetview_mtg_frp']
    assert s3['type'] == mt['type'] == 'eumetview_frp' and not s3['requires_auth'] and not mt['requires_auth']
    assert (s3['frp_product'], s3['frp_hours']) == ('slstr', 24) and (mt['frp_product'], mt['frp_hours']) == ('mtg', 1)
    assert mt['product_status'] == 'demonstration' and s3['product_status'] == 'operational'
    assert 'Copernicus Sentinel' in s3['attribution'] and 'EUMETSAT' in mt['attribution']
    assert s3['native_zoom'] is None and mt['native_zoom'] is None
    assert 'feu' not in s3['name'].lower()            # point chaud : feux, torchères, volcans
