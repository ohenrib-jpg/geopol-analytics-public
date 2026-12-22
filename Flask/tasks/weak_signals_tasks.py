"""
Tâches Celery — signaux faibles : enregistrement des séries quotidiennes puis détection des écarts à la référence.
Aucun contexte d'application n'est nécessaire : lecture de Redis et de PostgreSQL, écriture dans les tables des signaux faibles.
"""

import logging

from Flask.celery_app import celery_app
from Flask.tasks.task_utils import _task_dedup

logger = logging.getLogger(__name__)


@celery_app.task(name='geopol.weak_signals.record_and_detect', bind=True, soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def record_and_detect(self):
    """Enregistre les observations du jour (archive longue durée, Facteur Z, secteurs Investo, nœuds OMEGA) puis lit chaque série
    contre sa référence glissante. Beat : toutes les heures (la valeur du jour est réécrite au fil de la journée)."""
    try:
        from Flask.modules.weak_signals.runner import run_and_publish

        report = run_and_publish()
        levels = report.get('levels') or {}
        logger.info('[SIGNAUX] %s : %s observation(s) écrite(s), %d série(s) lue(s), niveaux %s en %.1f s',
                    'ok' if report['ok'] else f"ERREUR {report['error']}", report['observations'], len(report.get('series', [])),
                    levels or 'aucun', report['seconds'])
        return {'success': report['ok'], 'error': report['error'], 'levels': levels}
    except Exception as exc:
        logger.error('[SIGNAUX] record_and_detect : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}
