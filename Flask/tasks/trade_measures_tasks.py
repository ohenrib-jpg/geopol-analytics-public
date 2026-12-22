"""
Veille des mesures commerciales de l'UE (Flask/modules/economic/trade_measures_watch.py) : lecture quotidienne des
actualités d'Access2Markets, publiée dans economic:trade_measures:watch ; les nouvelles annonces à lire partent sur
Telegram. Détection seulement : rien n'entre dans l'échéancier du canal d'intrants sans lecture humaine.
"""

import json
import logging

from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_conn

logger = logging.getLogger(__name__)

_HEADERS = {'User-Agent': 'GeopolAnalytics/1.0 (veille des mesures commerciales)', 'Accept-Language': 'fr'}


def _fetch(url: str) -> str:
    import requests
    r = requests.get(url, headers=_HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def _fetch_act(url: str):
    """Cellar : négociation de contenu (XHTML, anglais) ; rend (texte, url de la manifestation)."""
    import requests
    r = requests.get(url, headers={**_HEADERS, 'Accept': 'application/xhtml+xml, text/html', 'Accept-Language': 'eng'},
                     timeout=60)
    r.raise_for_status()
    return r.text, r.url


def _base_dir():
    import os
    return os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol')


MAX_ACTS_PER_RUN = 4


def read_acts(rc, items):
    """Lit par Cellar les actes cités par les annonces (au plus MAX_ACTS_PER_RUN par passage, les déjà lus sautés),
    les dépose et les indexe ; chaque annonce reçoit le résumé de ses actes."""
    from Flask.modules.economic import eu_acts as ea
    raw = rc.get(ea.REDIS_KEY)
    try:
        index = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        index = {}
    budget = MAX_ACTS_PER_RUN
    for item in items:
        lines = []
        for ref in item.get('regulations') or []:
            entry = index.get(ref)
            if (entry is None or not entry.get('success')) and budget > 0:
                budget -= 1
                entry = ea.index_entry(ea.read_and_store(ref, _fetch_act, _base_dir()))
                index[ref] = entry
            if entry is not None:
                lines.append(f'{ref} : {ea.summary_line(entry)}')
        if lines:
            item['acts'] = lines
    rc.setex(ea.REDIS_KEY, ea.REDIS_TTL, json.dumps(index, ensure_ascii=False, default=str))
    return index


def acts_to_read(payload, schedule):
    """Annonces dont les actes sont à lire, les nouvelles d'abord (leur résumé part dans l'avis), puis les candidates
    déjà vues et les règlements de l'échéancier : sans cela, les actes cités avant la première lecture de la veille, ou
    jamais cités par numéro (2025/1227), ne seraient jamais lus. Le budget de read_acts étale le rattrapage."""
    new = list(payload.get('new') or [])
    seen = {id(c) for c in new}
    backlog = [c for c in payload.get('items') or [] if c.get('candidate') and not c.get('known') and id(c) not in seen]
    refs = sorted({m['regulation'] for m in schedule or [] if m.get('regulation')})
    return new + backlog + [{'regulations': [r]} for r in refs]


def _notify(text: str):
    """(envoyé, raison) : l'avis part sur Telegram quand le bot est configuré dans ce processus."""
    try:
        from Flask.tasks.task_utils import _get_app
        _get_app()                                   # initialise les bots push du profil de ce worker
        from Flask.lib.alerts.telegram_bot import telegram_alerter
        if not telegram_alerter.is_enabled:
            return False, 'Telegram non configuré dans ce worker'
        return (True, None) if telegram_alerter.send_notice(text) else (False, 'envoi refusé (muet ou erreur)')
    except Exception as e:
        return False, f'Telegram indisponible : {e}'


@celery_app.task(name='geopol.economic.eu_act_read', soft_time_limit=120, time_limit=180)
def read_eu_act(reference: str):
    """Lecture à la demande d'un acte (« 2026/1455 ») : extraction, dépôt et index."""
    rc = redis_conn()
    if rc is None:
        return {'success': False, 'error': 'redis indisponible'}
    item = {'regulations': [reference]}
    index = read_acts(rc, [item])
    return index.get(reference)


@celery_app.task(name='geopol.economic.trade_measures_watch', soft_time_limit=120, time_limit=180)
def watch_trade_measures():
    """Deux pages d'actualités ; un échec garde la liste précédente, datée, et le dit."""
    from Flask.lib.omega_graph import scheduled_measures
    from Flask.modules.economic import trade_measures_watch as tw

    rc = redis_conn()
    if rc is None:
        logger.error('[TRADE_WATCH] Redis indisponible')
        return {'success': False, 'error': 'redis indisponible'}
    raw = rc.get(tw.REDIS_KEY)
    try:
        previous = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        previous = None
    payload = tw.build_watch(_fetch, scheduled_measures(), previous=previous)
    if payload['success']:
        try:
            read_acts(rc, acts_to_read(payload, scheduled_measures()))
        except Exception as e:                       # la veille ne dépend pas de Cellar
            logger.warning('[TRADE_WATCH] lecture des actes : %s', e)
    if payload['success'] and payload['new']:
        sent, why = _notify(tw.notice_text(payload['new']))
        payload['notified'] = {'sent': sent, 'reason': why, 'count': len(payload['new'])}
        if not sent:                                 # non signalées : elles le seront à la lecture suivante
            payload['seen'] = sorted(set(payload['seen']) - {c['url'] for c in payload['new']})
    rc.setex(tw.REDIS_KEY, tw.REDIS_TTL, json.dumps(payload, ensure_ascii=False, default=str))
    if not payload['success']:
        logger.error('[TRADE_WATCH] %s', payload['error'])
        return {'success': False, 'error': payload['error']}
    logger.info('[TRADE_WATCH] %d annonces, %d candidates, %d nouvelles', len(payload['items']),
                len(payload['candidates']), len(payload['new']))
    return {'success': True, 'items': len(payload['items']), 'candidates': len(payload['candidates']),
            'new': len(payload['new']), 'notified': payload.get('notified')}
