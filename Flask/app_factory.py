# Flask/app_factory_new.py
"""
Factory simplifié pour créer l'application GEOPOL
Architecture modulaire avec AppContext (version en cours de construction)
"""

import logging
import sys
import os
from flask import Flask

# Ajout de la racine du projet au PYTHONPATH
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# Charger le .env (dev local + fallback prod si EnvironmentFile absent)
_dotenv_path = os.path.join(project_root, '.env')
if os.path.isfile(_dotenv_path):
    try:
        from dotenv import load_dotenv
        load_dotenv(_dotenv_path, override=False)
    except ImportError:
        pass  # python-dotenv absent — les vars viennent de l'env système

# Configuration basique du logging pour voir les étapes
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

# Pré-chargement de faiss-cpu AVANT les modules lourds (RoBERTa, spaCy, BGE-M3)
# pour éviter les échecs d'import causés par la saturation RAM sur machines légères
try:
    import faiss  # noqa: F401 — pré-chargement en cache sys.modules
    logging.getLogger(__name__).info(f"[FAISS] Pré-chargé: {faiss.__file__}")
except ImportError:
    logging.getLogger(__name__).warning("[FAISS] faiss-cpu non disponible — RAG FAISS désactivé")

from Flask.init.core import init_core
from Flask.init.database import init_database
from Flask.init.analyzers import init_analyzers
from Flask.init.services import init_services
from Flask.modules.auth import init_auth          # Module Auth - inscription/connexion
from Flask.modules.core import init_core_module  # Module core - fonctionnalités centrales
from Flask.modules.geopolitical import init_geopolitical
from Flask.modules.economic import init_economic
from Flask.modules.alerts import init_alerts
from Flask.modules.osome import init_osome
from Flask.modules.demographic import init_demographic
from Flask.modules.ia import init_ia  # Module conséquent - initialisation progressive
from Flask.modules.rss import init_rss  # Module critique - gestion des flux RSS
from Flask.modules.satellite import init_satellite  # Module imagerie satellite
from Flask.modules.exports import init_exports  # Module exports & sauvegardes
from Flask.modules.sdr import init_sdr  # Module SDR - Software Defined Radio
from Flask.modules.security_governance import init_security_governance  # Module Security & Governance
from Flask.modules.relations import init_relations  # Module Relations entre États (mesures d'État, API /relations)
from Flask.modules.weak_signals import init_weak_signals  # Module Signaux faibles (API /signals)
from Flask.modules.thematic import init_thematic  # Module Thematic Analysis
from Flask.modules.politico_meter import init_politico_meter  # Module Politico-meter
from Flask.modules.investo_meter import init_investo_meter  # Module Investo-meter
from Flask.modules.tradebot import init_tradebot  # Module Trade-Bot P0
from Flask.modules.pattern_engine import init_pattern_engine  # Module Causal Pattern Engine
from Flask.modules.maslow import init_maslow  # Module Maslow Souverain
from Flask.modules.misc_routes import init_misc_routes  # Module Misc Routes
from Flask.modules.diagnostics import init_diagnostics  # Module Diagnostics & Health Checks
from Flask.modules.api_monitoring import init_api_monitoring  # Module API Monitoring
from Flask.modules.main import init_main  # Module Main - Pages principales HTML
from Flask.modules.articles import init_articles  # Module Articles - Gestion articles RSS
from Flask.modules.indicators import init_indicators  # Module Indicators - Statistiques & indicateurs
from Flask.modules.cartographie import init_cartographie  # Module Cartographie - Visualisation géopolitique
from Flask.modules.ia_config import init_ia_config  # Module IA Configuration - Configuration avancée des providers IA
from Flask.modules.academy import init_academy  # Module Academy - tutoriels & cours
from Flask.archiviste_v4 import create_archiviste_v4_blueprint  # Module Archiviste V4
from Flask.dev_cli.routes import init_dev_cli_routes  # Module Dev CLI Agent
from Flask.modules.core.omega_routes import create_omega_blueprint  # Omega Engine routes
from Flask.settings_routes import create_settings_blueprint  # Settings globaux
from Flask.modules.core.settings_service import SettingsService  # Settings service

logger = logging.getLogger(__name__)


