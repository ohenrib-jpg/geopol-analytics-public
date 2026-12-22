"""
Module Core - Services

CoreService encapsule la logique métier principale du module core.
Ce service est conçu pour être testable en isolation et indépendant
de l'architecture globale de l'application.
"""


class CoreService:
    """Service principal du module core.

    Responsabilités:
    - Initialisation de la configuration
    - Configuration de l'application Flask
    - Gestion des composants core
    - Coordination des dépendances
    """

    def __init__(self, ctx):
        """Initialise le service core.

        Args:
            ctx (AppContext): Contexte de l'application
        """
        self.ctx = ctx
        self.app = ctx.app
        self.config = ctx.config
        # Logger est optionnel - utiliser un logger nul si non disponible
        self.logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else self._create_null_logger()
        self._initialized = False

    def initialize_core(self):
        """Initialisation principale du service core.

        Cette méthode orchestrer l'initialisation complète du module core
        en suivant un processus séquentiel et sécurisé.

        Returns:
            bool: True si l'initialisation a réussi

        Raises:
            RuntimeError: En cas d'erreur d'initialisation
        """
        try:
            # Vérifier que le service n'est pas déjà initialisé
            if self._initialized:
                self.logger.warning("CoreService déjà initialisé")
                return True

            # Charger la configuration
            self._load_configuration()

            # Configurer l'application Flask
            self._configure_flask_app()

            # Initialiser les composants
            self._init_components()

            # Marquer comme initialisé
            self._initialized = True
            self.logger.info("CoreService initialisé avec succès")

            return True

        except Exception as e:
            self.logger.error(f"Échec de l'initialisation de CoreService: {e}", exc_info=True)
            raise RuntimeError(f"Échec de l'initialisation de CoreService: {e}") from e

    def _load_configuration(self):
        """Charge et valide la configuration.

        Cette méthode charge la configuration depuis le contexte et valide
        les paramètres critiques pour le bon fonctionnement du module core.
        Elle est tolérante avec les configurations déjà initialisées par init_core().

        Raises:
            ValueError: Si la configuration est invalide
        """
        # Vérifier la configuration de base
        if not self.config:
            raise ValueError("Configuration non disponible")

        # Dans le contexte de app_factory_new.py, init_core() configure déjà l'application
        # Donc nous vérifions seulement si l'application Flask est disponible
        # et nous ne validons pas les paramètres individuels
        if hasattr(self.app, 'config'):
            # L'application est déjà configurée par init_core()
            # Nous n'avons pas besoin de valider les paramètres individuels
            self.logger.info("Configuration déjà initialisée par init_core() - validation ignorée")
            return

        # Si nous ne sommes pas dans le contexte de app_factory_new.py
        # (par exemple, en mode standalone), alors nous validons les paramètres
        required_params = ['SECRET_KEY', 'DATABASE_PATH', 'STATIC_FOLDER']
        missing_params = []

        for param in required_params:
            if not self.config.get(param):
                missing_params.append(param)

        if missing_params:
            raise ValueError(f"Paramètre(s) de configuration manquant(s): {', '.join(missing_params)}")

        self.logger.debug(f"Configuration chargée: {len(self.config)} paramètres")

    def _configure_flask_app(self):
        """Configure l'application Flask.

        Configure les paramètres essentiels de l'application Flask
        tels que les dossiers statiques, les templates, et les paramètres de sécurité.

        Cette méthode est tolérante avec les applications déjà configurées par init_core().

        Raises:
            RuntimeError: Si la configuration de Flask échoue
        """
        if not self.app:
            raise RuntimeError("Application Flask non disponible")

        try:
            # Vérifier si l'application est déjà configurée
            # Dans le contexte de app_factory_new.py, init_core() configure déjà l'application
            is_already_configured = (
                hasattr(self.app, 'static_folder') and
                hasattr(self.app, 'template_folder') and
                self.app.config.get('SECRET_KEY') is not None
            )

            if not is_already_configured:
                # Configurer les paramètres de base uniquement si non déjà configurés
                self.app.config.update({
                    'SECRET_KEY': self.config['SECRET_KEY'],
                    'TEMPLATES_AUTO_RELOAD': True,
                    'MAX_CONTENT_LENGTH': 16 * 1024 * 1024  # 16MB
                })
                # JSON_SORT_KEYS n'existe plus depuis Flask 2.3 : reglage via le provider JSON
                if hasattr(self.app, 'json'):
                    self.app.json.sort_keys = False

                # Configurer les dossiers statiques
                static_folder = self.config.get('STATIC_FOLDER', 'static')
                self.app.static_folder = static_folder

                # Configurer les templates
                templates_folder = self.config.get('TEMPLATES_FOLDER', 'templates')
                self.app.template_folder = templates_folder

                self.logger.info(f"Application Flask configurée - Static: {static_folder}, Templates: {templates_folder}")
            else:
                self.logger.info("Application Flask déjà configurée par init_core() - configuration core ignorée")

        except Exception as e:
            self.logger.error(f"Échec de la configuration Flask: {e}")
            raise RuntimeError(f"Échec de la configuration Flask: {e}") from e

    def _create_null_logger(self):
        """Crée un logger nul pour éviter les erreurs si aucun logger n'est disponible.

        Returns:
            object: Logger nul avec les méthodes de base
        """
        class NullLogger:
            def debug(self, msg, *args, **kwargs):
                pass

            def info(self, msg, *args, **kwargs):
                pass

            def warning(self, msg, *args, **kwargs):
                pass

            def error(self, msg, *args, **kwargs):
                pass

            def exception(self, msg, *args, **kwargs):
                pass

        return NullLogger()

    def _init_components(self):
        """Initialise les composants nécessaires.

        Initialise les composants optionnels et les services associés
        au module core. Implémente un mécanisme de fallback pour les
        composants non disponibles.
        """
        # Initialisation de la base de données (si disponible)
        db_manager = self.ctx.get_component('db_manager')
        if db_manager:
            try:
                # Vérifier la connexion à la base de données
                db_status = db_manager.get_status()
                self.logger.info(f"Base de données connectée: {db_status}")

                # Initialiser SettingsService (nécessite db_manager)
                try:
                    from .settings_service import SettingsService
                    settings_service = SettingsService(db_manager)
                    self.ctx.set_component('settings_service', settings_service)
                    self.app.config['SETTINGS_SERVICE'] = settings_service
                    self.logger.info("SettingsService initialisé avec succès")
                except Exception as e:
                    self.logger.warning(f"SettingsService non disponible: {e}")

            except Exception as e:
                self.logger.warning(f"Base de données non accessible: {e}")
        else:
            self.logger.info("Mode dégradé: pas de base de données - SettingsService non disponible")

        # Autres composants à initialiser ici
        # (à compléter lors de la migration des autres fonctionnalités)

    def get_status(self):
        """Retourne l'état du service core.

        Returns:
            dict: État détaillé du service
        """
        return {
            'initialized': self._initialized,
            'config_loaded': bool(self.config),
            'app_configured': bool(self.app),
            'db_available': bool(self.ctx.get_component('db_manager'))
        }