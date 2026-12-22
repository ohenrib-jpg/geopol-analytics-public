"""
Flask/modules/weak_signals/runner.py
Un passage : les enregistreurs lisent leurs sources et inscrivent les observations du jour, puis la détection lit chaque série
enregistrée et note les écarts notables. Compte rendu publié dans Redis (`weak_signals:status`, `weak_signals:signals`).

Garanties :
- un enregistreur en panne n'arrête ni les autres ni la détection : son erreur est comptée et affichée ;
- une série sans assez d'historique est « en constitution » (n / minimum) : jamais un écart ;
- une série dont le dernier jour a plus de 3 jours est « périmée » : aucun écart n'est calculé sur du vieux ;
- rien n'est écrit hors des tables des signaux faibles ; les sources ne sont jamais modifiées.
"""

import logging
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

from Flask.modules.weak_signals import detect, recorders, registry
from Flask.modules.weak_signals.store import Event

logger = logging.getLogger(__name__)

KEY_STATUS = 'weak_signals:status'
KEY_SIGNALS = 'weak_signals:signals'
TTL = 3 * 86400
STALE_DAYS = 3
SERIES_LOOKBACK_DAYS = 150
MAX_PUBLISHED_EVENTS = 300


def rise_acquired(reading, cls) -> bool:
    """La borne basse d'un compte atteint déjà un niveau en hausse : la journée complète ne pourra que le confirmer."""
    return reading.status == detect.OK and (reading.z or 0) > 0 and cls.level != 'none' and cls.direction == 'up'


