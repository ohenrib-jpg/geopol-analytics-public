"""
Flask/modules/relations/un_runner.py
Relevé du Conseil de sécurité de l'ONU : résolutions (cote `S/RES/<numéro>(<année>)`) puis comptes rendus de séance
(`S/PV.<numéro>`), lus à la suite à partir de l'endroit où le relevé précédent s'est arrêté.

État (Redis, `relations:un:state`) :
- résolutions : prochain numéro à lire et son année (les numéros se suivent ; la première lecture part de la première
  résolution de 2025) ;
- séances : prochain numéro à balayer, plus haut numéro lu, et les numéros « manquants » sous ce plus haut : un compte
  rendu paraît 2 à 3 semaines après la séance et pas toujours dans l'ordre (10224 était publié quand 10221 à 10223 ne
  l'étaient pas) ; un numéro manquant est réessayé à chaque passage pendant 60 jours, puis abandonné. Au-delà du plus haut
  numéro lu, le balayage s'arrête après 6 numéros absents de suite et recommencera là au passage suivant ;
- cibles des résolutions déjà lues : un vote d'adoption prend les cibles de SA résolution (texte de la décision) plutôt que
  celles qu'on déduirait de la séance ; si la résolution n'est pas encore lue, la séance est réessayée plus tard.

Garanties :
- un événement n'est écrit qu'avec des positions COHÉRENTES : les listes de vote doivent redonner exactement les comptes
  annoncés par le président et ne contenir aucun nom inconnu ; sinon le vote est écarté et compté (`inconsistent_votes`) ;
- une panne de transport arrête la lecture sans faire avancer l'état ; une cote non publiée n'est pas une panne ;
- l'état perdu n'est pas un drame : tout est rejoué et la clé d'unicité des événements empêche les doublons.
"""

import logging
import time
from datetime import date, datetime
from typing import Callable, Dict, List, Optional

from Flask.modules.relations import un_docs, un_events, un_parse
from Flask.modules.relations.collectors.common import new_session

logger = logging.getLogger(__name__)

KEY_STATUS = 'relations:un:status'
KEY_STATE = 'relations:un:state'
TTL = 400 * 86400

FIRST_RESOLUTION = (2768, 2025)        # première résolution de 2025
FIRST_MEETING = 9826                   # quelques séances avant le 1er janvier 2025 ; la date filtre le reste
BACKFILL_FROM = date(2025, 1, 1)
LOOKAHEAD_MISSING = 6
MISSING_RETRY_DAYS = 60
POLITE_SECONDS = 0.25
CHECKPOINT_EVERY = 20          # tous les 20 documents : état enregistré et ligne de progression dans le journal


def new_state() -> dict:
    return {'res': {'next': FIRST_RESOLUTION[0], 'year': FIRST_RESOLUTION[1]}, 'res_targets': {},
            'pv': {'next': FIRST_MEETING, 'max_seen': 0, 'missing': {}}}


def _valid_state(state) -> bool:
    try:
        return (isinstance(state['res']['next'], int) and isinstance(state['res']['year'], int)
                and isinstance(state['res_targets'], dict) and isinstance(state['pv']['next'], int)
                and isinstance(state['pv']['max_seen'], int) and isinstance(state['pv']['missing'], dict))
    except (KeyError, TypeError):
        return False


def make_fetch(session=None, sleep=time.sleep) -> Callable[[str], Optional[str]]:
    session = session or new_session()

    def fetch(symbol: str) -> Optional[str]:
        sleep(POLITE_SECONDS)
        return un_docs.fetch_text(session, symbol, sleep=sleep)
    return fetch


