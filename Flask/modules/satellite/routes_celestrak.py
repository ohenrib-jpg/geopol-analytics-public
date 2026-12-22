"""
Routes API CelesTrak — EMMA Intelligence Platform

Blueprint /satellite/api/celestrak :
- GET /satellite/api/celestrak/positions?group=iss&max=100
- GET /satellite/api/celestrak/iss
- GET /satellite/api/celestrak/starlink?max=200
- GET /satellite/api/celestrak/health
"""

import logging
from flask import Blueprint, jsonify, request

logger = logging.getLogger(__name__)


def create_celestrak_blueprint():
    """Crée le blueprint CelesTrak (connecteur instancié à la demande)."""
    bp = Blueprint('satellite_celestrak', __name__, url_prefix='/satellite/api/celestrak')

    @bp.route('/positions')
    def get_positions():
        """
        Positions satellites d'un groupe en GeoJSON.

        Query params:
            group: 'iss' | 'starlink' | 'oneweb' | 'active'  (défaut: iss)
            max:   nombre max de satellites (défaut: 100)
        """
        group   = request.args.get('group', 'iss')
        max_sat = request.args.get('max', 100, type=int)
        max_sat = max(1, min(max_sat, 500))

        try:
            from .connectors.celestrak import celestrak_connector
            geojson = celestrak_connector.get_positions_geojson(group=group, max_sats=max_sat)
            return jsonify({
                'success': True,
                **geojson,
            })
        except Exception as e:
            logger.error('[CELESTRAK] Erreur /positions: %s', e)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/iss')
    def get_iss():
        """Position actuelle de l'ISS."""
        try:
            from .connectors.celestrak import celestrak_connector
            geojson = celestrak_connector.get_iss_geojson()
            return jsonify({'success': True, **geojson})
        except Exception as e:
            logger.error('[CELESTRAK] Erreur /iss: %s', e)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/starlink')
    def get_starlink():
        """Positions Starlink (sous-ensemble)."""
        max_sat = request.args.get('max', 200, type=int)
        max_sat = max(10, min(max_sat, 500))
        try:
            from .connectors.celestrak import celestrak_connector
            geojson = celestrak_connector.get_starlink_geojson(max_sats=max_sat)
            return jsonify({'success': True, **geojson})
        except Exception as e:
            logger.error('[CELESTRAK] Erreur /starlink: %s', e)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/health')
    def health():
        """Health check CelesTrak."""
        try:
            from .connectors.celestrak import celestrak_connector
            return jsonify({'success': True, **celestrak_connector.health_check()})
        except Exception as e:
            logger.error('[CELESTRAK] Erreur /health: %s', e)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
