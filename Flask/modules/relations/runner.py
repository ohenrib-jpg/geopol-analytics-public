"""
Flask/modules/relations/runner.py
Relevé des mesures d'État : appelle chaque collecteur, enregistre les événements nouveaux, et rend un état par source
(lu par `/relations/api/status` et par les contrôles de production). Une source en panne n'arrête pas les autres.

Fenêtre de lecture : au premier passage, un rattrapage (180 à 365 jours selon la source) ; ensuite depuis le dernier
événement connu, avec recouvrement pour les publications tardives. Les doublons sont ignorés par la clé d'unicité.
"""

import logging
import time
from datetime import datetime
from typing import Callable, Dict, Optional

from Flask.modules.relations.collectors import canada_sema, eu_sanctions_map, federal_register, ofac_actions, uk_sanctions
from Flask.modules.relations.collectors.common import new_session

logger = logging.getLogger(__name__)

KEY_STATUS = 'relations:status'
TTL_STATUS = 3 * 86400

COLLECTORS: Dict[str, Callable] = {
    federal_register.SOURCE: federal_register.collect,
    ofac_actions.SOURCE: ofac_actions.collect,
    eu_sanctions_map.SOURCE: eu_sanctions_map.collect,
    uk_sanctions.SOURCE: uk_sanctions.collect,
    canada_sema.SOURCE: canada_sema.collect,
}


def run_all(store, session=None, now: Optional[datetime] = None, only=None, sleep=time.sleep,
            collectors: Optional[Dict[str, Callable]] = None) -> dict:
    now = now or datetime.utcnow()
    session = session or new_session()
    sources = {}
    for name, collect in (collectors or COLLECTORS).items():
        if only and name not in only:
            continue
        started = time.monotonic()
        try:
            result = collect(session, store.latest_date(name), today=now.date(), sleep=sleep)
            new = store.insert_many(result.events)
            sources[name] = {'ok': True, 'error': None, 'parsed': len(result.events), 'new': new,
                             'scanned': result.scanned, 'skipped': result.skipped,
                             'since': result.since.isoformat() if result.since else None,
                             # rien lu du tout : la source répond mais son format a probablement changé
                             'suspect': result.scanned == 0}
            if result.scanned == 0:
                logger.warning('[RELATIONS] %s : aucun élément lu depuis %s', name, result.since)
        except Exception as exc:
            logger.warning('[RELATIONS] %s indisponible : %s', name, exc)
            sources[name] = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'[:200], 'parsed': 0, 'new': 0,
                             'scanned': 0, 'skipped': 0, 'since': None, 'suspect': False}
        sources[name]['seconds'] = round(time.monotonic() - started, 1)
    return {'generated_at': now.isoformat(), 'new_total': sum(s['new'] for s in sources.values()), 'sources': sources}


def run_and_publish(store=None, session=None, sink: Optional[Callable] = None, **kw) -> dict:
    """Relevé complet puis publication de l'état dans Redis (`sink(clé, valeur, ttl)` injectable)."""
    if store is None:
        from Flask.modules.relations.store import PgStore
        store = PgStore()
    summary = run_all(store, session=session, **kw)
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    try:
        sink(KEY_STATUS, summary, TTL_STATUS)
    except Exception as exc:
        logger.warning('[RELATIONS] état non publié : %s', exc)
    return summary
