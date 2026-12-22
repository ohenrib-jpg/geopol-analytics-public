"""
Routes Thematic - Routes pour le module Thematic
Ce fichier contient les routes de base pour le module Thematic
"""

from flask import Blueprint, jsonify
import logging

logger = logging.getLogger(__name__)


def create_thematic_blueprint(db_manager=None, thematic_service=None):
    """Crée le blueprint Thematic avec les routes de base"""
    thematic_bp = Blueprint('thematic', __name__, url_prefix='/thematic')

    @thematic_bp.route('/')
    def thematic_index():
        """Route principale du module Thematic"""
        return jsonify({
            'status': 'active',
            'message': 'Thematic module operational',
            'service': thematic_service.get_status() if thematic_service else None,
            'version': '1.0'
        })

    @thematic_bp.route('/api/data')
    def thematic_data():
        """Route pour obtenir des données thématiques"""
        if thematic_service:
            return jsonify(thematic_service.get_thematic_data())
        return jsonify({'error': 'Thematic service not available'}), 503

    @thematic_bp.route('/api/status')
    def thematic_status():
        """Route pour obtenir le statut du service Thematic"""
        if thematic_service:
            return jsonify(thematic_service.get_status())
        return jsonify({'error': 'Thematic service not available'}), 503

    @thematic_bp.route('/api/test')
    def thematic_test():
        """Route de test du module Thematic"""
        return jsonify({
            'success': True,
            'message': 'Thematic module test successful',
            'version': '1.0'
        })

    @thematic_bp.route('/api/health')
    def thematic_health():
        """Route pour obtenir l'état de santé du module Thematic"""
        return jsonify({
            'status': 'healthy',
            'service': 'Thematic',
            'message': 'Thematic module is operational',
            'fallback': False
        })

    logger.info("Thematic Blueprint créé avec succès")
    return thematic_bp