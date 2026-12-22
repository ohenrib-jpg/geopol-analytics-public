"""
Contrôles d'accès JSON légers pour les routes API (sans importer le module auth).

  @login_required_json   → 401 si non connecté
  @superadmin_required   → 401 si non connecté, 403 sans droits super-admin
  bp.before_request(superadmin_guard) → idem pour toutes les routes d'un blueprint
  @login_quota('job')    → connexion requise, puis quota horaire par utilisateur (429)
  @public_rate_limit('contact', 5, 3600) → route publique, limite par adresse IP (429)

Les décorateurs acceptent methods=(...) pour ne contrôler que certaines méthodes
d'une vue qui en sert plusieurs (le GET reste alors public) :
  @superadmin_required(methods=('PUT', 'DELETE'))

Les appels internes du serveur (DS_Agent, tâches) présentent le jeton de
Flask/utils/internal_token.py : ils passent tous ces contrôles.
"""

from functools import wraps

from flask import jsonify, request
from flask_login import current_user

# Quotas des routes coûteuses : (appels par utilisateur, fenêtre en secondes).
# Le super-admin et les appels internes n'y sont pas soumis.
QUOTAS = {
    'report': (10, 3600),   # générations LLM : rapports, analyses IA
    'job':    (10, 3600),   # traitements lourds ou de fond : lots, indexation, collectes, scans
    'query':  (60, 3600),   # calculs ponctuels : recherche, détection, cotations, rafraîchissements
}


def is_authenticated() -> bool:
    try:
        return bool(current_user.is_authenticated)
    except Exception:
        return False


def is_superadmin() -> bool:
    return is_authenticated() and bool(getattr(current_user, 'is_superadmin', False))


def _is_internal() -> bool:
    try:
        from Flask.utils.internal_token import is_internal_request
        return is_internal_request()
    except Exception:
        return False


def _unauthorized():
    return jsonify({'success': False, 'error': 'Connexion requise',
                    'code': 'AUTH_REQUIRED'}), 401


def _too_many(code, message, wait_s):
    resp = jsonify({'success': False, 'error': message, 'code': code, 'retry_after': wait_s})
    resp.status_code = 429
    resp.headers['Retry-After'] = str(wait_s)
    return resp


def _wait_label(seconds: int) -> str:
    return f'{-(-seconds // 60)} min' if seconds >= 120 else f'{seconds} s'


def _guarded(check, methods):
    """Décorateur qui renvoie la réponse de check() si elle n'est pas None."""
    only = None if methods is None else frozenset(m.upper() for m in methods)

    def deco(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if only is None or request.method in only:
                refused = check()
                if refused is not None:
                    return refused
            return f(*args, **kwargs)
        return decorated
    return deco


def _login_guard():
    if is_authenticated() or _is_internal():
        return None
    return _unauthorized()


def superadmin_guard():
    """Reponse 401 / 403, ou None si l'utilisateur est super-admin.
    A brancher en before_request d'un blueprint d'administration entier :
        bp.before_request(superadmin_guard)"""
    if _is_internal():
        return None
    if not is_authenticated():
        return _unauthorized()
    if not is_superadmin():
        return jsonify({'success': False, 'error': "Accès réservé à l'administrateur",
                        'code': 'FORBIDDEN'}), 403
    return None


def login_required_json(f=None, *, methods=None):
    deco = _guarded(_login_guard, methods)
    return deco(f) if f is not None else deco


def superadmin_required(f=None, *, methods=None):
    deco = _guarded(superadmin_guard, methods)
    return deco(f) if f is not None else deco


def login_quota(tier, *, methods=None):
    """Connexion requise, puis au plus QUOTAS[tier] appels par utilisateur sur la fenêtre."""
    limit, window = QUOTAS[tier]
    bucket = 'quota_' + tier

    def check():
        if _is_internal() or is_superadmin():
            return None
        if not is_authenticated():
            return _unauthorized()
        from Flask.utils.rate_limit import hit, remaining_ttl
        uid = str(current_user.id)
        if hit(bucket, uid, limit, window):
            return None
        wait = max(1, remaining_ttl(bucket, uid))
        return _too_many('QUOTA_EXCEEDED',
                         f'Quota atteint ({limit} par heure) : nouvel essai possible dans {_wait_label(wait)}',
                         wait)
    return _guarded(check, methods)


def public_rate_limit(bucket, limit, window_s, *, methods=None):
    """Route publique : au plus `limit` requêtes par adresse IP sur `window_s` secondes.
    Sans adresse client identifiable (en-têtes du proxy absents), aucune limite : un
    compteur commun à tous les visiteurs finirait par bloquer tout le monde."""
    key = 'rl_' + bucket

    def check():
        if _is_internal() or is_superadmin():
            return None
        from Flask.utils.rate_limit import client_ip, hit, remaining_ttl
        ip = client_ip()
        if ip in ('127.0.0.1', '::1', 'unknown', ''):
            return None
        if hit(key, ip, limit, window_s):
            return None
        wait = max(1, remaining_ttl(key, ip))
        return _too_many('RATE_LIMITED',
                         f'Trop de tentatives : réessayez dans {_wait_label(wait)}', wait)
    return _guarded(check, methods)
