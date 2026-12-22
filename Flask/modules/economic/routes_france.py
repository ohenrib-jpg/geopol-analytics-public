"""
Routes API pour les indicateurs economiques de la France.
Blueprint: /economic/api/france
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_france_blueprint(ctx: AppContext) -> Blueprint:
    """Cree le blueprint pour les routes API France."""
    api_bp = Blueprint('economic_api_france', __name__, url_prefix='/economic/api/france')

    # Instancier le FranceService
    france_service = None
    try:
        from Flask.economic.services.france_service import FranceService
        # Creer l'instance en ignorant les args EurostatHybridConnector du constructeur
        # On initialise manuellement les attributs necessaires
        orchestrator = getattr(ctx, 'market_orchestrator', None)
        eurostat_conn = getattr(ctx, 'eurostat_connector', None)
        insee_conn = getattr(ctx, 'insee_news_connector', None)
        france_service = FranceService(
            db_manager=ctx.db_manager,
            market_orchestrator=orchestrator,
            eurostat_connector=eurostat_conn,
            insee_news_connector=insee_conn
        )
        logger.info("[FRANCE] FranceService initialise")
    except Exception as e:
        logger.error(f"[FRANCE] Impossible d'initialiser FranceService: {e}")

    @api_bp.route('/available-indicators')
    def get_available_indicators():
        """Liste des indicateurs France disponibles pour configuration."""
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            indicators = france_service.get_available_indicators()
            return jsonify({
                'success': True,
                'data': indicators,
                'count': len(indicators)
            })
        except Exception as e:
            logger.error(f"[API] Erreur available indicators France: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/selected-indicators')
    def get_selected_indicators():
        """
        Recupere les indicateurs selectionnes par IDs.
        GET /economic/api/france/selected-indicators?ids=cac40,pib,inflation,chomage
        """
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            ids_param = request.args.get('ids', '')
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            indicator_ids = [i.strip() for i in ids_param.split(',') if i.strip()]

            if not indicator_ids:
                # Par defaut, retourner les 4 principaux
                indicator_ids = ['cac40', 'pib', 'inflation', 'chomage']

            indicators = france_service.get_selected_indicators(indicator_ids, force_refresh=force_refresh)

            return jsonify({
                'success': True,
                'data': indicators,
                'count': len(indicators),
                'requested': indicator_ids
            })
        except Exception as e:
            logger.error(f"[API] Erreur selected indicators France: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/indicator/<indicator_id>')
    def get_indicator_by_id(indicator_id):
        """Recupere un indicateur France par son ID."""
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            data = france_service.get_indicator_by_id(indicator_id, force_refresh=force_refresh)

            if data:
                return jsonify({'success': True, 'data': data})
            else:
                return jsonify({'success': False, 'error': f'Indicateur {indicator_id} non trouve'}), 404
        except Exception as e:
            logger.error(f"[API] Erreur indicator France {indicator_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/cac40/historical')
    def get_cac40_historical():
        """
        Donnees historiques du CAC 40 pour le graphique.
        GET /economic/api/france/cac40/historical?period=1d
        Periodes: realtime, 1d, 2d, 3d, 7d, 1m
        """
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            period = request.args.get('period', '1d')
            valid_periods = ['realtime', '1d', '2d', '3d', '7d', '1m']
            if period not in valid_periods:
                return jsonify({
                    'success': False,
                    'error': f'Periode invalide. Valeurs acceptees: {", ".join(valid_periods)}'
                }), 400

            data = france_service.get_cac40_historical(period=period)
            return jsonify(data)
        except Exception as e:
            logger.error(f"[API] Erreur historique CAC40: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/all')
    def get_all_france_indicators():
        """Recupere tous les indicateurs France."""
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
            indicators = france_service.get_france_indicators(force_refresh=force_refresh)

            return jsonify({
                'success': True,
                'data': indicators,
                'count': len(indicators)
            })
        except Exception as e:
            logger.error(f"[API] Erreur all France indicators: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/clear-cache', methods=['POST'])
    @superadmin_required
    def clear_france_cache():
        """Vider le cache des indicateurs France."""
        try:
            if not france_service:
                return jsonify({'success': False, 'error': 'FranceService non initialise'}), 503

            cache_keys = [
                'france_cac40', 'france_gdp', 'france_inflation',
                'france_unemployment', 'france_trade_balance', 'france_eurusd'
            ]
            for key in cache_keys:
                france_service.invalidate_cache(key)

            return jsonify({
                'success': True,
                'message': f'{len(cache_keys)} entrees de cache invalidees'
            })
        except Exception as e:
            logger.error(f"[API] Erreur clear cache France: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp
