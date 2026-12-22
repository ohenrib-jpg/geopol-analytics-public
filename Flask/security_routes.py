"""
Routes Security - Routes pour le module Security
Ce fichier contient les routes de base pour le module Security
"""

from flask import Blueprint, jsonify
import logging

logger = logging.getLogger(__name__)


def create_security_blueprint(db_manager=None, security_service=None):
    """Crée le blueprint Security avec les routes de base"""
    security_bp = Blueprint('security', __name__, url_prefix='/security')

    @security_bp.route('/')
    def security_index():
        """Route principale du module Security"""
        return jsonify({
            'status': 'active',
            'message': 'Security module operational',
            'service': security_service.get_status() if security_service else None,
            'version': '1.0'
        })

    @security_bp.route('/api/data')
    def security_data():
        """Route pour obtenir des données de sécurité"""
        if security_service:
            return jsonify(security_service.get_security_data())
        return jsonify({'error': 'Security service not available'}), 503

    @security_bp.route('/api/status')
    def security_status():
        """Route pour obtenir le statut du service Security"""
        if security_service:
            return jsonify(security_service.get_status())
        return jsonify({'error': 'Security service not available'}), 503

    @security_bp.route('/api/test')
    def security_test():
        """Route de test du module Security"""
        return jsonify({
            'success': True,
            'message': 'Security module test successful',
            'version': '1.0'
        })

    @security_bp.route('/api/health')
    def security_health():
        """Route pour obtenir l'état de santé du module Security"""
        return jsonify({
            'status': 'healthy',
            'service': 'Security',
            'message': 'Security module is operational',
            'fallback': False
        })

    logger.info("Security Blueprint créé avec succès")
    return security_bp