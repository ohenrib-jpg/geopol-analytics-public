"""
Flask/modules/relations/collectors/federal_register.py
États-Unis : actes publiés au Federal Register (API ouverte, sans clé) qui touchent le commerce, les sanctions ou
l'entrée sur le territoire : documents présidentiels, Bureau de l'industrie et de la sécurité (BIS), Représentant au
commerce (USTR), Département d'État. Les avis de l'OFAC passent par `ofac_actions` (leurs titres ne nomment aucun pays).

Un acte est gardé s'il correspond à une règle de `classify` ; sinon il est écarté (fêtes nationales, collectes
d'information, quotas courants…). Cible : pays nommés dans le titre ou le résumé, sinon « * ».
"""

import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from Flask.modules.relations.collectors.common import CollectResult, fetch
from Flask.modules.relations.countries import find_countries
from Flask.modules.relations.model import (ALL_TARGETS, LAYER_SANCTION, LAYER_TRADE, LAYER_TRAVEL, RelationEvent)

SOURCE = 'federal_register'
API = 'https://www.federalregister.gov/api/v1/documents.json'
FIELDS = ['title', 'type', 'subtype', 'abstract', 'document_number', 'publication_date', 'agency_names', 'agencies',
          'html_url', 'executive_order_number', 'proclamation_number', 'signing_date']
AGENCIES = ('industry-and-security-bureau', 'trade-representative-office-of-united-states', 'state-department')
BACKFILL_DAYS = 180
OVERLAP_DAYS = 7
MAX_PAGES = 12

_SKIP = re.compile(r'information collection|paperwork reduction|tariff[ -]rate quota|culturally significant|'
                   r'national trade estimate|notorious markets|delegation of authority|advisory committee|'
                   r'privacy act|sunshine act|\bnational .{0,40} (day|week|month)\b|\b(day|week|month), 20\d\d|'
                   r'meeting of the')

_EASE = re.compile(r'waiver|revocation|revoking|remov(al|ing)|terminat|lifting|suspen(sion|ding)|rescission|'
                   r'reduction of|delist|conforming amendment|exclusion')
_CONSULT = re.compile(r'^(notice of )?request for (public )?comments')


@dataclass
class Verdict:
    layer: str
    kind: str
    stance: str
    severity: int
    needs_country: bool = False      # sans pays nommé, l'acte est une règle courante et non une mesure à l'égard d'un État


def classify(title: str, abstract: str, agencies: Tuple[str, ...]) -> Optional[Verdict]:
    """Nature d'un acte (famille, nature, sens, intensité), ou None s'il est hors sujet."""
    t = (title or '').lower()
    ta = f'{t} {(abstract or "").lower()}'
    if _SKIP.search(t):
        return None
    ease = bool(_EASE.search(t))
    verdict: Optional[Verdict] = None
    if re.search(r'continuation of the national emergency', t):
        return Verdict(LAYER_SANCTION, 'national_emergency', 'neutral', 2)
    if re.search(r'declaring a national emergency', t):
        return Verdict(LAYER_SANCTION, 'national_emergency', 'tighten', 3)
    if re.search(r'restriction on entry|suspension of entry|suspending entry|travel ban', t):
        return Verdict(LAYER_TRAVEL, 'entry_restriction', 'tighten', 3)
    if re.search(r'excluding .{0,80} from importation|import ban|prohibit(ing|ion)? .{0,20}imports?|embargo', t):
        return Verdict(LAYER_TRADE, 'import_ban', 'tighten', 4)
    if re.search(r'temporary denial|denial of export|entity list', ta):
        verdict = Verdict(LAYER_TRADE, 'export_control', 'ease' if ease else ('neutral' if 'renew' in ta else 'tighten'), 3)
    elif re.search(r'international traffic in arms|\bitar\b|export administration regulations|export controls?', ta):
        verdict = Verdict(LAYER_TRADE, 'export_control', 'ease' if ease else 'neutral', 3, needs_country=True)
    elif re.search(r'additional dut(y|ies)|tariff|adjusting imports|section 232|section 301|section 122|'
                   r'countervailing|anti-?dumping|china\'s acts, policies', ta):
        if ease:
            verdict = Verdict(LAYER_TRADE, 'tariff', 'ease', 2)
        elif re.search(r'continuation|modif|implementing|guidance', t):
            verdict = Verdict(LAYER_TRADE, 'tariff', 'neutral', 2 if 'guidance' in t else 3)
        else:
            verdict = Verdict(LAYER_TRADE, 'tariff', 'tighten', 3)
    elif re.search(r'sanction|blocking property|designat', ta):
        verdict = Verdict(LAYER_SANCTION, 'designation', 'ease' if ease else 'tighten', 2 if 'terrorist' in t else 3)
    elif re.search(r'revocation of presidential determination', t):
        verdict = Verdict(LAYER_SANCTION, 'other', 'ease', 2)
    elif re.search(r'reciproc', t):
        verdict = Verdict(LAYER_TRADE, 'other', 'tighten', 2)
    elif 'industry-and-security-bureau' in agencies and re.search(r'\brestrict', t):
        verdict = Verdict(LAYER_TRADE, 'other', 'tighten', 2)
    elif 'trade-representative-office-of-united-states' in agencies and re.search(r'agreement|trade', ta):
        verdict = Verdict(LAYER_TRADE, 'other', 'neutral', 1)
    if verdict and _CONSULT.match(t):      # une demande d'avis n'est pas encore une mesure
        verdict = Verdict(verdict.layer, 'other', 'neutral', 1, verdict.needs_country)
    return verdict


