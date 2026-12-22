"""
Routes IA Configuration - Configuration avancée des providers IA
"""

import json
import logging
import traceback
from datetime import datetime
from flask import Blueprint, jsonify, request, Response

from Flask.utils.access import superadmin_guard
from io import BytesIO

from Flask.api_keys_manager import get_api_keys_manager
from Flask.database import DatabaseManager

logger = logging.getLogger(__name__)


def create_ia_config_routes_blueprint(ctx):
    """
    Cree le blueprint pour les routes de configuration IA

    Args:
        ctx: AppContext avec db_manager, ia_config_manager

    Returns:
        Blueprint configure
    """
    bp = Blueprint('ia_config_routes', __name__, url_prefix='/api/config/ia')
    # Fournisseurs IA, cles, preferences, export : super-admin
    bp.before_request(superadmin_guard)

    db_manager = ctx.db_manager
    ia_config_manager = ctx.ia_config_manager
    api_keys_manager = get_api_keys_manager(db_manager)

    @bp.route('/providers', methods=['GET'])
    def get_providers():
        """
        Retourne la liste des providers IA disponibles avec leur statut

        Returns:
            {
                "success": true,
                "providers": {
                    "openrouter": {
                        "name": "OpenRouter",
                        "enabled": true,
                        "status": "online",
                        "model": "claude-3-5-sonnet-20241022",
                        "config": {...},
                        "last_test": "2026-02-15T10:30:00"
                    },
                    ...
                },
                "preferences": {...},
                "timestamp": "2026-02-15T10:30:00"
            }
        """
        try:
            providers = {}
            all_configs = ia_config_manager.get_all_configs()

            for provider_name, provider_config in all_configs['providers'].items():
                # Valider la configuration du provider
                validation = ia_config_manager.validate_provider_config(provider_name)

                # Masquer les clés sensibles dans la config retournée
                safe_config = {}
                for k, v in provider_config.items():
                    if 'key' in k.lower() or 'secret' in k.lower() or 'token' in k.lower():
                        safe_config[k] = (v[:4] + '****' + v[-4:]) if v and len(str(v)) > 8 else ('****' if v else '')
                    else:
                        safe_config[k] = v

                providers[provider_name] = {
                    'name': provider_name.title(),
                    'enabled': provider_config.get('enabled', False),
                    'status': validation.get('config', {}).get('test_status', 'unknown'),
                    'model': provider_config.get('model', ''),
                    'config': safe_config,
                    'last_test': validation.get('config', {}).get('last_test', ''),
                    'valid': validation.get('valid', False),
                    'errors': validation.get('errors', []),
                    'warnings': validation.get('warnings', [])
                }

            return jsonify({
                'success': True,
                'providers': providers,
                'preferences': all_configs['preferences'],
                'performance': all_configs['performance'],
                'notification': all_configs['notification'],
                'debug': all_configs['debug'],
                'security': all_configs['security'],
                'cache': all_configs['cache'],
                'analytics': all_configs['analytics'],
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"Erreur get providers: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/<provider_name>', methods=['GET'])
    def get_provider(provider_name):
        """
        Retourne les details d'un provider specifique

        Args:
            provider_name (str): Nom du provider

        Returns:
            {
                "success": true,
                "provider": {...},
                "validation": {...}
            }
        """
        try:
            if provider_name not in ia_config_manager.get_all_configs()['providers']:
                return jsonify({
                    'success': False,
                    'error': f'Provider {provider_name} non reconnu'
                }), 404

            provider_config = ia_config_manager.get_all_configs()['providers'][provider_name]
            validation = ia_config_manager.validate_provider_config(provider_name)

            # Masquer les clés sensibles
            safe_config = {}
            for k, v in provider_config.items():
                if 'key' in k.lower() or 'secret' in k.lower() or 'token' in k.lower():
                    safe_config[k] = (v[:4] + '****' + v[-4:]) if v and len(str(v)) > 8 else ('****' if v else '')
                else:
                    safe_config[k] = v

            return jsonify({
                'success': True,
                'provider': {
                    'name': provider_name,
                    'config': safe_config,
                    'validation': validation
                }
            })

        except Exception as e:
            logger.error(f"Erreur get provider {provider_name}: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/test', methods=['POST'])
    def test_provider():
        """
        Teste la connexion a un provider IA

        Body:
            provider (str): Nom du provider

        Returns:
            {
                "success": true,
                "connected": true,
                "provider": "openrouter",
                "message": "Connecte avec succes",
                "response_time": 0.123,
                "model": "claude-3-5-sonnet-20241022"
            }
        """
        try:
            data = request.get_json()
            provider_name = data.get('provider')

            if not provider_name:
                return jsonify({
                    'success': False,
                    'error': 'Le parametre "provider" est requis'
                }), 400

            # Tester le provider
            test_result = ia_config_manager.test_provider_connection(provider_name)

            return jsonify({
                'success': True,
                'connected': test_result['connected'],
                'provider': provider_name,
                'message': test_result['message'],
                'response_time': test_result['response_time'],
                'model': test_result['model'],
                'version': test_result['version']
            })

        except Exception as e:
            logger.error(f"Erreur test provider: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/config', methods=['POST'])
    def save_provider_config():
        """
        Sauvegarde la configuration d'un provider IA

        Body:
            provider (str): Nom du provider
            config (object): Configuration a sauvegarder

        Returns:
            {
                "success": true,
                "message": "Configuration sauvegardee",
                "updated_fields": ["model", "temperature"]
            }
        """
        try:
            data = request.get_json()
            provider_name = data.get('provider')
            config = data.get('config', {})

            if not provider_name or not config:
                return jsonify({
                    'success': False,
                    'error': 'Les parametres "provider" et "config" sont requis'
                }), 400

            # Sauvegarder la configuration
            result = ia_config_manager.save_provider_config(provider_name, config)

            if result['success']:
                # Mettre a jour le statut
                ia_config_manager.update_provider_status(provider_name, {
                    'last_configured': datetime.now().isoformat()
                })

            return jsonify(result)

        except Exception as e:
            logger.error(f"Erreur sauvegarde config provider: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/preferences', methods=['GET'])
    def get_preferences():
        """
        Retourne les preferences globales IA

        Returns:
            {
                "success": true,
                "preferences": {...},
                "timestamp": "2026-02-15T10:30:00"
            }
        """
        try:
            all_configs = ia_config_manager.get_all_configs()
            return jsonify({
                'success': True,
                'preferences': all_configs['preferences'],
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"Erreur get preferences: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/preferences', methods=['POST'])
    def save_preferences():
        """
        Sauvegarde les preferences globales IA

        Body:
            preferences (object): Preferences a sauvegarder

        Returns:
            {
                "success": true,
                "message": "Preferences sauvegardees"
            }
        """
        try:
            data = request.get_json()
            preferences = data.get('preferences', {})

            if not preferences:
                return jsonify({
                    'success': False,
                    'error': 'Le parametre "preferences" est requis'
                }), 400

            # Sauvegarder les preferences
            result = ia_config_manager.save_global_preferences(preferences)

            return jsonify(result)

        except Exception as e:
            logger.error(f"Erreur sauvegarde preferences: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/enrichment/config', methods=['GET'])
    def get_enrichment_config():
        """
        Retourne la configuration IA utilisée pour l'enrichissement de contenu.
        Permet aux pipelines (RAG, CLI, archiviste) de lire la config Settings.

        Returns:
            {
                "success": true,
                "provider": "openrouter",
                "model": "deepseek/deepseek-r1:free",
                "temperature": 0.7,
                "max_tokens": 4096,
                "timeout": 30,
                "purpose": "content_enrichment"
            }
        """
        try:
            all_configs = ia_config_manager.get_all_configs()
            prefs = all_configs.get('preferences', {})
            active_provider = prefs.get('default_provider', 'openrouter')
            provider_data = all_configs.get('providers', {}).get(active_provider, {})

            return jsonify({
                'success': True,
                'provider': active_provider,
                'model': provider_data.get('model', ''),
                'temperature': provider_data.get('temperature', 0.7),
                'max_tokens': provider_data.get('max_tokens', 4096),
                'timeout': provider_data.get('timeout', 30),
                'purpose': 'content_enrichment'
            })

        except Exception as e:
            logger.error(f"Erreur get enrichment config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/performance/stats', methods=['GET'])
    def get_performance_stats():
        """
        Retourne les statistiques de performance

        Returns:
            {
                "success": true,
                "stats": {
                    "total_requests": 1234,
                    "avg_response_time": 0.456,
                    "requests_by_provider": {...},
                    "performance_trend": [...]
                }
            }
        """
        try:
            stats = ia_config_manager.get_performance_stats()
            return jsonify({
                'success': True,
                'stats': stats
            })

        except Exception as e:
            logger.error(f"Erreur get performance stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/usage/stats', methods=['GET'])
    def get_usage_stats():
        """
        Retourne les statistiques d'utilisation

        Returns:
            {
                "success": true,
                "stats": {
                    "total_requests": 1234,
                    "tokens_used": 567890,
                    "usage_by_provider": {...},
                    "daily_usage_trend": [...]
                }
            }
        """
        try:
            stats = ia_config_manager.get_usage_statistics()
            return jsonify({
                'success': True,
                'stats': stats
            })

        except Exception as e:
            logger.error(f"Erreur get usage stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/reset', methods=['POST'])
    def reset_to_defaults():
        """
        Reinitialise toutes les configurations aux valeurs par defaut

        Returns:
            {
                "success": true,
                "message": "Configuration reinitialisee",
                "reset_providers": ["openrouter", "anthropic"],
                "reset_preferences": true
            }
        """
        try:
            # Confirmer l'action
            confirm = request.args.get('confirm')
            if confirm != 'true':
                return jsonify({
                    'success': False,
                    'error': 'Action non confirmee. Ajoutez ?confirm=true'
                }), 400

            # Reinitialiser
            result = ia_config_manager.reset_to_defaults()
            return jsonify(result)

        except Exception as e:
            logger.error(f"Erreur reset to defaults: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/export', methods=['GET'])
    def export_config():
        """
        Exporte la configuration au format JSON

        Args:
            format (str): Format d'export (json, csv, xml)

        Returns:
            Configuration exportee
        """
        try:
            export_format = request.args.get('format', 'json')
            all_configs = ia_config_manager.get_all_configs()

            if export_format == 'json':
                return jsonify({
                    'success': True,
                    'config': all_configs,
                    'timestamp': datetime.now().isoformat()
                })

            elif export_format == 'csv':
                # Creer un CSV simple
                import csv
                from io import StringIO

                output = StringIO()
                writer = csv.writer(output)

                # Entetes
                writer.writerow(['Type', 'Nom', 'Valeur'])

                # Providers
                for provider_name, provider_config in all_configs['providers'].items():
                    writer.writerow(['Provider', provider_name, json.dumps(provider_config)])

                # Preferences
                writer.writerow(['Preferences', 'global', json.dumps(all_configs['preferences'])])

                # Autres configs
                for config_type, config_data in all_configs.items():
                    if config_type not in ['providers', 'preferences']:
                        writer.writerow([config_type.title(), 'global', json.dumps(config_data)])

                return Response(
                    output.getvalue(),
                    mimetype='text/csv',
                    headers={
                        'Content-Disposition': 'attachment; filename="ia_config_export.csv"'
                    }
                )

            else:
                return jsonify({
                    'success': False,
                    'error': f'Format {export_format} non supporte'
                }), 400

        except Exception as e:
            logger.error(f"Erreur export config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/test/all', methods=['POST'])
    def test_all_providers():
        """
        Teste tous les providers IA

        Returns:
            {
                "success": true,
                "results": {
                    "openrouter": {"connected": true, "message": "..."},
                    "anthropic": {"connected": true, "message": "..."}
                }
            }
        """
        try:
            results = {}
            providers = ia_config_manager.get_all_configs()['providers']

            for provider_name in providers.keys():
                try:
                    test_result = ia_config_manager.test_provider_connection(provider_name)
                    results[provider_name] = {
                        'connected': test_result['connected'],
                        'message': test_result['message'],
                        'response_time': test_result['response_time'],
                        'model': test_result['model']
                    }
                except Exception as e:
                    results[provider_name] = {
                        'connected': False,
                        'message': f'Erreur test: {str(e)}'
                    }

            return jsonify({
                'success': True,
                'results': results
            })

        except Exception as e:
            logger.error(f"Erreur test all providers: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/security/status', methods=['GET'])
    def get_security_status():
        """
        Retourne le statut de securite

        Returns:
            {
                "success": true,
                "security": {
                    "encryption_enabled": true,
                    "api_key_encryption": true,
                    "rate_limit_enabled": true,
                    "ip_whitelist": [...]
                }
            }
        """
        try:
            all_configs = ia_config_manager.get_all_configs()
            return jsonify({
                'success': True,
                'security': all_configs['security']
            })

        except Exception as e:
            logger.error(f"Erreur get security status: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/cache/status', methods=['GET'])
    def get_cache_status():
        """
        Retourne le statut du cache

        Returns:
            {
                "success": true,
                "cache": {
                    "enabled": true,
                    "redis_enabled": false,
                    "items_count": 123,
                    "memory_usage": "10 MB"
                }
            }
        """
        try:
            all_configs = ia_config_manager.get_all_configs()
            status = {
                'enabled': all_configs['cache']['enabled'],
                'redis_enabled': all_configs['cache']['redis_enabled'],
                'items_count': 0,
                'memory_usage': '0 B'
            }

            # Verifier le cache Redis si active
            if all_configs['cache']['redis_enabled'] and ia_config_manager.redis_client:
                try:
                    info = ia_config_manager.redis_client.info()
                    status['items_count'] = info.get('db0', {}).get('keys', 0)
                    status['memory_usage'] = f"{info.get('used_memory_human', '0 B')}"
                except Exception as e:
                    logger.warning(f"Erreur info Redis: {e}")

            return jsonify({
                'success': True,
                'cache': status
            })

        except Exception as e:
            logger.error(f"Erreur get cache status: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    logger.info("[OK] Blueprint ia_config_routes cree avec 15 routes")
    return bp