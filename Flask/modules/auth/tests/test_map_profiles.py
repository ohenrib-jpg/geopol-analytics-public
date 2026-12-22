"""
Profils de carte personnalisés (audit /map) : réservés aux comptes, stockés PAR compte.

Avant : /api/geopol/profiles écrivait dans un fichier partagé du serveur, sans authentification — n'importe
quel visiteur pouvait créer, modifier ou supprimer les profils de tous. Ces tests vérifient le remplacement :
  - visiteur → 401 sur toutes les routes ;
  - un compte ne voit, ne remplace et ne supprime que SES profils ;
  - validation (nom, couches connues), limite par compte ;
  - MAP_LAYER_KEYS (Python) reste identique à LayerBatches.LAYERS (JavaScript).
"""

import pathlib
import re

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.modules.auth.map_profiles_routes import create_map_profiles_blueprint
from Flask.modules.auth.map_profiles_service import (
    MAP_LAYER_KEYS, MAX_NAME_LEN, MAX_PROFILES_PER_USER, UserMapProfilesService, validate_profile)
from Flask.modules.auth.models import UserManager

ALICE = {'X-Test-User': '1'}
BOB = {'X-Test-User': '2'}
REPO = pathlib.Path(__file__).resolve().parents[4]


class _User(UserMixin):
    def __init__(self, uid):
        self.id = uid
        self.is_superadmin = False


@pytest.fixture
def service(tmp_path):
    db = str(tmp_path / 'users.db')
    UserManager(db_path=db)                       # crée les tables, dont user_map_profiles
    return UserMapProfilesService(db_path=db)


@pytest.fixture
def client(service):
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        uid = req.headers.get('X-Test-User')
        return _User(int(uid)) if uid else None

    app.register_blueprint(create_map_profiles_blueprint(service))
    return app.test_client()


# ── Table des couches : une seule vérité, vérifiée ───────────────────────────

def test_layer_keys_match_the_javascript_table():
    src = (REPO / 'static' / 'js' / 'layer_batches.js').read_text(encoding='utf-8')
    block = src.split('const LAYERS = {', 1)[1].split('\n  };', 1)[0]
    js_keys = re.findall(r'^\s{4}([a-z_]+):\s*\{', block, flags=re.M)
    assert js_keys, 'table LAYERS introuvable dans layer_batches.js'
    assert set(js_keys) == set(MAP_LAYER_KEYS), 'MAP_LAYER_KEYS (Python) et LayerBatches.LAYERS (JS) ont divergé'


# ── Validation ───────────────────────────────────────────────────────────────

def test_validate_normalizes_name_and_layer_order():
    ok, (name, layers) = validate_profile('  Ma   veille \n Sahel ', ['osome', 'entities', 'osome'])
    assert ok and name == 'Ma veille Sahel'
    assert layers == ['entities', 'osome']                       # ordre stable, sans doublon


@pytest.mark.parametrize('name,layers', [
    (None, ['osome']), ('', ['osome']), ('   ', ['osome']), ('x' * (MAX_NAME_LEN + 1), ['osome']),
    ('ok', 'osome'), ('ok', []), ('ok', ['osome', 'couche_inventee']), ('ok', [1]),
])
def test_validate_rejects_bad_profiles(name, layers):
    ok, msg = validate_profile(name, layers)
    assert not ok and isinstance(msg, str) and msg


def test_name_is_stored_verbatim_not_html_escaped(service):
    """L'échappement est l'affaire de l'affichage (textContent côté navigateur), pas du stockage."""
    res = service.save_profile(1, '<b>Zone & co</b>', ['osome'])
    assert res['ok'] and res['profile']['name'] == '<b>Zone & co</b>'


# ── Service : isolement entre comptes ────────────────────────────────────────

def test_profiles_are_per_account(service):
    service.save_profile(1, 'Veille', ['entities', 'osome'])
    service.save_profile(2, 'Veille', ['fires'])                  # même nom, autre compte : aucun conflit
    assert [p['layers'] for p in service.list_profiles(1)] == [['entities', 'osome']]
    assert [p['layers'] for p in service.list_profiles(2)] == [['fires']]


def test_same_name_replaces_instead_of_duplicating(service):
    first = service.save_profile(1, 'Veille', ['entities'])
    again = service.save_profile(1, 'Veille', ['entities', 'air'])
    assert first['created'] and not again['created']
    assert first['profile']['id'] == again['profile']['id']
    assert service.list_profiles(1)[0]['layers'] == ['entities', 'air']


def test_cannot_delete_someone_elses_profile(service):
    pid = service.save_profile(1, 'Veille', ['entities'])['profile']['id']
    assert service.delete_profile(2, pid) is False
    assert len(service.list_profiles(1)) == 1
    assert service.delete_profile(1, pid) is True
    assert service.list_profiles(1) == []


def test_limit_per_account_applies_to_new_names_only(service):
    for i in range(MAX_PROFILES_PER_USER):
        assert service.save_profile(1, f'p{i}', ['entities'])['ok']
    full = service.save_profile(1, 'un-de-trop', ['entities'])
    assert not full['ok'] and full['status'] == 409
    assert service.save_profile(1, 'p0', ['air'])['ok']           # remplacer reste possible
    assert service.save_profile(2, 'autre-compte', ['air'])['ok']  # la limite est par compte


# ── Routes : réservées aux comptes ───────────────────────────────────────────

@pytest.mark.parametrize('method,url', [('get', '/auth/map-profiles'), ('post', '/auth/map-profiles'),
                                        ('delete', '/auth/map-profiles/1')])
def test_visitor_gets_401_with_auth_required_code(client, method, url):
    resp = getattr(client, method)(url, json={'name': 'x', 'layers': ['osome']})
    assert resp.status_code == 401
    assert resp.get_json()['code'] == 'AUTH_REQUIRED'


def test_account_round_trip(client):
    created = client.post('/auth/map-profiles', json={'name': 'Veille', 'layers': ['osome', 'entities']}, headers=ALICE)
    assert created.status_code == 201
    pid = created.get_json()['profile']['id']

    listing = client.get('/auth/map-profiles', headers=ALICE).get_json()
    assert listing['count'] == 1 and listing['max'] == MAX_PROFILES_PER_USER
    assert listing['profiles'][0]['layers'] == ['entities', 'osome']
    assert listing['layers'] == list(MAP_LAYER_KEYS)

    assert client.post('/auth/map-profiles', json={'name': 'Veille', 'layers': ['air']}, headers=ALICE).status_code == 200
    assert client.get('/auth/map-profiles', headers=BOB).get_json()['count'] == 0
    assert client.delete(f'/auth/map-profiles/{pid}', headers=BOB).status_code == 404
    assert client.delete(f'/auth/map-profiles/{pid}', headers=ALICE).status_code == 200


def test_invalid_payloads_are_400_and_limit_is_409(client):
    assert client.post('/auth/map-profiles', json={'name': 'x', 'layers': ['inconnue']}, headers=ALICE).status_code == 400
    assert client.post('/auth/map-profiles', json={'layers': ['osome']}, headers=ALICE).status_code == 400
    assert client.post('/auth/map-profiles', data='pas du json', headers=ALICE).status_code == 400
    for i in range(MAX_PROFILES_PER_USER):
        client.post('/auth/map-profiles', json={'name': f'p{i}', 'layers': ['air']}, headers=ALICE)
    assert client.post('/auth/map-profiles', json={'name': 'z', 'layers': ['air']}, headers=ALICE).status_code == 409
