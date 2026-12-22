"""
Module IA (Intelligence Artificielle)
Gestion des services IA, LLM, RAG, analyseurs de sentiment, etc.
"""

import logging
import traceback
from typing import Optional, Any
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_ia(ctx: AppContext) -> AppContext:
    """
    Initialise le module IA en plusieurs étapes avec gestion d'erreurs robuste

    Actions:
    1. Initialisation des services LLM (LlamaClient, PhiAgent)
    2. Initialisation du RAG Pipeline
    3. Initialisation des gestionnaires d'API keys
    4. Initialisation des services IA (Remote LLM, Report Generator)
    5. Initialisation des analyseurs (sentiment, bayésien, corroboration)
    6. Initialisation des routes et services IA

    Args:
        ctx: AppContext avec db_manager et config déjà initialisés

    Returns:
        AppContext avec les composants IA initialisés

    Note: Ce module est très conséquent. Chaque service est initialisé
    séparément avec gestion d'erreurs pour éviter les blocages.
    """
    logger.info("[IA] Initialisation du module IA (haute complexité)...")

    # Garder trace des services créés
    services_created = {}

    try:
        # ============================================================
        # 1. SERVICES IA ET LLM (Fondamentaux)
        # ============================================================
        logger.info("\n[IA-1] Initialisation des services LLM...")

        try:
            from llama_client import get_llama_client
            llama_client = get_llama_client()
            ctx.app.config['LLAMA_CLIENT'] = llama_client
            ctx.llama_client = llama_client
            services_created['llama_client'] = True
            logger.info("  ✓ LlamaClient")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.llama_client import get_llama_client
                llama_client = get_llama_client()
                ctx.app.config['LLAMA_CLIENT'] = llama_client
                ctx.llama_client = llama_client
                services_created['llama_client'] = True
                logger.info("  ✓ LlamaClient (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] LlamaClient: {e}")
                llama_client = None

        # Client assistant dédié — DESACTIVE (LLM reserve aux taches Celery)
        logger.info("  [OFF] AssistantLlamaClient desactive")

        try:
            from phi_agent import get_phi_agent
            phi_agent = get_phi_agent()
            ctx.app.config['PHI_AGENT'] = phi_agent
            ctx.phi_agent = phi_agent
            services_created['phi_agent'] = True
            logger.info("  ✓ PhiAgent")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.phi_agent import get_phi_agent
                phi_agent = get_phi_agent()
                ctx.app.config['PHI_AGENT'] = phi_agent
                ctx.phi_agent = phi_agent
                services_created['phi_agent'] = True
                logger.info("  ✓ PhiAgent (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] PhiAgent: {e}")
                phi_agent = None

        # ============================================================
        # 2. RAG PIPELINE (Contexte enrichi) + RAG INDEXER (FAISS v2)
        # ============================================================
        logger.info("\n[IA-2] Initialisation du RAG Pipeline + Indexer FAISS...")

        try:
            from rag_pipeline import create_rag_pipeline
            rag_pipeline = create_rag_pipeline(db_manager=ctx.db_manager)
            ctx.app.config['RAG_PIPELINE'] = rag_pipeline
            ctx.rag_pipeline = rag_pipeline
            services_created['rag_pipeline'] = True
            logger.info("  ✓ RAG Pipeline")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.rag_pipeline import create_rag_pipeline
                rag_pipeline = create_rag_pipeline(db_manager=ctx.db_manager)
                ctx.app.config['RAG_PIPELINE'] = rag_pipeline
                ctx.rag_pipeline = rag_pipeline
                services_created['rag_pipeline'] = True
                logger.info("  ✓ RAG Pipeline (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] RAG Pipeline: {e}")
                rag_pipeline = None

        # RAG Indexer v2 — FAISS + BGE-M3 (lazy : ne charge PAS le modèle au démarrage)
        rag_indexer = None
        for import_path in ['rag_indexer', 'Flask.rag_indexer']:
            try:
                mod = __import__(import_path, fromlist=['create_rag_indexer'])
                rag_indexer = mod.create_rag_indexer(ctx)
                ctx.app.config['RAG_INDEXER'] = rag_indexer
                ctx.rag_indexer = rag_indexer
                services_created['rag_indexer'] = True
                # RagEmbedder passe uniquement par le service BGE-M3 (pas de modèle local) ; `_can_load` n'existait
                # pas, et l'AttributeError faisait annoncer « [SKIP] RAG Indexer v2 » alors que l'indexeur était
                # installé (journal du serveur, A18, 17/12/2026 : 369 fois en 30 jours).
                backend = getattr(getattr(rag_indexer, 'embedder', None), '_backend', None)
                logger.info(
                    "  ✓ RAG Indexer v2 (FAISS) — service BGE-M3 %s",
                    'joignable' if backend == 'service' else 'pas encore prêt (nouvel essai au premier usage)'
                )
                break
            except (ImportError, ModuleNotFoundError):
                continue
            except Exception as e:
                logger.warning(f"  [SKIP] RAG Indexer v2 ({import_path}): {e}")
                logger.debug(traceback.format_exc())
                break
        if rag_indexer is None and 'rag_indexer' not in services_created:
            logger.warning("  [SKIP] RAG Indexer v2: import échoué (rag_indexer / Flask.rag_indexer)")

        # Injecter l'indexer dans le pipeline si les deux sont disponibles
        if rag_pipeline and rag_indexer:
            rag_pipeline.rag_indexer = rag_indexer
            logger.info("  ✓ RAG Pipeline enrichi avec indexer FAISS")

        # RagQueue + IndexerWorker — réindexation automatique via triggers SQLite
        # Démarré seulement si rag_indexer est disponible
        if rag_indexer:
            for queue_import in ['rag_queue', 'Flask.rag_queue']:
                try:
                    qmod = __import__(queue_import, fromlist=['create_rag_queue', 'create_indexer_worker'])
                    rag_queue = qmod.create_rag_queue(ctx)
                    if rag_queue:
                        rag_worker = qmod.create_indexer_worker(ctx, rag_queue, rag_indexer)
                        ctx.rag_queue = rag_queue
                        ctx.rag_worker = rag_worker
                        ctx.app.config['RAG_QUEUE'] = rag_queue
                        services_created['rag_queue'] = True
                        worker_ok = rag_worker is not None and rag_worker.is_alive()
                        logger.info(
                            f"  ✓ RagQueue (triggers SQLite installés) + IndexerWorker "
                            f"({'actif' if worker_ok else 'inactif'})"
                        )
                    break
                except (ImportError, ModuleNotFoundError):
                    continue
                except Exception as e:
                    logger.warning(f"  [SKIP] RagQueue: {e}")
                    break

        # ============================================================
        # 3. GESTIONNAIRE DE CLÉS API (Dépendance critique)
        # ============================================================
        logger.info("\n[IA-3] Initialisation du gestionnaire API Keys...")

        # Réutiliser l'instance déjà créée par init_services() (singleton)
        api_keys_manager = ctx.app.config.get('api_keys_manager') or ctx.app.config.get('API_KEYS_MANAGER')
        if api_keys_manager is None:
            try:
                from api_keys_manager import get_api_keys_manager
                api_keys_manager = get_api_keys_manager(ctx.db_manager)
            except (ImportError, ModuleNotFoundError):
                try:
                    from Flask.api_keys_manager import get_api_keys_manager
                    api_keys_manager = get_api_keys_manager(ctx.db_manager)
                except Exception as e:
                    logger.warning(f"  [SKIP] API Keys Manager: {e}")
                    api_keys_manager = None

        if api_keys_manager:
            ctx.app.config['API_KEYS_MANAGER'] = api_keys_manager
            ctx.app.config['api_keys_manager'] = api_keys_manager
            ctx.api_keys_manager = api_keys_manager
            services_created['api_keys_manager'] = True
            logger.info("  ✓ API Keys Manager")

        # ============================================================
        # 4. SERVICES IA REMOTE (Dépendance: API Keys Manager)
        # ============================================================
        logger.info("\n[IA-4] Initialisation des services IA distants...")

        if api_keys_manager:
            try:
                from services.remote_llm_service import create_remote_llm_service
                remote_llm_service = create_remote_llm_service(api_keys_manager)
                ctx.app.config['REMOTE_LLM_SERVICE'] = remote_llm_service
                ctx.remote_llm_service = remote_llm_service
                services_created['remote_llm_service'] = True
                logger.info("  ✓ Remote LLM Service")
            except (ImportError, ModuleNotFoundError):
                try:
                    from Flask.services.remote_llm_service import create_remote_llm_service
                    remote_llm_service = create_remote_llm_service(api_keys_manager)
                    ctx.app.config['REMOTE_LLM_SERVICE'] = remote_llm_service
                    ctx.remote_llm_service = remote_llm_service
                    services_created['remote_llm_service'] = True
                    logger.info("  ✓ Remote LLM Service (Flask)")
                except Exception as e:
                    logger.warning(f"  [SKIP] Remote LLM Service: {e}")
                    remote_llm_service = None
            except Exception as e:
                logger.warning(f"  [SKIP] Remote LLM Service: {e}")
                remote_llm_service = None
        else:
            logger.warning("  [SKIP] Remote LLM Service: API Keys Manager non disponible")
            remote_llm_service = None

        # ============================================================
        # 5. DISPATCHER DE RAPPORTS (Dépendances multiples)
        # ============================================================
        logger.info("\n[IA-5] Initialisation du Dispatcher de rapports...")

        # rag_pipeline optionnel : ReportGenerator fonctionne sans lui (mode dégradé gracieux)
        if api_keys_manager:
            try:
                from services.report_generator import create_report_generator
                report_generator = create_report_generator(
                    local_llm_service=llama_client,
                    remote_llm_service=remote_llm_service,
                    rag_pipeline=rag_pipeline,
                    api_keys_manager=api_keys_manager,
                    rag_indexer=rag_indexer
                )
                ctx.app.config['REPORT_GENERATOR'] = report_generator
                ctx.report_generator = report_generator
                services_created['report_generator'] = True
                logger.info("  ✓ Report Generator (dispatcher)")
            except (ImportError, ModuleNotFoundError):
                try:
                    from Flask.services.report_generator import create_report_generator
                    report_generator = create_report_generator(
                        local_llm_service=llama_client,
                        remote_llm_service=remote_llm_service,
                        rag_pipeline=rag_pipeline,
                        api_keys_manager=api_keys_manager,
                        rag_indexer=rag_indexer
                    )
                    ctx.app.config['REPORT_GENERATOR'] = report_generator
                    ctx.report_generator = report_generator
                    services_created['report_generator'] = True
                    logger.info("  ✓ Report Generator (dispatcher, Flask)")
                except Exception as e:
                    logger.warning(f"  [SKIP] Report Generator: {e}")
            except Exception as e:
                logger.warning(f"  [SKIP] Report Generator: {e}")
        else:
            logger.warning("  [SKIP] Report Generator: dépendances manquantes")

        # ============================================================
        # 6. ANALYSEURS DE SENTIMENT (Fondamentaux)
        # ============================================================
        logger.info("\n[IA-6] Initialisation des analyseurs de sentiment...")

        sentiment_analyzer = None
        bayesian_analyzer = None
        corroboration_engine = None
        batch_analyzer = None

        # Réutiliser le singleton créé par init_analyzers (évite double-load RoBERTa)
        sentiment_analyzer = getattr(ctx, 'sentiment_analyzer', None)
        if sentiment_analyzer is None:
            import os
            worker_type = os.environ.get('CELERY_WORKER_TYPE', '')
            if worker_type and worker_type != 'slow':
                logger.info("  [SKIP] SentimentAnalyzer: non requis sur worker %s", worker_type)
            else:
                try:
                    from sentiment_analyzer import SentimentAnalyzer
                    sentiment_analyzer = SentimentAnalyzer()  # singleton __new__
                except Exception as e:
                    logger.warning(f"  [SKIP] SentimentAnalyzer: {e}")
        if sentiment_analyzer:
            ctx.app.config['SENTIMENT_ANALYZER'] = sentiment_analyzer
            ctx.sentiment_analyzer = sentiment_analyzer
            services_created['sentiment_analyzer'] = True
            logger.info("  ✓ SentimentAnalyzer (singleton réutilisé)")

        try:
            from bayesian_analyzer import BayesianSentimentAnalyzer
            bayesian_analyzer = BayesianSentimentAnalyzer()
            ctx.app.config['BAYESIAN_ANALYZER'] = bayesian_analyzer
            ctx.bayesian_analyzer = bayesian_analyzer
            services_created['bayesian_analyzer'] = True
            logger.info("  ✓ BayesianSentimentAnalyzer")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.bayesian_analyzer import BayesianSentimentAnalyzer
                bayesian_analyzer = BayesianSentimentAnalyzer()
                ctx.app.config['BAYESIAN_ANALYZER'] = bayesian_analyzer
                ctx.bayesian_analyzer = bayesian_analyzer
                services_created['bayesian_analyzer'] = True
                logger.info("  ✓ BayesianSentimentAnalyzer (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] BayesianSentimentAnalyzer: {e}")

        try:
            from corroboration_engine import CorroborationEngine
            corroboration_engine = CorroborationEngine()
            ctx.app.config['CORROBORATION_ENGINE'] = corroboration_engine
            ctx.corroboration_engine = corroboration_engine
            services_created['corroboration_engine'] = True
            logger.info("  ✓ CorroborationEngine")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.corroboration_engine import CorroborationEngine
                corroboration_engine = CorroborationEngine()
                ctx.app.config['CORROBORATION_ENGINE'] = corroboration_engine
                ctx.corroboration_engine = corroboration_engine
                services_created['corroboration_engine'] = True
                logger.info("  ✓ CorroborationEngine (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] CorroborationEngine: {e}")

        # Batch Analyzer (dépend des analyseurs)
        if sentiment_analyzer and corroboration_engine and bayesian_analyzer:
            try:
                from batch_sentiment_analyzer import create_batch_analyzer
                batch_analyzer = create_batch_analyzer(
                    sentiment_analyzer,
                    corroboration_engine,
                    bayesian_analyzer
                )
                ctx.app.config['BATCH_ANALYZER'] = batch_analyzer
                ctx.batch_sentiment_analyzer = batch_analyzer
                services_created['batch_analyzer'] = True
                logger.info("  ✓ BatchAnalyzer")
            except (ImportError, ModuleNotFoundError):
                try:
                    from Flask.batch_sentiment_analyzer import create_batch_analyzer
                    batch_analyzer = create_batch_analyzer(
                        sentiment_analyzer,
                        corroboration_engine,
                        bayesian_analyzer
                    )
                    ctx.app.config['BATCH_ANALYZER'] = batch_analyzer
                    ctx.batch_sentiment_analyzer = batch_analyzer
                    services_created['batch_analyzer'] = True
                    logger.info("  ✓ BatchAnalyzer (Flask)")
                except Exception as e:
                    logger.warning(f"  [SKIP] BatchAnalyzer: {e}")
            except Exception as e:
                logger.warning(f"  [SKIP] BatchAnalyzer: {e}")

        # ============================================================
        # 7. APPRENTISSAGE CONTINU (Dépendance: SentimentAnalyzer)
        # ============================================================
        logger.info("\n[IA-7] Initialisation de l'apprentissage continu...")

        learning_engine = None
        if sentiment_analyzer:
            try:
                from continuous_learning import start_passive_learning, get_learning_engine
                learning_engine = start_passive_learning(ctx.db_manager, sentiment_analyzer)
                ctx.app.config['LEARNING_ENGINE'] = learning_engine
                ctx.continuous_learning = learning_engine
                services_created['learning_engine'] = True
                logger.info("  ✓ Continuous Learning Engine")
            except (ImportError, ModuleNotFoundError):
                try:
                    from Flask.continuous_learning import start_passive_learning, get_learning_engine
                    learning_engine = start_passive_learning(ctx.db_manager, sentiment_analyzer)
                    ctx.app.config['LEARNING_ENGINE'] = learning_engine
                    ctx.continuous_learning = learning_engine
                    services_created['learning_engine'] = True
                    logger.info("  ✓ Continuous Learning Engine (Flask)")
                except Exception as e:
                    logger.warning(f"  [SKIP] Learning Engine: {e}")
            except Exception as e:
                logger.warning(f"  [SKIP] Learning Engine: {e}")
        else:
            logger.warning("  [SKIP] Learning Engine: SentimentAnalyzer non disponible")

        # ============================================================
        # 8. ROUTES ET BLUEPRINTS IA
        # ============================================================
        logger.info("\n[IA-8] Initialisation des routes et blueprints...")

        # 8.1 Routes API Keys Manager
        try:
            from routes_api_keys import init_api_keys_routes
            init_api_keys_routes(ctx.app, ctx.db_manager)
            logger.info("  ✓ Routes API Keys Manager")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.routes_api_keys import init_api_keys_routes
                init_api_keys_routes(ctx.app, ctx.db_manager)
                logger.info("  ✓ Routes API Keys Manager (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] Routes API Keys Manager: {e}")
        except Exception as e:
            logger.warning(f"  [SKIP] Routes API Keys Manager: {e}")

        # 8.2 Assistant IA — DESACTIVE (modele LLM partage, queue saturee)
        # Le blueprint n'est plus enregistre pour eviter les requetes /api/assistant/*
        logger.info("  [OFF] Assistant IA Blueprint desactive (LLM reserve aux taches Celery)")

        # 8.3 Routes Apprentissage
        try:
            from learning_routes import create_learning_blueprint
            learning_bp = create_learning_blueprint(ctx.db_manager)
            ctx.app.register_blueprint(learning_bp)
            if not hasattr(ctx, 'ia_module') or ctx.ia_module is None:
                ctx.ia_module = {}
            ctx.ia_module['learning_blueprint'] = learning_bp
            logger.info("  ✓ Learning Blueprint")
        except (ImportError, ModuleNotFoundError):
            try:
                from Flask.learning_routes import create_learning_blueprint
                learning_bp = create_learning_blueprint(ctx.db_manager)
                ctx.app.register_blueprint(learning_bp)
                if not hasattr(ctx, 'ia_module') or ctx.ia_module is None:
                    ctx.ia_module = {}
                ctx.ia_module['learning_blueprint'] = learning_bp
                logger.info("  ✓ Learning Blueprint (Flask)")
            except Exception as e:
                logger.warning(f"  [SKIP] Learning Blueprint: {e}")
        except Exception as e:
            logger.warning(f"  [SKIP] Learning Blueprint: {e}")

        # ============================================================
        # 9. DEV CLI AGENT (Remplace Dev Assistant + Phi local)
        # ============================================================
        # NOTE: Le Dev CLI Agent est maintenant un process séparé
        # Ses routes sont initialisées directement dans app_factory.py
        # via init_dev_cli_routes(). Le Phi local (Qwen 2B) a été supprimé
        # car il consommait ~873 MB RAM pour un raisonnement médiocre.
        # Le CLI agent utilise l'IA distante (OpenRouter/Anthropic) directement.
        logger.info("\n[IA-9] Dev CLI Agent: routes initialisées par app_factory.py (sauté ici)")

        # NOTE: Les routes IA (generate-ia-report, generate-deep-analysis, etc.)
        # sont enregistrées par register_advanced_routes() dans app_factory.py
        # après init_ia(), pour garantir que report_generator est disponible.

        # ============================================================
        # 10. STOCKAGE DANS LE CONTEXTE
        # ============================================================
        logger.info("\n[IA-10] Stockage des composants dans le contexte...")

        # Stockage des analyseurs dans le contexte pour référence
        if sentiment_analyzer:
            ctx.sentiment_analyzer = sentiment_analyzer
        if bayesian_analyzer:
            ctx.bayesian_analyzer = bayesian_analyzer
        if corroboration_engine:
            ctx.corroboration_engine = corroboration_engine
        if batch_analyzer:
            ctx.batch_sentiment_analyzer = batch_analyzer

        # Stockage du statut du module
        total_services = len(services_created)
        successful_services = sum(services_created.values())

        ctx.ia_module = {
            'initialized': True,
            'services_created': services_created,
            'stats': {
                'total': total_services,
                'successful': successful_services,
                'failed': total_services - successful_services
            }
        }

        logger.info(f"[OK] Module IA initialisé avec {successful_services}/{total_services} services")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation du module IA: {e}", exc_info=True)

        # Marquer le module comme non initialisé
        ctx.ia_module = {
            'initialized': False,
            'error': str(e),
            'traceback': traceback.format_exc()
        }

        return ctx
