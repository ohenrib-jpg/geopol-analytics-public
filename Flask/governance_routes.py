"""
Routes Governance - Routes pour le module Governance
Ce fichier contient les routes de base pour le module Governance
"""

from flask import Blueprint, jsonify
import logging

logger = logging.getLogger(__name__)


def create_governance_blueprint(db_manager=None, governance_service=None):
    """Crée le blueprint Governance avec les routes de base"""
    governance_bp = Blueprint('governance', __name__, url_prefix='/governance')

    @governance_bp.route('/')
    def governance_index():
        """Route principale du module Governance"""
        return jsonify({
            'status': 'active',
            'message': 'Governance module operational',
            'service': governance_service.get_status() if governance_service else None,
            'version': '1.0'
        })

    @governance_bp.route('/api/data')
    def governance_data():
        """Route pour obtenir des données de gouvernance"""
        if governance_service:
            return jsonify(governance_service.get_governance_data())
        return jsonify({'error': 'Governance service not available'}), 503

    @governance_bp.route('/api/status')
    def governance_status():
        """Route pour obtenir le statut du service Governance"""
        if governance_service:
            return jsonify(governance_service.get_status())
        return jsonify({'error': 'Governance service not available'}), 503

    @governance_bp.route('/api/test')
    def governance_test():
        """Route de test du module Governance"""
        return jsonify({
            'success': True,
            'message': 'Governance module test successful',
            'version': '1.0'
        })

    @governance_bp.route('/api/health')
    def governance_health():
        """Route pour obtenir l'état de santé du module Governance"""
        return jsonify({
            'status': 'healthy',
            'service': 'Governance',
            'message': 'Governance module is operational',
            'fallback': False
        })

    logger.info("Governance Blueprint créé avec succès")
    return governance_bp