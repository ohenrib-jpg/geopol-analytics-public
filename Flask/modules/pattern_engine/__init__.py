"""
Flask/modules/pattern_engine/__init__.py
Causal Pattern Engine — enregistre, verifie et apprend des predictions systeme.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_pattern_engine(ctx: AppContext) -> AppContext:
    """Initialise le Pattern Engine : migrations PostgreSQL + blueprint routes."""
    logger.info("[MODULE] Initialisation Pattern Engine...")

    try:
        if ctx.db_manager and ctx.db_manager.db_path is None:
            from .migrations import run_migrations
            run_migrations(ctx.db_manager)
            logger.info("[OK] Pattern Engine tables PostgreSQL OK")
        else:
            logger.warning("[PATTERN_ENGINE] db_manager absent ou SQLite — tables non creees")
    except Exception as e:
        logger.error("[PATTERN_ENGINE] Init migrations error: %s", e)

    try:
        from .routes import create_pattern_engine_routes
        bp = create_pattern_engine_routes(ctx)
        ctx.app.register_blueprint(bp)
        logger.info("[OK] Pattern Engine routes enregistrees")
    except Exception as e:
        logger.warning("[PATTERN_ENGINE] Routes non chargees: %s", e)

    return ctx
