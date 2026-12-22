"""
Module Diagnostics
Health checks et monitoring de l'application GEOPOL
Regroupe les fonctionnalités de monitoring dispersées dans le codebase
"""

import logging
from typing import Optional, Dict, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_diagnostics(ctx: AppContext) -> AppContext:
    """
    Initialise le module Diagnostics (Health checks & Monitoring)

    Actions:
    1. Importer les services de monitoring dispersés (API, SDR, Satellite, etc.)
    2. Créer le blueprint de diagnostics
    3. Enregistrer les routes de santé unifiées
    4. Stocker les composants dans le contexte

    Args:
        ctx: AppContext avec les modules déjà initialisés

    Returns:
        AppContext avec le module diagnostics initialisé
    """
    logger.info("[MODULE] Initialisation module Diagnostics...")

    try:
        # Import des composants locaux
        from .routes import create_diagnostics_blueprint, create_dev_blueprint, create_root_health_blueprint
        from .system import init_system_routes

        # Récupérer les managers dispersés
        api_monitor = _get_api_monitor()
        sdr_service = _get_sdr_service(ctx)
        satellite_module = ctx.satellite_module if hasattr(ctx, 'satellite_module') else None
        geo_analyzers = _get_geo_analyzers(ctx)

        # Créer le blueprint de diagnostics
        diagnostics_bp = create_diagnostics_blueprint(
            api_monitor=api_monitor,
            sdr_service=sdr_service,
            satellite_module=satellite_module,
            geo_analyzers=geo_analyzers,
            ctx=ctx
        )

        # Créer le blueprint dev (routes pour capture d'erreurs frontend)
        dev_bp = create_dev_blueprint()

        # Enregistrer les blueprints
        if diagnostics_bp:
            ctx.app.register_blueprint(diagnostics_bp)
            logger.info("[OK] Module Diagnostics enregistré avec succès")
        else:
            logger.warning("[WARN] Diagnostics blueprint non créé")

        if dev_bp:
            ctx.app.register_blueprint(dev_bp)
            logger.info("[OK] Blueprint Dev API enregistré (/dev/api)")
        else:
            logger.warning("[WARN] Dev blueprint non créé")

        # Blueprint /health racine
        root_health_bp = create_root_health_blueprint(ctx=ctx)
        if root_health_bp:
            ctx.app.register_blueprint(root_health_bp)
            logger.info("[OK] Route /health enregistrée")

        # Initialiser les routes système sécurisées (shutdown, stats)
        try:
            ctx = init_system_routes(ctx)
            logger.info("[OK] Routes système sécurisées initialisées")
        except Exception as e:
            logger.error(f"[ERROR] Erreur init routes système: {e}")

        # Stocker les composants dans le contexte
        ctx.diagnostics_module = {
            'initialized': True,
            'blueprint': diagnostics_bp is not None,
            'dev_blueprint': dev_bp is not None,
            'system_routes': hasattr(ctx, 'system_module'),
            'api_monitor': api_monitor is not None,
            'sdr_service': sdr_service is not None,
            'satellite_module': satellite_module is not None,
            'geo_analyzers': bool(geo_analyzers)
        }

        logger.info("[OK] Module Diagnostics initialisé")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module Diagnostics: {e}", exc_info=True)
        ctx.diagnostics_module = {'initialized': False, 'error': str(e)}
        return ctx


def _get_api_monitor() -> Optional[Any]:
    """Récupère le moniteur d'API (APIMonitor)"""
    try:
        # Utiliser le même APIMonitor que celui utilisé par les routes de monitoring
        from Flask.modules.api_monitoring.api_monitor import get_monitor
        return get_monitor()
    except ImportError:
        logger.warning("[WARN] APIMonitor non disponible")
        return None


def _get_sdr_service(ctx: AppContext) -> Optional[Any]:
    """Récupère le service SDR depuis le contexte"""
    try:
        # Vérifier si sdr_service existe dans le contexte (set par init_sdr)
        if hasattr(ctx, 'sdr_service'):
            return ctx.sdr_service
        # Vérifier dans app.config (alternative)
        if ctx.app and 'sdr_service' in ctx.app.config:
            return ctx.app.config['sdr_service']
    except Exception as e:
        logger.warning(f"[WARN] Impossible de récupérer sdr_service: {e}")
    return None


def _get_geo_analyzers(ctx: AppContext) -> Dict[str, Any]:
    """Récupère les analyseurs géopolitiques depuis le contexte"""
    analyzers = {}
    try:
        # Ces analyseurs sont stockés dans app.config par init_analyzers
        if ctx.app:
            geo_narrative = ctx.app.config.get('geo_narrative_analyzer')
            entity_extractor = ctx.app.config.get('entity_extractor')
            sentiment = ctx.app.config.get('sentiment_analyzer')
            theme = ctx.app.config.get('theme_analyzer')

            if geo_narrative:
                analyzers['geo_narrative'] = geo_narrative
            if entity_extractor:
                analyzers['entity_extractor'] = entity_extractor
            if sentiment:
                analyzers['sentiment'] = sentiment
            if theme:
                analyzers['theme'] = theme
    except Exception as e:
        logger.warning(f"[WARN] Impossible de récupérer les analyseurs: {e}")
    return analyzers


def get_diagnostics_status(ctx: AppContext) -> dict:
    """
    Retourne le statut complet de diagnostic

    Args:
        ctx: AppContext avec diagnostics initialisé

    Returns:
        dict: Statut de tous les composants monitorés
    """
    status = {
        'modules': {},
        'services': {},
        'health_overall': 'unknown'
    }

    # Vérifier chaque module
    for attr in dir(ctx):
        if attr.endswith('_module') or attr.endswith('_service'):
            try:
                value = getattr(ctx, attr)
                if isinstance(value, dict):
                    status['modules'][attr] = value.get('initialized', False)
                else:
                    status['services'][attr] = value is not None
            except:
                pass

    # Déterminer santé globale
    initialized_count = sum(1 for v in status['modules'].values() if v)
    total_modules = len(status['modules'])

    if total_modules == 0:
        status['health_overall'] = 'unknown'
    elif initialized_count == total_modules:
        status['health_overall'] = 'healthy'
    elif initialized_count > total_modules // 2:
        status['health_overall'] = 'degraded'
    else:
        status['health_overall'] = 'critical'

    return status
