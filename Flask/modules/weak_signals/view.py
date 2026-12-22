"""
Flask/modules/weak_signals/view.py
Mise en forme d'une série pour l'affichage et l'export : points, médiane et bande de référence de chaque jour (la référence est
celle des jours PRÉCÉDENTS, la même que pour la détection), écart. Fonctions pures.
"""

import csv
import io
import math
from datetime import date, timedelta
from typing import Dict, List, Optional

from Flask.modules.weak_signals import detect, stats
from Flask.modules.weak_signals.registry import Metric

INVERSE = {None: lambda v: v, 'log1p': math.expm1}


def _clean(value: Optional[float]) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def band(ref: stats.Reference, transform: Optional[str], sigmas: float = detect.WATCH_Z):
    """(médiane, borne basse, borne haute) en unité d'origine : médiane ± `sigmas` écarts robustes (z = ±sigmas)."""
    half = sigmas * ref.mad_effective / stats.Z_FACTOR
    inverse = INVERSE[transform]
    return inverse(ref.median), inverse(ref.median - half), inverse(ref.median + half)


def series_payload(metric: Metric, subject: str, series: Dict[date, float], days: int = 90) -> dict:
    """Série d'un sujet sur `days` jours, avec pour chaque jour l'écart à sa propre référence glissante."""
    if not series:
        return {'metric': metric.id, 'subject': subject, 'unit': metric.unit, 'transform': metric.transform, 'points': [],
                'latest': None}
    last = max(series)
    start = last - timedelta(days=days)
    points: List[dict] = []
    latest = None
    for day in sorted(d for d in series if d >= start):
        reading = detect.read_day(series, day, **metric.detect_kwargs())
        median = lower = upper = None
        if reading.ref is not None and reading.status in (detect.OK, detect.NO_DISPERSION, detect.LOW_LEVEL):
            median, lower, upper = band(reading.ref, metric.transform)
        points.append({'day': day.isoformat(), 'value': _clean(series[day]), 'median': _clean(median), 'lower': _clean(lower),
                       'upper': _clean(upper), 'z': _clean(reading.z), 'status': reading.status})
        latest = reading
    zs = [p['z'] for p in points[-detect.PERSIST_OF:]]
    cls = detect.classify(zs)
    return {'metric': metric.id, 'subject': subject, 'unit': metric.unit, 'transform': metric.transform, 'points': points,
            'latest': {'day': last.isoformat(), 'status': latest.status if latest else None, 'z': _clean(latest.z) if latest else None,
                       'percentile': _clean(latest.percentile) if latest else None, 'n': latest.n if latest else 0,
                       'needed': latest.needed if latest else metric.min_n, 'level': cls.level if latest and latest.status == detect.OK else 'none',
                       'direction': cls.direction, 'persistence': list(cls.persistence),
                       'reference': latest.ref.as_dict() if latest and latest.ref else None}}


def to_csv(payload: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['metric', 'subject', 'unit', 'day', 'value', 'reference_median', 'band_lower', 'band_upper', 'z', 'status'])
    for p in payload['points']:
        writer.writerow([payload['metric'], payload['subject'], payload['unit'], p['day'], p['value'], p['median'], p['lower'],
                         p['upper'], p['z'], p['status']])
    return out.getvalue()


# --- événements datés (panneau « Relations et décisions ») -------------------------------------------------------------------
# Des FAITS datés lus dans `relation_events`, jamais des écarts : ils n'ont ni z, ni référence, ni niveau.

DATED_SOURCES = ('un_sc_resolutions', 'un_sc_votes')        # décisions du Conseil de sécurité (résolutions et votes)
DATED_KINDS = ('bilateral_shift', 'advisory')               # bascules bilatérales corroborées, changements d'avis aux voyageurs
VOTE_MIN_SEVERITY = 3                                       # un vote n'est un événement que s'il dissone (voix contre, veto, rejet)
DEFAULT_DATED_LIMIT = 120


def _payload_of(row: dict) -> dict:
    payload = row.get('payload')
    return payload if isinstance(payload, dict) else {}


def _family(row: dict) -> Optional[str]:
    if row.get('source') == 'un_sc_votes':
        return 'un_vote'
    if row.get('source') == 'un_sc_resolutions':
        return 'un_resolution'
    if row.get('kind') in DATED_KINDS:
        return row['kind']
    return None


def _detail(family: str, payload: dict) -> dict:
    """Ce que la charge utile apporte de lisible, selon la famille ; rien d'autre n'est exposé."""
    if family == 'un_resolution':
        return {'resolution': payload.get('resolution'), 'year': payload.get('year'),
                'measures': sorted(k for k, v in (payload.get('flags') or {}).items() if v)}
    if family == 'un_vote':
        return {'result': payload.get('result'), 'draft': payload.get('draft'), 'resolution': payload.get('resolution'),
                'in_favour': len(payload.get('in_favour') or []), 'against': payload.get('against') or [],
                'abstaining': payload.get('abstaining') or [], 'vetoes': payload.get('vetoes') or [],
                'p5_dissent': payload.get('p5_dissent') or []}
    if family == 'bilateral_shift':
        return {'pair': payload.get('pair'), 'metric': payload.get('metric'), 'window_days': payload.get('window_days'),
                'z': payload.get('z'), 'families': payload.get('families') or []}
    return {'issuer': payload.get('issuer'), 'country': payload.get('country'), 'from': payload.get('from'),
            'to': payload.get('to'), 'change': payload.get('change'), 'partial_to': payload.get('partial_to')}


def dated_events_payload(rows: List[dict], limit: int = DEFAULT_DATED_LIMIT) -> List[dict]:
    """Actes datés, du plus récent au plus ancien.

    - un texte qui vise plusieurs pays est UN événement (la table en garde une ligne par cible) : on groupe par (source, identifiant)
      et on liste les cibles ;
    - une bascule bilatérale est symétrique et enregistrée dans les deux sens : le sens « miroir » est écarté ;
    - un vote d'intensité inférieure à 3 (unanimité, simples abstentions) n'est pas un événement de dissension : écarté ;
    - une ligne d'une autre famille est ignorée, la même ligne lue deux fois ne donne qu'un événement."""
    grouped: Dict[tuple, dict] = {}
    for row in rows:
        family = _family(row)
        payload = _payload_of(row)
        if family is None or payload.get('mirror'):
            continue
        if family == 'un_vote' and (row.get('severity') or 0) < VOTE_MIN_SEVERITY:
            continue
        key = (row.get('source'), row.get('source_id'))
        item = grouped.get(key)
        if item is None:
            item = grouped[key] = {
                'key': f"{row.get('source')}:{row.get('source_id')}", 'date': row.get('event_date'), 'family': family,
                'source': row.get('source'), 'layer': row.get('layer'), 'kind': row.get('kind'), 'stance': row.get('stance'),
                'severity': row.get('severity'), 'actor': row.get('actor'), 'targets': [], 'title': row.get('title'),
                'summary': row.get('summary'), 'url': row.get('url') or '', 'detail': _detail(family, payload),
                '_id': row.get('id') or 0}
        target = row.get('target')
        if target and target not in item['targets']:
            item['targets'].append(target)
        item['_id'] = max(item['_id'], row.get('id') or 0)
    items = sorted(grouped.values(), key=lambda i: (str(i['date']), i['_id']), reverse=True)
    for item in items:
        item.pop('_id')
        item['targets'].sort()
    return items[:max(0, int(limit))]
