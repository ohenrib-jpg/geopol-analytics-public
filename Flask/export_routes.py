# Flask/export_routes.py
from flask import Blueprint, jsonify, current_app
import logging

logger = logging.getLogger(__name__)

export_bp = Blueprint('export', __name__)


def get_data_exporter():
    """
    Récupère l'instance DataExporter depuis le contexte Flask

    Returns:
        DataExporter: Instance configurée ou None si non disponible
    """
    try:
        # Récupérer depuis app.config (stocké par init_exports)
        exporter = current_app.config.get('data_exporter')
        if exporter:
            return exporter

        # Fallback: chercher dans les extensions
        if hasattr(current_app, 'extensions') and 'data_exporter' in current_app.extensions:
            return current_app.extensions['data_exporter']

        logger.warning("[WARN] DataExporter non trouvé dans le contexte Flask")
        return None

    except Exception as e:
        logger.error(f"[ERROR] Erreur récupération DataExporter: {e}")
        return None


@export_bp.route('/api/export/daily', methods=['POST'])
def export_daily():
    """Export manuel des données quotidiennes"""
    try:
        exporter = get_data_exporter()
        if not exporter:
            return jsonify({
                "error": "DataExporter non initialisé",
                "detail": "Le service d'export n'est pas disponible"
            }), 503

        result = exporter.export_daily_analytics()

        if result:
            return jsonify({"success": True, "file": result})
        else:
            return jsonify({"error": "Erreur lors de l'export"}), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur export quotidien: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@export_bp.route('/api/export/weekly', methods=['POST'])
def export_weekly():
    """Export manuel du résumé hebdomadaire"""
    try:
        exporter = get_data_exporter()
        if not exporter:
            return jsonify({
                "error": "DataExporter non initialisé",
                "detail": "Le service d'export n'est pas disponible"
            }), 503

        result = exporter.create_weekly_summary()

        if result:
            return jsonify({"success": True, "file": result})
        else:
            return jsonify({"error": "Erreur lors de l'export"}), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur export hebdomadaire: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@export_bp.route('/api/export/backup', methods=['POST'])
def create_backup():
    """Création manuelle d'une sauvegarde"""
    try:
        exporter = get_data_exporter()
        if not exporter:
            return jsonify({
                "error": "DataExporter non initialisé",
                "detail": "Le service d'export n'est pas disponible"
            }), 503

        result = exporter.create_backup()

        if result:
            return jsonify({"success": True, "file": result})
        else:
            return jsonify({"error": "Erreur lors de la sauvegarde"}), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur création backup: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500