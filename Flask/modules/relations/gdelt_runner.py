"""
Flask/modules/relations/gdelt_runner.py
Orchestration de la lecture GDELT : quels jours (re)calculer, contrôle de fraîcheur, état publié dans Redis.

Politique de lecture, à chaque passage horaire :
1. le jour courant et la veille sont toujours recalculés (fichiers tardifs, fichiers en erreur au passage précédent) ;
2. puis, dans la limite de `catchup_per_run` jours, les jours de la fenêtre (90 jours) jamais calculés, ou mal couverts
   (moins de 90 % des fichiers) et relus moins de 3 fois : le rattrapage se fait donc seul, sans commande à lancer
   (15 jours par passage, un jour se lisant en 2 secondes environ → 90 jours en 6 passages, soit 6 heures) ; `backfill` l'accélère à la main.
Un jour déjà bien couvert n'est jamais relu : l'agrégat d'un jour passé ne change plus.

Fraîcheur (âge du dernier fichier publié par GDELT, lu dans `lastupdate.txt`) : « ok » jusqu'à 90 minutes, « late » jusqu'à
6 heures, « stale » au-delà. En « stale » ou en cas d'échec de `lastupdate.txt` ET de lecture des fichiers, la source est
déclarée en panne (`ok: False`) : le détecteur de bascule refuse alors de conclure sur des données en retard.
"""

import logging
import time
from datetime import date, datetime, timedelta
from typing import Callable, List, Optional

from Flask.modules.relations import gdelt_events
from Flask.modules.relations.collectors.common import new_session
from Flask.modules.relations.scope import scope_signature

logger = logging.getLogger(__name__)

KEY_STATUS = 'relations:gdelt:status'
TTL_STATUS = 3 * 86400

WINDOW_DAYS = 90
CATCHUP_PER_RUN = 15         # un jour se lit en 2 secondes environ : la fenêtre de 90 jours se constitue en 6 passages
MIN_COVERAGE = 0.90          # en dessous, un jour est relu (3 fois au plus) et ignoré par le détecteur
MAX_ATTEMPTS = 3
FRESH_MINUTES = 90
STALE_MINUTES = 6 * 60
PUBLISH_DELAY_MINUTES = 20   # sans `lastupdate.txt` : on n'attend pas de fichier plus récent que maintenant − 20 min


def freshness(latest_slot: Optional[datetime], now: datetime) -> dict:
    if latest_slot is None:
        return {'level': 'unknown', 'age_minutes': None, 'latest_slot': None}
    age = max(0.0, (now - latest_slot).total_seconds() / 60)    # GDELT date ses fichiers de la fin de leur quart d'heure : jamais d'âge négatif
    level = 'ok' if age <= FRESH_MINUTES else 'late' if age <= STALE_MINUTES else 'stale'
    return {'level': level, 'age_minutes': round(age), 'latest_slot': latest_slot.isoformat()}


def is_valid_day(row: dict, signature: Optional[str] = None) -> bool:
    """Un jour sert au détecteur s'il est bien couvert par les fichiers (90 %) ET calculé avec le périmètre et les règles
    actuels (un jour calculé avec un autre périmètre n'est pas comparable : il est relu, et ignoré en attendant)."""
    signature = signature or scope_signature()
    if row.get('scope', signature) != signature:
        return False
    return bool(row['slots_expected']) and row['slots_ok'] / row['slots_expected'] >= MIN_COVERAGE


def plan_days(coverage_rows: List[dict], today: date, window_days: int = WINDOW_DAYS,
              catchup_per_run: int = CATCHUP_PER_RUN, signature: Optional[str] = None) -> List[date]:
    """Jours à calculer à ce passage : aujourd'hui, hier, puis le rattrapage (jours récents d'abord) : jours jamais lus,
    jours calculés avec un autre périmètre, jours mal couverts relus moins de 3 fois."""
    signature = signature or scope_signature()
    known = {r['day']: r for r in coverage_rows}
    plan = [today, today - timedelta(days=1)]
    older = []
    for back in range(2, window_days + 1):
        day = today - timedelta(days=back)
        row = known.get(day.isoformat())
        if row is None or row.get('scope', signature) != signature:
            older.append(day)
        elif row['slots_expected'] and row['slots_ok'] / row['slots_expected'] < MIN_COVERAGE \
                and row['attempts'] < MAX_ATTEMPTS:
            older.append(day)
    return plan + older[:max(0, catchup_per_run)]


def _day_report(result: gdelt_events.DayResult, seconds: float) -> dict:
    return {'day': result.day.isoformat(), 'slots_ok': result.slots_ok, 'slots_expected': result.slots_expected,
            'slots_missing': result.slots_missing, 'slots_error': result.slots_error, 'pairs': len(result.pairs),
            'rows_total': result.rows_total, 'rows_kept': result.rows_kept, 'seconds': round(seconds, 1)}