def create_app(worker_type=None) -> Flask:
    """
    Crée et configure l'application GEOPOL en utilisant la nouvelle architecture.

    Args:
        worker_type: None (gunicorn = tout), ou 'slow'/'data'/'llm'/'stream'/'worker'
                     pour ne charger que les modules nécessaires au worker Celery.
                     Lit CELERY_WORKER_TYPE si non fourni.

    Returns:
        Flask: Application configurée et prête
    """
    import os
    if worker_type is None:
        worker_type = os.environ.get('CELERY_WORKER_TYPE')

    # Profils de modules par type de worker Celery
    # None = gunicorn ou inconnu -> tout charger
    WORKER_PROFILES = {
        'slow':   ['analyzers', 'thematic'],  # security_governance retire — aucune tache slow ne l'utilise (gain ~1.5G)
        'data':   ['analyzers', 'services', 'auth', 'core_module', 'economic', 'investo_meter',
                   'security_governance', 'politico_meter', 'maslow',
                   'pattern_engine', 'geopolitical', 'satellite', 'sdr',
                   'demographic', 'alerts', 'osome', 'flux', 'thematic',
                   'tradebot', 'rss'],
        'llm':    ['services', 'ia', 'investo_meter', 'thematic', 'auth', 'core_module'],  # analyzers retire — init_ia skip SentimentAnalyzer sur llm
        'stream': [],  # core + database seulement
        'worker': ['services', 'auth', 'core_module', 'geopolitical',
                   'economic', 'alerts', 'osome', 'rss', 'thematic',
                   'security_governance', 'pattern_engine', 'investo_meter',
                   'tradebot', 'politico_meter', 'maslow', 'demographic'],  # analyzers retire — aucune tache celery n'utilise RoBERTa
    }

    modules = WORKER_PROFILES.get(worker_type)
    load_all = modules is None  # None = gunicorn, tout charger

    def _need(mod_name):
        """Retourne True si le module doit être chargé pour ce profil."""
        return load_all or mod_name in modules

    _profile_label = worker_type or 'full'
    logger.info("\n" + "="*70)
    logger.info(f"GEOPOL - Création de l'application (profil={_profile_label})")
    logger.info("="*70)

    # 1. Initialiser le noyau
    ctx = init_core()

    # 2. Initialiser la base de données
    ctx = init_database(ctx)

    # 3. Initialiser les analyseurs (SpaCy, RoBERTa, BGE-M3)
    if _need('analyzers'):
        ctx = init_analyzers(ctx)
    else:
        logger.info(f"[SKIP] init_analyzers (profil={_profile_label})")

    # 3.5. Acquérir le lock scheduler AVANT les services
    # Les modules (auth, alerts, osome) vérifient _scheduler_lock_fd pour
    # ne démarrer leurs threads schedulers que dans un seul worker gunicorn.
    # En mode Celery : pas de lock, pas de threads — Beat gère tout.
    import os
    _use_celery = os.environ.get('USE_CELERY') == '1'
    if _use_celery:
        logger.info('[LOCK] Mode Celery — pas de lock scheduler (Beat gère les tâches)')
    else:
        try:
            import fcntl
            _sched_lock_file = open('/tmp/geopol_scheduler.lock', 'w')
            try:
                fcntl.flock(_sched_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                ctx.app.config['_scheduler_lock_fd'] = _sched_lock_file
                logger.info('[LOCK] Ce worker est propriétaire du scheduler lock')
            except IOError:
                _sched_lock_file.close()
                logger.info('[LOCK] Worker secondaire — pas de schedulers')
        except Exception as e:
            logger.warning(f'[LOCK] Lock non disponible: {e}')

    # 4. Initialiser les services (connecteurs API, LLM, etc.)
    if _need('services'):
        ctx = init_services(ctx)
    else:
        logger.info(f"[SKIP] init_services (profil={_profile_label})")

    # 4.5. Authentification (Flask-Login)
    if _need('auth'):
        logger.info("\n[AUTH] Initialisation du module authentification...")
        ctx = init_auth(ctx)
    else:
        logger.info(f"[SKIP] init_auth (profil={_profile_label})")

    # 4.6. Initialiser le module core (fonctionnalités centrales)
    if _need('core_module'):
        logger.info("\n[CORE] Initialisation du module core...")
        ctx = init_core_module(ctx)
    else:
        logger.info(f"[SKIP] init_core_module (profil={_profile_label})")

    # 5. Initialiser les modules fonctionnels (conditionnel par profil worker)
    _skipped = []

    def _init_module(name, init_fn, ctx_ref):
        if _need(name):
            return init_fn(ctx_ref)
        else:
            _skipped.append(name)
            return ctx_ref

    logger.info(f"\n[MODULES] Initialisation des modules (profil={_profile_label})...")
    ctx = _init_module('geopolitical', init_geopolitical, ctx)
    ctx = _init_module('economic', init_economic, ctx)
    ctx = _init_module('alerts', init_alerts, ctx)
    ctx = _init_module('osome', init_osome, ctx)
    ctx = _init_module('demographic', init_demographic, ctx)
    ctx = _init_module('ia', init_ia, ctx)

    # Routes IA avancées (après init_ia qui crée report_generator)
    if _need('ia'):
        try:
            from Flask.init.advanced_routes import register_advanced_routes
            ctx = register_advanced_routes(ctx)
        except Exception as e:
            logger.warning(f"[SKIP] Routes IA avancées: {e}")

    # RAG Indexer standalone pour slow-worker UNIQUEMENT
    # (slow-worker a besoin de BGE-M3 pour reindex_incremental/reindex_full)
    # NB: ne PAS charger sur data/worker — l'import tire sentence_transformers→torch (~1.5G)
    if worker_type == 'slow' and not getattr(ctx, 'rag_indexer', None):
        try:
            for import_path in ['rag_indexer', 'Flask.rag_indexer']:
                try:
                    mod = __import__(import_path, fromlist=['create_rag_indexer'])
                    rag_indexer = mod.create_rag_indexer(ctx)
                    ctx.app.config['RAG_INDEXER'] = rag_indexer
                    ctx.rag_indexer = rag_indexer
                    logger.info("  ✓ RAG Indexer v2 (standalone, BGE-M3 lazy)")
                    break
                except (ImportError, ModuleNotFoundError):
                    continue
        except Exception as e:
            logger.warning(f"  [SKIP] RAG Indexer standalone: {e}")

    # SpaCy NER direct pour data-worker (refresh_local_conflicts a besoin de NER)
    # On charge SEULEMENT l'entity_extractor (~50M), PAS RoBERTa (~1.5G)
    if worker_type == 'data' and not getattr(ctx, 'entity_extractor', None):
        try:
            from Flask.geopolitical_entity_extractor import GeopoliticalEntityExtractor
            ext = GeopoliticalEntityExtractor()
            ctx.app.config['entity_extractor'] = ext
            ctx.entity_extractor = ext
            logger.info("  ✓ SpaCy NER direct (data-worker, sans RoBERTa)")
        except Exception as e:
            logger.warning(f"  [SKIP] SpaCy NER data-worker: {e}")

    ctx = _init_module('rss', init_rss, ctx)
    ctx = _init_module('satellite', init_satellite, ctx)
    ctx = _init_module('exports', init_exports, ctx)
    ctx = _init_module('sdr', init_sdr, ctx)
    ctx = _init_module('security_governance', init_security_governance, ctx)

    # Si 'thematic' est demandé SANS 'analyzers', init les managers thématiques légers
    # (ThemeAnalyzer, ThemeManager, ThemeManagerAdvanced — DB only, pas de ML)
    if _need('thematic') and not _need('analyzers'):
        from Flask.init.analyzers import _init_thematic_analyzers
        _init_thematic_analyzers(ctx)

    ctx = _init_module('thematic', init_thematic, ctx)
    ctx = _init_module('politico_meter', init_politico_meter, ctx)
    ctx = _init_module('investo_meter', init_investo_meter, ctx)
    ctx = _init_module('tradebot', init_tradebot, ctx)
    ctx = _init_module('pattern_engine', init_pattern_engine, ctx)
    ctx = _init_module('maslow', init_maslow, ctx)
    ctx = _init_module('api_monitoring', init_api_monitoring, ctx)
    ctx = _init_module('misc_routes', init_misc_routes, ctx)
    ctx = _init_module('main', init_main, ctx)
    ctx = _init_module('articles', init_articles, ctx)
    ctx = _init_module('indicators', init_indicators, ctx)
    ctx = _init_module('cartographie', init_cartographie, ctx)
    ctx = _init_module('relations', init_relations, ctx)
    ctx = _init_module('weak_signals', init_weak_signals, ctx)

    if _skipped:
        logger.info(f"[SKIP] {len(_skipped)} modules non chargés (profil={_profile_label}): {', '.join(_skipped)}")

    # ── APP_CONTEXT : expose le contexte a TOUS les profils (workers inclus) ──
    # Requis par MetaAnalyst (Trade-Bot), Oracle, rapports IA, etc.
    ctx.app.config['APP_CONTEXT'] = ctx

    # ── Sections suivantes : HTTP-only (gunicorn) ou workers qui en ont besoin ──
    # Les workers Celery n'ont PAS besoin des blueprints HTTP, overlays, bots push, etc.
    _is_worker = worker_type is not None

    if not _is_worker:
        # Module IA Configuration
        logger.info("\n[IA_CONFIG] Initialisation du module IA Configuration...")
        try:
            ctx = init_ia_config(ctx)
            logger.info("[OK] Module IA Configuration initialisé")
        except Exception as e:
            logger.warning(f"[SKIP] Module IA Configuration: {e}")

        # Module Academy (tutoriels & cours)
        logger.info("\n[ACADEMY] Initialisation du module Academy...")
        try:
            init_academy(ctx.app)
        except Exception as e:
            logger.warning(f"[SKIP] Module Academy: {e}")

        # Module Archiviste V4
        logger.info("\n[ARCHIVISTE-V4] Initialisation du module Archiviste V4...")
        try:
            sentiment_analyzer = getattr(ctx, 'sentiment_analyzer', None)
            rag_indexer = getattr(ctx, 'rag_indexer', None)
            archiviste_v4_bp = create_archiviste_v4_blueprint(ctx.db_manager, sentiment_analyzer, rag_indexer)
            ctx.app.register_blueprint(archiviste_v4_bp, url_prefix='/archiviste-v4')
            logger.info("[OK] Module Archiviste V4 initialisé avec blueprint /archiviste-v4")
        except Exception as e:
            logger.warning(f"[SKIP] Module Archiviste V4: {e}")

        # Module Dev CLI Agent
        if os.environ.get('DISABLE_DEV_CLI') != '1':
            logger.info("\n[DEV-CLI] Initialisation du module Dev CLI Agent...")
            try:
                init_dev_cli_routes(ctx.app)
                logger.info("[OK] Module Dev CLI Agent initialisé avec blueprint /dev-cli")
            except Exception as e:
                logger.warning(f"[SKIP] Module Dev CLI Agent: {e}")
        else:
            logger.info("[SKIP] Module Dev CLI Agent désactivé (DISABLE_DEV_CLI=1)")

        # Overlays
        import Flask.geopol_data.overlay_manager as _overlay_mod
        try:
            from Flask.modules.satellite.connectors.open_meteo import OpenMeteoConnector
            _connector = OpenMeteoConnector()
            _open_meteo_ok = _connector.test_connection()
            _overlay_mod.OPEN_METEO_AVAILABLE = _open_meteo_ok
            logger.info(f"[OPEN_METEO] Disponibilité: {'OUI' if _open_meteo_ok else 'NON'}")
        except Exception as e:
            _overlay_mod.OPEN_METEO_AVAILABLE = False
            logger.warning(f"[OPEN_METEO] Erreur lors de la vérification: {e}")

        try:
            from Flask.sdr.services.dashboard_manager import DashboardManager
            _sdr_ok = DashboardManager.is_available()
            _overlay_mod.SDR_AVAILABLE = _sdr_ok
            logger.info(f"[SDR] Disponibilité: {'OUI' if _sdr_ok else 'NON'}")
        except Exception as e:
            _overlay_mod.SDR_AVAILABLE = False
            logger.warning(f"[SDR] Erreur lors de la vérification: {e}")

        # Omega Engine
        logger.info("\n[OMEGA] Initialisation du Omega Engine...")
        try:
            from Flask.lib.omega_memory import omega_memory
            from Flask.lib.omega_collector import omega_collector
            from Flask.lib.omega_digest import omega_digest
            omega_memory.init_app(ctx.app)
            omega_collector.init_app(ctx.app)
            omega_digest.init_app(ctx.app)
            ctx.app.config['APP_CONTEXT'] = ctx
            omega_bp = create_omega_blueprint(ctx)
            ctx.app.register_blueprint(omega_bp)

            # Le chat OMEGA et ses routes ont été retirés le 10 octobre 2026 (chantier LLM, lot 2) : dernier état sous
            # l'étiquette git « avant-retrait-chat-omega ».

            @ctx.app.route('/omega/network')
            def omega_network_page():
                from flask import render_template
                return render_template('omega_network.html')

            logger.info("[OK] Omega Engine initialisé (/api/omega + SSE + /omega/network)")
        except Exception as e:
            logger.warning(f"[SKIP] Omega Engine: {e}")

        # QuotaBudgetTracker
        try:
            from Flask.lib.quota_tracker import quota_tracker
            quota_tracker.init_app(ctx.app)
            logger.info('[OK] QuotaBudgetTracker initialisé (instance/quota.db)')
        except Exception as e:
            logger.warning(f'[SKIP] QuotaBudgetTracker: {e}')

        # Settings globaux
        try:
            settings_service = SettingsService(ctx.db_manager)
            ctx.settings_service = settings_service
            ctx.app.config['settings_service'] = settings_service
            settings_bp = create_settings_blueprint(ctx.db_manager, settings_service)
            ctx.app.register_blueprint(settings_bp)
            logger.info('[OK] Settings globaux initialisés (/api/settings)')
        except Exception as e:
            logger.warning(f'[SKIP] Settings globaux: {e}')

        # Oracle Prospective
        try:
            from Flask.oracle.routes import oracle_bp
            ctx.app.register_blueprint(oracle_bp)
            logger.info('[OK] Oracle Prospective initialisé (/oracle/*)')
        except Exception as e:
            logger.warning(f'[SKIP] Oracle routes: {e}')

        # Bots push — Telegram + Discord
        logger.info("\n[ALERTS] Initialisation des bots push (P4)...")
        try:
            from Flask.lib.alerts.alert_evaluator import alert_evaluator
            from Flask.lib.alerts.telegram_bot    import telegram_alerter
            from Flask.lib.alerts.discord_bot     import discord_alerter
            alert_evaluator.init_app(ctx.app)
            telegram_alerter.init_app(ctx.app)
            discord_alerter.init_app(ctx.app)
            telegram_alerter.start_polling()
            logger.info("[OK] Bots push initialisés (Telegram=%s, Discord=%s)",
                        telegram_alerter.is_enabled, discord_alerter.is_enabled)
        except Exception as e:
            logger.warning(f"[SKIP] Bots push: {e}")

        # Module Diagnostics (après tous les modules)
        ctx = init_diagnostics(ctx)

    else:
        logger.info(f"[SKIP] Blueprints HTTP, Omega, Overlays, Bots push (profil={_profile_label})")

    # ── Scheduler : Celery Beat (si Redis dispo) ou APScheduler (fallback) ──
    _use_celery = os.environ.get('USE_CELERY') == '1'
    _is_preload = os.environ.get('GUNICORN_PRELOAD') == '1'

    if _use_celery and not _is_worker:
        # Celery mode — uniquement pour gunicorn (liaison Flask↔Celery)
        try:
            from Flask.celery_app import make_celery
            celery = make_celery(ctx.app)
            ctx.app.config['CELERY'] = celery
            logger.info('[OK] Celery initialisé — scheduler délégué à Celery Beat')
        except Exception as e:
            logger.warning(f'[SKIP] Celery non disponible, fallback APScheduler: {e}')
            _use_celery = False

    if not _use_celery and not _is_worker:
        # Fallback APScheduler (dev local ou si Redis indisponible)
        if not _is_preload and ctx.app.config.get('_scheduler_lock_fd'):
            try:
                from Flask.scheduled_jobs import init_scheduler
                init_scheduler(ctx.app)
                logger.info('[OK] Scheduler APScheduler démarré (worker propriétaire du lock)')
            except Exception as e:
                logger.warning(f'[SKIP] Scheduler non démarré: {e}')
        elif _is_preload:
            logger.info('[SKIP] Scheduler — sera démarré dans post_fork (preload mode)')
        else:
            logger.info('[SKIP] Scheduler APScheduler — worker secondaire')

    # Jeton des appels internes (DS_Agent → API protégées), créé au premier démarrage
    try:
        from Flask.utils.internal_token import ensure_token
        ensure_token()
    except Exception as e:
        logger.warning(f'[SKIP] Jeton interne non créé: {e}')

    logger.info(f"\n[OK] Application créée (profil={_profile_label}).")
    logger.info("="*70 + "\n")

    return ctx.app

# Pour permettre un test rapide de ce fichier
if __name__ == '__main__':
    logger.info("Lancement du test de create_app()...")
    app = create_app()
    
    # Lister les routes pour vérifier que les blueprints sont enregistrés
    for rule in app.url_map.iter_rules():
        logger.info(f"Route enregistrée: {rule.endpoint} -> {rule.rule} ({', '.join(rule.methods)})")

    logger.info("\nTest de create_app() terminé. Si vous voyez les routes ci-dessus, c'est un succès.")
