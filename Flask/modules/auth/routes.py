"""
Flask/modules/auth/routes.py
Blueprint API authentification : register / login / logout / me
Toutes les routes retournent du JSON.
"""

import hashlib
import logging
from datetime import datetime
from flask import Blueprint, jsonify, request, session
from flask_login import login_user, logout_user, current_user, login_required
from Flask.utils.access import login_required_json, public_rate_limit

logger = logging.getLogger(__name__)

# Mots de passe erronés tolérés par (adresse IP, compte) sur la fenêtre (secondes)
LOGIN_FAILURES_MAX = 5
LOGIN_FAILURES_WINDOW = 900


# Opérations sensibles du compte : au plus N essais par compte et par heure (un mot de passe deviné à la chaîne, un export
# répété, une suppression tentée en boucle)
ACCOUNT_ACTION_LIMITS = {'auth_password': 10, 'auth_export': 5, 'auth_delete': 5,
                         'auth_verify': 3, 'auth_email': 5, 'auth_logout_all': 10}
ACCOUNT_ACTION_WINDOW = 3600


def _account_rate_limited(bucket):
    """None si l'action est permise ; sinon la réponse 429 (compteur par compte, sans Redis : permis)."""
    from Flask.utils.rate_limit import hit, remaining_ttl
    uid = str(current_user.id)               # l'identifiant du compte, pas celui de la session (qui porte l'époque)
    if hit(bucket, uid, ACCOUNT_ACTION_LIMITS[bucket], ACCOUNT_ACTION_WINDOW):
        return None
    wait = max(1, remaining_ttl(bucket, uid))
    resp = jsonify({'ok': False, 'code': 'RATE_LIMITED', 'retry_after': wait,
                    'error': f'Trop de tentatives : réessayez dans {-(-wait // 60)} min'})
    resp.status_code = 429
    resp.headers['Retry-After'] = str(wait)
    return resp


def _reply(result, ok_extra=None):
    """Réponse JSON d'un résultat de service : {'ok': True, …} ou {'ok': False, 'error', 'code'} + statut HTTP."""
    if not result['ok']:
        return jsonify({'ok': False, 'error': result['error'], 'code': result['code']}), result['status']
    out = {'ok': True}
    out.update(ok_extra or {})
    return jsonify(out)


def _reopen_session(user_manager):
    """Après un changement d'époque (mot de passe, « me déconnecter partout ») : l'appareil en cours reste connecté, tous
    les autres tombent. L'utilisateur est relu en base pour porter la NOUVELLE époque."""
    fresh = user_manager.get_by_id(current_user.id)
    if fresh is not None:
        login_user(fresh, remember=True)


