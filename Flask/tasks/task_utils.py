"""
Utilitaires partagés entre modules de tâches Celery.
Extrait de scheduled_tasks.py pour éviter les imports circulaires.
"""

import logging
from functools import wraps

logger = logging.getLogger(__name__)

from Flask.utils.redis_cache import redis_set, redis_get, redis_conn


# ============================================================================
# HELPER — verrou dedup Redis (évite accumulation en queue)
# ============================================================================

def _task_dedup(lock_ttl=300):
    """Décorateur : skip la tâche si une instance identique est déjà en cours.

    Pose un verrou Redis ``celery:lock:<task_name>`` au début, le libère à la fin.
    Si le verrou existe déjà → la tâche retourne immédiatement sans exécuter.
    TTL par défaut 5 min (sécurité si le worker crash sans libérer).
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        logger.debug("[DEDUP] Skip %s — déjà en cours", fn.__name__)
                        return {'success': True, 'skipped': True, 'reason': 'dedup'}
                else:
                    acquired = True  # fallback : exécuter quand même si Redis down
            except Exception:
                _redis = None
                acquired = True

            try:
                return fn(*args, **kwargs)
            finally:
                if _redis and acquired:
                    try:
                        _redis.delete(lock_key)
                    except Exception:
                        pass
        return wrapper
    return decorator


# ============================================================================
# HELPER — contexte Flask pour les tâches qui en ont besoin
# ============================================================================

_cached_app = None


def _get_app():
    """Crée/récupère l'app Flask — cached par worker process.

    Lit CELERY_WORKER_TYPE pour ne charger que les modules nécessaires.
    Profils : slow, data, llm, stream, worker (voir app_factory.py WORKER_PROFILES).
    """
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    # Vérifier si une app existe déjà dans le contexte
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    # Premier appel dans ce worker — créer avec profil adapté
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app
