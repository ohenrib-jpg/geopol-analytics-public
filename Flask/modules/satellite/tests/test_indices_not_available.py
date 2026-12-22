"""
Indices du panneau satellite (audit satellite de décembre 2026, 0.8 ; défaut B8).

Constat sur l'ancien code :
- `/satellite/api/indices/ndvi` tirait le NDVI de la part du vert dans la couleur des pixels d'une tuile rendue, ou d'un
  index de palette supposé linéaire, sans vérification : une tuile verte quelconque donnait un NDVI proche de 1,
  présenté comme une mesure ;
- `/indices/statistics` calculait des moyennes de couleurs et les qualifiait (« données de haute qualité » au-dessus de
  0,8) ;
- `/indices/report` et `/indices/compare` appelaient des méthodes absentes du service.

Les tuiles que lit le serveur sont des images rendues : aucune bande proche infrarouge, aucune valeur physique. Ces
routes disent « non disponible », avec la raison, jusqu'à la lecture des couches GIBS par leurs tables de couleurs
officielles, en intervalles (3.8). Ces tests échouent sur l'ancien code.

Doublures : catalogue réduit, tuile verte servie par une fausse API, utilisateurs simulés. Elles prouvent le
comportement des routes, pas l'état du site : commande du § 8.6 de l'audit.
"""

from io import BytesIO
from types import SimpleNamespace

import pytest
import requests
from flask import Flask
from flask_login import LoginManager, UserMixin
from PIL import Image

from Flask.modules.satellite.routes import create_satellite_blueprint
from Flask.modules.satellite.services import indices_service as indices

BBOX = (2.0, 48.5, 2.6, 49.0)
PAYLOAD = {'layer_id': 'gibs_aqua_ndvi', 'bounds': '2.0,48.5,2.6,49.0', 'zoom': 9, 'date': '2026-11-20'}
ADMIN = {'X-Test-User': 'admin'}


def _green_png() -> bytes:
    buf = BytesIO()
    Image.new('RGBA', (256, 256), (20, 200, 40, 255)).save(buf, format='PNG')
    return buf.getvalue()


class _Catalog:
    def get_all_layers(self):
        return {'gibs_aqua_ndvi': {'type': 'gibs_wmts', 'gibs_product': 'MODIS_Aqua_L3_NDVI_16Day',
                                   'gibs_format': 'png', 'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                                   'date_support': True},
                'gibs_viirs_truecolor': {'type': 'gibs_wmts',
                                         'gibs_product': 'VIIRS_NOAA20_CorrectedReflectance_TrueColor',
                                         'gibs_format': 'jpg', 'date_support': True}}


class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


@pytest.fixture(autouse=True)
def green_tiles(monkeypatch):
    """Toute tuile demandée est verte : l'ancien code en tirait un NDVI."""
    png = _green_png()
    served = SimpleNamespace(status_code=200, content=png, headers={'Content-Type': 'image/png'})
    monkeypatch.setattr(requests, 'get', lambda *a, **k: served)


@pytest.fixture
def client():
    class _User(UserMixin):
        id, is_superadmin = 1, True

    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)
    lm.request_loader(lambda req: _User() if req.headers.get('X-Test-User') == 'admin' else None)
    service = indices.IndicesService(layer_catalog=_Catalog())
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                      indices_service=service))
    return app.test_client()


def test_a_green_tile_never_becomes_an_ndvi_value():
    service = indices.IndicesService(layer_catalog=_Catalog())
    try:
        result = service.calculate_ndvi('gibs_aqua_ndvi', BBOX, 9, '2026-11-20')
    except Exception as e:                      # noqa: BLE001 — l'échec attendu est examiné ci-dessous
        result = e
    assert not isinstance(result, dict), f"NDVI tiré de la couleur : moyenne {result['statistics']['mean']:.2f}"
    assert type(result).__name__ == 'IndicesUnavailable'
    assert '3.8' in str(result) and 'proche infrarouge' in str(result)


@pytest.mark.parametrize('route, extra', [
    ('ndvi', {}), ('ndwi', {}), ('ndmi', {}), ('statistics', {}),
    ('compare', {'date1': '2026-10-01', 'date2': '2026-11-20'}), ('report', {}),
])
def test_every_indices_route_says_not_available_with_its_reason(client, route, extra):
    payload = {**PAYLOAD, **extra}
    if route == 'compare':                       # deux dates, pas de date unique (schéma de la route)
        payload.pop('date')
    resp = client.post(f'/satellite/api/indices/{route}', json=payload, headers=ADMIN)
    body = resp.get_json()
    assert resp.status_code == 503, (resp.status_code, body)
    assert body['success'] is False and body['error_code'] == 'not_available'
    assert body['error'].startswith('non disponible') and '3.8' in body['error']
    assert 'data' not in body and 'Erreur interne' not in body['error']


def test_the_list_of_indices_says_none_is_available(client):
    body = client.get('/satellite/api/indices/available').get_json()
    assert body['available'] is False and '3.8' in body['reason']
    assert body['indices'] and all(i['available'] is False for i in body['indices'].values())
