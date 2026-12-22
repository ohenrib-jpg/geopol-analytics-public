# api_monitoring_routes.py - VERSION CORRIGÉE
from flask import Blueprint, jsonify
import logging
from .api_monitoring import get_monitor

logger = logging.getLogger(__name__)

# CORRECTION: URL préfixe simplifié
monitoring_bp = Blueprint('api_monitoring', __name__, url_prefix='/api/monitoring')

@monitoring_bp.route('/dashboard', methods=['GET'])
def get_dashboard():
    """Dashboard de monitoring - URL: /api/monitoring/dashboard"""
    try:
        monitor = get_monitor()
        dashboard_data = monitor.get_dashboard_data()
        return jsonify(dashboard_data), 200
    except Exception as e:
        logger.error(f"Erreur dashboard: {e}")
        return jsonify({'error': str(e)}), 500

@monitoring_bp.route('/health/<api_name>', methods=['GET'])
def get_api_health(api_name):
    """Santé d'une API spécifique"""
    try:
        monitor = get_monitor()
        health = monitor.get_health_status(api_name)
        return jsonify(health), 200
    except Exception as e:
        logger.error(f"Erreur santé {api_name}: {e}")
        return jsonify({'error': str(e)}), 500

@monitoring_bp.route('/health', methods=['GET'])
def get_all_health():
    """Santé de toutes les APIs"""
    try:
        monitor = get_monitor()
        health = monitor.get_health_status()
        return jsonify(health), 200
    except Exception as e:
        logger.error(f"Erreur santé: {e}")
        return jsonify({'error': str(e)}), 500

@monitoring_bp.route('/reset', methods=['POST'])
def reset_stats():
    """Réinitialise les stats"""
    try:
        monitor = get_monitor()
        monitor.reset_stats()
        return jsonify({'success': True, 'message': 'Stats réinitialisées'}), 200
    except Exception as e:
        logger.error(f"Erreur reset: {e}")
        return jsonify({'error': str(e)}), 500
