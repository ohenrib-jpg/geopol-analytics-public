"""
Routes /economic/api/alerts : des alertes DE COMPTE (audit /map, alertes).

Avant : tout le monde pouvait créer, modifier, supprimer les alertes de tous, sans propriétaire ; l'e-mail partait
vers une adresse administrateur unique ; l'API acceptait une condition vide. Ici : visiteur → lecture des alertes
partagées seulement ; compte → ses alertes ; super-admin → tout ; chaque écriture refusée à un visiteur (401).
"""

import types

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.economic import alert_pipeline as ap
from Flask.modules.economic.routes_alerts import create_alerts_blueprint

ALICE, BOB, ADMIN = {'X-Test-User': '1'}, {'X-Test-User': '2'}, {'X-Test-User': '99'}
GOOD = {'name': 'Or > 4550', 'indicator_id': 'gold', 'condition': '>', 'threshold': 4550}


class _User(UserMixin):
    def __init__(self, uid):
        self.id = uid
        self.is_superadmin = uid == 99


@pytest.fixture
def client(service):
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        uid = req.headers.get('X-Test-User')
        return _User(int(uid)) if uid else None

    app.register_blueprint(create_alerts_blueprint(types.SimpleNamespace(alert_service=service)))
    return app.test_client()


def _create(client, headers=ALICE, **kw):
    return client.post('/economic/api/alerts', json={**GOOD, **kw}, headers=headers)


def _shared(service, name='partagée'):
    from Flask.economic.models.alert import EconomicAlert
    a = EconomicAlert(name=name, indicator_id='gold', indicator_type='commodity', condition='>', threshold=1.0,
                      threshold_type='absolute', user_id=None)
    a.id = service.create_alert(a)
    return a


# ── Écritures : réservées aux comptes ────────────────────────────────────────

@pytest.mark.parametrize('method,url', [('post', '/economic/api/alerts'), ('put', '/economic/api/alerts/1'),
                                        ('delete', '/economic/api/alerts/1'), ('post', '/economic/api/alerts/1/toggle')])
def test_visitor_cannot_write(client, method, url):
    resp = getattr(client, method)(url, json=GOOD)
    assert resp.status_code == 401 and resp.get_json()['code'] == 'AUTH_REQUIRED'


def test_creation_sets_the_owner_and_hides_the_owner_id(client, service):
    resp = _create(client)
    assert resp.status_code == 201
    data = resp.get_json()['data']
    assert data['owner'] == 'me' and data['can_edit'] is True and 'user_id' not in data
    assert data['indicator_type'] == 'commodity'                      # dérivé du catalogue, pas du client
    assert service.get_alert(data['id']).user_id == 1                 # le propriétaire est bien enregistré


def test_creation_validates_the_form(client):
    """L'alerte « OR » de production (condition vide) ne peut plus être créée."""
    assert _create(client, condition='').status_code == 400
    assert _create(client, indicator_id='fed_rate').status_code == 400
    assert _create(client, threshold='abc').status_code == 400
    assert client.post('/economic/api/alerts', data='pas du json', headers=ALICE).status_code == 400


def test_limit_per_account(client):
    for i in range(ap.MAX_ECONOMIC_ALERTS_PER_USER):
        assert _create(client, name=f'a{i}').status_code == 201
    over = _create(client, name='de trop')
    assert over.status_code == 409 and over.get_json()['code'] == 'LIMIT'
    assert _create(client, headers=BOB).status_code == 201            # la limite est par compte


# ── Lecture : partagées pour tous, propres pour le compte ────────────────────

def test_visibility(client, service):
    _shared(service)
    _create(client, headers=ALICE, name='alice')
    _create(client, headers=BOB, name='bob')
    names = lambda headers=None, q='': sorted(a['name'] for a in client.get('/economic/api/alerts' + q, headers=headers).get_json()['data'])
    assert names() == ['partagée']
    assert names(ALICE) == ['alice', 'partagée']
    assert names(ALICE, '?mine=1') == ['alice']
    assert names(None, '?mine=1') == []                                # visiteur : rien de « à lui »
    assert names(ADMIN) == ['alice', 'bob', 'partagée']


