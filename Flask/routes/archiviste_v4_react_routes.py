"""
Routes Flask pour l'interface React de l'Archiviste V4

Cette route fournit l'intégration entre le backend Flask existant
et le frontend React moderne avec visualisations temporelles avancées
et IA locale.
"""

from flask import Blueprint, render_template, jsonify, request
from flask import current_app
import logging
from datetime import datetime

# Importer les métriques Archiviste-v4
from ..archiviste_v4.core.archiviste_metrics import get_archiviste_metrics, PROMETHEUS_AVAILABLE

logger = logging.getLogger(__name__)

# Créer le blueprint
archiviste_v4_react_bp = Blueprint('archiviste_v4_react', __name__, 
                                  url_prefix='/archiviste-v4-react',
                                  template_folder='../../templates')

@archiviste_v4_react_bp.route('/')
def index():
    """Page d'accueil de l'interface React"""
    try:
        logger.info("[ARCHIVISTE-V4-REACT] Accès à l'interface React")
        return render_template('archiviste_v4_react.html')
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-REACT] Erreur affichage template: {e}")
        return jsonify({
            'success': False,
            'error': 'Template non disponible'
        }), 500

@archiviste_v4_react_bp.route('/api/health')
def health_check():
    """Health check pour l'interface React"""
    return jsonify({
        'status': 'ok',
        'service': 'archiviste_v4_react',
        'version': '1.0.0',
        'timestamp': datetime.now().isoformat(),
        'backend': {
            'flask': 'running',
            'database': 'connected',
            'archiviste_v4': 'available'
        },
        'frontend': {
            'react': 'ready',
            'build': 'production'
        }
    })

@archiviste_v4_react_bp.route('/api/config')
def get_frontend_config():
    """Configuration pour le frontend React"""
    return jsonify({
        'apiBaseUrl': '/archiviste-v4/api',
        'wsBaseUrl': 'ws://localhost:8080',  # URL du serveur WebSocket IA
        'features': {
            'timeline3d': True,
            'aiLocal': True,
            'memorySystem': True,
            'realTimeUpdates': True
        },
        'limits': {
            'maxResults': 100,
            'maxTokens': 4096,
            'timeout': 30000
        },
        'theme': {
            'primary': '#f59e0b',
            'dark': '#0f172a',
            'slate': '#1e293b'
        }
    })

