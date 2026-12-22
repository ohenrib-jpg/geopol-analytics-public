"""
Flask/modules/relations/collectors/uk_sanctions.py
Royaume-Uni : liste consolidée des sanctions (`sanctionslist.fcdo.gov.uk`, XML d'environ 22 Mo, ouverte). Chaque
désignation porte sa date, son régime et ses mesures (gel d'avoirs, interdiction de voyager, embargo sur les armes).

Un événement par régime et par jour de désignation (et non par personne : 6 368 inscriptions, dont 101 en 90 jours) ;
la cible vient du nom du régime (« The Russia (Sanctions) (EU Exit) Regulations 2019 » -> RU, les régimes thématiques
-> « * »). Le XML est lu au fil de l'eau (`iterparse`).
"""

import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from Flask.modules.relations.collectors.common import CollectResult, fetch, iter_xml_end_events
from Flask.modules.relations.countries import targets_of_regime
from Flask.modules.relations.model import LAYER_SANCTION, RelationEvent

SOURCE = 'uk_sanctions'
URL = 'https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.xml'
BACKFILL_DAYS = 365
OVERLAP_DAYS = 14
INDICATORS = ('AssetFreeze', 'TravelBan', 'ArmsEmbargo', 'TargetedArmsEmbargo')


def _text(elem, tag) -> str:
    node = elem.find(tag)
    return (node.text or '').strip() if node is not None else ''


def parse_designations(xml_bytes: bytes, since: date) -> List[dict]:
    """Désignations datées depuis `since` : régime, date, nom principal, type, mesures."""
    out = []
    for _, elem in iter_xml_end_events(xml_bytes):
        if elem.tag != 'Designation':
            continue
        try:
            day = datetime.strptime(_text(elem, 'DateDesignated'), '%d/%m/%Y').date()
        except ValueError:
            elem.clear()
            continue
        if day >= since:
            primary = next((_text(n, 'Name6') for n in elem.iter('Name') if _text(n, 'NameType') == 'Primary Name'), '')
            indicators = elem.find('SanctionsImposedIndicators')
            out.append({
                'regime': _text(elem, 'RegimeName'), 'date': day, 'name': primary,
                'kind': _text(elem, 'IndividualEntityShip') or 'Unknown', 'source': _text(elem, 'DesignationSource'),
                'measures': [t for t in INDICATORS if indicators is not None and _text(indicators, t) == 'true'],
                'id': _text(elem, 'UniqueID')})
        elem.clear()
    return out


def _slug(regime: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', regime.lower()).strip('-')[:90]


def events_of(designations: List[dict]) -> List[RelationEvent]:
    groups: Dict[tuple, List[dict]] = defaultdict(list)
    for d in designations:
        groups[(d['regime'], d['date'])].append(d)
    events = []
    for (regime, day), rows in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        measures = Counter(m for r in rows for m in r['measures'])
        payload = {'regime': regime, 'count': len(rows), 'types': dict(Counter(r['kind'] for r in rows)),
                   'measures': dict(measures), 'designated_by': dict(Counter(r['source'] for r in rows if r['source'])),
                   'names': [r['name'] for r in rows[:5] if r['name']]}
        short = re.sub(r'^The |\s*\(.*$| Regulations.*$', '', regime).strip() or regime
        title = f"UK sanctions: {len(rows)} designation{'s' if len(rows) > 1 else ''} under {short}"
        for target in targets_of_regime(regime):
            events.append(RelationEvent(
                source=SOURCE, source_id=f'{_slug(regime)}|{day.isoformat()}', layer=LAYER_SANCTION, kind='designation',
                actor='GB', event_date=day, title=title, target=target, stance='tighten', severity=3,
                url='https://www.gov.uk/government/publications/the-uk-sanctions-list', payload=payload))
    return events


def collect(session, last_event: Optional[date], today: Optional[date] = None, sleep=time.sleep) -> CollectResult:
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=BACKFILL_DAYS) if last_event is None else last_event - timedelta(days=OVERLAP_DAYS)
    xml_bytes = fetch(session, URL, sleep=sleep, timeout=180)
    designations = parse_designations(xml_bytes, since)
    result = CollectResult(since=since, scanned=len(designations))
    result.events = events_of(designations)
    return result