def detect_all(store, today: date, metrics=registry.METRICS):
    """Lit chaque série enregistrée. Rend (résumé par mesure, événements, lectures par série)."""
    summary: Dict[str, dict] = {}
    events: List[Event] = []
    series_status: List[dict] = []
    for metric in metrics:
        if not metric.detect:
            continue
        info = summary[metric.id] = {'subjects': 0, 'ok': 0, 'building': 0, 'stale': 0, 'no_dispersion': 0, 'low_level': 0,
                                    'no_value': 0, 'levels': Counter(), 'max_days': 0}
        for subj in store.subjects(metric.id, since=today - timedelta(days=SERIES_LOOKBACK_DAYS)):
            series = store.series(metric.id, subj, since=today - timedelta(days=metric.window_days + SERIES_LOOKBACK_DAYS // 5))
            if not series:
                continue
            info['subjects'] += 1
            last = max(series)
            reading = cls = None
            before_today = False
            if metric.lower_bound_today and last >= today:
                # Compte du jour en cours = borne basse (addendum 130) : il ne compte que s'il atteint déjà un niveau en
                # hausse ; sinon la lecture porte sur le dernier jour terminé.
                reading, cls = detect.detect(series, last, **metric.detect_kwargs())
                done = [d for d in series if d < today]
                if not rise_acquired(reading, cls) and done:
                    last, reading, cls, before_today = max(done), None, None, True
            info['max_days'] = max(info['max_days'], len(series))
            row = {'metric': metric.id, 'subject': subj, 'days': len(series), 'last_day': last.isoformat()}
            if before_today:
                row['today_lower_bound'] = True                # jour en cours lu, sans hausse acquise : pas d'événement
            if (today - last).days > STALE_DAYS:
                info['stale'] += 1
                series_status.append(dict(row, status='stale', level='none', direction=None))
                continue
            if reading is None:
                reading, cls = detect.detect(series, last, **metric.detect_kwargs())
            info[reading.status if reading.status in info else 'no_value'] += 1
            row.update(status=reading.status, level=cls.level if reading.status == detect.OK else 'none', n=reading.n,
                       direction=cls.direction if reading.status == detect.OK else None,
                       needed=reading.needed, z=reading.z, percentile=reading.percentile,
                       raw=reading.raw)            # valeur du dernier jour, dans l'unité de la mesure (addendum 128)
            series_status.append(row)
            if reading.status == detect.OK and cls.level != 'none':
                info['levels'][cls.level] += 1
                events.append(Event(metric.id, subj, last, cls.level, cls.direction, reading.z, reading.percentile, reading.value,
                                    reading.raw, reading.ref.as_dict(), cls.persistence[0], cls.persistence[1],
                                    {'partial': last >= today, 'derived': metric.derived, 'family': metric.family}))
        info['levels'] = dict(info['levels'])
    return summary, events, series_status


def event_to_dict(e: Event) -> dict:
    d = e._asdict()
    d['day'] = e.day.isoformat()
    return d


def run(store, ctx: recorders.Context, metrics=registry.METRICS) -> dict:
    started = time.monotonic()
    report = {'generated_at': ctx.now.astimezone(timezone.utc).isoformat(), 'ok': True, 'error': None, 'recorders': {},
              'observations': {}, 'detect': {}, 'levels': {}, 'errors': []}
    observations = []
    jobs = (('archive', lambda: recorders.collect_archive(ctx)),
            ('facteur_z', lambda: recorders.collect_facteur_z(ctx)),
            ('investo_sectors', lambda: recorders.collect_investo_sectors(ctx)),
            ('omega_births', lambda: recorders.collect_omega_births(ctx, store)),
            ('measures_rhythm', lambda: recorders.collect_measure_rhythm(ctx)),
            ('media_themes', lambda: recorders.collect_media_themes(ctx)),
            ('media_sectors', lambda: recorders.collect_media_sectors(ctx)))
    for name, job in jobs:
        try:
            obs, info = job()
            observations += obs
            report['recorders'][name] = dict(info, observations=len(obs), error=None)
        except Exception as exc:
            message = f'{type(exc).__name__}: {exc}'[:200]
            report['recorders'][name] = {'observations': 0, 'error': message}
            report['errors'].append(f'{name} : {message}')
            logger.warning('[SIGNAUX] enregistreur %s : %s', name, exc, exc_info=True)
    for key, info in ((report['recorders'].get('archive') or {}).get('keys') or {}).items():   # une clé de l'archive illisible
        if info.get('error'):
            report['errors'].append(f'archive {key} : {info["error"]}')
    try:
        report['observations'] = store.upsert_observations(observations)
    except Exception as exc:
        report['observations'] = {'error': f'{type(exc).__name__}: {exc}'[:200]}
        report['errors'].append(f'écriture des observations : {exc}')
        logger.error('[SIGNAUX] écriture des observations : %s', exc, exc_info=True)
    try:
        summary, events, series = detect_all(store, ctx.today, metrics)
        report['detect'] = summary
        report['series'] = series
        report['levels'] = dict(Counter(e.level for e in events))
        report['events'] = [event_to_dict(e) for e in sorted(events, key=lambda e: -abs(e.z or 0))][:MAX_PUBLISHED_EVENTS]
        store.upsert_events(events)
        # Un événement est écrit pendant la journée qu'il lit : celui du dernier jour relu que la lecture courante ne donne
        # plus est retiré (addendum 130 ; les faux « à surveiller » d'une journée commencée restaient). Une série périmée
        # n'est pas relue : son dernier événement reste.
        quiet = [(row['metric'], row['subject'], date.fromisoformat(row['last_day'])) for row in series
                 if row['status'] != 'stale' and row['level'] == 'none']
        quiet += [(row['metric'], row['subject'], ctx.today) for row in series if row.get('today_lower_bound')]
        report['withdrawn'] = store.withdraw_events(quiet)
    except Exception as exc:
        report['errors'].append(f'détection : {exc}')
        logger.error('[SIGNAUX] détection : %s', exc, exc_info=True)
    report['ok'] = not report['errors']
    report['error'] = report['errors'][0] if report['errors'] else None
    report['seconds'] = round(time.monotonic() - started, 1)
    return report


def run_and_publish(store=None, ctx: Optional[recorders.Context] = None, sink: Optional[Callable] = None) -> dict:
    if store is None:
        from Flask.modules.weak_signals.store import PgSignalStore
        store = PgSignalStore()
    if ctx is None:
        from Flask.modules.archive.store import PgArchiveStore
        from Flask.modules.relations.store import PgStore
        from Flask.modules.weak_signals.media_store import PgMediaStore
        from Flask.utils.redis_cache import get_indicator_history, redis_conn
        ctx = recorders.Context(now=datetime.now(timezone.utc), archive=PgArchiveStore(), redis=redis_conn(),
                                indicator_history=get_indicator_history, relations=PgStore(), media=PgMediaStore())
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    report = run(store, ctx)
    status = {k: v for k, v in report.items() if k not in ('events',)}
    try:
        sink(KEY_STATUS, status, TTL)
        sink(KEY_SIGNALS, {'generated_at': report['generated_at'], 'events': report.get('events', [])}, TTL)
    except Exception as exc:
        logger.warning('[SIGNAUX] état non publié : %s', exc)
    return report
