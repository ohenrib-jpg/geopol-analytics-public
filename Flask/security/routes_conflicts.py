"""
Conflicts Routes

API routes for conflict data
"""

from flask import jsonify, request
from typing import Any
import logging

logger = logging.getLogger(__name__)


def register_conflicts_routes(blueprint: Any, context: Any):
    """
    Register conflicts routes on the given blueprint

    Args:
        blueprint: Flask blueprint
        context: SecurityContext instance
    """

    @blueprint.route('/api/conflicts', methods=['GET'])
    def get_conflicts():
        """Get conflict data"""
        try:
            region = request.args.get('region', 'global')
            limit = int(request.args.get('limit', '100'))

            connector = context.get_conflicts_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Conflicts connector not initialized'
                }), 500

            result = connector.get_conflicts(region=region, limit=limit)
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_conflicts: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/conflicts/regions', methods=['GET'])
    def get_conflict_regions():
        """Get conflict regions"""
        try:
            connector = context.get_conflicts_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Conflicts connector not initialized'
                }), 500

            result = connector.get_conflict_regions()
            return jsonify(result), 200 if result.get('success') else 400

        except Exception as e:
            logger.error(f"Error in get_conflict_regions: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/conflicts/health', methods=['GET'])
    def conflicts_health():
        """Conflicts connector health check"""
        try:
            connector = context.get_conflicts_connector()
            if not connector:
                return jsonify({
                    'success': False,
                    'error': 'Conflicts connector not initialized'
                }), 500

            connection_ok = connector.test_connection()
            return jsonify({
                'success': True,
                'status': 'healthy' if connection_ok else 'unhealthy',
                'connector': 'conflicts'
            }), 200

        except Exception as e:
            logger.error(f"Error in conflicts_health: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500