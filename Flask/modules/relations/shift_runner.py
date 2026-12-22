"""
Flask/modules/relations/shift_runner.py
Passage du détecteur de bascule bilatérale (`bilateral_shift`) et publication dans Redis :

- événements corroborés -> table `relation_events` (couche `diplomacy`, nature `bilateral_shift`) ;
- candidats (écarts GDELT sans corroboration) -> `relations:candidates:latest`, pour contrôle et réglage des seuils ;
- synthèse compacte par pays -> `relations:summary:latest`, lue par le Trade-Bot (clé déclarée dans son contrat de cache,
  avec `computed_at` pour que l'âge de la donnée soit contrôlé) ; recalculée même si GDELT est en panne, avec l'état de
  GDELT dedans : une synthèse ancienne ne se fait pas passer pour fraîche.

Le détecteur ne conclut jamais sur des données anciennes : sans jour complet et bien couvert datant de moins de 3 jours,
il ne produit rien (et le dit).
"""

import logging
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

from Flask.modules.relations import bilateral_shift as bs
from Flask.modules.relations.gdelt_runner import is_valid_day

logger = logging.getLogger(__name__)

KEY_SUMMARY = 'relations:summary:latest'
TTL_SUMMARY = 3 * 86400
HISTORY_DAYS = 85            # 7 jours de fenêtre + 60 fenêtres glissantes de 7 jours, avec marge
MAX_CANDIDATES = 40
SUMMARY_LOOKBACK_DAYS = 30
HOT_PAIRS = 10
TIGHTEN_LAYERS = ('trade', 'sanction', 'travel')


def valid_days_of(coverage_rows: List[dict]) -> set:
    """Jours exploitables : bien couverts par les fichiers et calculés avec le périmètre actuel."""
    return {date.fromisoformat(c['day']) for c in coverage_rows if is_valid_day(c)}


def build_summary(events_store, now: datetime, as_of: Optional[date], shifts_ran: bool, candidates: int,
                  gdelt: Optional[dict]) -> dict:
    """Synthèse par pays sur 30 jours, depuis `relation_events` (toutes familles), pour le Trade-Bot et la page."""
    today = now.date()
    since30, since7 = today - timedelta(days=SUMMARY_LOOKBACK_DAYS), today - timedelta(days=7)
    rows = events_store.query(since=since30, limit=20000)
    countries: Dict[str, dict] = {}

    def slot(iso):
        return countries.setdefault(iso, {'against_7d': 0, 'against_30d': 0, 'by_30d': 0, 'eased_30d': 0,
                                          'shifts_30d': 0, 'max_severity_30d': 0})

    for r in rows:
        actor, target = r['actor'], r['target']
        if (r.get('payload') or {}).get('mirror'):
            continue                                            # le sens miroir d'une bascule n'est pas un second fait
        is_shift = r['kind'] == 'bilateral_shift'
        if target == '*' and not is_shift:
            continue
        if is_shift:
            for iso in (actor, target):
                c = slot(iso)
                c['shifts_30d'] += 1
                c['max_severity_30d'] = max(c['max_severity_30d'], int(r['severity']))
            continue
        if r['layer'] not in TIGHTEN_LAYERS:
            continue
        if r['stance'] == 'tighten':
            slot(actor)['by_30d'] += 1
            t = slot(target)
            t['against_30d'] += 1
            t['against_7d'] += r['event_date'] >= since7.isoformat()
            t['max_severity_30d'] = max(t['max_severity_30d'], int(r['severity']))
        elif r['stance'] == 'ease':
            slot(target)['eased_30d'] += 1
    hot = [r for r in rows if r['kind'] == 'bilateral_shift' and not (r.get('payload') or {}).get('mirror')]
    hot = sorted(hot, key=lambda r: (r['event_date'], int(r['severity'])), reverse=True)[:HOT_PAIRS]
    return {
        'computed_at': now.isoformat(),
        'as_of': as_of.isoformat() if as_of else None,
        'lookback_days': SUMMARY_LOOKBACK_DAYS,
        'shifts_available': shifts_ran,
        'candidates': candidates,
        'gdelt': {'ok': bool((gdelt or {}).get('ok')), 'freshness': ((gdelt or {}).get('freshness') or {}).get('level')},
        'countries': countries,
        'hot_pairs': [{'pair': (r.get('payload') or {}).get('pair') or [r['actor'], r['target']],
                       'metric': (r.get('payload') or {}).get('metric'), 'stance': r['stance'],
                       'severity': r['severity'], 'date': r['event_date'], 'title': r['title']} for r in hot],
    }


