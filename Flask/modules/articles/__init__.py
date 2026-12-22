"""
Module Articles - Gestion des articles RSS
Routes API pour récupération, filtrage et export des articles
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_articles(ctx: AppContext) -> AppContext:
    """
    Initialise le module Articles

    Actions:
    1. Créer le blueprint articles
    2. Enregistrer les routes API articles
    3. Stocker dans le contexte

    Args:
        ctx: AppContext avec app Flask et db_manager

    Returns:
        AppContext avec le module articles initialisé
    """
    logger.info("[MODULE] Initialisation module Articles...")

    try:
        from .routes import create_articles_blueprint

        # Créer le blueprint
        articles_bp = create_articles_blueprint(ctx)

        # Enregistrer dans Flask avec prefix /api
        ctx.app.register_blueprint(articles_bp, url_prefix='/api')

        # Enregistrer les routes batch (analyse par lots)
        try:
            from .routes_batch import create_batch_blueprint
            batch_bp = create_batch_blueprint(ctx)
            ctx.app.register_blueprint(batch_bp)
            batch_routes_ok = True
            logger.info("  [OK] Routes Batch enregistrees (9 routes)")
        except Exception as e:
            logger.warning(f"  [SKIP] Routes Batch: {e}")
            batch_routes_ok = False

        # Stocker dans le contexte
        ctx.articles_module = {
            'initialized': True,
            'routes': [
                '/api/articles',
                '/api/articles/filter',
                '/api/articles/export',
                '/api/batch/analyze-coherent',
                '/api/batch/cluster-report',
                '/api/batch/analyze-specific',
                '/api/batch/compare-before-after/<id>',
                '/api/batch/statistics',
                '/api/corroboration/batch-process',
                '/api/corroboration/stats/<id>',
                '/api/bayesian/batch-analyze',
                '/api/advanced/full-analysis/<id>'
            ],
            'batch_routes': batch_routes_ok
        }

        logger.info("[OK] Module Articles enregistre:")
        logger.info("  - GET  /api/articles (Recuperer articles avec filtres)")
        logger.info("  - GET  /api/articles/filter (Filtrer articles multicriteres)")
        logger.info("  - GET  /api/articles/export (Exporter articles en CSV)")
        if batch_routes_ok:
            logger.info("  - POST /api/batch/* (5 routes analyse batch)")
            logger.info("  - POST /api/corroboration/* (2 routes)")
            logger.info("  - POST /api/bayesian/* (1 route)")
            logger.info("  - POST /api/advanced/* (1 route)")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Erreur initialisation module Articles: {e}", exc_info=True)
        ctx.articles_module = {'initialized': False, 'error': str(e)}
        return ctx
