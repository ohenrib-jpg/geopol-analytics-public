"""
Module Core - Initialisation

Ce module fournit les fonctionnalités centrales de l'application GEOPOL.
Il est conçu pour être complètement indépendant de app_factory.py et sera
intégré ultérieurement dans le processus d'initialisation global.

Dépendances:
- Flask/context.py (AppContext)
- config.py (obligatoire)
- database.py (optionnel - mode dégradé si absent)

Composants exposés:
- core_service: Instance de CoreService
- core_blueprint: Blueprint Flask pour les routes core
- core_initialized: Indicateur booléen d'initialisation
"""


def init_core_module(ctx):
    """
    Initialise le module core et l'ajoute au contexte de l'application.

    Ce module est INDÉPENDANT de app_factory.py et sera intégré plus tard.
    Il implémente un mécanisme de fallback pour les dépendances optionnelles.

    Args:
        ctx (AppContext): Contexte de l'application contenant:
            - app: Instance Flask
            - config: Configuration chargée
            - logger: Logger configuré
            - db_manager: DatabaseManager (optionnel)

    Returns:
        AppContext: Contexte mis à jour avec le module core initialisé

    Raises:
        ValueError: Si une dépendance critique est manquante
        RuntimeError: En cas d'erreur d'initialisation
    """
    try:
        # Importer les composants locaux
        from .routes import create_core_blueprint
        from .services import CoreService

        # Vérifier les dépendances critiques
        config = ctx.get_component('config')
        if not config:
            raise ValueError("Configuration non initialisée - dépendance critique")

        # Vérifier les dépendances optionnelles (avec fallback)
        db_manager = ctx.get_component('db_manager')
        if not db_manager:
            # Utiliser un logger nul si le logger n'est pas disponible
            logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
            if logger:
                logger.warning("DatabaseManager non initialisé - mode dégradé activé")

        # Initialiser le service core
        core_service = CoreService(ctx)
        core_service.initialize_core()  # Initialiser complètement le service
        ctx.set_component('core_service', core_service)

        # Créer et enregistrer le blueprint core
        core_bp = create_core_blueprint(ctx)
        if ctx.app:
            ctx.app.register_blueprint(core_bp)
            ctx.set_component('core_blueprint', core_bp)

        # Enregistrer le blueprint config (Settings/Config Routes)
        try:
            from .config_routes import get_config_blueprint
            config_bp = get_config_blueprint()
            if ctx.app:
                ctx.app.register_blueprint(config_bp)
                ctx.set_component('config_blueprint', config_bp)
                logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
                if logger:
                    logger.info("Config routes (Settings/Config) enregistrées avec succès")
        except Exception as e:
            logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
            if logger:
                logger.warning(f"Config routes non disponibles: {e}")

        # Marquer le module comme initialisé
        ctx.set_component('core_initialized', True)
        # Utiliser un logger nul si le logger n'est pas disponible
        logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
        if logger:
            logger.info("Module core initialisé avec succès")

        return ctx

    except Exception as e:
        # Utiliser un logger nul si le logger n'est pas disponible
        logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
        if logger:
            logger.error(f"Erreur lors de l'initialisation du module core: {e}", exc_info=True)
        ctx.core_module = {'initialized': False, 'error': str(e)}
        return ctx