def run(store, session=None, now: Optional[datetime] = None, catchup_per_run: int = CATCHUP_PER_RUN, max_seconds: float = 1200,
        workers: int = 6, sleep=time.sleep, window_days: int = WINDOW_DAYS) -> dict:
    """Un passage : fraîcheur, jours à calculer, enregistrement, état. N'élève pas d'exception pour une panne de source."""
    now = now or datetime.utcnow()
    session = session or new_session()
    started = time.monotonic()
    state = {'generated_at': now.isoformat(), 'ok': True, 'error': None, 'days': [], 'budget_exhausted': False}

    latest, lastupdate_error = None, None
    try:
        latest = gdelt_events.fetch_latest_slot(session)
    except Exception as exc:
        lastupdate_error = f'{type(exc).__name__}: {exc}'[:200]
        logger.warning('[GDELT] lastupdate.txt illisible : %s', exc)
    state['freshness'] = freshness(latest, now)
    if lastupdate_error:
        state['freshness']['error'] = lastupdate_error
    # Limite des fichiers attendus pour le jour courant
    until = latest or (now - timedelta(minutes=PUBLISH_DELAY_MINUTES))

    try:
        coverage = store.coverage(now.date() - timedelta(days=window_days + 1))
    except Exception as exc:
        state.update(ok=False, error=f'base inaccessible : {type(exc).__name__}: {exc}'[:200])
        return state

    for day in plan_days(coverage, now.date(), window_days, catchup_per_run):
        if time.monotonic() - started > max_seconds:
            state['budget_exhausted'] = True
            break
        t0 = time.monotonic()
        try:
            result = gdelt_events.compute_day(session, day, until=until, workers=workers, sleep=sleep)
            if result.slots_expected == 0:
                continue                      # début de journée : GDELT n'a pas encore publié de fichier du jour
            if result.slots_ok == 0:
                # rien lu : source injoignable ou format changé ; on n'écrase pas un jour déjà calculé par du vide
                state['days'].append({'day': day.isoformat(), 'slots_ok': 0, 'slots_expected': result.slots_expected,
                                      'slots_missing': result.slots_missing, 'slots_error': result.slots_error,
                                      'skipped': 'aucun fichier lu', 'seconds': round(time.monotonic() - t0, 1)})
                continue
            store.replace_day(result)
            state['days'].append(_day_report(result, time.monotonic() - t0))
        except Exception as exc:
            logger.warning('[GDELT] jour %s : %s', day, exc)
            state['days'].append({'day': day.isoformat(), 'error': f'{type(exc).__name__}: {exc}'[:200]})

    reads = [d for d in state['days'] if 'slots_ok' in d and d.get('slots_expected')]
    anything_read = any(d['slots_ok'] > 0 for d in reads)
    if state['freshness']['level'] == 'stale':
        state.update(ok=False, error=f"fichiers GDELT en retard de {state['freshness']['age_minutes']} minutes")
    elif not anything_read and reads:
        state.update(ok=False, error='aucun fichier GDELT lu')
    elif any('error' in d for d in state['days']) and not anything_read:
        state.update(ok=False, error='échec du calcul des jours')
    try:
        cov = store.coverage(now.date() - timedelta(days=window_days))
        state['window'] = {'days_stored': len(cov), 'days_valid': sum(1 for r in cov if is_valid_day(r)),
                           'first_day': cov[0]['day'] if cov else None, 'last_day': cov[-1]['day'] if cov else None}
    except Exception:
        state['window'] = None
    state['seconds'] = round(time.monotonic() - started, 1)
    return state


def run_and_publish(store=None, session=None, sink: Optional[Callable] = None, **kw) -> dict:
    """Passage complet puis publication de l'état dans Redis (`sink(clé, valeur, ttl)` injectable)."""
    if store is None:
        from Flask.modules.relations.daily_store import PgDailyStore
        store = PgDailyStore()
    state = run(store, session=session, **kw)
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    try:
        sink(KEY_STATUS, state, TTL_STATUS)
    except Exception as exc:
        logger.warning('[GDELT] état non publié : %s', exc)
    return state


def backfill(store=None, session=None, days: int = WINDOW_DAYS, max_seconds: float = 1500, workers: int = 6, **kw) -> dict:
    """Rattrapage accéléré : calcule tous les jours manquants de la fenêtre dans le temps imparti (le reste au passage
    suivant, ou en relançant). Même état publié que le passage horaire."""
    return run_and_publish(store=store, session=session, catchup_per_run=days, max_seconds=max_seconds,
                           workers=workers, window_days=days, **kw)