def run(daily_store, events_store, now: Optional[datetime] = None, gdelt: Optional[dict] = None) -> dict:
    """Détection, corroboration, enregistrement ; rend le compte rendu et la synthèse. Pas d'exception pour une panne."""
    now = now or datetime.utcnow()
    today = now.date()
    report = {'ok': True, 'error': None, 'as_of': None, 'shifts': 0, 'corroborated': 0, 'new_events': 0,
              'candidates': [], 'skipped': None}
    try:
        coverage = daily_store.coverage(today - timedelta(days=HISTORY_DAYS + 15))
        valid = valid_days_of(coverage)
        as_of = bs.last_valid_day(valid, today)
        if as_of is None:
            report['skipped'] = 'aucun jour complet de moins de 3 jours : le détecteur ne conclut pas sur des données anciennes'
        else:
            report['as_of'] = as_of.isoformat()
            rows = daily_store.window(as_of - timedelta(days=HISTORY_DAYS), as_of)
            shifts = bs.detect(rows, valid, as_of)
            for s in shifts:
                s.families = bs.corroborate(s, events_store)
            corroborated = [s for s in shifts if s.families]
            events = [e for s in corroborated for e in bs.to_events(s)]
            report['new_events'] = events_store.insert_many(events) if events else 0
            report['shifts'], report['corroborated'] = len(shifts), len(corroborated)
            report['candidates'] = [bs.candidate_dict(s) for s in shifts[:MAX_CANDIDATES]]
    except Exception as exc:
        logger.warning('[RELATIONS] détecteur de bascule : %s', exc, exc_info=True)
        report.update(ok=False, error=f'{type(exc).__name__}: {exc}'[:200])
    try:
        as_of_day = date.fromisoformat(report['as_of']) if report['as_of'] else None
        report['summary'] = build_summary(events_store, now, as_of_day, as_of_day is not None and report['ok'],
                                          report['shifts'], gdelt)
    except Exception as exc:
        logger.warning('[RELATIONS] synthèse des relations : %s', exc)
        report['summary'] = None
        report.update(ok=False, error=report['error'] or f'synthèse : {type(exc).__name__}: {exc}'[:200])
    return report


def run_and_publish(daily_store=None, events_store=None, sink: Optional[Callable] = None, gdelt: Optional[dict] = None,
                    now: Optional[datetime] = None) -> dict:
    if daily_store is None:
        from Flask.modules.relations.daily_store import PgDailyStore
        daily_store = PgDailyStore()
    if events_store is None:
        from Flask.modules.relations.store import PgStore
        events_store = PgStore()
    report = run(daily_store, events_store, now=now, gdelt=gdelt)
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    try:
        if report['as_of'] and report['ok']:                    # on ne remplace pas de bons candidats par du vide
            sink(bs.KEY_CANDIDATES, {'computed_at': (now or datetime.utcnow()).isoformat(), 'as_of': report['as_of'],
                                     'shifts': report['shifts'], 'corroborated': report['corroborated'],
                                     'candidates': report['candidates']}, bs.TTL_CANDIDATES)
        if report.get('summary'):
            sink(KEY_SUMMARY, report['summary'], TTL_SUMMARY)
    except Exception as exc:
        logger.warning('[RELATIONS] publication du détecteur : %s', exc)
    return report
