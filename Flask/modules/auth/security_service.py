"""
Flask/modules/auth/security_service.py
Sécurité du compte (lot 4d, 7 octobre 2026) : mot de passe oublié, confirmation et changement d'adresse e-mail,
déconnexion de tous les appareils.

Principes :
  - AUCUNE fuite sur l'existence d'un compte : « mot de passe oublié » et « changer d'adresse » répondent pareil que
    l'adresse existe ou non (la différence n'est visible que dans la boîte e-mail de la personne concernée) ;
  - les liens sont des jetons signés à durée limitée (`tokens.py`), à usage unique par leur contenu ;
  - l'envoi d'e-mail est confié à un `send_email(to, subject, html, text)` : par défaut un fil d'exécution court qui n'allonge
    pas la réponse HTTP (et ne laisse pas deviner l'existence d'un compte au temps de réponse) ; les tests injectent le leur ;
  - une adresse non confirmée ne reçoit ni alerte ni rapport (voir `alerts_service`, `daily_report`, `auth_tasks`).
"""

import logging
import threading
from typing import Callable, Dict, Optional

from . import account_emails, tokens
from .account_service import MAX_PASSWORD_LEN, MIN_PASSWORD_LEN

logger = logging.getLogger(__name__)

MAX_EMAIL_LEN = 254


def _error(error: str, status: int, code: str) -> Dict:
    return {'ok': False, 'error': error, 'status': status, 'code': code}


def valid_email(email) -> bool:
    """Contrôle volontairement simple (la preuve, c'est le lien reçu) : une arobase, un domaine avec un point, pas d'espace."""
    if not isinstance(email, str) or not 3 <= len(email) <= MAX_EMAIL_LEN:
        return False
    local, _, domain = email.rpartition('@')
    return bool(local) and '.' in domain and not any(c.isspace() for c in email) and not domain.startswith('.') \
        and not domain.endswith('.') and '..' not in domain


def default_sender(mail_config_getter: Optional[Callable] = None) -> Callable:
    """Envoi en fil d'exécution (la requête HTTP n'attend pas le SMTP). Sans configuration SMTP : l'erreur est journalisée."""
    def _send(to, subject, html, text):
        try:
            from Flask.utils import mailer
            cfg = (mail_config_getter or mailer.mail_config)()
            if cfg is None:
                logger.error("[AUTH] e-mail de sécurité non envoyé : EMAIL_ADDRESS / EMAIL_PASSWORD absents de ce processus")
                return False
            ok = mailer.send_mail(cfg, to, subject, html=html, text=text)
            if not ok:
                logger.error("[AUTH] e-mail de sécurité : échec d'envoi (voir [MAIL] ci-dessus)")
            return ok
        except Exception as e:                                   # jamais d'exception dans un fil d'exécution orphelin
            logger.error(f"[AUTH] e-mail de sécurité : {e}")
            return False

    def send_email(to, subject, html, text):
        threading.Thread(target=_send, args=(to, subject, html, text), daemon=True, name='auth-mail').start()
        return True
    return send_email