@archiviste_v4_react_bp.route('/api/stats')
def get_frontend_stats():
    """Statistiques pour le dashboard React"""
    try:
        # Récupérer les stats depuis le service Archiviste V4
        _svc = current_app.config.get('archiviste_v4_service')
        if _svc:
            stats = _svc.get_memory_stats()
        else:
            stats = {
                'total_memories': 0,
                'avg_reuse': 0,
                'avg_enrichment': 0,
                'total_articles': 0
            }
        
        return jsonify({
            'success': True,
            'stats': stats,
            'frontend': {
                'react_version': '18.3.1',
                'build_time': datetime.now().isoformat(),
                'features_enabled': ['timeline3d', 'ai_local', 'memory_system']
            }
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-REACT] Erreur stats: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@archiviste_v4_react_bp.route('/api/compatibility')
def check_compatibility():
    """Vérification de compatibilité navigateur"""
    user_agent = request.headers.get('User-Agent', '')
    
    # Vérification des features nécessaires
    compatibility = {
        'es6_modules': 'noModule' not in user_agent,
        'fetch': 'fetch' in user_agent,
        'promises': 'Promise' in user_agent,
        'websockets': 'WebSocket' in user_agent,
        'localstorage': 'localStorage' in user_agent,
        'recommended': True
    }
    
    # Si navigateur ancien, marquer comme non recommandé
    if 'MSIE' in user_agent or 'Trident' in user_agent:
        compatibility['recommended'] = False
    
    return jsonify({
        'success': True,
        'compatibility': compatibility,
        'user_agent': user_agent
    })

@archiviste_v4_react_bp.route('/api/fallback')
def fallback_classic():
    """Redirection vers l'interface classique en cas de problème React"""
    logger.info("[ARCHIVISTE-V4-REACT] Fallback vers interface classique")
    return jsonify({
        'success': True,
        'message': 'Redirection vers interface classique',
        'redirect_url': '/archiviste-v4'
    })

# Routes pour le développement (optionnelles)
@archiviste_v4_react_bp.route('/dev')
def dev_mode():
    """Mode développement pour tester l'interface React"""
    if current_app.config.get('DEBUG'):
        return render_template('archiviste_v4_react.html')
    else:
        return jsonify({
            'success': False,
            'error': 'Mode développement désactivé'
        }), 403

@archiviste_v4_react_bp.route('/api/dev/config')
def dev_config():
    """Configuration développement"""
    if not current_app.config.get('DEBUG'):
        return jsonify({'error': 'Mode développement désactivé'}), 403
    
    return jsonify({
        'dev_mode': True,
        'api_base_url': 'http://localhost:3000/archiviste-v4/api',
        'ws_url': 'ws://localhost:8080',
        'hot_reload': True,
        'debug_info': {
            'flask_debug': current_app.config.get('DEBUG'),
            'environment': current_app.config.get('ENV', 'production')
        }
    })

# =========================================================================
# ENDPOINTS MÉTRIQUES ARCHIVISTE-V4
# =========================================================================

@archiviste_v4_react_bp.route('/api/metrics')
def get_archiviste_metrics():
    """Retourne les métriques Archiviste-v4 au format JSON"""
    try:
        metrics = get_archiviste_metrics()
        metrics_data = metrics.get_json_metrics()
        
        return jsonify({
            'success': True,
            'metrics': metrics_data,
            'prometheus_available': PROMETHEUS_AVAILABLE,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur métriques JSON: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@archiviste_v4_react_bp.route('/api/metrics/prometheus')
def get_prometheus_metrics():
    """Retourne les métriques au format Prometheus text"""
    if not PROMETHEUS_AVAILABLE:
        return jsonify({
            'success': False,
            'error': 'Prometheus client non installé'
        }), 503
    
    try:
        metrics = get_archiviste_metrics()
        prometheus_text = metrics.get_prometheus_text()
        
        return prometheus_text, 200, {
            'Content-Type': 'text/plain; charset=utf-8',
            'X-Prometheus-Version': '2.0.0'
        }
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur métriques Prometheus: {e}")
        return f"# Error: {e}\n", 500, {'Content-Type': 'text/plain'}

@archiviste_v4_react_bp.route('/api/metrics/health')
def get_archiviste_health():
    """Retourne le statut de santé des sources Archiviste-v4"""
    try:
        metrics = get_archiviste_metrics()
        health_status = metrics.get_health_status()
        
        return jsonify({
            'success': True,
            'health': health_status,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-HEALTH] Erreur santé: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@archiviste_v4_react_bp.route('/api/metrics/sources')
def get_source_metrics():
    """Retourne les métriques détaillées par source"""
    try:
        metrics = get_archiviste_metrics()
        metrics_data = metrics.get_json_metrics()
        
        return jsonify({
            'success': True,
            'sources': metrics_data.get('sources', {}),
            'total_sources': len(metrics_data.get('sources', {})),
            'active_sources': len([s for s in metrics_data.get('sources', {}).values() if s.get('total_requests', 0) > 0]),
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-SOURCES] Erreur métriques sources: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@archiviste_v4_react_bp.route('/api/metrics/reset', methods=['POST'])
def reset_archiviste_metrics():
    """Réinitialise les compteurs de métriques"""
    try:
        metrics = get_archiviste_metrics()
        metrics.reset()
        
        logger.info("[ARCHIVISTE-V4-METRICS] Compteurs réinitialisés")
        
        return jsonify({
            'success': True,
            'message': 'Compteurs Archiviste-v4 réinitialisés',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur réinitialisation: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@archiviste_v4_react_bp.route('/api/metrics/dashboard')
def get_metrics_dashboard():
    """Retourne les données pour le dashboard de monitoring"""
    try:
        metrics = get_archiviste_metrics()
        metrics_data = metrics.get_json_metrics()
        health_status = metrics.get_health_status()
        
        # Calculer les KPIs pour le dashboard
        sources = metrics_data.get('sources', {})
        
        dashboard_data = {
            'overview': {
                'total_requests': sum(s.get('total_requests', 0) for s in sources.values()),
                'total_errors': sum(s.get('total_errors', 0) for s in sources.values()),
                'avg_success_rate': sum(s.get('success_rate', 0) for s in sources.values()) / max(len(sources), 1),
                'avg_response_time': sum(s.get('avg_response_time', 0) for s in sources.values()) / max(len(sources), 1),
                'avg_relevance': sum(s.get('avg_relevance_score', 0) for s in sources.values()) / max(len(sources), 1),
                'uptime': metrics_data.get('uptime_s', 0)
            },
            'sources': sources,
            'health': health_status,
            'performance': {
                'prometheus_available': PROMETHEUS_AVAILABLE,
                'cache_size': metrics_data.get('gauges', {}).get('cache_size', 0),
                'memory_usage': metrics_data.get('gauges', {}).get('memory_usage', 0),
                'last_update': metrics_data.get('gauges', {}).get('last_update', 0)
            },
            'timestamp': datetime.now().isoformat()
        }
        
        return jsonify({
            'success': True,
            'dashboard': dashboard_data
        })
    except Exception as e:
        logger.error(f"[ARCHIVISTE-V4-DASHBOARD] Erreur dashboard: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

logger.info("[OK] Routes Archiviste V4 React enregistrées")