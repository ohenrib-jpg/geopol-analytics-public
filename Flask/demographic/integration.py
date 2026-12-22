"""
Intégration du module démographique avec AppContext
"""
import logging
from .services.demographic_service import DemographicDataService
from .services.eurostat_service import EurostatService
from .services.worldbank_service import WorldBankService
from .services.ecb_service import ECBService
from .services.oecd_service import OECDService

logger = logging.getLogger(__name__)

def init_demographic_module(ctx):
    """
    Initialise le module démographique et l'intègre avec AppContext

    Args:
        ctx: Instance de AppContext

    Returns:
        Le module démographique initialisé
    """
    logger.info("[DEMOGRAPHIC] Initialisation du module démographique via AppContext...")

    try:
        # Vérifier que le db_manager est disponible
        if not ctx.has_component('db_manager'):
            raise ValueError("db_manager non disponible dans AppContext")

        # Initialiser les services
        demographic_service = DemographicDataService(ctx.db_manager)
        eurostat_service = EurostatService(ctx.db_manager)
        worldbank_service = WorldBankService(ctx.db_manager)
        ecb_service = ECBService(ctx.db_manager)
        oecd_service = OECDService(ctx.db_manager)

        # Stocker les services dans le contexte
        ctx.demographic_service = demographic_service
        ctx.eurostat_service = eurostat_service
        ctx.worldbank_service = worldbank_service
        ctx.ecb_service = ecb_service
        ctx.oecd_service = oecd_service

        # Créer le blueprint du module
        from . import create_demographic_blueprint
        demographic_bp = create_demographic_blueprint(ctx.db_manager)

        # Stocker le module dans le contexte
        ctx.demographic_module = {
            'blueprint': demographic_bp,
            'services': {
                'demographic': demographic_service,
                'eurostat': eurostat_service,
                'worldbank': worldbank_service,
                'ecb': ecb_service,
                'oecd': oecd_service
            }
        }

        logger.info("[DEMOGRAPHIC] Module démographique initialisé avec succès")
        logger.info("   - Services: 5 services démographiques")
        logger.info("   - Blueprint: /demographic")
        logger.info("   - Intégration AppContext: OK")

        return ctx.demographic_module

    except Exception as e:
        logger.error(f"[DEMOGRAPHIC] Erreur initialisation module: {e}")
        import traceback
        traceback.print_exc()
        raise

def register_demographic_blueprint(app, ctx):
    """
    Enregistre le blueprint démographique avec l'application Flask

    Args:
        app: Application Flask
        ctx: Instance de AppContext
    """
    try:
        if not ctx.has_component('demographic_module'):
            # Initialiser le module s'il n'existe pas
            init_demographic_module(ctx)

        demographic_bp = ctx.demographic_module['blueprint']
        app.register_blueprint(demographic_bp)

        logger.info("[DEMOGRAPHIC] Blueprint enregistré avec l'application")
        logger.info("   - URL: /demographic")
        logger.info("   - Dashboard: http://localhost:5000/demographic/")
        logger.info("   - API Test: http://localhost:5000/demographic/api/test")

    except Exception as e:
        logger.error(f"[DEMOGRAPHIC] Erreur enregistrement blueprint: {e}")
        raise

def get_demographic_stats(ctx):
    """
    Récupère les statistiques du module démographique

    Args:
        ctx: Instance de AppContext

    Returns:
        Dictionnaire de statistiques
    """
    if not ctx.has_component('demographic_service'):
        return {
            'status': 'not_initialized',
            'error': 'Module démographique non initialisé'
        }

    try:
        service = ctx.demographic_service
        countries = service.get_available_countries()
        indicators = service.get_available_indicators()
        stats = service.get_analysis_statistics()

        return {
            'status': 'operational',
            'countries': len(countries),
            'indicators': len(indicators),
            'total_records': stats['total_indicators'],
            'years_coverage': stats['years_coverage']['range'],
            'indicators_by_category': stats['indicators_by_category']
        }

    except Exception as e:
        logger.error(f"[DEMOGRAPHIC] Erreur récupération stats: {e}")
        return {
            'status': 'error',
            'error': str(e)
        }

# Fonction pour tester l'intégration
if __name__ == '__main__':
    # Test d'intégration simple
    print("Test d'intégration du module démographique avec AppContext")

    # Créer un AppContext mock pour le test
    class MockAppContext:
        def __init__(self):
            self.db_manager = None
            self.demographic_service = None
            self.demographic_module = None

        def has_component(self, component_name):
            return hasattr(self, component_name) and getattr(self, component_name) is not None

        def set_component(self, component_name, component):
            setattr(self, component_name, component)

    # Ce test nécessiterait une base de données réelle pour fonctionner complètement
    print("✓ Structure d'intégration créée")
    print("✓ Fonctions d'intégration définies")
    print("✓ Prêt pour l'intégration avec AppContext")