class AccountSecurityService:
    def __init__(self, user_manager, secret_getter: Callable, send_email: Optional[Callable] = None,
                 base_url_getter: Optional[Callable] = None):
        """`secret_getter` : fonction sans argument rendant la clé secrète de l'application (lue à l'usage : elle est posée
        après l'initialisation de ce module). `send_email(to, subject, html, text)` : voir le docstring du module."""
        self.users = user_manager
        self._secret = secret_getter
        self._send = send_email or default_sender()
        if base_url_getter is None:
            from Flask.utils import mailer
            base_url_getter = mailer.public_base_url
        self._base_url = base_url_getter

    # ── Envoi ─────────────────────────────────────────────────

    def _mail(self, to: str, kind: str, lang, link: Optional[str] = None, new_email: Optional[str] = None) -> None:
        try:
            subject, html, text = account_emails.render(kind, lang, link=link, new_email=new_email)
            self._send(to, subject, html, text)
        except Exception as e:
            logger.error(f"[AUTH] e-mail « {kind} » non envoyé : {e}")

    def _link(self, path: str, token: str) -> str:
        return f"{self._base_url().rstrip('/')}{path}?token={token}"

    # ── Mot de passe oublié ───────────────────────────────────

    def request_password_reset(self, email, lang=None) -> Dict:
        """Toujours {'ok': True} : on ne dit pas si l'adresse a un compte. S'il existe et est actif, le lien est envoyé."""
        email = str(email or '').strip().lower()
        if valid_email(email):
            user = self.users.get_by_email(email)
            if user is not None and user.is_active:
                token = tokens.sign(self._secret(), 'pwd-reset',
                                    {'u': user.id, 'e': user.email.lower(), 'f': tokens.fingerprint(user.password_hash)})
                self._mail(user.email, 'reset', lang, link=self._link('/reset-password', token))
            else:
                logger.info("[AUTH] demande de réinitialisation : aucune suite (adresse inconnue ou compte inactif)")
        return {'ok': True}

    def reset_password(self, token, new_password, lang=None) -> Dict:
        """Nouveau mot de passe à partir du lien reçu. Le lien meurt dès que le mot de passe change (empreinte du hachage)."""
        invalid = _error('Lien invalide ou expiré : refaites une demande', 400, 'TOKEN_INVALID')
        data = tokens.read(self._secret(), 'pwd-reset', token)
        if not data:
            return invalid
        user = self.users.get_by_id(data.get('u')) if isinstance(data.get('u'), int) else None
        if (user is None or not user.is_active or tokens.fingerprint(user.password_hash) != data.get('f')
                or user.email.lower() != data.get('e')):
            return invalid
        if not isinstance(new_password, str) or not new_password.strip():
            return _error('Nouveau mot de passe requis', 400, 'BAD_REQUEST')
        new_password = new_password.strip()
        if len(new_password) < MIN_PASSWORD_LEN:
            return _error(f'Mot de passe trop court ({MIN_PASSWORD_LEN} caractères min.)', 400, 'PASSWORD_TOO_SHORT')
        if len(new_password) > MAX_PASSWORD_LEN:
            return _error(f'Mot de passe trop long ({MAX_PASSWORD_LEN} caractères max.)', 400, 'PASSWORD_TOO_LONG')
        if not self.users.set_password(user.id, new_password):         # change aussi l'époque : toutes les sessions tombent
            return _error('Erreur base de données', 500, 'DB_ERROR')
        self.users.mark_email_verified(user.id, user.email)            # le lien est arrivé à cette adresse : elle est la sienne
        self._mail(user.email, 'password_changed', lang)
        logger.info(f"[AUTH] Mot de passe réinitialisé par lien : compte {user.id}")
        return {'ok': True}

    def notify_password_changed(self, user, lang=None) -> None:
        """Avis à l'adresse du compte après un changement de mot de passe fait depuis la page de compte."""
        self._mail(user.email, 'password_changed', lang)

    # ── Confirmation de l'adresse ─────────────────────────────

    def send_verification(self, user, lang=None) -> Dict:
        if user.email_verified:
            return {'ok': True, 'already': True}
        token = tokens.sign(self._secret(), 'verify-email', {'u': user.id, 'e': user.email.lower()})
        self._mail(user.email, 'verify', lang, link=self._link('/confirm-email', token))
        return {'ok': True, 'already': False}

    def request_email_change(self, user, password, new_email, lang=None) -> Dict:
        """Lien de confirmation envoyé à la NOUVELLE adresse. Réponse identique si elle est déjà prise (pas de fuite)."""
        if not isinstance(password, str) or not password.strip():
            return _error('Mot de passe requis', 400, 'PASSWORD_REQUIRED')
        if not user.check_password(password.strip()):
            return _error('Mot de passe incorrect', 403, 'WRONG_PASSWORD')
        new_email = str(new_email or '').strip().lower()
        if not valid_email(new_email):
            return _error('Adresse e-mail invalide', 400, 'EMAIL_INVALID')
        if new_email == user.email.lower():
            return _error("C'est déjà l'adresse de votre compte", 400, 'EMAIL_SAME')
        if self.users.get_by_email(new_email) is not None:
            logger.info(f"[AUTH] changement d'adresse demandé par {user.id} vers une adresse déjà utilisée : aucun e-mail envoyé")
        else:
            token = tokens.sign(self._secret(), 'change-email', {'u': user.id, 'old': user.email.lower(), 'new': new_email})
            self._mail(new_email, 'change', lang, link=self._link('/confirm-email', token))
        return {'ok': True}

    def confirm_email(self, token, lang=None) -> Dict:
        """Lien « confirmer mon adresse » OU « confirmer ma nouvelle adresse » (la page est la même)."""
        invalid = _error('Lien invalide ou expiré', 400, 'TOKEN_INVALID')
        data = tokens.read(self._secret(), 'verify-email', token)
        if data:
            user = self.users.get_by_id(data.get('u')) if isinstance(data.get('u'), int) else None
            if user is None or not user.is_active or user.email.lower() != data.get('e'):
                return invalid
            if not user.email_verified and not self.users.mark_email_verified(user.id, user.email):
                return _error('Erreur base de données', 500, 'DB_ERROR')
            return {'ok': True, 'kind': 'verified', 'email': user.email}
        data = tokens.read(self._secret(), 'change-email', token)
        if data and isinstance(data.get('u'), int) and isinstance(data.get('old'), str) and isinstance(data.get('new'), str):
            user = self.users.get_by_id(data['u'])
            if user is None or not user.is_active:
                return invalid
            result = self.users.change_email(user.id, data['old'], data['new'])
            if result == 'ok':
                self._mail(data['old'], 'changed_notice', lang, new_email=data['new'])      # l'ancienne adresse est prévenue
                logger.info(f"[AUTH] Adresse du compte {user.id} modifiée")
                return {'ok': True, 'kind': 'changed', 'email': data['new']}
            if result == 'taken':
                return _error("Cette adresse est utilisée entre-temps par un autre compte", 409, 'EMAIL_TAKEN')
            if result == 'error':
                return _error('Erreur base de données', 500, 'DB_ERROR')
        return invalid

    # ── Déconnexion de tous les appareils ─────────────────────

    def logout_everywhere(self, user) -> Dict:
        if not self.users.bump_auth_epoch(user.id):
            return _error('Erreur base de données', 500, 'DB_ERROR')
        logger.info(f"[AUTH] Déconnexion de tous les appareils : compte {user.id}")
        return {'ok': True}
