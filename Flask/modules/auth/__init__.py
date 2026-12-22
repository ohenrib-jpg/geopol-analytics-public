"""
Flask/modules/auth/__init__.py
Initialise Flask-Login + UserManager + blueprint auth dans le contexte GEOPOL.
"""

import logging
import os
import threading
import time
from datetime import datetime, timedelta
from flask_login import LoginManager, current_user

from .models import UserManager
from .routes import create_auth_blueprint
from .alerts_service import UserAlertsService
from .alerts_routes import create_alerts_blueprint
from .map_profiles_service import UserMapProfilesService
from .map_profiles_routes import create_map_profiles_blueprint
from .account_service import UserAccountService
from .security_service import AccountSecurityService

logger = logging.getLogger(__name__)


def init_auth(ctx):
    """
    Initialise le module d'authentification.

    Actions :
    1. Crée le UserManager (SQLite → table users)
    2. Configure Flask-Login (user_loader, session protection)
    3. Enregistre le blueprint /auth
    4. Injecte current_user dans tous les templates via context_processor

    Args:
        ctx: AppContext (ctx.app, ctx.db_manager)
    Returns:
        ctx mis à jour avec ctx.user_manager
    """
    logger.info("[AUTH] Initialisation du module authentification...")

    try:
        # 1. UserManager — PostgreSQL Phase 3 : partage db_manager si disponible
        from pathlib import Path as _Path
        _instance_dir = ctx.config.get('instance_dir', 'instance')
        if ctx.db_manager and ctx.db_manager.db_path is None:
            # PostgreSQL : utiliser le db_manager partagé
            user_manager = UserManager(db_manager=ctx.db_manager)
        else:
            # SQLite dev : utiliser la même DB ou users.db dédié
            db_path = (ctx.db_manager.db_path if ctx.db_manager else None) \
                      or str(_Path(_instance_dir) / 'users.db')
            user_manager = UserManager(db_path=db_path)
        ctx.user_manager = user_manager
        ctx.app.config['user_manager'] = user_manager

        # 1b. Auto-création super-admin si SUPERADMIN_EMAIL + SUPERADMIN_PASSWORD définis
        sa_email = os.getenv('SUPERADMIN_EMAIL', '').strip()
        sa_pass  = os.getenv('SUPERADMIN_PASSWORD', '').strip()
        if sa_email and sa_pass:
            existing = user_manager.get_by_email(sa_email)
            if not existing:
                user_manager.create(sa_email, sa_pass)
                logger.info("[AUTH] Compte super-admin créé : %s", sa_email)
            user_manager.promote_superadmin(sa_email)

        # 2. Flask-Login
        login_manager = LoginManager()
        login_manager.init_app(ctx.app)
        login_manager.session_protection = 'strong'

        # Cookies de session et de connexion : SameSite=Lax explicite (un site tiers ne peut pas déclencher d'écriture au nom
        # du visiteur connecté), jamais lisibles par JavaScript. `COOKIE_SECURE=1` (environnement du serveur, derrière HTTPS)
        # les réserve aux connexions chiffrées ; désactivé par défaut pour ne pas casser un essai en HTTP local.
        _secure = os.getenv('COOKIE_SECURE', '').strip().lower() in ('1', 'true', 'yes')
        _cfg = ctx.app.config
        for _name in ('SESSION', 'REMEMBER'):            # une valeur déjà posée par l'application n'est jamais affaiblie
            _cfg[f'{_name}_COOKIE_SAMESITE'] = _cfg.get(f'{_name}_COOKIE_SAMESITE') or 'Lax'
            _cfg[f'{_name}_COOKIE_HTTPONLY'] = True
            _cfg[f'{_name}_COOKIE_SECURE'] = bool(_cfg.get(f'{_name}_COOKIE_SECURE')) or _secure

        @login_manager.user_loader
        def load_user(user_id):
            return load_active_user(user_manager, user_id)

        # Pas de redirect — l'app est une SPA/dashboard : renvoyer 401 JSON
        @login_manager.unauthorized_handler
        def unauthorized():
            from flask import jsonify
            return jsonify({'error': 'Authentification requise', 'code': 'AUTH_REQUIRED'}), 401

        # 3. Blueprints (le blueprint /auth est enregistré après les services : il a besoin du service de compte)
        # 3b. Alertes utilisateur — même logique PostgreSQL/SQLite que UserManager
        if ctx.db_manager and ctx.db_manager.db_path is None:
            alerts_service = UserAlertsService(db_manager=ctx.db_manager)
        else:
            db_path = (ctx.db_manager.db_path if ctx.db_manager else None) \
                      or str(_Path(_instance_dir) / 'users.db')
            alerts_service = UserAlertsService(db_path=db_path)
        ctx.alerts_service = alerts_service
        ctx.app.config['alerts_service'] = alerts_service
        alerts_bp = create_alerts_blueprint(alerts_service)
        ctx.app.register_blueprint(alerts_bp)

        # 3b-bis. Profils de carte personnalisés (réservés aux comptes) — même base que les alertes
        if ctx.db_manager and ctx.db_manager.db_path is None:
            map_profiles = UserMapProfilesService(db_manager=ctx.db_manager)
        else:
            map_profiles = UserMapProfilesService(db_path=db_path)
        ctx.app.config['map_profiles_service'] = map_profiles
        ctx.app.register_blueprint(create_map_profiles_blueprint(map_profiles))

        # 3b-ter. Gestion du compte par son titulaire : mot de passe, export, suppression (services évalués à l'usage :
        # l'application pose les alertes économiques et la base principale après ce module)
        account_service = UserAccountService(
            user_manager, alerts_service, map_profiles,
            economic_alert_service=lambda: ctx.app.config.get('economic_alert_service'),
            db_manager_getter=lambda: ctx.db_manager)
        ctx.app.config['account_service'] = account_service
        # 3b-quater. Sécurité du compte (lot 4d) : mot de passe oublié, confirmation / changement d'adresse, déconnexion partout.
        # La clé secrète est lue à l'usage (elle peut être posée plus bas) ; les liens des e-mails portent PUBLIC_BASE_URL.
        security_service = AccountSecurityService(user_manager, secret_getter=lambda: ctx.app.secret_key)
        ctx.app.config['account_security_service'] = security_service
        auth_bp = create_auth_blueprint(user_manager, account_service, security_service)
        ctx.app.register_blueprint(auth_bp)

        # 3c/3d. Schedulers threads — uniquement dans le worker propriétaire du lock
        if ctx.app.config.get('_scheduler_lock_fd'):
            _start_alerts_scheduler(ctx, alerts_service, user_manager)
            _start_report_scheduler(ctx, alerts_service)
        else:
            logger.info("[AUTH] Schedulers ignorés (worker non-propriétaire du lock)")

        # 4. context_processor : injecte current_user + GEOPOL_USER dans les templates
        @ctx.app.context_processor
        def inject_auth():
            return {
                'current_user': current_user,
                'user_authenticated': current_user.is_authenticated,
                'is_superadmin': getattr(current_user, 'is_superadmin', False) if current_user.is_authenticated else False,
            }

        # SECRET_KEY obligatoire pour les sessions Flask-Login
        if not ctx.app.secret_key:
            import secrets
            ctx.app.secret_key = secrets.token_hex(32)
            logger.warning("[AUTH] SECRET_KEY générée aléatoirement — définir FLASK_SECRET_KEY en prod")

        logger.info("[AUTH] ✓ Module auth initialisé (/auth/register, /auth/login, /auth/logout, /auth/me, /auth/alerts)")

    except Exception as e:
        logger.error(f"[AUTH] Erreur initialisation: {e}")

    return ctx


