"""
Tâches Celery — Rapport quotidien + Alertes utilisateur
Remplace les threads daemon dans modules/auth/__init__.py
"""

import os
import logging
from datetime import datetime
from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)


def _get_app():
    """Crée/récupère l'app Flask — utilise le cache partagé."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()


@celery_app.task(name='geopol.auth.daily_report', time_limit=300, soft_time_limit=270)
def daily_report():
    """
    Envoie aux abonnés (`sub_weekly`) le rapport « Économique et stratégique » du tableau de bord.

    Aucune génération ici : le rapport est produit par les tâches `ia-report-eco-strategique[-fr]` et lu dans
    instance/reports (voir Flask/modules/auth/daily_report.py) ; une seule lecture pour tous les abonnés, une seule fois
    par jour (verrou Redis), jamais un rapport de plus de 30 h. Beat : 8 h 30 UTC, après les rapports de 7 h 30 et 8 h.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.auth import daily_report as dr
            from Flask.utils import mailer

            alerts_service = app.config.get('alerts_service')
            if not alerts_service:
                # Repli : créer depuis db_manager (PostgreSQL-aware)
                from Flask.modules.auth.alerts_service import UserAlertsService
                db_manager = app.config.get('db_manager')
                if db_manager and db_manager.db_path is None:
                    alerts_service = UserAlertsService(db_manager=db_manager)
                else:
                    alerts_service = UserAlertsService(db_path=db_manager.db_path if db_manager else None)

            redis = None
            try:
                from Flask.utils.redis_cache import redis_conn
                redis = redis_conn()
            except Exception:
                pass
            key = lambda day: f'auth:daily_report:sent:{day}'
            claim = (lambda day: bool(redis.set(key(day), '1', nx=True, ex=172800))) if redis else None
            release = (lambda day: redis.delete(key(day))) if redis else None

            result = dr.send_daily_report(alerts_service.get_report_subscribers(), mailer.mail_config(),
                                          claim=claim, release=release)
            ok = result['status'] in (dr.SENT, dr.NO_SUBSCRIBERS, dr.ALREADY_SENT)
            (logger.info if ok else logger.warning)(f"[CELERY] daily_report : {result}")
            return {'success': ok, **result}

    except Exception as e:
        logger.error(f"[CELERY] Erreur daily_report: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='geopol.auth.check_alerts', bind=True, max_retries=1,
                 time_limit=300, soft_time_limit=270)
