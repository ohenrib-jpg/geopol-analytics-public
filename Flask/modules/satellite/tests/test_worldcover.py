"""
ESA WorldCover du panneau satellite (audit satellite de décembre 2026, 0.7 ; défaut B10).

Constat sur l'ancien code : la couche lisait le WMS de Terrascope à travers le proxy du serveur. La source ne répond
plus (07 et 08/12/2026) : chaque tuile rendait 500 avec le texte brut de l'exception, et le panneau affichait « Couche
chargée (proxy) ». La même donnée vient du Microsoft Planetary Computer, essayée le 08/12/2026 (service
`worldcover_service.py`). Le navigateur y lit les tuiles directement, à l'adresse que le serveur vérifie ; une source en
échec rend la couche « non disponible », avec sa raison. Ces tests échouent sur l'ancien code.

Doublures : fausse API du Planetary Computer (enregistrement de la mosaïque, tuile témoin), catalogue réduit. Elles
prouvent la logique, pas la source réelle : essai consigné au § 19 de l'audit, commande du § 8.6.
"""

from io import BytesIO
from types import SimpleNamespace

import pytest
import requests
from flask import Flask
from PIL import Image

from Flask.modules.satellite.routes import create_satellite_blueprint

SEARCH_ID = 'pc1.1796851231.20040a3fb3d248d7bb991439acac2807'


def png(colours):
    """Tuile 256 × 256 en bandes verticales des couleurs données (RGBA)."""
    im = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
    width = 256 // len(colours)
    for i, c in enumerate(colours):
        im.paste(c, (i * width, 0, (i + 1) * width, 256))
    buf = BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


LEGEND_TILE = png([(0, 100, 0, 255), (250, 0, 0, 255), (240, 150, 255, 255), (0, 100, 200, 255)])


class FakePC:
    def __init__(self, register=(200, {'searchid': SEARCH_ID}), tile=(200, LEGEND_TILE), exc=None):
        self.register, self.tile, self.exc, self.calls = register, tile, exc, []

    def post(self, url, json=None, timeout=None):
        self.calls.append(('POST', url, json))
        if self.exc:
            raise self.exc
        status, body = self.register
        return SimpleNamespace(status_code=status, json=lambda: body)

    def get(self, url, timeout=None, **kw):
        self.calls.append(('GET', url, None))
        status, content = self.tile
        return SimpleNamespace(status_code=status, content=content, headers={'Content-Type': 'image/png'})


@pytest.fixture
def pc(monkeypatch):
    fake = FakePC()
    monkeypatch.setattr(requests, 'post', fake.post)
    monkeypatch.setattr(requests, 'get', fake.get)
    return fake


def _service():
    from Flask.modules.satellite.services.worldcover_service import WorldCoverService
    return WorldCoverService()


# ── Service ──────────────────────────────────────────────────────────────────

def test_the_address_is_given_once_a_witness_tile_shows_the_official_legend(pc):
    r = _service().get_tile_template()
    assert r['success'] is True and r['error'] is None
    assert r['url_template'] == (f'https://planetarycomputer.microsoft.com/api/data/v1/mosaic/{SEARCH_ID}/tiles/'
                                 'WebMercatorQuad/{z}/{x}/{y}.png?collection=esa-worldcover&assets=map'
                                 '&colormap_name=esa-worldcover')
    assert r['vintage'] == 2021 and r['version'] == '2.0.0' and r['source_min_zoom'] == 6
    method, url, search = pc.calls[0]
    assert method == 'POST' and url.endswith('/mosaic/register')
    assert search['filter']['args'][1] == '2.0.0'                         # carte de 2021, pas celle de 2020
    assert pc.calls[1][1].startswith(f'https://planetarycomputer.microsoft.com/api/data/v1/mosaic/{SEARCH_ID}/tiles/'
                                     'WebMercatorQuad/9/259/176.png')
    assert 'CC BY 4.0' in r['attribution'] and 'ESA WorldCover project 2021' in r['attribution']


@pytest.mark.parametrize('fake, words', [
    (FakePC(register=(503, {})), 'enregistrement de la mosaïque refusé (HTTP 503)'),
    (FakePC(register=(200, {'searchid': '../../admin'})), 'sans identifiant de mosaïque lisible'),
    (FakePC(register=(200, {})), 'sans identifiant de mosaïque lisible'),
    (FakePC(tile=(400, b'{"error": "below the minimum zoom level 6"}')), 'tuile témoin refusée (HTTP 400)'),
    (FakePC(tile=(200, png([(0, 0, 0, 0)]))), 'tuile témoin vide ou illisible'),
    (FakePC(tile=(200, b'<html>maintenance</html>')), 'tuile témoin vide ou illisible'),
    (FakePC(tile=(200, png([(20, 200, 40, 255)]))), 'hors de la légende officielle (0% des pixels'),
    (FakePC(exc=requests.ConnectionError('x')), 'source injoignable (ConnectionError)'),
])
def test_a_failing_source_gives_no_address_and_says_why(monkeypatch, fake, words):
    monkeypatch.setattr(requests, 'post', fake.post)
    monkeypatch.setattr(requests, 'get', fake.get)
    r = _service().get_tile_template()
    assert r['success'] is False and r['url_template'] is None
    assert words in r['error']


