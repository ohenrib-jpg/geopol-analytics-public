"""
Routes API pour la gestion des clés API
"""

from flask import Blueprint, jsonify, request

from Flask.utils.access import superadmin_guard
import logging

logger = logging.getLogger(__name__)

# Blueprint
api_keys_bp = Blueprint('api_keys', __name__)
# Cles d'API des services (lecture masquee, ecriture, suppression) : super-admin
api_keys_bp.before_request(superadmin_guard)

# Manager (sera initialisé par la factory)
api_keys_manager = None


def init_api_keys_routes(app, db_manager):
    """Initialise les routes de gestion des clés API"""
    global api_keys_manager

    # Import avec gestion d'erreurs - essayer les deux formes
    try:
        from .api_keys_manager import get_api_keys_manager
    except (ImportError, ModuleNotFoundError):
        try:
            from api_keys_manager import get_api_keys_manager
        except (ImportError, ModuleNotFoundError) as e:
            logger.error(f"[ERROR] Impossible d'importer get_api_keys_manager: {e}")
            return

    api_keys_manager = get_api_keys_manager(db_manager)

    # Stocker le manager dans la config pour le Dev Assistant
    app.config['API_KEYS_MANAGER'] = api_keys_manager

    # Vérifier si le blueprint est déjà enregistré
    try:
        app.register_blueprint(api_keys_bp)
        logger.info("[OK] Routes API Keys initialisées")
    except AssertionError as e:
        if "View function mapping is overwriting" in str(e):
            logger.warning("[WARN] Routes API Keys déjà enregistrées")
        else:
            raise


# ============================================================================
# ROUTES CRUD
# ============================================================================

@api_keys_bp.route('/api/api-keys/services', methods=['GET'])
def get_supported_services():
    """Retourne la liste des services supportés"""
    try:
        services = api_keys_manager.get_supported_services()

        return jsonify({
            'success': True,
            'services': services,
            'count': len(services)
        }), 200

    except Exception as e:
        logger.error(f"[ERROR] Erreur get_supported_services: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys', methods=['GET'])
def list_api_keys():
    """Liste toutes les clés API configurées"""
    try:
        include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'

        keys = api_keys_manager.list_api_keys(include_inactive=include_inactive)

        return jsonify({
            'success': True,
            'api_keys': keys,
            'count': len(keys)
        }), 200

    except Exception as e:
        logger.error(f"[ERROR] Erreur list_api_keys: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/<service>', methods=['GET'])
def get_api_key_status(service: str):
    """Vérifie si une clé API est configurée (sans révéler la valeur)"""
    try:
        credentials = api_keys_manager.get_api_key(service)

        if credentials:
            # Masquer les valeurs sensibles
            masked = {}
            for key, value in credentials.items():
                if len(value) > 8:
                    masked[key] = value[:4] + '****' + value[-4:]
                else:
                    masked[key] = '****'

            return jsonify({
                'success': True,
                'service': service,
                'configured': True,
                'fields': list(credentials.keys()),
                'masked_values': masked
            }), 200
        else:
            return jsonify({
                'success': True,
                'service': service,
                'configured': False
            }), 200

    except Exception as e:
        logger.error(f"[ERROR] Erreur get_api_key_status: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/<service>', methods=['POST'])
def save_api_key(service: str):
    """Sauvegarde une clé API"""
    try:
        data = request.get_json()

        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400

        # Extraire les credentials
        credentials = {}
        for key, value in data.items():
            if key not in ['service']:  # Exclure les métadonnées
                credentials[key] = value

        # Sauvegarder
        success = api_keys_manager.save_api_key(service, credentials)

        if success:
            return jsonify({
                'success': True,
                'service': service,
                'message': f'API key for {service} saved successfully'
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': 'Failed to save API key'
            }), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur save_api_key: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/<service>', methods=['DELETE'])
def delete_api_key(service: str):
    """Supprime une clé API"""
    try:
        success = api_keys_manager.delete_api_key(service)

        if success:
            return jsonify({
                'success': True,
                'service': service,
                'message': f'API key for {service} deleted successfully'
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': 'Failed to delete API key'
            }), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur delete_api_key: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/<service>/toggle', methods=['POST'])
def toggle_api_key(service: str):
    """Active/désactive une clé API"""
    try:
        data = request.get_json()
        is_active = data.get('is_active', True)

        success = api_keys_manager.toggle_api_key(service, is_active)

        if success:
            status = "activated" if is_active else "deactivated"
            return jsonify({
                'success': True,
                'service': service,
                'is_active': is_active,
                'message': f'API key for {service} {status}'
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': 'Failed to toggle API key'
            }), 500

    except Exception as e:
        logger.error(f"[ERROR] Erreur toggle_api_key: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/<service>/test', methods=['POST'])
def test_api_key(service: str):
    """Teste une clé API"""
    try:
        result = api_keys_manager.test_api_key(service)

        status_code = 200 if result.get('success') else 400

        return jsonify(result), status_code

    except Exception as e:
        logger.error(f"[ERROR] Erreur test_api_key: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_keys_bp.route('/api/api-keys/health', methods=['GET'])
def health_check():
    """Health check du module API Keys"""
    try:
        return jsonify({
            'success': True,
            'status': 'healthy',
            'manager': api_keys_manager is not None
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'status': 'unhealthy',
            'error': str(e)
        }), 500


__all__ = ['api_keys_bp', 'init_api_keys_routes']
