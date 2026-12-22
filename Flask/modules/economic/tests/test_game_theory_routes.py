"""
Game Theory (Quant-Lab) : écritures réservées au super-admin, validation des
règles et scénarios avant enregistrement, scénarios visibles par tous les
processus, et panneau « Équilibre de Nash » alimenté.
"""

import json

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

import Flask.modules.game_theory.custom_scenarios as custom_scenarios
from Flask.modules.economic.routes_macro import create_macro_blueprint
from Flask.modules.game_theory.actors import AllianceGraph
from Flask.modules.game_theory.projector import SCENARIO_REGISTRY, StrategicProjector
from Flask.modules.game_theory.validation import clean_conditional, clean_custom_scenario

ADMIN = {'X-Test-User': 'admin'}
USER = {'X-Test-User': 'user'}
API = '/economic/api/macro/quant/game-theory'


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


RULE = {
    'rule_id': 'blocus_test',
    'trigger': "Blocus de l'île",
    'trigger_keywords': ['Blocus', 'détroit'],
    'consequences': [{'source': 'us', 'target': 'CN', 'weight_delta': -0.2,
                      'description': "Réaction d'alliés"}],
    'priority': 2,
    'notes': 'Note',
}

SCENARIO = {
    'scenario_id': 'test_duel',
    'label': 'Duel test',
    'row_actor': {'id': 'ab', 'name': 'Alpha', 'strategies': ['attendre', 'agir']},
    'col_actor': {'id': 'cd', 'name': 'Bravo', 'strategies': ['ceder', 'tenir']},
    'payoff_A': [[1, 0], [3, -2]],
    'payoff_B': [[1, 3], [0, -2]],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(AllianceGraph, 'CONDITIONALS_FILE', str(tmp_path / 'conditionals.json'))
    monkeypatch.setattr(custom_scenarios, '_DATA_DIR', str(tmp_path))
    monkeypatch.setattr(custom_scenarios, '_FILE', str(tmp_path / 'custom_scenarios.json'))
    monkeypatch.setattr('Flask.modules.economic.routes_macro.redis_get', lambda key: None)
    monkeypatch.setattr('Flask.modules.economic.routes_macro.redis_set', lambda *a, **k: True)
    yield _app().test_client()
    for sid in [k for k, reg in SCENARIO_REGISTRY.items() if 'config' in reg]:
        SCENARIO_REGISTRY.pop(sid, None)


def _app():
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        return {'user': _User(1), 'admin': _User(2, True)}.get(req.headers.get('X-Test-User'))

    app.register_blueprint(create_macro_blueprint(None))
    return app


# ── Accès ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('method,path,body', [
    ('post', '/conditionals', RULE),
    ('put', '/conditionals/blocus_test', {'priority': 1}),
    ('delete', '/conditionals/blocus_test', None),
    ('post', '/custom-scenarios', SCENARIO),
    ('delete', '/custom-scenarios/test_duel', None),
])
def test_writes_require_superadmin(client, method, path, body):
    call = getattr(client, method)
    assert call(API + path, json=body).status_code == 401
    assert call(API + path, json=body, headers=USER).status_code == 403


def test_reading_stays_public(client):
    assert client.get(API + '/conditionals').status_code == 200
    assert client.get(API + '/custom-scenarios').status_code == 200


# ── Règles conditionnelles ──────────────────────────────────────────────────

def test_rule_is_cleaned_before_saving(client, tmp_path):
    r = client.post(API + '/conditionals', json=RULE, headers=ADMIN)
    assert r.status_code == 200
    saved = json.loads((tmp_path / 'conditionals.json').read_text(encoding='utf-8'))
    rule = next(x for x in saved if x['rule_id'] == 'blocus_test')
    assert rule['trigger_keywords'] == ['blocus', 'détroit']   # minuscules : comparées au texte RSS
    assert rule['consequences'][0]['source'] == 'US'
    assert client.post(API + '/conditionals', json=RULE, headers=ADMIN).status_code == 409


