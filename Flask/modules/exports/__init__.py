"""
Module Exports - Export des données et sauvegardes
"""

import logging
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_exports(ctx: AppContext) -> AppContext:
    """
    Initialise le module Exports

    Actions:
    1. Import du DataExporter (déjà initialisé dans init/services.py)
    2. Import et enregistrement du blueprint d'export
    3. Configuration des chemins d'export
    4. Stockage dans le contexte

    Args:
        ctx: AppContext avec db_manager et config déjà initialisés

    Returns:
        AppContext avec le module Exports initialisé

    Notes:
        - DataExporter est déjà disponible dans ctx.data_exporter
        - Le blueprint export_routes crée les endpoints API
        - Les exports sont sauvegardés dans le dossier 'exports/'
    """
    logger.info("[MODULE] Initialisation du module Exports...")

    try:
        # Import du DataExporter (déjà disponible dans init/services.py)
        try:
            data_exporter = ctx.data_exporter
            logger.info("  ✓ DataExporter récupéré depuis le contexte")
        except AttributeError:
            # Fallback: créer une nouvelle instance si non disponible
            from data_exporter import DataExporter
            data_exporter = DataExporter(db_path=ctx.config.get('database_path'))
            ctx.data_exporter = data_exporter
            logger.info("  ✓ DataExporter créé depuis la classe")

        # Import et enregistrement du blueprint d'export
        try:
            from export_routes import export_bp
            ctx.app.register_blueprint(export_bp)
            logger.info("  ✓ Blueprint Export enregistré")
        except ImportError:
            logger.warning("  [SKIP] Blueprint export_routes non disponible")

        # Configuration des chemins d'export
        ctx.app.config['EXPORTS_DIR'] = 'exports'
        ctx.app.config['EXPORTS_ENABLED'] = True
        # IMPORTANT: Stocker l'instance DataExporter dans app.config pour export_routes.py
        ctx.app.config['data_exporter'] = data_exporter

        # Stockage dans le contexte
        ctx.exports_module = {
            'initialized': True,
            'data_exporter': data_exporter,
            'endpoints': {
                'daily': '/api/export/daily',
                'weekly': '/api/export/weekly',
                'backup': '/api/export/backup'
            }
        }

        logger.info("[OK] Module Exports initialisé avec succès")
        logger.info("     • API Export Quotidien: /api/export/daily")
        logger.info("     • API Export Hebdomadaire: /api/export/weekly")
        logger.info("     • API Sauvegarde: /api/export/backup")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module Exports: {e}", exc_info=True)

        # Marquer le module comme non initialisé
        ctx.exports_module = {
            'initialized': False,
            'error': str(e)
        }

        return ctx
