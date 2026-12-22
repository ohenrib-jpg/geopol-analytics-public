"""
Flux d'engrais par bloc (Flask/modules/economic/agri_flows.py) : collecte hebdomadaire des déclarations COMTRADE,
publiée dans economic:agri_inputs:bloc_flows pour le canal d'intrants d'OMEGA.
"""

import json
import logging

from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_conn

logger = logging.getLogger(__name__)


def _economic_db():
    """Base économique (cache durable des séries COMTRADE), ou None hors de l'application."""
    try:
        from Flask.tasks.task_utils import _get_app
        return _get_app().config.get('economic_db_manager')
    except Exception as e:
        logger.warning('[AGRI_FLOWS] base économique indisponible (cache Redis seul) : %s', e)
        return None


@celery_app.task(name='geopol.economic.agri_flows', soft_time_limit=540, time_limit=600)
def collect_agri_flows():
    """Environ huit appels COMTRADE (lots de 20 pays, chaque pays lu une fois), sous le gouverneur de quotas et en
    cache 7 jours. Un bloc en échec garde sa lecture précédente, marquée reportée ; si tous échouent, rien n'est écrit
    et la tâche le dit."""
    from Flask.modules.economic import agri_flows as af
    from Flask.modules.economic.connectors.comtrade import ComtradeConnector

    rc = redis_conn()
    if rc is None:
        logger.error('[AGRI_FLOWS] Redis indisponible')
        return {'success': False, 'error': 'redis indisponible'}
    raw = rc.get(af.REDIS_KEY)
    try:
        previous = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        previous = None
    connector = ComtradeConnector(redis_client=rc, db_manager=_economic_db())
    payload = af.build_flows(connector, previous=previous)
    status = {k: v['status'] for k, v in payload['blocs'].items()}
    if all(v == 'echec' for v in status.values()):
        errors = {k: v.get('error') for k, v in payload['blocs'].items()}
        logger.error('[AGRI_FLOWS] tous les blocs ont échoué : %s', errors)
        return {'success': False, 'error': 'tous les blocs ont échoué', 'blocs': errors}
    rc.setex(af.REDIS_KEY, af.REDIS_TTL, json.dumps(payload, ensure_ascii=False, default=str))   # écrit la clé
    logger.info('[AGRI_FLOWS] %s', status)
    return {'success': True, 'blocs': status}
