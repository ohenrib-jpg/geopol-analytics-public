"""
Module Alerts/Archiviste
Page « Alertes » (qui renvoie vers MES ALERTES) et redirection de l'Archiviste.

Moteur d'alertes géopolitiques retiré (audit alertes, 7 octobre 2026) : liste en mémoire propre à chaque worker, aucun
producteur automatique, routes d'écriture ouvertes à tout compte (créer / résoudre / supprimer les alertes de TOUS), page
et widget qui lisaient des champs inexistants. Les alertes de compte vivent dans /auth/alerts (mots-clés, zones) et
/economic/api/alerts (indicateurs de marché) ; le fil « alertes » du tableau de bord lit Investo-Meter.
"""

import logging
import os
from flask import Blueprint
from Flask.context import AppContext

logger = logging.getLogger(__name__)

def init_alerts(ctx: AppContext) -> AppContext:
    """
    Initialise le module Alerts/Archiviste

    Actions:
    1. Créer les blueprints (page /alerts, archiviste)
    2. Les enregistrer sur l'application Flask
    3. Préparer l'EmailService (paramètres SMTP partagés par la vérification des alertes de compte)

    Args:
        ctx: AppContext avec db_manager et services déjà initialisés

    Returns:
        AppContext avec alerts_module initialisé
    """
    logger.info("[MODULE] Initialisation module Alerts/Archiviste...")

    try:
        from .routes import create_alerts_page_blueprint, create_archiviste_blueprint

        alerts_page_bp = create_alerts_page_blueprint(ctx)
        archiviste_bp = create_archiviste_blueprint(ctx)
        ctx.app.register_blueprint(alerts_page_bp)
        ctx.app.register_blueprint(archiviste_bp)

        # Initialiser EmailService (optionnel, si variables ENV disponibles)
        email_service = None
        try:
            from .email_service import EmailService

            smtp_server = os.getenv('SMTP_SERVER') or os.getenv('EMAIL_HOST', '')
            smtp_port = int(os.getenv('SMTP_PORT') or os.getenv('EMAIL_PORT', '587'))
            email_address = os.getenv('EMAIL_ADDRESS', '')
            email_password = os.getenv('EMAIL_PASSWORD', '')

            if smtp_server and email_address and email_password:
                email_service = EmailService(
                    smtp_server=smtp_server,
                    smtp_port=smtp_port,
                    email=email_address,
                    password=email_password
                )
                ctx.set_component('email_service', email_service)
                ctx.app.config['EMAIL_SERVICE'] = email_service
                logger.info("  ✓ EmailService initialisé")
            else:
                logger.warning("  [SKIP] EmailService: variables ENV manquantes (SMTP_SERVER, EMAIL_ADDRESS, EMAIL_PASSWORD)")
        except Exception as e:
            logger.warning(f"  [SKIP] EmailService: {e}")

        ctx.alerts_module = {
            'blueprints': [alerts_page_bp.name, archiviste_bp.name],
            'initialized': True,
            'alerts_page_bp': alerts_page_bp,
            'archiviste_bp': archiviste_bp,
            'email_service': email_service
        }

        logger.info("[OK] Module Alerts/Archiviste initialisé avec 2 blueprints (page /alerts → MES ALERTES, archiviste).")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module Alerts: {e}", exc_info=True)
        # Marquer le module comme non initialisé mais ne pas bloquer l'application
        ctx.alerts_module = {'initialized': False, 'error': str(e)}
        return ctx
