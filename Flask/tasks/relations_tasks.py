"""
Tâches Celery — Relations entre États (mesures d'État : commerce, sanctions, restrictions d'entrée).
Aucun contexte d'application n'est nécessaire : HTTP vers les sources ouvertes, écriture dans PostgreSQL, état dans Redis.
"""

import logging

from Flask.celery_app import celery_app
from Flask.tasks.task_utils import _task_dedup

logger = logging.getLogger(__name__)


@celery_app.task(name='geopol.relations.collect_state_measures', bind=True, soft_time_limit=900, time_limit=1000)
@_task_dedup(lock_ttl=1000)
def collect_state_measures(self, only=None):
    """Relève les mesures d'État (Federal Register, OFAC, carte des sanctions UE, listes UK et Canada).
    Beat : 2 fois par jour. Appel manuel d'une source : collect_state_measures.delay(only=['uk_sanctions'])."""
    try:
        from Flask.modules.relations.runner import run_and_publish

        summary = run_and_publish(only=only)
        for name, s in summary['sources'].items():
            logger.info('[RELATIONS] %s : %s, %d lus, %d nouveaux%s', name, 'ok' if s['ok'] else f"ERREUR {s['error']}",
                        s['scanned'], s['new'], ' (SUSPECT : rien lu)' if s.get('suspect') else '')
        return {'success': True, 'new_total': summary['new_total'],
                'sources': {k: {'ok': v['ok'], 'new': v['new'], 'scanned': v['scanned']}
                            for k, v in summary['sources'].items()}}
    except Exception as exc:
        logger.error('[RELATIONS] collect_state_measures : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}


@celery_app.task(name='geopol.relations.collect_gdelt', bind=True, soft_time_limit=1500, time_limit=1600)
@_task_dedup(lock_ttl=1600)
def collect_gdelt(self, catchup_per_run=15):
    """Relations bilatérales : lit les fichiers d'événements ouverts de GDELT (15 minutes), recalcule le jour courant et
    la veille, rattrape jusqu'à 15 jours manquants de la fenêtre de 90 jours, puis passe le détecteur de bascule et publie
    la synthèse par pays (Redis, lue par le Trade-Bot). Beat : toutes les heures à :25."""
    try:
        from Flask.modules.relations.gdelt_runner import run_and_publish

        state = run_and_publish(catchup_per_run=int(catchup_per_run), max_seconds=1200)
        fresh = state.get('freshness') or {}
        logger.info('[GDELT] %s, fraîcheur %s (%s min), %d jour(s) calculé(s), fenêtre %s',
                    'ok' if state['ok'] else f"PANNE {state['error']}", fresh.get('level'), fresh.get('age_minutes'),
                    len(state['days']), state.get('window'))
    except Exception as exc:
        logger.error('[GDELT] collect_gdelt : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}

    shifts = None
    try:     # le détecteur ne doit jamais masquer le compte rendu de la lecture
        from Flask.modules.relations.shift_runner import run_and_publish as detect_and_publish

        report = detect_and_publish(gdelt=state)
        shifts = {'as_of': report['as_of'], 'shifts': report['shifts'], 'corroborated': report['corroborated'],
                  'new_events': report['new_events'], 'skipped': report['skipped'], 'ok': report['ok']}
        logger.info('[RELATIONS] bascules : au %s, %d écart(s) GDELT, %d corroboré(s), %d événement(s) nouveau(x)%s',
                    report['as_of'], report['shifts'], report['corroborated'], report['new_events'],
                    f" — {report['skipped']}" if report['skipped'] else '')
        if not report['ok']:
            logger.warning('[RELATIONS] bascules en erreur : %s', report['error'])
    except Exception as exc:
        logger.error('[RELATIONS] détecteur de bascule : %s', exc, exc_info=True)
        shifts = {'ok': False, 'error': str(exc)}
    return {'success': state['ok'], 'error': state['error'], 'freshness': fresh.get('level'),
            'days': [d['day'] for d in state['days']], 'window': state.get('window'), 'shifts': shifts}


@celery_app.task(name='geopol.relations.gdelt_backfill', bind=True, soft_time_limit=1700, time_limit=1800)
@_task_dedup(lock_ttl=1800)
def gdelt_backfill(self, days=90, chain=0):
    """Rattrapage accéléré de GDELT (jours manquants de la fenêtre, 25 minutes au plus par exécution). Se relance
    seul (8 fois au plus) tant qu'il reste des jours : `gdelt_backfill.apply_async(kwargs={'days': 90}, queue='data')`."""
    try:
        from Flask.modules.relations.gdelt_runner import backfill

        state = backfill(days=int(days), max_seconds=1400)
        logger.info('[GDELT] rattrapage : %d jour(s) traité(s), fenêtre %s%s', len(state['days']), state.get('window'),
                    ', temps épuisé' if state.get('budget_exhausted') else '')
        if state.get('budget_exhausted') and int(chain) < 8:
            gdelt_backfill.apply_async(kwargs={'days': int(days), 'chain': int(chain) + 1}, countdown=15, queue='data')
        return {'success': state['ok'], 'error': state['error'], 'days': len(state['days']),
                'window': state.get('window'), 'requeued': bool(state.get('budget_exhausted')) and int(chain) < 8}
    except Exception as exc:
        logger.error('[GDELT] gdelt_backfill : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}


@celery_app.task(name='geopol.relations.collect_un_security_council', bind=True, soft_time_limit=1500, time_limit=1600)
@_task_dedup(lock_ttl=1600)
def collect_un_security_council(self, chain=0):
    """Conseil de sécurité de l'ONU : lit les résolutions (`S/RES/<n>(<année>)`) puis les comptes rendus de séance
    (`S/PV.<n>`, votes par État) à partir de l'endroit où le relevé précédent s'est arrêté ; événements `un_sc_resolutions`
    et `un_sc_votes`. Se relance seul (12 fois au plus) tant que le temps imparti est épuisé (premier relevé : environ
    460 documents). Beat : 2 fois par jour."""
    try:
        from Flask.modules.relations.un_runner import run_and_publish

        report = run_and_publish(max_seconds=1200)
        res, mt = report['resolutions'], report['meetings']
        logger.info('[UN] %s : %d résolution(s) lue(s), %d séance(s) lue(s), %d vote(s), %d événement(s) nouveau(x), '
                    '%d vote(s) incohérent(s) écarté(s), %d trou(s)%s',
                    'ok' if report['ok'] else f"PANNE {report['error']}", res['read'], mt['read'], mt['votes'],
                    report['new_total'], mt['inconsistent_votes'], report['state']['meeting_gaps'],
                    ', temps épuisé' if report['budget_exhausted'] else '')
        requeue = bool(report['budget_exhausted'] and report['ok'] and int(chain) < 12)
        if requeue:
            collect_un_security_council.apply_async(kwargs={'chain': int(chain) + 1}, countdown=20, queue='data')
        return {'success': report['ok'], 'error': report['error'], 'new_events': report['new_total'],
                'resolutions': res['read'], 'meetings': mt['read'], 'state': report['state'], 'requeued': requeue}
    except Exception as exc:
        logger.error('[UN] collect_un_security_council : %s', exc, exc_info=True)
        return {'success': False, 'error': str(exc)}