def test_success_is_kept_6_hours_and_failure_10_minutes(monkeypatch):
    from Flask.modules.satellite.services import worldcover_service as wc
    clock = [1000.0]
    monkeypatch.setattr(wc.time, 'time', lambda: clock[0])
    bad = FakePC(register=(503, {}))
    monkeypatch.setattr(requests, 'post', bad.post)
    monkeypatch.setattr(requests, 'get', bad.get)
    svc = wc.WorldCoverService()
    assert svc.get_tile_template()['success'] is False
    good = FakePC()
    monkeypatch.setattr(requests, 'post', good.post)
    monkeypatch.setattr(requests, 'get', good.get)
    clock[0] += 599
    assert svc.get_tile_template()['success'] is False and good.calls == []     # échec gardé 10 min
    clock[0] += 2
    assert svc.get_tile_template()['success'] is True
    calls = len(good.calls)
    clock[0] += 6 * 3600 - 1
    svc.get_tile_template()
    assert len(good.calls) == calls                                            # succès gardé 6 h
    clock[0] += 2
    svc.get_tile_template()
    assert len(good.calls) == calls + 2                                        # puis renouvelé


# ── Catalogue, route de l'adresse, CSP, proxy WMS ────────────────────────────

class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


def _client(worldcover_service, extra_layers=None):
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    catalog = LayerCatalog()
    if extra_layers:
        catalog.all_layers.update(extra_layers)
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()), layer_catalog=catalog,
                                                      worldcover_service=worldcover_service))
    return app.test_client()


def test_the_catalogue_no_longer_reads_terrascope():
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    layers = LayerCatalog().get_all_layers()
    wc = layers['esa_worldcover']
    assert wc['type'] == 'pc_mosaic' and wc['min_zoom'] == wc['source_min_zoom'] == 6 and wc['native_zoom'] == 14
    assert wc['vintage'] == 2021 and "pas l'état présent" in wc['description']
    assert not wc.get('use_proxy') and not wc.get('wms_url')
    assert not any('terrascope' in str(layer) for layer in layers.values())


def test_the_layer_address_comes_from_the_verified_source():
    verified = SimpleNamespace(get_tile_template=lambda: {
        'success': True, 'url_template': 'https://planetarycomputer.microsoft.com/t/{z}/{x}/{y}.png', 'vintage': 2021,
        'source_min_zoom': 6, 'attribution': '© ESA WorldCover project 2021', 'checked_at': '2026-12-08T21:24:00Z'})
    r = _client(verified).get('/satellite/api/layer-url/esa_worldcover')
    body = r.get_json()
    assert r.status_code == 200 and body['success'] is True and body['type'] == 'xyz'
    assert body['url'] == 'https://planetarycomputer.microsoft.com/t/{z}/{x}/{y}.png'
    assert body['min_zoom'] == body['source_min_zoom'] == 6 and body['vintage'] == 2021
    assert 'proxy' not in body['url']
    csp = r.headers['Content-Security-Policy']
    assert 'https://planetarycomputer.microsoft.com' in csp.split('img-src')[1].split(';')[0]
    assert 'terrascope' not in csp


def test_a_failing_source_makes_the_layer_not_available_with_its_reason():
    down = SimpleNamespace(get_tile_template=lambda: {'success': False, 'error': 'source injoignable (ConnectionError)',
                                                      'checked_at': '2026-12-08T21:24:00Z'})
    r = _client(down).get('/satellite/api/layer-url/esa_worldcover')
    body = r.get_json()
    assert r.status_code == 503 and body['success'] is False and body['error_code'] == 'source_unavailable'
    assert body['error'] == 'non disponible : source injoignable (ConnectionError)' and 'url' not in body


def test_the_wms_proxy_never_returns_the_text_of_an_exception(monkeypatch):
    """Le proxy reste pour les couches EOS ; une erreur n'en sort plus qu'avec son type (B10, 2.4)."""
    def boom(*a, **k):
        raise requests.ConnectionError('https://source.example/wms?key=SECRET-PARAM : connexion refusée')
    monkeypatch.setattr(requests, 'get', boom)
    layer = {'name': 'EOS', 'type': 'wms_proxy', 'category': 'satellite', 'use_proxy': True,
             'wms_url': 'https://source.example/wms', 'wms_layers': 'x', 'min_zoom': 10, 'native_zoom': 14}
    r = _client(None, {'eos_test': layer}).get('/satellite/api/proxy/wms/eos_test?BBOX=0,0,1,1')
    text = r.get_data(as_text=True)
    assert r.status_code == 502 and 'SECRET-PARAM' not in text and 'source.example' not in text
    assert r.get_json()['error'] == 'source injoignable (ConnectionError)'


# ── Santé des sources ────────────────────────────────────────────────────────

def test_the_health_of_worldcover_is_its_witness_tile():
    from Flask.modules.satellite.source_health import worldcover_health
    ok = worldcover_health({'success': True, 'checked_at': '2026-12-08T21:24:00Z', 'vintage': 2021, 'source': 'PC'})
    assert ok['state'] == 'ok' and ok['vintage'] == 2021 and ok['checked_at'] == '2026-12-08T21:24:00Z'
    ko = worldcover_health({'success': False, 'error': 'tuile témoin refusée (HTTP 400)'})
    assert ko['state'] == 'failed' and ko['reason'] == 'tuile témoin refusée (HTTP 400)'
    assert worldcover_health(None)['state'] == 'unknown'
