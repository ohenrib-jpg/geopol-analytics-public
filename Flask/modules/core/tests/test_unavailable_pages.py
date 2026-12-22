"""
Pages qui répondaient 500 sur le serveur (relevé A15 du 16/12/2026 ; audit fonctionnel, F1 et B1.7).

- /economic/strategic-metals/<metal> et /sdr/global/stats demandaient un gabarit qui n'a jamais existé ;
- /flux-strategiques/metrics appelait une méthode que le collecteur n'a jamais eue.

Règle 6 de REGLES_DU_PROJET.md : une façade non branchée le dit (« non disponible ») au lieu d'une erreur. Application minimale :
seuls les blueprints concernés, avec les vrais gabarits du dépôt.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def client():
    app = Flask('pages_test', template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config['TESTING'] = True
    # Doublure de l'injection faite par le module d'authentification (Flask/modules/auth) : un visiteur non connecté
    app.context_processor(lambda: {'user_authenticated': False, 'is_superadmin': False, 'current_user': None})
    from Flask.modules.economic.routes import create_economic_blueprint
    from Flask.sdr.routes_sdr_dashboard import create_sdr_dashboard_page_blueprint
    from Flask.fluxStrategiques.app_integration import create_flux_strategiques_blueprint
    app.register_blueprint(create_economic_blueprint(SimpleNamespace()))
    app.register_blueprint(create_sdr_dashboard_page_blueprint())
    app.register_blueprint(create_flux_strategiques_blueprint())
    return app.test_client()


@pytest.mark.parametrize('path,back', [
    ('/economic/strategic-metals/lithium', '/economic/strategic-metals'),
    ('/sdr/global/stats', '/sdr/global'),
])
def test_a_page_that_was_never_built_says_it_is_not_available(client, path, back):
    resp = client.get(path)
    body = resp.get_data(as_text=True)
    assert resp.status_code == 404
    assert 'Page non disponible' in body
    assert f'href="{back}"' in body


def test_the_prometheus_address_says_the_format_is_not_available(client):
    resp = client.get('/flux-strategiques/metrics')
    body = resp.get_data(as_text=True)
    assert resp.status_code == 501
    assert 'non disponibles' in body and '/flux-strategiques/api/monitoring/metrics' in body
