"""
Système de Jobs Planifiés pour GEOPOL Analytics
Actualisation automatique des données économiques et boursières
"""

import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

# Configuration du logger
logger = logging.getLogger(__name__)

# Timezone Europe/Paris
PARIS_TZ = pytz.timezone('Europe/Paris')

# Référence app pour les jobs nécessitant le contexte Flask (rss, social, osome)
_app_ref = None

# ============================================================================
# JOBS PLANIFIÉS
# ============================================================================

def job_update_insee_data():
    """
    Job quotidien : Actualisation données INSEE
    Horaire : 19h00 (après publication des données)
    """
    try:
        logger.info("[MIGRATION] [JOB] Début actualisation données INSEE...")

        from indicators_data_collector import IndicatorsDataCollector
        collector = IndicatorsDataCollector()

        # Forcer le rafraîchissement du cache INSEE
        france_data = collector.get_france_indicators(force_refresh=True)

        if france_data:
            logger.info(f"[OK] [JOB] INSEE actualisé : {len(france_data)} indicateurs")
        else:
            logger.warning("[WARN] [JOB] Aucune donnée INSEE récupérée")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur actualisation INSEE: {e}", exc_info=True)


def job_update_eurostat_data():
    """
    Job quotidien : Actualisation données Eurostat
    Horaire : 19h30 (décalé de 30min après INSEE)
    """
    try:
        logger.info("[MIGRATION] [JOB] Début actualisation données Eurostat...")

        from indicators_data_collector import IndicatorsDataCollector
        collector = IndicatorsDataCollector()

        # Rafraîchir les données internationales
        intl_data = collector.get_international_indicators()

        if intl_data:
            logger.info(f"[OK] [JOB] Eurostat actualisé : {len(intl_data)} indicateurs")
        else:
            logger.warning("[WARN] [JOB] Aucune donnée Eurostat récupérée")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur actualisation Eurostat: {e}", exc_info=True)


def job_update_markets_data():
    """
    Job quotidien : Actualisation données marchés financiers
    Horaire : 18h30 (après fermeture des marchés européens)
    """
    try:
        logger.info("[MIGRATION] [JOB] Début actualisation marchés financiers...")

        from indicators_data_collector import IndicatorsDataCollector
        collector = IndicatorsDataCollector()

        # Rafraîchir les indices boursiers
        markets_data = collector.get_markets_indicators(period='6mo')

        if markets_data:
            indices_count = len([k for k in markets_data.keys() if k != 'timestamp'])
            logger.info(f"[OK] [JOB] Marchés actualisés : {indices_count} indices")
        else:
            logger.warning("[WARN] [JOB] Aucune donnée marchés récupérée")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur actualisation marchés: {e}", exc_info=True)


def job_cleanup_old_cache():
    """
    Job hebdomadaire : Nettoyage des anciennes données de cache
    Horaire : Dimanche 02h00
    """
    try:
        logger.info("🧹 [JOB] Début nettoyage cache...")

        from cache_manager import cache_manager

        # 1. Supprimer les caches expirés
        expired_count = cache_manager.cleanup_expired()
        logger.info(f"   ✓ Caches expirés supprimés: {expired_count}")

        # 2. Nettoyer les fichiers > 7 jours (fenêtre glissante)
        old_count = cache_manager.cleanup_old(days=7)
        logger.info(f"   ✓ Fichiers >7j supprimés: {old_count}")

        # 3. Afficher les statistiques finales
        stats = cache_manager.get_stats()
        logger.info(f"   [DATA] Cache après nettoyage:")
        logger.info(f"      - Fichiers: {stats['total_files']}")
        logger.info(f"      - Taille: {stats['total_size_mb']} MB")
        logger.info(f"      - Compressés: {stats['compressed_files']}")

        logger.info("[OK] [JOB] Nettoyage cache terminé")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur nettoyage cache: {e}", exc_info=True)


def job_health_check():
    """
    Job fréquent : Vérification santé du système
    Horaire : Toutes les 6 heures
    """
    try:
        logger.debug("💓 [JOB] Health check...")

        # Vérifications basiques
        from indicators_data_collector import IndicatorsDataCollector
        collector = IndicatorsDataCollector()

        # Tester connectivité sources
        health_status = {
            'insee': collector.insee_scraper is not None,
            'eurostat': collector.eurostat is not None,
            'yfinance': collector.yfinance is not None,
            'google_finance': collector.google_finance is not None
        }

        active_sources = sum(health_status.values())
        logger.info(f"[OK] [JOB] Health check OK : {active_sources}/4 sources actives")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur health check: {e}", exc_info=True)


