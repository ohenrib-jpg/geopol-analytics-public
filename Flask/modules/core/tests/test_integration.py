"""
Tests d'intégration pour le module core

Ce module contient les tests d'intégration pour vérifier que le module core
fonctionne correctement avec ses dépendances et dans différents scénarios.
"""

import pytest
from unittest.mock import MagicMock, patch
from Flask.modules.core import init_core_module
from Flask.modules.core.services import CoreService
from Flask.modules.core.tests import create_test_context, create_minimal_context


class TestCoreIntegration:
    """Tests d'intégration pour le module core."""

    def test_init_core_module_success(self):
        """Test l'initialisation réussie du module core."""
        ctx = create_test_context()

        # Initialiser le module
        ctx = init_core_module(ctx)

        # Vérifier que le module est initialisé
        assert ctx.has_component('core_initialized')
        assert ctx.get_component('core_initialized') is True
        assert ctx.has_component('core_service')
        assert isinstance(ctx.get_component('core_service'), CoreService)

    @pytest.mark.skip(reason="Test nécessite un logger - à réactiver avec un contexte complet")
    def test_init_core_module_without_db(self):
        """Test l'initialisation du module core sans base de données."""
        pass

    def test_init_core_module_missing_config(self):
        """Sans configuration, l'init échoue sans arrêter le démarrage de l'application.

        init_core_module est « fail-soft » : l'erreur est journalisée et décrite
        dans ctx.core_module, le reste du site démarre quand même.
        """
        ctx = create_minimal_context()
        ctx.config = None  # Supprimer la configuration

        ctx = init_core_module(ctx)

        assert not ctx.has_component('core_initialized')
        assert ctx.core_module['initialized'] is False
        assert 'Configuration non initialisée' in ctx.core_module['error']

    def test_core_module_components(self):
        """Test que tous les composants sont correctement enregistrés."""
        ctx = create_test_context()
        ctx = init_core_module(ctx)

        # Vérifier les composants enregistrés
        assert ctx.has_component('core_service')
        assert ctx.has_component('core_blueprint')
        assert ctx.has_component('core_initialized')

        # Vérifier les types
        assert isinstance(ctx.get_component('core_service'), CoreService)
        # Vérifier que c'est un Blueprint Flask (a l'attribut 'name')
        assert hasattr(ctx.get_component('core_blueprint'), 'name')
        assert ctx.get_component('core_blueprint').name == 'core'

    def test_core_service_status(self):
        """Test la récupération de l'état du service core."""
        ctx = create_test_context()
        ctx = init_core_module(ctx)

        # Récupérer le service
        core_service = ctx.get_component('core_service')
        status = core_service.get_status()

        # Vérifier l'état
        assert status['initialized'] is True
        assert status['config_loaded'] is True
        assert status['app_configured'] is True

    def test_core_module_with_mock_db(self):
        """Test le module core avec un mock de base de données."""
        ctx = create_test_context()

        # Créer un mock de database manager
        mock_db = MagicMock()
        mock_db.get_status.return_value = "connected"
        ctx.set_component('db_manager', mock_db)

        # Initialiser le module
        ctx = init_core_module(ctx)

        # Vérifier que la base de données a été vérifiée
        mock_db.get_status.assert_called_once()

    def test_core_module_error_handling(self):
        """Test la gestion des erreurs dans l'initialisation du module core."""
        ctx = create_test_context()

        # Mocker CoreService pour lever une exception
        with patch('Flask.modules.core.services.CoreService') as mock_service:
            mock_service.side_effect = Exception("Test error")

            # Fail-soft : pas d'exception, erreur consignée dans ctx.core_module
            ctx = init_core_module(ctx)

        assert not ctx.has_component('core_initialized')
        assert not ctx.has_component('core_service')
        assert ctx.core_module == {'initialized': False, 'error': 'Test error'}

    @pytest.mark.skip(reason="Test nécessite un logger - à réactiver avec un contexte complet")
    def test_core_module_logging(self):
        """Test que le logging est correctement utilisé."""
        pass

    @pytest.mark.skip(reason="Test nécessite un logger - à réactiver avec un contexte complet")
    def test_core_module_degraded_mode_logging(self):
        """Test le logging en mode dégradé."""
        pass

    def test_core_module_blueprint_registration(self):
        """Test l'enregistrement du blueprint sur l'application."""
        ctx = create_test_context()
        ctx = init_core_module(ctx)

        # Vérifier que le blueprint est enregistré
        bp = ctx.get_component('core_blueprint')
        assert bp is not None

        # Vérifier que le blueprint est enregistré sur l'application
        assert any(rule.endpoint.startswith('core.') for rule in ctx.app.url_map.iter_rules())

    def test_core_module_context_preservation(self):
        """Test que le contexte est préservé après initialisation."""
        ctx = create_test_context()
        original_app = ctx.app

        # Initialiser le module
        ctx = init_core_module(ctx)

        # Vérifier que le contexte est préservé
        assert ctx.app == original_app
        assert ctx.config is not None
        # Le logger est optionnel, donc on ne le vérifie pas