"""
Module Cartographie - Initialisation

Ce module fournit les fonctionnalités de cartographie géopolitique avancée.
Il est conçu pour être complètement indépendant de app_factory.py et sera
intégré ultérieurement dans le processus d'initialisation global.

Dépendances:
- Flask/context.py (AppContext)
- config.py (obligatoire)
- database.py (optionnel - mode dégradé si absent)

Composants exposés:
- cartographie_service: Instance de CartographieService
- cartographie_blueprint: Blueprint Flask pour les routes cartographie
- cartographie_initialized: Indicateur booléen d'initialisation
"""


def init_cartographie(ctx):
    """
    Initialise le module cartographie et l'ajoute au contexte de l'application.

    Ce module est INDÉPENDANT de app_factory.py et sera intégré plus tard.
    Il implémente un mécanisme de fallback pour les dépendances optionnelles.

    Args:
        ctx (AppContext): Contexte de l'application contenant:
            - app: Instance Flask
            - config: Configuration chargée
            - logger: Logger configuré
            - db_manager: DatabaseManager (optionnel)

    Returns:
        AppContext: Contexte mis à jour avec le module cartographie initialisé

    Raises:
        ValueError: Si une dépendance critique est manquante
        RuntimeError: En cas d'erreur d'initialisation
    """
    try:
        # Importer les composants locaux
        from .routes import create_cartographie_blueprint
        from .services import CartographieService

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

        # Initialiser le service cartographie
        cartographie_service = CartographieService(ctx)
        cartographie_service.initialize_cartographie()  # Initialiser complètement le service
        ctx.set_component('cartographie_service', cartographie_service)

        # Créer et enregistrer le blueprint cartographie
        cartographie_bp = create_cartographie_blueprint(ctx)
        if ctx.app:
            ctx.app.register_blueprint(cartographie_bp)
            ctx.set_component('cartographie_blueprint', cartographie_bp)

        # Marquer le module comme initialisé
        ctx.set_component('cartographie_initialized', True)
        # Utiliser un logger nul si le logger n'est pas disponible
        logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
        if logger:
            logger.info("Module cartographie initialisé avec succès")

        return ctx

    except Exception as e:
        # Utiliser un logger nul si le logger n'est pas disponible
        logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else None
        if logger:
            logger.error(f"Erreur lors de l'initialisation du module cartographie: {e}", exc_info=True)
        ctx.cartographie_module = {'initialized': False, 'error': str(e)}
        return ctx