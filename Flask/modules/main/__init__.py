"""
Module Main - Pages principales de l'application
Gère les routes de pages HTML: index, dashboard, ia-analysis, etc.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_main(ctx: AppContext) -> AppContext:
    """
    Initialise le module Main (Pages principales)

    Actions:
    1. Créer le blueprint main
    2. Enregistrer les routes de pages HTML
    3. Stocker dans le contexte

    Args:
        ctx: AppContext avec app Flask

    Returns:
        AppContext avec le module main initialisé
    """
    logger.info("[MODULE] Initialisation module Main...")

    try:
        from .routes import create_main_blueprint

        # Créer le blueprint
        main_bp = create_main_blueprint(ctx)

        # Enregistrer dans Flask (pas de prefix pour pages HTML)
        ctx.app.register_blueprint(main_bp)

        # Archive des rapports IA : /rapports, /rapport/<id>, /api/ia/reports (indépendante du générateur de rapports)
        try:
            from Flask.modules.ia.reports_routes import create_reports_blueprint
            ctx.app.register_blueprint(create_reports_blueprint(ctx))
        except Exception as e:
            logger.warning("[SKIP] Archive des rapports IA: %s", e)

        # Stocker dans le contexte
        ctx.main_module = {
            'initialized': True,
            'routes': ['/', '/dashboard', '/ia-analysis', '/weak-indicators/', '/shutdown-complete']
        }

        logger.info("[OK] Module Main enregistré:")
        logger.info("  - GET  / (Page d'accueil)")
        logger.info("  - GET  /dashboard (Dashboard analyses)")
        logger.info("  - GET  /ia-analysis (Analyse IA)")
        logger.info("  - GET  /weak-indicators/ (redirige vers /security-governance#signaux)")
        logger.info("  - GET  /shutdown-complete (Confirmation arrêt)")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Erreur initialisation module Main: {e}", exc_info=True)
        ctx.main_module = {'initialized': False, 'error': str(e)}
        return ctx
