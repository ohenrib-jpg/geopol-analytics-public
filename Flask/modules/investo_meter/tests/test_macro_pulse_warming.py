"""
/investo-meter/api/macro-pulse, cache froid : la réponse dit « en préparation » (warming) sans chiffre fabriqué
(REGLES_DU_PROJET.md « Vérité des données » 1 et 4 ; défaut 5 de PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md).

Avant correction : `{'indicators': [], 'pulse_score': 0}`, un score de pouls à 0 pour un cache vide. La doublure du
service remplace Redis : ce test prouve la logique de la route, pas le contenu du cache du serveur. Contrôle :
    curl -s http://127.0.0.1:5000/investo-meter/api/macro-pulse | head -c 400
"""

import types

import pytest
from flask import Flask

from Flask.modules.investo_meter.routes import create_investo_meter_blueprint


class Service:
    def __init__(self, cache):
        self.cache = cache

    def _redis_read(self, key):
        return self.cache


def _get(cache):
    app = Flask(__name__)
    app.register_blueprint(create_investo_meter_blueprint(types.SimpleNamespace(), Service(cache)))
    return app.test_client().get('/investo-meter/api/macro-pulse').get_json()


def test_cold_cache_publishes_no_pulse_score():
    body = _get(None)
    assert body['success'] is True
    assert body['warming'] is True
    assert body['macro_pulse'] is None
    assert 'pulse_score' not in str(body)


def test_warm_cache_is_returned_unchanged():
    cache = [{'id': 'fg', 'value': 42}]
    body = _get(cache)
    assert body['macro_pulse'] == cache
    assert 'warming' not in body
