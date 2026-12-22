"""
Routes API pour les indicateurs economiques internationaux.
Blueprint: /economic/api/international
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
from Flask.utils.access import login_quota, superadmin_required

logger = logging.getLogger(__name__)


def create_international_blueprint(ctx: AppContext) -> Blueprint:
    """Cree le blueprint pour les routes API International."""
    api_bp = Blueprint('economic_api_international', __name__, url_prefix='/economic/api/international')

    # Utiliser ctx.economic_service qui est deja InternationalService
    international_service = getattr(ctx, 'economic_service', None)

    if international_service:
        logger.info("[INTERNATIONAL] Routes initialisees avec ctx.economic_service")
    else:
        logger.warning("[INTERNATIONAL] ctx.economic_service non disponible")

    @api_bp.route('/available-indicators')
    def get_available_indicators():
        """Liste des indicateurs internationaux disponibles pour configuration."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            indicators = international_service.get_available_indicators()
            return jsonify({
                'success': True,
                'data': indicators,
                'count': len(indicators)
            })
        except Exception as e:
            logger.error(f"[API] Erreur available indicators international: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/categories')
    def get_categories():
        """Liste des categories d'indicateurs."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            categories = international_service.get_categories()
            return jsonify({'success': True, 'data': categories})
        except Exception as e:
            logger.error(f"[API] Erreur categories: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/category/<category_name>')
    def get_indicators_by_category(category_name):
        """Indicateurs d'une categorie specifique."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            indicators_config = international_service.get_indicators_by_category(category_name)

            if not indicators_config:
                return jsonify({'success': False, 'error': f'Categorie {category_name} non trouvee'}), 404

            indicators_data = []
            for config in indicators_config:
                data = international_service.get_indicator_by_id(config['id'], force_refresh)
                if data:
                    indicators_data.append(data)

            return jsonify({
                'success': True,
                'category': category_name,
                'data': indicators_data,
                'count': len(indicators_data)
            })
        except Exception as e:
            logger.error(f"[API] Erreur category {category_name}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/indicator/<indicator_id>')
    def get_indicator_by_id(indicator_id):
        """Recupere un indicateur par son ID."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            data = international_service.get_indicator_by_id(indicator_id, force_refresh=force_refresh)

            if data:
                return jsonify({'success': True, 'data': data})
            else:
                return jsonify({'success': False, 'error': f'Indicateur {indicator_id} non trouve'}), 404
        except Exception as e:
            logger.error(f"[API] Erreur indicator {indicator_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/selected-indicators', methods=['GET', 'POST'])
    def get_selected_indicators():
        """
        Recupere les indicateurs selectionnes pour les widgets.
        GET /economic/api/international/selected-indicators?ids=vix,dxy,brent
        POST /economic/api/international/selected-indicators {ids: ['vix', 'dxy', 'brent']}
        """
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if request.method == 'POST':
                data = request.get_json() or {}
                indicator_ids = data.get('ids', [])
            else:
                ids_param = request.args.get('ids', '')
                indicator_ids = [i.strip() for i in ids_param.split(',') if i.strip()]

            if not indicator_ids:
                indicator_ids = international_service.default_widgets

            indicators = international_service.get_selected_indicators(indicator_ids, force_refresh=force_refresh)

            return jsonify({
                'success': True,
                'data': indicators,
                'count': len(indicators),
                'requested': indicator_ids
            })
        except Exception as e:
            logger.error(f"[API] Erreur selected indicators: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/dashboard-summary')
    def get_dashboard_summary():
        """Resume rapide pour le bandeau d'alerte."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            summary = international_service.get_dashboard_summary(force_refresh=force_refresh)

            return jsonify({'success': True, 'data': summary})
        except Exception as e:
            logger.error(f"[API] Erreur dashboard summary: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/historical/<indicator_id>')
    def get_historical_data(indicator_id):
        """
        Donnees historiques d'un indicateur pour le graphique.
        GET /economic/api/international/historical/<indicator_id>?period=1m
        Periodes: 1d, 7d, 1m, 3m, 6m, 1y
        """
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            period = request.args.get('period', '1m')
            valid_periods = ['1d', '7d', '1m', '3m', '6m', '1y']
            if period not in valid_periods:
                return jsonify({
                    'success': False,
                    'error': f'Periode invalide. Valeurs acceptees: {", ".join(valid_periods)}'
                }), 400

            data = international_service.get_historical_data(indicator_id, period=period)
            return jsonify(data)
        except Exception as e:
            logger.error(f"[API] Erreur historical {indicator_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/all')
    def get_all_indicators():
        """Recupere tous les indicateurs groupes par categorie."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            all_data = international_service.get_all_indicators(force_refresh=force_refresh)

            total = sum(len(indicators) for indicators in all_data.values())
            return jsonify({
                'success': True,
                'data': all_data,
                'categories': list(all_data.keys()),
                'total': total
            })
        except Exception as e:
            logger.error(f"[API] Erreur all indicators: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/clear-cache', methods=['POST'])
    @superadmin_required
    def clear_international_cache():
        """Vider le cache des indicateurs internationaux."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            cache_key = request.args.get('key', None)

            if cache_key:
                international_service.invalidate_cache(cache_key)
                return jsonify({'success': True, 'message': f'Cache {cache_key} invalide'})
            else:
                cache_keys = []
                for indicators in international_service.indicators_config.values():
                    for ind in indicators:
                        source = ind.get('source', 'yfinance')
                        if source == 'yfinance':
                            cache_keys.append(f"intl_{ind['id']}")
                        elif source == 'fred':
                            cache_keys.append(f"intl_fred_{ind['id']}")
                        elif source == 'akshare':
                            cache_keys.append(f"intl_akshare_{ind['id']}")

                for key in cache_keys:
                    international_service.invalidate_cache(key)

                return jsonify({
                    'success': True,
                    'message': f'{len(cache_keys)} entrees de cache invalidees',
                    'count': len(cache_keys)
                })
        except Exception as e:
            logger.error(f"[API] Erreur clear cache: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/refresh-all', methods=['POST'])
    @login_quota('job')
    def refresh_all_international():
        """Forcer le rafraichissement de tous les indicateurs."""
        try:
            if not international_service:
                return jsonify({'success': False, 'error': 'Service International non initialise'}), 503

            all_data = international_service.get_all_indicators(force_refresh=True)
            total = sum(len(indicators) for indicators in all_data.values())

            return jsonify({
                'success': True,
                'message': 'Indicateurs rafraichis',
                'total': total
            })
        except Exception as e:
            logger.error(f"[API] Erreur refresh all: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/fear-greed')
    def get_fear_greed():
        """
        Fear & Greed Index — crypto (alternative.me) + composite marché.
        Retourne les deux scores côte à côte.
        """
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            # Crypto F&G (alternative.me)
            crypto_raw = r.get('economic:fear_greed:latest')
            crypto = json.loads(crypto_raw) if crypto_raw else None

            # Market F&G (composite maison)
            market_raw = r.get('economic:market_fear_greed:latest')
            market = json.loads(market_raw) if market_raw else None

            result = {'success': True}

            # Rétro-compatibilité : les champs root restent le crypto
            if crypto:
                result.update({
                    'status': 'ok',
                    'value': crypto.get('value'),
                    'classification': crypto.get('classification'),
                    'timestamp': crypto.get('timestamp'),
                    'fetched_at': crypto.get('fetched_at'),
                    'history': crypto.get('history', []),
                })
            else:
                result.update({
                    'status': 'warming',
                    'value': None,
                    'message': 'En attente du premier fetch Celery (4x/jour)...',
                })

            # Nouveau : composite marché
            if market:
                result['market'] = {
                    'value': market.get('value'),
                    'classification': market.get('classification'),
                    'components': market.get('components', {}),
                    'data_coverage': market.get('data_coverage'),
                    'fetched_at': market.get('fetched_at'),
                }

            return jsonify(result)
        except Exception as e:
            logger.warning('[API] fear-greed: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp
