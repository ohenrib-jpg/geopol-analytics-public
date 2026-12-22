"""
Gestion du compte par son titulaire (audit alertes, 7 octobre 2026) : mot de passe, export, suppression.

Avant : la page /privacy promettait « suppression via l'interface » et « portabilité » ; rien de tel n'existait. Vrai SQLite,
vrais services, deux comptes : on vérifie l'ISOLEMENT (jamais les données d'un autre), la suppression COMPLÈTE et le tout-ou-rien.
"""

import json
import types

import pytest
from flask import Flask
from flask_login import LoginManager

from Flask.modules.auth import load_active_user
from Flask.modules.auth.account_service import MAX_PASSWORD_LEN, UserAccountService
from Flask.modules.auth.alerts_service import UserAlertsService
from Flask.modules.auth.map_profiles_service import UserMapProfilesService
from Flask.modules.auth.models import UserManager
from Flask.modules.auth.routes import ACCOUNT_ACTION_LIMITS, create_auth_blueprint

PW = 'motdepasse-initial'


class FakeRedis:
    def __init__(self):
        self.data, self.deleted = {}, []

    def get(self, key):
        return self.data.get(key)

    def delete(self, *keys):
        self.deleted.extend(keys)
        n = 0
        for k in keys:
            n += 1 if self.data.pop(k, None) is not None else 0
        return n


class FakeEconomic:
    def __init__(self):
        self.deleted_for, self.fail = [], False

    def export_user_alerts(self, uid):
        return [{'id': 1, 'name': f'Or du compte {uid}', 'triggers': [{'value': 4600.0}]}]

    def delete_user_alerts(self, uid):
        if self.fail:
            raise RuntimeError('base économique indisponible')
        self.deleted_for.append(uid)
        return 2


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = str(tmp_path / 'users.db')
    um = UserManager(db_path=db)
    alerts, profiles = UserAlertsService(db_path=db), UserMapProfilesService(db_path=db)
    redis, eco = FakeRedis(), FakeEconomic()
    svc = UserAccountService(um, alerts, profiles, economic_alert_service=lambda: eco,
                             db_manager_getter=lambda: None, redis_getter=lambda: redis)
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.secret_key = 'test-secret'
    lm = LoginManager(app)

    @lm.request_loader
    def _loader(req):
        uid = req.headers.get('X-Test-User')
        return load_active_user(um, uid) if uid else None

    @lm.unauthorized_handler
    def _unauth():
        from flask import jsonify
        return jsonify({'error': 'auth', 'code': 'AUTH_REQUIRED'}), 401

    app.register_blueprint(create_auth_blueprint(um, svc))
    # compteurs de débit en mémoire (pas de Redis) : un dictionnaire par test
    counts = {}
    import Flask.utils.rate_limit as rl
    monkeypatch.setattr(rl, 'hit', lambda bucket, ident, limit, window: counts.update({(bucket, ident): counts.get((bucket, ident), 0) + 1}) or counts[(bucket, ident)] <= limit)
    monkeypatch.setattr(rl, 'remaining_ttl', lambda bucket, ident: 600)
    alice, bob = um.create('alice@example.org', PW), um.create('bob@example.org', PW)
    for u, kw in ((alice, 'cuivre'), (bob, 'lithium')):
        alerts.create_alert(u.id, 'keyword_rss', {'keyword': kw})
        alerts.update_mail_prefs(u.id, True, True)
        profiles.save_profile(u.id, f'Profil {kw}', ['conflicts', 'osome'])
    redis.data = {f'investo:user:{alice.id}:watchlist': json.dumps(['TTE.PA']),
                  f'investo:user:{alice.id}:settings': json.dumps({'currency': 'EUR'}),
                  f'investo:user:{bob.id}:watchlist': json.dumps(['AIR.PA'])}
    return types.SimpleNamespace(um=um, alerts=alerts, profiles=profiles, redis=redis, eco=eco, svc=svc,
                                 client=app.test_client(), alice=alice, bob=bob, db=db, counts=counts)


def H(user):
    return {'X-Test-User': str(user.id)}


# ── Mot de passe ────────────────────────────────────────────────────────────

def test_a_visitor_cannot_use_any_account_route(env):
    assert env.client.post('/auth/password', json={}).status_code == 401
    assert env.client.get('/auth/export').status_code == 401
    assert env.client.delete('/auth/account', json={'password': PW}).status_code == 401


def test_password_change_replaces_the_hash_and_the_old_password_stops_working(env):
    r = env.client.post('/auth/password', headers=H(env.alice), json={'current_password': PW, 'new_password': 'nouveau-secret-1'})
    assert r.status_code == 200 and r.get_json() == {'ok': True}
    fresh = env.um.get_by_id(env.alice.id)
    assert fresh.check_password('nouveau-secret-1') and not fresh.check_password(PW)
    assert env.um.get_by_id(env.bob.id).check_password(PW)                    # l'autre compte n'a pas bougé


