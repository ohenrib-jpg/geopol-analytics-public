"""
Intégration du module SDR avec AppContext

Ce module fournit les fonctions d'initialisation et d'intégration
du module SDR avec le contexte de l'application GEOPOL
"""

import logging
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_sdr(ctx: AppContext) -> bool:
    """
    Initialise le module SDR et l'intègre avec AppContext

    Args:
        ctx: Contexte de l'application (AppContext)

    Returns:
        True si l'initialisation a réussi, False sinon
    """
    try:
        logger.info("[SDR INTEGRATION] Initialisation du module SDR avec AppContext...")

        # Appliquer la migration SDR/FFT avant toute chose
        try:
            from .migrations.apply_sdr_migration import apply_sdr_migration
            logger.info("[SDR MIGRATION] Application de la migration SDR/FFT...")
            apply_sdr_migration()
        except Exception as e:
            logger.warning(f"[SDR MIGRATION] Erreur lors de la migration (peut être déjà appliquée): {e}")

        # Importer le nouveau module SDR modulaire
        from . import create_sdr_module, SDRModuleConfig

        # Créer la configuration SDR
        sdr_config = SDRModuleConfig()

        # Créer le module SDR avec le contexte
        sdr_module = create_sdr_module(ctx, sdr_config)

        if not sdr_module:
            logger.error("[SDR INTEGRATION] Échec de la création du module SDR")
            return False

        # Enregistrer le module dans le contexte
        ctx.sdr_module = sdr_module

        # Enregistrer les blueprints avec l'application Flask
        if not sdr_module.register_with_app(ctx.app):
            logger.error("[SDR INTEGRATION] Échec de l'enregistrement des blueprints")
            return False

        # Démarrer le monitoring — UNIQUEMENT si Celery est inactif (dev local sans USE_CELERY)
        # En production (USE_CELERY=1), la tâche fft_spectrum_scan prend en charge le scan FFT.
        import sys as _sys, os as _os
        _is_celery_worker = 'celery' in ' '.join(_sys.argv).lower()
        _celery_configured = _os.environ.get('USE_CELERY', '').strip() in ('1', 'true', 'yes')
        if not _is_celery_worker and not _celery_configured:
            if not sdr_module.start_monitoring():
                logger.warning("[SDR INTEGRATION] Monitoring non démarré (peut être normal)")
        else:
            logger.info("[SDR INTEGRATION] Celery actif (USE_CELERY=%s) — thread FFT désactivé, scan via Celery Beat",
                        _os.environ.get('USE_CELERY', '0'))

        # Initialiser les composants SDR dans le contexte
        ctx.sdr_analyzer = sdr_module.spectrum_analyzer
        ctx.sdr_monitoring_service = sdr_module.fft_service

        logger.info("[SDR INTEGRATION] Module SDR intégré avec succès dans AppContext")
        logger.info(f"[SDR INTEGRATION] Statut: {sdr_module.get_health_status()}")

        return True

    except Exception as e:
        logger.error(f"[SDR INTEGRATION] Erreur d'initialisation: {e}")
        import traceback
        traceback.print_exc()
        return False


def get_sdr_health_status(ctx: AppContext) -> Optional[dict]:
    """
    Retourne l'état de santé du module SDR

    Args:
        ctx: Contexte de l'application

    Returns:
        Dictionnaire avec le statut de santé ou None
    """
    try:
        if not ctx.has_component('sdr_module'):
            return {'status': 'not_initialized'}

        sdr_module = ctx.sdr_module
        return sdr_module.get_health_status()

    except Exception as e:
        logger.error(f"[SDR HEALTH] Erreur récupération statut: {e}")
        return {'status': 'error', 'error': str(e)}


def start_sdr_monitoring(ctx: AppContext) -> bool:
    """
    Démarre le monitoring SDR

    Args:
        ctx: Contexte de l'application

    Returns:
        True si succès, False sinon
    """
    try:
        if not ctx.has_component('sdr_module'):
            logger.warning("[SDR MONITORING] Module SDR non initialisé")
            return False

        sdr_module = ctx.sdr_module
        return sdr_module.start_monitoring()

    except Exception as e:
        logger.error(f"[SDR MONITORING] Erreur démarrage: {e}")
        return False


def stop_sdr_monitoring(ctx: AppContext) -> bool:
    """
    Arrête le monitoring SDR

    Args:
        ctx: Contexte de l'application

    Returns:
        True si succès, False sinon
    """
    try:
        if not ctx.has_component('sdr_module'):
            logger.warning("[SDR MONITORING] Module SDR non initialisé")
            return False

        sdr_module = ctx.sdr_module
        return sdr_module.stop_monitoring()

    except Exception as e:
        logger.error(f"[SDR MONITORING] Erreur arrêt: {e}")
        return False


def get_realtime_spectrum(ctx: AppContext, frequency_hz: float, duration: float = 2.0) -> Optional[dict]:
    """
    Récupère un spectre temps réel

    Args:
        ctx: Contexte de l'application
        frequency_hz: Fréquence à analyser
        duration: Durée de l'analyse

    Returns:
        Données du spectre ou None si erreur
    """
    try:
        if not ctx.has_component('sdr_module'):
            logger.warning("[SDR REALTIME] Module SDR non initialisé")
            return None

        sdr_module = ctx.sdr_module
        result = sdr_module.spectrum_analyzer.analyze_frequency_real(frequency_hz, duration)

        return result

    except Exception as e:
        logger.error(f"[SDR REALTIME] Erreur récupération spectre: {e}")
        return None


def get_servers_list(ctx: AppContext) -> list:
    """
    Récupère la liste des serveurs SDR disponibles

    Args:
        ctx: Contexte de l'application

    Returns:
        Liste des serveurs
    """
    try:
        if not ctx.has_component('sdr_module'):
            logger.warning("[SDR SERVERS] Module SDR non initialisé")
            return []

        sdr_module = ctx.sdr_module
        return sdr_module.fft_service.get_configured_servers()

    except Exception as e:
        logger.error(f"[SDR SERVERS] Erreur récupération serveurs: {e}")
        return []


# ============================================================================
# Fonctions de compatibilité pour app_factory.py
# ============================================================================

def init_sdr_for_app_factory(app, db_manager: Any) -> bool:
    """
    Initialise le module SDR pour app_factory.py (compatibilité)

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données

    Returns:
        True si succès, False sinon
    """
    try:
        logger.info("[SDR] Initialisation du module SDR pour app_factory.py...")

        # Créer un contexte minimal pour la compatibilité
        class MinimalAppContext:
            def __init__(self, app, db_manager):
                self.app = app
                self.db_manager = db_manager
                self.config = getattr(app, 'config', {})

        minimal_context = MinimalAppContext(app, db_manager)

        # Utiliser la fonction d'initialisation principale
        from . import create_sdr_module

        sdr_module = create_sdr_module(minimal_context)

        if not sdr_module:
            return False

        # Enregistrer les blueprints
        if not sdr_module.register_with_app(app):
            return False

        # Démarrer le monitoring — UNIQUEMENT si Celery est inactif (dev local sans USE_CELERY)
        import sys as _sys, os as _os
        _is_celery_worker = 'celery' in ' '.join(_sys.argv).lower()
        _celery_configured = _os.environ.get('USE_CELERY', '').strip() in ('1', 'true', 'yes')
        if not _is_celery_worker and not _celery_configured:
            sdr_module.start_monitoring()
        else:
            logger.info("[SDR] Celery actif — thread FFT désactivé")

        logger.info("[SDR] Module SDR intégré avec succès via app_factory.py")
        return True

    except Exception as e:
        logger.error(f"[SDR] Erreur d'initialisation via app_factory.py: {e}")
        import traceback
        traceback.print_exc()
        return False


def init_sdr_global_module(app, db_manager: Any) -> bool:
    """
    Initialise le module SDR Global pour app_factory.py (ancienne signature)

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données

    Returns:
        True si succès, False sinon
    """
    return init_sdr_for_app_factory(app, db_manager)


def init_sdr_network_module(app, db_manager: Any) -> bool:
    """
    Initialise le module SDR Network pour app_factory.py

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données

    Returns:
        True si succès, False sinon
    """
    return init_sdr_for_app_factory(app, db_manager)


def init_sdr_api_module(app, db_manager: Any) -> bool:
    """
    Initialise le module SDR API pour app_factory.py

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données

    Returns:
        True si succès, False sinon
    """
    return init_sdr_for_app_factory(app, db_manager)


def init_sdr_dashboard_module(app, db_manager: Any, sdr_analyzer: Optional[Any] = None) -> bool:
    """
    Initialise le module SDR Dashboard pour app_factory.py

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données
        sdr_analyzer: Analyseur SDR (optionnel)

    Returns:
        True si succès, False sinon
    """
    return init_sdr_for_app_factory(app, db_manager)