def job_check_sdr_servers():
    """
    Job périodique : Vérification de la disponibilité des serveurs WebSDR/KiwiSDR
    Horaire : Toutes les 30 minutes
    Met à jour le statut (online/offline) de chaque serveur dans sdr.db
    """
    try:
        logger.info("[SDR] [JOB] Début vérification serveurs WebSDR...")

        from Flask.sdr.services.websdr_checker import WebSDRChecker
        checker = WebSDRChecker()
        results = checker.check_all_servers()

        online = sum(1 for r in results if r.get('status') == 'online')
        offline = sum(1 for r in results if r.get('status') == 'offline')
        unknown = len(results) - online - offline

        logger.info(
            f"[OK] [JOB] SDR check terminé : {len(results)} serveurs vérifiés "
            f"— {online} online / {offline} offline / {unknown} unknown"
        )

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur vérification serveurs SDR: {e}", exc_info=True)


def job_omega_sweep():
    """
    Job périodique : Omega Engine — sweep complet des métriques OSINT + marchés.
    Horaire : Toutes les 15 minutes.
    Calcule les variations significatives et alerte via Telegram/Discord si P4 actif.
    """
    try:
        logger.info("[OMEGA] [JOB] Début sweep Omega Engine...")
        from Flask.lib.omega_collector import omega_collector
        result = omega_collector.run_sweep()
        direction  = result.get('direction', 'STABLE')
        n_critical = result.get('critical_count', 0)
        n_high     = result.get('high_count', 0)
        logger.info(
            "[OK] [JOB] Omega sweep terminé — direction:%s critical:%d high:%d",
            direction, n_critical, n_high
        )
        # Notification SSE aux navigateurs connectés (si P2 déployé)
        try:
            from Flask.modules.core.omega_routes import notify_sse_clients
            notify_sse_clients(result)
        except Exception:
            pass
        # Alertes push Telegram + Discord (P4)
        try:
            from Flask.lib.alerts.alert_evaluator import alert_evaluator
            from Flask.lib.alerts.telegram_bot    import telegram_alerter
            from Flask.lib.alerts.discord_bot     import discord_alerter
            decision = alert_evaluator.evaluate(result)
            if decision.should_alert:
                tg_ok = telegram_alerter.send_alert(decision)
                dc_ok = discord_alerter.send_alert(decision)
                logger.info(
                    "[ALERTS] [JOB] Alerte envoyée tier=%s tg=%s dc=%s",
                    decision.tier, tg_ok, dc_ok
                )
        except Exception as e:
            logger.debug("[ALERTS] [JOB] Alertes push non envoyées: %s", e)
    except Exception as e:
        logger.error("[ERROR] [JOB] Erreur Omega sweep: %s", e, exc_info=True)


def job_generate_flux_alerts():
    """
    Job periodique : Generation des alertes Flux Strategiques
    Horaire : Toutes les 30 minutes
    Scanne GDELT, RSS, prix pour les materiaux critiques et publie les alertes
    """
    try:
        logger.info("[FLUX] [JOB] Debut generation alertes Flux Strategiques...")

        from Flask.fluxStrategiques.alerts_generator import get_alerts_generator
        generator = get_alerts_generator()
        stats = generator.run()

        if stats:
            total = stats["gdelt_alerts"] + stats["rss_alerts"] + stats["price_alerts"]
            logger.info(
                f"[OK] [JOB] Alertes Flux generees : {total} "
                f"(GDELT:{stats['gdelt_alerts']}, RSS:{stats['rss_alerts']}, "
                f"Prix:{stats['price_alerts']})"
            )
        else:
            logger.warning("[WARN] [JOB] Aucune alerte generee")

    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur generation alertes Flux: {e}", exc_info=True)


def job_fetch_rss_auto():
    """
    Job périodique : Récupération automatique des flux RSS actifs.
    Horaire : Toutes les 3 heures.
    Utilise le rss_manager pour fetcher tous les flux RSS enregistrés en DB.
    """
    if not _app_ref:
        logger.warning("[RSS] [JOB] _app_ref non défini — init_scheduler non encore appelé")
        return
    try:
        logger.info("[RSS] [JOB] Début collecte automatique flux RSS...")
        with _app_ref.app_context():
            rss_manager = _app_ref.config.get('RSS_MANAGER') or _app_ref.config.get('rss_manager')
            if not rss_manager:
                logger.warning("[RSS] [JOB] rss_manager non disponible dans app.config")
                return

            db_feeds = rss_manager.db_manager.get_rss_feeds(enabled_only=True)
            feed_urls = [f['url'] for f in db_feeds if f.get('url')]

            if not feed_urls:
                logger.warning("[RSS] [JOB] Aucun flux RSS actif en base")
                return

            logger.info(f"[RSS] [JOB] Collecte de {len(feed_urls)} flux...")
            results = rss_manager.update_feeds(feed_urls)
            saved = results.get('new_articles', 0)
            logger.info(f"[OK] [JOB] RSS: {saved} nouveaux articles sauvegardés sur {results.get('total_articles', 0)} parsés depuis {len(feed_urls)} flux")
    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur collecte RSS auto: {e}", exc_info=True)


