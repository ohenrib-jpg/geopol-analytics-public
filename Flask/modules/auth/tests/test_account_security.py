"""
Sécurité du compte (lot 4d, 7 octobre 2026) : mot de passe oublié, confirmation et changement d'adresse, déconnexion de
tous les appareils, e-mails seulement vers une adresse confirmée.

Vrai SQLite, vrais services, vrais cookies de session (un client de test par « appareil »). L'envoi d'e-mail est remplacé par
un enregistreur : on lit le lien exactement comme le lirait la personne.
"""

import json
import re
import sqlite3
import types
from pathlib import Path

import pytest
from flask import Flask
from flask_login import LoginManager

from Flask.modules.auth import load_active_user, tokens
from Flask.modules.auth.account_service import UserAccountService
from Flask.modules.auth.alerts_service import UserAlertsService
from Flask.modules.auth.map_profiles_service import UserMapProfilesService
from Flask.modules.auth.models import UserManager
from Flask.modules.auth.routes import create_auth_blueprint
from Flask.modules.auth.security_service import AccountSecurityService, valid_email

PW = 'motdepasse-initial'
BASE = 'https://test.example.org'


class Outbox:
    def __init__(self):
        self.mails = []

    def __call__(self, to, subject, html, text):
        self.mails.append({'to': to, 'subject': subject, 'html': html, 'text': text})
        return True

    def to(self, address):
        return [m for m in self.mails if m['to'] == address]

    def link(self, mail):
        m = re.search(r'https://test\.example\.org(/[a-z-]+)\?token=([\w.\-]+)', mail['text'])
        return m.group(1), m.group(2)


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    """Sans Redis les limites de débit laissent tout passer (fail-open) ; on évite surtout d'attendre, à chaque requête, la
    connexion à un Redis absent de cet environnement. Les tests de limite remplacent `hit` eux-mêmes."""
    monkeypatch.setattr('Flask.utils.rate_limit.redis_conn', lambda: None)


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """scrypt coûte ~0,1 s par hachage : des dizaines d'inscriptions et de connexions feraient durer la suite plusieurs
    minutes. La méthode de hachage n'est pas ce qu'on teste ici (check_password_hash lit la méthode dans le hachage)."""
    from werkzeug.security import generate_password_hash as real
    monkeypatch.setattr('Flask.modules.auth.models.generate_password_hash', lambda pw: real(pw, method='pbkdf2:sha256:1'))


@pytest.fixture
def env(tmp_path):
    db = str(tmp_path / 'users.db')
    um = UserManager(db_path=db)
    alerts, profiles = UserAlertsService(db_path=db), UserMapProfilesService(db_path=db)
    outbox = Outbox()
    app = Flask(__name__)
    app.secret_key = 'test-secret'
    lm = LoginManager(app)
    lm.user_loader(lambda uid: load_active_user(um, uid))            # le VRAI chargeur : identifiant de session « id.époque »

    @lm.unauthorized_handler
    def _unauth():
        from flask import jsonify
        return jsonify({'error': 'auth'}), 401

    security = AccountSecurityService(um, secret_getter=lambda: app.secret_key, send_email=outbox, base_url_getter=lambda: BASE)
    account = UserAccountService(um, alerts, profiles)
    app.register_blueprint(create_auth_blueprint(um, account, security))
    return types.SimpleNamespace(app=app, um=um, alerts=alerts, outbox=outbox, security=security, db=db,
                                 client=app.test_client)


def register(env, email='alice@example.org', client=None, password=PW):
    c = client or env.client()
    r = c.post('/auth/register', json={'email': email, 'password': password, 'lang': 'fr'})
    assert r.status_code == 201, r.get_data(as_text=True)
    return c


