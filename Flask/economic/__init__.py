"""
Module Économique
Point d'entrée unique pour les blueprints économiques.
Tous les blueprints sont dans `routes/` (dossier).
"""

import logging
from Flask.context import AppContext
from Flask.modules.economic.utils.safe_json import add_json_sanitizer

logger = logging.getLogger(__name__)

def _register(bp, app):
    """Enregistre un blueprint si valide et non enregistré."""
    if bp:
        add_json_sanitizer(bp)
        app.register_blueprint(bp)
        return True
    return False

def init_economic(ctx: AppContext) -> AppContext:
    """
    Initialise le module économique en enregistrant ses blueprints.

    Architecture :
    - `Flask/economic/routes/` contient tous les blueprints API + pages
    - `Flask/economic/services/` contient la logique métier
    - `Flask/modules/economic/` est un wrapper qui utilise aussi ces blueprints
    """
    logger.info("[MODULE] Initialisation module Économique...")

    try:
        from Flask.economic.services.international_service_enhanced import InternationalServiceEnhanced
        from Flask.economic.services.commodity_service import CommodityService
        from Flask.economic.services.market_service import MarketService
        from Flask.economic.services.france_service import FranceService
        from Flask.economic.services.watchlist_service import WatchlistService
        from Flask.economic.services.alert_service import AlertService
        from Flask.economic.services.crypto_service import CryptoService
        from Flask.economic.utils.cache_manager import CacheManager
        from Flask.economic.config import EconomicConfig

        # --- Infrastructure ---
        cache_manager = CacheManager(ctx.db_manager)
        international_service = InternationalServiceEnhanced(
            db_manager=ctx.db_manager,
            cache_manager=cache_manager,
            enable_monitoring=EconomicConfig.MONITORING_ENABLED
        )

        france_service = FranceService(ctx.db_manager)
        commodity_service = CommodityService(
            ctx.db_manager,
            yfinance_connector=international_service.yfinance_connector,
            alpha_vantage_connector=international_service.alpha_vantage_connector,
            akshare_connector=international_service.akshare_connector
        )
        market_service = MarketService(
            ctx.db_manager,
            yfinance_connector=international_service.yfinance_connector,
            akshare_connector=international_service.akshare_connector
        )
        watchlist_service = WatchlistService(ctx.db_manager, yfinance_connector=international_service.yfinance_connector)
        alert_service = AlertService(ctx.db_manager)
        crypto_service = CryptoService(
            ctx.db_manager,
            yfinance_connector=international_service.yfinance_connector,
            coingecko_connector=international_service.coingecko_connector
        )

        # --- Import des routes ---
        from Flask.economic.routes import (
            pages, pages_strategic_metals,
            api_indicators, api_commodities, api_markets,
            api_watchlist, api_international,
            api_crypto, api_cache, api_strategic_metals,
        )

        # --- Injection des services ---
        api_indicators.init_service(france_service)
        api_commodities.init_service(commodity_service)
        api_markets.init_services(market_service, commodity_service)
        api_watchlist.init_service(watchlist_service)
        api_international.init_service(international_service)
        api_crypto.init_crypto_api(crypto_service)
        api_cache.init_cache_api(cache_manager)

        # Exposer les services dans app.config AVANT les blueprints
        # (si register_blueprint échoue, les tâches Celery ont quand même accès)
        ctx.app.config['economic_alert_service'] = alert_service
        ctx.app.config['economic_cache_manager'] = cache_manager

        # --- Enregistrement des blueprints ---
        blueprints = [
            pages.pages_bp,
            pages_strategic_metals.strategic_metals_pages_bp,
            api_indicators.api_bp,
            api_commodities.api_bp,
            api_markets.api_bp,
            api_watchlist.api_bp,
            api_international.api_bp,
            api_crypto.api_bp,
            api_cache.api_bp,
            api_strategic_metals.bp,
        ]

        count = 0
        for blueprint in blueprints:
            # Utiliser les prefixes déjà définis dans les blueprints
            try:
                if _register(blueprint, ctx.app):
                    count += 1
            except ValueError:
                count += 1  # déjà enregistré, ok

        # Stocker les services dans le contexte
        ctx.economic_module = {
            'cache_manager': cache_manager,
            'international_service': international_service,
            'market_service': market_service,
            'commodity_service': commodity_service,
            'france_service': france_service,
            'crypto_service': crypto_service,
            'blueprints_count': count,
            'initialized': True
        }

        logger.info(f"[OK] Module Économique initialisé avec {count} blueprints.")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module Économique: {e}", exc_info=True)
        ctx.economic_module = {'initialized': False}
        return ctx
