"""
Flask/init/services.py
Initialisation de tous les services
"""

import logging
from ..context import AppContext

logger = logging.getLogger(__name__)


def init_services(ctx: AppContext) -> AppContext:
    """
    Initialise tous les services

    Services:
    - RSS: RSSManager, MultiSourceAggregator
    - API: APIKeysManager
    - IA: LlamaClient, PhiAgent
    - Économie: EconomicDataService, WorldBankConnector, EurostatConnector
    - Social: SocialAggregator, PropagationDetector, OSOMEScheduler
    - Monitoring: SDRMonitoringService
    - Utilities: GeocodingProxy, DataExporter, ContinuousLearning

    Args:
        ctx: AppContext avec db_manager et analyzers déjà initialisés

    Returns:
        AppContext avec services initialisés
    """
    logger.info("[SERVICES] Initialisation des services...")

    _init_rss_services(ctx)
    _init_api_services(ctx)
    _init_ia_services(ctx)
    _init_economic_services(ctx)
    _init_social_services(ctx)
    _init_monitoring_services(ctx)
    _init_utility_services(ctx)

    logger.info("[OK] Services initialisés")
    return ctx


def _init_rss_services(ctx: AppContext):
    """Initialise les services RSS"""
    try:
        try:
            from Flask.rss_aggregator import RSSAggregator
        except ImportError:
            from rss_aggregator import RSSAggregator
        ctx.rss_aggregator = RSSAggregator()
        logger.info("  ✓ RSSAggregator")
    except Exception as e:
        logger.warning(f"  [SKIP] RSSAggregator: {e}")

    # RSSManager est créé dans init_rss() avec le theme_analyzer partagé.
    # Ne pas créer d'instance ici pour éviter un doublon sans theme_analyzer.
    logger.info("  ✓ RSSManager (délégation à init_rss)")

    try:
        try:
            from Flask.multi_source_aggregator import MultiSourceAggregator
        except ImportError:
            from multi_source_aggregator import MultiSourceAggregator
        ctx.multi_source_aggregator = MultiSourceAggregator(db_manager=ctx.db_manager)
        ctx.app.config['multi_source_aggregator'] = ctx.multi_source_aggregator
        logger.info("  ✓ MultiSourceAggregator")
    except Exception as e:
        logger.warning(f"  [SKIP] MultiSourceAggregator: {e}")


def _init_api_services(ctx: AppContext):
    """Initialise les services API"""
    try:
        try:
            from Flask.api_keys_manager import get_api_keys_manager
        except ImportError:
            from api_keys_manager import get_api_keys_manager
        ctx.api_keys_manager = get_api_keys_manager(db_manager=ctx.db_manager)
        ctx.app.config['api_keys_manager'] = ctx.api_keys_manager
        logger.info("  ✓ APIKeysManager")
    except Exception as e:
        logger.warning(f"  [SKIP] APIKeysManager: {e}")


def _init_ia_services(ctx: AppContext):
    """Initialise les services IA et LLM"""
    try:
        try:
            from Flask.llama_client import get_llama_client
            ctx.llama_client = get_llama_client()
        except ImportError:
            from llama_client import get_llama_client
            ctx.llama_client = get_llama_client()
        ctx.app.config['llama_client'] = ctx.llama_client
        logger.info("  ✓ LlamaClient")
    except Exception as e:
        logger.warning(f"  [SKIP] LlamaClient: {e}")

    try:
        try:
            from Flask.phi_agent import get_phi_agent
        except ImportError:
            from phi_agent import get_phi_agent
        ctx.phi_agent = get_phi_agent()
        ctx.app.config['phi_agent'] = ctx.phi_agent
        logger.info("  ✓ PhiAgent")
    except Exception as e:
        logger.warning(f"  [SKIP] PhiAgent: {e}")

    # Remote LLM Service — requis par Trade-Bot MetaAnalyst, Oracle, rapports
    # Cree ici (init_services) plutot que dans init_ia pour que les workers
    # Celery (profil data/worker) y aient acces sans charger tout le module IA.
    if not getattr(ctx, 'remote_llm_service', None):
        api_keys_mgr = getattr(ctx, 'api_keys_manager', None)
        if api_keys_mgr:
            try:
                from Flask.services.remote_llm_service import RemoteLLMService
                remote_llm_service = RemoteLLMService(api_keys_mgr)
                ctx.remote_llm_service = remote_llm_service
                ctx.app.config['REMOTE_LLM_SERVICE'] = remote_llm_service
                logger.info("  ✓ Remote LLM Service")

                # Hybrid LLM Service (local-first + distant fallback)
                try:
                    from Flask.services.hybrid_llm_service import HybridLLMService
                    hybrid_llm = HybridLLMService(
                        api_keys_manager=api_keys_mgr,
                        remote_service=remote_llm_service,
                    )
                    ctx.hybrid_llm_service = hybrid_llm
                    ctx.app.config['HYBRID_LLM_SERVICE'] = hybrid_llm
                    mode = 'local-first' if hybrid_llm.local_available else 'remote-only'
                    logger.info(f"  ✓ Hybrid LLM Service ({mode})")
                except Exception as e:
                    logger.warning(f"  [SKIP] Hybrid LLM Service: {e}")

            except Exception as e:
                logger.warning(f"  [SKIP] Remote LLM Service: {e}")
        else:
            logger.warning("  [SKIP] Remote LLM Service: API Keys Manager non disponible")


