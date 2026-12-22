"""
Scheduler OSoME - Automatisation de la collecte et analyse
Récupère les posts sociaux et détecte les propagations automatiquement
"""

import logging
from datetime import datetime
from typing import Optional
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)


class OSoMEScheduler:
    """
    Scheduler pour automatiser les tâches OSoME :
    - Récupération des posts sociaux
    - Détection de propagation
    - Analyse des réseaux
    """

    def __init__(self, app, db_manager, social_aggregator, propagation_detector):
        self.app = app
        self.db_manager = db_manager
        self.social_aggregator = social_aggregator
        self.propagation_detector = propagation_detector

        self.scheduler = None
        self.is_running = False

        # Configuration
        self.config = {
            'fetch_interval_hours': 2,  # Récupération toutes les 2h
            'analysis_interval_hours': 3,  # Analyse toutes les 3h
            'fetch_enabled': True,
            'analysis_enabled': True
        }

    def start(self):
        """Démarre le scheduler (sauf en mode Celery où Beat gère les tâches)"""
        import os
        if os.environ.get('USE_CELERY') == '1':
            logger.info("[SKIP] OSoME Scheduler — délégué à Celery Beat")
            self.is_running = True  # pour que get_status() rapporte OK
            return

        if self.scheduler is not None:
            logger.warning("[WARN] Scheduler déjà démarré")
            return

        try:
            self.scheduler = BackgroundScheduler(daemon=True)

            # Tâche 1 : Récupération des posts sociaux (toutes les 2h)
            if self.config['fetch_enabled']:
                self.scheduler.add_job(
                    func=self._fetch_social_posts_job,
                    trigger=IntervalTrigger(hours=self.config['fetch_interval_hours']),
                    id='fetch_social_posts',
                    name='Récupération posts sociaux',
                    replace_existing=True,
                    max_instances=1
                )
                logger.info(f"[CALENDAR] Tâche programmée: Récupération posts (toutes les {self.config['fetch_interval_hours']}h)")

            # Tâche 2 : Analyse de propagation (toutes les 3h)
            if self.config['analysis_enabled']:
                self.scheduler.add_job(
                    func=self._analyze_propagation_job,
                    trigger=IntervalTrigger(hours=self.config['analysis_interval_hours']),
                    id='analyze_propagation',
                    name='Analyse de propagation',
                    replace_existing=True,
                    max_instances=1
                )
                logger.info(f"[CALENDAR] Tâche programmée: Analyse propagation (toutes les {self.config['analysis_interval_hours']}h)")

            # Démarrer le scheduler
            self.scheduler.start()
            self.is_running = True

            logger.info("[OK] OSoME Scheduler démarré")

            # Lancer une première analyse immédiatement (optionnel)
            # self._run_initial_collection()

        except Exception as e:
            logger.error(f"[ERROR] Erreur démarrage scheduler: {e}")
            self.scheduler = None
            self.is_running = False

    def stop(self):
        """Arrête le scheduler"""
        if self.scheduler is not None:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None
            self.is_running = False
            logger.info("🛑 OSoME Scheduler arrêté")

    def _fetch_social_posts_job(self):
        """
        Tâche : Récupération des posts sociaux
        Exécutée périodiquement par le scheduler
        """
        try:
            with self.app.app_context():
                logger.info("=" * 70)
                logger.info("[MIGRATION] TÂCHE AUTOMATIQUE: Récupération posts sociaux")
                logger.info(f"   Heure: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info("=" * 70)

                # Récupérer les posts (dernières 24h)
                from datetime import timedelta
                cutoff_date = datetime.now() - timedelta(days=1)
                posts = self.social_aggregator.fetch_recent_posts(cutoff_date)

                if posts:
                    # Analyse sentiment RoBERTa (max 30 posts par cycle — priorisés par engagement)
                    # Le reste sera analysé via /api/social/reanalyze-sentiment en batch
                    MAX_SENTIMENT = 30
                    posts_sorted = sorted(posts, key=lambda p: (
                        (p.get('engagement') or {}).get('likes', 0)
                        + (p.get('engagement') or {}).get('reposts', 0)
                        + (p.get('engagement') or {}).get('comments', 0)
                    ), reverse=True)

                    to_analyze = posts_sorted[:MAX_SENTIMENT]
                    to_skip = posts_sorted[MAX_SENTIMENT:]

                    try:
                        analyzed = self.social_aggregator.analyze_social_sentiment(to_analyze)
                    except Exception as e:
                        logger.warning(f"[WARN] Analyse sentiment échouée: {e}")
                        analyzed = [{**p, 'sentiment_score': 0.0, 'sentiment_type': 'neutral', 'sentiment_confidence': 0.0} for p in to_analyze]

                    skipped = [{**p, 'sentiment_score': 0.0, 'sentiment_type': 'neutral', 'sentiment_confidence': 0.0} for p in to_skip]
                    all_posts = analyzed + skipped
                    saved_count = self.social_aggregator.save_social_posts(all_posts)

                    roberta_count = sum(1 for p in analyzed if p.get('sentiment_type') != 'neutral')
                    logger.info(f"[OK] Posts récupérés: {len(posts)}, analysés sentiment: {len(to_analyze)} (RoBERTa: {roberta_count})")
                    logger.info(f"[OK] Posts sauvegardés: {saved_count}")

                    return {
                        'success': True,
                        'posts_fetched': len(posts),
                        'posts_saved': saved_count,
                        'timestamp': datetime.now().isoformat()
                    }
                else:
                    logger.warning("[WARN] Aucun post récupéré")
                    return {
                        'success': True,
                        'posts_fetched': 0,
                        'posts_saved': 0,
                        'message': 'Aucun post récupéré'
                    }

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération posts: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def _analyze_propagation_job(self):
        """
        Tâche : Analyse de propagation
        Exécutée périodiquement par le scheduler
        """
        try:
            with self.app.app_context():
                logger.info("=" * 70)
                logger.info("[SEARCH] TÂCHE AUTOMATIQUE: Analyse de propagation")
                logger.info(f"   Heure: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info("=" * 70)

                # Analyser les posts des 30 derniers jours (couvre toutes les periodes UI)
                result = self.propagation_detector.analyze_recent_posts(days=30)

                if result['success']:
                    logger.info(f"[OK] Posts analysés: {result['posts_analyzed']}")
                    logger.info(f"[OK] Propagations détectées: {result['propagations_detected']}")
                    logger.info(f"[OK] Propagations sauvegardées: {result['propagations_saved']}")
                else:
                    logger.warning(f"[WARN] Analyse échouée: {result.get('error', 'Erreur inconnue')}")

                return result

        except Exception as e:
            logger.error(f"[ERROR] Erreur analyse propagation: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def _run_initial_collection(self):
        """Lance une collecte initiale au démarrage"""
        try:
            logger.info("[LAUNCH] Lancement collecte initiale...")
            self._fetch_social_posts_job()

            # Attendre un peu avant de lancer l'analyse
            import time
            time.sleep(5)

            self._analyze_propagation_job()

        except Exception as e:
            logger.error(f"[ERROR] Erreur collecte initiale: {e}")

    def trigger_fetch_now(self):
        """Force une récupération immédiate (bouton manuel)"""
        logger.info("🔘 Récupération manuelle déclenchée")
        return self._fetch_social_posts_job()

    def trigger_analysis_now(self):
        """Force une analyse immédiate (bouton manuel)"""
        logger.info("🔘 Analyse manuelle déclenchée")
        return self._analyze_propagation_job()

    def trigger_full_update(self):
        """Force une mise à jour complète (fetch + analyse)"""
        logger.info("🔘 Mise à jour complète déclenchée")

        # 1. Récupérer les posts
        fetch_result = self._fetch_social_posts_job()

        # 2. Analyser la propagation
        analysis_result = self._analyze_propagation_job()

        return {
            'success': True,
            'fetch': fetch_result,
            'analysis': analysis_result,
            'timestamp': datetime.now().isoformat()
        }

    def get_status(self):
        """Retourne l'état du scheduler"""
        if self.scheduler is None:
            return {
                'running': False,
                'message': 'Scheduler non initialisé'
            }

        jobs = []
        for job in self.scheduler.get_jobs():
            next_run = job.next_run_time
            jobs.append({
                'id': job.id,
                'name': job.name,
                'next_run': next_run.isoformat() if next_run else None
            })

        return {
            'running': self.is_running,
            'jobs': jobs,
            'config': self.config
        }

    def update_config(self, config: dict):
        """Met à jour la configuration du scheduler"""
        self.config.update(config)

        # Redémarrer avec la nouvelle config
        if self.is_running:
            self.stop()
            self.start()

        logger.info(f"[OK] Configuration mise à jour: {self.config}")


# Singleton
_osome_scheduler = None

def get_osome_scheduler(app, db_manager, social_aggregator, propagation_detector):
    """Récupère l'instance singleton du scheduler"""
    global _osome_scheduler
    if _osome_scheduler is None:
        _osome_scheduler = OSoMEScheduler(app, db_manager, social_aggregator, propagation_detector)
    return _osome_scheduler


__all__ = ['OSoMEScheduler', 'get_osome_scheduler']
