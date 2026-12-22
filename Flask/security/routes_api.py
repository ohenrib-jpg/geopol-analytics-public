"""
Main Security API Routes

General security API endpoints and module information
"""

from flask import jsonify, request
from typing import Any
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def register_api_routes(blueprint: Any, context: Any):
    """
    Register main API routes on the given blueprint

    Args:
        blueprint: Flask blueprint
        context: SecurityContext instance
    """

    @blueprint.route('/api/security/health', methods=['GET'])
    def security_health():
        """Overall security module health check"""
        try:
            health_status = {
                'timestamp': datetime.now().isoformat(),
                'module': 'security',
                'status': 'healthy',
                'connectors': {}
            }

            # Check all connectors
            connectors = [
                ('sanctions', context.get_sanctions_connector()),
                ('corruption', context.get_corruption_connector()),
                ('threats', context.get_threats_connector()),
                ('conflicts', context.get_conflicts_connector()),
                ('acled', context.get_acled_connector()),
                ('hdx', context.get_hdx_connector())
            ]

            for connector_name, connector in connectors:
                if connector:
                    try:
                        connection_ok = connector.test_connection()
                        health_status['connectors'][connector_name] = {
                            'initialized': True,
                            'healthy': connection_ok
                        }
                    except Exception as e:
                        health_status['connectors'][connector_name] = {
                            'initialized': True,
                            'healthy': False,
                            'error': str(e)
                        }
                else:
                    health_status['connectors'][connector_name] = {
                        'initialized': False,
                        'healthy': False
                    }

            # Determine overall status
            all_healthy = all(
                connector_info.get('healthy', False)
                for connector_info in health_status['connectors'].values()
                if connector_info.get('initialized', False)
            )

            health_status['status'] = 'healthy' if all_healthy else 'degraded'

            return jsonify({
                'success': True,
                'health': health_status
            }), 200

        except Exception as e:
            logger.error(f"Error in security_health: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/security/info', methods=['GET'])
    def security_info():
        """Get security module information"""
        try:
            info = {
                'module': 'security',
                'version': '1.0.0',
                'description': 'Security and Governance Module',
                'endpoints': {
                    'sanctions': [
                        '/api/sanctions',
                        '/api/sanctions/search',
                        '/api/sanctions/<id>',
                        '/api/sanctions/health'
                    ],
                    'corruption': [
                        '/api/corruption',
                        '/api/corruption/indicators',
                        '/api/corruption/health'
                    ],
                    'threats': [
                        '/api/threats',
                        '/api/threats/categories',
                        '/api/threats/health'
                    ],
                    'conflicts': [
                        '/api/conflicts',
                        '/api/conflicts/regions',
                        '/api/conflicts/health'
                    ],
                    'acled': [
                        '/api/acled/summary',
                        '/api/acled/events',
                        '/api/acled/health'
                    ],
                    'hdx': [
                        '/api/hdx/health',
                        '/api/hdx/summary',
                        '/api/hdx/conflict-events',
                        '/api/hdx/crisis-indicators'
                    ]
                },
                'timestamp': datetime.now().isoformat()
            }

            return jsonify({
                'success': True,
                'info': info
            }), 200

        except Exception as e:
            logger.error(f"Error in security_info: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @blueprint.route('/api/security/cache/clear', methods=['POST'])
    def clear_cache():
        """Clear security module cache"""
        try:
            # Clear cache for all connectors that support it
            connectors = [
                context.get_sanctions_connector(),
                context.get_corruption_connector(),
                context.get_threats_connector(),
                context.get_conflicts_connector(),
                context.get_acled_connector(),
                context.get_hdx_connector()
            ]

            cache_cleared = 0
            for connector in connectors:
                if connector and hasattr(connector, 'clear_cache'):
                    try:
                        connector.clear_cache()
                        cache_cleared += 1
                    except Exception as e:
                        logger.warning(f"Error clearing cache for {connector.__class__.__name__}: {e}")

            return jsonify({
                'success': True,
                'message': f'Cache cleared for {cache_cleared} connectors',
                'timestamp': datetime.now().isoformat()
            }), 200

        except Exception as e:
            logger.error(f"Error in clear_cache: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500