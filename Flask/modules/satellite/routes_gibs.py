"""
Routes API GIBS - NASA Global Imagery Browse Services.

Blueprint /satellite/api/gibs :
- GET /satellite/api/gibs/wmts-url/<product_id>?date=YYYY-MM-DD (date de l'image servie, ou 404 sans image)
- GET /satellite/api/gibs/products
"""

import logging
from flask import Blueprint, jsonify, request

logger = logging.getLogger(__name__)


def create_gibs_blueprint(gibs_service, layer_catalog):
    """Cree le blueprint pour les routes GIBS.

    Args:
        gibs_service: Instance de GIBSService
        layer_catalog: Instance de LayerCatalog
    """
    bp = Blueprint('satellite_gibs', __name__, url_prefix='/satellite/api/gibs')

    @bp.route('/wmts-url/<product_id>')
    def wmts_url(product_id):
        """Construit l'URL WMTS pour un produit GIBS avec date."""
        try:
            date = request.args.get('date')

            # Chercher la couche dans le catalogue par gibs_product
            layer_data = None
            for lid, layer in layer_catalog.get_all_layers().items():
                if layer.get('gibs_product') == product_id:
                    layer_data = layer
                    break

            if not layer_data:
                return jsonify({
                    'success': False,
                    'error': f'Produit GIBS {product_id} non trouve dans le catalogue'
                }), 404

            result = gibs_service.get_wmts_url_for_layer(layer_data, date)
            served = {k: result.get(k) for k in ('requested_date', 'latest_date', 'served_check', 'unverified_reason',
                                                 'stale_series', 'time', 'first_date', 'first_date_reason',
                                                 'vintage_label')}
            if result.get('error'):
                return jsonify({'success': False, 'error_code': result['error'], 'error': result['message'],
                                'product': result['product'], **served}), 404

            return jsonify({
                'success': True,
                'url_template': result['url_template'],
                'date': result['date'],              # date de l'image servie (audit satellite, B7 ; PR S5)
                **served,
                'max_zoom': result['max_zoom'],
                'format': result['format'],
                'product': result['product']
            })

        except Exception as e:
            logger.error(f"[GIBS] Erreur wmts-url/{product_id}: {e}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/products')
    def products():
        """Liste tous les produits GIBS disponibles."""
        try:
            prods = layer_catalog.get_gibs_products()
            return jsonify({
                'success': True,
                'products': prods,
                'count': len(prods)
            })
        except Exception as e:
            logger.error(f"[GIBS] Erreur /products: {e}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