def run(store, state: Optional[dict] = None, fetch: Optional[Callable] = None, now: Optional[datetime] = None,
        max_seconds: float = 900, save: Optional[Callable[[dict], None]] = None) -> dict:
    """Un passage. Rend le compte rendu ; `state` est modifié sur place (et passé à `save` après chaque phase)."""
    now = now or datetime.utcnow()
    state = state if state is not None and _valid_state(state) else new_state()
    fetch = fetch or make_fetch()
    started = time.monotonic()
    save = save or (lambda s: None)

    def time_left() -> bool:
        return time.monotonic() - started < max_seconds

    handled = {'n': 0}

    def tick() -> None:
        """Un document traité de plus : tous les CHECKPOINT_EVERY, l'état est enregistré (un relevé interrompu reprend là) et
        le journal dit où l'on en est (le premier relevé dure une vingtaine de minutes)."""
        handled['n'] += 1
        if handled['n'] % CHECKPOINT_EVERY == 0:
            save(state)
            logger.info('[UN] en cours : %d document(s) traités, prochaine résolution %s, prochaine séance %s, %d événement(s) '
                        'nouveau(x)', handled['n'], state['res']['next'], state['pv']['next'],
                        report['resolutions']['new_events'] + report['meetings']['new_events'])

    report = {'generated_at': now.isoformat(), 'ok': True, 'error': None, 'budget_exhausted': False,
              'resolutions': {'read': 0, 'unparsed': [], 'new_events': 0}, 'meetings': {
                  'read': 0, 'unparsed': [], 'votes': 0, 'other_votes': 0, 'inconsistent_votes': 0, 'deferred': 0,
                  'dropped_gaps': 0, 'new_events': 0}}
    try:
        _read_resolutions(store, state, fetch, now, time_left, report, tick)
        save(state)
        _read_meetings(store, state, fetch, now, time_left, report, tick)
        save(state)
    except un_docs.UNFetchError as exc:
        report['ok'], report['error'] = False, str(exc)
        logger.warning('[UN] source indisponible : %s', exc)
        save(state)
    except Exception as exc:                                                # jamais d'exception vers la tâche
        report['ok'], report['error'] = False, f'{type(exc).__name__}: {exc}'[:200]
        logger.error('[UN] erreur : %s', exc, exc_info=True)
        save(state)
    report['budget_exhausted'] = not time_left()
    report['new_total'] = report['resolutions']['new_events'] + report['meetings']['new_events']
    report['state'] = {'resolution_next': state['res']['next'], 'meeting_next': state['pv']['next'],
                      'meeting_max_seen': state['pv']['max_seen'], 'meeting_gaps': len(state['pv']['missing'])}
    report['seconds'] = round(time.monotonic() - started, 1)
    return report


def _read_resolutions(store, state, fetch, now, time_left, report, tick=lambda: None) -> None:
    res, out = state['res'], report['resolutions']
    while time_left():
        number, year = res['next'], res['year']
        text, used = None, year
        for candidate in ([year, year + 1] if year + 1 <= now.year else [year]):
            text = fetch(un_docs.resolution_symbol(number, candidate))
            if text is not None:
                used = candidate
                break
        if text is None:
            return                                                         # le dernier numéro publié est atteint
        parsed = un_parse.parse_resolution(text)
        res['next'], res['year'] = number + 1, used
        tick()
        if parsed is None or parsed['number'] != number:
            out['unparsed'].append(number)
            logger.warning('[UN] résolution %s(%s) illisible', number, used)
            continue
        out['read'] += 1
        state['res_targets'][str(number)] = parsed['targets']
        events = un_events.resolution_events(parsed)
        out['new_events'] += store.insert_many(events)