def job_fetch_social_auto():
    """
    Job périodique : Collecte des posts réseaux sociaux via OSoME scheduler.
    Horaire : 4 fois/jour (0h, 6h, 12h, 18h heure de Paris).
    Synchronisé avec la collecte RSS pour un traitement cohérent.
    """
    if not _app_ref:
        logger.warning("[SOCIAL] [JOB] _app_ref non défini")
        return
    try:
        logger.info("[SOCIAL] [JOB] Début collecte automatique réseaux sociaux...")
        with _app_ref.app_context():
            osome_scheduler = _app_ref.config.get('osome_scheduler')
            if osome_scheduler:
                result = osome_scheduler.trigger_fetch_now()
                saved = result.get('posts_saved', result.get('posts_fetched', 0))
                logger.info(f"[OK] [JOB] Social: {saved} posts collectés")
            else:
                # Fallback : social_aggregator direct
                social_aggregator = _app_ref.config.get('social_aggregator')
                if social_aggregator and hasattr(social_aggregator, 'fetch_all'):
                    result = social_aggregator.fetch_all()
                    logger.info(f"[OK] [JOB] Social (aggregator): {result}")
                else:
                    logger.warning("[SOCIAL] [JOB] Ni osome_scheduler ni social_aggregator disponibles")
    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur collecte sociale: {e}", exc_info=True)


def job_analyze_propagation():
    """
    Job périodique : Analyse de propagation sociale → table social_propagation.
    Horaire : 2 fois/jour (6h et 23h heure de Paris, hors heures de pointe).
    Alimente OSoME avec les chaînes de propagation détectées sur les 3 derniers jours.
    """
    if not _app_ref:
        logger.warning("[OSOME] [JOB] _app_ref non défini — init_scheduler non encore appelé")
        return
    try:
        logger.info("[OSOME] [JOB] Début analyse propagation sociale...")
        with _app_ref.app_context():
            # Priorité : osome_scheduler (inclut fetch + analyse)
            osome_scheduler = _app_ref.config.get('osome_scheduler')
            if osome_scheduler and hasattr(osome_scheduler, 'trigger_full_update'):
                result = osome_scheduler.trigger_full_update()
                logger.info(f"[OK] [JOB] OSoME full update: {result.get('analysis', {}).get('posts_analyzed', '?')} posts analysés")
                return

            propagation_detector = _app_ref.config.get('propagation_detector')
            if not propagation_detector:
                logger.warning("[OSOME] [JOB] propagation_detector non disponible")
                return

            result = propagation_detector.analyze_recent_posts(days=3)
            saved = result.get('propagations_saved', 0)
            detected = result.get('propagations_detected', 0)
            logger.info(
                f"[OK] [JOB] Propagation OSoME: {detected} détectées, {saved} sauvegardées"
            )
    except Exception as e:
        logger.error(f"[ERROR] [JOB] Erreur analyse propagation OSoME: {e}", exc_info=True)


# ============================================================================
# CONFIGURATION DU SCHEDULER
# ============================================================================

