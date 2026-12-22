"""
Routes API pour l'intégration USGS Earthquake
"""

from flask import Blueprint, jsonify, request
import logging
import json
from datetime import datetime

logger = logging.getLogger(__name__)


from Flask.utils.redis_cache import redis_get as _eq_redis_get, redis_set as _eq_redis_set
from Flask.utils.access import superadmin_required

def create_earthquake_blueprint(earthquake_integration):
    """Crée le blueprint API pour Earthquakes"""

    bp = Blueprint('earthquake_api', __name__, url_prefix='/api/earthquakes')

    @bp.route('/health', methods=['GET'])
    def get_health():
        """Vérification de santé du service USGS"""
        try:
            status = earthquake_integration.get_health_status()
            return jsonify(status), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur health USGS: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/config', methods=['GET'])
    def get_config():
        """Récupère la configuration de la couche sismique"""
        try:
            config = earthquake_integration.get_layer_config()
            return jsonify({
                'success': True,
                'config': config,
                'timestamp': datetime.utcnow().isoformat()
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/config', methods=['POST'])
    @superadmin_required
    def update_config():
        """Met à jour la configuration de la couche"""
        try:
            data = request.get_json() or {}

            min_magnitude = data.get('min_magnitude')
            time_period = data.get('time_period')
            max_results = data.get('max_results')

            changed = earthquake_integration.update_layer_config(
                min_magnitude=min_magnitude,
                time_period=time_period,
                max_results=max_results
            )

            config = earthquake_integration.get_layer_config()

            return jsonify({
                'success': True,
                'changed': changed,
                'config': config,
                'message': 'Configuration mise à jour' if changed else 'Aucun changement'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur update config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/data', methods=['GET'])
    def get_earthquakes_data():
        """Récupère les données sismiques brutes — lit le cache Redis (alimenté par Celery toutes les heures).

        Audit fonctionnel du 18/12/2026, lot 5 : la date de l'instantané reste celle qu'il porte (l'heure courante la
        remplaçait quand elle manquait) ; un cache vide est un échec déclaré, pas « aucun séisme » (il répondait
        `success: True` avec une liste vide et un compte de 0).
        """
        cached = _eq_redis_get('map:earthquakes:geojson')
        if cached:
            features = cached.get('geojson', {}).get('features', [])
            earthquakes_data = [f.get('properties', {}) for f in features]
            return jsonify({
                'success': True,
                'earthquakes': earthquakes_data,
                'count': len(earthquakes_data),
                'source': 'cache',
                'timestamp': cached.get('timestamp'),
            }), 200
        return jsonify({
            'success': False, 'earthquakes': None, 'count': None,
            'status': 'warming', 'error': 'instantané des séismes non disponible (cache vide)',
        }), 503

    @bp.route('/geojson', methods=['GET'])
    def get_earthquakes_geojson():
        """Récupère les données sismiques en format GeoJSON"""
        try:
            # Récupérer les paramètres optionnels
            min_magnitude = request.args.get('min_magnitude', type=float)
            time_period = request.args.get('time_period', type=str)
            max_results = request.args.get('max_results', type=int)
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            # Redis-first pour les params par défaut (Celery alimente toutes les 30 min)
            default_params = (min_magnitude is None and time_period is None and max_results is None)
            if not force_refresh and default_params:
                cached = _eq_redis_get('map:earthquakes:geojson')
                if cached:
                    return jsonify(cached), 200

            # Mettre à jour la configuration si des paramètres spécifiques sont fournis
            if min_magnitude is not None or time_period is not None or max_results is not None:
                earthquake_integration.update_layer_config(
                    min_magnitude=min_magnitude,
                    time_period=time_period,
                    max_results=max_results
                )
                # Params custom : appel live acceptable (cas rare, action explicite utilisateur)
                geojson = earthquake_integration.generate_geojson()
                result = {
                    'success': True,
                    'geojson': geojson,
                    'count': len(geojson['features']),
                    'config': {
                        'min_magnitude': earthquake_integration.layer.min_magnitude,
                        'time_period': earthquake_integration.layer.time_period,
                        'max_results': earthquake_integration.layer.max_results
                    },
                    'timestamp': datetime.utcnow().isoformat()
                }
            else:
                # Params par défaut + cache froid — déclencher Celery UNE SEULE FOIS (verrou dedup)
                try:
                    import redis as _rlib
                    _r = _rlib.Redis(host='localhost', port=6379, db=0, decode_responses=True)
                    if _r.set('map:earthquakes:queued', '1', nx=True, ex=120):
                        from Flask.tasks.scheduled_tasks import fetch_earthquakes_snapshot
                        fetch_earthquakes_snapshot.apply_async(queue='celery')
                        logger.info("[EQ] Cache froid séismes — tâche Celery déclenchée (verrou 120s)")
                    else:
                        logger.debug("[EQ] séismes déjà en queue — skip (verrou actif)")
                except Exception as ce:
                    logger.warning(f"[EQ] Impossible de déclencher Celery earthquakes: {ce}")
                return jsonify({
                    'success': True,
                    'geojson': {'type': 'FeatureCollection', 'features': []},
                    'count': 0,
                    'status': 'warming',
                    'message': 'Données en cours de collecte — rechargez dans 30s',
                    'timestamp': datetime.utcnow().isoformat()
                }), 200
            return jsonify(result), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur GeoJSON séismes: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @bp.route('/statistics', methods=['GET'])
    def get_statistics():
        """Récupère les statistiques sur les séismes"""
        try:
            stats = earthquake_integration.get_statistics()

            return jsonify({
                'success': True,
                'statistics': stats,
                'timestamp': datetime.utcnow().isoformat()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur statistiques: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/toggle', methods=['POST'])
    def toggle_layer():
        """Active/désactive la couche sismique"""
        try:
            data = request.get_json() or {}
            visible = data.get('visible')

            success = earthquake_integration.toggle_layer(visible)

            return jsonify({
                'success': success,
                'visible': earthquake_integration.layer.visible,
                'message': f'Couche séismes {"activée" if earthquake_integration.layer.visible else "désactivée"}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur toggle: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/opacity', methods=['POST'])
    def set_opacity():
        """Modifie l'opacité de la couche"""
        try:
            data = request.get_json() or {}
            opacity = data.get('opacity')

            if opacity is None:
                return jsonify({
                    'success': False,
                    'error': 'Paramètre opacity requis'
                }), 400

            success = earthquake_integration.set_layer_opacity(float(opacity))

            return jsonify({
                'success': success,
                'opacity': earthquake_integration.layer.opacity,
                'message': f'Opacité mise à jour: {earthquake_integration.layer.opacity}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur opacité: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/cache/clear', methods=['POST'])
    @superadmin_required
    def clear_cache():
        """Vide le cache des données sismiques"""
        try:
            earthquake_integration.clear_cache()

            return jsonify({
                'success': True,
                'message': 'Cache séismes vidé',
                'timestamp': datetime.utcnow().isoformat()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur vidage cache: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    return bp
