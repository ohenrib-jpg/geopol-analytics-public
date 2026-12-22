"""
Routes API pour la surveillance personnalisée (watchlist) du module Économique.
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)

def create_watchlist_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes de la watchlist."""
    api_bp = Blueprint('api_watchlist', __name__, url_prefix='/economic/api/watchlist')

    @api_bp.route('/', methods=['GET'])
    def get_watchlist():
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service Watchlist non initialisé'}), 503

            watchlist_type = request.args.get('type')  # index, etf, ou None pour tous
            with_prices = request.args.get('with_prices', 'true').lower() == 'true'
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if with_prices:
                watchlist = ctx.watchlist_service.get_watchlist_with_prices(
                    watchlist_type=watchlist_type,
                    force_refresh=force_refresh
                )
            else:
                watchlist = ctx.watchlist_service.get_watchlist(watchlist_type=watchlist_type)

            return jsonify({
                'success': True,
                'data': watchlist,
                'count': len(watchlist)
            })

        except Exception as e:
            logger.error(f"[API] Erreur get watchlist: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @api_bp.route('/', methods=['POST'])
    @superadmin_required
    def add_to_watchlist():
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            data = request.get_json()

            if not data:
                return jsonify({'success': False, 'error': 'Données manquantes'}), 400

            symbol = data.get('symbol')
            name = data.get('name')
            watchlist_type = data.get('watchlist_type')
            data_source = data.get('data_source', 'yfinance')

            if not all([symbol, name, watchlist_type]):
                return jsonify({
                    'success': False,
                    'error': 'Paramètres manquants: symbol, name, watchlist_type requis'
                }), 400

            result = ctx.watchlist_service.add_to_watchlist(
                symbol=symbol,
                name=name,
                watchlist_type=watchlist_type,
                data_source=data_source
            )

            status_code = 200 if result['success'] else 400
            return jsonify(result), status_code

        except Exception as e:
            logger.error(f"[API] Erreur add watchlist: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/<int:item_id>', methods=['DELETE'])
    @superadmin_required
    def remove_from_watchlist(item_id):
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            result = ctx.watchlist_service.remove_from_watchlist(item_id)

            status_code = 200 if result['success'] else 404
            return jsonify(result), status_code

        except Exception as e:
            logger.error(f"[API] Erreur delete watchlist: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/order', methods=['PUT'])
    @superadmin_required
    def update_watchlist_order():
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            data = request.get_json()

            if not data or not isinstance(data, list):
                return jsonify({'success': False, 'error': 'Format invalide'}), 400

            result = ctx.watchlist_service.update_display_order(data)

            return jsonify(result)

        except Exception as e:
            logger.error(f"[API] Erreur mise à jour ordre: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stats', methods=['GET'])
    def get_watchlist_stats():
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            stats = ctx.watchlist_service.get_watchlist_stats()

            return jsonify({
                'success': True,
                'data': stats
            })

        except Exception as e:
            logger.error(f"[API] Erreur stats: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/my', methods=['GET'])
    def get_my_watchlist():
        """Retourne la watchlist utilisateur avec prix actuels."""
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service Watchlist non initialisé'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            watchlist = ctx.watchlist_service.get_watchlist_with_prices(force_refresh=force_refresh)

            return jsonify({
                'success': True,
                'data': watchlist,
                'count': len(watchlist)
            })

        except Exception as e:
            logger.error(f"[API] Erreur get my watchlist: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/add', methods=['POST'])
    @superadmin_required
    def add_to_watchlist_named():
        """Ajoute un élément à la watchlist (alias de POST /)."""
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données manquantes'}), 400

            symbol = data.get('symbol')
            name = data.get('name', symbol)
            watchlist_type = data.get('type') or data.get('watchlist_type', 'index')
            data_source = data.get('data_source', 'yfinance')

            if not symbol:
                return jsonify({'success': False, 'error': 'Paramètre symbol requis'}), 400

            result = ctx.watchlist_service.add_to_watchlist(
                symbol=symbol,
                name=name,
                watchlist_type=watchlist_type,
                data_source=data_source
            )

            status_code = 200 if result.get('success') else 400
            return jsonify(result), status_code

        except Exception as e:
            logger.error(f"[API] Erreur add watchlist: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/remove/<symbol>', methods=['DELETE'])
    @superadmin_required
    def remove_by_symbol(symbol):
        """Supprime un élément de la watchlist par symbole."""
        try:
            if not ctx.watchlist_service:
                return jsonify({'success': False, 'error': 'Service non initialisé'}), 503

            # Essai de suppression par symbole via la watchlist
            watchlist = ctx.watchlist_service.get_watchlist()
            item = next((w for w in watchlist if w.get('symbol') == symbol), None)
            if not item:
                return jsonify({'success': False, 'error': f'Symbole {symbol} non trouvé dans la watchlist'}), 404

            result = ctx.watchlist_service.remove_from_watchlist(item['id'])
            status_code = 200 if result.get('success') else 404
            return jsonify(result), status_code

        except Exception as e:
            logger.error(f"[API] Erreur remove watchlist {symbol}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/historical', methods=['GET'])
    def get_historical_data():
        """Retourne les données historiques d'un symbole (yFinance → AkShare fallback)."""
        try:
            symbol = request.args.get('symbol')
            if not symbol:
                return jsonify({'success': False, 'error': 'Paramètre symbol requis'}), 400

            days = int(request.args.get('days', 30))

            # Mapper days vers period yfinance
            if days <= 7:
                period = '5d'
            elif days <= 30:
                period = '1mo'
            elif days <= 90:
                period = '3mo'
            elif days <= 180:
                period = '6mo'
            else:
                period = '1y'

            # Utiliser MarketService (yFinance → AkShare fallback)
            market_service = getattr(ctx, 'market_service', None)
            if not market_service:
                return jsonify({'success': False, 'error': 'Service marchés non disponible'}), 503

            result = market_service.get_historical_data(
                symbol=symbol, period=period, days=days
            )

            if not result.get('success'):
                return jsonify(result)

            return jsonify({
                'success': True,
                'data': {
                    'dates': result['dates'],
                    'prices': result['prices'],
                    'volumes': result.get('volumes', []),
                    'highs': result.get('highs', []),
                    'lows': result.get('lows', [])
                },
                'symbol': result.get('symbol', symbol),
                'name': result.get('name', symbol),
                'records': result.get('records', 0),
                'source': result.get('source', 'unknown')
            })

        except ValueError:
            return jsonify({'success': False, 'error': 'Paramètre days invalide'}), 400
        except Exception as e:
            logger.error(f"[API] Erreur historical data {request.args.get('symbol')}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/available', methods=['GET'])
    def get_available_for_watchlist():
        """Liste des indices prédéfinis disponibles pour ajout en watchlist."""
        from Flask.economic.config import EconomicConfig

        FLAG_MAP = {
            'USA': 'us', 'UK': 'gb', 'Allemagne': 'de', 'France': 'fr',
            'Japon': 'jp', 'Chine': 'cn', 'Hong Kong': 'hk',
        }
        REGION_MAP = {
            'USA': 'americas',
            'UK': 'europe', 'Allemagne': 'europe', 'France': 'europe',
            'Japon': 'asia', 'Chine': 'asia', 'Hong Kong': 'asia',
        }

        available = []
        for idx in EconomicConfig.DEFAULT_INTERNATIONAL_INDICES:
            region = idx.get('region', '')
            available.append({
                'symbol': idx['symbol'],
                'name': idx['name'],
                'region': REGION_MAP.get(region, 'other'),
                'flag': FLAG_MAP.get(region, ''),
                'country': region,
            })

        return jsonify({
            'success': True,
            'indices': available,
            'count': len(available)
        })

    return api_bp
