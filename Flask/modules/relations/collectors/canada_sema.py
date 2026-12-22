"""
Flask/modules/relations/collectors/canada_sema.py
Canada : liste des mesures économiques spéciales (Global Affairs Canada, XML ouvert). Chaque inscription porte un pays
(ou un régime thématique), une date d'inscription et un nom de personne, d'entité ou de navire.

Un événement par pays (ou régime) et par jour d'inscription, comme pour le Royaume-Uni.
"""

import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from Flask.modules.relations.collectors.common import CollectResult, fetch, iter_xml_end_events
from Flask.modules.relations.countries import targets_of_regime
from Flask.modules.relations.model import LAYER_SANCTION, RelationEvent

SOURCE = 'canada_sema'
URL = ('https://www.international.gc.ca/world-monde/assets/office_docs/international_relations-relations_internationales/'
       'sanctions/sema-lmes.xml')
BACKFILL_DAYS = 365
OVERLAP_DAYS = 14


def _field(elem, prefix) -> str:
    for child in elem:
        if child.tag.startswith(prefix):
            return (child.text or '').strip()
    return ''


def parse_records(xml_bytes: bytes, since: date) -> List[dict]:
    out = []
    for _, elem in iter_xml_end_events(xml_bytes):
        if elem.tag != 'record':
            continue
        try:
            day = date.fromisoformat(_field(elem, 'DateOfListing'))
        except ValueError:
            elem.clear()
            continue
        if day >= since:
            country = _field(elem, 'Country').split('/')[0].strip()        # « Belarus / Bélarus »
            name = _field(elem, 'EntityOrShip') or ' '.join(
                x for x in (_field(elem, 'GivenName'), _field(elem, 'LastName')) if x)
            out.append({'country': country, 'date': day, 'name': name, 'entity': bool(_field(elem, 'EntityOrShip'))})
        elem.clear()
    return out


def events_of(records: List[dict]) -> List[RelationEvent]:
    groups: Dict[tuple, List[dict]] = defaultdict(list)
    for r in records:
        groups[(r['country'], r['date'])].append(r)
    events = []
    for (country, day), rows in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        payload = {'regime': country, 'count': len(rows),
                   'entities': sum(1 for r in rows if r['entity']), 'persons': sum(1 for r in rows if not r['entity']),
                   'names': [r['name'] for r in rows[:5] if r['name']]}
        title = f"Canada sanctions: {len(rows)} listing{'s' if len(rows) > 1 else ''} under {country}"
        slug = re.sub(r'[^a-z0-9]+', '-', country.lower()).strip('-')[:90]
        for target in targets_of_regime(country):
            events.append(RelationEvent(
                source=SOURCE, source_id=f'{slug}|{day.isoformat()}', layer=LAYER_SANCTION, kind='designation',
                actor='CA', event_date=day, title=title, target=target, stance='tighten', severity=3,
                url='https://www.international.gc.ca/world-monde/international_relations-relations_internationales/'
                    'sanctions/consolidated-consolide.aspx', payload=payload))
    return events


def collect(session, last_event: Optional[date], today: Optional[date] = None, sleep=time.sleep) -> CollectResult:
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=BACKFILL_DAYS) if last_event is None else last_event - timedelta(days=OVERLAP_DAYS)
    records = parse_records(fetch(session, URL, sleep=sleep, timeout=120), since)
    result = CollectResult(since=since, scanned=len(records))
    result.events = events_of(records)
    return result
