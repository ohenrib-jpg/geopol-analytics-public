"""
Alertes de compte (audit alertes, 7 octobre 2026) : trois défauts de comptage et de limite.

  - le badge « n / 5 actives » comptait TOUTES les alertes alors que la limite ne compte que les actives ;
  - réactiver une alerte ne revérifiait pas la limite : on dépassait 5 en désactivant puis réactivant ;
  - supprimer une alerte inexistante (ou d'un autre compte) répondait « ok » : le 404 de la route n'était jamais atteint.
"""

import pytest
from flask import Flask
from flask_login import LoginManager

from Flask.modules.auth import load_active_user
from Flask.modules.auth.alerts_routes import create_alerts_blueprint
from Flask.modules.auth.alerts_service import MAX_ALERTS_PER_USER, AlertLimitReached, UserAlertsService
from Flask.modules.auth.models import UserManager


@pytest.fixture
def env(tmp_path):
    db = str(tmp_path / 'users.db')
    um = UserManager(db_path=db)
    svc = UserAlertsService(db_path=db)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def _loader(req):
        uid = req.headers.get('X-Test-User')
        return load_active_user(um, uid) if uid else None

    @lm.unauthorized_handler
    def _unauth():
        from flask import jsonify
        return jsonify({'error': 'auth'}), 401

    app.register_blueprint(create_alerts_blueprint(svc))
    a, b = um.create('a@example.org', 'motdepasse1'), um.create('b@example.org', 'motdepasse1')
    return type('E', (), {'svc': svc, 'client': app.test_client(), 'a': {'X-Test-User': str(a.id)}, 'b': {'X-Test-User': str(b.id)},
                          'aid': a.id, 'bid': b.id})


def _fill(env, n):
    ids = []
    for i in range(n):
        out = env.svc.create_alert(env.aid, 'keyword_rss', {'keyword': f'mot{i}'})
        assert out['ok'], out
        ids.append(out['alert']['id'])
    return ids


def test_the_badge_counts_active_alerts_only_and_the_total_is_given_apart(env):
    ids = _fill(env, MAX_ALERTS_PER_USER)
    env.client.patch(f'/auth/alerts/{ids[0]}/toggle', headers=env.a)          # une désactivée
    body = env.client.get('/auth/alerts', headers=env.a).get_json()
    assert body['count'] == MAX_ALERTS_PER_USER - 1 and body['total'] == MAX_ALERTS_PER_USER and body['max'] == MAX_ALERTS_PER_USER


def test_reactivating_cannot_exceed_the_limit(env):
    ids = _fill(env, MAX_ALERTS_PER_USER)
    assert env.client.patch(f'/auth/alerts/{ids[0]}/toggle', headers=env.a).get_json()['is_active'] is False
    extra = env.svc.create_alert(env.aid, 'keyword_rss', {'keyword': 'une-de-plus'})        # la place libérée est reprise
    assert extra['ok']
    r = env.client.patch(f'/auth/alerts/{ids[0]}/toggle', headers=env.a)                    # réactiver la 1re : 6 actives
    assert r.status_code == 409 and r.get_json()['code'] == 'LIMIT'
    assert env.svc.count_active(env.aid) == MAX_ALERTS_PER_USER                            # la limite tient
    with pytest.raises(AlertLimitReached):
        env.svc.toggle_alert(ids[0], env.aid)


def test_deactivating_is_always_allowed_even_at_the_limit(env):
    ids = _fill(env, MAX_ALERTS_PER_USER)
    assert env.client.patch(f'/auth/alerts/{ids[1]}/toggle', headers=env.a).status_code == 200


def test_deleting_an_unknown_or_foreign_alert_is_a_404_and_touches_nothing(env):
    mine = _fill(env, 1)[0]
    assert env.client.delete('/auth/alerts/999999', headers=env.a).status_code == 404
    assert env.client.delete(f'/auth/alerts/{mine}', headers=env.b).status_code == 404       # l'alerte d'un autre compte
    assert env.svc.count_active(env.aid) == 1
    assert env.client.delete(f'/auth/alerts/{mine}', headers=env.a).status_code == 200
    assert env.client.delete(f'/auth/alerts/{mine}', headers=env.a).status_code == 404       # déjà supprimée
