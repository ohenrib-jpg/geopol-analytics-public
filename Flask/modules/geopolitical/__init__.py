"""
Module géopolitique
Gestion des narratifs géopolitiques et extraction d'entités
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_geopolitical(ctx: AppContext) -> AppContext:
    """
    Initialise le module géopolitique

    Actions:
    1. Créer les blueprints (geo_narrative, entity, integrated, diagnostics)
    2. Enregistrer les routes sur l'application Flask
    3. Stocker les blueprints dans le contexte pour référence

    Args:
        ctx: AppContext avec db_manager et analyzers déjà initialisés

    Returns:
        AppContext avec le module géopolitique initialisé
    """
    logger.info("[MODULE] Initialisation module géopolitique...")

    try:
        # Importation des fonctions de création de routes
        from .routes import (
            create_geo_narrative_routes,
            create_entity_routes,
            create_geo_entity_integrated_routes,
            create_geopolitical_diagnostic_routes,
            create_geo_narrative_map_routes,
            create_geopol_entities_routes,
            create_geocoding_routes,
            create_profiles_routes,
        )
        from .traffic_routes import (
            create_air_traffic_routes,
            create_maritime_traffic_routes,
        )
        from .signals_routes import create_signals_routes
        from Flask.routes_geo_entity_integrated import create_integrated_blueprint

        # ── AISStream — géré par Celery, gunicorn lit Redis ─────────────────
        # Le WebSocket AIS tourne dans le worker Celery (tâche ais_snapshot).
        # La route maritime lit le cache Redis — plus de WebSocket dans gunicorn.
        logger.info("  ✓ AIS Maritime délégué à Celery (Redis cache)")

        # Création des blueprints
        geo_narrative_bp = create_geo_narrative_routes(ctx)
        entity_bp = create_entity_routes(ctx)
        integrated_bp = create_geo_entity_integrated_routes(ctx)
        diagnostic_bp = create_geopolitical_diagnostic_routes(ctx)
        geo_narrative_map_bp = create_geo_narrative_map_routes(ctx)
        geopol_entities_bp = create_geopol_entities_routes(ctx)
        air_traffic_bp = create_air_traffic_routes()
        maritime_traffic_bp = create_maritime_traffic_routes()
        signals_bp = create_signals_routes()
        geocoding_bp = create_geocoding_routes()
        profiles_bp = create_profiles_routes()

        # Blueprint d'analyse enrichie (GeoEntityIntegration)
        geo_entity_integrated_bp = None
        try:
            _integration = getattr(ctx, 'geo_entity_integration', None)
            if _integration:
                geo_entity_integrated_bp = create_integrated_blueprint(
                    db_manager=ctx.db_manager,
                    geo_narrative_analyzer=ctx.geo_narrative_analyzer,
                    entity_extractor=ctx.entity_extractor,
                    entity_db_manager=getattr(ctx, 'entity_db_manager', None),
                    geo_entity_integration=_integration,
                )
            else:
                logger.warning("  [SKIP] Blueprint geo_entity_integrated: GeoEntityIntegration non disponible")
        except Exception as _e:
            logger.warning(f"  [SKIP] Blueprint geo_entity_integrated: {_e}")

        # Enregistrement des blueprints dans l'application Flask
        ctx.app.register_blueprint(geo_narrative_bp)
        ctx.app.register_blueprint(entity_bp)
        ctx.app.register_blueprint(integrated_bp)
        ctx.app.register_blueprint(diagnostic_bp)
        ctx.app.register_blueprint(geo_narrative_map_bp)
        ctx.app.register_blueprint(geopol_entities_bp)
        ctx.app.register_blueprint(air_traffic_bp)
        ctx.app.register_blueprint(maritime_traffic_bp)
        ctx.app.register_blueprint(signals_bp)
        ctx.app.register_blueprint(geocoding_bp)
        ctx.app.register_blueprint(profiles_bp)
        if geo_entity_integrated_bp:
            ctx.app.register_blueprint(geo_entity_integrated_bp)
            logger.info("  ✓ Blueprint geo_entity_integrated enregistré")

        # World Bank country snapshot routes
        try:
            from .worldbank_routes import create_worldbank_country_routes
            wb_connector = None
            try:
                from .connectors.world_bank import WorldBankConnector
                wb_connector = WorldBankConnector()
            except Exception as wb_err:
                logger.warning(f"  [SKIP] WorldBankConnector: {wb_err}")
            worldbank_bp = create_worldbank_country_routes(wb_connector)
            ctx.app.register_blueprint(worldbank_bp)
            logger.info("  ✓ WorldBank country routes enregistrées")
        except Exception as e:
            logger.warning(f"  [SKIP] WorldBank routes: {e}")

        # Initialiser EarthquakeIntegration et ses routes
        earthquake_integration = None
        earthquake_bp = None
        try:
            from .earthquake_integration import EarthquakeIntegration
            from .earthquake_routes import create_earthquake_blueprint

            earthquake_integration = EarthquakeIntegration()
            earthquake_bp = create_earthquake_blueprint(earthquake_integration)
            ctx.app.register_blueprint(earthquake_bp)

            # Stocker dans le contexte et app.config
            ctx.set_component('earthquake_integration', earthquake_integration)
            ctx.app.config['EARTHQUAKE_INTEGRATION'] = earthquake_integration

            logger.info("  ✓ EarthquakeIntegration initialisée (USGS)")
        except Exception as e:
            logger.warning(f"  [SKIP] EarthquakeIntegration: {e}")

        # LightningIntegration — lazy init (WebSocket démarre au premier appel)
        lightning_integration = None
        lightning_bp = None
        try:
            from .lightning_integration import LightningIntegration
            from .lightning_routes import create_lightning_blueprint
            lightning_integration = LightningIntegration(lazy=True)
            lightning_bp = create_lightning_blueprint(lightning_integration)
            ctx.app.register_blueprint(lightning_bp)
            ctx.set_component('lightning_integration', lightning_integration)
            ctx.app.config['LIGHTNING_INTEGRATION'] = lightning_integration
            logger.info("  ✓ LightningIntegration enregistrée (lazy — WS au premier appel)")
        except Exception as e:
            logger.warning(f"  [SKIP] LightningIntegration: {e}")

        # Câbles sous-marins — TeleGeography (cache 7j)
        cables_bp = None
        try:
            from .submarine_cables_routes import create_submarine_cables_routes
            cables_bp = create_submarine_cables_routes()
            ctx.app.register_blueprint(cables_bp)
            logger.info("  ✓ Submarine cables routes enregistrées (TeleGeography)")
        except Exception as e:
            logger.warning(f"  [SKIP] Submarine cables routes: {e}")

        # Stockage d'une référence dans le contexte
        blueprints_list = [
            geo_narrative_bp, entity_bp, integrated_bp, diagnostic_bp,
            geo_narrative_map_bp, geopol_entities_bp,
            air_traffic_bp, maritime_traffic_bp, signals_bp, geocoding_bp, profiles_bp,
        ]
        if geo_entity_integrated_bp:
            blueprints_list.append(geo_entity_integrated_bp)
        if earthquake_bp:
            blueprints_list.append(earthquake_bp)
        if lightning_bp:
            blueprints_list.append(lightning_bp)
        if cables_bp:
            blueprints_list.append(cables_bp)

        ctx.geopolitical_module = {
            'blueprints': blueprints_list,
            'earthquake_integration': earthquake_integration,
            'lightning_integration': lightning_integration,
            'ais_connector': 'celery-redis',  # WebSocket dans worker Celery
            'initialized': True
        }

        logger.info(f"[OK] Module géopolitique initialisé avec {len(blueprints_list)} blueprints.")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module géopolitique: {e}", exc_info=True)
        # On ne propage pas l'erreur pour ne pas bloquer le démarrage,
        # mais on marque le module comme non initialisé.
        ctx.geopolitical_module = {'initialized': False}
        return ctx
