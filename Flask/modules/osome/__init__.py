"""
Module OSoME - Initialisation
Analyse de propagation et cartographie de réseaux sociaux
"""

import logging
from typing import List, Dict, Any
from flask import Flask
from ...context import AppContext

# Utiliser le logger de Flask ou créer un logger local
logger = logging.getLogger(__name__)


def init_osome(ctx: AppContext) -> AppContext:
    """
    Initialise le module OSoME

    Args:
        ctx: AppContext contenant l'application et les dépendances

    Returns:
        AppContext mis à jour avec le module OSoME initialisé
    """
    try:
        registered = []

        # 1. Blueprint /api/osome/* (réseau, influenceurs, propagation…)
        from .routes import create_osome_blueprint
        osome_bp = create_osome_blueprint(ctx)
        if osome_bp:
            ctx.app.register_blueprint(osome_bp)
            registered.append(osome_bp.name)
            logger.info("[OSOME] Blueprint osome_bp enregistré (/api/osome/*)")

        # 2. Blueprint /api/social/* (posts sociaux bruts)
        from .routes_social import create_social_blueprint
        social_bp = create_social_blueprint(ctx)
        if social_bp:
            ctx.app.register_blueprint(social_bp)
            registered.append(social_bp.name)
            logger.info("[OSOME] Blueprint social_bp enregistré (/api/social/*)")

        ctx.osome_module = {
            'blueprints': registered,
            'initialized': True,
        }
        logger.info(f"[OSOME] Module OSoME initialisé — {len(registered)} blueprint(s)")

    except Exception as e:
        logger.error(f"[OSOME] Erreur d'initialisation: {e}")
        ctx.osome_module = {
            'initialized': False,
            'error': str(e)
        }

    return ctx