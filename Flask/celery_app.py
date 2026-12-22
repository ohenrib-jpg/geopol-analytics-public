"""
Celery Factory pour GEOPOL Analytics
Sépare les tâches lourdes (NLP, RAG, APIs) du serveur HTTP (gunicorn).
"""

import os
import sys
import logging
from celery import Celery

# Ajouter les chemins au PYTHONPATH (identique à app_factory.py)
# Nécessaire pour les imports sans préfixe (yfinance_connector, cache_manager, etc.)
_project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
_flask_dir = os.path.dirname(__file__)
for _p in [_project_root, _flask_dir]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

logger = logging.getLogger(__name__)

# URL Redis (configurable via .env)
REDIS_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
REDIS_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/1')


# Pic de mémoire résidente (Ko) au-delà duquel un processus enfant est remplacé après sa tâche, par profil de worker
# (variable CELERY_WORKER_TYPE de l'unité systemd). Voir worker_max_memory_per_child ci-dessous.
_MAX_MEMORY_PER_CHILD_KIB = {'data': 2_000_000}


def make_celery(app=None):
    """
    Crée une instance Celery liée à l'app Flask.
    Si app est None, crée une instance standalone (pour les workers).
    """
    celery = Celery(
        'geopol',
        broker=REDIS_URL,
        backend=REDIS_BACKEND,
    )

    # Configuration Celery
    celery.conf.update(
        # Sérialisation
        task_serializer='json',
        result_serializer='json',
        accept_content=['json'],

        # Timezone — enable_utc=True obligatoire pour que Beat ancre
        # les timestamps en UTC (évite les drifts DST/timezone)
        timezone='Europe/Paris',
        enable_utc=True,

        # Résultats
        result_expires=3600,  # 1h

        # ── Routage des tâches par queue ────────────────────────────────────────
        # Queue 'celery' → worker concurrency=2 (tâches rapides ≤300s : marchés, RSS, social, carte, météo, ticker, alertes, OMEGA)
        # Queue 'slow'   → worker concurrency=1 (tâches lourdes >300s sorties de celery : RAG, GDELT signals, NER, conflits)
        # Queue 'data'   → worker concurrency=2 (batch : SDR, sécurité, Investo, Flux, strategic-deps, Politico)
        # Queue 'llm'    → worker concurrency=1 (accès séquentiel au modèle GGUF + rapports IA)
        # Queue 'stream' → worker concurrency=3 (WebSockets longs : AIS, Blitzortung, OpenSky)
        task_routes={
            # Tâches streaming longue durée
            'Flask.tasks.scheduled_tasks.ais_snapshot':       {'queue': 'stream'},
            'Flask.tasks.scheduled_tasks.lightning_snapshot': {'queue': 'stream'},
            'Flask.tasks.scheduled_tasks.opensky_snapshot':   {'queue': 'stream'},
            # Inférence LLM séquentielle
            'tasks.oracle.run_pipeline':                {'queue': 'llm'},
            'Flask.tasks.ds_agent_tasks.ds_agent_cycle': {'queue': 'llm'},
            'tasks.ia.generate_report':                 {'queue': 'llm'},
            'tasks.ia.translate_report':                {'queue': 'llm'},
            'geopol.investo.generate_daily_report':     {'queue': 'llm'},
            'geopol.investo.precompute_insight':        {'queue': 'llm'},    # LLM insight 4x/jour
            # Oracle validate + lora → data (pas de LLM, sklearn/stats only)
            'tasks.oracle.validate_forecasts':          {'queue': 'data'},
            'tasks.oracle.lora_calibrate':              {'queue': 'data'},
            # Batch lourd → data worker (SDR, sécurité, RAG, Investo, Flux, strategic-deps, Politico)
            'Flask.tasks.sdr_tasks.fft_spectrum_scan':           {'queue': 'data'},
            'Flask.tasks.sdr_tasks.fft_daily_summary':           {'queue': 'data'},
            'Flask.tasks.sdr_tasks.channel_calibration_scan':    {'queue': 'data'},
            'Flask.tasks.sdr_tasks.fetch_space_weather':         {'queue': 'data'},
            'Flask.tasks.sdr_tasks.fetch_radiation_monitors':   {'queue': 'data'},
            'geopol.maslow.compute_pyramid':                    {'queue': 'data'},   # Redis reads + math, pas de ML
            'geopol.maslow.compute_social_bridge':              {'queue': 'data'},   # SQL AVG, pas de ML
            'geopol.maslow.compute_social_bridge_us':           {'queue': 'data'},   # SQL AVG, pas de ML
            'geopol.maslow.compute_gdelt_macro_bridge':         {'queue': 'data'},   # Redis reads, pas de ML
            'geopol.maslow.compute_rss_cohesion_bridge':        {'queue': 'data'},   # SQL + string ops, pas de ML
            'geopol.maslow.fetch_dares_chomage':                {'queue': 'data'},
            'geopol.maslow.fetch_melodi_etat_civil':            {'queue': 'data'},
            'geopol.maslow.fetch_dvf_affordability':            {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.batch_refresh_yfinance':             {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_flux_risk':              {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_flux_prices':            {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_flux_macro':             {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_flux_trade':             {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.compute_trade_alerts':             {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_flux_akshare':           {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_akshare_strategic':     {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_akshare_carry_trade':   {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_akshare_strategic_indices': {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_hhi_temporal':           {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.compute_stress_index':              {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.update_gdelt_conflicts':              {'queue': 'data'},   # HTTP GDELT API, pas de ML
            'Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals':     {'queue': 'data'},   # HTTP GDELT + sleeps, pas de ML
            'Flask.tasks.scheduled_tasks.precompute_narrative_patterns':     {'queue': 'slow'},   # SpaCy NER — LEGITIME
            'Flask.tasks.scheduled_tasks.precompute_archiviste_contexts':    {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.nber_enrich_and_ingest':            {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.imf_elibrary_enrich':              {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.herodote_enrich_and_ingest':       {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.persee_enrich_and_ingest':        {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.archiviste_ensure_seeded':         {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.archiviste_ingest_local_sources':  {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.boj_snapshot':                      {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.resonance_compute':                 {'queue': 'data'},   # scipy Spearman, pas de ML
            'Flask.tasks.scheduled_tasks.promote_omega_correlations':       {'queue': 'data'},   # SQLite + Redis, pas de ML
            'Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores': {'queue': 'data'},
            'Flask.tasks.strategic_deps_tasks.snapshot_vulnerability_scores':   {'queue': 'data'},
            'Flask.tasks.strategic_deps_tasks.precompute_price_enrichment':     {'queue': 'data'},
            'Flask.tasks.event_detector_tasks.detect_events':                {'queue': 'data'},
            'Flask.tasks.event_detector_tasks.maintain_strategic_events':     {'queue': 'data'},
            'Flask.tasks.learning_tasks.trigger_continuous_learning':         {'queue': 'slow'},   # PyTorch RoBERTa rétro-action — ML
            'geopol.rag.reindex_incremental':           {'queue': 'slow'},   # BGE-M3 ONNX — slow est le seul a charger RAG_INDEXER
            'geopol.rag.reindex_full':                  {'queue': 'slow'},   # BGE-M3 ONNX — slow est le seul a charger RAG_INDEXER
            'geopol.rag.reindex_one_domain':            {'queue': 'slow'},   # un domaine par tâche (chaîne du dimanche)
            'geopol.rag.dedupe_indexes':                {'queue': 'slow'},   # ponctuel, sans revectoriser
            'geopol.hf.ingest_datasets':                {'queue': 'data'},   # I/O-bound (download + SQLite), pas de ML
            'geopol.investo.precompute_board':          {'queue': 'data'},
            'geopol.relations.collect_state_measures':  {'queue': 'data'},   # HTTP + PostgreSQL, sans contexte d'application
            'geopol.relations.collect_gdelt':           {'queue': 'data'},   # fichiers GDELT ouverts + PostgreSQL
            'geopol.relations.gdelt_backfill':          {'queue': 'data'},
            'geopol.relations.collect_un_security_council': {'queue': 'data'},   # documents officiels de l'ONU + PostgreSQL
            'geopol.archive.archive_volatile_series':   {'queue': 'data'},   # Redis/SQLite -> PostgreSQL, sans contexte d'application
            'geopol.archive.record_daily_prices':       {'queue': 'slow'},   # cours quotidiens (yFinance) -> PostgreSQL : plusieurs minutes, pas les 2 places de `data`
            'geopol.weak_signals.record_and_detect':    {'queue': 'data'},   # séries quotidiennes -> PostgreSQL, détection des écarts
            'geopol.investo.precompute_sectors':        {'queue': 'data'},
            'geopol.investo.precompute_macro_pulse':    {'queue': 'data'},
            'geopol.investo.precompute_facteur_z':      {'queue': 'data'},
            'geopol.investo.precompute_sector_intel':   {'queue': 'data'},
            'geopol.investo.precompute_history':        {'queue': 'data'},
            'geopol.investo.precompute_macro_sources':  {'queue': 'data'},
            'geopol.investo.prehydrate_caches':         {'queue': 'data'},
            'geopol.investo.snapshot_risk_daily':       {'queue': 'data'},
            'geopol.investo.precompute_conflict_index': {'queue': 'data'},   # HTTP ACLED/UCDP/WGI + openpyxl
            # Trade-Bot : worker propre (geopol-tradebot-worker, décision de l'auteur du 07/11/2026). Ses tâches à l'heure
            # attendaient derrière les tâches longues de `data` ; les deux moteurs changent de file ensemble.
            'geopol.tradebot.periodic_scan':            {'queue': 'tradebot'},
            'geopol.tradebot.build_trigger_context':    {'queue': 'tradebot'},
            'geopol.tradebot.record_recommendation':    {'queue': 'tradebot'},
            'geopol.tradebot.validate_outcomes':        {'queue': 'tradebot'},
            'geopol.tradebot.daily_snapshot':           {'queue': 'tradebot'},
            'geopol.tradebot.mark_to_market':           {'queue': 'tradebot'},
            'geopol.tradebot.calibrate_confidence':     {'queue': 'tradebot'},
            'geopol.tradebot.v2_decide':                {'queue': 'tradebot'},
            'geopol.tradebot.v2_manage_positions':      {'queue': 'tradebot'},
            'geopol.tradebot.sector_step':              {'queue': 'tradebot'},
            'Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts': {'queue': 'slow'},   # UCDP, ~15 Mo par jour
            'Flask.tasks.scheduled_tasks.refresh_social_fragility': {'queue': 'slow'},   # Eurostat, FRED, Banque mondiale
            'Flask.tasks.scheduled_tasks.refresh_fund_holdings': {'queue': 'slow'},   # positions des fonds et indices
            'geopol.tradebot.compute_inertia':          {'queue': 'slow'},   # lit des centaines de séries de l'archive
            'geopol.tradebot.market_wave':              {'queue': 'slow'},   # relit l'historique complet de deux indices
            'geopol.tradebot.omega_bulletin':           {'queue': 'slow'},   # relit toute l'archive des observations
            'geopol.social.compute_facteur_z':          {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.fetch_rss_auto':       {'queue': 'data'},   # HTTP fetch, pas de ML
            'Flask.tasks.scheduled_tasks.tag_recent_articles_themes': {'queue': 'data'},   # regex + DB, pas de ML
            'Flask.tasks.scheduled_tasks.repair_article_dates': {'queue': 'data'},          # UPDATE ciblé, pas de ML
            'Flask.tasks.scheduled_tasks.repair_misattributed_themes': {'queue': 'data'},  # regex + DB, lancée à la main
            'Flask.tasks.scheduled_tasks.rss_feed_housekeeping': {'queue': 'data'},   # sondes HTTP + SQL, pas de ML
            'Flask.tasks.scheduled_tasks.rss_feed_probe':        {'queue': 'slow'},   # sonde de tous les flux, lancée à la main (jusqu'à 25 min) : pas sur `data`
            'Flask.tasks.scheduled_tasks.fetch_social_auto':    {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.analyze_propagation':  {'queue': 'data'},   # DB queries, pas de ML
            'Flask.tasks.scheduled_tasks.compare_candidate_modes': {'queue': 'slow'},   # simulation lancée à la main (index en mémoire, plusieurs minutes) : file des tâches lourdes
            'Flask.tasks.scheduled_tasks.backfill_propagation': {'queue': 'slow'},   # rattrapage par dates (tronçons de 15 min), lancé à la main : file des tâches lourdes, pas `data` (2 places partagées avec trading, marchés, sécurité)
            'geopol.social.fetch_and_analyze':                  {'queue': 'data'},
            'geopol.social.reanalyze_neutral_loop':             {'queue': 'slow'},   # RoBERTa ML — slow-worker (6G budget ML)
            'geopol.social.reanalyze_articles_sentiment':       {'queue': 'slow'},   # RoBERTa ML — articles RSS deferred
            'geopol.social.analyze_sentiment_batch':            {'queue': 'slow'},   # RoBERTa ML — slow-worker (6G budget ML)
            'geopol.politico.scan_mentions':            {'queue': 'data'},   # keyword matching DB, pas de ML
            'geopol.politico.aggregate_daily':          {'queue': 'data'},   # SQL aggregation, pas de ML
            'geopol.politico.snapshot_to_redis':        {'queue': 'data'},
            'geopol.politico.social_country':           {'queue': 'data'},
            'geopol.politico.social_all_countries':     {'queue': 'data'},
            # Sécurité → data
            'tasks.security.refresh_widget_data':       {'queue': 'data'},
            'tasks.security.refresh_sanctions':         {'queue': 'data'},
            'tasks.security.refresh_crime_interpol':   {'queue': 'data'},
            'tasks.security.download_opensanctions_bulk': {'queue': 'data'},
            'tasks.security.refresh_opensanctions_snapshot': {'queue': 'data'},
            'tasks.security.refresh_attack_groups': {'queue': 'data'},
            'tasks.security.refresh_corruption':        {'queue': 'data'},
            'tasks.security.refresh_apt_threats':       {'queue': 'data'},
            'tasks.security.refresh_death_stats':       {'queue': 'data'},   # SQL COUNT queries, pas de ML
            'tasks.security.refresh_local_conflicts':   {'queue': 'data'},   # SpaCy NER mais I/O heavy — sorti de slow (2026-08-20)
            'tasks.security.refresh_cve_threats':       {'queue': 'data'},
            'tasks.security.refresh_ocha_data':         {'queue': 'data'},
            'tasks.security.refresh_acled_data':        {'queue': 'data'},
            'tasks.security.refresh_otx_data':          {'queue': 'data'},
            'tasks.security.scan_cyber_rss':            {'queue': 'data'},
            'tasks.security.refresh_gdelt_recent_news': {'queue': 'data'},   # RSS cache Redis, pas de NER en pratique
            'tasks.security.refresh_abuse_ch':          {'queue': 'data'},
            'tasks.security.refresh_icc_data':          {'queue': 'data'},
            'tasks.security.refresh_gdacs':             {'queue': 'data'},
            # Tâches I/O-bound sans ML → data (ramenées de slow où elles polluaient le child NER/RAG)
            'Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot':         {'queue': 'data'},   # ACLED HTTP, pas de NER
            'Flask.tasks.scheduled_tasks.fetch_market_anomalies_snapshot':  {'queue': 'data'},   # price volatility calc
            'Flask.tasks.scheduled_tasks.fetch_firms_snapshot':             {'queue': 'data'},   # FIRMS HTTP + agrégation en grille (A4)
            'Flask.tasks.pattern_tasks.check_causal_outcomes':             {'queue': 'data'},   # PG queries, pas de ML
            'Flask.tasks.scheduled_tasks.precompute_technical_analysis':    {'queue': 'data'},   # yFinance TA math
            'Flask.tasks.scheduled_tasks.precompute_real_cost_index':      {'queue': 'data'},   # FI-04 : FAO/Open Prices/Eurostat
            'Flask.tasks.scheduled_tasks.precompute_fred_us_macro':        {'queue': 'data'},   # FRED API HTTP
            'Flask.tasks.scheduled_tasks.precompute_fred_real_rates':      {'queue': 'data'},   # FRED TIPS/FED policy
            'Flask.tasks.scheduled_tasks.precompute_precursors': {'queue': 'data'},   # précurseurs, mesure seule (lot 8)
            'Flask.tasks.scheduled_tasks.precompute_fred_sovereign_bonds': {'queue': 'data'},   # FRED G7 souverains + carry rates
            'Flask.tasks.pattern_tasks.rebuild_pattern_templates':          {'queue': 'data'},   # PG templates, pas de ML
            'Flask.tasks.pattern_tasks.refresh_market_analogues':           {'queue': 'slow'},   # relit 28 ans d'archive des prix
            'Flask.tasks.pattern_tasks.record_causal_snapshot':              {'queue': 'data'},   # PG snapshot triggers
            'Flask.tasks.pattern_tasks.compute_pattern_concordance':         {'queue': 'data'},   # PG concordance calc
            # Pattern Engine — data collection Pensee8
            'Flask.tasks.pattern_tasks.fetch_sox_index':                    {'queue': 'celery'},  # 120s — SOX index
            'Flask.tasks.pattern_tasks.fetch_bdi_proxy':                    {'queue': 'celery'},  # 120s — BDI/HARPEX
            'Flask.tasks.pattern_tasks.cache_per_forward':                  {'queue': 'celery'},  # 120s — PER Forward
            'Flask.tasks.pattern_tasks.compute_gold_rate_correlation':      {'queue': 'celery'},  # 120s — Gold/10Y corr
            'Flask.tasks.pattern_tasks.compute_sector_rotation':            {'queue': 'celery'},  # 120s — Sector rotation
            'Flask.tasks.pattern_tasks.refresh_price_timeseries':           {'queue': 'data'},    # 540s — Super-cycle price history
            'Flask.tasks.pattern_tasks.refresh_futures_curve':              {'queue': 'data'},    # 540s — Contango/backwardation
            'Flask.tasks.pattern_tasks.refresh_snapshot_markets':             {'queue': 'data'},    # 240s — SPY/DJI/NDX bridge
            'Flask.tasks.pattern_tasks.refresh_snapshot_crypto':              {'queue': 'data'},    # 240s — BTC/ETH bridge
            'Flask.tasks.pattern_tasks.refresh_snapshot_commodities':         {'queue': 'data'},    # 240s — Gold/Silver/Oil bridge
            'Flask.tasks.pattern_tasks.refresh_fred_credit':                  {'queue': 'data'},    # 240s — FRED TOTBKCR/M2SL
            'tasks.snapshot.build_homepage':                                  {'queue': 'celery'},  # 120s — Homepage snapshot
            # Quant Lab V2 — Breadth + Refuge Flow
            'Flask.tasks.scheduled_tasks.precompute_breadth':        {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_refuge_flow':  {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_concentration': {'queue': 'data'},
            'Flask.tasks.scheduled_tasks.precompute_correlations': {'queue': 'data'},
            # Energy Intelligence — OWID + ESI + ODRE
            'geopol.energy.fetch_owid':           {'queue': 'celery'},
            'geopol.energy.compute_esi':          {'queue': 'celery'},
            'geopol.energy.fetch_odre_national':  {'queue': 'celery'},
            'geopol.energy.fetch_odre_extended':  {'queue': 'data'},
            'geopol.energy.fetch_eurostat_energy': {'queue': 'celery'},
            # Oil Refining
            'geopol.refining.compute_crack_spread': {'queue': 'data'},
            'geopol.economic.agri_inputs': {'queue': 'data'},   # HTTP Banque mondiale, INSEE, agridata + openpyxl
            'geopol.economic.agri_flows': {'queue': 'data'},    # COMTRADE, lots de 20 pays
            'geopol.game_theory.bilateral_trade': {'queue': 'data'},   # COMTRADE, deux appels par paire de scénarios
            'geopol.economic.trade_measures_watch': {'queue': 'data'},   # Access2Markets, deux pages HTML
            'geopol.economic.eu_act_read': {'queue': 'data'},            # Cellar, un acte de l'UE
            'geopol.economic.eu_measures_refresh': {'queue': 'data'},    # statuts, poids, rendez-vous (sans réseau)
            'geopol.refining.scrape_refineries': {'queue': 'data'},
            # Editorial LLM
            'geopol.editorial.generate_note': {'queue': 'llm'},
            # Environmental (Open-WX-API)
            'geopol.env.fetch_water':       {'queue': 'data'},
            'geopol.env.fetch_airquality':  {'queue': 'data'},
            'geopol.env.fetch_ocean':       {'queue': 'data'},
            'geopol.env.fetch_snow':        {'queue': 'data'},
            'geopol.env.compute_signals':   {'queue': 'data'},
        },

        # Limites — éviter surcharge sur petit serveur
        worker_concurrency=2,
        worker_max_tasks_per_child=200,  # recyclage mémoire toutes les 200 tâches — évite accumulation sans GC
        worker_prefetch_multiplier=1,    # pas de prefetch gourmand
        # Délai accordé à un nouveau processus du pool pour se déclarer prêt (4 s par défaut). Journal du serveur (A18,
        # audit fonctionnel du 17/12/2026, B2.1) : geopol-worker tuait environ 640 processus par jour à ce délai, sous
        # forte pression mémoire. 30 s laissent démarrer un processus ralenti ; un processus vraiment bloqué est tué
        # quand même. L'effet se lit dans le journal (« Timed out waiting for UP message », relevé A20).
        worker_proc_alive_timeout=30,
        # Ce que les tâches écrivent par print() passe au niveau INFO (WARNING par défaut). Journal du serveur (A18, audit
        # fonctionnel du 18/12/2026, lot 5) : 602 129 « avertissements » en 30 jours dans geopol-data-worker, presque
        # tous des print() d'information (« [INFO] Nouvel article », bannières) ; les vrais avertissements s'y perdaient.
        # Les messages qui annoncent eux-mêmes [ERROR] ou [WARN] gardent ce mot dans leur texte.
        worker_redirect_stdouts_level='INFO',
        # Recyclage d'un processus enfant au-delà d'un pic de mémoire résidente (Ko), pour le seul profil « data »
        # (geopol-data-worker, et geopol-tradebot-worker qui partage ce profil). Relevés du serveur (audit fonctionnel,
        # lot 5, § 7, B2.8 et B2.9) : deux enfants d'environ 1,5 Go au démarrage, 4,6 Go et 68 % du temps bloqué sur la
        # mémoire 36 minutes plus tard, pour un plafond de 4 Go (MemoryHigh). À 2 000 000 Ko, deux enfants et le parent
        # tiennent sous ce plafond. Un enfant recyclé recrée l'application : 6 s en médiane dans ce service (A20). Les
        # autres profils ne sont pas touchés (le slow-worker tient légitimement 7 Go pour le RAG).
        worker_max_memory_per_child=_MAX_MEMORY_PER_CHILD_KIB.get(os.environ.get('CELERY_WORKER_TYPE')),

        # Timeout par défaut — appliqué aux tâches SANS time_limit explicite dans leur décorateur.
        # Assez large pour couvrir _get_app() (~4 min au 1er appel dans un child recyclé).
        # IMPORTANT : ne PAS mettre --time-limit dans le .service systemd (ça écrase TOUT).
        task_time_limit=600,         # 10 min hard (défaut)
        task_soft_time_limit=540,    # 9 min soft (défaut)

        # Override per-task : le global task_time_limit peut écraser le décorateur
        # dans certaines versions de Celery 5.x → annotations explicites obligatoires.
        task_annotations={
            'tasks.ia.generate_report': {'time_limit': 900, 'soft_time_limit': 840},
            'tasks.ia.translate_report': {'time_limit': 420, 'soft_time_limit': 390},
            # Archive : le premier passage des agrégats horaires du SDR (1,6 million de lignes) et le rattrapage des prix durent
            'geopol.archive.archive_volatile_series': {'time_limit': 900, 'soft_time_limit': 840},
            'geopol.archive.record_daily_prices': {'time_limit': 1800, 'soft_time_limit': 1700},
        },

        # Retry
        task_acks_late=True,
        task_reject_on_worker_lost=True,

        # Beat schedule — remplace APScheduler
        # IMPORTANT : chaque entrée a 'options.expires' ≈ intervalle du schedule.
        # Si une tâche est encore en queue quand la suivante est planifiée,
        # l'ancienne expire automatiquement → plus d'accumulation (incident 1537 tâches).
        beat_schedule={
            # ── Marchés & Économie ──
            # Toutes les heures, jour et nuit : le cache des cours vit 1 h, et la
            # fenetre 7h-21h UTC laissait sans prix les seances asiatiques, les
            # cryptos et toutes les decisions nocturnes du Trade-Bot.
            'batch-yfinance': {
                'task': 'Flask.tasks.scheduled_tasks.batch_refresh_yfinance',
                'schedule': {'minute': 0},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'update-markets': {
                'task': 'Flask.tasks.scheduled_tasks.update_markets_data',
                'schedule': {'hour': 18, 'minute': 45},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'update-asian-markets': {
                'task': 'Flask.tasks.scheduled_tasks.update_asian_markets_data',
                'schedule': {'hour': '3,7,10', 'minute': 35},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'update-commodities': {
                'task': 'Flask.tasks.scheduled_tasks.update_commodities_cache',
                'schedule': {'hour': '4,9,11', 'minute': 15},
                'options': {'queue': 'data', 'expires': 7200},
            },
            # Catalogue SEC de la recherche de tickers (addendum 121) : un appel par jour, avant la classification
            'refresh-sec-catalogue': {
                'task': 'Flask.tasks.ticker_tasks.refresh_sec_catalogue',
                'schedule': {'hour': 5, 'minute': 23},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'classify-unclassified-tickers': {
                'task': 'Flask.tasks.ticker_tasks.classify_unclassified_tickers',
                'schedule': {'hour': 5, 'minute': 47},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'refresh-watched-tickers': {
                'task': 'Flask.tasks.ticker_tasks.refresh_watched_tickers',
                'schedule': {'hour': '7,8,9,10,11,12,13,14,15,16,17,18,19,20,21', 'minute': 53},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'fetch-fear-greed': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_fear_greed_index',
                'schedule': {'hour': '6,12,18,0', 'minute': 5},
                'options': {'expires': 14400},
            },
            'compute-market-fear-greed': {
                'task': 'Flask.tasks.scheduled_tasks.compute_market_fear_greed',
                'schedule': {'hour': '6,8,10,12,14,16,18,20,22,0', 'minute': 15},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'update-agricultural': {
                'task': 'Flask.tasks.scheduled_tasks.update_agricultural_data',
                'schedule': {'hour': '15,21', 'minute': 30},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'update-chinese-futures': {
                'task': 'Flask.tasks.scheduled_tasks.update_chinese_futures',
                'schedule': {'hour': '1,5,9', 'minute': 35},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'update-insee': {
                'task': 'Flask.tasks.scheduled_tasks.update_insee_data',
                'schedule': {'hour': 19, 'minute': 0},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'update-eurostat': {
                'task': 'Flask.tasks.scheduled_tasks.update_eurostat_data',
                'schedule': {'hour': 19, 'minute': 30},
                'options': {'queue': 'data', 'expires': 3600},
            },

            # ── Veille RSS & Social ──
            'fetch-rss': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_rss_auto',
                'schedule': {'hour': '*/2', 'minute': 0},
                'options': {'expires': 7200},
            },
            # Entretien des flux RSS : dernier article par flux, sonde des flux écartés (rien n'est supprimé)
            'rss-feed-housekeeping': {
                'task': 'Flask.tasks.scheduled_tasks.rss_feed_housekeeping',
                'schedule': {'hour': 4, 'minute': 35},
                'options': {'queue': 'data', 'expires': 43200},
            },
            # Filet de sécurité de l'étiquetage thématique (graphiques par thème du dashboard)
            'tag-recent-themes': {
                'task': 'Flask.tasks.scheduled_tasks.tag_recent_articles_themes',
                'schedule': {'minute': 25},
                'options': {'queue': 'data', 'expires': 3000},
            },
            # Filet de sécurité des horodatages (dates futures / époque Unix, tout chemin d'insertion)
            'repair-article-dates': {
                'task': 'Flask.tasks.scheduled_tasks.repair_article_dates',
                'schedule': {'minute': 40},
                'options': {'queue': 'data', 'expires': 3000},
            },
            'fetch-social': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_social_auto',
                'schedule': {'hour': '*/4', 'minute': 5},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'compute-facteur-z': {
                'task': 'geopol.social.compute_facteur_z',
                'schedule': {'hour': '0,6,12,18', 'minute': 15},
                'options': {'queue': 'data', 'expires': 21600},  # 6h = intervalle schedule
            },
            # reanalyze-neutral-sentiment : RETIRE du Beat.
            # Le data-worker score inline via RSSManager (analyzers dans profil data).
            # reanalyze_neutral_loop et reanalyze_articles_sentiment restent
            # disponibles en CLI pour backfill historique si necessaire.
            'analyze-propagation': {
                'task': 'Flask.tasks.scheduled_tasks.analyze_propagation',
                'schedule': {'hour': '1,7,13,19', 'minute': 30},
                'options': {'queue': 'data', 'expires': 21600},  # 6h = intervalle schedule
            },
            'osome-dashboard-cache': {
                'task': 'Flask.tasks.scheduled_tasks.build_osome_cache',
                'schedule': {'hour': '*/2', 'minute': 50},
                'options': {'queue': 'data', 'expires': 7200},
            },

            # ── Omega Engine ──
            'omega-sweep': {
                'task': 'Flask.tasks.scheduled_tasks.omega_sweep',
                'schedule': {'minute': '*/15'},
                'options': {'expires': 900},
            },
            'evaluate-omega-hit-rate': {
                'task': 'Flask.tasks.scheduled_tasks.evaluate_omega_hit_rate_task',
                'schedule': {'hour': 6, 'minute': 0},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'recalibrate-omega-thresholds': {
                'task': 'Flask.tasks.scheduled_tasks.recalibrate_omega_thresholds_task',
                'schedule': {'hour': 6, 'minute': 15},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'check-causal-outcomes': {
                'task': 'Flask.tasks.pattern_tasks.check_causal_outcomes',
                'schedule': {'hour': '*/6', 'minute': 45},
                'options': {'queue': 'data', 'expires': 21600},
            },
            # P1 phase 2 — analogues historiques de marché, après l'archive des cours (0 h 50) ; évaluation le dimanche,
            # après la resynchronisation complète des clôtures ajustées (3 h 20)
            'refresh-market-analogues': {
                'task': 'Flask.tasks.pattern_tasks.refresh_market_analogues',
                'schedule': {'hour': 2, 'minute': 10},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            'evaluate-market-analogues': {
                'task': 'Flask.tasks.pattern_tasks.refresh_market_analogues',
                'schedule': {'hour': 5, 'minute': 10, 'day_of_week': 'sunday'},
                'kwargs': {'evaluate': True},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            'rebuild-pattern-templates': {
                'task': 'Flask.tasks.pattern_tasks.rebuild_pattern_templates',
                'schedule': {'hour': 3, 'minute': 30},
                'options': {'queue': 'data', 'expires': 86400},
            },
            # Pattern Engine — data collection Pensee8
            'fetch-sox-index': {
                'task': 'Flask.tasks.pattern_tasks.fetch_sox_index',
                'schedule': {'minute': '15'},  # 1x/heure à :15
                'options': {'queue': 'data', 'expires': 3600},
            },
            'fetch-bdi-proxy': {
                'task': 'Flask.tasks.pattern_tasks.fetch_bdi_proxy',
                'schedule': {'hour': 7, 'minute': 0},  # 1x/jour à 7h
                'options': {'queue': 'data', 'expires': 86400},
            },
            'cache-per-forward': {
                'task': 'Flask.tasks.pattern_tasks.cache_per_forward',
                'schedule': {'hour': 7, 'minute': 10},  # 1x/jour à 7h10
                'options': {'queue': 'data', 'expires': 86400},
            },
            'compute-gold-rate-correlation': {
                'task': 'Flask.tasks.pattern_tasks.compute_gold_rate_correlation',
                'schedule': {'hour': 7, 'minute': 20},  # 1x/jour à 7h20
                'options': {'queue': 'data', 'expires': 86400},
            },
            'compute-sector-rotation': {
                'task': 'Flask.tasks.pattern_tasks.compute_sector_rotation',
                'schedule': {'hour': 7, 'minute': 30},  # 1x/jour à 7h30
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-price-timeseries': {
                'task': 'Flask.tasks.pattern_tasks.refresh_price_timeseries',
                'schedule': {'hour': 7, 'minute': 35},  # 1x/jour a 7h35
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-futures-curve': {
                'task': 'Flask.tasks.pattern_tasks.refresh_futures_curve',
                'schedule': {'hour': 7, 'minute': 40},  # 1x/jour a 7h40
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-snapshot-markets': {
                'task': 'Flask.tasks.pattern_tasks.refresh_snapshot_markets',
                'schedule': {'hour': 7, 'minute': 45},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-snapshot-crypto': {
                'task': 'Flask.tasks.pattern_tasks.refresh_snapshot_crypto',
                'schedule': {'hour': 7, 'minute': 46},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-snapshot-commodities': {
                'task': 'Flask.tasks.pattern_tasks.refresh_snapshot_commodities',
                'schedule': {'hour': 7, 'minute': 47},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'refresh-fred-credit': {
                'task': 'Flask.tasks.pattern_tasks.refresh_fred_credit',
                'schedule': {'hour': 7, 'minute': 50},
                'options': {'queue': 'data', 'expires': 86400},
            },

            # ── Flux Stratégiques → data ──
            'flux-alerts': {
                'task': 'Flask.tasks.scheduled_tasks.generate_flux_alerts',
                'schedule': {'hour': '8,20', 'minute': 15},
                'options': {'queue': 'data', 'expires': 36000},
            },
            'flux-risk-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_risk',
                'schedule': {'minute': 0},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'flux-prices-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_prices',
                'schedule': {'minute': 15, 'hour': '*/2'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'flux-macro-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_macro',
                'schedule': {'minute': 0, 'hour': '*/6'},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'flux-trade-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_trade',
                'schedule': {'minute': 0, 'hour': 7},
                'options': {'queue': 'data', 'expires': 43200},
            },
            # Alertes commerciales calibrées + croissance des importations UE (A06) ; séries COMTRADE gardées 7 jours
            'trade-alerts-compute': {
                'task': 'Flask.tasks.scheduled_tasks.compute_trade_alerts',
                'schedule': {'minute': 30, 'hour': 7},
                'options': {'queue': 'data', 'expires': 43200},
            },
            # AKShare marché ouvert (1h-9h UTC = 9h-17h CST Shanghai/Tokyo)
            'akshare-market-open': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_akshare_strategic',
                'schedule': {'minute': '0,30', 'hour': '1-9'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            # AKShare marché fermé (snapshot closing prices)
            'akshare-market-closed': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_akshare',
                'schedule': {'minute': 20, 'hour': '0,11,13,15,17,19,21,23'},
                'options': {'queue': 'data', 'expires': 10800},
            },
            # AKShare carry trade inter-bourse (22h UTC — pré-ouverture US)
            'akshare-carry-trade': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_akshare_carry_trade',
                'schedule': {'minute': 0, 'hour': 22},
                'options': {'queue': 'data', 'expires': 43200},
            },
            # AKShare indices stratégiques 3 tiers (CN geopol + Global macro + HK presence)
            # 3x/jour : 2h45 (pré-ouverture Asie), 8h45 (mi-séance CN), 14h45 (ouverture EU)
            'akshare-strategic-indices': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_akshare_strategic_indices',
                'schedule': {'minute': 45, 'hour': '2,8,14'},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'flux-hhi-temporal': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_hhi_temporal',
                'schedule': {'hour': '*/8', 'minute': 17},
                'options': {'queue': 'data', 'expires': 28800},
            },
            'stress-index': {
                'task': 'Flask.tasks.scheduled_tasks.compute_stress_index',
                'schedule': {'hour': '*/6', 'minute': 45},
                'options': {'queue': 'data', 'expires': 21600},
            },

            # ── Dependances Strategiques → data ──
            'strategic-deps-precompute': {
                'task': 'Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores',
                'schedule': {'hour': '*/2', 'minute': 50},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'strategic-deps-snapshot-daily': {
                'task': 'Flask.tasks.strategic_deps_tasks.snapshot_vulnerability_scores',
                'schedule': {'hour': 6, 'minute': 15},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'strategic-deps-prices': {
                'task': 'Flask.tasks.strategic_deps_tasks.precompute_price_enrichment',
                'schedule': {'hour': '9,12,16,20', 'minute': 5},
                'options': {'queue': 'data', 'expires': 14400},
            },

            # ── Narrative Patterns → slow (SpaCy NER) ──
            'narrative-patterns-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_narrative_patterns',
                'schedule': {'hour': '*/4', 'minute': 30},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            'archiviste-contexts-precompute': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_archiviste_contexts',
                'schedule': {'hour': '*/6', 'minute': 45},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'nber-enrich-and-ingest': {
                'task': 'Flask.tasks.scheduled_tasks.nber_enrich_and_ingest',
                'schedule': {'hour': 3, 'minute': 30},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'imf-elibrary-enrich': {
                'task': 'Flask.tasks.scheduled_tasks.imf_elibrary_enrich',
                'schedule': {'hour': 4, 'minute': 0, 'day_of_week': 'sunday'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'herodote-enrich-and-ingest': {
                'task': 'Flask.tasks.scheduled_tasks.herodote_enrich_and_ingest',
                'schedule': {'hour': 2, 'minute': 0, 'day_of_week': 'wednesday'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'persee-enrich-and-ingest': {
                'task': 'Flask.tasks.scheduled_tasks.persee_enrich_and_ingest',
                'schedule': {'hour': 1, 'minute': 0, 'day_of_week': 'friday'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'archiviste-ensure-seeded': {
                'task': 'Flask.tasks.scheduled_tasks.archiviste_ensure_seeded',
                'schedule': {'hour': 5, 'minute': 10, 'day_of_week': 'sunday'},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'archiviste-ingest-local-sources': {
                'task': 'Flask.tasks.scheduled_tasks.archiviste_ingest_local_sources',
                'schedule': {'hour': 4, 'minute': 30, 'day_of_month': '1'},
                'options': {'queue': 'data', 'expires': 7200},
            },

            # ── OMEGA Resonance → data (scipy Spearman, pas de ML) ──
            'resonance-compute': {
                'task': 'Flask.tasks.scheduled_tasks.resonance_compute',
                'schedule': {'hour': '5,11,17,23', 'minute': 15},
                'options': {'queue': 'data', 'expires': 21600},
            },
            # Phase V — promotion correlations stables → regles apprises Archiviste
            'promote-omega-correlations': {
                'task': 'Flask.tasks.scheduled_tasks.promote_omega_correlations',
                'schedule': {'hour': 6, 'minute': 30},
                'options': {'queue': 'data', 'expires': 86400},
            },

            # ── AIS Maritime ──
            'ais-snapshot': {
                'task': 'Flask.tasks.scheduled_tasks.ais_snapshot',
                'schedule': {'minute': '*/10'},
                'options': {'queue': 'stream', 'expires': 600},
            },

            # ── GDELT Conflicts ──
            'update-gdelt-conflicts': {
                'task': 'Flask.tasks.scheduled_tasks.update_gdelt_conflicts',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },

            # ── Lightning (Blitzortung) ──
            'lightning-snapshot': {
                'task': 'Flask.tasks.scheduled_tasks.lightning_snapshot',
                'schedule': {'minute': '*/10'},
                'options': {'queue': 'stream', 'expires': 600},
            },

            # ── OpenSky Air Traffic ──
            'opensky-snapshot': {
                'task': 'Flask.tasks.scheduled_tasks.opensky_snapshot',
                'schedule': {'minute': '*/10'},
                'options': {'queue': 'stream', 'expires': 600},
            },

            # ── Couches carte (signaux géopolitiques) ──
            'map-conflicts': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot',
                'schedule': {'minute': '0', 'hour': '*/1'},
                'options': {'queue': 'data', 'expires': 3600},
            },
            # Rythmes allégés pour geopol-worker (audit fonctionnel du 18/12/2026, lot 4) : séismes, stations météo,
            # Safecast, page d'accueil et alertes ne sont lus que par les pages, ni par OMEGA ni par le Trade-Bot.
            'map-earthquakes': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_earthquakes_snapshot',
                'schedule': {'minute': 25},   # toutes les heures (lot 4 ; toutes les 30 min auparavant)
                'options': {'expires': 3600},
            },
            'map-market-anomalies': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_market_anomalies_snapshot',
                'schedule': {'hour': '*/2', 'minute': 45},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'map-firms': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_firms_snapshot',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            'map-who': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_who_snapshot',
                'schedule': {'hour': '*/2', 'minute': 50},
                'options': {'expires': 7200},
            },
            'map-safecast': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_safecast_snapshot',
                'schedule': {'hour': '*/2', 'minute': 55},   # toutes les 2 h (lot 4 ; toutes les heures auparavant)
                'options': {'expires': 7200},
            },

            # ── Météo / Vent ──
            'map-wind-grid': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_wind_grid_snapshot',
                'schedule': {'hour': '*/6', 'minute': 15},   # 4×/jour aligné cycles GFS (NOAA primaire)
                'options': {'expires': 21600},
            },
            'map-weather-stations': {
                'task': 'Flask.tasks.scheduled_tasks.fetch_weather_stations_snapshot',
                'schedule': {'minute': 15},   # 1x/h (lot 4 ; 2x/h auparavant) — OWM primaire, pas de rate-limit
                'options': {'expires': 3600},
            },
            # map-cloud-cover-grid RETIRÉ (RainViewer IR discontinué, fallback canvas inefficace)

            # ── Sécurité & Gouvernance → data ──
            'sec-widget-data': {
                'task': 'tasks.security.refresh_widget_data',
                'schedule': {'minute': '*/20'},
                'options': {'queue': 'data', 'expires': 1200},
            },
            'sec-sanctions': {
                'task': 'tasks.security.refresh_sanctions',
                'schedule': {'hour': '*/4', 'minute': 10},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'sec-crime-interpol': {
                'task': 'tasks.security.refresh_crime_interpol',
                'schedule': {'hour': '*/12', 'minute': 15},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'sec-opensanctions-snapshot': {         # données publiques, version plusieurs fois par jour (lot 8)
                'task': 'tasks.security.refresh_opensanctions_snapshot',
                'schedule': {'hour': '*/12', 'minute': 40},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'sec-attack-groups': {                  # MITRE ATT&CK, retéléchargé seulement à une nouvelle version (lot 8)
                'task': 'tasks.security.refresh_attack_groups',
                'schedule': {'hour': 3, 'minute': 50},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'sec-opensanctions-bulk-monthly': {
                'task': 'tasks.security.download_opensanctions_bulk',
                'schedule': {'day_of_month': '1', 'hour': 4, 'minute': 30},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'sec-corruption': {
                'task': 'tasks.security.refresh_corruption',
                'schedule': {'hour': '*/12', 'minute': 20},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'sec-apt-threats': {
                'task': 'tasks.security.refresh_apt_threats',
                'schedule': {'hour': '*/4', 'minute': 30},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'sec-death-stats': {
                'task': 'tasks.security.refresh_death_stats',
                'schedule': {'minute': '*/15'},
                'options': {'queue': 'data', 'expires': 900},
            },
            'sec-local-conflicts': {
                'task': 'tasks.security.refresh_local_conflicts',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            'sec-cve-threats': {
                'task': 'tasks.security.refresh_cve_threats',
                'schedule': {'hour': '*/4', 'minute': 15},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'sec-ocha-data': {
                'task': 'tasks.security.refresh_ocha_data',
                'schedule': {'hour': '*/6', 'minute': 20},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'sec-acled-data': {
                'task': 'tasks.security.refresh_acled_data',
                'schedule': {'hour': '*/2', 'minute': 25},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'sec-otx-data': {
                'task': 'tasks.security.refresh_otx_data',
                'schedule': {'hour': '*/6', 'minute': 30},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'sec-cyber-rss': {
                'task': 'tasks.security.scan_cyber_rss',
                'schedule': {'hour': 3, 'minute': 30},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'sec-gdelt-news': {
                'task': 'tasks.security.refresh_gdelt_recent_news',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            'sec-abuse-ch': {
                'task': 'tasks.security.refresh_abuse_ch',
                'schedule': {'hour': 5, 'minute': 43},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'sec-icc-data': {
                'task': 'tasks.security.refresh_icc_data',
                'schedule': {'day_of_week': 'monday', 'hour': 6, 'minute': 17},
                'options': {'queue': 'data', 'expires': 604800},
            },
            'sec-gdacs': {
                'task': 'tasks.security.refresh_gdacs',
                'schedule': {'minute': 37},   # toutes les heures a :37
                'options': {'queue': 'data', 'expires': 3600},
            },

            # ── DS_Agent pipeline (toutes les 3h — économie quota LLM) ──
            'ds-agent-cycle': {
                'task': 'Flask.tasks.ds_agent_tasks.ds_agent_cycle',
                'schedule': {'minute': 0, 'hour': '*/3'},
                'options': {'queue': 'llm', 'expires': 10800},
            },

            # ── Event Detector → data ──
            'event-detector': {
                'task': 'Flask.tasks.event_detector_tasks.detect_events',
                'schedule': {'minute': '*/45'},
                'options': {'queue': 'data', 'expires': 2700},
            },
            'strategic-events-maintenance': {
                'task': 'Flask.tasks.event_detector_tasks.maintain_strategic_events',
                'schedule': {'hour': '3', 'minute': '30'},
                'options': {'queue': 'data', 'expires': 7200},
            },

            # ── Oracle Prospective ──
            'oracle-pipeline': {
                'task': 'tasks.oracle.run_pipeline',
                'schedule': {'hour': '*/2', 'minute': 45},
                'options': {'queue': 'llm', 'expires': 7200},
            },
            'oracle-validate': {
                'task': 'tasks.oracle.validate_forecasts',
                'schedule': {'hour': '*/6', 'minute': 50},
                'options': {'queue': 'data', 'expires': 21600},  # pas de LLM → data
            },
            'oracle-lora-calibrate': {
                'task': 'tasks.oracle.lora_calibrate',
                'schedule': {'day_of_week': '*/3', 'hour': 2, 'minute': 5},
                'options': {'queue': 'data', 'expires': 86400},  # sklearn only → data
            },

            # ── SDR / FFT Spectral + Space Weather → data ──
            'sdr-space-weather': {
                'task': 'Flask.tasks.sdr_tasks.fetch_space_weather',
                'schedule': {'minute': '3,18,33,48'},
                'options': {'queue': 'data', 'expires': 900},
            },
            'fft-spectrum-scan': {
                'task': 'Flask.tasks.sdr_tasks.fft_spectrum_scan',
                'schedule': {'minute': '*/10'},
                'options': {'queue': 'data', 'expires': 600},
            },
            'sdr-daily-station-recheck': {
                'task': 'Flask.tasks.sdr_tasks.sdr_daily_station_recheck',
                'schedule': {'hour': 4, 'minute': 30},
                'options': {'queue': 'celery', 'expires': 3600},
            },
            'fft-daily-summary': {
                'task': 'Flask.tasks.sdr_tasks.fft_daily_summary',
                'schedule': {'hour': 23, 'minute': 50},
                'options': {'queue': 'data', 'expires': 3600},
            },
            'channel-calibration': {
                'task': 'Flask.tasks.sdr_tasks.channel_calibration_scan',
                'schedule': {'minute': '5,35'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            'radiation-monitors': {
                'task': 'Flask.tasks.sdr_tasks.fetch_radiation_monitors',
                'schedule': {'minute': '10,40'},
                'options': {'queue': 'data', 'expires': 1800},
            },

            # ── Satellite → data ──
            'sat-cdse-token-refresh': {
                'task': 'Flask.tasks.yolo_tasks.refresh_cdse_token',
                'schedule': {'minute': '*/25'},
                'options': {'queue': 'data', 'expires': 3000},
            },

            # ── Maslow Souverain → data ──
            'maslow-social-bridge': {
                'task': 'geopol.maslow.compute_social_bridge',
                'schedule': {'hour': '5,11,17,23', 'minute': 45},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'maslow-social-bridge-us': {
                'task': 'geopol.maslow.compute_social_bridge_us',
                'schedule': {'hour': '5,11,17,23', 'minute': 50},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'maslow-rss-cohesion-bridge': {
                'task': 'geopol.maslow.compute_rss_cohesion_bridge',
                'schedule': {'hour': 6, 'minute': 0},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'maslow-gdelt-macro-bridge': {
                'task': 'geopol.maslow.compute_gdelt_macro_bridge',
                'schedule': {'hour': '8,20', 'minute': 30},
                'options': {'queue': 'data', 'expires': 36000},
            },
            'maslow-compute-pyramid-fr': {
                'task': 'geopol.maslow.compute_pyramid',
                'schedule': {'hour': 6, 'minute': 30},
                'args': ('FR',),
                'options': {'queue': 'data', 'expires': 43200},
            },
            'maslow-compute-pyramid-us': {
                'task': 'geopol.maslow.compute_pyramid',
                'schedule': {'hour': 6, 'minute': 45},
                'args': ('US',),
                'options': {'queue': 'data', 'expires': 43200},
            },
            'maslow-compute-pyramid-jp': {
                'task': 'geopol.maslow.compute_pyramid',
                'schedule': {'hour': 7, 'minute': 0},   # 16:00 JST
                'args': ('JP',),
                'options': {'queue': 'data', 'expires': 43200},
            },
            'maslow-compute-pyramid-de': {
                'task': 'geopol.maslow.compute_pyramid',
                'schedule': {'hour': 7, 'minute': 17},
                'args': ('DE',),
                'options': {'queue': 'data', 'expires': 43200},
            },
            'maslow-compute-pyramid-cn': {
                'task': 'geopol.maslow.compute_pyramid',
                'schedule': {'hour': 7, 'minute': 33},   # 15:33 CST
                'args': ('CN',),
                'options': {'queue': 'data', 'expires': 43200},
            },
            # Phase 2B — connecteurs externes (lundi matin avant pyramid 06:30)
            'maslow-dvf-affordability': {
                'task': 'geopol.maslow.fetch_dvf_affordability',
                'schedule': {'hour': 5, 'minute': 0, 'day_of_week': 1},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'maslow-dares-chomage': {
                'task': 'geopol.maslow.fetch_dares_chomage',
                'schedule': {'hour': 5, 'minute': 30, 'day_of_week': 1},
                'options': {'queue': 'data', 'expires': 86400},
            },
            'maslow-melodi-etat-civil': {
                'task': 'geopol.maslow.fetch_melodi_etat_civil',
                'schedule': {'hour': 5, 'minute': 40, 'day_of_week': 1},
                'options': {'queue': 'data', 'expires': 86400},
            },

            # ── Maintenance → data ──
            'health-check': {
                'task': 'Flask.tasks.scheduled_tasks.health_check',
                'schedule': {'hour': '*/6', 'minute': 0},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'check-sdr-servers': {
                'task': 'Flask.tasks.scheduled_tasks.check_sdr_servers',
                'schedule': {'hour': '6,14,22', 'minute': 0},
                'options': {'queue': 'data', 'expires': 28800},
            },
            'cleanup-cache': {
                'task': 'Flask.tasks.scheduled_tasks.cleanup_old_cache',
                'schedule': {'day_of_week': 'sun', 'hour': 2, 'minute': 0},
                'options': {'queue': 'data', 'expires': 86400},
            },

            # ── RAG → slow (seul worker avec RAG_INDEXER + BGE-M3) ──
            'rag-reindex-incremental': {
                'task': 'geopol.rag.reindex_incremental',
                'schedule': {'hour': '*/2', 'minute': 43},  # toutes les 2h a :43 (loin de :00 et :30)
                'options': {'queue': 'slow', 'expires': 7200},
            },
            'rag-reindex-full': {
                'task': 'geopol.rag.reindex_full',
                'schedule': {'day_of_week': 'sun', 'hour': 4, 'minute': 0},
                'options': {'queue': 'slow', 'expires': 7200},
            },

            # ── HuggingFace datasets → data (I/O-bound, pas de ML) ──
            'hf-dataset-ingest': {
                'task': 'geopol.hf.ingest_datasets',
                'schedule': {'day_of_week': 'tue,fri', 'hour': 3, 'minute': 17},
                'options': {'queue': 'data', 'expires': 7200},
            },

            # ── Auth (rapport quotidien + alertes) ──
            'daily-report': {
                'task': 'geopol.auth.daily_report',
                'schedule': {'hour': 8, 'minute': 30},      # après les rapports Éco & Stratégie de 7 h 30 (EN) et 8 h (FR)
                'options': {'queue': 'data', 'expires': 43200},   # file `data` : celle dont on sait qu'un worker la consomme (alertes économiques)
            },
            'check-alerts': {
                'task': 'geopol.auth.check_alerts',
                'schedule': {'minute': 30},   # toutes les heures (lot 4 ; toutes les 30 min auparavant)
                'options': {'expires': 3600},
            },
            'check-economic-price-alerts': {
                'task': 'geopol.auth.check_economic_price_alerts',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },

            # ── Apprentissage continu → slow (RoBERTa rétro-action ML) ──
            'learning-check': {
                'task': 'Flask.tasks.learning_tasks.trigger_continuous_learning',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'slow', 'expires': 1800},
            },

            # ── Rapports IA programmés ──
            'flux-gdelt-signals': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals',
                'schedule': {'hour': '8,20', 'minute': 0},
                'options': {'queue': 'data', 'expires': 36000},
            },
            # ── Rapports IA fusionnés (Intelligence Engine enrichi) ──
            # Éco-Stratégique EN : 4x/jour aux heures de marchés actifs
            'ia-report-eco-strategique': {
                'task': 'tasks.ia.generate_report',
                'schedule': {'hour': '7,11,15,19', 'minute': 30},
                'kwargs': {
                    'query': (
                        "Generate an integrated economic and strategic report. "
                        "Cover: market indicators (CAC 40, S&P 500, VIX, DXY, key interest rates), "
                        "strategic commodities (oil, gold, critical metals), trade flows, "
                        "strategic dependencies and active export restrictions. "
                        "Leverage persistent strategic events and cross-domain causal chains "
                        "provided by the Intelligence Engine."
                    ),
                    'domain': 'economique-strategique',
                    'provider': 'gemini',
                    'model': '',
                    'use_rag': True,
                    'deep_analysis': False,
                    'charts': ['fear_greed_gauge', 'snapshot_indices', 'snapshot_commodities', 'facteur_z_table'],
                    'lang': 'en',
                },
                'options': {'queue': 'llm', 'expires': 14400},
            },
            # Géopolitique-Sécurité EN : 2x/jour (inertie longue)
            'ia-report-geo-securite': {
                'task': 'tasks.ia.generate_report',
                'schedule': {'hour': '6,18', 'minute': 0},
                'kwargs': {
                    'query': (
                        "Generate an integrated geopolitical and security report. "
                        "Cover: ongoing conflicts and trajectories, cyber threats (CVE, APT), "
                        "sanctions and diplomacy, regional tensions, non-state actors. "
                        "Leverage persistent strategic events, cross-domain context "
                        "and causal chains provided by the Intelligence Engine."
                    ),
                    'domain': 'geopolitique-securite',
                    'provider': 'gemini',
                    'model': '',
                    'use_rag': True,
                    'deep_analysis': False,
                    'charts': ['facteur_z_table', 'sentiment_timeline', 'theme_distribution', 'sentiment_distribution'],
                    'lang': 'en',
                },
                'options': {'queue': 'llm', 'expires': 36000},
            },
            # ── Rapports IA FR (natifs, décalés de 30 min) ──
            # Éco-Stratégique FR : 4x/jour
            'ia-report-eco-strategique-fr': {
                'task': 'tasks.ia.generate_report',
                'schedule': {'hour': '8,12,16,20', 'minute': 0},
                'kwargs': {
                    'query': (
                        "Generate an integrated economic and strategic report. "
                        "Cover: market indicators (CAC 40, S&P 500, VIX, DXY, key interest rates), "
                        "strategic commodities (oil, gold, critical metals), trade flows, "
                        "strategic dependencies and active export restrictions. "
                        "Leverage persistent strategic events and cross-domain causal chains "
                        "provided by the Intelligence Engine."
                    ),
                    'domain': 'economique-strategique',
                    'provider': 'gemini',
                    'model': '',
                    'use_rag': True,
                    'deep_analysis': False,
                    'charts': ['fear_greed_gauge', 'snapshot_indices', 'snapshot_commodities', 'facteur_z_table'],
                    'lang': 'fr',
                },
                'options': {'queue': 'llm', 'expires': 14400},
            },
            # Géopolitique-Sécurité FR : 2x/jour
            'ia-report-geo-securite-fr': {
                'task': 'tasks.ia.generate_report',
                'schedule': {'hour': '6,18', 'minute': 30},
                'kwargs': {
                    'query': (
                        "Generate an integrated geopolitical and security report. "
                        "Cover: ongoing conflicts and trajectories, cyber threats (CVE, APT), "
                        "sanctions and diplomacy, regional tensions, non-state actors. "
                        "Leverage persistent strategic events, cross-domain context "
                        "and causal chains provided by the Intelligence Engine."
                    ),
                    'domain': 'geopolitique-securite',
                    'provider': 'gemini',
                    'model': '',
                    'use_rag': True,
                    'deep_analysis': False,
                    'charts': ['facteur_z_table', 'sentiment_timeline', 'theme_distribution', 'sentiment_distribution'],
                    'lang': 'fr',
                },
                'options': {'queue': 'llm', 'expires': 36000},
            },
            # ── Politico-meter → data ──
            'politico-scan-mentions': {
                'task': 'geopol.politico.scan_mentions',
                'schedule': {'minute': 15, 'hour': '*/2'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'politico-aggregate-daily': {
                'task': 'geopol.politico.aggregate_daily',
                'schedule': {'minute': 45, 'hour': '*/4'},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'politico-snapshot-redis': {
                'task': 'geopol.politico.snapshot_to_redis',
                'schedule': {'minute': 0, 'hour': '*/3'},
                'options': {'queue': 'data', 'expires': 10800},
            },
            # Collecte sociale PM par pays — round-robin exhaustif, échelonné sur 24h
            'politico-social-FR': {
                'task': 'geopol.politico.social_country',
                'schedule': {'minute': 30, 'hour': '1'},
                'args': ['FR'],
                'options': {'queue': 'data', 'expires': 86400},
            },
            'politico-social-US': {
                'task': 'geopol.politico.social_country',
                'schedule': {'minute': 30, 'hour': '6'},
                'args': ['US'],
                'options': {'queue': 'data', 'expires': 86400},
            },
            'politico-social-RU': {
                'task': 'geopol.politico.social_country',
                'schedule': {'minute': 30, 'hour': '10'},
                'args': ['RU'],
                'options': {'queue': 'data', 'expires': 86400},
            },
            'politico-social-CN': {
                'task': 'geopol.politico.social_country',
                'schedule': {'minute': 30, 'hour': '14'},
                'args': ['CN'],
                'options': {'queue': 'data', 'expires': 86400},
            },
            'politico-social-EU': {
                'task': 'geopol.politico.social_country',
                'schedule': {'minute': 30, 'hour': '18'},
                'args': ['EU'],
                'options': {'queue': 'data', 'expires': 86400},
            },
            # ── Investo-meter → data ──
            'investo-precompute-board': {
                'task': 'geopol.investo.precompute_board',
                'schedule': {'minute': 20, 'hour': '*/1'},
                'options': {'queue': 'data', 'expires': 3600},
            },
            # geopol.investo.precompute_sectors : enchainee en fin de precompute_board
            # (cache chaud garanti) — plus d'entree Beat a heure fixe.
            'investo-precompute-macro-pulse': {
                'task': 'geopol.investo.precompute_macro_pulse',
                'schedule': {'minute': 30, 'hour': '*/2'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'investo-precompute-facteur-z': {
                'task': 'geopol.investo.precompute_facteur_z',
                'schedule': {'minute': 35, 'hour': '*/2'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'investo-precompute-sector-intel': {
                'task': 'geopol.investo.precompute_sector_intel',
                'schedule': {'minute': 40, 'hour': '*/2'},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'investo-precompute-history': {
                'task': 'geopol.investo.precompute_history',
                'schedule': {'minute': 17, 'hour': '7,11,15,19'},
                'options': {'queue': 'data', 'expires': 14400},
            },
            'investo-precompute-macro-sources': {
                'task': 'geopol.investo.precompute_macro_sources',
                'schedule': {'minute': 10, 'hour': '6,18'},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'investo-prehydrate-caches': {
                'task': 'geopol.investo.prehydrate_caches',
                'schedule': {'minute': 43, 'hour': '5,17'},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'investo-precompute-insight': {
                'task': 'geopol.investo.precompute_insight',
                'schedule': {'minute': 37, 'hour': '1,7,13,19'},
                'options': {'queue': 'llm', 'expires': 21600},
            },
            'investo-daily-report': {
                'task': 'geopol.investo.generate_daily_report',
                'schedule': {'minute': 30, 'hour': 7},
                'options': {'queue': 'llm', 'expires': 3600},
            },
            'investo-snapshot-risk-daily': {
                'task': 'geopol.investo.snapshot_risk_daily',
                'schedule': {'minute': 0, 'hour': 6},
                'options': {'queue': 'data', 'expires': 3600},
            },
            # Indice de conflit (ACLED hebdomadaire, UCDP et WGI annuels) : avant le board de 05:20
            'investo-conflict-index': {
                'task': 'geopol.investo.precompute_conflict_index',
                'schedule': {'minute': 50, 'hour': 4},
                'options': {'queue': 'data', 'expires': 43200},
            },

            # ── Terminal Financier (ticker band + market movers) ──
            'precompute-ticker-band': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_ticker_band',
                'schedule': {'hour': '4,9,11,18', 'minute': 40},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-market-movers': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_market_movers',
                'schedule': {'hour': '4,9,11,18', 'minute': 42},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-crypto-prices': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_crypto_prices',
                'schedule': {'hour': '4,9,12,18', 'minute': 45},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-bond-signals': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_bond_signals',
                'schedule': {'hour': '4,9,12,18', 'minute': 50},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-precursors': {               # indicateurs précurseurs, mesure seule (lot 8, 20/12/2026)
                'task': 'Flask.tasks.scheduled_tasks.precompute_precursors',
                'schedule': {'hour': 7, 'minute': 35},
                'options': {'queue': 'data', 'expires': 21600},
            },
            'precompute-carry-trade': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_carry_trade',
                'schedule': {'hour': '4,8,12,16,20', 'minute': 55},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-cascade-index': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_cascade_index',
                'schedule': {'hour': '5,9,13,17,21', 'minute': 10},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-correlations': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_correlations',
                'schedule': {'hour': '6,10,14,18,22', 'minute': 25},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-market-regime': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_market_regime',
                'schedule': {'hour': '6,10,14,18,22', 'minute': 35},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'aggregate-chokepoint-transit': {
                'task': 'Flask.tasks.scheduled_tasks.aggregate_chokepoint_transit',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'data', 'expires': 1800},
            },
            'scan-port-occupancy': {
                'task': 'Flask.tasks.scheduled_tasks.scan_port_occupancy',
                'schedule': {'hour': '6,14,22', 'minute': 30},
                'options': {'expires': 3600, 'queue': 'data'},
            },
            'precompute-rss-logistics': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_rss_logistics',
                'schedule': {'hour': '6,10,14,18,22', 'minute': 45},
                'options': {'queue': 'data', 'expires': 7200},
            },
            # S3b-bis : indice de tension du fret (après le pont RSS, avant la théorie des jeux de 9 h, 15 h, 21 h)
            'compute-freight-tension': {
                'task': 'Flask.tasks.scheduled_tasks.compute_freight_tension',
                'schedule': {'hour': '6,10,14,18,22', 'minute': 50},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-logistics-stress': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_logistics_stress',
                'schedule': {'hour': '7,11,15,19,23', 'minute': 20},
                'options': {'queue': 'data', 'expires': 7200},
            },
            'precompute-breadth': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_breadth',
                'schedule': {'hour': '7,11,15,19,23', 'minute': 40},
                'options': {'expires': 7200, 'queue': 'data'},
            },
            'precompute-refuge-flow': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_refuge_flow',
                'schedule': {'hour': '7,11,15,19,23', 'minute': 45},
                'options': {'expires': 7200, 'queue': 'data'},
            },
            'precompute-concentration': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_concentration',
                'schedule': {'hour': '2,14', 'minute': 15},
                'options': {'expires': 43200, 'queue': 'data'},
            },
            'precompute-price-history': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_price_history',
                'schedule': {'hour': 5, 'minute': 0},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'precompute-fred-bankrate': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_fred_bankrate',
                'schedule': {'hour': 8, 'minute': 30},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'precompute-fred-us-macro': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_fred_us_macro',
                'schedule': {'hour': 9, 'minute': 0},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'precompute-fred-real-rates': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_fred_real_rates',
                'schedule': {'hour': 9, 'minute': 30},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'precompute-fred-sovereign-bonds': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_fred_sovereign_bonds',
                'schedule': {'hour': '4,12', 'minute': 17},
                'options': {'queue': 'data', 'expires': 43200},
            },
            'precompute-imf-bis': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_imf_bis',
                'schedule': {'hour': 4, 'minute': 0},
                'options': {'queue': 'data', 'expires': 43200},
            },
            # ── Energy Intelligence ──────────────────────────────
            'fetch-owid-energy': {
                'task': 'geopol.energy.fetch_owid',
                'schedule': {'day_of_week': 'monday', 'hour': 4, 'minute': 0},
                'options': {'expires': 86400, 'queue': 'celery'},
            },
            'compute-esi': {
                'task': 'geopol.energy.compute_esi',
                'schedule': {'hour': 6, 'minute': 0},
                'options': {'expires': 43200, 'queue': 'celery'},
            },
            'fetch-odre-national': {
                'task': 'geopol.energy.fetch_odre_national',
                'schedule': {'hour': '*/2', 'minute': 10},
                'options': {'expires': 7200, 'queue': 'celery'},
            },
            'fetch-odre-extended': {
                'task': 'geopol.energy.fetch_odre_extended',
                'schedule': {'hour': '*/6', 'minute': 43},
                'options': {'expires': 21600, 'queue': 'data'},
            },
            'fetch-eurostat-energy': {
                'task': 'geopol.energy.fetch_eurostat_energy',
                'schedule': {'hour': 5, 'minute': 30, 'day_of_week': '1'},
                'options': {'expires': 86400, 'queue': 'celery'},
            },
            # ──── Intrants agricoles (engrais, gaz, carburants) : sources mensuelles et annuelles ──
            'agri-inputs': {
                'task': 'geopol.economic.agri_inputs',
                'schedule': {'hour': 5, 'minute': 23},
                'options': {'expires': 86400, 'queue': 'data'},
            },
            # Flux d'engrais par bloc (COMTRADE, annuel) : hebdomadaire, le lundi
            'agri-flows': {
                'task': 'geopol.economic.agri_flows',
                'schedule': {'hour': 5, 'minute': 41, 'day_of_week': '1'},
                'options': {'expires': 86400, 'queue': 'data'},
            },
            # Commerce bilatéral des paires de la théorie des jeux (COMTRADE, annuel) : hebdomadaire, le lundi
            'gt-bilateral-trade': {
                'task': 'geopol.game_theory.bilateral_trade',
                'schedule': {'hour': 5, 'minute': 53, 'day_of_week': '1'},
                'options': {'expires': 86400, 'queue': 'data'},
            },
            # Veille des mesures commerciales de l'UE (Access2Markets) : quotidienne, détection seulement
            'trade-measures-watch': {
                'task': 'geopol.economic.trade_measures_watch',
                'schedule': {'hour': 6, 'minute': 13},
                'options': {'expires': 86400, 'queue': 'data'},
            },
            # Mesures datées des actes de l'UE : chaque heure (le délai de relecture de 48 h court en heures)
            'eu-measures-refresh': {
                'task': 'geopol.economic.eu_measures_refresh',
                'schedule': {'minute': 27},
                'options': {'expires': 3000, 'queue': 'data'},
            },
            # ──── Oil Refining (Crack Spread FRED/EIA) ──────────────────
            'refining-crack-spread': {
                'task': 'geopol.refining.compute_crack_spread',
                'schedule': {'hour': '*/3', 'minute': 47},
                'options': {'expires': 10800, 'queue': 'data'},
            },
            'refining-scrape-refineries': {
                'task': 'geopol.refining.scrape_refineries',
                'schedule': {'day_of_week': '1', 'hour': 5, 'minute': 13},
                'options': {'expires': 86400, 'queue': 'data'},
            },
            # ──── Environmental (Open-WX-API) ──────────────────────────
            'env-water-fetch': {
                'task': 'geopol.env.fetch_water',
                'schedule': {'minute': '7,22,37,52'},
                'options': {'expires': 900, 'queue': 'data'},
            },
            'env-airquality-fetch': {
                'task': 'geopol.env.fetch_airquality',
                'schedule': {'minute': 23},
                'options': {'expires': 3600, 'queue': 'data'},
            },
            'env-ocean-fetch': {
                'task': 'geopol.env.fetch_ocean',
                'schedule': {'minute': '13,43'},
                'options': {'expires': 1800, 'queue': 'data'},
            },
            'env-snow-fetch': {
                'task': 'geopol.env.fetch_snow',
                'schedule': {'hour': '4,10,16,22', 'minute': 17},
                'options': {'expires': 21600, 'queue': 'data'},
            },
            'env-omega-signals': {
                'task': 'geopol.env.compute_signals',
                'schedule': {'minute': 53},
                'options': {'expires': 3600, 'queue': 'data'},
            },
            # ──── Game Theory ─────────────────────────────────────────
            'compute-game-theory-ormuz': {
                'task': 'Flask.tasks.scheduled_tasks.compute_game_theory',
                'schedule': {'hour': '3,9,15,21', 'minute': 30},
                'options': {'expires': 21600},
            },
            # Positions réelles des fonds de matériaux (addendum 95) : un fichier par séance chez l'émetteur
            'refresh-fund-holdings': {
                'task': 'Flask.tasks.scheduled_tasks.refresh_fund_holdings',
                'schedule': {'hour': 14, 'minute': 41},
                'options': {'expires': 43200, 'queue': 'slow'},
            },
            # Fragilité sociale d'OMEGA (addenda 93 et 94) : séries mensuelles, une fois par jour, heure creuse
            'refresh-social-fragility': {
                'task': 'Flask.tasks.scheduled_tasks.refresh_social_fragility',
                'schedule': {'hour': 5, 'minute': 23},
                'options': {'expires': 86400, 'queue': 'slow'},
            },
            # Game Theory — conflits UCDP, belligérants et alliances (addendum 89) : une fois par jour, heure creuse
            'refresh-game-theory-conflicts': {
                'task': 'Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts',
                'schedule': {'hour': 4, 'minute': 47},
                'options': {'expires': 86400, 'queue': 'slow'},   # téléchargement UCDP (~15 Mo) : hors de `data`
            },
            # Game Theory — UN Votes concordance (weekly, Sunday 5h)
            'refresh-un-votes': {
                'task': 'Flask.tasks.scheduled_tasks.refresh_un_votes',
                'schedule': {'hour': 5, 'minute': 0, 'day_of_week': '0'},
                'options': {'expires': 604800, 'queue': 'celery'},
            },
            # Game Theory — Travel Advisories (daily 6h15)
            'refresh-travel-advisories': {
                'task': 'Flask.tasks.scheduled_tasks.refresh_travel_advisories',
                'schedule': {'hour': 6, 'minute': 15},
                'options': {'expires': 86400, 'queue': 'celery'},
            },
            # Relations entre États — mesures d'État : Federal Register, OFAC, carte des sanctions UE, listes UK et Canada
            'relations-state-measures': {
                'task': 'geopol.relations.collect_state_measures',
                'schedule': {'hour': '6,18', 'minute': 40},
                'options': {'queue': 'data', 'expires': 21600},
            },
            # Relations entre États — relations bilatérales : fichiers d'événements ouverts de GDELT (toutes les heures)
            'relations-gdelt-hourly': {
                'task': 'geopol.relations.collect_gdelt',
                'schedule': {'minute': 25},
                'options': {'queue': 'data', 'expires': 3000},
            },
            # Relations entre États — Conseil de sécurité de l'ONU : résolutions et votes par État (2 fois par jour)
            'relations-un-security-council': {
                'task': 'geopol.relations.collect_un_security_council',
                'schedule': {'hour': '7,19', 'minute': 50},
                'options': {'queue': 'data', 'expires': 21600},
            },
            # Archive longue durée : séries qui expirent (historiques Redis, tables SQLite) copiées vers PostgreSQL (4 fois par jour)
            'archive-volatile-series': {
                'task': 'geopol.archive.archive_volatile_series',
                'schedule': {'hour': '1,7,13,19', 'minute': 25},
                'options': {'queue': 'data', 'expires': 10800},
            },
            # Prix quotidiens : séances closes de la veille (UTC) de l'univers déclaré, avec rattrapage de la période maximale pour
            # tout actif encore sans historique ; resynchronisation complète le dimanche (clôtures ajustées révisées)
            'archive-daily-prices': {
                'task': 'geopol.archive.record_daily_prices',
                'schedule': {'hour': 0, 'minute': 50},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            'archive-daily-prices-full': {
                'task': 'geopol.archive.record_daily_prices',
                'schedule': {'hour': 3, 'minute': 20, 'day_of_week': 'sunday'},
                'kwargs': {'full': True},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            # Signaux faibles : enregistrement des séries quotidiennes et détection des écarts (toutes les heures)
            'weak-signals-record': {
                'task': 'geopol.weak_signals.record_and_detect',
                'schedule': {'minute': 40},
                'options': {'queue': 'data', 'expires': 3000},
            },
            # ICR — Indice du Coût Réel (2x/jour 08h30, 20h30)
            'precompute-real-cost-index': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_real_cost_index',
                'schedule': {'hour': '8,20', 'minute': 30},
                # FI-04 : queue data (collecte FAO/Open Prices/Eurostat), pas celery
                'options': {'expires': 7200, 'queue': 'data'},
            },

            # ── Analyse technique (archive des prix, tous les actifs du registre) : après l'archive de 00:50, puis toutes
            # les 6 heures ; sa clé vit 8 heures, elle ne s'éteint que si la tâche s'arrête (avant : 8-20 h UTC, clé de 4 h,
            # vide la nuit pendant les séances asiatiques) ──
            'precompute-technical-analysis': {
                'task': 'Flask.tasks.scheduled_tasks.precompute_technical_analysis',
                'schedule': {'hour': '1,7,13,19', 'minute': 40},
                'options': {'expires': 7200, 'queue': 'data'},
            },
            # ── Trade-Bot P0 — scan periodique signaux ──
            'tradebot-periodic-scan': {
                'task': 'geopol.tradebot.periodic_scan',
                'schedule': {'minute': '*/30'},
                'options': {'queue': 'tradebot', 'expires': 1800},
            },
            # Phase V — evaluation des decisions arrivees a horizon (toutes les 3 h :
            # le prix lu reste proche de l'horizon ; l'ancien passage quotidien
            # plafonne a 200 laissait le retard grossir)
            'tradebot-validate-outcomes': {
                'task': 'geopol.tradebot.validate_outcomes',
                'schedule': {'hour': '*/3', 'minute': 37},
                'options': {'queue': 'tradebot', 'expires': 10800},
            },

            # Phase E — mark-to-market portefeuille virtuel (30 min, jour et nuit :
            # les cryptos cotent en continu ; hors seance, le cours ne bouge pas)
            'tradebot-mark-to-market': {
                'task': 'geopol.tradebot.mark_to_market',
                'schedule': {'minute': '13,43'},
                'options': {'queue': 'tradebot', 'expires': 1800},
            },

            # v2.2 A1 — inertie mesuree et modele organisationnel, apres l'archive des cours (0 h 50)
            'tradebot-compute-inertia': {
                'task': 'geopol.tradebot.compute_inertia',
                'schedule': {'hour': 1, 'minute': 40},
                'options': {'queue': 'slow', 'expires': 14400},
            },
            # Vague de marché (profils, addendum 105) : après l'archive des cours de 0 h 50 ; observation seule
            'tradebot-market-wave': {
                'task': 'geopol.tradebot.market_wave',
                'schedule': {'hour': 2, 'minute': 35},
                'options': {'queue': 'slow', 'expires': 14400},
            },

            # S2 — bulletin d'OMEGA (appreciations notees a l'horizon de chaque actif, contrefactuel sans OMEGA)
            'tradebot-omega-bulletin': {
                'task': 'geopol.tradebot.omega_bulletin',
                'schedule': {'hour': 4, 'minute': 20, 'day_of_week': 0},
                'options': {'queue': 'slow', 'expires': 43200},
            },

            # Audit trail — snapshot quotidien Trade-Bot (23h55 UTC)
            'tradebot-daily-snapshot': {
                'task': 'geopol.tradebot.daily_snapshot',
                'schedule': {'hour': 23, 'minute': 55},
                'options': {'queue': 'tradebot', 'expires': 86400},
            },

            # Calibration confiance vs win rate (1x/jour a 5h17 UTC)
            'tradebot-calibrate-confidence': {
                'task': 'geopol.tradebot.calibrate_confidence',
                'schedule': {'hour': 5, 'minute': 17},
                'options': {'queue': 'tradebot', 'expires': 86400},
            },

            # ── Editorial (IMAP poll Gmail → homepage) ──
            'editorial-fetch-emails': {
                'task': 'Flask.tasks.editorial_tasks.fetch_editorial_emails',
                'schedule': {'minute': '*/5'},
                'options': {'expires': 300},
            },
            'editorial-generate-note': {
                'task': 'geopol.editorial.generate_note',
                'schedule': {'hour': '6,12,18', 'minute': 33},
                'options': {'expires': 14400, 'queue': 'llm'},
            },

            # ── Snapshot Homepage (Niveau 2 architecture) ──
            'homepage-snapshot': {
                'task': 'tasks.snapshot.build_homepage',
                'schedule': {'minute': '*/10'},   # toutes les 10 min (lot 4 ; toutes les 3 min auparavant)
                'options': {'expires': 600, 'priority': 9},
            },

            # ── BOJ — Bank of Japan (3x/jour, decale vs Tokyo close 15h JST) ──
            'boj-snapshot': {
                'task': 'Flask.tasks.scheduled_tasks.boj_snapshot',
                'schedule': {'hour': '3,9,15', 'minute': 10},
                'options': {'queue': 'data', 'expires': 28800},
            },
        },
    )

    # Convertir les schedules dict en crontab
    from celery.schedules import crontab
    for name, entry in celery.conf.beat_schedule.items():
        if isinstance(entry.get('schedule'), dict):
            entry['schedule'] = crontab(**entry['schedule'])

    # Auto-discover des tâches
    celery.autodiscover_tasks(['Flask.tasks'])

    # Si une app Flask est fournie, lier le contexte
    if app is not None:
        class ContextTask(celery.Task):
            abstract = True

            def __call__(self, *args, **kwargs):
                with app.app_context():
                    return self.run(*args, **kwargs)

        celery.Task = ContextTask
        app.extensions['celery'] = celery

    return celery


# Instance globale — utilisée par les workers Celery (lancés hors Flask)
# et importée par les modules de tâches
celery_app = make_celery()

# Import explicite des tâches pour que le worker les enregistre
import Flask.tasks.scheduled_tasks  # noqa: F401,E402
import Flask.tasks.social_tasks     # noqa: F401,E402
import Flask.tasks.rag_tasks        # noqa: F401,E402
import Flask.tasks.auth_tasks       # noqa: F401,E402
import Flask.tasks.yolo_tasks       # noqa: F401,E402
import Flask.tasks.security_tasks   # noqa: F401,E402
import Flask.tasks.oracle_tasks           # noqa: F401,E402
import Flask.tasks.lora_tasks             # noqa: F401,E402
import Flask.tasks.ds_agent_tasks        # noqa: F401,E402
import Flask.tasks.ia_tasks              # noqa: F401,E402
import Flask.tasks.event_detector_tasks  # noqa: F401,E402
import Flask.tasks.sdr_tasks             # noqa: F401,E402
import Flask.tasks.learning_tasks        # noqa: F401,E402
import Flask.tasks.politico_tasks        # noqa: F401,E402
import Flask.tasks.investo_tasks        # noqa: F401,E402
import Flask.tasks.translation_tasks    # noqa: F401,E402
import Flask.tasks.energy_tasks         # noqa: F401,E402
import Flask.tasks.refining_tasks      # noqa: F401,E402
import Flask.tasks.agri_inputs_tasks   # noqa: F401,E402
import Flask.tasks.agri_flows_tasks    # noqa: F401,E402
import Flask.tasks.bilateral_trade_tasks  # noqa: F401,E402
import Flask.tasks.trade_measures_tasks  # noqa: F401,E402
import Flask.tasks.eu_measures_tasks  # noqa: F401,E402
import Flask.tasks.pattern_tasks       # noqa: F401,E402
import Flask.tasks.maslow_tasks        # noqa: F401,E402
import Flask.tasks.editorial_tasks    # noqa: F401,E402
import Flask.tasks.snapshot_tasks          # noqa: F401,E402
import Flask.tasks.relations_tasks         # noqa: F401,E402
import Flask.tasks.archive_tasks           # noqa: F401,E402
import Flask.tasks.weak_signals_tasks      # noqa: F401,E402
import Flask.tasks.strategic_deps_tasks   # noqa: F401,E402
import Flask.tasks.tradebot_tasks        # noqa: F401,E402
import Flask.tasks.tradebot_v2_tasks     # noqa: F401,E402
import Flask.tasks.tradebot_sector_tasks  # noqa: F401,E402
import Flask.tasks.ticker_tasks          # noqa: F401,E402
import Flask.tasks.environmental_tasks  # noqa: F401,E402
import Flask.tasks.hf_dataset_tasks    # noqa: F401,E402
import Flask.tasks.sec_13f_tasks       # noqa: F401,E402

# ── Pre-warm au démarrage du worker ─────────────────────────────────────────
# Déclenche immédiatement les tâches critiques dès que le worker est prêt,
# pour éviter la fenêtre de warming (jusqu'à 20 min après restart).
# Seules les tâches rapides et sans dépendance lourde sont pré-chauffées.
from celery.signals import worker_ready, task_postrun  # noqa: E402


@task_postrun.connect
def _count_task_completed(sender=None, task_id=None, task=None, **kwargs):
    """Compteur PG des tâches cumulées (homepage) — incrémenté à chaque tâche terminée.

    Source de vérité : table system_counters (Flask/task_counter.py), à la place
    de dbsize(Redis DB1) qui ne mesurait que les clés résultat non expirées (TTL 1h).
    Ne jamais faire échouer la tâche : tout est gardé en try/except.
    """
    try:
        from Flask.task_counter import increment_task_counter
        increment_task_counter()
    except Exception as e:
        logger.warning("[TASK_COUNTER] postrun signal: %s", e)

@worker_ready.connect
def _prewarm_caches(sender=None, **kwargs):
    """
    Pré-chauffe les caches Redis critiques dès que le worker accepte des tâches.
    - Vérifie Redis avant d'envoyer (skip si déjà chaud)
    - Échelonne les tâches lourdes (30s entre chaque) pour éviter le spike mémoire
    """
    import threading, time

    def _fire():
        time.sleep(10)  # laisser le worker finir son initialisation

        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0, decode_responses=True)
            # Verrou global : un seul worker fait le prewarm (évite doublons si 2+ workers démarrent)
            if not _r.set('celery:prewarm:lock', '1', nx=True, ex=300):
                logger.info("[PREWARM] Autre worker en cours de prewarm, skip")
                return
        except Exception:
            _r = None

        # (task_name, redis_key_prefix, délai_avant_envoi_secondes)
        # délai=0 → tâches légères tirées immédiatement
        # délai=N → tâches lourdes échelonnées pour éviter pic mémoire simultané
        _tasks_to_prewarm = [
            ('tasks.security.refresh_widget_data',                    'sec:widget_data',          0),
            ('tasks.security.refresh_death_stats',                    'sec:death:stats',          0),
            ('Flask.tasks.scheduled_tasks.fetch_earthquakes_snapshot','map:earthquakes:geojson',  15),
            ('Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot',  'map:conflicts:geojson',    30),   # → slow
            ('tasks.security.refresh_local_conflicts',                'sec:local_conflicts:7_1',  60),   # → slow
            ('tasks.security.refresh_cve_threats',                    'sec:threats:cve',          90),
            ('tasks.security.scan_cyber_rss',                         'sec:cyber:rss',           120),
            ('Flask.tasks.sdr_tasks.fft_spectrum_scan',               'sdr:fft:latest',          150),
            ('Flask.tasks.scheduled_tasks.precompute_narrative_patterns','geo_narrative:patterns:7:2',180),
            ('geopol.investo.precompute_conflict_index',                'investo:conflict_index',  195),
            ('geopol.investo.precompute_board',                         'investo:countries',       210),
            ('Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores','strategic:deps:ranking',  240),
        ]

        elapsed = 0
        for task_name, redis_key, delay in _tasks_to_prewarm:
            # Pause échelonnée
            if delay > elapsed:
                time.sleep(delay - elapsed)
                elapsed = delay

            # Skip si cache déjà chaud ET contient des données réelles
            if _r:
                try:
                    if _r.exists(redis_key):
                        # Pour sec:widget_data, vérifier la qualité des données
                        if redis_key == 'sec:widget_data':
                            import json as _json
                            raw = _r.get(redis_key)
                            if raw:
                                try:
                                    cached = _json.loads(raw) if isinstance(raw, (str, bytes)) else raw
                                    if not cached.get('has_real_data', False):
                                        logger.info(f"[PREWARM] Cache stale (fallback), re-fetch: {redis_key}")
                                    else:
                                        logger.info(f"[PREWARM] Cache chaud + réel, skip: {redis_key}")
                                        continue
                                except Exception:
                                    pass
                        else:
                            logger.info(f"[PREWARM] Cache chaud, skip: {redis_key}")
                            continue
                except Exception:
                    pass

            try:
                # Résoudre la queue via task_routes
                route = celery_app.conf.task_routes.get(task_name, {})
                queue = route.get('queue', 'celery') if isinstance(route, dict) else 'celery'
                celery_app.send_task(task_name, kwargs={}, queue=queue)
                logger.info(f"[PREWARM] Tâche envoyée: {task_name} → queue={queue}")
            except Exception as e:
                logger.warning(f"[PREWARM] Échec envoi {task_name}: {e}")

    threading.Thread(target=_fire, daemon=True, name='celery-prewarm').start()
    logger.info("[PREWARM] Pre-warm échelonné planifié (8 tâches, délais 0-150s)")
