# Flask/tasks/learning_tasks.py
"""
Tâche Celery — Apprentissage continu (corrections sentiment utilisateur).
Remplace PassiveLearningScheduler (threading incompatible avec Celery preload).

Queue : celery (pas llm — PyTorch léger, pas de LLM GGUF)
Schedule : toutes les 30 min (via Celery Beat)
Déclenchement ad-hoc : `collect_feedback()` dispatch si ≥20 feedbacks non traités
"""

import logging

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── App Flask cached par worker process (pattern identique à ia_tasks.py) ─────

_cached_app = None


def _get_app():
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ── Tâche principale ───────────────────────────────────────────────────────────

@celery_app.task(name='Flask.tasks.learning_tasks.trigger_continuous_learning',
                 bind=True, max_retries=2, default_retry_delay=60,
                 time_limit=1800, soft_time_limit=1500)
def trigger_continuous_learning(self, force: bool = False):
    """
    Vérifie le nombre de feedbacks non traités et déclenche l'apprentissage PyTorch
    si le seuil est atteint (≥20 par défaut).

    Retourne un dict de statut :
      {'status': 'trained', 'feedbacks_processed': N}
      {'status': 'skip', 'reason': '...'}
    """
    try:
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if db_manager is None:
                ctx = app.config.get('APP_CONTEXT')
                db_manager = ctx.db_manager if ctx else None

            if db_manager is None:
                logger.warning("[LEARNING:TASK] db_manager introuvable — tâche ignorée")
                return {'status': 'skip', 'reason': 'no_db_manager'}

            # Import lazy — PyTorch optionnel
            try:
                from Flask.continuous_learning import get_learning_engine, TORCH_AVAILABLE
                if not TORCH_AVAILABLE:
                    return {'status': 'skip', 'reason': 'pytorch_unavailable'}
            except ImportError as e:
                logger.warning("[LEARNING:TASK] continuous_learning non importable : %s", e)
                return {'status': 'skip', 'reason': str(e)}

            # Utiliser le SentimentAnalyzer partagé (app.config) si disponible
            sentiment_analyzer = app.config.get('sentiment_analyzer')
            if not sentiment_analyzer:
                from Flask.sentiment_analyzer import SentimentAnalyzer
                sentiment_analyzer = SentimentAnalyzer()
            engine = get_learning_engine(db_manager, sentiment_analyzer)

            if engine is None:
                return {'status': 'skip', 'reason': 'engine_unavailable'}

            unprocessed = engine._get_unprocessed_feedback_count()
            logger.info("[LEARNING:TASK] Feedbacks non traités : %d / %d requis",
                        unprocessed, engine.min_feedback_threshold)

            if force or unprocessed >= engine.min_feedback_threshold:
                logger.info("[LEARNING:TASK] Déclenchement apprentissage sur %d feedbacks", unprocessed)
                engine._trigger_learning()
                return {'status': 'trained', 'feedbacks_processed': unprocessed}

            return {
                'status': 'skip',
                'reason': f'insufficient_feedback ({unprocessed}/{engine.min_feedback_threshold})'
            }

    except Exception as exc:
        logger.error("[LEARNING:TASK] Erreur : %s", exc, exc_info=True)
        raise self.retry(exc=exc)
