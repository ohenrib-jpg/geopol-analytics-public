"""
Commerce bilatéral des paires de la théorie des jeux (Flask/modules/game_theory/bilateral_trade.py) : collecte
hebdomadaire des importations annuelles déclarées à COMTRADE, publiée dans comtrade:bilateral:{A}:{B} pour le couplage
économique des scénarios.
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
        logger.warning('[BILATERAL] base économique indisponible (cache Redis seul) : %s', e)
        return None


@celery_app.task(name='geopol.game_theory.bilateral_trade', soft_time_limit=540, time_limit=600)
def collect_bilateral_trade():
    """Deux appels COMTRADE par paire (totaux sur dix ans, puis chapitres des secteurs sur deux ans), sous le
    gouverneur de quotas et en cache 7 jours. Une paire en échec n'écrit rien : sa mesure précédente vit jusqu'à
    l'expiration de sa clé (8 jours), puis le couplage redevient absent. Une paire mesurée sans couplage (un pays qui
    ne déclare pas) est écrite avec sa raison."""
    from Flask.modules.economic.connectors.comtrade import ComtradeConnector
    from Flask.modules.game_theory import bilateral_trade as bt

    rc = redis_conn()
    if rc is None:
        logger.error('[BILATERAL] Redis indisponible')
        return {'success': False, 'error': 'redis indisponible'}
    connector = ComtradeConnector(redis_client=rc, db_manager=_economic_db())
    last_year = bt.last_complete_year()
    status = {}
    for a, b in bt.PAIRS:
        key = f'{a}:{b}'
        payload = bt.build_pair(connector, a, b, last_year)
        if not payload.get('success'):
            status[key] = f"échec : {payload.get('reason')}"
            logger.warning('[BILATERAL] %s : %s', key, payload.get('reason'))
            continue
        rc.setex(bt.REDIS_KEY.format(a=a, b=b), bt.REDIS_TTL,
                 json.dumps(payload, ensure_ascii=False, default=str))   # écrit la clé
        status[key] = ('couplage ' + str(payload['coupling_index'])) if payload['coupling_index'] is not None \
            else f"couplage absent : {payload.get('reason')}"
    logger.info('[BILATERAL] %s', status)
    if all(v.startswith('échec') for v in status.values()):
        return {'success': False, 'error': 'toutes les paires ont échoué', 'pairs': status}
    return {'success': True, 'pairs': status}