def login(env, email='alice@example.org', password=PW):
    c = env.client()
    r = c.post('/auth/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.get_data(as_text=True)
    return c


def me(c):
    return c.get('/auth/me').get_json()


# ── Jetons ──────────────────────────────────────────────────────────────────────────────────────────

def test_a_token_only_works_for_its_own_purpose_and_secret():
    t = tokens.sign('k', 'pwd-reset', {'u': 1})
    assert tokens.read('k', 'pwd-reset', t) == {'u': 1}
    assert tokens.read('k', 'verify-email', t) is None          # un jeton de réinitialisation ne confirme pas une adresse
    assert tokens.read('autre', 'pwd-reset', t) is None
    # Modifié au milieu de la signature, par un caractère toujours différent : les deux derniers caractères base64 d'une
    # signature HMAC-SHA1 portent des bits de remplissage que le décodage ignore, et « …xx » laissait passer le jeton
    # environ une fois sur mille (CI de la PR #129, 24/10/2026)
    sig_at = t.rindex('.') + 5
    tampered = t[:sig_at] + ('A' if t[sig_at] != 'A' else 'B') + t[sig_at + 1:]
    assert tokens.read('k', 'pwd-reset', tampered) is None


def test_garbage_and_oversized_tokens_are_refused_without_exception():
    for bad in (None, '', 123, [], {}, 'a.b.c', 'x' * 5000, '\x00', 'eyJ1IjoxfQ.invalid.sig'):
        assert tokens.read('k', 'pwd-reset', bad) is None


def test_an_expired_token_is_refused(monkeypatch):
    t = tokens.sign('k', 'pwd-reset', {'u': 1})
    monkeypatch.setitem(tokens.PURPOSES, 'pwd-reset', -1)
    assert tokens.read('k', 'pwd-reset', t) is None


def test_signing_needs_a_secret_key():
    with pytest.raises(ValueError):
        tokens.sign('', 'pwd-reset', {'u': 1})
    with pytest.raises(ValueError):
        tokens.sign('k', 'inconnu', {'u': 1})


def test_validity_durations_are_the_announced_ones():
    assert tokens.PURPOSES == {'pwd-reset': 3600, 'verify-email': 172800, 'change-email': 86400}


# ── Mot de passe oublié ────────────────────────────────────────────────────────────────────────────────

def test_forgot_password_answers_the_same_for_a_known_and_an_unknown_address(env):
    register(env)
    env.outbox.mails.clear()
    c = env.client()
    known = c.post('/auth/forgot-password', json={'email': 'alice@example.org'})
    unknown = c.post('/auth/forgot-password', json={'email': 'personne@example.org'})
    assert known.status_code == unknown.status_code == 200
    assert known.get_json() == unknown.get_json() == {'ok': True}              # aucune fuite sur l'existence du compte
    assert [m['to'] for m in env.outbox.mails] == ['alice@example.org']        # un seul e-mail, à la bonne adresse


def test_forgot_password_ignores_garbage_input_quietly(env):
    c = env.client()
    for body in ({}, {'email': ''}, {'email': 'pas-une-adresse'}, {'email': None}, {'email': ['a@b.fr']}, {'email': 'a@b'}):
        assert c.post('/auth/forgot-password', json=body).get_json() == {'ok': True}
    assert c.post('/auth/forgot-password', data='pas du json').status_code == 200
    assert env.outbox.mails == []


def test_forgot_password_sends_nothing_to_a_disabled_account(env):
    register(env)
    conn = sqlite3.connect(env.db)
    conn.execute("UPDATE users SET is_active = 0")
    conn.commit(); conn.close()
    env.outbox.mails.clear()
    assert env.client().post('/auth/forgot-password', json={'email': 'alice@example.org'}).status_code == 200
    assert env.outbox.mails == []


def test_forgot_password_is_throttled_per_address_with_the_same_answer(env, monkeypatch):
    register(env)
    env.outbox.mails.clear()
    allowed = iter([True, True, True, False, False])
    monkeypatch.setattr('Flask.utils.rate_limit.hit', lambda bucket, ident, limit, window: (
        next(allowed) if bucket == 'auth_forgot_email' else True))
    c = env.client()
    answers = [c.post('/auth/forgot-password', json={'email': 'alice@example.org'}) for _ in range(5)]
    assert all(a.status_code == 200 and a.get_json() == {'ok': True} for a in answers)
    assert len(env.outbox.mails) == 3                                        # au plus 3 messages, la boîte n'est pas inondée


def test_the_reset_mail_has_a_working_link_in_the_language_asked(env):
    register(env)
    env.outbox.mails.clear()
    c = env.client()
    c.post('/auth/forgot-password', json={'email': 'alice@example.org', 'lang': 'en'})
    mail = env.outbox.mails[0]
    assert 'Reset your password' in mail['subject'] and '1 hour' in mail['html']
    path, token = env.outbox.link(mail)
    assert path == '/reset-password' and token
    c.post('/auth/forgot-password', json={'email': 'alice@example.org', 'lang': 'zh'})        # langue inconnue : anglais
    assert 'Reset your password' in env.outbox.mails[1]['subject']
    c.post('/auth/forgot-password', json={'email': 'alice@example.org'})                       # pas de langue : français
    assert 'Réinitialisation' in env.outbox.mails[2]['subject']


def reset_token(env, lang='fr'):
    env.outbox.mails.clear()
    env.client().post('/auth/forgot-password', json={'email': 'alice@example.org', 'lang': lang})
    return env.outbox.link(env.outbox.mails[0])[1]


def test_reset_password_changes_it_once_and_closes_every_session(env):
    register(env)
    other_device = login(env)
    token = reset_token(env)
    env.outbox.mails.clear()
    r = env.client().post('/auth/reset-password', json={'token': token, 'new_password': 'nouveau-mot-de-passe'})
    assert r.status_code == 200 and r.get_json() == {'ok': True}
    assert env.um.get_by_email('alice@example.org').check_password('nouveau-mot-de-passe')
    assert not env.um.get_by_email('alice@example.org').check_password(PW)
    assert me(other_device)['authenticated'] is False                          # une session ouverte avant est coupée
    assert env.client().post('/auth/login', json={'email': 'alice@example.org', 'password': 'nouveau-mot-de-passe'}).status_code == 200
    again = env.client().post('/auth/reset-password', json={'token': token, 'new_password': 'encore-un-autre-mdp'})
    assert again.status_code == 400 and again.get_json()['code'] == 'TOKEN_INVALID'      # le lien ne sert qu'une fois
    assert not env.um.get_by_email('alice@example.org').check_password('encore-un-autre-mdp')
    assert [m['to'] for m in env.outbox.mails] == ['alice@example.org'] and 'modifié' in env.outbox.mails[0]['subject']


def test_a_weak_password_is_refused_and_the_link_stays_usable(env):
    register(env)
    token = reset_token(env)
    c = env.client()
    for pw, code in (('court', 'PASSWORD_TOO_SHORT'), ('x' * 201, 'PASSWORD_TOO_LONG'), ('        ', 'BAD_REQUEST'), (None, 'BAD_REQUEST')):
        r = c.post('/auth/reset-password', json={'token': token, 'new_password': pw})
        assert r.status_code == 400 and r.get_json()['code'] == code, (pw, r.get_json())
    assert c.post('/auth/reset-password', json={'token': token, 'new_password': 'assez-long-maintenant'}).status_code == 200


def test_reset_password_rejects_every_bad_token_with_one_answer(env):
    register(env)
    good = reset_token(env)
    other_purpose = tokens.sign('test-secret', 'verify-email', {'u': 1, 'e': 'alice@example.org'})
    forged = tokens.sign('pas-la-bonne-cle', 'pwd-reset', {'u': 1, 'e': 'alice@example.org', 'f': 'x'})
    c = env.client()
    for t in (None, '', 'n-importe-quoi', other_purpose, forged, good + 'x'):
        r = c.post('/auth/reset-password', json={'token': t, 'new_password': 'assez-long-maintenant'})
        assert r.status_code == 400 and r.get_json()['code'] == 'TOKEN_INVALID', t
    assert env.um.get_by_email('alice@example.org').check_password(PW)         # rien n'a bougé


def test_a_reset_link_dies_when_the_account_changed_address_or_password_meanwhile(env):
    register(env)
    token = reset_token(env)
    conn = sqlite3.connect(env.db)
    conn.execute("UPDATE users SET email = 'nouvelle@example.org'")
    conn.commit(); conn.close()
    r = env.client().post('/auth/reset-password', json={'token': token, 'new_password': 'assez-long-maintenant'})
    assert r.get_json()['code'] == 'TOKEN_INVALID'
    # changement de mot de passe entre la demande et l'usage
    c = env.client()
    register(env, 'bob@example.org', c)
    env.outbox.mails.clear()
    env.client().post('/auth/forgot-password', json={'email': 'bob@example.org'})
    tok = env.outbox.link(env.outbox.mails[0])[1]
    assert c.post('/auth/password', json={'current_password': PW, 'new_password': 'mdp-change-avant-usage'}).status_code == 200
    assert env.client().post('/auth/reset-password', json={'token': tok, 'new_password': 'assez-long-maintenant'}).get_json()['code'] == 'TOKEN_INVALID'


def test_resetting_by_link_confirms_the_address(env):
    register(env)
    assert env.um.get_by_email('alice@example.org').email_verified is False
    token = reset_token(env)
    env.client().post('/auth/reset-password', json={'token': token, 'new_password': 'assez-long-maintenant'})
    assert env.um.get_by_email('alice@example.org').email_verified is True      # le lien est arrivé à cette adresse


# ── Confirmation de l'adresse ───────────────────────────────────────────────────────────────────────────

def test_registering_sends_a_confirmation_link_and_starts_unverified(env):
    c = register(env)
    assert me(c)['user']['email_verified'] is False
    mails = env.outbox.to('alice@example.org')
    assert len(mails) == 1 and 'Confirmez' in mails[0]['subject']
    path, token = env.outbox.link(mails[0])
    assert path == '/confirm-email'


def test_confirming_the_address_is_idempotent_and_marks_it_verified(env):
    c = register(env)
    _, token = env.outbox.link(env.outbox.to('alice@example.org')[0])
    r = env.client().post('/auth/confirm-email', json={'token': token})
    assert r.status_code == 200 and r.get_json() == {'ok': True, 'kind': 'verified', 'email': 'alice@example.org'}
    assert me(c)['user']['email_verified'] is True
    assert env.client().post('/auth/confirm-email', json={'token': token}).status_code == 200      # relire le lien ne casse rien


def test_a_confirmation_link_does_not_confirm_a_new_address(env):
    register(env)
    _, token = env.outbox.link(env.outbox.to('alice@example.org')[0])
    conn = sqlite3.connect(env.db)
    conn.execute("UPDATE users SET email = 'autre@example.org'")
    conn.commit(); conn.close()
    r = env.client().post('/auth/confirm-email', json={'token': token})
    assert r.status_code == 400 and r.get_json()['code'] == 'TOKEN_INVALID'
    assert env.um.get_by_email('autre@example.org').email_verified is False


def test_resend_verification_is_for_signed_in_unverified_accounts_and_is_throttled(env, monkeypatch):
    anon = env.client()
    assert anon.post('/auth/verify/resend', json={}).status_code == 401
    c = register(env)
    env.outbox.mails.clear()
    assert c.post('/auth/verify/resend', json={'lang': 'en'}).get_json() == {'ok': True, 'already': False}
    assert len(env.outbox.mails) == 1 and 'Confirm your e-mail' in env.outbox.mails[0]['subject']
    monkeypatch.setattr('Flask.utils.rate_limit.hit', lambda *a, **k: False)
    limited = c.post('/auth/verify/resend', json={})
    assert limited.status_code == 429 and limited.get_json()['code'] == 'RATE_LIMITED'
    assert len(env.outbox.mails) == 1


def test_resend_does_nothing_once_the_address_is_verified(env):
    c = register(env)
    _, token = env.outbox.link(env.outbox.to('alice@example.org')[0])
    env.client().post('/auth/confirm-email', json={'token': token})
    env.outbox.mails.clear()
    c = login(env)
    assert c.post('/auth/verify/resend', json={}).get_json() == {'ok': True, 'already': True}
    assert env.outbox.mails == []


# ── Changement d'adresse ──────────────────────────────────────────────────────────────────────────────────

def test_changing_the_address_needs_the_password_and_a_valid_new_address(env):
    c = register(env)
    env.outbox.mails.clear()
    cases = [({'new_email': 'bob@example.org', 'password': 'faux'}, 403, 'WRONG_PASSWORD'),
             ({'new_email': 'bob@example.org', 'password': ''}, 400, 'PASSWORD_REQUIRED'),
             ({'new_email': 'pas-une-adresse', 'password': PW}, 400, 'EMAIL_INVALID'),
             ({'new_email': 'a b@example.org', 'password': PW}, 400, 'EMAIL_INVALID'),
             ({'new_email': 'ALICE@example.org', 'password': PW}, 400, 'EMAIL_SAME')]
    for body, status, code in cases:
        r = c.post('/auth/email', json=body)
        assert r.status_code == status and r.get_json()['code'] == code, (body, r.get_json())
    assert env.outbox.mails == []


def test_change_address_flow_mails_the_new_address_then_warns_the_old_one(env):
    c = register(env)
    env.outbox.mails.clear()
    r = c.post('/auth/email', json={'new_email': 'Nouvelle@Example.org', 'password': PW, 'lang': 'fr'})
    assert r.status_code == 200 and r.get_json() == {'ok': True}
    assert [m['to'] for m in env.outbox.mails] == ['nouvelle@example.org']        # seulement la NOUVELLE adresse, pas encore l'ancienne
    assert env.um.get_by_email('alice@example.org') is not None                    # rien n'a changé tant que le lien n'est pas ouvert
    path, token = env.outbox.link(env.outbox.mails[0])
    env.outbox.mails.clear()
    done = env.client().post('/auth/confirm-email', json={'token': token})
    assert done.get_json() == {'ok': True, 'kind': 'changed', 'email': 'nouvelle@example.org'}
    user = env.um.get_by_email('nouvelle@example.org')
    assert user is not None and user.email_verified is True and env.um.get_by_email('alice@example.org') is None
    notice = env.outbox.to('alice@example.org')
    assert len(notice) == 1 and 'modifiée' in notice[0]['subject']
    assert 'n***@example.org' in notice[0]['html'] and 'nouvelle@example.org' not in notice[0]['html']      # adresse masquée
    assert me(c)['user']['email'] == 'nouvelle@example.org'                        # la session continue, avec la nouvelle adresse
    again = env.client().post('/auth/confirm-email', json={'token': token})
    assert again.status_code == 400 and again.get_json()['code'] == 'TOKEN_INVALID'          # usage unique


def test_asking_for_an_address_already_used_looks_exactly_like_success(env):
    c = register(env)
    register(env, 'bob@example.org')
    env.outbox.mails.clear()
    taken = c.post('/auth/email', json={'new_email': 'bob@example.org', 'password': PW})
    free = c.post('/auth/email', json={'new_email': 'libre@example.org', 'password': PW})
    assert taken.status_code == free.status_code == 200 and taken.get_json() == free.get_json() == {'ok': True}
    assert [m['to'] for m in env.outbox.mails] == ['libre@example.org']             # aucun message à une adresse déjà inscrite


def test_an_address_taken_between_request_and_confirmation_is_refused(env):
    c = register(env)
    env.outbox.mails.clear()
    c.post('/auth/email', json={'new_email': 'course@example.org', 'password': PW})
    token = env.outbox.link(env.outbox.mails[0])[1]
    register(env, 'course@example.org')                                               # quelqu'un d'autre s'inscrit avec elle entre-temps
    r = env.client().post('/auth/confirm-email', json={'token': token})
    assert r.status_code == 409 and r.get_json()['code'] == 'EMAIL_TAKEN'
    assert env.um.get_by_email('alice@example.org') is not None


def test_a_change_link_is_void_if_the_account_moved_on(env):
    c = register(env)
    env.outbox.mails.clear()
    c.post('/auth/email', json={'new_email': 'a@example.org', 'password': PW})
    t1 = env.outbox.link(env.outbox.mails[0])[1]
    c.post('/auth/email', json={'new_email': 'b@example.org', 'password': PW})
    t2 = env.outbox.link(env.outbox.mails[1])[1]
    assert env.client().post('/auth/confirm-email', json={'token': t1}).get_json()['email'] == 'a@example.org'
    stale = env.client().post('/auth/confirm-email', json={'token': t2})        # le compte n'a plus l'adresse d'origine
    assert stale.status_code == 400 and stale.get_json()['code'] == 'TOKEN_INVALID'
    assert env.um.get_by_email('a@example.org') is not None and env.um.get_by_email('b@example.org') is None


# ── Déconnexion de tous les appareils ─────────────────────────────────────────────────────────────────────

def test_logout_everywhere_cuts_the_other_devices_and_keeps_this_one(env):
    register(env)
    phone, laptop = login(env), login(env)
    assert me(phone)['authenticated'] and me(laptop)['authenticated']
    r = laptop.post('/auth/logout-all')
    assert r.status_code == 200 and r.get_json() == {'ok': True}
    assert me(laptop)['authenticated'] is True                                       # l'appareil qui demande reste connecté
    assert me(phone)['authenticated'] is False                                       # tous les autres tombent


def test_logout_everywhere_also_kills_the_remember_me_cookie(env):
    register(env)
    phone, laptop = login(env), login(env)
    # un téléphone qui n'a plus que son cookie « se souvenir de moi » (session expirée)
    phone.delete_cookie('session')
    assert me(phone)['authenticated'] is True
    laptop.post('/auth/logout-all')
    assert me(phone)['authenticated'] is False


def test_changing_the_password_cuts_the_other_devices_and_warns_the_address(env):
    register(env)
    phone, laptop = login(env), login(env)
    env.outbox.mails.clear()
    r = laptop.post('/auth/password', json={'current_password': PW, 'new_password': 'un-autre-mot-de-passe', 'lang': 'en'})
    assert r.status_code == 200
    assert me(laptop)['authenticated'] is True and me(phone)['authenticated'] is False
    notice = env.outbox.to('alice@example.org')
    assert len(notice) == 1 and 'password was changed' in notice[0]['subject']


def test_sessions_opened_before_the_epoch_mechanism_stay_valid_until_the_first_change(env):
    um = env.um
    user = um.create('vieux@example.org', PW)
    assert load_active_user(um, str(user.id)).id == user.id                   # ancien identifiant « 12 » : époque 0
    assert load_active_user(um, f'{user.id}.0').id == user.id
    assert user.get_id() == f'{user.id}.0'
    um.bump_auth_epoch(user.id)
    assert load_active_user(um, str(user.id)) is None
    assert load_active_user(um, f'{user.id}.0') is None
    assert load_active_user(um, f'{user.id}.1').id == user.id
    for bad in (None, '', 'x', '1.x', f'{user.id}.1.2', '.1', f'{user.id}.-1', '999.0'):
        assert load_active_user(um, bad) is None, bad


def test_a_disabled_account_loses_its_session_even_with_the_right_epoch(env):
    register(env)
    c = login(env)
    conn = sqlite3.connect(env.db)
    conn.execute("UPDATE users SET is_active = 0")
    conn.commit(); conn.close()
    assert me(c)['authenticated'] is False


def test_the_new_routes_refuse_visitors_and_limit_the_account_actions(env, monkeypatch):
    anon = env.client()
    for route in ('/auth/verify/resend', '/auth/email', '/auth/logout-all'):
        assert anon.post(route, json={}).status_code == 401, route
    c = register(env)
    monkeypatch.setattr('Flask.utils.rate_limit.hit', lambda *a, **k: False)
    for route in ('/auth/email', '/auth/logout-all'):
        r = c.post(route, json={})
        assert r.status_code == 429 and r.get_json()['code'] == 'RATE_LIMITED', route


# ── Seule une adresse confirmée reçoit des e-mails ───────────────────────────────────────────────────────

def test_report_subscribers_are_confirmed_addresses_only(env):
    register(env, 'confirmee@example.org')
    register(env, 'nonconfirmee@example.org')
    for email in ('confirmee@example.org', 'nonconfirmee@example.org'):
        uid = env.um.get_by_email(email).id
        env.alerts.update_mail_prefs(uid, True, True)
    assert set(env.alerts.get_report_subscribers()) == set()
    env.um.mark_email_verified(env.um.get_by_email('confirmee@example.org').id)
    assert env.alerts.get_report_subscribers() == ['confirmee@example.org']


def test_alerts_are_not_mailed_to_an_unconfirmed_address(env):
    register(env)
    uid = env.um.get_by_email('alice@example.org').id
    env.alerts.update_mail_prefs(uid, True, False)
    row = {'id': 1, 'user_id': uid, 'type': 'keyword_rss', 'params_json': json.dumps({'keyword': 'x', 'min_articles': 1}),
           'last_triggered': None}
    called = []
    env.alerts._evaluate = lambda *a, **k: called.append('evaluated') or (True, {'count': 9, 'articles': []})
    env.alerts._send_alert_email = lambda *a, **k: called.append('mailed') or True
    assert env.alerts._check_one(row, ':memory:', object(), env.um) == 'unverified'
    assert called == []                                                           # ni évaluée, ni envoyée
    env.um.mark_email_verified(uid)
    env.alerts._check_one(row, ':memory:', object(), env.um)
    assert 'mailed' in called


def test_the_superadmin_address_is_confirmed_by_the_operator(env):
    env.um.create('admin@example.org', PW)
    assert env.um.get_by_email('admin@example.org').email_verified is False
    env.um.promote_superadmin('admin@example.org')
    assert env.um.get_by_email('admin@example.org').email_verified is True


# ── Migration d'une ancienne base, e-mails, formats ───────────────────────────────────────────────────────────

def test_an_old_database_gets_the_new_columns_and_keeps_its_accounts(tmp_path):
    db = str(tmp_path / 'vieille.db')
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE COLLATE NOCASE, "
                 "password_hash TEXT NOT NULL, created_at TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1)")
    conn.execute("INSERT INTO users (email, password_hash, created_at) VALUES ('ancien@example.org', 'x', '2026-01-01')")
    conn.commit(); conn.close()
    um = UserManager(db_path=db)
    old = um.get_by_email('ancien@example.org')
    assert old is not None and old.auth_epoch == 0 and old.email_verified is False
    UserManager(db_path=db)                                                        # deuxième démarrage : rien ne casse
    assert um.get_by_id(old.id).email == 'ancien@example.org'


