"""
Sanctions Routes

API routes for sanctions data
"""

from flask import jsonify, request
from typing import Any
import logging

logger = logging.getLogger(__name__)


def register_sanctions_routes(blueprint: Any, context: Any):
    """
    Register sanctions routes on the given blueprint

    Args:
        blueprint: Flask blueprint
        context: SecurityContext instance
    """

    @blueprint.route('/api/sanctions', methods=['GET'])
    def get_sanctions():
        """Get sanctions list"""
        try:
            country = request.args.get('country')
            limit = int(request.args.get('limit', '100'))

            connector = context.get_sanctions_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Sanctions connector not initialized'
                }), 500

            result = connector.get_sanctions_list(country=country, limit=limit)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_sanctions: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/sanctions/search', methods=['GET'])
    def search_sanctions():
        """Search sanctions"""
        try:
            query = request.args.get('q', '')
            limit = int(request.args.get('limit', '50'))

            connector = context.get_sanctions_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Sanctions connector not initialized'
                }), 500

            result = connector.search_sanctions(query=query, limit=limit)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in search_sanctions: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/sanctions/<sanction_id>', methods=['GET'])
    def get_sanction_details(sanction_id: str):
        """Get sanction details"""
        try:
            connector = context.get_sanctions_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Sanctions connector not initialized'
                }), 500

            result = connector.get_sanction_details(sanction_id)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_sanction_details: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/sanctions/health', methods=['GET'])
    def sanctions_health():
        """Sanctions connector health check"""
        try:
            connector = context.get_sanctions_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Sanctions connector not initialized'
                }), 500

            connection_ok = connector.test_connection()
            return jsonify({
                'success': True,
                'status': 'healthy' if connection_ok else 'unhealthy',
                'connector': 'sanctions'
            }), 200

        except Exception as e:
            logger.error(f"Error in sanctions_health: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500