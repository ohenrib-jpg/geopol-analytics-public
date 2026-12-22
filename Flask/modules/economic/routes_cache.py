"""
Routes API pour le cache du module Économique.
"""
import logging
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)

def create_cache_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes du cache."""
    api_bp = Blueprint('api_cache', __name__, url_prefix='/api/cache')

    @api_bp.route('/metrics', methods=['GET'])
    def get_cache_metrics():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            stats = ctx.cache_manager.get_stats()
            return jsonify({'success': True, 'data': stats})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur récupération métriques: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stats', methods=['GET'])
    def get_cache_stats():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            stats = ctx.cache_manager.get_stats()
            return jsonify({'success': True, 'data': stats})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur récupération stats: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/health', methods=['GET'])
    def cache_health():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'status': 'unhealthy', 'error': 'Cache manager non initialisé'}), 503
        try:
            stats = ctx.cache_manager.get_stats()
            return jsonify({'success': True, 'status': 'healthy', 'cache_stats': stats})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur health check: {e}")
            return jsonify({'success': False, 'status': 'unhealthy', 'error': str(e)}), 500

    @api_bp.route('/invalidate', methods=['DELETE'])
    @superadmin_required
    def invalidate_cache_key():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            data = request.get_json()
            if not data or 'cache_key' not in data:
                return jsonify({'success': False, 'error': 'Paramètre "cache_key" manquant'}), 400
            cache_key = data['cache_key']
            # Parser la clé au format "source:identifier"
            parts = cache_key.split(':', 1)
            if len(parts) == 2:
                deleted = ctx.cache_manager.delete(parts[0], parts[1])
            else:
                deleted = ctx.cache_manager.delete(cache_key, cache_key)
            return jsonify({'success': True, 'deleted': deleted, 'cache_key': cache_key})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur invalidation cache: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/invalidate/pattern', methods=['DELETE'])
    @superadmin_required
    def invalidate_cache_pattern():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            data = request.get_json()
            if not data or 'pattern' not in data:
                return jsonify({'success': False, 'error': 'Paramètre "pattern" manquant'}), 400
            pattern = data['pattern']
            # Approximation : utiliser clear_source avec le pattern comme source
            deleted_count = ctx.cache_manager.clear_source(pattern)
            return jsonify({'success': True, 'pattern': pattern, 'deleted_count': deleted_count})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur invalidation pattern: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/invalidate/source/<source>', methods=['DELETE'])
    @superadmin_required
    def invalidate_cache_source(source: str):
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            deleted_count = ctx.cache_manager.clear_source(source)
            return jsonify({'success': True, 'source': source, 'deleted_count': deleted_count})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur invalidation source: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/invalidate/type/<data_type>', methods=['DELETE'])
    @superadmin_required
    def invalidate_cache_type(data_type: str):
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            deleted_count = ctx.cache_manager.clear_source(data_type)
            return jsonify({'success': True, 'type': data_type, 'deleted_count': deleted_count})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur invalidation type: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/cleanup', methods=['POST'])
    @superadmin_required
    def cleanup_old_cache():
        if not ctx.cache_manager:
            return jsonify({'success': False, 'error': 'Cache manager non initialisé'}), 503
        try:
            data = request.get_json() or {}
            days = data.get('days', 30)
            if not isinstance(days, int) or days < 1:
                return jsonify({'success': False, 'error': 'Paramètre "days" doit être un entier positif'}), 400
            deleted_count = ctx.cache_manager.cleanup_old(days=days)
            return jsonify({'success': True, 'deleted_count': deleted_count, 'cutoff_days': days})
        except Exception as e:
            logger.error(f"[API_CACHE] Erreur cleanup cache: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp
