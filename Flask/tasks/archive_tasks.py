"""
Tâches Celery — archive longue durée des séries volatiles (Redis à durée de vie courte, bases SQLite à purge glissante).
Aucun contexte d'application n'est nécessaire : lecture de Redis et de SQLite, écriture dans PostgreSQL.
"""

import logging

from Flask.celery_app import celery_app
from Flask.tasks.task_utils import _task_dedup

logger = logging.getLogger(__name__)


@celery_app.task(name='geopol.archive.archive_volatile_series', bind=True, soft_time_limit=840, time_limit=900)
@_task_dedup(lock_ttl=900)
def archive_volatile_series(self):
    """Copie vers PostgreSQL (`series_archive`) les séries qui expirent : historiques Redis (90 points, 7 jours de durée de
    vie) et tables SQLite à purge glissante (OMEGA) ou sans sauvegarde (SDR). Idempotente. Beat : toutes les 6 heures."""
    try:
        from Flask.modules.archive.runner import run_and_publish

        logger.info('[ARCHIVE] démarrage')
        report = run_and_publish()
        logger.info('[ARCHIVE] %s : %d point(s) nouveau(x), %d source(s) Redis, %d table(s) SQLite en %.1f s%s',
                    'ok' if report['ok'] else f"ERREUR {report['error']}", report['new_points'], len(report['redis']),
                    len(report['sqlite']), report['seconds'],
                    f" ; absentes : {sum(len(s['absent']) for s in report['redis'].values())} clé(s) Redis"
                    if any(s['absent'] for s in report['redis'].values()) else '')
        return {'success': report['ok'], 'error': report['error'], 'new_points': report['new_points']}
    except Exception as exc:
        logger.error('[ARCHIVE] archive_volatile_series : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}


@celery_app.task(name='geopol.archive.record_daily_prices', bind=True, soft_time_limit=1700, time_limit=1800)
@_task_dedup(lock_ttl=1800)
def record_daily_prices(self, full: bool = False):
    """Séances quotidiennes (ouverture, haut, bas, clôture, clôture ajustée, volume) de l'univers déclaré, inscrites dans
    `series_archive` (source `prices:yfinance`). Un actif sans historique est rattrapé sur toute la période que le fournisseur
    donne ; les autres reprennent une semaine avant leur dernière séance. `full=True` (Beat, dimanche) rattrape tout l'univers
    pour récupérer les clôtures ajustées révisées. Un jeton du quota `yfinance` par actif ; quota épuisé = arrêt propre."""
    try:
        from Flask.modules.archive.prices import run_and_publish

        logger.info('[PRIX] démarrage%s', ' (resynchronisation complète)' if full else '')
        report = run_and_publish(full=bool(full))
        counts = report['counts']
        logger.info('[PRIX] %s : %d actif(s) ok, %d sans donnée, %d en erreur, %d reporté(s) ; %d séance(s) nouvelle(s), %d mise(s) à jour '
                    'en %.1f s%s', 'ok' if report['ok'] else f"ERREUR {report['error']}", counts['ok'], counts['no_data'], counts['error'],
                    counts['skipped'], report['inserted'], report['updated'], report.get('seconds', 0),
                    ' (resynchronisation complète)' if full else '')
        return {'success': report['ok'], 'error': report['error'], 'inserted': report['inserted'], 'updated': report['updated']}
    except Exception as exc:
        logger.error('[PRIX] record_daily_prices : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}
