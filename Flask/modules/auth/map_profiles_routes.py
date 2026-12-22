"""
Flask/modules/auth/map_profiles_routes.py
Profils de carte personnalisés (réservés aux comptes) — tous protégés par @require_registered.

  GET    /auth/map-profiles          -> profils du compte connecté
  POST   /auth/map-profiles          -> crée ou remplace (même nom) le profil {name, layers: [clés de couches]}
  DELETE /auth/map-profiles/<id>     -> supprime un profil du compte
"""

import logging
from flask import Blueprint, jsonify, request
from flask_login import current_user

from .decorators import require_registered
from .map_profiles_service import UserMapProfilesService, MAX_PROFILES_PER_USER, MAP_LAYER_KEYS

logger = logging.getLogger(__name__)


def create_map_profiles_blueprint(service: UserMapProfilesService) -> Blueprint:
    bp = Blueprint('user_map_profiles', __name__, url_prefix='/auth/map-profiles')

    @bp.route('', methods=['GET'])
    @require_registered
    def list_profiles():
        profiles = service.list_profiles(current_user.id)
        return jsonify({'ok': True, 'profiles': profiles, 'count': len(profiles),
                        'max': MAX_PROFILES_PER_USER, 'layers': list(MAP_LAYER_KEYS)})

    @bp.route('', methods=['POST'])
    @require_registered
    def save_profile():
        data = request.get_json(silent=True) or {}
        result = service.save_profile(current_user.id, data.get('name'), data.get('layers'))
        if not result['ok']:
            return jsonify({'ok': False, 'error': result['error']}), result.get('status', 400)
        return jsonify({'ok': True, 'profile': result['profile']}), (201 if result['created'] else 200)

    @bp.route('/<int:profile_id>', methods=['DELETE'])
    @require_registered
    def delete_profile(profile_id):
        if not service.delete_profile(current_user.id, profile_id):
            return jsonify({'ok': False, 'error': 'Profil introuvable'}), 404
        return jsonify({'ok': True})

    return bp
