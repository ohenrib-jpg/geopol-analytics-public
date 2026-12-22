# gunicorn.conf.py — Configuration GEOPOL Analytics
import os

# Workers et threads
workers = 2
threads = 4
bind = "127.0.0.1:5000"
timeout = 180
graceful_timeout = 180
max_requests = 1000
max_requests_jitter = 100
preload_app = True

# Logging
accesslog = '-'
errorlog = '-'
loglevel = 'info'


def when_ready(server):
    """
    Appelé après preload_app (app chargée), avant le fork des workers.
    Pré-charge ACLED HDX + GDELT dans le master → workers héritent du cache.
    Aucun worker ne tourne pendant ce temps → pas de 429 GDELT inter-modules.
    """
    import logging
    logger = logging.getLogger('gunicorn.error')

    # 1) ACLED HDX
    try:
        from Flask.modules.geopolitical.signals_routes import _prewarm_acled_hdx
        logger.info('[GUNICORN] Pre-warm ACLED HDX (before fork)...')
        _prewarm_acled_hdx()
        logger.info('[GUNICORN] ACLED HDX pré-chargé — workers vont hériter du cache')
    except Exception as e:
        logger.warning(f'[GUNICORN] ACLED pre-warm: {e}')

    # 2) Flux Stratégiques — déclencher pré-calcul risk via Celery (async, non-bloquant)
    try:
        from Flask.celery_app import celery_app
        celery_app.send_task('Flask.tasks.scheduled_tasks.precompute_flux_risk')
        logger.info('[GUNICORN] precompute_flux_risk envoyé à Celery (pré-chauffe Redis)')
    except Exception as e:
        logger.warning(f'[GUNICORN] precompute_flux_risk send: {e}')

    # 3) GDELT — appel unique avant fork, workers héritent du cache in-memory 30 min
    try:
        flask_app = server.app.callable
        with flask_app.app_context():
            connector = flask_app.config.get('gdelt_structured_connector')
            if connector:
                logger.info('[GUNICORN] Pre-warm GDELT conflicts (before fork)...')
                result = connector.get_conflict_events(days=7, limit=200)
                n = result.get('events_count', 0)
                if n > 0:
                    logger.info(f'[GUNICORN] GDELT pré-chargé: {n} events — workers vont hériter du cache')
                else:
                    logger.warning('[GUNICORN] GDELT pré-chargé: 0 events (429 ou timeout API)')
            else:
                logger.warning('[GUNICORN] gdelt_structured_connector absent de app.config')
    except Exception as e:
        logger.warning(f'[GUNICORN] GDELT pre-warm: {e}')


def post_fork(server, worker):
    """
    Avec --preload, create_app() tourne dans le master AVANT le fork.
    Mode Celery (USE_CELERY=1) : Beat gère tout le scheduling — rien à faire ici.
    """
    import logging
    logger = logging.getLogger('gunicorn.worker')
    logger.info(f'[WORKER {worker.pid}] Démarré — scheduling délégué à Celery Beat')