@pytest.mark.parametrize('payload,code,status', [
    ({'current_password': 'faux', 'new_password': 'nouveau-secret-1'}, 'WRONG_PASSWORD', 403),
    ({'current_password': PW, 'new_password': 'court'}, 'PASSWORD_TOO_SHORT', 400),
    ({'current_password': PW, 'new_password': 'x' * (MAX_PASSWORD_LEN + 1)}, 'PASSWORD_TOO_LONG', 400),
    ({'current_password': PW, 'new_password': PW}, 'PASSWORD_UNCHANGED', 400),
    ({'current_password': PW}, 'BAD_REQUEST', 400),
    ({'current_password': 12345678, 'new_password': 'nouveau-secret-1'}, 'BAD_REQUEST', 400),
])
def test_password_change_refusals_leave_the_password_untouched(env, payload, code, status):
    r = env.client.post('/auth/password', headers=H(env.alice), json=payload)
    assert (r.status_code, r.get_json()['code']) == (status, code)
    assert env.um.get_by_id(env.alice.id).check_password(PW)


def test_password_attempts_are_limited_per_account(env):
    body = {'current_password': 'faux', 'new_password': 'nouveau-secret-1'}
    codes = [env.client.post('/auth/password', headers=H(env.alice), json=body).status_code
             for _ in range(ACCOUNT_ACTION_LIMITS['auth_password'] + 1)]
    assert codes[:-1] == [403] * ACCOUNT_ACTION_LIMITS['auth_password'] and codes[-1] == 429
    assert env.client.post('/auth/password', headers=H(env.bob), json=body).status_code == 403   # l'autre compte n'est pas bloqué


# ── Export ──────────────────────────────────────────────────────────────────

def test_export_contains_the_accounts_own_data_and_nothing_else(env):
    r = env.client.get('/auth/export', headers=H(env.alice))
    assert r.status_code == 200 and 'attachment' in r.headers['Content-Disposition'] and r.headers['Cache-Control'] == 'no-store'
    data = r.get_json()
    assert data['account']['email'] == 'alice@example.org' and data['account']['id'] == env.alice.id
    assert data['email_preferences'] == {'sub_alerts': True, 'sub_weekly': True}
    assert [a['params']['keyword'] for a in data['keyword_and_zone_alerts']] == ['cuivre']
    assert [p['name'] for p in data['map_profiles']] == ['Profil cuivre']
    assert data['economic_alerts'][0]['name'] == f'Or du compte {env.alice.id}' and data['economic_alerts'][0]['triggers']
    assert data['investo_meter'] == {'watchlist': ['TTE.PA'], 'settings': {'currency': 'EUR'}}    # pas de portefeuille : rien d'inventé
    flat = json.dumps(data)
    for other in ('bob@example.org', 'lithium', 'AIR.PA'):
        assert other not in flat, other


def test_export_never_contains_the_password_hash(env):
    flat = env.client.get('/auth/export', headers=H(env.alice)).get_data(as_text=True)
    assert env.alice.password_hash not in flat and 'password' not in flat.lower()


def test_export_reports_what_it_could_not_read_instead_of_hiding_it(env):
    env.eco.export_user_alerts = lambda uid: (_ for _ in ()).throw(RuntimeError('x'))
    data = env.client.get('/auth/export', headers=H(env.alice)).get_json()
    assert data['warnings'] == ['economic_alerts_unavailable'] and data['economic_alerts'] == []


