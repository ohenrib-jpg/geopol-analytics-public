"""Route /api/earthquakes/data : la date est celle de l'instantané, et un cache vide n'est pas « aucun séisme »
(audit fonctionnel, lot 5 ; règles 2, 4 et 8 de REGLES_DU_PROJET.md).

Avant : sans date dans l'instantané, la route publiait l'heure courante comme date des données ; avec un cache vide,
elle répondait `success: True`, une liste vide et un compte de 0, qu'un lecteur prend pour une mesure (aucun séisme).

Doublure : la lecture Redis est remplacée ; la route et son blueprint sont les vrais.
"""
from flask import Flask

from Flask.modules.geopolitical import earthquake_routes


def _client(monkeypatch, cached):
    monkeypatch.setattr(earthquake_routes, '_eq_redis_get', lambda key: cached)
    app = Flask(__name__)
    app.register_blueprint(earthquake_routes.create_earthquake_blueprint(earthquake_integration=None))
    return app.test_client()


def test_the_snapshot_keeps_its_own_date(monkeypatch):
    feature = {'properties': {'mag': 5.1, 'place': 'Hokkaido'}}
    with_date = {'geojson': {'features': [feature]}, 'timestamp': '2026-12-18T20:25:00'}
    body = _client(monkeypatch, with_date).get('/api/earthquakes/data').get_json()
    assert body['success'] is True and body['count'] == 1 and body['timestamp'] == '2026-12-18T20:25:00'
    body = _client(monkeypatch, {'geojson': {'features': [feature]}}).get('/api/earthquakes/data').get_json()
    assert body['timestamp'] is None                                 # date inconnue : absente, pas « maintenant »


def test_an_empty_cache_is_a_declared_failure_not_zero_earthquakes(monkeypatch):
    r = _client(monkeypatch, None).get('/api/earthquakes/data')
    body = r.get_json()
    assert r.status_code == 503 and body['success'] is False
    assert body['count'] is None and body['earthquakes'] is None
    assert 'error' in body
