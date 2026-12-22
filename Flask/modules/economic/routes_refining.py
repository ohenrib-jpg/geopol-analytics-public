"""
Routes API Oil Refining — Marge de raffinage petrolier
Crack Spread 3-2-1 : (2*essence + 1*fioul) * 42 / 3 - brut
Sources : FRED/EIA (DCOILWTICO, DCOILBRENTEU, DGASNYH, DHOILNYH)
"""

import logging
import json
from flask import Blueprint, jsonify
from Flask.context import AppContext
from Flask.utils.redis_cache import redis_get
from Flask.modules.economic.routes_macro import _sanitize_nan

logger = logging.getLogger(__name__)


def create_refining_blueprint(ctx: AppContext) -> Blueprint:
    api_bp = Blueprint('economic_api_refining', __name__,
                       url_prefix='/economic/api/macro/quant/oil-refining')

    @api_bp.route('/overview')
    def oil_refining_overview():
        """Crack Spread 3-2-1 WTI + Brent, composantes, marge estimee."""
        data = redis_get('oil:refining:overview')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False,
                        'error': 'Donnees raffinage pas encore en cache',
                        'warming': True}), 503

    @api_bp.route('/history')
    def oil_refining_history():
        """Historique crack spread + prix brut (90j)."""
        data = redis_get('oil:refining:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False,
                        'error': 'Historique raffinage absent'}), 503

    @api_bp.route('/refineries')
    def oil_refineries():
        """Liste des raffineries mondiales avec resume par region."""
        refineries = redis_get('oil:refineries:list')
        summary = redis_get('oil:refineries:summary')
        if refineries and isinstance(refineries, list):
            return jsonify({
                'success': True,
                'refineries': refineries,
                'count': len(refineries),
                'summary': summary or {},
            })
        return jsonify({'success': False,
                        'error': 'Liste raffineries pas encore en cache',
                        'warming': True}), 503

    @api_bp.route('/refineries/geojson')
    def oil_refineries_geojson():
        """GeoJSON des raffineries pour affichage carte."""
        data = redis_get('oil:refineries:geojson')
        if data and isinstance(data, dict):
            return jsonify(data)
        return jsonify({'type': 'FeatureCollection', 'features': []})

    @api_bp.route('/refineries/events')
    def oil_refinery_events():
        """Evenements RSS impactant des raffineries."""
        data = redis_get('oil:refineries:events')
        if data and isinstance(data, list):
            return jsonify({
                'success': True,
                'events': data,
                'count': len(data),
                'impact_count': sum(1 for e in data if e.get('has_impact')),
            })
        return jsonify({'success': True, 'events': [], 'count': 0})

    return api_bp
