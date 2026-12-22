"""
Module geopol_data - Analyse des données géopolitiques
"""

import os
import sys
from pathlib import Path
import logging

# Ajouter le chemin du projet au PYTHONPATH
project_root = Path(__file__).parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

__version__ = "1.0.0"
__author__ = "GEO Project"

logger = logging.getLogger(__name__)

# Import des composants principaux
# Note: Seuls les modules effectivement utilisés sont importés
from .sdr_analyzer import SDRAnalyzer
# Les modules suivants sont optionnels et ne sont pas importés par défaut
# pour éviter les erreurs s'ils ne sont pas présents dans le codebase

__all__ = [
    'SDRAnalyzer',
    'init_sdr_dashboard_module'
]


# ============================================================================
# INITIALISATION DU MODULE METEO (pour compatibilité app_factory.py)
# ============================================================================

def init_meteo_module(app):
    """
    Initialise le module Open-Meteo pour l'application Flask

    Args:
        app: Instance de l'application Flask

    Returns:
        Dictionnaire avec l'intégration météo, ou None en cas d'erreur
    """
    logger.info("🌦 Initialisation du module Open-Meteo...")

    try:
        from .meteo_integration import OpenMeteoIntegration
        from .open_meteo_routes import init_meteo_routes

        # Créer l'instance d'intégration météo
        meteo_integration = OpenMeteoIntegration()

        # Initialiser les routes API
        init_meteo_routes(app, meteo_integration)

        logger.info("[OK] Module Open-Meteo initialisé")

        return {
            'integration': meteo_integration,
            'status': 'initialized'
        }

    except Exception as e:
        logger.error(f"[ERROR] Échec initialisation module météo: {e}")
        return None


# ============================================================================
# FONCTIONS UTILITAIRES
# ============================================================================

def get_db_path():
    """
    Retourne le chemin de la base de données SQLite
    """
    db_dir = project_root / 'sqlite'
    db_dir.mkdir(exist_ok=True)
    return db_dir / 'geopol.db'


# ============================================================================
# MODULE SDR DASHBOARD
# ============================================================================

def init_sdr_dashboard_module(app, db_manager, sdr_analyzer=None):
    """
    Initialise le module SDR Dashboard avec toutes ses routes.

    Args:
        app: Instance de l'application Flask
        db_manager: Gestionnaire de base de données
        sdr_analyzer: Instance de SDRAnalyzer (optionnel)

    Returns:
        True si l'initialisation a réussi, False sinon
    """
    logger.info("[SDR] Initialisation du module SDR Dashboard...")

    try:
        from .sdr_dashboard_routes import (
            create_sdr_dashboard_blueprint,
            create_sdr_dashboard_page_blueprint
        )

        # Créer le blueprint API
        sdr_dashboard_bp = create_sdr_dashboard_blueprint(
            db_manager=db_manager,
            sdr_analyzer=sdr_analyzer
        )

        # Enregistrer le blueprint API
        app.register_blueprint(sdr_dashboard_bp)
        logger.info("[OK] Blueprint SDR Dashboard API enregistré")

        # Créer le blueprint page HTML
        sdr_dashboard_page_bp = create_sdr_dashboard_page_blueprint()

        # Enregistrer le blueprint page
        app.register_blueprint(sdr_dashboard_page_bp)
        logger.info("[OK] Blueprint SDR Dashboard Page enregistré")

        logger.info("[SUCCESS] Module SDR Dashboard initialisé avec succès")

        return True

    except Exception as e:
        logger.error(f"[ERROR] Erreur initialisation SDR Dashboard: {e}")
        import traceback
        traceback.print_exc()
        return False
