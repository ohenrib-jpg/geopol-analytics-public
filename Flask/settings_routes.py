# Flask/settings_routes.py
"""
Routes API pour la gestion des paramètres globaux
"""

from flask import Blueprint, request, jsonify
import logging

from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)

# Le mot de passe SMTP n'est jamais renvoye au navigateur
PASSWORD_MASK = '********'

def create_settings_blueprint(db_manager, settings_service):
    """
    Crée le blueprint pour les paramètres

    Args:
        db_manager: Gestionnaire de base de données
        settings_service: Service de gestion des paramètres

    Returns:
        Blueprint configuré
    """
    settings_bp = Blueprint('settings', __name__)

    @settings_bp.route('/api/settings', methods=['GET'])
    def get_settings():
        """
        Récupère tous les paramètres du système

        Returns:
            JSON: {
                'display': {...},
                'ml': {...},
                'email': {...}
            }
        """
        try:
            settings = settings_service.get_all_settings()
            email = settings.get('email') if isinstance(settings, dict) else None
            if isinstance(email, dict):
                from Flask.utils.access import is_superadmin
                if not is_superadmin():
                    # Adresse d'envoi, serveur SMTP et destinataires : réservés au super-administrateur (audit
                    # fonctionnel du 17/12/2026 ; ils étaient rendus à tout visiteur, seul le mot de passe masqué)
                    settings['email'] = {'enabled': bool(email.get('enabled'))}
                elif email.get('email_password'):
                    settings['email'] = dict(email, email_password=PASSWORD_MASK)

            return jsonify(settings), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération settings: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @settings_bp.route('/api/settings', methods=['POST'])
    @superadmin_required  # parametres globaux (serveur SMTP, destinataires des alertes...)
    def save_settings():
        """
        Sauvegarde les paramètres du système

        Body:
            {
                'display': {...},
                'ml': {...},
                'email': {...}
            }

        Returns:
            JSON: {'success': bool}
        """
        try:
            settings = request.get_json()

            if not settings:
                return jsonify({
                    'success': False,
                    'error': 'Aucun paramètre fourni'
                }), 400

            # Valider la structure
            if not isinstance(settings, dict):
                return jsonify({
                    'success': False,
                    'error': 'Format invalide'
                }), 400

            # Mot de passe vide ou masque : on garde celui enregistre (sauvegarde par
            # cle). Le tableau de bord n'affiche jamais le mot de passe, et un
            # enregistrement sans le ressaisir l'effacait.
            email = settings.get('email')
            if isinstance(email, dict) and email.get('email_password') in ('', PASSWORD_MASK, None):
                settings['email'] = {k: v for k, v in email.items() if k != 'email_password'}

            # Sauvegarder
            success = settings_service.save_settings(settings)

            if success:
                logger.info("[OK] Paramètres sauvegardés avec succès")
                return jsonify({
                    'success': True,
                    'message': 'Paramètres sauvegardés avec succès'
                }), 200
            else:
                return jsonify({
                    'success': False,
                    'error': 'Erreur lors de la sauvegarde'
                }), 500

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde settings: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @settings_bp.route('/api/settings/test-email', methods=['POST'])
    @superadmin_required  # connexion SMTP vers un serveur choisi par l'appelant
    def test_email_config():
        """
        Teste une configuration email

        Body:
            {
                'smtp_server': str,
                'smtp_port': int,
                'email_address': str,
                'email_password': str
            }

        Returns:
            JSON: {'success': bool, 'error': str (optionnel)}
        """
        try:
            config = request.get_json()

            if not config:
                return jsonify({
                    'success': False,
                    'error': 'Configuration manquante'
                }), 400

            # Valider les champs requis
            required_fields = ['smtp_server', 'smtp_port', 'email_address', 'email_password']
            for field in required_fields:
                if field not in config or not config[field]:
                    return jsonify({
                        'success': False,
                        'error': f'Champ requis manquant: {field}'
                    }), 400

            # Tester la connexion
            result = settings_service.test_email_connection(
                smtp_server=config['smtp_server'],
                smtp_port=int(config['smtp_port']),
                email_address=config['email_address'],
                email_password=config['email_password']
            )

            if result['success']:
                return jsonify(result), 200
            else:
                return jsonify(result), 400

        except Exception as e:
            logger.error(f"[ERROR] Erreur test email: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @settings_bp.route('/api/settings/email/status', methods=['GET'])
    def get_email_status():
        """
        Vérifie si les emails sont activés

        Returns:
            JSON: {'enabled': bool}
        """
        try:
            enabled = settings_service.is_email_enabled()

            return jsonify({
                'enabled': enabled
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur status email: {e}")
            return jsonify({
                'enabled': False,
                'error': str(e)
            }), 500

    @settings_bp.route('/api/settings/ml', methods=['GET'])
    def get_ml_config():
        """
        Récupère la configuration ML

        Returns:
            JSON: {'enabled': bool, 'confidence': float}
        """
        try:
            ml_config = settings_service.get_ml_config()

            return jsonify(ml_config), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur config ML: {e}")
            return jsonify({
                'enabled': True,
                'confidence': 0.7
            }), 200

    return settings_bp
