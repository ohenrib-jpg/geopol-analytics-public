"""
Routes pour les flux stratégiques.
"""
from flask import Blueprint
from Flask.context import AppContext
import logging

logger = logging.getLogger(__name__)

def create_flux_strategiques_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les flux stratégiques."""
    try:
        # Importer la fonction complète depuis fluxStrategiques
        from Flask.fluxStrategiques.app_integration import create_flux_strategiques_blueprint as create_full_flux_bp

        # Accès sécurisé aux connecteurs via getattr — fallback cascade (service → ctx)
        economic_service = getattr(ctx, 'economic_service', None)

        bp = create_full_flux_bp(
            db_manager=ctx.db_manager,
            world_bank_client=getattr(ctx, 'world_bank_connector', None),
            eurostat_client=getattr(ctx, 'eurostat_connector', None),
            yfinance_client=getattr(economic_service, 'yfinance_connector', None) or getattr(ctx, 'yfinance_connector', None),
            gdelt_client=getattr(ctx, 'gdelt_connector', None),
            alpha_vantage_client=getattr(economic_service, 'alpha_vantage_connector', None) or getattr(ctx, 'alpha_vantage_connector', None),
            fred_client=getattr(economic_service, 'fred_connector', None) or getattr(ctx, 'fred_connector', None),
            comtrade_client=getattr(ctx, 'comtrade_connector', None),
            akshare_client=getattr(economic_service, 'akshare_connector', None) or getattr(ctx, 'akshare_connector', None),
            rss_enricher=getattr(ctx, 'rss_enricher', None),
            geo_narrative_analyzer=getattr(ctx, 'geo_narrative_analyzer', None),
            rag_pipeline=getattr(ctx, 'rag_pipeline', None),
        )

        logger.info("✓ Blueprint flux stratégiques créé avec succès")
        logger.info(f"  - {len(bp.deferred_functions)} routes enregistrées")
        logger.info(f"  - Prefixe: {bp.url_prefix}")

        return bp

    except Exception as e:
        error_msg = str(e)
        logger.error(f"✗ Erreur création blueprint flux: {error_msg}")
        # Créer un blueprint minimal en cas d'échec
        bp = Blueprint('economic_flux', __name__, url_prefix='/economic/flux')

        @bp.route('/')
        def flux_status():
            return {
                'status': 'error',
                'message': f'Flux stratégiques non disponibles: {error_msg}',
                'error': error_msg
            }, 500

        return bp
