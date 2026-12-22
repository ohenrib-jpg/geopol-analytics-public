"""
Module API Monitoring
Surveillance des appels API et monitoring des performances
"""

import logging
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_api_monitoring(ctx: AppContext) -> AppContext:
    """
    Initialise le module API Monitoring

    Actions:
    1. Créer l'instance d'APIMonitor (singleton)
    2. Enregistrer les routes de monitoring
    3. Stocker dans le contexte

    Args:
        ctx: AppContext avec configuration

    Returns:
        AppContext avec api_monitor initialisé
    """
    logger.info("[MODULE] Initialisation module API Monitoring...")

    try:
        # Import des composants locaux
        from .routes import create_api_monitoring_blueprint
        from .api_monitor import APIMonitor, get_monitor

        # Créer ou récupérer le singleton
        api_monitor = get_monitor()

        # Créer le blueprint de monitoring
        api_monitoring_bp = create_api_monitoring_blueprint(api_monitor)

        # Enregistrer le blueprint
        if api_monitoring_bp:
            ctx.app.register_blueprint(api_monitoring_bp)
            logger.info("[OK] Module API Monitoring enregistré avec succès")
        else:
            logger.warning("[WARN] API Monitoring blueprint non créé")

        # Stocker les composants dans le contexte
        ctx.api_monitor = api_monitor
        ctx.app.config['api_monitor'] = api_monitor
        ctx.api_monitoring_module = {
            'initialized': True,
            'blueprint': api_monitoring_bp is not None,
            'monitor': api_monitor is not None
        }

        logger.info("[OK] Module API Monitoring initialisé")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module API Monitoring: {e}", exc_info=True)
        ctx.api_monitoring_module = {'initialized': False, 'error': str(e)}
        return ctx


def get_api_monitor_status(ctx: AppContext) -> dict:
    """
    Retourne le statut de l'API Monitor

    Args:
        ctx: AppContext avec api_monitor initialisé

    Returns:
        dict: Statut de l'API Monitor
    """
    if hasattr(ctx, 'api_monitor') and ctx.api_monitor:
        return {
            'initialized': True,
            'apis': list(ctx.api_monitor.stats.keys()),
            'total_apis': len(ctx.api_monitor.stats)
        }
    return {'initialized': False}
