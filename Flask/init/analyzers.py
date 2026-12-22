"""
Flask/init/analyzers.py
Initialisation de tous les analyseurs
"""

import logging
from ..context import AppContext

logger = logging.getLogger(__name__)


def init_analyzers(ctx: AppContext) -> AppContext:
    """
    Initialise tous les analyseurs

    Analyzers:
    - Géopolitiques: GeoNarrativeAnalyzer, EntityExtractor
    - Sentiment: SentimentAnalyzer, BatchSentimentAnalyzer, BayesianAnalyzer
    - Thématiques: ThemeAnalyzer, ThemeManager, ThemeManagerAdvanced
    - Autres: CorroborationEngine

    Args:
        ctx: AppContext avec db_manager déjà initialisé

    Returns:
        AppContext avec analyzers initialisés
    """
    logger.info("[ANALYZERS] Initialisation des analyseurs...")

    # Analyseurs géopolitiques
    _init_geopolitical_analyzers(ctx)

    # Analyseurs de sentiment
    _init_sentiment_analyzers(ctx)

    # Analyseurs thématiques
    _init_thematic_analyzers(ctx)

    # Autres analyseurs
    _init_other_analyzers(ctx)

    logger.info("[OK] Analyseurs initialisés")
    return ctx


def _init_geopolitical_analyzers(ctx: AppContext):
    """Initialise les analyseurs géopolitiques"""
    # EntityExtractor AVANT NarrativeAnalyzer (injection NER)
    try:
        from Flask.geopolitical_entity_extractor import GeopoliticalEntityExtractor
        ctx.entity_extractor = GeopoliticalEntityExtractor()
        ctx.app.config['entity_extractor'] = ctx.entity_extractor
        logger.info("  ✓ GeopoliticalEntityExtractor (SpaCy NER — lazy-load)")
    except Exception as e:
        logger.warning(f"  [SKIP] GeopoliticalEntityExtractor: {e}")
        ctx.entity_extractor = None

    try:
        from Flask.geo_narrative_analyzer import GeoNarrativeAnalyzer
        ctx.geo_narrative_analyzer = GeoNarrativeAnalyzer(
            db_manager=ctx.db_manager,
            entity_extractor=getattr(ctx, 'entity_extractor', None),
        )
        ctx.app.config['geo_narrative_analyzer'] = ctx.geo_narrative_analyzer
        logger.info("  ✓ GeoNarrativeAnalyzer (Option C — co-occurrence)")
    except Exception as e:
        logger.warning(f"  [SKIP] GeoNarrativeAnalyzer: {e}")

    try:
        from Flask.entity_database_manager import EntityDatabaseManager
        ctx.entity_db_manager = EntityDatabaseManager(db_manager=ctx.db_manager)
        ctx.app.config['entity_db_manager'] = ctx.entity_db_manager
        logger.info("  ✓ EntityDatabaseManager")
    except Exception as e:
        logger.warning(f"  [SKIP] EntityDatabaseManager: {e}")
        ctx.entity_db_manager = None

    try:
        from Flask.geo_entity_integration import GeoEntityIntegration
        _analyzer = getattr(ctx, 'geo_narrative_analyzer', None)
        _extractor = getattr(ctx, 'entity_extractor', None)
        _db = getattr(ctx, 'entity_db_manager', None)
        if _analyzer and _extractor:
            ctx.geo_entity_integration = GeoEntityIntegration(
                geo_narrative_analyzer=_analyzer,
                entity_extractor=_extractor,
                entity_db_manager=_db,
            )
            ctx.app.config['geo_entity_integration'] = ctx.geo_entity_integration
            logger.info("  ✓ GeoEntityIntegration")
        else:
            logger.warning("  [SKIP] GeoEntityIntegration: dépendances manquantes (analyzer ou extractor absent)")
            ctx.geo_entity_integration = None
    except Exception as e:
        logger.warning(f"  [SKIP] GeoEntityIntegration: {e}")
        ctx.geo_entity_integration = None


def _init_sentiment_analyzers(ctx: AppContext):
    """Initialise les analyseurs de sentiment"""

    try:
        try:
            from Flask.sentiment_analyzer import SentimentAnalyzer
        except ImportError:
            from sentiment_analyzer import SentimentAnalyzer
        ctx.sentiment_analyzer = SentimentAnalyzer()
        ctx.app.config['sentiment_analyzer'] = ctx.sentiment_analyzer
        logger.info("  ✓ SentimentAnalyzer")
    except Exception as e:
        logger.warning(f"  [SKIP] SentimentAnalyzer: {e}")

    try:
        from batch_sentiment_analyzer import BatchSentimentAnalyzer
        ctx.batch_sentiment_analyzer = BatchSentimentAnalyzer(
            sentiment_analyzer=ctx.sentiment_analyzer,
            corroboration_engine=ctx.corroboration_engine,
            bayesian_analyzer=ctx.bayesian_analyzer
        )
        ctx.app.config['batch_sentiment_analyzer'] = ctx.batch_sentiment_analyzer
        logger.info("  ✓ BatchSentimentAnalyzer")
    except Exception as e:
        logger.warning(f"  [SKIP] BatchSentimentAnalyzer: {e}")

    try:
        from bayesian_analyzer import BayesianSentimentAnalyzer
        ctx.bayesian_analyzer = BayesianSentimentAnalyzer()
        ctx.app.config['bayesian_analyzer'] = ctx.bayesian_analyzer
        logger.info("  ✓ BayesianAnalyzer")
    except Exception as e:
        logger.warning(f"  [SKIP] BayesianAnalyzer: {e}")


def _init_thematic_analyzers(ctx: AppContext):
    """Initialise les analyseurs thématiques"""
    try:
        from theme_analyzer import ThemeAnalyzer
        ctx.theme_analyzer = ThemeAnalyzer(db_manager=ctx.db_manager)
        ctx.app.config['theme_analyzer'] = ctx.theme_analyzer
        logger.info("  ✓ ThemeAnalyzer")

        # Seed des themes par defaut (idempotent)
        from .seed_themes import seed_themes
        seed_themes(ctx.db_manager)
    except Exception as e:
        logger.warning(f"  [SKIP] ThemeAnalyzer: {e}")

    try:
        from theme_manager import ThemeManager
        ctx.theme_manager = ThemeManager(db_manager=ctx.db_manager)
        ctx.app.config['theme_manager'] = ctx.theme_manager
        logger.info("  ✓ ThemeManager")
    except Exception as e:
        logger.warning(f"  [SKIP] ThemeManager: {e}")

    try:
        from theme_manager_advanced import AdvancedThemeManager
        ctx.theme_manager_advanced = AdvancedThemeManager(
            db_manager=ctx.db_manager
        )
        ctx.app.config['theme_manager_advanced'] = ctx.theme_manager_advanced
        logger.info("  ✓ ThemeManagerAdvanced (AdvancedThemeManager)")
    except Exception as e:
        logger.error(f"  [FAIL] ThemeManagerAdvanced: {e}", exc_info=True)
        ctx.theme_manager_advanced = None


def _init_other_analyzers(ctx: AppContext):
    """Initialise les autres analyseurs"""
    try:
        from corroboration_engine import CorroborationEngine
        ctx.corroboration_engine = CorroborationEngine()
        ctx.app.config['corroboration_engine'] = ctx.corroboration_engine
        logger.info("  ✓ CorroborationEngine")
    except Exception as e:
        logger.warning(f"  [SKIP] CorroborationEngine: {e}")