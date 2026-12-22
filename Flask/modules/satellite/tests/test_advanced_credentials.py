"""
Identifiants Copernicus du panneau satellite : audit satellite du 07/12/2026, constat C2, tâche 2.3 (PR S3).

Constat : `/satellite/api/advanced/enable` et `/advanced/disable` ne demandaient qu'un compte inscrit. Tout inscrit
pouvait donc remplacer les identifiants Copernicus du serveur par les siens, ou couper Copernicus pour tous les
visiteurs. Les deux routes sont réservées au superadmin ; leur suppression pure reste à la décision Q5 de l'auteur.
Les deux tests de l'inscrit échouent sur l'ancien code (7b35bf3 ; S2 n'a pas changé ces routes) : l'inscrit y change
l'état du serveur. Les gardes (visiteur refusé, superadmin servi) passent sur l'ancien code comme sur le nouveau.

Doublures : application Flask réduite au blueprint, utilisateurs simulés par un en-tête de test, cache absent,
identifiants fictifs. Elles prouvent le contrôle d'accès, pas le site : contrôle réel au § 8.6 de l'audit.
"""

from types import SimpleNamespace

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.satellite.routes import create_satellite_blueprint

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}
SERVER = {'client_id': 'identifiant-du-serveur', 'client_secret': 'secret-du-serveur'}      # fictifs
OTHER = {'client_id': 'identifiant-d-un-inscrit', 'client_secret': 'secret-d-un-inscrit'}   # fictifs


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


@pytest.fixture
def client():
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        if role == 'user':
            return _User(1)
        if role == 'admin':
            return _User(2, superadmin=True)
        return None

    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                      copernicus_credentials=dict(SERVER)))
    return app.test_client()


def _state(client):
    """État du mode avancé du serveur (fermeture de la route de statut) : les identifiants qu'il utilise pour tous."""
    view = client.application.view_functions['satellite.api_advanced_status']
    for cell in view.__closure__ or ():
        value = cell.cell_contents
        if isinstance(value, dict) and 'client_secret' in value:
            return value
    raise AssertionError('état du mode avancé introuvable')


def test_un_inscrit_ne_coupe_pas_copernicus_pour_tous(client):
    response = client.post('/satellite/api/advanced/disable', headers=USER)
    assert response.status_code == 403                        # avant : 200, Copernicus coupé pour tous
    assert client.get('/satellite/api/advanced/status').get_json()['enabled'] is True
    assert _state(client)['client_id'] == SERVER['client_id']


def test_un_inscrit_ne_remplace_pas_les_identifiants_du_serveur(client):
    response = client.post('/satellite/api/advanced/enable', json=OTHER, headers=USER)
    assert response.status_code == 403                        # avant : 200, identifiants de l'inscrit pour tous
    assert _state(client)['client_id'] == SERVER['client_id']
    assert _state(client)['client_secret'] == SERVER['client_secret']


def test_garde_un_visiteur_est_refuse(client):
    assert client.post('/satellite/api/advanced/disable').status_code == 401
    assert client.post('/satellite/api/advanced/enable', json=OTHER).status_code == 401
    assert _state(client)['enabled'] is True and _state(client)['client_id'] == SERVER['client_id']


def test_garde_le_superadmin_garde_la_main(client):
    assert client.post('/satellite/api/advanced/disable', headers=ADMIN).status_code == 200
    assert _state(client)['enabled'] is False
    assert client.post('/satellite/api/advanced/enable', json=SERVER, headers=ADMIN).status_code == 200
    assert _state(client)['enabled'] is True and _state(client)['client_id'] == SERVER['client_id']
