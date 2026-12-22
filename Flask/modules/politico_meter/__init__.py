"""
Module Politico-meter
Analyse de popularite politique via articles RSS et posts sociaux.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_politico_meter(ctx: AppContext) -> AppContext:
    """
    Initialise le module Politico-meter.

    1. Cree le service (DDL + seed France)
    2. Cree et enregistre le blueprint (routes HTML + API)
    3. Stocke dans le contexte

    Args:
        ctx: AppContext avec db_manager PostgreSQL

    Returns:
        AppContext enrichi
    """
    logger.info("[MODULE] Initialisation module Politico-meter...")

    try:
        from .service import PoliticoMeterService
        from .routes import create_politico_meter_blueprint

        service = PoliticoMeterService(ctx.db_manager)
        logger.info("[OK] PoliticoMeterService initialise (tables + seed)")

        bp = create_politico_meter_blueprint(ctx, service)
        ctx.app.register_blueprint(bp)
        logger.info("[OK] Blueprint politico-meter enregistre")
        logger.info("     Routes: /politico-meter/, /api/politico-meter/*")

        ctx.set_component('politico_meter_service', service)
        ctx.set_component('politico_meter_initialized', True)
        # Exposer dans app.config pour les tâches Celery
        ctx.app.config['politico_meter_service'] = service

        logger.info("[OK] Module Politico-meter initialise avec succes")
        return ctx

    except Exception as e:
        logger.error("[ERROR] Echec initialisation Politico-meter: %s", e, exc_info=True)
        ctx.set_component('politico_meter_initialized', False)
        return ctx