def create_auth_blueprint(user_manager, account_service=None, security_service=None):
    """
    Crée le blueprint auth.
    Args:
        user_manager: instance UserManager
        account_service: UserAccountService (mot de passe, export, suppression) ; sans lui, ces routes n'existent pas
        security_service: AccountSecurityService (mot de passe oublié, confirmation / changement d'adresse, déconnexion
            de tous les appareils) ; sans lui, ces routes n'existent pas
    Returns:
        Blueprint Flask enregistrable sous /auth
    """
    bp = Blueprint('auth', __name__, url_prefix='/auth')

    # ── POST /auth/register ───────────────────────────────────
    @bp.route('/register', methods=['POST'])
    @public_rate_limit('auth_register', 40, 3600)
    def register():
        data = request.get_json(silent=True) or {}
        email    = (data.get('email')    or '').strip().lower()
        password = (data.get('password') or '').strip()

        if not email or not password:
            return jsonify({'error': 'Email et mot de passe requis'}), 400
        if len(password) < 8:
            return jsonify({'error': 'Mot de passe trop court (8 caractères min.)'}), 400
        if '@' not in email:
            return jsonify({'error': 'Email invalide'}), 400

        user = user_manager.create(email, password)
        if user is None:
            return jsonify({'error': 'Email déjà utilisé'}), 409

        login_user(user, remember=True)
        logger.info(f"[AUTH] Nouveau compte : {email}")
        if security_service is not None:
            security_service.send_verification(user, data.get('lang'))        # confirmation de l'adresse (n'empêche rien d'autre)
        return jsonify({'ok': True, 'user': user.to_dict()}), 201

    # ── POST /auth/login ──────────────────────────────────────
    @bp.route('/login', methods=['POST'])
    @public_rate_limit('auth_login', 60, 300)
    def login():
        data = request.get_json(silent=True) or {}
        email    = (data.get('email')    or '').strip().lower()
        password = (data.get('password') or '').strip()

        if not email or not password:
            return jsonify({'error': 'Email et mot de passe requis'}), 400

        # Échecs limités par (adresse, compte) : les connexions réussies d'une même
        # adresse partagée (établissement, entreprise) ne sont pas freinées
        from Flask.utils.rate_limit import client_ip, count, hit, remaining_ttl
        ip = client_ip()
        fail_key = f'{ip}|{email}' if ip not in ('127.0.0.1', '::1', 'unknown', '') else None
        if fail_key and count('auth_login_fail', fail_key) >= LOGIN_FAILURES_MAX:
            wait = max(60, remaining_ttl('auth_login_fail', fail_key))
            return jsonify({'error': f'Trop de tentatives : réessayez dans {-(-wait // 60)} min',
                            'code': 'RATE_LIMITED', 'retry_after': wait}), 429

        user = user_manager.get_by_email(email)
        if user is None or not user.check_password(password):
            if fail_key:
                hit('auth_login_fail', fail_key, LOGIN_FAILURES_MAX, LOGIN_FAILURES_WINDOW)
            return jsonify({'error': 'Email ou mot de passe incorrect'}), 401
        if not user.is_active:
            return jsonify({'error': 'Compte désactivé'}), 403

        login_user(user, remember=True)
        logger.info(f"[AUTH] Connexion : {email}")
        return jsonify({'ok': True, 'user': user.to_dict()})

    # ── POST /auth/logout ─────────────────────────────────────
    @bp.route('/logout', methods=['POST'])
    @public_rate_limit('auth_logout', 60, 60)
    def logout():
        if current_user.is_authenticated:
            logger.info(f"[AUTH] Déconnexion : {current_user.email}")
        logout_user()
        return jsonify({'ok': True})

    # ── GET /auth/me ──────────────────────────────────────────
    @bp.route('/me', methods=['GET'])
    def me():
        if not current_user.is_authenticated:
            return jsonify({'authenticated': False, 'user': None})
        user = current_user.to_dict()
        user['is_superadmin'] = bool(getattr(current_user, 'is_superadmin', False))
        return jsonify({'authenticated': True, 'user': user})

    # ── Mot de passe oublié et liens reçus par e-mail (visiteurs : aucune session requise) ─────
    if security_service is not None:
        @bp.route('/forgot-password', methods=['POST'])
        @public_rate_limit('auth_forgot', 10, 3600)
        def forgot_password():
            data = request.get_json(silent=True) or {}
            email = str(data.get('email') or '').strip().lower()
            # Au plus 3 messages par heure et par adresse : même réponse au-delà (pas de fuite, pas de bombardement d'une boîte)
            from Flask.utils.rate_limit import hit
            if email and hit('auth_forgot_email', hashlib.sha256(email.encode('utf-8')).hexdigest()[:24], 3, 3600):
                security_service.request_password_reset(email, data.get('lang'))
            return jsonify({'ok': True})

        @bp.route('/reset-password', methods=['POST'])
        @public_rate_limit('auth_reset', 20, 3600)
        def reset_password():
            data = request.get_json(silent=True) or {}
            return _reply(security_service.reset_password(data.get('token'), data.get('new_password'), data.get('lang')))

        @bp.route('/confirm-email', methods=['POST'])
        @public_rate_limit('auth_confirm', 30, 3600)
        def confirm_email():
            data = request.get_json(silent=True) or {}
            result = security_service.confirm_email(data.get('token'), data.get('lang'))
            return _reply(result, {'kind': result.get('kind'), 'email': result.get('email')})

    if account_service is None:
        return bp

    # ── POST /auth/password ───────────────────────────────────
    @bp.route('/password', methods=['POST'])
    @login_required_json
    def change_password():
        limited = _account_rate_limited('auth_password')
        if limited is not None:
            return limited
        data = request.get_json(silent=True) or {}
        result = account_service.change_password(current_user, data.get('current_password'), data.get('new_password'))
        if not result['ok']:
            return jsonify({'ok': False, 'error': result['error'], 'code': result['code']}), result['status']
        # Le nouveau mot de passe coupe toutes les AUTRES sessions (un mot de passe changé parce qu'il a fuité doit chasser
        # l'intrus) ; cet appareil reste connecté, et l'adresse du compte est prévenue
        try:
            _reopen_session(user_manager)
        except Exception as e:
            logger.warning(f"[AUTH] session non rouverte après changement de mot de passe : {e}")
        if security_service is not None:
            security_service.notify_password_changed(current_user, data.get('lang'))
        return jsonify({'ok': True})

    # ── GET /auth/export ──────────────────────────────────────
    @bp.route('/export', methods=['GET'])
    @login_required_json
    def export_data():
        limited = _account_rate_limited('auth_export')
        if limited is not None:
            return limited
        resp = jsonify(account_service.export_data(current_user))
        resp.headers['Content-Disposition'] = f'attachment; filename="geopol-export-{datetime.utcnow():%Y-%m-%d}.json"'
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    # ── DELETE /auth/account ──────────────────────────────────
    @bp.route('/account', methods=['DELETE'])
    @login_required_json
    def delete_account():
        limited = _account_rate_limited('auth_delete')
        if limited is not None:
            return limited
        data = request.get_json(silent=True) or {}
        result = account_service.delete_account(current_user, data.get('password'))
        if not result['ok']:
            return jsonify({'ok': False, 'error': result['error'], 'code': result['code']}), result['status']
        try:
            logout_user()                   # session et cookie « se souvenir de moi » : le compte n'existe plus
            session.clear()
        except Exception as e:              # le compte est DÉJÀ supprimé : un souci de session ne doit pas répondre « échec »
            logger.warning(f"[AUTH] fermeture de session après suppression : {e}")
        return jsonify({'ok': True, 'deleted': result['deleted'], 'warnings': result['warnings']})

    # ── Sécurité du compte connecté : confirmation d'adresse, changement d'adresse, déconnexion partout ─────
    if security_service is not None:
        @bp.route('/verify/resend', methods=['POST'])
        @login_required_json
        def resend_verification():
            limited = _account_rate_limited('auth_verify')
            if limited is not None:
                return limited
            data = request.get_json(silent=True) or {}
            result = security_service.send_verification(current_user, data.get('lang'))
            return _reply(result, {'already': result.get('already', False)})

        @bp.route('/email', methods=['POST'])
        @login_required_json
        def change_email():
            limited = _account_rate_limited('auth_email')
            if limited is not None:
                return limited
            data = request.get_json(silent=True) or {}
            return _reply(security_service.request_email_change(current_user, data.get('password'), data.get('new_email'),
                                                                data.get('lang')))

        @bp.route('/logout-all', methods=['POST'])
        @login_required_json
        def logout_all():
            limited = _account_rate_limited('auth_logout_all')
            if limited is not None:
                return limited
            result = security_service.logout_everywhere(current_user)
            if result['ok']:
                try:
                    _reopen_session(user_manager)
                except Exception as e:
                    logger.warning(f"[AUTH] session non rouverte après « me déconnecter partout » : {e}")
            return _reply(result)

    return bp