def load_active_user(user_manager, user_id):
    """Utilisateur de la session, SEULEMENT s'il est actif ET si la session est de la bonne époque.

    - Un compte désactivé perd sa session et son cookie « se souvenir de moi » au prochain appel (avant : seule la route
      /auth/login contrôlait `is_active`).
    - L'identifiant de session est « <id>.<époque> » : changer le mot de passe ou « me déconnecter partout » incrémente l'époque
      du compte, et toute session ou cookie « se souvenir de moi » d'une autre époque cesse de valoir. Un identifiant sans
      époque (session ouverte avant la mise en service de ce mécanisme) vaut époque 0 : il reste valable jusqu'au premier
      changement."""
    try:
        ident, _, epoch = str(user_id).partition('.')
        user = user_manager.get_by_id(int(ident))
        session_epoch = int(epoch) if epoch != '' else 0
    except (TypeError, ValueError):
        return None
    if user is None or not user.is_active or session_epoch != user.auth_epoch:
        return None
    return user


def _start_report_scheduler(ctx, alerts_service: UserAlertsService):
    """
    Fil d'exécution (hors mode Celery) : envoie le rapport « Économique et stratégique » du tableau de bord aux abonnés
    (`sub_weekly`) entre 8 h 30 et 12 h UTC, une fois par jour. Même fonction d'envoi que la tâche Celery
    `geopol.auth.daily_report` (Flask/modules/auth/daily_report.py) : aucune génération ici.
    """
    def _loop():
        time.sleep(120)  # Laisser Flask finir son init
        last_sent_date = None  # Date du dernier envoi (format 'YYYY-MM-DD')

        while True:
            try:
                now = datetime.utcnow()
                today_str = now.strftime('%Y-%m-%d')
                if 8 <= now.hour < 12 and (now.hour, now.minute) >= (8, 30) and last_sent_date != today_str:
                    from Flask.modules.auth import daily_report as dr
                    from Flask.utils import mailer
                    result = dr.send_daily_report(alerts_service.get_report_subscribers(), mailer.mail_config())
                    if result['status'] in (dr.SENT, dr.NO_SUBSCRIBERS):
                        last_sent_date = today_str          # sinon (pas de rapport récent, SMTP absent) : nouvel essai au prochain passage
                    else:
                        logger.warning(f"[REPORT] rapport quotidien non envoyé : {result}")
            except Exception as e:
                logger.error(f"[REPORT] Scheduler loop: {e}")

            time.sleep(600)  # Vérifier toutes les 10 minutes

    t = threading.Thread(target=_loop, daemon=True, name='report-scheduler')
    t.start()
    logger.info("[AUTH] Scheduler rapport quotidien démarré (8h30 UTC)")


