"""
Module SDR (Software Defined Radio)
Gestion des fonctionnalités SDR et radio logicielle
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_sdr(ctx: AppContext) -> AppContext:
    """
    Initialise le module SDR

    Actions:
    1. Créer les services SDR
    2. Créer les blueprints SDR
    3. Enregistrer les routes sur l'application Flask
    4. Stocker les composants dans le contexte

    Args:
        ctx: AppContext avec db_manager déjà initialisé

    Returns:
        AppContext avec le module SDR initialisé
    """
    logger.info("[MODULE] Initialisation module SDR...")

    try:
        # Utiliser le nouveau module d'intégration SDR
        try:
            from Flask.sdr.integration import init_sdr as init_sdr_new

            logger.info("[OK] Import nouveau module d'intégration SDR")

            # Initialiser le module SDR
            success = init_sdr_new(ctx)

            if success:
                logger.info("[OK] Module SDR intégré avec succès (mode réel)")
            else:
                logger.warning("[WARN] Échec de l'intégration du module SDR")
                ctx.sdr_module = {'initialized': False, 'error': 'integration returned False'}
            return ctx

        except (ImportError, ModuleNotFoundError) as e:
            logger.warning(f"[WARN] Import nouveau module d'intégration non trouvé: {e}")

            # Fallback vers l'ancien module (archivé)
            try:
                from Flask.sdr_service import SDRService
                from Flask.sdr_routes import create_sdr_blueprint
                logger.info("[OK] Import ancien module SDR (backup)")

                # Création du service
                sdr_service = SDRService(ctx.db_manager)
                logger.info("[OK] Service SDR créé")

                # Création du blueprint
                sdr_bp = create_sdr_blueprint(ctx.db_manager, sdr_service)

                # Enregistrement
                if sdr_bp:
                    ctx.app.register_blueprint(sdr_bp)
                    ctx.app.config['SDR_SERVICE'] = sdr_service
                    logger.info("[OK] Module SDR enregistré avec succès")
                else:
                    logger.warning("[WARN] SDR blueprint non créé")

                # Stockage dans le contexte
                if sdr_service:
                    ctx.sdr_service = sdr_service
                    ctx.app.config['sdr_service'] = sdr_service

                ctx.sdr_module = {
                    'initialized': True,
                    'service': sdr_service is not None,
                    'blueprint': sdr_bp is not None,
                    'fallback': 'ancien_module',
                    'mode': 'backup'
                }

                logger.info("[OK] Module SDR initialisé avec ancien module")
                return ctx

            except (ImportError, ModuleNotFoundError) as e2:
                logger.warning(f"[WARN] Imports ancien module non trouvés: {e2}")

                # Fallback minimal
                from flask import Blueprint, jsonify

                sdr_bp = Blueprint('sdr_fallback', __name__, url_prefix='/sdr')

                @sdr_bp.route('/')
                def sdr_fallback():
                    return jsonify({
                        'status': 'fallback',
                        'message': 'Module SDR en mode fallback',
                        'error': 'Services non disponibles'
                    })

                @sdr_bp.route('/api/test')
                def sdr_fallback_test():
                    return jsonify({
                        'success': True,
                        'message': 'SDR fallback actif',
                        'version': '1.0-fallback'
                    })

                ctx.app.register_blueprint(sdr_bp)
                logger.info("[OK] Fallback SDR activé")

                # Stockage d'une référence dans le contexte
                ctx.sdr_module = {
                    'initialized': True,
                    'service': False,
                    'blueprint': True,
                    'fallback': 'minimal',
                    'mode': 'fallback'
                }

                logger.info("[OK] Module SDR initialisé en mode fallback")
                return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module SDR: {e}", exc_info=True)
        # On ne propage pas l'erreur pour ne pas bloquer le démarrage,
        # mais on marque le module comme non initialisé.
        ctx.sdr_module = {'initialized': False, 'error': str(e)}
        return ctx