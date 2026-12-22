"""
Flask/modules/maslow/__init__.py
Maslow Souverain — Pyramide sociale par pays.
Mesure la cohesion interne sous contrainte via 5 niveaux hierarchiques.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_maslow(ctx: AppContext) -> AppContext:
    """Initialise le module Maslow : migrations PostgreSQL + blueprint routes."""
    logger.info("[MODULE] Initialisation Maslow Souverain...")

    # Migrations PostgreSQL
    try:
        if ctx.db_manager and ctx.db_manager.db_path is None:
            from .migrations import run_migrations
            run_migrations(ctx.db_manager)
            logger.info("[OK] Maslow tables PostgreSQL OK")
        else:
            logger.warning("[MASLOW] db_manager absent ou SQLite — tables non creees")
    except Exception as e:
        logger.error("[MASLOW] Init migrations error: %s", e)

    # Blueprint routes
    try:
        from .routes import create_maslow_blueprint
        bp = create_maslow_blueprint(ctx)
        ctx.app.register_blueprint(bp)
        logger.info("[OK] Maslow routes enregistrees (/maslow/api/*)")
    except Exception as e:
        logger.warning("[MASLOW] Routes non chargees: %s", e)

    return ctx
