# Flask/geopol_data/settings_service.py
"""
Service de gestion des paramètres globaux du système GEOPOL
Stocke les configurations d'affichage, ML et email dans SQLite
"""

import logging
import json
from typing import Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

class SettingsService:
    """Service centralisé pour les paramètres globaux de l'application"""

    def __init__(self, db_manager):
        self.db_manager = db_manager
        self._init_database()
        logger.info("[OK] SettingsService initialisé")

    def _init_database(self):
        """Initialise la table des paramètres"""
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            # Table des paramètres globaux
            cur.execute("""
                CREATE TABLE IF NOT EXISTS global_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    setting_key TEXT NOT NULL,
                    setting_value TEXT,
                    setting_type TEXT DEFAULT 'string',
                    encrypted BOOLEAN DEFAULT 0,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(category, setting_key)
                )
            """)

            # Index pour performance
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_settings_category
                ON global_settings(category)
            """)

            conn.commit()
            conn.close()

            logger.info("[OK] Table global_settings initialisée")

        except Exception as e:
            logger.error(f"[ERROR] Erreur init BDD settings: {e}")

    def get_all_settings(self) -> Dict[str, Any]:
        """
        Récupère tous les paramètres organisés par catégorie

        Returns:
            dict: {
                'display': {...},
                'ml': {...},
                'email': {...}
            }
        """
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            cur.execute("""
                SELECT category, setting_key, setting_value, setting_type
                FROM global_settings
                ORDER BY category, setting_key
            """)

            settings = {
                'display': {},
                'ml': {},
                'email': {}
            }

            for row in cur.fetchall():
                category, key, value, value_type = row

                # Conversion du type
                if value_type == 'boolean':
                    value = value.lower() == 'true'
                elif value_type == 'integer':
                    value = int(value) if value else 0
                elif value_type == 'float':
                    value = float(value) if value else 0.0
                # sinon reste string

                if category in settings:
                    settings[category][key] = value

            conn.close()

            # Valeurs par défaut si vide
            if not settings['display']:
                settings['display'] = {
                    'show_alerts': True,
                    'show_international': True,
                    'show_detailed_table': True,
                    'theme': 'light'
                }

            if not settings['ml']:
                settings['ml'] = {
                    'enabled': True,
                    'confidence': 0.7
                }

            if not settings['email']:
                settings['email'] = {
                    'enabled': False,
                    'smtp_server': '',
                    'smtp_port': 587,
                    'email_address': '',
                    'default_recipients': ''
                }

            return settings

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération settings: {e}")
            return {'display': {}, 'ml': {}, 'email': {}}

    def save_settings(self, settings: Dict[str, Any]) -> bool:
        """
        Sauvegarde tous les paramètres

        Args:
            settings: Dictionnaire des paramètres par catégorie

        Returns:
            bool: True si succès
        """
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            timestamp = datetime.utcnow().isoformat()

            # Sauvegarder chaque catégorie
            for category, category_settings in settings.items():
                if category not in ['display', 'ml', 'email']:
                    continue

                for key, value in category_settings.items():
                    # Déterminer le type
                    if isinstance(value, bool):
                        value_str = 'true' if value else 'false'
                        value_type = 'boolean'
                    elif isinstance(value, int):
                        value_str = str(value)
                        value_type = 'integer'
                    elif isinstance(value, float):
                        value_str = str(value)
                        value_type = 'float'
                    else:
                        value_str = str(value)
                        value_type = 'string'

                    # Insert ou Update
                    cur.execute("""
                        INSERT INTO global_settings
                        (category, setting_key, setting_value, setting_type, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(category, setting_key) DO UPDATE SET
                            setting_value = excluded.setting_value,
                            setting_type = excluded.setting_type,
                            updated_at = excluded.updated_at
                    """, (category, key, value_str, value_type, timestamp))

            conn.commit()
            conn.close()

            logger.info("[OK] Paramètres sauvegardés")
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde settings: {e}")
            return False

    def get_email_config(self) -> Dict[str, Any]:
        """
        Récupère la configuration email (utilisée par les services d'alertes)

        Returns:
            dict: Configuration email ou None si désactivé
        """
        try:
            all_settings = self.get_all_settings()
            email_settings = all_settings.get('email', {})

            if not email_settings.get('enabled', False):
                return None

            return {
                'smtp_server': email_settings.get('smtp_server', ''),
                'smtp_port': email_settings.get('smtp_port', 587),
                'email_address': email_settings.get('email_address', ''),
                'email_password': email_settings.get('email_password', ''),
                'default_recipients': email_settings.get('default_recipients', '')
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération config email: {e}")
            return None

    def is_email_enabled(self) -> bool:
        """Vérifie si les notifications email sont activées"""
        try:
            all_settings = self.get_all_settings()
            return all_settings.get('email', {}).get('enabled', False)

        except Exception as e:
            logger.error(f"[ERROR] Erreur vérification email: {e}")
            return False

    def test_email_connection(self, smtp_server: str, smtp_port: int,
                             email_address: str, email_password: str) -> Dict[str, Any]:
        """
        Teste une configuration email

        Args:
            smtp_server: Serveur SMTP
            smtp_port: Port SMTP
            email_address: Adresse email
            email_password: Mot de passe

        Returns:
            dict: {'success': bool, 'error': str (optionnel)}
        """
        try:
            import smtplib
            from email.mime.text import MIMEText

            # Connexion au serveur SMTP
            server = smtplib.SMTP(smtp_server, smtp_port, timeout=10)
            server.starttls()
            server.login(email_address, email_password)

            # Envoyer un email de test à soi-même
            msg = MIMEText("""
            Ceci est un email de test automatique de GEOPOL Analytics.

            Votre configuration email fonctionne correctement !

            ---
            GEOPOL Analytics - Système de Surveillance Géopolitique
            """)

            msg['Subject'] = '[OK] Test de configuration email GEOPOL'
            msg['From'] = email_address
            msg['To'] = email_address

            server.sendmail(email_address, [email_address], msg.as_string())
            server.quit()

            logger.info(f"[OK] Test email réussi pour {email_address}")
            return {
                'success': True,
                'message': 'Configuration email valide. Un email de test a été envoyé.'
            }

        except smtplib.SMTPAuthenticationError as e:
            logger.error(f"[ERROR] Erreur authentification SMTP: {e}")
            return {
                'success': False,
                'error': 'Erreur d\'authentification. Vérifiez votre adresse email et votre mot de passe. Pour Gmail, utilisez un mot de passe d\'application.'
            }

        except smtplib.SMTPException as e:
            logger.error(f"[ERROR] Erreur SMTP: {e}")
            return {
                'success': False,
                'error': f'Erreur SMTP: {str(e)}'
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur test email: {e}")
            return {
                'success': False,
                'error': f'Erreur: {str(e)}'
            }

    def get_ml_config(self) -> Dict[str, Any]:
        """Récupère la configuration ML"""
        try:
            all_settings = self.get_all_settings()
            return all_settings.get('ml', {
                'enabled': True,
                'confidence': 0.7
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération config ML: {e}")
            return {'enabled': True, 'confidence': 0.7}

    def get_display_config(self) -> Dict[str, Any]:
        """Récupère la configuration d'affichage"""
        try:
            all_settings = self.get_all_settings()
            return all_settings.get('display', {
                'show_alerts': True,
                'show_international': True,
                'show_detailed_table': True,
                'theme': 'light'
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération config affichage: {e}")
            return {
                'show_alerts': True,
                'show_international': True,
                'show_detailed_table': True,
                'theme': 'light'
            }
