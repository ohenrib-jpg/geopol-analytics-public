"""
Module Satellite - Imagerie et Couches Satellite

Ce module fournit :
- Catalogue de couches reorganise par cas d'usage OSINT
- NASA GIBS WMTS avec navigation temporelle (11 couches, sans auth)
- NASA FIRMS feux actifs (WMS ou API avec MAP_KEY)
- EUMETView : points chauds Sentinel-3 SLSTR et MTG (WFS sans clé)
- Copernicus Dataspace (5 couches, avec credentials)
- Fonds de carte publics (OSM, ESRI, Google)
"""

import os
import logging
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_satellite(ctx: AppContext) -> AppContext:
    """
    Initialise le module Satellite.

    Actions:
    1. Instancie LayerCatalog, GIBSService, FIRMSService
    2. Cree et enregistre le blueprint principal (routes.py)
    3. Cree et enregistre les blueprints GIBS et FIRMS
    4. Initialise l'integration meteorologique
    5. Stockage dans le contexte
    """
    logger.info("[MODULE] Initialisation du module Satellite...")

    try:
        # --- Instancier les nouveaux services ---
        from .services.layer_catalog import LayerCatalog
        from .services.gibs_service import GIBSService, SharedStore
        from .services.firms_service import FIRMSService
        from .services.indices_service import IndicesService

        layer_catalog = LayerCatalog()
        gibs_service = GIBSService(store=SharedStore())   # début des séries lu une fois par jour, partagé (0.4)
        firms_service = FIRMSService(cache_manager=ctx.cache_manager)
        indices_service = IndicesService(layer_catalog=layer_catalog, cache_manager=ctx.cache_manager)

        logger.info(f"[SATELLITE] Catalogue: {len(layer_catalog.get_all_layers())} couches")
        logger.info(f"[SATELLITE] GIBS: {len(layer_catalog.get_gibs_products())} produits")
        logger.info(f"[SATELLITE] FIRMS: mode {firms_service.mode}")

        # --- EOS LandViewer : connecteur gardé, couches non listées ---
        # Ses cinq couches ne s'affichent pas dans le panneau (leur `requires_auth` les envoie sur le chemin
        # Copernicus) : une façade non branchée n'est pas montrée comme utilisable (Q16 de l'audit satellite,
        # 11/12/2026). Les brancher demanderait un quota tenu par le site, comme pour Copernicus.
        from .connectors.eos_connector import EOSConnector
        eos_connector = EOSConnector()
        logger.info("[SATELLITE] EOS: couches non listées (non branchées, Q16) ; clé %s",
                    'présente' if eos_connector.is_available() else 'absente')

        # --- Detection credentials Copernicus ---
        copernicus_client_id = (
            os.environ.get('COPERNICUS_CLIENT_ID') or
            ctx.config.get('api_keys', {}).get('copernicus_client_id') or
            ctx.app.config.get('COPERNICUS_CLIENT_ID')
        )
        copernicus_client_secret = (
            os.environ.get('COPERNICUS_CLIENT_SECRET') or
            ctx.config.get('api_keys', {}).get('copernicus_client_secret') or
            ctx.app.config.get('COPERNICUS_CLIENT_SECRET')
        )

        copernicus_credentials = None
        advanced_enabled = False
        if copernicus_client_id and copernicus_client_secret:
            copernicus_credentials = {
                'client_id': copernicus_client_id,
                'client_secret': copernicus_client_secret
            }
            advanced_enabled = True

        # --- Service d'acquisition d'images satellite (Copernicus + fallback) ---
        from .services.image_acquisition_service import ImageAcquisitionService
        image_acquisition_service = ImageAcquisitionService(
            copernicus_credentials=copernicus_credentials
        )

        # --- ESA WorldCover : adresse des tuiles vérifiée sur le Planetary Computer (audit satellite 0.7) ---
        from .services.worldcover_service import WorldCoverService
        worldcover_service = WorldCoverService()

        # --- Blueprint principal (routes.py) ---
        from .routes import create_satellite_blueprint

        satellite_bp = create_satellite_blueprint(
            ctx,
            copernicus_credentials=copernicus_credentials,
            layer_catalog=layer_catalog,
            gibs_service=gibs_service,
            firms_service=firms_service,
            indices_service=indices_service,
            image_acquisition_service=image_acquisition_service,
            worldcover_service=worldcover_service
        )
        ctx.app.register_blueprint(satellite_bp)

        # --- Blueprint GIBS (routes_gibs.py) ---
        from .routes_gibs import create_gibs_blueprint
        gibs_bp = create_gibs_blueprint(gibs_service, layer_catalog)
        ctx.app.register_blueprint(gibs_bp)

        # --- Blueprint FIRMS (routes_firms.py) ---
        from .routes_firms import create_firms_blueprint
        firms_bp = create_firms_blueprint(firms_service)
        ctx.app.register_blueprint(firms_bp)

        # --- Blueprint EUMETView (routes_eumetview.py) : points chauds Sentinel-3 SLSTR et MTG, sans clé (audit, 0.9) ---
        from .services.eumetview_frp_service import EUMETViewFRPService
        from .routes_eumetview import create_eumetview_blueprint
        eumetview_service = EUMETViewFRPService()
        ctx.app.register_blueprint(create_eumetview_blueprint(eumetview_service))

        # --- Vue des ports (routes_ports.py, protocole C des masques d'eau, S35) : cache du moteur, aucune requête
        # à Copernicus ---
        from .routes_ports import create_ports_blueprint
        ctx.app.register_blueprint(create_ports_blueprint())

        # --- Santé mesurée des sources (routes_sources_health.py, audit satellite 0.6) ---
        from .routes_sources_health import create_sources_health_blueprint
        ctx.app.register_blueprint(create_sources_health_blueprint(
            firms_service, eumetview_service, gibs_service, layer_catalog, copernicus_credentials is not None,
            worldcover_service=worldcover_service))

        # --- Blueprint CelesTrak (routes_celestrak.py) ---
        from .routes_celestrak import create_celestrak_blueprint
        celestrak_bp = create_celestrak_blueprint()
        ctx.app.register_blueprint(celestrak_bp)

        # --- Integration meteorologique ---
        from .meteo_integration import init_meteo_integration, register_meteo_routes
        meteo_integration = init_meteo_integration(ctx)
        register_meteo_routes(ctx.app, meteo_integration)

        from .open_meteo_routes import create_open_meteo_blueprint
        open_meteo_bp = create_open_meteo_blueprint(meteo_integration)
        ctx.app.register_blueprint(open_meteo_bp)

        from .weather_routes import create_weather_blueprint
        weather_bp = create_weather_blueprint(meteo_integration)
        ctx.app.register_blueprint(weather_bp)

        # --- Routes environnementales (Open-WX-API) ---
        try:
            from .environmental_routes import create_environmental_blueprint
            env_bp = create_environmental_blueprint()
            ctx.app.register_blueprint(env_bp)
            logger.info("[SATELLITE] Environmental routes enregistrees")
        except Exception as e:
            logger.warning("[SATELLITE] Environmental routes indisponibles: %s", e)

        # --- Config compatibilite Sentinel Hub ---
        ctx.app.config['SENTINEL_HUB_CLIENT_ID'] = (
            copernicus_client_id or
            ctx.config.get('api_keys', {}).get('sentinel_hub_client_id') or
            ctx.app.config.get('SENTINEL_HUB_CLIENT_ID')
        )
        ctx.app.config['SENTINEL_HUB_CLIENT_SECRET'] = (
            copernicus_client_secret or
            ctx.config.get('api_keys', {}).get('sentinel_hub_client_secret') or
            ctx.app.config.get('SENTINEL_HUB_CLIENT_SECRET')
        )

        ctx.app.config['SATELLITE_ENABLED'] = True

        # Exposer dans app.config pour accès Celery worker
        ctx.app.config['LAYER_CATALOG'] = layer_catalog
        ctx.app.config['IMAGE_ACQUISITION_SERVICE'] = image_acquisition_service

        # --- Stockage dans le contexte ---
        ctx.satellite_module = {
            'initialized': True,
            'blueprint': satellite_bp,
            'advanced_enabled': advanced_enabled,
            'meteo_integration': meteo_integration,
            'layer_catalog': layer_catalog,
            'gibs_service': gibs_service,
            'firms_service': firms_service,
            'eumetview_service': eumetview_service,
            'indices_service': indices_service,
            'image_acquisition_service': image_acquisition_service,
            'eos_connector': eos_connector
        }

        total_layers = len(layer_catalog.get_all_layers())
        gibs_count = len(layer_catalog.get_gibs_products())
        date_count = len(layer_catalog.get_date_supported_layers())

        logger.info(f"[OK] Module Satellite initialise")
        logger.info(f"     - {total_layers} couches ({gibs_count} GIBS, {date_count} avec date)")
        logger.info(f"     - Mode avance: {'Active (Copernicus)' if advanced_enabled else 'Desactive'}")
        logger.info(f"     - FIRMS: {firms_service.mode}")
        logger.info(f"     - Routes: /satellite/api/* + /satellite/api/gibs/* + /satellite/api/firms/* + /satellite/api/eumetview/* + /satellite/api/sources/* + /satellite/api/celestrak/*")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Echec initialisation module Satellite: {e}", exc_info=True)
        ctx.satellite_module = {
            'initialized': False,
            'error': str(e)
        }
        return ctx