def _init_economic_services(ctx: AppContext):
    """Initialise les services économiques"""
    # Initialize shared RateLimiter (Layer 1) before all connectors
    try:
        from Flask.modules.core.shared.connectors.rate_limiter import RateLimiter
        rl = RateLimiter()
        rl.set_limit('yfinance', 30)
        rl.set_limit('akshare', 20)
        rl.set_limit('alpha_vantage', 5)
        rl.set_limit('fred', 10)
        rl.set_limit('comtrade', 12)
        rl.set_limit('gdelt', 15)
        rl.set_limit('open_prices', 10)
        rl.set_limit('carburants_gouv', 5)
        rl.set_limit('fao', 3)
        ctx.rate_limiter = rl
        ctx.app.config['rate_limiter'] = rl
        logger.info("  ✓ RateLimiter partagé (yfinance=30, akshare=20, av=5, fred=10, comtrade=12, gdelt=15, icr=3×)")
    except Exception as e:
        logger.warning(f"  [SKIP] RateLimiter: {e}")

    # Initialize SmartCache first
    try:
        from Flask.fluxStrategiques.optimized.smart_cache import SmartCache
        ctx.smart_cache = SmartCache(persist_path=ctx.config['cache_dir'])
        ctx.app.config['smart_cache'] = ctx.smart_cache
        logger.info("  ✓ SmartCache")
    except Exception as e:
        logger.warning(f"  [SKIP] SmartCache: {e}")

    # Initialize BatchAPICaller with SmartCache
    try:
        from Flask.fluxStrategiques.optimized.batch_api_caller import BatchAPICaller
        ctx.batch_api_caller = BatchAPICaller(smart_cache=ctx.smart_cache)
        ctx.app.config['batch_api_caller'] = ctx.batch_api_caller
        logger.info("  ✓ BatchAPICaller")
    except Exception as e:
        logger.warning(f"  [SKIP] BatchAPICaller: {e}")

    # Initialize GDELTStructuredConnector (Events API — replaces artlist)
    try:
        import os
        from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector
        ctx.gdelt_structured_connector = GDELTStructuredConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        # Injecter le cache cross-process (Celery → DB → gunicorn workers)
        # Priorité : economic_db_manager (PostgreSQL en prod, SQLite en dev)
        eco_mgr = getattr(ctx, 'economic_db_manager', None)
        if eco_mgr:
            ctx.gdelt_structured_connector._db_manager = eco_mgr
        else:
            ctx.gdelt_structured_connector._db_path = os.path.join(
                ctx.config.get('instance_dir', 'instance'), 'geopol.db'
            )
        ctx.app.config['gdelt_structured_connector'] = ctx.gdelt_structured_connector
        logger.info("  ✓ GDELTStructuredConnector (Events API, rate limiter Layer 1, DB cache)")
    except Exception as e:
        logger.warning(f"  [SKIP] GDELTStructuredConnector: {e}")

    # Initialize RSSMaterialEnricher
    try:
        from Flask.fluxStrategiques.indicators.rss_enricher import RSSMaterialEnricher
        db_mgr = getattr(ctx, 'db_manager', None)
        if db_mgr:
            ctx.rss_enricher = RSSMaterialEnricher(db_manager=db_mgr)
            ctx.app.config['rss_enricher'] = ctx.rss_enricher
            logger.info("  ✓ RSSMaterialEnricher")
        else:
            logger.warning("  [SKIP] RSSMaterialEnricher: db_manager non disponible")
    except Exception as e:
        logger.warning(f"  [SKIP] RSSMaterialEnricher: {e}")

    # Initialize ComtradeConnector first as it might be a dependency for others
    try:
        from Flask.modules.economic.connectors.comtrade import ComtradeConnector

        # Récupérer les clés API depuis config ou environnement
        api_keys = []
        if 'api_keys' in ctx.config and 'comtrade' in ctx.config['api_keys']:
            api_keys = ctx.config['api_keys']['comtrade']

        # Créer la configuration pour le connecteur
        comtrade_config = {
            'api_keys': api_keys
        }

        # Injecter redis_client pour circuit breaker persistant (survit aux restarts)
        rc = None
        if hasattr(ctx, 'cache_manager') and ctx.cache_manager and ctx.cache_manager.redis_cache:
            rc = ctx.cache_manager.redis_cache.redis_client
        # Base économique : cache durable des séries COMTRADE (7 jours) et instantané des alertes commerciales
        ctx.comtrade_connector = ComtradeConnector(config=comtrade_config, redis_client=rc,
                                                   db_manager=getattr(ctx, 'economic_db_manager', None))
        ctx.app.config['comtrade_connector'] = ctx.comtrade_connector
        logger.info("  ✓ ComtradeConnector (nouvelle architecture)")
    except Exception as e:
        logger.warning(f"  [SKIP] ComtradeConnector: {e}")
        logger.exception(e)  # Log complet pour debug

    # TradeService : COMTRADE + alertes commerciales calibrées (audit du 14/10/2026, A06)
    try:
        from Flask.modules.economic.services.trade_service import TradeService
        if hasattr(ctx, 'comtrade_connector') and ctx.comtrade_connector:
            ctx.trade_service = TradeService(ctx.comtrade_connector, redis_client=ctx.comtrade_connector._rc)
            ctx.app.config['trade_service'] = ctx.trade_service
            logger.info("  ✓ TradeService (COMTRADE, alertes calibrées)")
        else:
            logger.warning("  [SKIP] TradeService: COMTRADE connector non disponible")
    except Exception as e:
        logger.warning(f"  [SKIP] TradeService: {e}")

    # NOTE: InternationalService initialisé plus bas, après market_orchestrator + akshare_connector

    try:
        from Flask.modules.geopolitical.connectors import WorldBankConnector
        ctx.world_bank_connector = WorldBankConnector(
            config={},  # Configuration par défaut depuis Config.WorldBank
            cache_manager=ctx.cache_manager
        )
        ctx.app.config['world_bank_connector'] = ctx.world_bank_connector
        logger.info("  ✓ WorldBankConnector (migré vers ConnectorBase)")
    except Exception as e:
        logger.warning(f"  [SKIP] WorldBankConnector: {e}")

    # Initialize EurostatAPIClient before EurostatConnector
    try:
        from Flask.eurostat.api_client import EurostatAPIClient
        ctx.eurostat_api_client = EurostatAPIClient(cache_manager=ctx.cache_manager)
        ctx.app.config['eurostat_api_client'] = ctx.eurostat_api_client
        logger.info("  ✓ EurostatAPIClient")
    except Exception as e:
        logger.warning(f"  [SKIP] EurostatAPIClient: {e}")

    # Initialize EurostatConnector (EurostatHybridConnector)
    try:
        from Flask.eurostat.connector import EurostatConnector # This is an alias for EurostatHybridConnector
        ctx.eurostat_connector = EurostatConnector(
            eurostat_api_client=ctx.eurostat_api_client,
            cache_manager=ctx.cache_manager,
            world_bank_connector=ctx.world_bank_connector,
            comtrade_connector=ctx.comtrade_connector # Pass comtrade_connector
        )
        ctx.app.config['eurostat_connector'] = ctx.eurostat_connector
        logger.info("  ✓ EurostatConnector (EurostatHybridConnector)")
    except Exception as e:
        logger.warning(f"  [SKIP] EurostatConnector: {e}")

    # Initialize INSEE News connector (faster than Eurostat by ~1 month)
    try:
        from Flask.modules.economic.connectors.insee_news import INSEENewsConnector
        ctx.insee_news_connector = INSEENewsConnector(cache_manager=ctx.cache_manager)
        ctx.app.config['insee_news_connector'] = ctx.insee_news_connector
        logger.info("  ✓ INSEENewsConnector (presse économique, +1 mois vs Eurostat)")
    except Exception as e:
        logger.warning(f"  [SKIP] INSEENewsConnector: {e}")

    # Initialize ICR connectors (Indice du Coût Réel)
    try:
        from Flask.modules.economic.connectors.open_prices import OpenPricesConnector
        ctx.open_prices_connector = OpenPricesConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        ctx.app.config['open_prices_connector'] = ctx.open_prices_connector
        logger.info("  ✓ OpenPricesConnector (Open Food Facts — ICR alimentation)")
    except Exception as e:
        logger.warning(f"  [SKIP] OpenPricesConnector: {e}")

    try:
        from Flask.modules.economic.connectors.carburants_gouv import CarburantsGouvConnector
        ctx.carburants_connector = CarburantsGouvConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        ctx.app.config['carburants_connector'] = ctx.carburants_connector
        logger.info("  ✓ CarburantsGouvConnector (data.economie.gouv.fr — ICR énergie)")
    except Exception as e:
        logger.warning(f"  [SKIP] CarburantsGouvConnector: {e}")

    try:
        from Flask.modules.economic.connectors.fao import FAOFoodIndexConnector
        ctx.fao_connector = FAOFoodIndexConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        ctx.app.config['fao_connector'] = ctx.fao_connector
        logger.info("  ✓ FAOFoodIndexConnector (indices alimentaires mondiaux — ICR)")
    except Exception as e:
        logger.warning(f"  [SKIP] FAOFoodIndexConnector: {e}")

    # Initialize yFinance connector
    try:
        from Flask.modules.economic.connectors.yfinance import YFinanceConnector
        ctx.yfinance_connector = YFinanceConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        ctx.app.config['yfinance_connector'] = ctx.yfinance_connector
        logger.info("  ✓ YFinanceConnector (cache + rate limiter Layer 1)")
    except Exception as e:
        logger.warning(f"  [SKIP] YFinanceConnector: {e}")

    # Initialize MarketDataOrchestrator (point d'entrée unique pour les données de marché)
    try:
        from Flask.modules.economic.connectors.market_orchestrator import create_market_orchestrator
        yfc = getattr(ctx, 'yfinance_connector', None)
        if yfc:
            ctx.market_orchestrator = create_market_orchestrator(
                yfinance_connector=yfc,
                cache_manager=ctx.cache_manager
            )
            ctx.app.config['market_orchestrator'] = ctx.market_orchestrator
            logger.info("  ✓ MarketDataOrchestrator (7 modules, rate limit par module)")
        else:
            logger.warning("  [SKIP] MarketDataOrchestrator: YFinanceConnector indisponible")
    except Exception as e:
        logger.warning(f"  [SKIP] MarketDataOrchestrator: {e}")

    # Initialize AkShare connector
    try:
        from Flask.modules.economic.connectors.akshare import AKShareConnector
        ctx.akshare_connector = AKShareConnector(
            config={}, cache_manager=ctx.cache_manager,
            rate_limiter=ctx.rate_limiter
        )
        ctx.app.config['akshare_connector'] = ctx.akshare_connector
        logger.info("  ✓ AkShareConnector (cache + rate limiter Layer 1)")
    except Exception as e:
        logger.warning(f"  [SKIP] AkShareConnector: {e}")

    # Initialize InternationalService (après yfinance + akshare + market_orchestrator)
    try:
        from Flask.economic.services.international_service import InternationalService
        ctx.economic_service = InternationalService(
            db_manager=ctx.db_manager,
            # Ne PAS passer cache_manager=ctx.cache_manager : InternationalService
            # étend BaseEconomicService qui crée son propre CacheManager économique
            # (avec get_cached_data/set_cached_data). Passer ctx.cache_manager
            # (CacheManager principal, sans ces méthodes) provoque un AttributeError.
            batch_caller=getattr(ctx, 'batch_api_caller', None),
            market_orchestrator=getattr(ctx, 'market_orchestrator', None),
            akshare_connector=getattr(ctx, 'akshare_connector', None),
            comtrade_connector=getattr(ctx, 'comtrade_connector', None),
            fred_connector=getattr(ctx, 'fred_connector', None),
        )
        ctx.app.config['economic_service'] = ctx.economic_service
        logger.info("  ✓ EconomicDataService (InternationalService, après market_orchestrator)")
    except Exception as e:
        logger.warning(f"  [SKIP] EconomicDataService: {e}")

    # Initialize MarketService
    try:
        from Flask.economic.services.market_service import MarketService
        yfinance = getattr(ctx, 'yfinance_connector', None)
        akshare = getattr(ctx, 'akshare_connector', None)
        if yfinance or akshare:
            ctx.market_service = MarketService(
                db_manager=ctx.db_manager,
                yfinance_connector=yfinance,
                akshare_connector=akshare
            )
            ctx.app.config['market_service'] = ctx.market_service
            logger.info("  ✓ MarketService")
        else:
            logger.warning("  [SKIP] MarketService: Aucun connecteur de marché disponible")
    except Exception as e:
        logger.warning(f"  [SKIP] MarketService: {e}")

    # Initialize CommodityService
    try:
        from Flask.economic.services.commodity_service import CommodityService
        yfinance = getattr(ctx, 'yfinance_connector', None)
        economic_service = getattr(ctx, 'economic_service', None)
        alpha_vantage_conn = getattr(economic_service, 'alpha_vantage_connector', None) if economic_service else None
        akshare_conn = getattr(ctx, 'akshare_connector', None)
        ctx.commodity_service = CommodityService(
            db_manager=ctx.db_manager,
            yfinance_connector=yfinance,
            alpha_vantage_connector=alpha_vantage_conn,
            akshare_connector=akshare_conn
        )
        ctx.app.config['commodity_service'] = ctx.commodity_service
        logger.info("  ✓ CommodityService")
    except Exception as e:
        logger.warning(f"  [SKIP] CommodityService: {e}")

    # Initialize WatchlistService
    try:
        from Flask.economic.services.watchlist_service import WatchlistService
        yfinance = getattr(ctx, 'yfinance_connector', None)
        ctx.watchlist_service = WatchlistService(
            db_manager=ctx.economic_db_manager,
            yfinance_connector=yfinance
        )
        ctx.app.config['watchlist_service'] = ctx.watchlist_service
        logger.info("  ✓ WatchlistService")
    except Exception as e:
        logger.warning(f"  [SKIP] WatchlistService: {e}")

    # Initialize AlertService
    try:
        from Flask.economic.services.alert_service import AlertService
        ctx.alert_service = AlertService(db_manager=ctx.economic_db_manager)
        ctx.app.config['alert_service'] = ctx.alert_service
        ctx.app.config['economic_alert_service'] = ctx.alert_service
        logger.info("  ✓ AlertService")
    except Exception as e:
        ctx.alert_service = None
        logger.warning(f"  [SKIP] AlertService: {e}")