def events_of(doc: dict) -> List[RelationEvent]:
    slugs = tuple(a.get('slug') for a in (doc.get('agencies') or []) if a.get('slug'))
    if 'foreign-assets-control-office' in slugs:      # avis de l'OFAC : traités par `ofac_actions` (titres sans pays)
        return []
    verdict = classify(doc.get('title'), doc.get('abstract'), slugs)
    if not verdict:
        return []
    title = (doc.get('title') or '').strip()
    abstract = (doc.get('abstract') or '').strip()
    targets = find_countries(f'{title} {abstract}', exclude=('US',))
    if not targets and verdict.needs_country:
        return []
    targets = targets or [ALL_TARGETS]
    payload = {k: doc.get(k) for k in ('document_number', 'type', 'subtype', 'executive_order_number',
                                       'proclamation_number', 'signing_date') if doc.get(k)}
    payload['agencies'] = list(slugs)
    day = date.fromisoformat(doc['publication_date'])
    return [RelationEvent(source=SOURCE, source_id=doc['document_number'], layer=verdict.layer, kind=verdict.kind,
                          actor='US', event_date=day, title=title, target=target, stance=verdict.stance,
                          severity=verdict.severity,
                          summary=abstract[:500], url=doc.get('html_url') or '', payload=payload)
            for target in targets]


def _query(session, extra: dict, since: date, sleep) -> List[dict]:
    params = [('per_page', 1000), ('order', 'oldest'), ('conditions[publication_date][gte]', since.isoformat())]
    params += [(k, v) for k, v in extra.items()] + [('fields[]', f) for f in FIELDS]
    docs, url, page_params = [], API, params
    for _ in range(MAX_PAGES):
        data = fetch(session, url, params=page_params, sleep=sleep, as_json=True)
        docs.extend(data.get('results') or [])
        url, page_params = data.get('next_page_url'), None
        if not url:
            break
    return docs


def collect(session, last_event: Optional[date], today: Optional[date] = None, sleep=time.sleep) -> CollectResult:
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=BACKFILL_DAYS) if last_event is None else last_event - timedelta(days=OVERLAP_DAYS)
    docs = _query(session, {'conditions[type][]': 'PRESDOCU'}, since, sleep)
    for agency in AGENCIES:
        docs += _query(session, {'conditions[agencies][]': agency}, since, sleep)
    result = CollectResult(since=since)
    seen = set()
    for doc in docs:
        number = doc.get('document_number')
        if not number or number in seen:
            continue
        seen.add(number)
        result.scanned += 1
        events = events_of(doc)
        if events:
            result.events.extend(events)
        else:
            result.skipped += 1
    return result