def init_scheduler(app):
    """
    Initialise et démarre le scheduler APScheduler

    Args:
        app: Instance Flask
    """

    # Enregistrer la référence app pour les jobs nécessitant le contexte Flask
    global _app_ref
    _app_ref = app

    # Créer le scheduler en mode background
    scheduler = BackgroundScheduler(
        daemon=True,
        timezone=PARIS_TZ
    )

    # Configuration des jobs
    jobs_config = [
        {
            'func': job_update_markets_data,
            'trigger': CronTrigger(hour=18, minute=30, timezone=PARIS_TZ),
            'id': 'update_markets',
            'name': 'Actualisation marchés financiers',
            'replace_existing': True
        },
        {
            'func': job_update_insee_data,
            'trigger': CronTrigger(hour=19, minute=0, timezone=PARIS_TZ),
            'id': 'update_insee',
            'name': 'Actualisation données INSEE',
            'replace_existing': True
        },
        {
            'func': job_update_eurostat_data,
            'trigger': CronTrigger(hour=19, minute=30, timezone=PARIS_TZ),
            'id': 'update_eurostat',
            'name': 'Actualisation données Eurostat',
            'replace_existing': True
        },
        {
            'func': job_cleanup_old_cache,
            'trigger': CronTrigger(day_of_week='sun', hour=2, minute=0, timezone=PARIS_TZ),
            'id': 'cleanup_cache',
            'name': 'Nettoyage cache hebdomadaire',
            'replace_existing': True
        },
        {
            'func': job_health_check,
            'trigger': CronTrigger(hour='*/6', timezone=PARIS_TZ),
            'id': 'health_check',
            'name': 'Vérification santé système',
            'replace_existing': True
        },
        {
            'func': job_check_sdr_servers,
            'trigger': CronTrigger(minute='*/30', timezone=PARIS_TZ),
            'id': 'check_sdr_servers',
            'name': 'Vérification serveurs WebSDR/KiwiSDR (toutes les 30 min)',
            'replace_existing': True
        },
        {
            'func': job_generate_flux_alerts,
            'trigger': CronTrigger(hour='8,18', minute=0, timezone=PARIS_TZ),
            'id': 'generate_flux_alerts',
            'name': 'Generation alertes Flux Strategiques (2x/jour 8h+18h)',
            'replace_existing': True
        },
        {
            'func': job_omega_sweep,
            'trigger': CronTrigger(minute='*/15', timezone=PARIS_TZ),
            'id': 'omega_sweep',
            'name': 'Omega Engine sweep (toutes les 15 min)',
            'replace_existing': True
        },
        {
            'func': job_fetch_rss_auto,
            'trigger': CronTrigger(hour='*/2', minute=0, timezone=PARIS_TZ),
            'id': 'fetch_rss_auto',
            'name': 'Collecte automatique flux RSS (toutes les 2h)',
            'replace_existing': True
        },
        {
            'func': job_fetch_social_auto,
            'trigger': CronTrigger(hour='*/2', minute=5, timezone=PARIS_TZ),
            'id': 'fetch_social_auto',
            'name': 'Collecte automatique réseaux sociaux (toutes les 2h)',
            'replace_existing': True
        },
        {
            'func': job_analyze_propagation,
            'trigger': CronTrigger(hour='1,7,13,19', minute=30, timezone=PARIS_TZ),
            'id': 'analyze_propagation_osome',
            'name': 'Analyse propagation OSoME (4x/jour : 1h30, 7h30, 13h30, 19h30)',
            'replace_existing': True
        }
    ]

    # Enregistrer tous les jobs
    for job_config in jobs_config:
        scheduler.add_job(**job_config)
        logger.info(f"[CALENDAR] Job enregistré: {job_config['name']}")

    # Démarrer le scheduler
    scheduler.start()
    logger.info("[OK] Scheduler démarré avec succès")
    logger.info(f"[CLOCK] Timezone: {PARIS_TZ}")

    # Lancer une collecte RSS + Social après le démarrage (évite de bloquer l'init)
    # On utilise threading.Timer au lieu d'un job APScheduler 'date' car lors d'un
    # restart systemd, l'ancien worker mourant tentait d'exécuter le job startup
    # → RuntimeError: cannot schedule new futures after interpreter shutdown
    import threading

    def _startup_rss():
        try:
            logger.info("[STARTUP] Lancement collecte RSS initiale...")
            job_fetch_rss_auto()
        except Exception as e:
            logger.error(f"[STARTUP] Erreur collecte RSS initiale: {e}")

    def _startup_social():
        try:
            logger.info("[STARTUP] Lancement collecte Social initiale...")
            job_fetch_social_auto()
        except Exception as e:
            logger.error(f"[STARTUP] Erreur collecte Social initiale: {e}")

    threading.Timer(180, _startup_rss).start()
    threading.Timer(240, _startup_social).start()
    logger.info("[STARTUP] Collecte RSS/Social programmée (180s/240s via Timer — laisse les modèles charger)")

    # Afficher les jobs programmés
    print("\n" + "=" * 70)
    print("[CALENDAR] JOBS PLANIFIÉS")
    print("=" * 70)
    for job in scheduler.get_jobs():
        print(f"  • {job.name}")
        print(f"    └─ Prochain run: {job.next_run_time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print("=" * 70 + "\n")

    # Stocker le scheduler dans l'app pour y accéder plus tard
    app.scheduler = scheduler

    return scheduler


def shutdown_scheduler(scheduler):
    """
    Arrête proprement le scheduler

    Args:
        scheduler: Instance APScheduler
    """
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("🛑 Scheduler arrêté")