def _init_social_services(ctx: AppContext):
    """Initialise les services sociaux (OSOME)"""
    # Pré-initialiser à None pour éviter les AttributeError dans les blueprints
    ctx.social_aggregator = None
    ctx.propagation_detector = None
    ctx.osome_scheduler = None
    ctx.osome_analyzer = None

    try:
        try:
            from Flask.social_aggregator import get_social_aggregator
        except ImportError:
            from social_aggregator import get_social_aggregator
        ctx.social_aggregator = get_social_aggregator(ctx.db_manager)
        ctx.app.config['social_aggregator'] = ctx.social_aggregator
        logger.info("  ✓ SocialAggregator")
    except Exception as e:
        logger.warning(f"  [SKIP] SocialAggregator: {e}")

    try:
        try:
            from Flask.propagation_detector import get_propagation_detector
        except ImportError:
            from propagation_detector import get_propagation_detector
        ctx.propagation_detector = get_propagation_detector(ctx.db_manager)
        ctx.app.config['propagation_detector'] = ctx.propagation_detector
        logger.info("  ✓ PropagationDetector")
    except Exception as e:
        logger.warning(f"  [SKIP] PropagationDetector: {e}")

    try:
        try:
            from Flask.osome_scheduler import get_osome_scheduler
        except ImportError:
            from osome_scheduler import get_osome_scheduler
        ctx.osome_scheduler = get_osome_scheduler(ctx.app, ctx.db_manager,
                                                 ctx.social_aggregator,
                                                 ctx.propagation_detector)
        ctx.app.config['osome_scheduler'] = ctx.osome_scheduler
        logger.info("  ✓ OSOMEScheduler")
    except Exception as e:
        logger.warning(f"  [SKIP] OSOMEScheduler: {e}")

    try:
        try:
            from Flask.osome_analyzer import get_osome_analyzer
        except ImportError:
            from osome_analyzer import get_osome_analyzer
        ctx.osome_analyzer = get_osome_analyzer(ctx.db_manager)
        ctx.app.config['osome_analyzer'] = ctx.osome_analyzer
        logger.info("  ✓ OSoMEAnalyzer")
    except Exception as e:
        logger.warning(f"  [SKIP] OSoMEAnalyzer: {e}")


