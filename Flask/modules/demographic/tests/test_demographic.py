"""Initialisation du module démographique sur un contexte d'application réel (Flask, configuration, base factice).

L'ancien test construisait AppContext() sans application ni configuration et lisait un composant que le module n'écrit
plus : il échouait partout depuis le passage au contexte typé.
"""

from unittest.mock import MagicMock

from flask import Flask

from Flask.context import AppContext
from Flask.modules.demographic import init_demographic


def test_demographic_module_registers_its_routes_and_marks_itself_initialised():
    app = Flask(__name__)
    ctx = AppContext(app=app, config={})
    ctx.db_manager = MagicMock()
    ctx = init_demographic(ctx)
    assert ctx.demographic_module['initialized'] is True, ctx.demographic_module
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert '/demo-stats' in rules
    assert app.test_client().get('/demo-stats').get_json()['success'] is True
