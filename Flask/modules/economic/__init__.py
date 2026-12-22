"""
Module Économique
Gestion des données économiques, marchés, indicateurs et flux stratégiques.
"""

import logging
from Flask.context import AppContext
from .utils.safe_json import add_json_sanitizer

logger = logging.getLogger(__name__)

def init_economic(ctx: AppContext) -> AppContext:
    """
    Initialise le module économique en enregistrant ses blueprints.

    Blueprints:
    - Données économiques principales
    - Portfolios boursiers
    - Routes des actions individuelles (stocks)
    - Indicateurs unifiés
    - Flux stratégiques
    """
    logger.info("[MODULE] Initialisation module Économique...")

    try:
        from .routes import create_economic_blueprint
        from .routes_stocks import create_stocks_blueprint
        from .routes_portfolio import create_stocks_portfolio_blueprint
        from .routes_indicators import create_indicators_blueprint
        from .routes_flux import create_flux_strategiques_blueprint
        from .routes_cache import create_cache_blueprint
        from .routes_commodities import create_commodities_blueprint
        from .routes_markets import create_markets_blueprint
        from .routes_watchlist import create_watchlist_blueprint
        from .routes_trade import create_trade_blueprint
        from .routes_france import create_france_blueprint
        from .routes_international import create_international_blueprint
        from .routes_crypto import create_crypto_blueprint
        from .routes_alerts import create_alerts_blueprint
        from .routes_eurostat import create_eurostat_blueprint
        from .routes_macro import create_macro_blueprint
        from .routes_energy import create_energy_blueprint
        from .routes_refining import create_refining_blueprint
        from .routes_tickers import create_tickers_blueprint
        from .routes_eu_measures import create_eu_measures_blueprint
        from Flask.economic.routes.api_strategic_metals import bp as strategic_metals_api_bp

        # Création et enregistrement des blueprints
        main_bp = create_economic_blueprint(ctx)
        stocks_bp = create_stocks_blueprint(ctx)
        portfolio_bp = create_stocks_portfolio_blueprint(ctx)
        indicators_bp = create_indicators_blueprint(ctx)
        flux_bp = create_flux_strategiques_blueprint(ctx)
        cache_bp = create_cache_blueprint(ctx)
        commodities_bp = create_commodities_blueprint(ctx)
        markets_bp = create_markets_blueprint(ctx)
        watchlist_bp = create_watchlist_blueprint(ctx)
        trade_bp = create_trade_blueprint(ctx)
        france_bp = create_france_blueprint(ctx)
        international_bp = create_international_blueprint(ctx)
        crypto_bp = create_crypto_blueprint(ctx)
        alerts_bp = create_alerts_blueprint(ctx)
        eurostat_bp = create_eurostat_blueprint(ctx)
        macro_bp = create_macro_blueprint(ctx)
        energy_bp = create_energy_blueprint(ctx)
        refining_bp = create_refining_blueprint(ctx)
        tickers_bp = create_tickers_blueprint(ctx)
        eu_measures_bp = create_eu_measures_blueprint(ctx)

        blueprints = [main_bp, stocks_bp, portfolio_bp, indicators_bp, flux_bp, cache_bp, commodities_bp, markets_bp, watchlist_bp, trade_bp, france_bp, international_bp, crypto_bp, alerts_bp, eurostat_bp, macro_bp, energy_bp, refining_bp, tickers_bp, eu_measures_bp, strategic_metals_api_bp]

        for bp in blueprints:
            if bp:
                # Sanitizer JSON : empeche NaN/Inf dans les reponses (fix NaN token)
                add_json_sanitizer(bp)
                # Enregistrer directement sans modification de préfixe
                # Les blueprints définissent déjà leurs bons préfixes
                ctx.app.register_blueprint(bp)

        # Stockage d'une référence dans le contexte
        ctx.economic_module = {
            'blueprints': [bp.name for bp in blueprints if bp],
            'initialized': True
        }

        logger.info(f"[OK] Module Économique initialisé avec {len(blueprints)} blueprints.")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module Économique: {e}", exc_info=True)
        ctx.economic_module = {'initialized': False}
        return ctx