def test_email_texts_escape_foreign_text_and_mask_the_new_address():
    from Flask.modules.auth import account_emails as ae
    subject, html, text = ae.render('changed_notice', 'fr', new_email='<script>x</script>@example.org')
    assert '<script>' not in html and '&lt;' in html
    assert ae.mask_email('jean.dupont@exemple.fr') == 'j***@exemple.fr'
    assert ae.mask_email('') == '***'
    assert ae.normalize_lang(None) == 'fr' and ae.normalize_lang('FR-ca') == 'fr' and ae.normalize_lang('zh') == 'en'
    with pytest.raises(ValueError):
        ae.render('inconnu', 'fr')
    link = 'https://test.example.org/reset-password?token=abc"><script>'
    html = ae.render('reset', 'en', link=link)[1]
    assert '"><script>' not in html                                                  # le lien est lui aussi échappé


def test_valid_email_is_simple_but_not_naive():
    for good in ('a@b.fr', 'prenom.nom+tag@sous.domaine.example.org', 'x@y.co'):
        assert valid_email(good), good
    for bad in ('', 'a', 'a@b', '@b.fr', 'a@.fr', 'a@b.', 'a b@c.fr', 'a@b..fr', None, 12, 'x' * 250 + '@b.fr'):
        assert not valid_email(bad), bad