def test_other_accounts_alert_does_not_exist_for_me(client):
    other = _create(client, headers=BOB).get_json()['data']['id']
    assert client.get(f'/economic/api/alerts/{other}', headers=ALICE).status_code == 404
    assert client.put(f'/economic/api/alerts/{other}', json={'name': 'x'}, headers=ALICE).status_code == 404
    assert client.delete(f'/economic/api/alerts/{other}', headers=ALICE).status_code == 404
    assert client.post(f'/economic/api/alerts/{other}/toggle', json={'active': False}, headers=ALICE).status_code == 404
    assert client.get(f'/economic/api/alerts/{other}', headers=BOB).status_code == 200


def test_shared_alert_is_read_only_except_for_the_admin(client, service):
    shared = _shared(service).id
    assert client.get(f'/economic/api/alerts/{shared}').get_json()['data']['can_edit'] is False
    r = client.delete(f'/economic/api/alerts/{shared}', headers=ALICE)
    assert r.status_code == 403 and r.get_json()['code'] == 'SHARED_ALERT'
    assert client.post(f'/economic/api/alerts/{shared}/toggle', json={'active': False}, headers=ALICE).status_code == 403
    assert client.delete(f'/economic/api/alerts/{shared}', headers=ADMIN).status_code == 200


# ── Modification, bascule, suppression ───────────────────────────────────────

def test_update_keeps_the_owner_and_revalidates(client, service):
    aid = _create(client).get_json()['data']['id']
    ok = client.put(f'/economic/api/alerts/{aid}', json={'threshold': 4700, 'condition': 'increase_pct'}, headers=ALICE)
    assert ok.status_code == 200
    got = service.get_alert(aid)
    assert got.user_id == 1 and got.condition == 'increase_pct' and got.threshold_type == 'percentage'
    assert client.put(f'/economic/api/alerts/{aid}', json={'condition': ''}, headers=ALICE).status_code == 400
    assert service.get_alert(aid).condition == 'increase_pct'          # refus : rien n'a changé


def test_admin_editing_a_shared_alert_does_not_adopt_it(client, service):
    shared = _shared(service).id
    assert client.put(f'/economic/api/alerts/{shared}', json={'threshold': 5}, headers=ADMIN).status_code == 200
    assert service.get_alert(shared).user_id is None


def test_toggle_and_delete_own_alert(client, service):
    aid = _create(client).get_json()['data']['id']
    assert client.post(f'/economic/api/alerts/{aid}/toggle', json={'active': False}, headers=ALICE).status_code == 200
    assert service.get_alert(aid).active is False
    assert client.delete(f'/economic/api/alerts/{aid}', headers=ALICE).status_code == 200
    assert service.get_alert(aid) is None


# ── Catalogue, déclenchements, statistiques ──────────────────────────────────

def test_indicator_catalogue_is_public_and_matches_the_pipeline(client):
    body = client.get('/economic/api/alerts/indicators').get_json()
    assert {i['id'] for i in body['data']} == {i['id'] for i in ap.INDICATORS}
    assert body['conditions'] == list(ap.OFFERED_CONDITIONS) and 'index' in body['types']


def test_triggered_feed_is_scoped_and_carries_the_alert_name(client, service):
    _shared(service, 'partagée')
    _create(client, headers=ALICE, name='alice', threshold=1)
    _create(client, headers=BOB, name='bob', threshold=1)
    from Flask.economic.tests.test_alert_pipeline import market_redis
    ap.run_check(service, market_redis())
    feed = lambda headers=None: sorted(t['alert_name'] for t in client.get('/economic/api/alerts/triggered?hours=1', headers=headers).get_json()['data'])
    assert feed() == ['partagée']
    assert feed(ALICE) == ['alice', 'partagée']
    assert feed(ADMIN) == ['alice', 'bob', 'partagée']
    assert client.get('/economic/api/alerts/triggered?hours=abc').status_code == 400


def test_stats_are_scoped(client, service):
    _shared(service)
    _create(client, headers=ALICE)
    assert client.get('/economic/api/alerts/stats').get_json()['stats']['total_alerts'] == 1
    assert client.get('/economic/api/alerts/stats', headers=ALICE).get_json()['stats']['total_alerts'] == 2


def test_alert_carries_its_last_check_trace(client, service):
    aid = _create(client, threshold=999999).get_json()['data']['id']
    from Flask.economic.tests.test_alert_pipeline import market_redis
    ap.run_check(service, market_redis())
    data = client.get(f'/economic/api/alerts/{aid}', headers=ALICE).get_json()['data']
    assert data['last_status'] == 'not_met' and data['last_value'] == 4600.0 and data['last_checked_at']