def _start_alerts_scheduler(ctx, alerts_service: UserAlertsService, user_manager):
    """Lance un thread daemon qui vérifie les alertes toutes les 30 minutes."""
    CHECK_INTERVAL = 30 * 60  # secondes

    def _get_email_service():
        """Construit un EmailService minimal depuis les variables d'env."""
        from Flask.modules.alerts.email_service import EmailService
        return EmailService(
            smtp_server = os.getenv('EMAIL_HOST', 'smtp.gmail.com'),
            smtp_port   = int(os.getenv('EMAIL_PORT', 587)),
            email       = os.getenv('EMAIL_ADDRESS', ''),
            password    = os.getenv('EMAIL_PASSWORD', ''),
        )

    def _loop():
        # Attendre 2 min au démarrage pour laisser Flask finir son init
        time.sleep(120)
        rss_db_path = os.path.join(ctx.config.get('instance_dir', 'instance'), 'rss_analyzer.db')
        rss_db_manager = getattr(ctx, 'db_manager', None)
        while True:
            try:
                if os.getenv('EMAIL_ADDRESS') and os.getenv('EMAIL_PASSWORD'):
                    email_svc = _get_email_service()
                    alerts_service.check_and_dispatch(rss_db_path, email_svc, user_manager, rss_db_manager=rss_db_manager)
                else:
                    logger.debug("[ALERTS] EMAIL_ADDRESS/EMAIL_PASSWORD non configurés — vérification ignorée")
            except Exception as e:
                logger.error(f"[ALERTS] Scheduler loop: {e}")
            time.sleep(CHECK_INTERVAL)

    t = threading.Thread(target=_loop, daemon=True, name='alerts-scheduler')
    t.start()
    logger.info("[AUTH] Scheduler alertes démarré (intervalle : 30 min)")