def test_the_service_and_cookie_settings_are_wired_in_the_application():
    src = (Path(__file__).resolve().parents[1] / '__init__.py').read_text(encoding='utf-8')
    assert 'AccountSecurityService(user_manager' in src and "ctx.app.config['account_security_service']" in src
    assert src.index('AccountSecurityService(') > src.index('UserAccountService(')
    assert "'Lax'" in src and 'COOKIE_SECURE' in src and "_COOKIE_HTTPONLY'] = True" in src
    # le chargeur de session refuse une autre époque
    assert 'session_epoch != user.auth_epoch' in src


# ── Envoi unique aux comptes existants ─────────────────────────────────────────────────────────────────────────

def test_existing_accounts_get_one_confirmation_link_only_when_subscribed(env, monkeypatch):
    from Flask.modules.auth import verify_existing as ve
    from Flask.utils import mailer
    for email in ('abonne@example.org', 'sansabonnement@example.org', 'dejaconfirme@example.org', 'inactif@example.org'):
        register(env, email)
    ids = {e: env.um.get_by_email(e).id for e in ('abonne@example.org', 'sansabonnement@example.org', 'dejaconfirme@example.org', 'inactif@example.org')}
    for e in ('abonne@example.org', 'dejaconfirme@example.org', 'inactif@example.org'):
        env.alerts.update_mail_prefs(ids[e], True, False)
    env.um.mark_email_verified(ids['dejaconfirme@example.org'])
    conn = sqlite3.connect(env.db)
    conn.execute("UPDATE users SET is_active = 0 WHERE email = 'inactif@example.org'")
    conn.commit(); conn.close()

    dry = ve.run(env.um, 'test-secret', BASE, None, send=False)
    assert dry['pending'] == 1 and dry['emails'] == ['abonne@example.org'] and dry['dry_run'] is True and dry['sent'] == 0
    everyone = ve.run(env.um, 'test-secret', BASE, None, send=False, only_subscribed=False)
    assert set(everyone['emails']) == {'abonne@example.org', 'sansabonnement@example.org'}      # ni confirmé, ni inactif

    sent_messages = []
    monkeypatch.setattr(mailer, 'send_many', lambda cfg, messages: (sent_messages.extend(messages) or len(messages), []))
    out = ve.run(env.um, 'test-secret', BASE, object(), send=True)
    assert out['sent'] == 1 and [m.to for m in sent_messages] == ['abonne@example.org']
    m = re.search(r'/confirm-email\?token=([\w.\-]+)', sent_messages[0].text)
    data = tokens.read('test-secret', 'verify-email', m.group(1))
    assert data == {'u': ids['abonne@example.org'], 'e': 'abonne@example.org'}                    # le lien confirme bien CE compte