@pytest.mark.parametrize('field,value', [
    ('rule_id', "x');alert(1);//"),
    ('rule_id', '<img src=x onerror=alert(1)>'),
    ('trigger', 'x' * 500),
    ('priority', 42),
    ('consequences', [{'source': 'US', 'target': 'US', 'weight_delta': 0.1}]),
    ('consequences', [{'source': 'US', 'target': 'CN', 'weight_delta': 7}]),
    ('trigger_keywords', ['k'] * 100),
])
def test_invalid_rules_are_rejected(client, field, value):
    r = client.post(API + '/conditionals', json=dict(RULE, **{field: value}), headers=ADMIN)
    assert r.status_code == 400
    assert r.get_json()['success'] is False


def test_update_only_touches_editable_fields(client, tmp_path):
    client.post(API + '/conditionals', json=RULE, headers=ADMIN)
    r = client.put(API + '/conditionals/blocus_test', headers=ADMIN,
                   json={'priority': 1, 'rule_id': 'autre', 'created_by': 'pirate', 'edges': {}})
    assert r.status_code == 200
    rule = next(x for x in AllianceGraph().list_conditionals() if x['rule_id'] == 'blocus_test')
    assert rule['priority'] == 1
    assert rule['created_by'] == 'admin'
    assert client.put(API + '/conditionals/blocus_test', json={'priority': 'haute'},
                      headers=ADMIN).status_code == 400
    assert client.put(API + '/conditionals/inconnue', json={'priority': 1},
                      headers=ADMIN).status_code == 404


def test_delete_unknown_rule_is_404(client):
    assert client.delete(API + '/conditionals/inconnue', headers=ADMIN).status_code == 404


# ── Scénarios personnalisés ─────────────────────────────────────────────────

def test_custom_scenario_round_trip(client):
    r = client.post(API + '/custom-scenarios', json=SCENARIO, headers=ADMIN)
    assert r.status_code == 200
    r = client.get(API + '?scenario=test_duel')
    assert r.status_code == 200
    data = r.get_json()
    assert set(data['equilibrium_strategies']) == {'ab', 'cd'}
    assert client.delete(API + '/custom-scenarios/test_duel', headers=ADMIN).status_code == 200
    assert client.get(API + '?scenario=test_duel').status_code == 404


@pytest.mark.parametrize('patch', [
    {'scenario_id': 'Duel Test'},
    {'row_actor': {'id': 'ab', 'name': 'A', 'strategies': ['s%d' % i for i in range(9)]}},
    {'col_actor': {'id': 'ab', 'name': 'B', 'strategies': ['x', 'y']}},
    {'payoff_A': [[1, 0], [3, float('inf')]]},
    {'payoff_B': [[1, 3], [0, 10_000]]},
    {'label': 'L' * 200},
])
def test_invalid_scenarios_are_rejected(client, patch):
    r = client.post(API + '/custom-scenarios', json=dict(SCENARIO, **patch), headers=ADMIN)
    assert r.status_code == 400


def test_scenario_created_elsewhere_is_found(client):
    """Créé par un autre worker gunicorn : absent du registre de ce processus."""
    custom_scenarios.CustomScenarioManager._save_all([clean_custom_scenario(SCENARIO)])
    assert 'test_duel' not in SCENARIO_REGISTRY
    assert client.get(API + '?scenario=test_duel').status_code == 200
    # Supprimé ailleurs : retiré du registre à la synchronisation suivante
    custom_scenarios.CustomScenarioManager._save_all([])
    custom_scenarios.CustomScenarioManager.sync_registry()
    assert 'test_duel' not in SCENARIO_REGISTRY


def test_invalid_query_parameters(client):
    assert client.get(API + '?scenario=../../etc').status_code == 400
    assert client.get(API + '/alliances?row=<script>').status_code == 400
    assert client.get(API + '/coupling?a=IR&b=' + 'X' * 40).status_code == 400


def test_builtin_summary_exposes_equilibrium():
    p = StrategicProjector()
    p.analyze('ormuz', data={})
    summary = p.get_summary('ormuz')
    strategies = summary['equilibrium_strategies'][summary['row_actor']]
    assert abs(sum(strategies.values()) - 1) < 1e-3


def test_cleaners_accept_valid_payloads():
    assert clean_conditional(RULE)['rule_id'] == 'blocus_test'
    assert clean_custom_scenario(SCENARIO)['row_actor']['strategies'] == ['attendre', 'agir']
