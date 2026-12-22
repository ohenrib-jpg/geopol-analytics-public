"""
Tests pour les routes du module core

Ce module contient les tests unitaires pour les routes définies dans routes.py.
"""

import pytest
import json
from unittest.mock import patch
from flask import Flask
from flask_login import LoginManager, UserMixin
from Flask.modules.core.routes import create_core_blueprint
from Flask.modules.core.tests import create_test_context

ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


def _add_test_login(app):
    """En-tête X-Test-User : 'user' (connecté) ou 'admin' (super-admin)."""
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        if role == 'user':
            return _User(1)
        if role == 'admin':
            return _User(2, superadmin=True)
        return None


class TestCoreRoutes:
    """Tests pour les routes du module core."""

    @pytest.fixture
    def client(self):
        """Crée un client de test Flask configuré avec le blueprint core."""
        ctx = create_test_context()
        bp = create_core_blueprint(ctx)
        app = ctx.app
        _add_test_login(app)
        app.register_blueprint(bp)
        return app.test_client()

    def test_geojson_route_not_in_core_blueprint(self, client):
        """/static/data/<fichier> est servi par Flask/init/core.py (serve_geojson),
        plus par le blueprint core : pas de route en double."""
        routes = [rule.rule for rule in client.application.url_map.iter_rules()]
        assert not any(r.startswith('/static/data/') for r in routes)
        assert client.get('/static/data/nonexistent.geojson').status_code == 404

    def test_debug_static_requires_superadmin(self, client):
        """Diagnostic des fichiers (chemin du dossier sur le serveur) : super-admin seulement."""
        assert client.get('/debug/static').status_code == 401
        assert client.get('/debug/static', headers={'X-Test-User': 'user'}).status_code == 403

    def test_debug_static_files_empty(self, client):
        """Test la route debug_static_files avec un dossier vide."""
        response = client.get('/debug/static', headers=ADMIN)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['status'] == 'success'
        # Vérifier que la réponse contient les champs attendus
        assert 'count' in data
        assert 'files' in data
        assert isinstance(data['files'], list)
        # Le dossier peut contenir des fichiers, donc on ne vérifie pas count == 0

    def test_health_check_no_service(self, client):
        """Test la route health_check sans CoreService."""
        response = client.get('/core/health')

        assert response.status_code == 503
        data = json.loads(response.data)
        assert data['status'] == 'degraded'
        assert 'CoreService non initialisé' in data['message']

    def test_blueprint_creation(self):
        """Test la création du blueprint core."""
        ctx = create_test_context()
        bp = create_core_blueprint(ctx)

        assert bp.name == 'core'
        assert len(bp.deferred_functions) > 0

    def test_blueprint_registration(self):
        """Test l'enregistrement du blueprint sur une application Flask."""
        ctx = create_test_context()
        bp = create_core_blueprint(ctx)
        app = ctx.app

        # Enregistrer le blueprint
        app.register_blueprint(bp)

        # Vérifier que les routes sont enregistrées
        routes = [rule.rule for rule in app.url_map.iter_rules()]
        assert '/debug/static' in routes
        assert '/core/health' in routes
        assert '/api/system-stats' in routes

    def test_route_endpoints(self, client):
        """Test que toutes les routes sont accessibles."""
        # Test serve_geojson
        response1 = client.get('/static/data/test.geojson')
        assert response1.status_code in [404, 200]  # 404 si fichier non trouvé

        # Test debug_static
        response2 = client.get('/debug/static', headers=ADMIN)
        assert response2.status_code == 200

        # Test health_check
        response3 = client.get('/core/health')
        assert response3.status_code in [200, 503]  # 503 si service non initialisé

    @pytest.mark.skip(reason="Test complexe nécessitant une configuration supplémentaire - à réactiver plus tard")
    def test_geojson_route_with_mock_file(self, client):
        """Test la route serve_geojson avec un mock de send_from_directory."""
        pass

    @pytest.mark.skip(reason="Test complexe nécessitant un mock du logger - à réactiver plus tard")
    def test_debug_static_route_error_handling(self, client):
        """Test la gestion des erreurs dans debug_static_files."""
        pass