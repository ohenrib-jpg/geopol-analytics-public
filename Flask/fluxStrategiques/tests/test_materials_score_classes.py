"""
/flux-strategiques/api/materials : le score d'un matériau porte sa classe et n'est jamais fabriqué
(REGLES_DU_PROJET.md « Vérité des données » 1 à 3 ; défaut 1 de PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md).

Avant correction : `redis_scores.get(code) or static_scores.get(code, 0)` mélangeait score calculé (Redis) et score
statique du catalogue dans un même champ sans le dire, écrasait un zéro calculé par la valeur statique, substituait 0
à une valeur absente, et le paramètre `limit` envoyé par le dashboard était ignoré.

Les doublures remplacent Redis et le catalogue statique : ces tests prouvent la logique de la route, pas les valeurs
réelles du serveur. Contrôle sur le serveur :
    curl -s 'http://127.0.0.1:5000/flux-strategiques/api/materials' | python3 -m json.tool | head -40
"""

import pytest
from flask import Flask

import Flask.fluxStrategiques.app_integration as ai
from Flask.fluxStrategiques.materials import RARE_EARTHS_CATALOG, SEMICONDUCTORS_CATALOG

CODES = list(RARE_EARTHS_CATALOG) + list(SEMICONDUCTORS_CATALOG)


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__)
    app.register_blueprint(ai.create_flux_strategiques_blueprint())
    return app.test_client()


def _stub(monkeypatch, redis=None, static=None):
    """redis : {code: payload} ; static : {code: score ou None}. Un code absent de `static` n'a pas de score statique."""
    redis = redis or {}
    static = static or {}
    monkeypatch.setattr(ai, '_flux_redis_get', lambda key: redis.get(key.split(':')[2]) if key.startswith('flux:risk:') else None)
    monkeypatch.setattr(ai, '_get_static_dashboard',
                        lambda region: {'critical_materials': [{'code': c, 'score': s} for c, s in static.items()]})


def _by_code(resp):
    assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
    return {m['code']: m for m in resp.get_json()['materials']}


def test_a_computed_zero_is_a_measure_not_a_missing_value(client, monkeypatch):
    code = CODES[0]
    _stub(monkeypatch, redis={code: {'risk_score': 0.0, 'updated_at': '2026-10-25T08:00:00'}}, static={code: 61.0})
    m = _by_code(client.get('/flux-strategiques/api/materials'))[code]
    assert m['score'] == 0.0
    assert m['score_class'] == 'computed'
    assert m['score_updated_at'] == '2026-10-25T08:00:00'


def test_a_static_score_says_it_is_static(client, monkeypatch):
    code = CODES[0]
    _stub(monkeypatch, static={code: 61.0})
    m = _by_code(client.get('/flux-strategiques/api/materials'))[code]
    assert m['score'] == 61.0
    assert m['score_class'] == 'static'
    assert m['score_updated_at'] is None


def test_no_score_anywhere_stays_absent_and_sorts_last(client, monkeypatch):
    first, second = CODES[0], CODES[1]
    # `second` : charge Redis sans risk_score, aucun score statique -> absent, jamais 0
    _stub(monkeypatch, redis={second: {'risk_category': 'ELEVE'}}, static={first: 40.0})
    by_code = _by_code(client.get('/flux-strategiques/api/materials'))
    assert by_code[second]['score'] is None
    assert by_code[second]['score_class'] is None
    ranked = client.get('/flux-strategiques/api/materials').get_json()['materials']
    assert ranked[0]['code'] == first
    assert all(m['score'] is None for m in ranked[1:])


def test_limit_is_honoured_and_count_stays_the_total(client, monkeypatch):
    _stub(monkeypatch, static={c: float(i) for i, c in enumerate(CODES)})
    body = client.get('/flux-strategiques/api/materials?limit=3').get_json()
    assert len(body['materials']) == 3
    assert body['count'] == len(CODES)
    assert [m['score'] for m in body['materials']] == sorted((m['score'] for m in body['materials']), reverse=True)


@pytest.mark.parametrize('bad', ['abc', '0', '-2', ''])
def test_invalid_limit_returns_the_whole_list(client, monkeypatch, bad):
    _stub(monkeypatch, static={c: 1.0 for c in CODES})
    body = client.get('/flux-strategiques/api/materials?limit=' + bad).get_json()
    assert len(body['materials']) == len(CODES)


def test_missing_hhi_stays_absent():
    entry = ai._format_material_entry('XYZ', {'name': 'Sans HHI'}, 'rare_earth')
    assert entry['hhi'] is None