def check_alerts(self):
    """
    Vérifie et dispatche les alertes utilisateur.
    Remplace le thread alerts-scheduler (toutes les 30 min).
    """
    try:
        if not os.getenv('EMAIL_ADDRESS') or not os.getenv('EMAIL_PASSWORD'):
            # Sans identifiants SMTP, les alertes de mots-clés / zones ne sont même pas évaluées : le dire dans le journal
            logger.warning("[CELERY] check_alerts : EMAIL_ADDRESS / EMAIL_PASSWORD absents de l'environnement de ce worker, "
                           "alertes non évaluées")
            return {'success': False, 'message': 'Email non configuré'}

        app = _get_app()
        with app.app_context():
            alerts_service = app.config.get('alerts_service')
            user_manager = app.config.get('user_manager')
            if not alerts_service or not user_manager:
                return {'success': False, 'error': 'alerts_service ou user_manager non disponible'}

            from Flask.modules.alerts.email_service import EmailService
            email_svc = EmailService(
                smtp_server=os.getenv('EMAIL_HOST', 'smtp.gmail.com'),
                smtp_port=int(os.getenv('EMAIL_PORT', 587)),
                email=os.getenv('EMAIL_ADDRESS', ''),
                password=os.getenv('EMAIL_PASSWORD', ''),
            )

            db_manager = app.config.get('db_manager')
            rss_db_path = (db_manager.db_path or '') if db_manager else ''

            alerts_service.check_and_dispatch(rss_db_path, email_svc, user_manager, rss_db_manager=db_manager)
            logger.info("[OK] [CELERY] Alertes vérifiées et dispatchées")
            return {'success': True}

    except Exception as e:
        logger.error(f"[CELERY] Erreur check_alerts: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# Catalogue des indicateurs, lecture Redis et évaluation : Flask/economic/alert_pipeline.py (testé sans Redis ni SMTP).
# Alias conservés pour d'éventuels appelants.
from Flask.economic.alert_pipeline import (            # noqa: E402
    INDICATOR_SYMBOLS as _INDICATOR_CACHE_MAP,
    QUANT_INDICATORS as _QUANT_INDICATOR_MAP,
    resolve_value as _resolve_price_from_redis,
    run_check as _run_economic_alert_check,
)


def _economic_alert_mailer(app, email_svc):
    """Fabrique le `notify` de run_check : l'e-mail d'une alerte économique part au COMPTE propriétaire, et seulement
    s'il a coché « Recevoir les alertes par email » (MES ALERTES). Une alerte partagée héritée (sans propriétaire)
    n'envoie jamais d'e-mail : la configuration par e-mail n'existe plus dans le module économique."""
    alerts_service = app.config.get('alerts_service')
    user_manager = app.config.get('user_manager')

    def notify(alert, value, previous, triggered_id):
        if not (email_svc and alert.user_id and alerts_service and user_manager):
            return False
        if not alerts_service.get_mail_prefs(alert.user_id).get('sub_alerts'):
            return False
        user = user_manager.get_by_id(alert.user_id)
        if not (user and user.email and user.email_verified):          # adresse non confirmée : aucun e-mail
            return False
        return _send_economic_alert_email(email_svc, user.email, alert, value)
    return notify


@celery_app.task(name='geopol.auth.check_economic_price_alerts', time_limit=900, soft_time_limit=840)
def check_economic_price_alerts():
    """
    Évalue les alertes économiques (table economic_alerts) sur les valeurs pré-calculées dans Redis
    (flux:prices:yf:*, scores Quant Lab), enregistre les déclenchements (affichage) et envoie l'e-mail au
    compte propriétaire selon ses préférences. Cycle : toutes les 30 min.

    Le bilan complet est journalisé (statuts, alertes non évaluables) : « 0 déclenchée » doit toujours
    s'expliquer — c'est ce qui manquait quand aucune alerte ne partait et que personne ne savait pourquoi.
    """
    try:
        app = _get_app()
        with app.app_context():
            alert_svc = app.config.get('economic_alert_service')
            if not alert_svc:
                logger.warning("[CELERY] economic_alert_service non disponible")
                return {'success': False, 'error': 'economic_alert_service absent'}

            import redis as redis_lib
            redis_client = redis_lib.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379/0'),
                                              decode_responses=True)

            # Même service e-mail et mêmes variables que les alertes de compte (check_alerts) : EMAIL_ADDRESS /
            # EMAIL_PASSWORD / EMAIL_HOST / EMAIL_PORT
            email_svc = None
            if os.getenv('EMAIL_ADDRESS') and os.getenv('EMAIL_PASSWORD'):
                try:
                    from Flask.modules.alerts.email_service import EmailService
                    email_svc = EmailService(
                        smtp_server=os.getenv('EMAIL_HOST', 'smtp.gmail.com'),
                        smtp_port=int(os.getenv('EMAIL_PORT', 587)),
                        email=os.getenv('EMAIL_ADDRESS', ''),
                        password=os.getenv('EMAIL_PASSWORD', ''),
                    )
                except Exception as e:
                    logger.warning(f"[ALERTS] service e-mail indisponible : {e}")
            else:
                logger.warning("[ALERTS] EMAIL_ADDRESS / EMAIL_PASSWORD absents : aucun e-mail d'alerte ne partira")

            summary = _run_economic_alert_check(alert_svc, redis_client,
                                                notify=_economic_alert_mailer(app, email_svc), logger=logger)
            return {'success': True, **{k: summary[k] for k in ('checked', 'triggered', 'notified', 'statuses')}}

    except Exception as e:
        logger.error(f"[CELERY] Erreur check_economic_price_alerts: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


def _send_economic_alert_email(email_svc, to_email: str, alert, current_price: float) -> bool:
    """Envoie l'email de notification d'une alerte économique."""
    try:
        condition_labels = {
            '>': 'supérieure à', '<': 'inférieure à',
            'increase_pct': 'hausse de', 'decrease_pct': 'baisse de',
            'change_abs': 'variation absolue de', 'change_pct': 'variation de',
            'increase_abs': 'hausse absolue de', 'decrease_abs': 'baisse absolue de',
        }
        cond_label = condition_labels.get(alert.condition, alert.condition)
        import html as _html
        alert_name = _html.escape(str(alert.name))
        from Flask.utils.mailer import account_url
        account_link = account_url()
        now_str = datetime.utcnow().strftime('%d/%m/%Y à %H:%M UTC')

        body_html = f"""
<html><body style="font-family:sans-serif;background:#111;color:#ddd;padding:20px;">
  <div style="max-width:600px;margin:auto;background:#1a1a2e;border:1px solid #333;border-radius:8px;padding:24px;">
    <h2 style="color:#64b5f6;margin-top:0;">📈 Alerte Économique GEOPOL</h2>
    <p><strong>Alerte :</strong> {alert_name}</p>
    <p>L'indicateur <strong>{alert.indicator_id}</strong> ({alert.indicator_type}) est
       <strong>{cond_label} {alert.threshold}</strong>.</p>
    <p>Valeur actuelle : <strong style="color:#f87171;">{current_price:.2f}</strong>
       &nbsp;|&nbsp; Seuil : <strong>{alert.threshold}</strong></p>
    <p style="color:#aaa;font-size:12px;">Déclenchée le {now_str}</p>
    <hr style="border-color:#333;margin:20px 0;">
    <p style="font-size:11px;color:#555;">
      Vous recevez cet email car vous avez configuré cette alerte sur votre compte GEOPOL Analytics.
      Pour ne plus en recevoir : décochez « Recevoir les alertes par email » sur
      <a style="color:#64b5f6;" href="{account_link}">votre page Mon compte</a>.
    </p>
  </div>
</body></html>"""

        from Flask.utils.mailer import config_from_service, send_mail
        if not send_mail(config_from_service(email_svc), to_email, f"📈 Alerte GEOPOL : {str(alert.name)[:80]}", html=body_html):
            return False
        logger.info(f"[ALERTS] Email économique envoyé → {to_email}")
        return True
    except Exception as e:
        logger.error(f"[ALERTS] Erreur email économique → {to_email}: {e}")
        return False
