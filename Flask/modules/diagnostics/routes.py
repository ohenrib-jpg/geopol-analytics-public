"""
Module Diagnostics - Routes de santé et monitoring
Regroupe les endpoints de health check dispersés dans le codebase
"""

from flask import Blueprint, jsonify, request
import time
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


def sanitize_for_json(obj):
    """
    Convertit un objet en format sérialisable en JSON.
    Remplace les objets non sérialisables par leur représentation en chaîne.
    """
    if isinstance(obj, dict):
        return {k: sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [sanitize_for_json(item) for item in obj]
    elif isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    else:
        # Objets non sérialisables (Blueprint, etc.)
        return str(obj)


def create_diagnostics_blueprint(
    api_monitor: Optional[Any] = None,
    sdr_service: Optional[Any] = None,
    satellite_module: Optional[Dict[str, Any]] = None,
    geo_analyzers: Optional[Dict[str, Any]] = None,
    ctx: Optional[Any] = None
) -> Blueprint:
    """
    Crée le blueprint Flask pour les diagnostics de santé

    Args:
        api_monitor: Instance d'APIMonitor (optionnel)
        sdr_service: Service SDR (optionnel)
        satellite_module: Dictionnaire avec infos du module satellite (optionnel)
        geo_analyzers: Dictionnaire des analyseurs géopolitiques (optionnel)
        ctx: AppContext (optionnel, pour accéder aux autres composants)

    Returns:
        Blueprint Flask configuré
    """
    bp = Blueprint('diagnostics', __name__, url_prefix='/api/diagnostics')

    # ============================================================
    # ROUTE: SANTÉ GLOBALE
    # ============================================================
    @bp.route('/health', methods=['GET'])
    def global_health():
        """
        Endpoint de santé global de l'application

        Retourne l'état de santé de tous les composants critiques
        """
        try:
            health_data = {
                'status': 'healthy',
                'timestamp': time.time(),
                'components': {},
                'overall_score': 1.0
            }

            # Vérifier les dépendances critiques
            checks = []

            # 1. Flask app
            if ctx and ctx.app:
                health_data['components']['flask'] = 'running'
                checks.append(True)
            else:
                health_data['components']['flask'] = 'error'
                checks.append(False)

            # 2. Database
            if ctx and hasattr(ctx, 'db_manager') and ctx.db_manager:
                health_data['components']['database'] = 'connected'
                checks.append(True)
            else:
                health_data['components']['database'] = 'disconnected'
                checks.append(False)

            # 3. API Monitor
            if api_monitor:
                health_data['components']['api_monitor'] = 'active'
                checks.append(True)
            else:
                health_data['components']['api_monitor'] = 'inactive'
                checks.append(False)

            # 4. SDR Service
            if sdr_service:
                health_data['components']['sdr'] = 'active'
                checks.append(True)
            else:
                health_data['components']['sdr'] = 'inactive'
                # SDR est optionnel, donc ne pas pénaliser
                checks.append(True)

            # 5. Satellite Module
            if satellite_module and satellite_module.get('initialized'):
                health_data['components']['satellite'] = 'active'
                checks.append(True)
            else:
                health_data['components']['satellite'] = 'inactive'
                # Satellite est optionnel
                checks.append(True)

            # 6. Geo Analyzers
            if geo_analyzers:
                geo_count = len(geo_analyzers)
                health_data['components']['geo_analyzers'] = f'{geo_count} active'
                checks.append(geo_count > 0)
            else:
                health_data['components']['geo_analyzers'] = 'inactive'
                checks.append(False)

            # Calcul du score global
            total_checks = len(checks)
            passed_checks = sum(checks)
            health_data['overall_score'] = round(passed_checks / total_checks, 2) if total_checks > 0 else 0

            # Déterminer le statut global
            if health_data['overall_score'] >= 0.8:
                health_data['status'] = 'healthy'
            elif health_data['overall_score'] >= 0.5:
                health_data['status'] = 'degraded'
            else:
                health_data['status'] = 'critical'

            return jsonify(health_data)

        except Exception as e:
            logger.error(f"Erreur dans global_health: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e),
                'timestamp': time.time()
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: STATUT DES MODULES
    # ============================================================
    @bp.route('/modules', methods=['GET'])
    def modules_status():
        """
        Retourne le statut détaillé de tous les modules
        """
        try:
            modules = {}

            # Parcourir le contexte pour trouver les modules
            if ctx:
                for attr_name in dir(ctx):
                    attr_value = getattr(ctx, attr_name)
                    if isinstance(attr_value, dict) and ('initialized' in attr_value or 'module' in attr_name):
                        modules[attr_name] = sanitize_for_json(attr_value)

            # Ajouter des informations supplémentaires
            result = {
                'total_modules': len(modules),
                'initialized_modules': sum(1 for m in modules.values() if isinstance(m, dict) and m.get('initialized')),
                'modules': modules,
                'timestamp': time.time()
            }

            return jsonify(result)

        except Exception as e:
            logger.error(f"Erreur dans modules_status: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: API MONITORING
    # ============================================================
    @bp.route('/api-monitor', methods=['GET'])
    def api_monitor_status():
        """
        Retourne les statistiques de monitoring des APIs
        """
        try:
            if not api_monitor:
                response = jsonify({
                    'status': 'unavailable',
                    'message': 'APIMonitor non initialisé'
                })
                response.status_code = 503
                return response

            # Récupérer les statistiques
            stats = {}
            for api_name, api_stats in api_monitor.stats.items():
                total = api_stats.get('success', 0) + api_stats.get('failure', 0) + api_stats.get('fallback', 0)
                if total > 0:
                    success_rate = round((api_stats.get('success', 0) / total) * 100, 1)
                    failure_rate = round((api_stats.get('failure', 0) / total) * 100, 1)
                    fallback_rate = round((api_stats.get('fallback', 0) / total) * 100, 1)
                else:
                    success_rate = failure_rate = fallback_rate = 0.0

                stats[api_name] = {
                    'total_requests': total,
                    'success_rate': success_rate,
                    'failure_rate': failure_rate,
                    'fallback_rate': fallback_rate,
                    'success_count': api_stats.get('success', 0),
                    'failure_count': api_stats.get('failure', 0),
                    'fallback_count': api_stats.get('fallback', 0)
                }

            return jsonify({
                'status': 'active',
                'apis': stats,
                'total_apis': len(stats),
                'timestamp': time.time()
            })

        except Exception as e:
            logger.error(f"Erreur dans api_monitor_status: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: SDR HEALTH
    # ============================================================
    @bp.route('/sdr-health', methods=['GET'])
    def sdr_health_status():
        """
        Retourne l'état de santé du module SDR
        """
        try:
            if not sdr_service:
                response = jsonify({
                    'status': 'unavailable',
                    'message': 'SDR service non disponible'
                })
                response.status_code = 503
                return response

            # Vérifier si le service a une méthode de santé
            if hasattr(sdr_service, 'get_health_status'):
                health = sdr_service.get_health_status()
                return jsonify({
                    'status': 'active',
                    'health': health,
                    'timestamp': time.time()
                })
            else:
                # Fallback: retourner un statut basique
                return jsonify({
                    'status': 'active',
                    'health': {'status': 'unknown', 'message': 'Service SDR présent mais sans méthode de santé'},
                    'timestamp': time.time()
                })

        except Exception as e:
            logger.error(f"Erreur dans sdr_health_status: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: SATELLITE HEALTH
    # ============================================================
    @bp.route('/satellite-health', methods=['GET'])
    def satellite_health_status():
        """
        Retourne l'état de santé du module Satellite
        """
        try:
            if not satellite_module or not satellite_module.get('initialized'):
                response = jsonify({
                    'status': 'unavailable',
                    'message': 'Module satellite non initialisé'
                })
                response.status_code = 503
                return response

            return jsonify({
                'status': 'active',
                'module': sanitize_for_json(satellite_module),
                'timestamp': time.time()
            })

        except Exception as e:
            logger.error(f"Erreur dans satellite_health_status: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: GEO HEALTH
    # ============================================================
    @bp.route('/geo-health', methods=['GET'])
    def geo_health_status():
        """
        Retourne l'état de santé des analyseurs géopolitiques
        """
        try:
            if not geo_analyzers or len(geo_analyzers) == 0:
                response = jsonify({
                    'status': 'unavailable',
                    'message': 'Aucun analyseur géopolitique disponible'
                })
                response.status_code = 503
                return response

            return jsonify({
                'status': 'active',
                'analyzers': list(geo_analyzers.keys()),
                'count': len(geo_analyzers),
                'timestamp': time.time()
            })

        except Exception as e:
            logger.error(f"Erreur dans geo_health_status: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: SYSTEM STATS (agrégée)
    # ============================================================
    @bp.route('/system-stats', methods=['GET'])
    def system_stats():
        """
        Retourne les statistiques système (CPU, mémoire, etc.)
        """
        try:
            import psutil
            import os

            # CPU
            cpu_percent = psutil.cpu_percent(interval=0.1)

            # Mémoire
            memory = psutil.virtual_memory()
            memory_used_gb = memory.used / (1024 ** 3)
            memory_total_gb = memory.total / (1024 ** 3)
            memory_percent = memory.percent

            # Processus Python actuel
            process = psutil.Process(os.getpid())
            process_memory_mb = process.memory_info().rss / (1024 ** 2)

            # Disque
            if os.name == 'nt':  # Windows
                disk = psutil.disk_usage('C:\\')
            else:  # Linux/Mac
                disk = psutil.disk_usage('/')
            disk_percent = disk.percent

            return jsonify({
                'status': 'success',
                'cpu': {
                    'percent': round(cpu_percent, 1),
                    'status': 'high' if cpu_percent > 80 else 'medium' if cpu_percent > 50 else 'low'
                },
                'memory': {
                    'used_gb': round(memory_used_gb, 2),
                    'total_gb': round(memory_total_gb, 2),
                    'percent': round(memory_percent, 1),
                    'process_mb': round(process_memory_mb, 1)
                },
                'disk': {
                    'percent': round(disk_percent, 1)
                },
                'timestamp': time.time()
            })

        except ImportError:
            response = jsonify({
                'status': 'unavailable',
                'message': 'psutil module not installed',
                'install': 'pip install psutil'
            })
            response.status_code = 503
            return response
        except Exception as e:
            logger.error(f"Erreur dans system_stats: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e)
            })
            response.status_code = 500
            return response

    # ============================================================
    # ROUTE: SUMMARY (agrégation complète)
    # ============================================================
    @bp.route('/summary', methods=['GET'])
    def diagnostics_summary():
        """
        Retourne un résumé complet de tous les diagnostics
        """
        try:
            summary = {
                'timestamp': time.time(),
                'health': {},
                'modules': {},
                'services': {},
                'system': {}
            }

            def _call_route(route_func):
                """Appelle une route et retourne les données JSON"""
                result = route_func()
                # Si c'est un tuple (response, status), extraire la response
                if isinstance(result, tuple):
                    result = result[0]
                # Si c'est une réponse Flask, récupérer le JSON
                if hasattr(result, 'get_json'):
                    return result.get_json()
                # Sinon, retourner tel quel
                return result

            # 1. Santé globale
            health_result = _call_route(global_health)
            summary['health'] = health_result

            # 2. Statut des modules
            modules_result = _call_route(modules_status)
            summary['modules'] = modules_result

            # 3. API Monitoring
            api_result = _call_route(api_monitor_status)
            summary['services']['api_monitor'] = api_result

            # 4. SDR Health
            sdr_result = _call_route(sdr_health_status)
            summary['services']['sdr'] = sdr_result

            # 5. Satellite Health
            satellite_result = _call_route(satellite_health_status)
            summary['services']['satellite'] = satellite_result

            # 6. Geo Health
            geo_result = _call_route(geo_health_status)
            summary['services']['geo_analyzers'] = geo_result

            # 7. System Stats
            system_result = _call_route(system_stats)
            summary['system'] = system_result

            # Calcul du statut global
            overall_status = health_result.get('status', 'unknown')
            summary['overall_status'] = overall_status

            return jsonify(summary)

        except Exception as e:
            logger.error(f"Erreur dans diagnostics_summary: {e}")
            response = jsonify({
                'status': 'error',
                'error': str(e),
                'timestamp': time.time()
            })
            response.status_code = 500
            return response

    return bp


def create_root_health_blueprint(ctx: Optional[Any] = None) -> Blueprint:
    """
    Blueprint pour la route /health au niveau racine.
    Alias rapide vers la même logique que /api/diagnostics/health.
    """
    bp = Blueprint('root_health', __name__)

    @bp.route('/health')
    def health():
        """Endpoint de santé rapide au niveau racine"""
        try:
            health_data = {
                'status': 'healthy',
                'timestamp': time.time(),
                'components': {},
                'overall_score': 1.0
            }

            checks = []

            # Flask
            health_data['components']['flask'] = 'running'
            checks.append(True)

            # Database
            if ctx and hasattr(ctx, 'db_manager') and ctx.db_manager:
                health_data['components']['database'] = 'connected'
                checks.append(True)
            else:
                health_data['components']['database'] = 'disconnected'
                checks.append(False)

            # Analyseurs
            if ctx and ctx.app:
                geo_count = sum(1 for k in ['geo_narrative_analyzer', 'entity_extractor',
                                            'sentiment_analyzer', 'theme_analyzer']
                               if ctx.app.config.get(k))
                if geo_count > 0:
                    health_data['components']['analyzers'] = f'{geo_count} active'
                    checks.append(True)
                else:
                    health_data['components']['analyzers'] = 'inactive'
                    checks.append(False)

            # Score global
            health_data['overall_score'] = round(sum(checks) / len(checks), 2) if checks else 0
            if health_data['overall_score'] < 0.5:
                health_data['status'] = 'critical'
            elif health_data['overall_score'] < 0.8:
                health_data['status'] = 'degraded'

            return jsonify(health_data)

        except Exception as e:
            logger.error(f"Erreur dans /health: {e}")
            return jsonify({'status': 'error', 'error': str(e), 'timestamp': time.time()}), 500

    return bp


def create_dev_blueprint() -> Blueprint:
    """
    Crée un blueprint pour les routes de développement (/dev/api)
    Utilisé par le frontend pour le logging et debugging
    """
    dev_bp = Blueprint('dev_api', __name__, url_prefix='/dev/api')

    # NOTE: /capture-errors est géré dans dev_routes.py (dev_assistant blueprint)
    # avec support du log fichier et analyse async via l'orchestrateur

    @dev_bp.route('/data-sources', methods=['GET'])
    def get_data_sources():
        """
        Liste les providers/connecteurs disponibles
        Utilisé par dev_console.js

        Returns:
            {
                "success": true,
                "providers": {
                    "economic": ["yfinance", "akshare", "worldbank"],
                    "social": ["nitter", "invidious"],
                    ...
                }
            }
        """
        try:
            providers = {
                'economic': ['yfinance', 'akshare', 'worldbank', 'fred', 'comtrade'],
                'social': ['nitter', 'invidious', 'hackernews'],
                'geopolitical': ['worldbank', 'acled', 'usgs'],
                'satellite': ['openmeteo'],
                'rss': ['rss_aggregator'],
                'ia': ['llama', 'phi', 'roberta']
            }

            return jsonify({
                'success': True,
                'providers': providers,
                'total_categories': len(providers),
                'total_providers': sum(len(v) for v in providers.values())
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_providers: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================
    # ROUTE: DEBUG ROUTES - Liste toutes les routes enregistrées
    # ============================================================

    @dev_bp.route('/debug/routes', methods=['GET'])
    def debug_routes():
        """
        Liste toutes les routes Flask enregistrées
        Utilisé pour le débogage et la vérification des endpoints

        Returns:
            {
                "success": true,
                "routes": [
                    {"endpoint": "...", "methods": [...], "rule": "..."},
                    ...
                ],
                "total_routes": 123
            }
        """
        try:
            # Récupérer toutes les routes depuis l'application Flask
            from flask import current_app
            routes = []
            for rule in current_app.url_map.iter_rules():
                if rule.endpoint != 'static':  # Exclure les routes statiques
                    routes.append({
                        'endpoint': rule.endpoint,
                        'methods': list(rule.methods),
                        'rule': str(rule),
                        'blueprint': getattr(rule, 'blueprint', None)
                    })

            return jsonify({
                'success': True,
                'routes': routes,
                'total_routes': len(routes),
                'timestamp': time.time()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur debug_routes: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    return dev_bp
