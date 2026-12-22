"""
Routes API pour les métriques de cache - Module Économique GEOPOL
Endpoint pour consulter les statistiques de performance du cache
Phase 3.3 - Optimisation du cache
"""
import logging
from flask import Blueprint, jsonify, request
from typing import Optional

logger = logging.getLogger(__name__)

# Blueprint API Cache
api_bp = Blueprint('api_cache', __name__)

# Référence au cache_manager (injectée à l'initialisation)
_cache_manager = None

def init_cache_api(cache_manager):
    """
    Initialise les routes API avec le CacheManager

    Args:
        cache_manager: Instance du CacheManager
    """
    global _cache_manager
    _cache_manager = cache_manager
    logger.info("[API_CACHE] API Cache initialisée")


@api_bp.route('/cache/metrics', methods=['GET'])
def get_cache_metrics():
    """
    GET /economic/api/cache/metrics

    Retourne les métriques de performance du cache

    Query params:
        - source: Filtrer par source (yfinance, eurostat, etc.)
        - type: Filtrer par type (index, commodity, etc.)
        - days: Nombre de jours à inclure (défaut: 7)

    Returns:
        {
            "success": true,
            "data": {
                "summary": [
                    {
                        "cache_source": "yfinance",
                        "cache_type": "index",
                        "total_hits": 1523,
                        "total_misses": 342,
                        "hit_rate_percent": 81.65,
                        "avg_response_time_ms": 12.5,
                        "total_size_mb": 2.34,
                        "total_entries": 156
                    }
                ],
                "daily_history": [
                    {
                        "date": "2026-01-16",
                        "cache_source": "yfinance",
                        "cache_type": "index",
                        "hits": 234,
                        "misses": 45,
                        "hit_rate": 83.87,
                        "avg_response_time_ms": 11.2
                    }
                ],
                "period_days": 7
            }
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        # Paramètres de requête
        cache_source = request.args.get('source')
        cache_type = request.args.get('type')
        days = int(request.args.get('days', 7))

        # Récupérer les métriques
        metrics = _cache_manager.get_metrics(
            cache_source=cache_source,
            cache_type=cache_type,
            days=days
        )

        return jsonify({
            'success': True,
            'data': metrics
        })

    except ValueError as e:
        return jsonify({
            'success': False,
            'error': f'Paramètre invalide: {e}'
        }), 400

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur récupération métriques: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/stats', methods=['GET'])
def get_cache_stats():
    """
    GET /economic/api/cache/stats

    Retourne les statistiques basiques du cache (ancien format)

    Returns:
        {
            "success": true,
            "data": {
                "total_entries": 523,
                "fresh_entries": 412,
                "stale_entries": 111,
                "by_source": {
                    "yfinance": 234,
                    "eurostat": 156
                },
                "by_type": {
                    "index": 178,
                    "commodity": 89
                }
            }
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        stats = _cache_manager.get_cache_stats()

        return jsonify({
            'success': True,
            'data': stats
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur récupération stats: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/health', methods=['GET'])
def cache_health():
    """
    GET /economic/api/cache/health

    Vérifie l'état du système de cache

    Returns:
        {
            "success": true,
            "status": "healthy",
            "metrics_enabled": true
        }
    """
    try:
        # Vérifier que le cache manager est disponible
        if not _cache_manager:
            return jsonify({
                'success': False,
                'status': 'unhealthy',
                'error': 'Cache manager non initialisé',
                'metrics_enabled': False
            }), 500

        # Tester un accès basique aux métriques
        metrics = _cache_manager.get_metrics(days=1)
        metrics_enabled = 'error' not in metrics

        return jsonify({
            'success': True,
            'status': 'healthy',
            'metrics_enabled': metrics_enabled
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur health check: {e}")
        return jsonify({
            'success': False,
            'status': 'unhealthy',
            'error': str(e),
            'metrics_enabled': False
        }), 500


# ========== ENDPOINTS D'INVALIDATION CACHE (Phase 3.3.3) ==========

@api_bp.route('/cache/invalidate', methods=['DELETE'])
def invalidate_cache_key():
    """
    DELETE /economic/api/cache/invalidate

    Invalide une entrée de cache spécifique

    Body JSON:
        {
            "cache_key": "yfinance_index_SPY"
        }

    Returns:
        {
            "success": true,
            "deleted": true,
            "cache_key": "yfinance_index_SPY"
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        data = request.get_json()
        if not data or 'cache_key' not in data:
            return jsonify({
                'success': False,
                'error': 'Paramètre "cache_key" manquant'
            }), 400

        cache_key = data['cache_key']
        deleted = _cache_manager.invalidate_cache(cache_key)

        return jsonify({
            'success': True,
            'deleted': deleted,
            'cache_key': cache_key
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur invalidation cache: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/invalidate/pattern', methods=['DELETE'])
def invalidate_cache_pattern():
    """
    DELETE /economic/api/cache/invalidate/pattern

    Invalide plusieurs entrées de cache correspondant à un pattern SQL LIKE

    Body JSON:
        {
            "pattern": "commodity_%"
        }

    Exemples de patterns:
        - "commodity_%": Toutes les commodités
        - "index_%": Tous les indices
        - "yfinance_index_%": Tous les indices yfinance
        - "%_GOLD": Toutes les clés se terminant par _GOLD
        - "%crypto%": Toutes les clés contenant "crypto"

    Returns:
        {
            "success": true,
            "deleted_count": 45,
            "by_source": {"yfinance": 30, "coingecko": 15},
            "by_type": {"commodity": 45},
            "keys_deleted": ["commodity_GOLD", "commodity_SILVER", ...]
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        data = request.get_json()
        if not data or 'pattern' not in data:
            return jsonify({
                'success': False,
                'error': 'Paramètre "pattern" manquant'
            }), 400

        pattern = data['pattern']
        result = _cache_manager.invalidate_by_pattern(pattern)

        return jsonify({
            'success': True,
            'pattern': pattern,
            **result
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur invalidation pattern: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/invalidate/source/<source>', methods=['DELETE'])
def invalidate_cache_source(source: str):
    """
    DELETE /economic/api/cache/invalidate/source/<source>

    Invalide toutes les entrées de cache d'une source donnée

    Exemples:
        DELETE /economic/api/cache/invalidate/source/yfinance
        DELETE /economic/api/cache/invalidate/source/eurostat
        DELETE /economic/api/cache/invalidate/source/coingecko

    Returns:
        {
            "success": true,
            "deleted_count": 234,
            "source": "yfinance",
            "by_type": {"index": 120, "commodity": 89, "crypto": 25},
            "keys_deleted": [...]
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        result = _cache_manager.invalidate_by_source(source)

        return jsonify({
            'success': True,
            'source': source,
            **result
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur invalidation source: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/invalidate/type/<data_type>', methods=['DELETE'])
def invalidate_cache_type(data_type: str):
    """
    DELETE /economic/api/cache/invalidate/type/<data_type>

    Invalide toutes les entrées de cache d'un type donné

    Exemples:
        DELETE /economic/api/cache/invalidate/type/index
        DELETE /economic/api/cache/invalidate/type/commodity
        DELETE /economic/api/cache/invalidate/type/crypto

    Returns:
        {
            "success": true,
            "deleted_count": 156,
            "type": "commodity",
            "by_source": {"yfinance": 89, "coingecko": 67},
            "keys_deleted": [...]
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        result = _cache_manager.invalidate_by_type(data_type)

        return jsonify({
            'success': True,
            'type': data_type,
            **result
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur invalidation type: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/cache/cleanup', methods=['POST'])
def cleanup_old_cache():
    """
    POST /economic/api/cache/cleanup

    Nettoie les entrées de cache anciennes

    Body JSON (optionnel):
        {
            "days": 30
        }

    Returns:
        {
            "success": true,
            "deleted_count": 89,
            "cutoff_days": 30
        }
    """
    if not _cache_manager:
        return jsonify({
            'success': False,
            'error': 'Cache manager non initialisé'
        }), 500

    try:
        data = request.get_json() or {}
        days = data.get('days', 30)

        if not isinstance(days, int) or days < 1:
            return jsonify({
                'success': False,
                'error': 'Paramètre "days" doit être un entier positif'
            }), 400

        deleted_count = _cache_manager.cleanup_old_cache(days=days)

        return jsonify({
            'success': True,
            'deleted_count': deleted_count,
            'cutoff_days': days
        })

    except Exception as e:
        logger.error(f"[API_CACHE] Erreur cleanup cache: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
