"""
Threats Routes

API routes for threat intelligence data
"""

from flask import jsonify, request
from typing import Any
import logging

logger = logging.getLogger(__name__)


def register_threats_routes(blueprint: Any, context: Any):
    """
    Register threats routes on the given blueprint

    Args:
        blueprint: Flask blueprint
        context: SecurityContext instance
    """

    @blueprint.route('/api/threats', methods=['GET'])
    def get_threats():
        """Get threat intelligence data"""
        try:
            category = request.args.get('category')
            limit = int(request.args.get('limit', '50'))

            connector = context.get_threats_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Threats connector not initialized'
                }), 500

            result = connector.get_threats(category=category, limit=limit)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_threats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/threats/categories', methods=['GET'])
    def get_threat_categories():
        """Get threat categories"""
        try:
            connector = context.get_threats_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Threats connector not initialized'
                }), 500

            result = connector.get_threat_categories()
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_threat_categories: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/threats/health', methods=['GET'])
    def threats_health():
        """Threats connector health check"""
        try:
            connector = context.get_threats_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Threats connector not initialized'
                }), 500

            connection_ok = connector.test_connection()
            return jsonify({
                'success': True,
                'status': 'healthy' if connection_ok else 'unhealthy',
                'connector': 'threats'
            }), 200

        except Exception as e:
            logger.error(f"Error in threats_health: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500