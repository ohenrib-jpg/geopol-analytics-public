"""
HDX Routes (Legacy Compatibility)

HDX humanitarian data routes for backward compatibility
"""

from flask import Blueprint, jsonify, request
import logging
from typing import Any

logger = logging.getLogger(__name__)

# HDX Blueprint (separate from main security blueprint)
hdx_bp = Blueprint('hdx', __name__, url_prefix='/api/hdx')

# Connectors (will be initialized from security context)
hdx_connector = None


def init_hdx_routes(app: Any):
    """
    Initialize HDX routes

    Args:
        app: Flask application instance
    """
    global hdx_connector

    try:
        # Try to get HDX connector from security context
        from . import get_security_context
        security_context = get_security_context()
        if security_context:
            hdx_connector = security_context.hdx_connector
        else:
            # Fallback: try to initialize directly
            from .connectors.hdx_connector import HDXConnector
            from .context import SecurityContext

            # Create minimal security context
            mock_app_context = app.app_context if hasattr(app, 'app_context') else None
            security_context = SecurityContext(mock_app_context)
            hdx_connector = HDXConnector(security_context)

        app.register_blueprint(hdx_bp)
        logger.info("[HDX] HDX routes initialized")

    except Exception as e:
        logger.error(f"[HDX] Error initializing HDX routes: {e}")
        raise


@hdx_bp.route('/health', methods=['GET'])
def hdx_health():
    """HDX health check"""
    try:
        if not hdx_connector:
            return jsonify({
                'success': False,
                'error': 'HDX connector not initialized'
            }), 500

        connection_ok = hdx_connector.test_connection()
        return jsonify({
            'success': True,
            'status': 'healthy' if connection_ok else 'unhealthy',
            'connector': 'hdx'
        }), 200

    except Exception as e:
        logger.error(f"[HDX] Error in health check: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@hdx_bp.route('/summary', methods=['GET'])
def hdx_summary():
    """Get HDX data summary"""
    try:
        if not hdx_connector:
            return jsonify({
                'success': False,
                'error': 'HDX connector not initialized'
            }), 500

        result = hdx_connector.get_summary()
        return jsonify(result), 200 if result.get('success') else 400

    except Exception as e:
        logger.error(f"[HDX] Error in summary: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@hdx_bp.route('/conflict-events', methods=['GET'])
def hdx_conflict_events():
    """Get conflict events from HDX"""
    try:
        if not hdx_connector:
            return jsonify({
                'success': False,
                'error': 'HDX connector not initialized'
            }), 500

        days = int(request.args.get('days', '30'))
        limit = int(request.args.get('limit', '100'))

        result = hdx_connector.get_conflict_events(days=days, limit=limit)
        return jsonify(result), 200 if result.get('success') else 400

    except Exception as e:
        logger.error(f"[HDX] Error in conflict events: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500