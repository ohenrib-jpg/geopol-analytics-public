"""
Flask/modules/relations/collectors/ofac_actions.py
États-Unis : « Recent Actions » du Trésor (OFAC), page HTML publique. Chaque action porte dans son titre les programmes
concernés (« Russia-related Designations; Counter Terrorism Designations »). Une action donne un événement par pays
nommé, ou un événement « * » pour les programmes thématiques (terrorisme, cyber, Magnitsky…).

Les segments purement informatifs (alertes, questions fréquentes, mises à jour d'inscriptions) sont écartés.
"""

import re
import time
from datetime import date, datetime, timedelta
from typing import List, Optional

from bs4 import BeautifulSoup

from Flask.modules.relations.collectors.common import CollectResult, fetch
from Flask.modules.relations.countries import find_countries
from Flask.modules.relations.model import ALL_TARGETS, LAYER_SANCTION, RelationEvent

SOURCE = 'ofac_actions'
URL = 'https://ofac.treasury.gov/recent-actions'
BACKFILL_DAYS = 180
OVERLAP_DAYS = 7
MAX_PAGES = 40
BASE = 'https://ofac.treasury.gov'


def classify_segment(segment: str) -> Optional[tuple]:
    """(nature, sens, intensité) d'un segment du titre, ou None s'il est informatif."""
    s = re.sub(r'designations? updates?', '', segment.lower())      # « mises à jour d'inscriptions » : pas une désignation
    if re.search(r'removal|delisting|unblock', s):
        return 'delisting', 'ease', 2
    if re.search(r'general license', s):
        return 'general_license', 'ease', 2
    if re.search(r'designation|sanctions? imposed|imposition', s):
        return 'designation', 'tighten', 3
    return None


def parse_page(html) -> List[dict]:
    """Éléments d'une page de liste : date, titre, adresse, identifiant."""
    soup = BeautifulSoup(html, 'html.parser')
    items = []
    for row in soup.select('div.views-row'):
        link = row.find('a', href=re.compile(r'^/recent-actions/\d'))
        if not link:
            continue
        match = re.search(r'([A-Z][a-z]+ \d{1,2}, \d{4})', row.get_text(' ', strip=True))
        if not match:
            continue
        day = datetime.strptime(match.group(1), '%B %d, %Y').date()
        items.append({'date': day, 'title': link.get_text(' ', strip=True), 'href': link['href'],
                      'id': link['href'].rsplit('/', 1)[-1]})
    return items


def events_of(item: dict) -> List[RelationEvent]:
    best = {}
    for segment in item['title'].split(';'):
        verdict = classify_segment(segment)
        if not verdict:
            continue
        for target in find_countries(segment, exclude=('US',)) or [ALL_TARGETS]:
            if target not in best or verdict[2] > best[target][2]:
                best[target] = verdict
    return [RelationEvent(source=SOURCE, source_id=item['id'], layer=LAYER_SANCTION, kind=kind, actor='US',
                          event_date=item['date'], title=item['title'], target=target, stance=stance,
                          severity=severity, url=BASE + item['href'], payload={'action': item['id']})
            for target, (kind, stance, severity) in best.items()]


def collect(session, last_event: Optional[date], today: Optional[date] = None, sleep=time.sleep) -> CollectResult:
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=BACKFILL_DAYS) if last_event is None else last_event - timedelta(days=OVERLAP_DAYS)
    result = CollectResult(since=since)
    for page in range(MAX_PAGES):
        html = fetch(session, URL, params={'page': page}, sleep=sleep)
        items = parse_page(html)
        if not items:
            break
        for item in items:
            if item['date'] < since:
                continue
            result.scanned += 1
            events = events_of(item)
            if events:
                result.events.extend(events)
            else:
                result.skipped += 1
        if min(i['date'] for i in items) < since:
            break
    return result
