"""
Module Indicators - Statistiques et indicateurs
Routes API pour statistiques globales et évolution temporelle
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_indicators(ctx: AppContext) -> AppContext:
    """
    Initialise le module Indicators

    Actions:
    1. Créer le blueprint indicators
    2. Enregistrer les routes API statistiques
    3. Stocker dans le contexte

    Args:
        ctx: AppContext avec app Flask et db_manager

    Returns:
        AppContext avec le module indicators initialisé
    """
    logger.info("[MODULE] Initialisation module Indicators...")

    try:
        from .routes import create_indicators_blueprint

        # Créer le blueprint
        indicators_bp = create_indicators_blueprint(ctx)

        # Enregistrer dans Flask avec prefix /api
        ctx.app.register_blueprint(indicators_bp, url_prefix='/api')

        # Stocker dans le contexte
        ctx.indicators_module = {
            'initialized': True,
            'routes': [
                '/api/stats',
                '/api/stats/timeline'
            ]
        }

        logger.info("[OK] Module Indicators enregistré:")
        logger.info("  - GET  /api/stats (Statistiques globales)")
        logger.info("  - GET  /api/stats/timeline (Évolution temporelle)")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Erreur initialisation module Indicators: {e}", exc_info=True)
        ctx.indicators_module = {'initialized': False, 'error': str(e)}
        return ctx
