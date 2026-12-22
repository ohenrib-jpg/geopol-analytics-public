"""
Intrants agricoles (engrais, gaz, carburants) : collecte quotidienne des sources mensuelles et annuelles
(Flask/modules/economic/agri_inputs.py), publiée dans economic:agri_inputs:signals pour le canal d'intrants d'OMEGA.
"""

import json
import logging

from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_conn

logger = logging.getLogger(__name__)


@celery_app.task(name='geopol.economic.agri_inputs', soft_time_limit=540, time_limit=600)
def collect_agri_inputs():
    """Pink Sheet de la Banque mondiale, IPAMPA de l'INSEE, prix agridata de l'UE, dépendance et intensité en engrais
    (Banque mondiale). Une source en échec garde sa lecture précédente, marquée reportée ; si toutes échouent, rien
    n'est écrit et la tâche le dit."""
    import requests
    from Flask.modules.economic import agri_inputs as ai

    rc = redis_conn()
    if rc is None:
        logger.error('[AGRI_INPUTS] Redis indisponible')
        return {'success': False, 'error': 'redis indisponible'}
    raw = rc.get(ai.REDIS_KEY)
    try:
        previous = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        previous = None
    session = requests.Session()
    session.headers['User-Agent'] = 'GEOPOL-Analytics/1.0'
    payload = ai.build_inputs(session, previous=previous)
    status = {k: v['status'] for k, v in payload['sources'].items()}
    if all(v != 'ok' for v in status.values()):
        logger.error('[AGRI_INPUTS] toutes les sources ont échoué : %s', payload['sources'])
        return {'success': False, 'error': 'toutes les sources ont échoué', 'sources': status}
    rc.setex(ai.REDIS_KEY, ai.REDIS_TTL, json.dumps(payload, ensure_ascii=False, default=str))   # écrit la clé
    logger.info('[AGRI_INPUTS] %s, %d pays', status, len(payload['countries']))
    return {'success': True, 'sources': status, 'countries': len(payload['countries'])}
