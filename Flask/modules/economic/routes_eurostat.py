"""
Routes API Eurostat EU Dashboard.
Blueprint: /economic/api/eurostat
Pattern cache-only : lit Redis, Celery rafraîchit en background.
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import json
import logging

logger = logging.getLogger(__name__)


def create_eurostat_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes API Eurostat."""
    api_bp = Blueprint('economic_api_eurostat', __name__,
                       url_prefix='/economic/api/eurostat')

    eurostat_connector = getattr(ctx, 'eurostat_connector', None)

    def _get_redis():
        try:
            from flask import current_app
            return (current_app.extensions.get('redis')
                    or current_app.config.get('REDIS_CLIENT'))
        except Exception:
            return None

    @api_bp.route('/dashboard')
    def eu_dashboard():
        """Dashboard EU macro : 5 indicateurs × 8 pays (cache-only)."""
        try:
            r = _get_redis()
            if r:
                cached = r.get('eurostat:eu_dashboard')
                if cached:
                    data = json.loads(cached)
                    return jsonify({
                        'success': True,
                        'source': 'redis_cache',
                        **data
                    })

            # Fallback : appel direct si pas de cache Redis
            if eurostat_connector:
                data = eurostat_connector.get_eu_dashboard()
                return jsonify({
                    'success': True,
                    'source': 'live',
                    **data
                })

            return jsonify({'success': False, 'error': 'Eurostat non initialisé'}), 503
        except Exception as e:
            logger.error(f"[EUROSTAT] Erreur dashboard: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/indicator/<indicator_id>')
    def get_indicator(indicator_id):
        """Récupère un indicateur Eurostat pour un pays (défaut: FR)."""
        try:
            if not eurostat_connector:
                return jsonify({'success': False, 'error': 'Eurostat non initialisé'}), 503

            country = request.args.get('country', 'FR')
            data = eurostat_connector.get_indicator_for_country(indicator_id, country)
            return jsonify(data)
        except Exception as e:
            logger.error(f"[EUROSTAT] Erreur indicator {indicator_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/compare')
    def compare_countries():
        """Compare un indicateur entre plusieurs pays.
        ?indicator=inflation&countries=FR,DE,IT,ES
        """
        try:
            if not eurostat_connector:
                return jsonify({'success': False, 'error': 'Eurostat non initialisé'}), 503

            indicator_id = request.args.get('indicator', 'gdp')
            countries_str = request.args.get('countries', 'FR,DE,IT,ES,EU27_2020')
            countries = [c.strip() for c in countries_str.split(',')]

            results = {}
            for country in countries:
                results[country] = eurostat_connector.get_indicator_for_country(
                    indicator_id, country)

            return jsonify({
                'success': True,
                'indicator': indicator_id,
                'countries': results
            })
        except Exception as e:
            logger.error(f"[EUROSTAT] Erreur compare: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/health')
    def health():
        """Vérifie la connectivité Eurostat."""
        try:
            if not eurostat_connector:
                return jsonify({'status': 'unavailable', 'reason': 'connector not initialized'})

            # Test rapide : un seul indicateur FR
            test = eurostat_connector.get_indicator('inflation')
            source = test.get('source', 'unknown') if test.get('success') else 'failed'
            return jsonify({
                'status': 'ok' if test.get('success') else 'degraded',
                'source': source,
                'period': test.get('period', '—'),
                'value': test.get('value'),
            })
        except Exception as e:
            return jsonify({'status': 'error', 'error': str(e)})

    logger.info("[OK] Routes Eurostat EU dashboard initialisées")
    return api_bp
