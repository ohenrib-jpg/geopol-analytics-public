"""
Module SDR (Software Defined Radio) - Structure modulaire

Ce module fournit une architecture modulaire pour la gestion des fonctionnalités SDR :
- Monitoring des stations WebSDR mondiales
- Analyse spectrale et FFT
- Dashboard temps réel
- Intégration avec les systèmes de cartographie

Architecture basée sur le pattern des autres modules GEOPOL
"""

import os
import sys
import logging
from pathlib import Path
from typing import Optional, Any, Dict
from dataclasses import dataclass

# Configuration du logging
logger = logging.getLogger(__name__)

# Ajouter le chemin du projet au PYTHONPATH
project_root = Path(__file__).parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

__version__ = "1.0.0"
__author__ = "GEO Project"


@dataclass
class SDRModuleConfig:
    """Configuration spécifique au module SDR"""

    # Chemins des fichiers de configuration
    websdr_servers_file: str = "data/websdr_servers.json"
    fft_config_file: str = "data/fft_frequencies.json"

    # Paramètres de monitoring
    monitoring_interval: int = 300  # 5 minutes
    max_concurrent_scans: int = 10

    # Seuil de disponibilité
    availability_threshold: float = 0.7

    # Paramètres FFT
    fft_window_size: int = 1024
    fft_overlap: float = 0.5

    def __post_init__(self):
        """Initialisation post-construction"""
        # Créer les dossiers nécessaires
        data_dir = project_root / "data"
        data_dir.mkdir(exist_ok=True)


class SDRModule:
    """Classe principale du module SDR"""

    def __init__(self, app_context: Any = None, config: Optional[SDRModuleConfig] = None):
        """
        Initialise le module SDR

        Args:
            app_context: Contexte de l'application (AppContext)
            config: Configuration spécifique SDR (optionnel)
        """
        self.app_context = app_context
        self.config = config or SDRModuleConfig()
        self.initialized = False

        # Composants du module
        self.websdr_checker = None
        self.spectrum_analyzer = None
        self.dashboard_manager = None
        self.fft_service = None
        self.sdr_api_blueprint = None
        self.sdr_dashboard_blueprint = None

        logger.info("[SDR] Initialisation du module SDR...")

    def initialize(self):
        """Initialise tous les composants du module SDR"""
        try:
            # Importer et initialiser les composants
            from .services.websdr_checker import WebSDRChecker
            from .services.spectrum_analyzer import SimpleSpectrumAnalyzer
            from .services.dashboard_manager import DashboardManager
            from .services.fft_activity_service import FFTActivityService

            # Initialiser les services
            self.websdr_checker = WebSDRChecker(self.app_context.db_manager if self.app_context else None)
            self.spectrum_analyzer = SimpleSpectrumAnalyzer(self.app_context.db_manager if self.app_context else None)
            self.dashboard_manager = DashboardManager(
                self.app_context.db_manager if self.app_context else None,
                self.spectrum_analyzer
            )
            self.fft_service = FFTActivityService(
                self.app_context.db_manager if self.app_context else None
            )

            # Initialiser les blueprints
            from .routes_sdr_api import create_sdr_api_blueprint
            from .routes_sdr_dashboard import create_sdr_dashboard_blueprint

            self.sdr_api_blueprint = create_sdr_api_blueprint(
                db_manager=self.app_context.db_manager if self.app_context else None,
                sdr_analyzer=self.spectrum_analyzer,
                sdr_service=self.fft_service
            )

            self.sdr_dashboard_blueprint = create_sdr_dashboard_blueprint(
                db_manager=self.app_context.db_manager if self.app_context else None,
                dashboard_manager=self.dashboard_manager,
                sdr_analyzer=self.spectrum_analyzer
            )

            self.initialized = True
            logger.info("[SDR] Module SDR initialisé avec succès")

            return True

        except Exception as e:
            logger.error(f"[SDR] Erreur d'initialisation du module SDR: {e}")
            import traceback
            traceback.print_exc()
            return False

    def register_with_app(self, app):
        """Enregistre les blueprints avec l'application Flask"""
        if not self.initialized:
            logger.warning("[SDR] Module SDR non initialisé. Appel à initialize() requis.")
            return False

        try:
            # Enregistrer les blueprints API
            app.register_blueprint(self.sdr_api_blueprint)
            app.register_blueprint(self.sdr_dashboard_blueprint)

            # Enregistrer le blueprint temps réel avec la route WebSocket
            # Vérifier s'il n'est pas déjà enregistré
            from .routes_sdr_realtime import sdr_realtime_bp
            if 'sdr_realtime' not in app.blueprints:
                app.register_blueprint(sdr_realtime_bp)
                logger.info("[SDR] Blueprint sdr_realtime_bp enregistré")
            else:
                logger.info("[SDR] Blueprint sdr_realtime_bp déjà enregistré, skip")

            # Enregistrer les pages HTML (/sdr/dashboard, /sdr/global, /sdr/global/stats)
            from .routes_sdr_dashboard import create_sdr_dashboard_page_blueprint
            sdr_pages_bp = create_sdr_dashboard_page_blueprint()
            if 'sdr_dashboard_pages' not in app.blueprints:
                app.register_blueprint(sdr_pages_bp)
                logger.info("[SDR] Pages HTML SDR enregistrées (/sdr/dashboard, /sdr/global)")
            else:
                logger.info("[SDR] Pages HTML SDR déjà enregistrées, skip")

            # Enregistrer le blueprint de compatibilité (/api/sdr-global/*)
            from .routes_sdr_compat import create_sdr_compat_blueprint, create_sdr_network_blueprint
            db_mgr = self.app_context.db_manager if self.app_context else None
            sdr_compat_bp = create_sdr_compat_blueprint(
                db_manager=db_mgr,
                sdr_service=self.fft_service
            )
            if 'sdr_global_compat' not in app.blueprints:
                app.register_blueprint(sdr_compat_bp)
                logger.info("[SDR] Blueprint compat /api/sdr-global/* enregistré")
            else:
                logger.info("[SDR] Blueprint compat déjà enregistré, skip")

            # Enregistrer le blueprint réseau SDR (/api/sdr-network/geojson)
            sdr_network_bp = create_sdr_network_blueprint()
            if 'sdr_network' not in app.blueprints:
                app.register_blueprint(sdr_network_bp)
                logger.info("[SDR] Blueprint /api/sdr-network/geojson enregistré")
            else:
                logger.info("[SDR] Blueprint sdr_network déjà enregistré, skip")

            logger.info("[SDR] Tous les blueprints SDR enregistrés avec l'application")
            return True

        except Exception as e:
            logger.error(f"[SDR] Erreur d'enregistrement des blueprints: {e}")
            return False

    def start_monitoring(self):
        """Démarre le monitoring continu des stations SDR"""
        if not self.initialized or not self.fft_service:
            logger.warning("[SDR] Service FFT non disponible")
            return False

        try:
            self.fft_service.start_monitoring()
            logger.info("[SDR] Monitoring SDR démarré")
            return True

        except Exception as e:
            logger.error(f"[SDR] Erreur de démarrage du monitoring: {e}")
            return False

    def get_health_status(self) -> Dict[str, Any]:
        """Retourne l'état de santé du module SDR"""
        if not self.initialized:
            return {
                'status': 'not_initialized',
                'components': {}
            }

        status = {
            'status': 'healthy',
            'components': {
                'websdr_checker': bool(self.websdr_checker),
                'spectrum_analyzer': bool(self.spectrum_analyzer),
                'dashboard_manager': bool(self.dashboard_manager),
                'fft_service': bool(self.fft_service),
                'api_blueprint': bool(self.sdr_api_blueprint),
                'dashboard_blueprint': bool(self.sdr_dashboard_blueprint)
            }
        }

        return status


