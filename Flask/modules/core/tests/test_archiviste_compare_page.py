"""Page de comparaison de l'Archiviste (audit fonctionnel du 17/12/2026, lot 3).

Journal du serveur (A18) : « Template archiviste_compare.html non trouvé: Could not build url for endpoint
'archiviste_v4_frontend.index' ». Le blueprint des pages est enregistré dans le blueprint « archiviste_v4 » : son nom
complet est « archiviste_v4.archiviste_v4_frontend.index ». Le gabarit utilisait le nom court : la page rendait à la
place un JSON « Interface de comparaison en développement ».

Les routes sont les vraies (`create_frontend_routes`), enregistrées comme dans `app_integration.py` ; l'application
est minimale (sans base ni service) et lit les gabarits du dépôt.
"""
import os

import pytest
from flask import Blueprint, Flask

from Flask.archiviste_v4.routes.frontend_routes import create_frontend_routes

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))


@pytest.fixture
def client():
    app = Flask(__name__, template_folder=os.path.join(ROOT, 'templates'),
                static_folder=os.path.join(ROOT, 'static'))
    main_bp = Blueprint('archiviste_v4', __name__)
    main_bp.register_blueprint(create_frontend_routes(service=None), url_prefix='')
    app.register_blueprint(main_bp, url_prefix='/archiviste-v4')
    app.testing = True
    return app.test_client()


def test_la_page_de_comparaison_rend_son_gabarit(client):
    r = client.get('/archiviste-v4/compare')
    assert r.status_code == 200
    assert r.mimetype == 'text/html'
    body = r.get_data(as_text=True)
    assert 'href="/archiviste-v4/"' in body          # le lien « Retour à la recherche »
    assert 'en développement' not in body