def _handle_meeting(store, state, fetch, number: int, report) -> str:
    """'done' | 'missing' (pas publié) | 'deferred' (publié, mais la résolution adoptée n'est pas encore lue)."""
    out = report['meetings']
    text = fetch(un_docs.meeting_symbol(number))
    if text is None:
        return 'missing'
    meeting = un_parse.parse_meeting(text)
    if meeting is None:
        out['unparsed'].append(number)
        return 'done'
    if meeting['date'] < BACKFILL_FROM:
        return 'done'
    out['read'] += 1
    events: List = []
    index = 0
    for vote in meeting['votes']:
        if not un_events.is_resolution_vote(vote):
            out['other_votes'] += 1
            continue
        index += 1
        if not vote['consistent']:
            out['inconsistent_votes'] += 1
            logger.warning('[UN] séance %s : vote %s écarté (listes et comptes annoncés incohérents ; noms inconnus : %s)',
                           number, index, vote['unmapped'])
            continue
        if vote['result'] == 'adopted':
            key = str(vote['resolution'][0]) if vote.get('resolution') else None
            if key is None or key not in state['res_targets']:
                out['deferred'] += 1
                return 'deferred'
            targets = state['res_targets'][key]
        else:
            targets = meeting['targets']
        out['votes'] += 1
        events += un_events.vote_events(meeting, vote, index, targets)
    out['new_events'] += store.insert_many(events)
    return 'done'


def _read_meetings(store, state, fetch, now, time_left, report, tick=lambda: None) -> None:
    pv, out = state['pv'], report['meetings']
    missing: Dict[str, str] = pv['missing']
    today = now.date().isoformat()
    # 1. numéros manquants sous le plus haut numéro lu : réessayés, puis abandonnés après 60 jours
    for key in sorted(missing, key=int):
        if not time_left():
            return
        status = _handle_meeting(store, state, fetch, int(key), report)
        tick()
        if status == 'done':
            del missing[key]
        elif (now.date() - date.fromisoformat(missing[key])).days > MISSING_RETRY_DAYS:
            del missing[key]
            out['dropped_gaps'] += 1
    # 2. balayage vers l'avant, jusqu'à 6 numéros absents de suite au-delà du plus haut lu
    number, absent, trailing = pv['next'], 0, []
    while time_left() and absent < LOOKAHEAD_MISSING:
        status = _handle_meeting(store, state, fetch, number, report)
        if status == 'missing':
            absent += 1
            trailing.append(number)
        else:                                                              # publié (traité, ou reporté faute de résolution)
            # un numéro publié après des numéros absents en fait des trous (réessayés 60 jours) ; enregistrés tout de suite,
            # pour qu'un état sauvegardé en cours de route ne les oublie pas
            for n in trailing:
                missing.setdefault(str(n), today)
            trailing, absent = [], 0
            pv['max_seen'] = max(pv['max_seen'], number)
            pv['next'] = pv['max_seen'] + 1
            if status == 'deferred':
                missing.setdefault(str(number), today)
        tick()
        number += 1
    # Les numéros absents en fin de balayage (au-dessus du plus haut lu) ne sont pas des trous : séance pas encore publiée,
    # rebalayée au passage suivant sans vieillir.
    pv['next'] = pv['max_seen'] + 1 if pv['max_seen'] else pv['next']


def load_state(get: Optional[Callable] = None) -> dict:
    if get is None:
        from Flask.utils.redis_cache import redis_get as get
    try:
        state = get(KEY_STATE)
    except Exception as exc:
        logger.warning('[UN] état illisible : %s', exc)
        state = None
    return state if _valid_state(state) else new_state()


def run_and_publish(store=None, session=None, sink: Optional[Callable] = None, get: Optional[Callable] = None,
                    now: Optional[datetime] = None, max_seconds: float = 900, fetch: Optional[Callable] = None) -> dict:
    """Passage complet : état lu dans Redis, relevé, état et compte rendu publiés (`sink(clé, valeur, ttl)` injectable)."""
    if store is None:
        from Flask.modules.relations.store import PgStore
        store = PgStore()
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink

    def save(s):
        try:
            sink(KEY_STATE, s, TTL)
        except Exception as exc:
            logger.warning('[UN] état non enregistré : %s', exc)

    state = load_state(get)
    report = run(store, state=state, fetch=fetch or make_fetch(session), now=now, max_seconds=max_seconds, save=save)
    try:
        sink(KEY_STATUS, report, 3 * 86400)
    except Exception as exc:
        logger.warning('[UN] état non publié : %s', exc)
    return report
