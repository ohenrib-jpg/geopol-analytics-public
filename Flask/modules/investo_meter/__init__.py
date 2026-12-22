"""
Module Investo-meter
Tableau de bord investissement geopolitique : pays, secteurs, actifs, alertes, rapports IA.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_investo_meter(ctx: AppContext) -> AppContext:
    """
    Initialise le module Investo-meter.

    1. Cree le service (agregation des API existantes)
    2. Cree et enregistre le blueprint (routes HTML + API)
    3. Stocke dans le contexte

    Args:
        ctx: AppContext avec services economiques et securite initialises

    Returns:
        AppContext enrichi
    """
    logger.info("[MODULE] Initialisation module Investo-meter...")

    try:
        from .service import InvestoMeterService
        from .routes import create_investo_meter_blueprint

        service = InvestoMeterService(ctx)
        logger.info("[OK] InvestoMeterService initialise")

        bp = create_investo_meter_blueprint(ctx, service)
        ctx.app.register_blueprint(bp)
        logger.info("[OK] Blueprint investo-meter enregistre")
        logger.info("     Routes: /investo-meter/, /investo-meter/api/*")

        ctx.set_component('investo_meter_service', service)
        ctx.set_component('investo_meter_initialized', True)
        ctx.app.config['investo_meter_service'] = service

        logger.info("[OK] Module Investo-meter initialise avec succes")
        return ctx

    except Exception as e:
        logger.error("[ERROR] Echec initialisation Investo-meter: %s", e, exc_info=True)
        ctx.set_component('investo_meter_initialized', False)
        return ctx
