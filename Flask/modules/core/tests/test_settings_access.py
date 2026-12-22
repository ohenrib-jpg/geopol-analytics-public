"""
Parametres globaux (Flask/settings_routes.py) : le mot de passe SMTP n'est
jamais renvoye, seuls les super-admins modifient les parametres.
"""

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.settings_routes import PASSWORD_MASK, create_settings_blueprint

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


class FakeSettingsService:
    def __init__(self):
        self.store = {'display': {'theme': 'dark'}, 'ml': {},
                      'email': {'enabled': True, 'smtp_server': 'smtp.example.org',
                                'email_address': 'alertes@example.org',
                                'email_password': 'secret-smtp-123'}}
        self.saved = []

    def get_all_settings(self):
        return {k: dict(v) for k, v in self.store.items()}

    def save_settings(self, settings):
        self.saved.append(settings)
        for cat, values in settings.items():       # sauvegarde par cle, comme SettingsService
            self.store.setdefault(cat, {}).update(values)
        return True


@pytest.fixture
def client():
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        return _User(2, True) if role == 'admin' else (_User(1) if role == 'user' else None)

    svc = FakeSettingsService()
    app.register_blueprint(create_settings_blueprint(None, svc))
    c = app.test_client()
    c.svc = svc
    return c


def test_smtp_password_never_returned(client):
    for headers in ({}, USER, ADMIN):
        assert 'secret-smtp-123' not in client.get('/api/settings', headers=headers).get_data(as_text=True)
    # Le super-administrateur voit le mot de passe masqué ; les autres ne reçoivent plus les détails des courriels
    # (test suivant, audit fonctionnel du 17/12/2026)
    assert client.get('/api/settings', headers=ADMIN).get_json()['email']['email_password'] == PASSWORD_MASK


def test_email_details_are_returned_to_the_superadmin_only(client):
    for headers in ({}, USER):
        data = client.get('/api/settings', headers=headers).get_json()
        assert data['email'] == {'enabled': True}
        assert data['display'] == {'theme': 'dark'}                     # le reste des réglages est inchangé
    email = client.get('/api/settings', headers=ADMIN).get_json()['email']
    assert email['email_address'] == 'alertes@example.org' and email['smtp_server'] == 'smtp.example.org'


@pytest.mark.parametrize('path', ['/api/settings', '/api/settings/test-email'])
def test_writes_are_admin_only(client, path):
    body = {'email': {'smtp_server': 'evil.example', 'default_recipients': 'x@evil.example'}}
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers=USER).status_code == 403
    assert client.svc.saved == []


def test_admin_save_keeps_password_when_not_retyped(client):
    for pwd in ('', PASSWORD_MASK):
        resp = client.post('/api/settings', headers=ADMIN,
                           json={'email': {'smtp_server': 'smtp2.example.org', 'email_password': pwd}})
        assert resp.status_code == 200
        assert client.svc.store['email']['email_password'] == 'secret-smtp-123'
        assert client.svc.store['email']['smtp_server'] == 'smtp2.example.org'
    client.post('/api/settings', headers=ADMIN, json={'email': {'email_password': 'nouveau-mdp'}})
    assert client.svc.store['email']['email_password'] == 'nouveau-mdp'
