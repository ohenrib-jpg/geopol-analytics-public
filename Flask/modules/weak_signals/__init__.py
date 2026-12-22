"""
Flask/modules/weak_signals
Signaux faibles : écarts chiffrés d'une mesure à sa propre référence, datés, rattachés à un sujet, avec leurs limites.
Ce n'est ni une prévision ni un score de risque. Voir les parties 22 à 24 de Flask/modules/cartographie/AUDIT_CARTE_2026-10.md.
"""

import logging

from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_weak_signals(ctx: AppContext) -> AppContext:
    """Enregistre le blueprint `/signals` (API en lecture). Les tables sont créées au premier accès."""
    try:
        from Flask.modules.weak_signals.routes import create_signals_blueprint
        ctx.app.register_blueprint(create_signals_blueprint())
        logger.info("[OK] Module Signaux faibles : API /signals/api/{status,signals,metrics,series}")
    except Exception as exc:
        logger.error("[ERROR] Échec init Signaux faibles : %s", exc, exc_info=True)
    return ctx
