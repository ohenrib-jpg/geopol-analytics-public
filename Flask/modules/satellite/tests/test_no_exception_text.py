"""
Aucun texte d'exception dans une réponse (audit satellite 2.4, C4).

Le texte d'une exception de `requests` contient l'adresse demandée. Celle de l'API FIRMS porte la clé (MAP_KEY) dans son
chemin, celle d'un WMS d'instance porte l'identifiant de l'instance : une erreur 500 qui renvoyait `str(e)` les
publiait. La réponse ne donne que le type de l'exception ; le journal du serveur garde le détail (sauf pour FIRMS, dont
le journal ne garde aussi que le type).

Les services qui lèvent sont des doublures : elles prouvent la logique des routes, pas le comportement des sources
réelles.
"""

import json
from types import SimpleNamespace

import pytest
from flask import Flask

SECRET = 'CLE-FACTICE-0123456789'
LEAKY = RuntimeError('HTTPSConnectionPool: Max retries exceeded with url: '
                     f'/api/area/csv/{SECRET}/VIIRS_NOAA20_NRT/world/1')
EXPECTED = 'erreur interne (RuntimeError)'


class Raising:
    """Un service dont toute méthode lève l'exception bavarde."""

    def __getattr__(self, name):
        def boom(*args, **kwargs):
            raise LEAKY
        return boom


def assert_no_leak(resp):
    raw = resp.get_data(as_text=True)
    assert resp.status_code == 500
    assert SECRET not in raw and '/api/area/csv/' not in raw
    assert json.loads(raw)['error'] == EXPECTED


def test_sante_firms(caplog):
    from Flask.modules.satellite.routes_firms import create_firms_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_firms_blueprint(Raising()))
    assert_no_leak(app.test_client().get('/satellite/api/firms/health'))
    assert SECRET not in caplog.text                    # la clé FIRMS n'entre pas non plus dans le journal


def test_produits_gibs():
    from Flask.modules.satellite.routes_gibs import create_gibs_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_gibs_blueprint(Raising(), Raising()))
    assert_no_leak(app.test_client().get('/satellite/api/gibs/products'))


@pytest.mark.parametrize('path', ['positions', 'iss', 'starlink', 'health'])
def test_celestrak(monkeypatch, path):
    import Flask.modules.satellite.connectors.celestrak as celestrak
    from Flask.modules.satellite.routes_celestrak import create_celestrak_blueprint
    monkeypatch.setattr(celestrak, 'celestrak_connector', Raising())
    app = Flask(__name__)
    app.register_blueprint(create_celestrak_blueprint())
    assert_no_leak(app.test_client().get(f'/satellite/api/celestrak/{path}'))


class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


@pytest.mark.parametrize('path', ['/satellite/api/yolo/sources-status',
                                  '/satellite/api/yolo/search-sentinel2?bbox=2.2,48.8,2.5,48.9'])
def test_acquisition_d_images(monkeypatch, path):
    import Flask.utils.redis_cache as rc
    import Flask.utils.rate_limit as rl
    from Flask.modules.satellite.routes import create_satellite_blueprint
    monkeypatch.setattr(rc, 'redis_conn', lambda: None)
    monkeypatch.setattr(rl, 'redis_conn', lambda: None, raising=False)
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                      image_acquisition_service=Raising()))
    assert_no_leak(app.test_client().get(path))


class RaisingValueError:
    def search_sentinel2(self, **kwargs):
        # requests.exceptions.InvalidURL et JSONDecodeError dérivent de ValueError
        raise ValueError(f'Invalid URL https://catalogue.example/odata?token={SECRET}')


def test_recherche_sentinel2_erreur_du_service_n_est_pas_une_erreur_de_saisie(monkeypatch):
    import Flask.utils.redis_cache as rc
    import Flask.utils.rate_limit as rl
    from Flask.modules.satellite.routes import create_satellite_blueprint
    monkeypatch.setattr(rc, 'redis_conn', lambda: None)
    monkeypatch.setattr(rl, 'redis_conn', lambda: None, raising=False)
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                      image_acquisition_service=RaisingValueError()))
    client = app.test_client()
    resp = client.get('/satellite/api/yolo/search-sentinel2?bbox=2.2,48.8,2.5,48.9')
    raw = resp.get_data(as_text=True)
    assert resp.status_code == 500 and SECRET not in raw
    assert json.loads(raw)['error'] == 'erreur interne (ValueError)'
    bad = client.get('/satellite/api/yolo/search-sentinel2?bbox=2.2,48.8,abc')
    assert bad.status_code == 400 and json.loads(bad.get_data(as_text=True))['error'] == 'bbox invalide'
