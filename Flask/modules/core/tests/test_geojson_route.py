"""
Route /static/data/<fichier> (Flask/init/core.py, serve_geojson) : fichiers
GeoJSON du dossier static/data, avec une carte vide de secours quand le fond
de carte des pays manque (installation neuve : static/data/ est hors git).
"""

import json

import pytest

from Flask.init.core import create_flask_app


@pytest.fixture
def client(tmp_path):
    for name in ('templates', 'static', 'Flask'):
        (tmp_path / name).mkdir()
    dirs = {'base_dir': tmp_path, 'template_dir': tmp_path / 'templates',
            'static_dir': tmp_path / 'static', 'flask_dir': tmp_path / 'Flask'}
    app = create_flask_app(dirs)
    app.config['TESTING'] = True
    c = app.test_client()
    c.data_dir = tmp_path / 'static' / 'data'
    return c


def test_existing_file_is_served(client):
    client.get('/static/data/absent.geojson')        # cree static/data au besoin
    client.data_dir.mkdir(exist_ok=True)
    (client.data_dir / 'regions.geojson').write_text('{"type": "FeatureCollection", "features": [1]}')
    resp = client.get('/static/data/regions.geojson')
    assert resp.status_code == 200
    assert json.loads(resp.data)['features'] == [1]
    assert resp.mimetype == 'application/geo+json'


@pytest.mark.parametrize('name', ['countries.geojson', 'countries_simplified.geojson'])
def test_missing_country_map_falls_back_to_empty_collection(client, name):
    resp = client.get('/static/data/' + name)
    assert resp.status_code == 200
    assert resp.get_json() == {'type': 'FeatureCollection', 'features': []}


def test_other_missing_file_is_404(client):
    assert client.get('/static/data/inconnu.geojson').status_code == 404


def test_path_outside_static_dir_is_refused(client, tmp_path):
    # fichier hors du dossier statique (ex. .env a la racine du projet)
    (tmp_path / 'secret.env').write_text('ne pas servir')
    for path in ('/static/data/..%2f..%2fsecret.env', '/static/data/%2e%2e/%2e%2e/secret.env',
                 '/static/data/../../secret.env'):
        resp = client.get(path)
        assert b'ne pas servir' not in resp.data
        assert resp.status_code in (400, 404)
