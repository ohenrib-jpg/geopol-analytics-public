"""
Routes API EUMETView : points chauds Sentinel-3 SLSTR et MTG (audit satellite de décembre 2026, 0.9).

Blueprint /satellite/api/eumetview :
- GET /satellite/api/eumetview/frp?product=slstr|mtg&bbox=W,S,E,N&hours=N   détections d'une zone (GeoJSON)
- GET /satellite/api/eumetview/health                                       dernière détection servie par couche

Même forme de réponse que /satellite/api/firms/active ({success, data: FeatureCollection, count, metadata}). Un échec
dit sa raison : 502 quand EUMETView échoue pour tous les satellites du produit, 200 avec `success: False` et
`metadata.outside_disk` quand l'emprise est hors du disque de MTG (aucune requête : zéro n'y serait pas une mesure).
"""

import logging

from flask import Blueprint, jsonify, request

from .routes_firms import _bbox
from .services.eumetview_frp_service import PRODUCTS

logger = logging.getLogger(__name__)


def create_eumetview_blueprint(service):
    bp = Blueprint('satellite_eumetview', __name__, url_prefix='/satellite/api/eumetview')

    @bp.route('/frp')
    def frp():
        try:
            product = request.args.get('product', '')
            if product not in PRODUCTS:
                return jsonify({'success': False,
                                'error': f"produit inconnu (servis : {', '.join(PRODUCTS)})"}), 400
            raw_bbox = request.args.get('bbox', '')
            if not raw_bbox:
                return jsonify({'success': False, 'error': 'Parametre bbox requis (format: W,S,E,N)'}), 400
            bbox = _bbox(raw_bbox)
            if bbox is None:
                return jsonify({'success': False, 'error': 'bbox doit avoir 4 nombres W,S,E,N avec W < E et S < N'}), 400
            hours = request.args.get('hours', type=int)

            result = service.get_hotspots(product, bbox, hours)
            features = result.get('features') or []
            meta = result.get('metadata') or {}
            body = {'success': bool(result.get('success')),
                    'data': {'type': 'FeatureCollection', 'features': features},
                    'count': len(features), 'metadata': meta}
            if not body['success']:
                body['error'] = result.get('error') or 'échec EUMETView sans raison donnée'
                return jsonify(body), (200 if meta.get('outside_disk') else 502)
            return jsonify(body)
        except Exception as e:
            logger.error(f"[EUMETView] Erreur /frp: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/health')
    def health():
        try:
            return jsonify(service.get_health())
        except Exception as e:
            logger.error(f"[EUMETView] Erreur /health: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
