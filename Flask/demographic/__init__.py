"""
Module Démographique - GEOPOL Analytics
Blueprint factory pour le module démographique

Structure modulaire basée sur le pattern du module économique
"""
import logging
from flask import Blueprint

logger = logging.getLogger(__name__)

def create_demographic_blueprint(db_manager):
    """
    Factory pour créer le blueprint du module démographique

    Args:
        db_manager: Instance du DatabaseManager

    Returns:
        Blueprint configuré pour le module démographique
    """
    logger.info("[DEMOGRAPHIC] Initialisation du module démographique...")

    # Création du blueprint principal
    demographic_bp = Blueprint('demographic', __name__, url_prefix='/demographic')

    try:
        # Import des services
        from .services.demographic_service import DemographicDataService
        from .services.oecd_service import OECDService
        from .services.eurostat_service import EurostatService
        from .services.worldbank_service import WorldBankService
        from .services.ecb_service import ECBService

        # Initialisation des services
        demographic_service = DemographicDataService(db_manager)
        logger.info("[DEMOGRAPHIC] DemographicDataService initialisé")

        oecd_service = OECDService(db_manager)
        logger.info("[DEMOGRAPHIC] OECDService initialisé")

        eurostat_service = EurostatService(db_manager)
        logger.info("[DEMOGRAPHIC] EurostatService initialisé")

        worldbank_service = WorldBankService(db_manager)
        logger.info("[DEMOGRAPHIC] WorldBankService initialisé")

        ecb_service = ECBService(db_manager)
        logger.info("[DEMOGRAPHIC] ECBService initialisé")

        # Import des routes
        from .routes import pages, api_data, api_sources, api_analysis

        # Injection des services dans les APIs
        api_data.init_service(demographic_service)
        api_sources.init_services(
            eurostat_service=eurostat_service,
            worldbank_service=worldbank_service,
            ecb_service=ecb_service,
            oecd_service=oecd_service
        )
        api_analysis.init_service(demographic_service)

        # Enregistrement des blueprints de routes
        demographic_bp.register_blueprint(pages.pages_bp)
        demographic_bp.register_blueprint(api_data.api_bp, url_prefix='/api')
        demographic_bp.register_blueprint(api_sources.api_bp, url_prefix='/api')
        demographic_bp.register_blueprint(api_analysis.api_bp, url_prefix='/api')

        logger.info("[DEMOGRAPHIC] Routes enregistrées:")
        logger.info("  - Pages: /demographic/")
        logger.info("  - API: /demographic/api/data/countries")
        logger.info("  - API: /demographic/api/data/indicators")
        logger.info("  - API: /demographic/api/data/country/<code>")
        logger.info("  - API: /demographic/api/sources/eurostat/<dataset>")
        logger.info("  - API: /demographic/api/sources/worldbank/<indicator>")
        logger.info("  - API: /demographic/api/sources/ecb/<flow_ref>")
        logger.info("  - API: /demographic/api/sources/oecd/<country>")
        logger.info("  - API: /demographic/api/analysis/comparison")
        logger.info("  - API: /demographic/api/analysis/trends")
        logger.info("  - API: /demographic/api/analysis/stats")

        # Configuration du contexte du blueprint
        @demographic_bp.before_request
        def before_request():
            """Hook avant chaque requête"""
            pass

        @demographic_bp.after_request
        def after_request(response):
            """Hook après chaque requête"""
            response.headers['X-Demographic-Module-Version'] = '2.0'
            return response

        logger.info("[DEMOGRAPHIC] Module démographique prêt!")

    except Exception as e:
        logger.error(f"[DEMOGRAPHIC] Erreur initialisation module: {e}")
        import traceback
        traceback.print_exc()
        raise

    return demographic_bp

# Export du factory
__all__ = ['create_demographic_blueprint']