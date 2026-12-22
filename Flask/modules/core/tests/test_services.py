"""
Tests pour CoreService

Ce module contient les tests unitaires pour la classe CoreService.
"""

import pytest
from unittest.mock import MagicMock, patch
from Flask.modules.core.services import CoreService
from Flask.modules.core.tests import create_test_context, create_minimal_context


class TestCoreService:
    """Tests pour la classe CoreService."""

    def test_initialization(self):
        """Test l'initialisation de CoreService."""
        ctx = create_test_context()
        service = CoreService(ctx)

        # Vérifier que les attributs sont correctement initialisés
        assert service.ctx == ctx
        assert service.app == ctx.app
        assert service.config == ctx.config
        # Vérifier que le logger existe (peut être un logger nul)
        assert hasattr(service, 'logger')
        assert service.logger is not None
        assert service._initialized is False

    def test_initialize_core_success(self):
        """Test l'initialisation réussie de CoreService."""
        ctx = create_test_context()
        service = CoreService(ctx)

        # Initialiser le service
        result = service.initialize_core()

        # Vérifier que l'initialisation a réussi
        assert result is True
        assert service._initialized is True

    def test_initialize_core_already_initialized(self):
        """Test l'initialisation multiple de CoreService."""
        ctx = create_test_context()
        service = CoreService(ctx)

        # Première initialisation
        service.initialize_core()

        # Deuxième initialisation (doit logger un warning mais réussir)
        with patch.object(service.logger, 'warning') as mock_warning:
            result = service.initialize_core()
            mock_warning.assert_called_once_with("CoreService déjà initialisé")

        assert result is True

    def test_load_configuration_success(self):
        """Test le chargement réussi de la configuration."""
        ctx = create_test_context()
        service = CoreService(ctx)

        # Appeler la méthode de chargement de configuration
        service._load_configuration()

        # Vérifier que la configuration est valide
        assert service.config is not None
        assert 'SECRET_KEY' in service.config

    def test_load_configuration_skips_validation_when_app_configured(self):
        """Application déjà configurée par init_core() : validation des clés ignorée."""
        ctx = create_test_context()
        service = CoreService(ctx)
        del service.config['SECRET_KEY']

        service._load_configuration()  # ne lève pas

    def test_load_configuration_missing_key_standalone(self):
        """Mode autonome (sans application Flask) : une clé requise manquante est signalée."""
        ctx = create_test_context()
        service = CoreService(ctx)
        service.app = None
        del service.config['SECRET_KEY']

        with pytest.raises(ValueError, match="Paramètre\\(s\\) de configuration manquant\\(s\\): SECRET_KEY"):
            service._load_configuration()

    def test_configure_flask_app_keeps_existing_config(self):
        """Application déjà configurée par init_core() : sa configuration n'est pas écrasée."""
        ctx = create_test_context()
        service = CoreService(ctx)
        service.app.config['MAX_CONTENT_LENGTH'] = 1234

        service._configure_flask_app()

        assert service.app.config['MAX_CONTENT_LENGTH'] == 1234
        assert service.app.config['SECRET_KEY'] == 'test-secret-key'

    def test_configure_flask_app_success(self):
        """Application non configurée : paramètres de base appliqués."""
        ctx = create_test_context()
        service = CoreService(ctx)
        service.config = dict(service.app.config)  # config source distincte de app.config
        service.app.config['SECRET_KEY'] = None    # application pas encore configurée

        service._configure_flask_app()

        assert service.app.config['SECRET_KEY'] == 'test-secret-key'
        assert service.app.config['TEMPLATES_AUTO_RELOAD'] is True
        assert service.app.config['MAX_CONTENT_LENGTH'] == 16 * 1024 * 1024
        assert service.app.json.sort_keys is False

    def test_configure_flask_app_no_app(self):
        """Test la configuration sans application Flask."""
        ctx = create_minimal_context()
        service = CoreService(ctx)
        service.app = None  # Simuler l'absence d'application

        # Vérifier que RuntimeError est levé
        with pytest.raises(RuntimeError, match="Application Flask non disponible"):
            service._configure_flask_app()

    def test_init_components_with_db(self):
        """Test l'initialisation des composants avec base de données."""
        ctx = create_test_context()
        service = CoreService(ctx)

        # Mock du database manager
        mock_db = MagicMock()
        mock_db.get_status.return_value = "connected"
        ctx.set_component('db_manager', mock_db)

        # Initialiser les composants
        service._init_components()

        # Vérifier que la base de données a été vérifiée
        mock_db.get_status.assert_called_once()

    def test_init_components_without_db(self):
        """Test l'initialisation des composants sans base de données."""
        ctx = create_minimal_context()
        service = CoreService(ctx)

        # Initialiser les composants (pas de db_manager)
        with patch.object(service.logger, 'info') as mock_info:
            service._init_components()
            mock_info.assert_called_with("Mode dégradé: pas de base de données - SettingsService non disponible")

    def test_get_status_initialized(self):
        """Test la récupération de l'état avec service initialisé."""
        ctx = create_test_context()
        service = CoreService(ctx)
        service.initialize_core()

        status = service.get_status()

        assert status['initialized'] is True
        assert status['config_loaded'] is True
        assert status['app_configured'] is True

    def test_get_status_not_initialized(self):
        """Test la récupération de l'état avec service non initialisé."""
        ctx = create_test_context()
        service = CoreService(ctx)

        status = service.get_status()

        assert status['initialized'] is False
        assert status['config_loaded'] is True
        assert status['app_configured'] is True