def test_the_one_shot_command_refuses_to_send_with_a_secret_the_web_server_does_not_share(monkeypatch, capsys):
    from Flask.modules.auth import verify_existing as ve
    monkeypatch.setattr(ve, '_load_env', lambda: None)                 # pas de .env dans cet essai
    monkeypatch.delenv('FLASK_SECRET_KEY', raising=False)
    assert ve.main(['--send']) == 2
    out = capsys.readouterr().out
    assert 'FLASK_SECRET_KEY' in out and '.env' in out


def test_the_one_shot_command_reads_the_dotenv_file_like_the_site_does(monkeypatch, capsys, tmp_path):
    """Le site tient ses variables du fichier .env (chargé par app_factory) : elles ne sont pas dans l'environnement initial
    du processus. La commande les charge de la même façon AVANT de refuser."""
    from Flask.modules.auth import verify_existing as ve
    monkeypatch.delenv('FLASK_SECRET_KEY', raising=False)
    monkeypatch.delenv('EMAIL_ADDRESS', raising=False)
    monkeypatch.setattr(ve, '_load_env', lambda: monkeypatch.setenv('FLASK_SECRET_KEY', 'cle-du-dotenv'))
    seen = {}

    class FakeApp:
        secret_key = 'cle-du-dotenv'
        config = {'user_manager': object()}
        def app_context(self):
            import contextlib
            return contextlib.nullcontext()

    monkeypatch.setattr(ve, '_load_app', lambda: FakeApp())
    monkeypatch.setattr(ve, 'run', lambda um, secret, base, cfg, **kw: seen.update(secret=secret, send=kw['send']) or
                        {'pending': 0, 'sent': 0, 'failed': [], 'dry_run': not kw['send'], 'emails': []})
    assert ve.main([]) == 0                                              # liste : jamais refusée
    assert ve.main(['--send']) == 2                                      # envoi : clé trouvée, mais EMAIL_ADDRESS toujours absent
    out = capsys.readouterr().out
    assert 'FLASK_SECRET_KEY est introuvable' not in out                 # la clé du .env a bien été vue
    assert 'EMAIL_ADDRESS' in out


def test_the_dotenv_loader_never_overrides_the_environment(monkeypatch, tmp_path):
    pytest.importorskip('dotenv')
    from Flask.modules.auth import verify_existing as ve
    monkeypatch.setenv('FLASK_SECRET_KEY', 'valeur-du-service')
    root = tmp_path / 'projet'
    (root / 'Flask' / 'modules' / 'auth').mkdir(parents=True)
    (root / '.env').write_text("FLASK_SECRET_KEY=valeur-du-fichier\nAUTRE_VARIABLE=du-fichier\n", encoding='utf-8')
    monkeypatch.setattr(ve, '__file__', str(root / 'Flask' / 'modules' / 'auth' / 'verify_existing.py'))
    monkeypatch.delenv('AUTRE_VARIABLE', raising=False)
    ve._load_env()
    assert __import__('os').environ['FLASK_SECRET_KEY'] == 'valeur-du-service'      # l'environnement du service l'emporte
    assert __import__('os').environ['AUTRE_VARIABLE'] == 'du-fichier'
    monkeypatch.delenv('AUTRE_VARIABLE', raising=False)