def create_sdr_module(app_context: Any = None, config: Optional[SDRModuleConfig] = None) -> SDRModule:
    """
    Factory function pour créer une instance du module SDR

    Args:
        app_context: Contexte de l'application (AppContext)
        config: Configuration spécifique SDR (optionnel)

    Returns:
        Instance de SDRModule initialisée
    """
    sdr_module = SDRModule(app_context, config)

    # Initialiser immédiatement
    if not sdr_module.initialize():
        logger.error("[SDR] Échec de l'initialisation du module SDR")
        return None

    return sdr_module


# ============================================================================
# FONCTIONS D'INITIALISATION POUR COMPATIBILITÉ AVEC APP_FACTORY.PY
# ============================================================================

def init_sdr_module_for_app_factory(app, db_manager, sdr_analyzer=None):
    """
    Fonction d'initialisation compatible avec l'ancienne structure app_factory.py

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données
        sdr_analyzer: Analyseur SDR (optionnel)

    Returns:
        True si succès, False sinon
    """
    try:
        # Créer un contexte minimal pour la compatibilité
        class MinimalAppContext:
            def __init__(self, app, db_manager):
                self.app = app
                self.db_manager = db_manager

        minimal_context = MinimalAppContext(app, db_manager)

        # Créer le module SDR
        sdr_module = create_sdr_module(minimal_context)

        if not sdr_module:
            return False

        # Enregistrer les blueprints
        if not sdr_module.register_with_app(app):
            return False

        # Monitoring SDR désactivé en prod (FFT scan 74s trop gourmand)
        # sdr_module.start_monitoring()

        # Initialiser les routes temps réel
        from .routes_sdr_realtime import init_sdr_realtime_routes
        init_sdr_realtime_routes(app, db_manager)

        logger.info("[SDR] Module SDR intégré avec succès via app_factory.py")
        return True

    except Exception as e:
        logger.error(f"[SDR] Erreur d'initialisation via app_factory.py: {e}")
        import traceback
        traceback.print_exc()
        return False