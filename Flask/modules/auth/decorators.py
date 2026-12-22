"""
Flask/modules/auth/decorators.py
Décorateur @require_registered : protège les routes aux utilisateurs connectés.
Retourne JSON 401 pour les appels API, ou JSON 403 pour les autres.
"""

from functools import wraps
from flask import jsonify
from flask_login import current_user


def require_registered(f):
    """
    Décorateur de protection de route.
    Utilisation :
        @bp.route('/api/protege')
        @require_registered
        def ma_route():
            ...
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({
                'error': 'Authentification requise',
                'code':  'AUTH_REQUIRED'
            }), 401
        return f(*args, **kwargs)
    return decorated
