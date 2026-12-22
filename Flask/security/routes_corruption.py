"""
Corruption Routes

API routes for corruption data
"""

from flask import jsonify, request
from typing import Any
import logging

logger = logging.getLogger(__name__)


def register_corruption_routes(blueprint: Any, context: Any):
    """
    Register corruption routes on the given blueprint

    Args:
        blueprint: Flask blueprint
        context: SecurityContext instance
    """

    @blueprint.route('/api/corruption', methods=['GET'])
    def get_corruption_data():
        """Get corruption data"""
        try:
            country = request.args.get('country')
            year = request.args.get('year')

            connector = context.get_corruption_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Corruption connector not initialized'
                }), 500

            result = connector.get_corruption_data(country=country, year=year)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_corruption_data: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/corruption/indicators', methods=['GET'])
    def get_corruption_indicators():
        """Get corruption indicators"""
        try:
            country = request.args.get('country')
            source = request.args.get('source', 'all')

            connector = context.get_corruption_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Corruption connector not initialized'
                }), 500

            result = connector.get_corruption_indicators(country=country, source=source)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_corruption_indicators: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/corruption/health', methods=['GET'])
    def corruption_health():
        """Corruption connector health check"""
        try:
            connector = context.get_corruption_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Corruption connector not initialized'
                }), 500

            connection_ok = connector.test_connection()
            return jsonify({
                'success': True,
                'status': 'healthy' if connection_ok else 'unhealthy',
                'connector': 'corruption'
            }), 200

        except Exception as e:
            logger.error(f"Error in corruption_health: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500