def test_export_is_limited_in_rate(env):
    codes = [env.client.get('/auth/export', headers=H(env.alice)).status_code for _ in range(ACCOUNT_ACTION_LIMITS['auth_export'] + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


# ── Suppression ─────────────────────────────────────────────────────────────

def _rows(env, table, uid):
    import sqlite3
    conn = sqlite3.connect(env.db)
    n = conn.execute(f'SELECT COUNT(*) FROM {table} WHERE ' + ('id' if table == 'users' else 'user_id') + ' = ?', (uid,)).fetchone()[0]
    conn.close()
    return n


def test_deleting_an_account_removes_everything_of_that_account_and_only_that(env):
    r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    body = r.get_json()
    assert r.status_code == 200 and body['ok'] is True and body['warnings'] == []
    for table in ('users', 'user_alerts', 'mailing_subscriptions', 'user_map_profiles'):
        assert _rows(env, table, env.alice.id) == 0, table
        assert _rows(env, table, env.bob.id) == 1, f'{table} : les lignes de l\'autre compte ont disparu'
    assert body['deleted']['users'] == 1 and body['deleted']['user_alerts'] == 1 and body['deleted']['user_map_profiles'] == 1
    assert env.eco.deleted_for == [env.alice.id] and body['deleted']['economic_alerts'] == 2
    assert all(f'investo:user:{env.alice.id}:' in k or 'ratelimit' in k for k in env.redis.deleted)
    assert f'investo:user:{env.bob.id}:watchlist' in env.redis.data and f'investo:user:{env.alice.id}:watchlist' not in env.redis.data
    assert env.um.get_by_id(env.alice.id) is None and env.um.get_by_email('alice@example.org') is None
    assert env.client.get('/auth/me', headers=H(env.alice)).get_json()['authenticated'] is False   # plus de session


def test_a_wrong_password_deletes_nothing(env):
    for pw, code in (('faux', 'WRONG_PASSWORD'), ('', 'PASSWORD_REQUIRED'), (None, 'PASSWORD_REQUIRED')):
        r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': pw})
        assert r.get_json()['code'] == code and r.status_code in (400, 403)
    assert _rows(env, 'users', env.alice.id) == 1 and _rows(env, 'user_alerts', env.alice.id) == 1
    assert env.eco.deleted_for == [] and env.redis.deleted == []                 # rien n'est touché avant la vérification


def test_the_superadmin_account_cannot_be_deleted_from_the_interface(env):
    env.um.promote_superadmin('alice@example.org')
    r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    assert r.status_code == 403 and r.get_json()['code'] == 'SUPERADMIN_PROTECTED'
    assert _rows(env, 'users', env.alice.id) == 1 and env.eco.deleted_for == []


def test_deletion_is_all_or_nothing_for_the_account_and_its_linked_tables(env, monkeypatch):
    """Un échec au milieu de la transaction annule tout : le compte garde ses alertes et ses profils."""
    real = UserManager._connect

    class Boom:
        def __init__(self, conn):
            self.conn, self.n = conn, 0

        def execute(self, sql, params=()):
            if sql.startswith('DELETE FROM user_map_profiles'):
                raise RuntimeError('panne en cours de transaction')
            return self.conn.execute(sql, params)

        def __getattr__(self, name):
            return getattr(self.conn, name)
    monkeypatch.setattr(UserManager, '_connect', lambda self: Boom(real(self)))
    r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    assert r.status_code == 500 and r.get_json()['code'] == 'DB_ERROR'
    monkeypatch.undo()
    for table in ('users', 'user_alerts', 'mailing_subscriptions', 'user_map_profiles'):
        assert _rows(env, table, env.alice.id) == 1, f'{table} : la transaction n\'a pas été annulée'


def test_a_failing_side_store_is_reported_not_hidden_and_does_not_keep_the_account_hostage(env):
    env.eco.fail = True
    r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    body = r.get_json()
    assert r.status_code == 200 and body['warnings'] == ['economic_alerts_not_deleted']
    assert _rows(env, 'users', env.alice.id) == 0


def test_deletion_attempts_are_limited_in_rate(env):
    codes = [env.client.delete('/auth/account', headers=H(env.bob), json={'password': 'faux'}).status_code
             for _ in range(ACCOUNT_ACTION_LIMITS['auth_delete'] + 1)]
    assert codes[-1] == 429 and _rows(env, 'users', env.bob.id) == 1


def test_a_session_problem_after_deletion_does_not_report_a_failure(env, monkeypatch):
    """Le compte est déjà supprimé quand on ferme la session : répondre « échec » serait faux (et sans retour possible)."""
    import Flask.modules.auth.routes as routes
    monkeypatch.setattr(routes, 'logout_user', lambda: (_ for _ in ()).throw(RuntimeError('session indisponible')))
    r = env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    assert r.status_code == 200 and r.get_json()['ok'] is True and _rows(env, 'users', env.alice.id) == 0


def test_a_deleted_email_can_be_registered_again(env):
    env.client.delete('/auth/account', headers=H(env.alice), json={'password': PW})
    again = env.um.create('alice@example.org', 'autre-motdepasse')
    assert again is not None and again.id != env.alice.id


# ── /auth/me, câblage ───────────────────────────────────────────────────────

def test_me_tells_the_page_whether_the_account_is_an_administrator(env):
    me = env.client.get('/auth/me', headers=H(env.alice)).get_json()
    assert me['authenticated'] is True and me['user']['is_superadmin'] is False and me['user']['email'] == 'alice@example.org'
    assert 'password_hash' not in json.dumps(me)


def test_without_an_account_service_the_destructive_routes_do_not_exist(tmp_path):
    um = UserManager(db_path=str(tmp_path / 'u.db'))
    app = Flask(__name__)
    app.register_blueprint(create_auth_blueprint(um))
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert '/auth/account' not in rules and '/auth/export' not in rules and '/auth/password' not in rules


def test_the_application_wires_the_service_after_the_other_account_services():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / '__init__.py').read_text(encoding='utf-8')
    assert src.index('UserAccountService(') > src.index('UserMapProfilesService(')
    assert 'create_auth_blueprint(user_manager, account_service, security_service)' in src
    assert "ctx.app.config.get('economic_alert_service')" in src             # évalué à l'usage : posé après ce module
