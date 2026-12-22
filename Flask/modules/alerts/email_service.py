# Flask/geopol_data/email_service.py

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class EmailService:
    """
    Service d'envoi d'emails pour les alertes géopolitiques.

    IMPORTANT pour Gmail:
    - Vous devez utiliser un "App Password" (Mot de passe d'application) et non votre mot de passe Gmail normal
    - Activez la validation en 2 étapes sur votre compte Google: https://myaccount.google.com/security
    - Générez un mot de passe d'application: https://myaccount.google.com/apppasswords
    - Utilisez ce mot de passe d'application dans le fichier .env (EMAIL_PASSWORD)
    """
    def __init__(self, smtp_server: str, smtp_port: int, email: str, password: str):
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.email = email
        self.password = password
        self._test_connection_on_init = False  # Désactiver le test initial pour éviter les erreurs au démarrage

    def send_alert_email(self, to_email: str, alert_data: Dict[str, Any]):
        """Envoie une alerte par email"""
        try:
            msg = MIMEMultipart()
            msg['From'] = self.email
            msg['To'] = to_email
            msg['Subject'] = f"🚨 Alerte géopolitique : {alert_data['alert_name']}"

            # Sécuriser le formatage des valeurs qui peuvent être None
            actual_value = alert_data.get('actual_value')
            actual_value_str = f"{actual_value:.2f}" if actual_value is not None else "N/A"
            threshold = alert_data.get('threshold', 'N/A')

            body = f"""
            Bonjour,

            Une alerte a été déclenchée :

            🔔 Alerte : {alert_data.get('alert_name', 'N/A')}
            [GLOBAL] Pays : {alert_data.get('country_code', 'N/A')}
            [DATA] Indicateur : {alert_data.get('indicator', 'N/A')}
            [CHART] Valeur actuelle : {actual_value_str}
            [CHART_DOWN] Seuil : {threshold}

            Date : {alert_data.get('triggered_at', 'N/A')}

            ---
            GEOPOL Analytics
            """

            msg.attach(MIMEText(body, 'plain'))

            server = smtplib.SMTP(self.smtp_server, self.smtp_port)
            server.starttls()
            server.login(self.email, self.password)
            text = msg.as_string()
            server.sendmail(self.email, to_email, text)
            server.quit()

            logger.info(f"[OK] Email envoyé à {to_email}")
        except smtplib.SMTPAuthenticationError as e:
            logger.error(f"[ERROR] Erreur d'authentification email: {e}")
            logger.error("[WARN] CONSEIL: Pour Gmail, utilisez un 'App Password' (mot de passe d'application)")
            logger.error("   1. Activez la validation en 2 étapes: https://myaccount.google.com/security")
            logger.error("   2. Créez un mot de passe d'application: https://myaccount.google.com/apppasswords")
            logger.error("   3. Mettez à jour EMAIL_PASSWORD dans votre fichier .env")
        except Exception as e:
            logger.error(f"[ERROR] Erreur envoi email: {e}")
