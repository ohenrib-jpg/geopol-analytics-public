"""
Module RSS - Gestion des Flux et Agrégation Multi-Sources
"""

import logging
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_rss(ctx: AppContext) -> AppContext:
    """
    Initialise le module RSS en plusieurs étapes avec gestion d'erreurs robuste

    Actions:
    1. Initialisation du Multi-Source Aggregator (flux RSS de la DB)
    2. Initialisation du RSSManager
    3. Création et enregistrement des routes feeds
    4. Stockage dans le contexte et app.config

    Args:
        ctx: AppContext avec db_manager déjà initialisé

    Returns:
        AppContext avec les composants RSS initialisés

    Notes:
        - Le Multi-Source Aggregator a besoin de db_manager
        - Le RSSManager a besoin de db_manager
        - Le blueprint feeds a besoin de db_manager
        - Tous sont indépendants mais partagent db_manager
    """
    logger.info("[MODULE] Initialisation du module RSS...")

    # Garder trace des services créés
    services_created = {}

    try:
        # ============================================================
        # 1. MULTI-SOURCE AGGREGATOR (Agrégation de flux RSS)
        # ============================================================
        logger.info("\n[RSS-1] Initialisation du Multi-Source Aggregator...")

        try:
            try:
                from Flask.multi_source_aggregator import get_multi_source_aggregator
            except ImportError:
                from multi_source_aggregator import get_multi_source_aggregator
            multi_source_agg = get_multi_source_aggregator(db_manager=ctx.db_manager)
            ctx.app.config['MULTI_SOURCE_ENABLED'] = True
            ctx.multi_source_aggregator = multi_source_agg
            services_created['multi_source_aggregator'] = True
            logger.info(f"  ✓ Multi-Source Aggregator initialisé avec {len(multi_source_agg.sources)} sources")
        except Exception as e:
            logger.warning(f"  [SKIP] Multi-Source Aggregator: {e}")
            multi_source_agg = None
            services_created['multi_source_aggregator'] = False

        # ============================================================
        # 2. RSS MANAGER (Gestion des flux RSS)
        # ============================================================
        logger.info("\n[RSS-2] Initialisation du RSS Manager...")

        try:
            try:
                from Flask.rss_manager import RSSManager
            except ImportError:
                from rss_manager import RSSManager
            # Récupérer les analyseurs depuis le contexte
            sentiment_analyzer = getattr(ctx, 'sentiment_analyzer', None)
            theme_analyzer = getattr(ctx, 'theme_analyzer', None)
            rss_manager = RSSManager(
                ctx.db_manager,
                sentiment_analyzer=sentiment_analyzer,
                theme_analyzer=theme_analyzer
            )
            ctx.app.config['RSS_MANAGER'] = rss_manager
            ctx.rss_manager = rss_manager
            services_created['rss_manager'] = True
            logger.info(f"  ✓ RSSManager initialisé (sentiment: {sentiment_analyzer is not None}, theme: {theme_analyzer is not None})")
        except Exception as e:
            logger.warning(f"  [SKIP] RSSManager: {e}")
            rss_manager = None
            services_created['rss_manager'] = False

        # ============================================================
        # 3. ROUTES FEEDS API (Blueprint)
        # ============================================================
        logger.info("\n[RSS-3] Initialisation des routes Feeds API...")

        try:
            try:
                from Flask.routes_feeds import create_feeds_blueprint
            except ImportError:
                from routes_feeds import create_feeds_blueprint
            feeds_api_bp = create_feeds_blueprint(ctx.db_manager)
            ctx.app.register_blueprint(feeds_api_bp)
            ctx.app.config['FEEDS_MANAGEMENT_ENABLED'] = True
            ctx.feeds_blueprint = feeds_api_bp
            services_created['feeds_api_bp'] = True
            logger.info("  ✓ Routes Feeds API enregistrées")
            logger.info(f"     API: http://localhost:5000/api/feeds")
        except Exception as e:
            logger.warning(f"  [SKIP] Routes Feeds API: {e}")
            services_created['feeds_api_bp'] = False

        # ============================================================
        # 3.5 ROUTES RSS SUPPLEMENTAIRES (sources, test-feed, update-feeds)
        # ============================================================
        logger.info("\n[RSS-3.5] Initialisation des routes RSS supplementaires...")

        try:
            from .routes import create_rss_routes_blueprint
            rss_routes_bp = create_rss_routes_blueprint(ctx)
            ctx.app.register_blueprint(rss_routes_bp)
            services_created['rss_routes'] = True
            logger.info("  ✓ Routes RSS supplementaires enregistrees")
            logger.info("     - GET /api/sources")
            logger.info("     - GET /api/test-feed")
            logger.info("     - POST /api/update-feeds (legacy)")
        except Exception as e:
            logger.warning(f"  [SKIP] Routes RSS supplementaires: {e}")
            services_created['rss_routes'] = False

        # ============================================================
        # 4. STOCKAGE DANS LE CONTEXTE
        # ============================================================
        logger.info("\n[RSS-4] Stockage des composants dans le contexte...")

        # Stockage explicite des composants pour référence
        if multi_source_agg:
            ctx.multi_source_aggregator = multi_source_agg
        if rss_manager:
            ctx.rss_manager = rss_manager
        if 'feeds_api_bp' in locals():
            ctx.feeds_blueprint = feeds_api_bp

        # Stockage du statut du module
        total_services = len(services_created)
        successful_services = sum(services_created.values())

        # Mettre à jour le statut dans le contexte
        if not hasattr(ctx, 'rss_module') or ctx.rss_module is None:
            ctx.rss_module = {}

        ctx.rss_module.update({
            'initialized': True,
            'services_created': services_created,
            'stats': {
                'total': total_services,
                'successful': successful_services,
                'failed': total_services - successful_services
            }
        })

        logger.info(f"[OK] Module RSS initialisé avec {successful_services}/{total_services} services")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module RSS: {e}", exc_info=True)

        # Marquer le module comme non initialisé
        ctx.rss_module = {
            'initialized': False,
            'error': str(e),
            'traceback': None  # traceback.format_exc() si besoin
        }

        return ctx