def _init_monitoring_services(ctx: AppContext):
    """Initialise les services de monitoring"""
    try:
        # SDRMonitoringService - utilise le nouveau module SDR
        from Flask.sdr.services.websdr_checker import WebSDRChecker
        ctx.sdr_monitoring_service = WebSDRChecker(ctx.db_manager)
        ctx.app.config['sdr_monitoring_service'] = ctx.sdr_monitoring_service
        logger.info("  ✓ SDRMonitoringService (WebSDRChecker)")
    except ImportError:
        # Fallback vers l'ancien module si le nouveau n'est pas disponible
        try:
            from geopol_data.connectors.websdr_checker import WebSDRChecker
            ctx.sdr_monitoring_service = WebSDRChecker(ctx.db_manager)
            ctx.app.config['sdr_monitoring_service'] = ctx.sdr_monitoring_service
            logger.warning("  ⚠️ SDRMonitoringService: utilise l'ancien module (backup)")
        except Exception as e:
            logger.warning(f"  [SKIP] SDRMonitoringService: {e}")
    except Exception as e:
        logger.warning(f"  [SKIP] SDRMonitoringService: {e}")


def _init_utility_services(ctx: AppContext):
    """Initialise les Helpers & Utilities"""
    try:
        try:
            from Flask.geocoding_proxy import init_geocoding
        except ImportError:
            from geocoding_proxy import init_geocoding
        ctx.geocoding_proxy = init_geocoding(ctx.app)
        ctx.app.config['geocoding_proxy'] = ctx.geocoding_proxy
        logger.info("  ✓ GeocodingProxy")
    except Exception as e:
        logger.warning(f"  [SKIP] GeocodingProxy: {e}")

    try:
        try:
            from Flask.data_exporter import DataExporter
        except ImportError:
            from data_exporter import DataExporter
        ctx.data_exporter = DataExporter(db_path=ctx.config['database_path'])
        ctx.app.config['data_exporter'] = ctx.data_exporter
        logger.info("  ✓ DataExporter")
    except Exception as e:
        logger.warning(f"  [SKIP] DataExporter: {e}")

    try:
        try:
            from Flask.continuous_learning import ContinuousLearningEngine
        except ImportError:
            from continuous_learning import ContinuousLearningEngine
        ctx.continuous_learning = ContinuousLearningEngine(db_manager=ctx.db_manager, sentiment_analyzer=getattr(ctx, 'sentiment_analyzer', None))
        if hasattr(ctx.continuous_learning, 'available') and ctx.continuous_learning.available:
            ctx.app.config['continuous_learning'] = ctx.continuous_learning
            logger.info("  ✓ ContinuousLearning")
        else:
            logger.warning("  [SKIP] ContinuousLearning: PyTorch non disponible")
    except Exception as e:
        logger.warning(f"  [SKIP] ContinuousLearning: {e}")

    # Oracle Prospective — initialiser la DB (idempotent, ne bloque pas le démarrage)
    try:
        from Flask.oracle.oracle_db import init_db as _oracle_init_db
        _oracle_init_db()
        logger.info("  ✓ OracleDB (oracle_signals.db)")
    except Exception as e:
        logger.warning(f"  [SKIP] OracleDB: {e}")