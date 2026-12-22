"""
Module IA Configuration - Configuration avancée des providers IA
"""

import logging
import traceback
from typing import Optional, Any
from Flask.context import AppContext
from Flask.services.ia_config_manager import get_ia_config_manager
from Flask.config_ia import IA_PROVIDERS

logger = logging.getLogger(__name__)


def init_ia_config(ctx: AppContext) -> AppContext:
    """
    Initialise le module IA Configuration

    Actions:
    1. Initialisation du gestionnaire de configuration IA
    2. Initialisation des routes de configuration
    3. Initialisation des services de performance et analytics
    4. Initialisation du système de notification
    5. Initialisation des services de cache et sécurité

    Args:
        ctx: AppContext avec db_manager et config déjà initialisés

    Returns:
        AppContext avec les composants IA Configuration initialisés
    """
    logger.info("[IA_CONFIG] Initialisation du module IA Configuration...")

    try:
        # ============================================================
        # 1. GESTIONNAIRE DE CONFIGURATION IA
        # ============================================================
        logger.info("[IA_CONFIG-1] Initialisation du gestionnaire de configuration...")

        ia_config_manager = get_ia_config_manager(ctx.db_manager)
        ctx.ia_config_manager = ia_config_manager
        ctx.app.config['IA_CONFIG_MANAGER'] = ia_config_manager

        logger.info("  ✓ IA Config Manager initialisé")

        # ============================================================
        # 2. ROUTES DE CONFIGURATION
        # ============================================================
        logger.info("[IA_CONFIG-2] Initialisation des routes de configuration...")

        try:
            from .routes import create_ia_config_routes_blueprint
            ia_config_bp = create_ia_config_routes_blueprint(ctx)
            ctx.app.register_blueprint(ia_config_bp)
            if not hasattr(ctx, 'ia_config_module') or ctx.ia_config_module is None:
                ctx.ia_config_module = {}
            ctx.ia_config_module['config_blueprint'] = ia_config_bp
            logger.info("  ✓ Routes de configuration")
        except Exception as e:
            logger.warning(f"  [SKIP] Routes de configuration: {e}")

        # ============================================================
        # 3. SERVICES DE PERFORMANCE ET ANALYTICS
        # ============================================================
        logger.info("[IA_CONFIG-3] Initialisation des services de performance...")

        try:
            from .services import PerformanceService, AnalyticsService
            performance_service = PerformanceService(ctx.ia_config_manager, ctx.db_manager)
            analytics_service = AnalyticsService(ctx.ia_config_manager, ctx.db_manager)
            ctx.app.config['IA_PERFORMANCE_SERVICE'] = performance_service
            ctx.app.config['IA_ANALYTICS_SERVICE'] = analytics_service
            ctx.ia_config_module['performance_service'] = performance_service
            ctx.ia_config_module['analytics_service'] = analytics_service
            logger.info("  ✓ Services de performance et analytics")
        except Exception as e:
            logger.warning(f"  [SKIP] Services de performance: {e}")

        # ============================================================
        # 4. SYSTEME DE NOTIFICATION
        # ============================================================
        logger.info("[IA_CONFIG-4] Initialisation du système de notification...")

        try:
            from .services import NotificationService
            notification_service = NotificationService(ctx.ia_config_manager, ctx.db_manager)
            ctx.app.config['IA_NOTIFICATION_SERVICE'] = notification_service
            ctx.ia_config_module['notification_service'] = notification_service
            logger.info("  ✓ Système de notification")
        except Exception as e:
            logger.warning(f"  [SKIP] Système de notification: {e}")

        # ============================================================
        # 5. SERVICES DE CACHE ET SECURITE
        # ============================================================
        logger.info("[IA_CONFIG-5] Initialisation des services de cache et sécurité...")

        try:
            from .services import CacheService, SecurityService
            cache_service = CacheService(ctx.ia_config_manager)
            security_service = SecurityService(ctx.ia_config_manager, ctx.db_manager)
            ctx.app.config['IA_CACHE_SERVICE'] = cache_service
            ctx.app.config['IA_SECURITY_SERVICE'] = security_service
            ctx.ia_config_module['cache_service'] = cache_service
            ctx.ia_config_module['security_service'] = security_service
            logger.info("  ✓ Services de cache et sécurité")
        except Exception as e:
            logger.warning(f"  [SKIP] Services de cache/sécurité: {e}")

        # ============================================================
        # 6. STOCKAGE DANS LE CONTEXTE
        # ============================================================
        logger.info("[IA_CONFIG-6] Stockage des composants dans le contexte...")

        # Mise à jour du statut du module (sans écraser les valeurs existantes)
        existing = getattr(ctx, 'ia_config_module', {}) or {}
        existing['initialized'] = True
        existing['services'] = {
            'config_manager': True,
            'config_routes': 'config_blueprint' in existing,
            'performance_service': 'performance_service' in existing,
            'analytics_service': 'analytics_service' in existing,
            'notification_service': 'notification_service' in existing,
            'cache_service': 'cache_service' in existing,
            'security_service': 'security_service' in existing
        }
        ctx.ia_config_module = existing

        logger.info("[OK] Module IA Configuration initialisé")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module IA Configuration: {e}", exc_info=True)

        # Marquer le module comme non initialisé
        ctx.ia_config_module = {
            'initialized': False,
            'error': str(e),
            'traceback': traceback.format_exc()
        }

        return ctx