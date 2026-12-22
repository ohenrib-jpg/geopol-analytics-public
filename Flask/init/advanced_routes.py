"""
Flask/init/advanced_routes.py
Initialisation des routes IA avancées

Ce module enregistre les routes IA avancées qui n'étaient pas enregistrées
"""

import logging
from typing import Optional
from Flask.context import AppContext
from Flask.modules.ia.routes import create_ia_routes_blueprint

logger = logging.getLogger(__name__)

def register_advanced_routes(ctx: AppContext) -> AppContext:
    """
    Enregistre les routes IA avancées qui n'étaient pas enregistrées

    Args:
        ctx: AppContext avec les services IA initialisés

    Returns:
        AppContext mis à jour avec les routes IA enregistrées
    """
    logger.info("[ADVANCED_ROUTES] Enregistrement des routes IA avancées...")

    # Vérifier que les services nécessaires sont disponibles
    if not hasattr(ctx, 'report_generator') or not ctx.report_generator:
        logger.warning("  [SKIP] Report Generator non disponible")
        return ctx

    # Créer et enregistrer le blueprint IA
    try:
        ia_routes_bp = create_ia_routes_blueprint(ctx)
        ctx.app.register_blueprint(ia_routes_bp, name="ia_routes_advanced")
        logger.info("[OK] Routes IA avancées enregistrées")
    except Exception as e:
        logger.error(f"  [ERROR] Erreur enregistrement routes IA: {e}", exc_info=True)

    return ctx