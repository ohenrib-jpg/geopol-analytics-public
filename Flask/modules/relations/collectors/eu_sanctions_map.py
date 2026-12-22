"""
Flask/modules/relations/collectors/eu_sanctions_map.py
Union européenne : carte des sanctions (`sanctionsmap.eu`, API ouverte sans clé). 55 régimes (UE, ONU, ou les deux) avec
leurs mesures (gel d'avoirs, restrictions d'admission, embargos sur les armes, restrictions sur des biens et services),
leurs actes juridiques (liens EUR-Lex) et la date de dernière modification.

Un événement par régime modifié depuis la fenêtre : le contenu exact de la modification n'est pas dans l'API, le sens est
donc « neutre ». La nature et l'intensité viennent des mesures en vigueur : des restrictions sur des biens ou des
services = embargo sectoriel (4) ; un embargo sur les armes = 3 ; gel d'avoirs et interdiction d'admission seuls = 3.
"""

import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from Flask.modules.relations.collectors.common import CollectResult, fetch
from Flask.modules.relations.model import ALL_TARGETS, LAYER_SANCTION, LAYER_TRADE, RelationEvent

SOURCE = 'eu_sanctions_map'
URL = 'https://www.sanctionsmap.eu/api/v1/regime'
BACKFILL_DAYS = 365


def measure_family(title: str) -> str:
    """Famille d'une mesure d'après son intitulé dans la carte (les identifiants numériques changent plus souvent)."""
    t = (title or '').lower()
    if 'admission' in t:
        return 'travel_ban'
    if re.search(r'asset freeze|financial measures|satisfy claims', t):
        return 'asset_freeze'
    if re.search(r'\barms\b|dual-use|military|internal repression|firearms', t):
        return 'arms'
    return 'trade'


def event_of(regime: dict, since: date) -> Optional[RelationEvent]:
    stamp = regime.get('amendment')
    if not isinstance(stamp, (int, float)):
        return None
    day = datetime.fromtimestamp(stamp, tz=timezone.utc).date()
    if day < since:
        return None
    measures = [((m.get('type') or {}).get('data') or {}).get('title') or '' for m in regime['measures']['data']]
    families = sorted({measure_family(t) for t in measures if t})
    if 'trade' in families:
        layer, kind, severity = LAYER_TRADE, 'embargo', 4
    elif 'arms' in families:
        layer, kind, severity = LAYER_SANCTION, 'arms_embargo', 3
    elif families:
        layer, kind, severity = LAYER_SANCTION, 'asset_freeze', 3
    else:
        layer, kind, severity = LAYER_SANCTION, 'regime', 2
    country = ((regime.get('country') or {}).get('data') or {}).get('code') or ''
    target = country.upper() if re.fullmatch(r'[A-Za-z]{2}', country) else ALL_TARGETS
    adopted = ((regime.get('adopted_by') or {}).get('data') or {}).get('title') or 'EU'
    actor = 'UN' if adopted.strip().upper() == 'UN' else 'EU'
    acts = [{'title': a.get('title'), 'url': a.get('url')} for a in (regime.get('legal_acts') or {}).get('data', [])[:5]]
    spec = (regime.get('specification') or '').strip()
    return RelationEvent(
        source=SOURCE, source_id=f"{regime['id']}:{int(stamp)}", layer=layer, kind=kind, actor=actor,
        event_date=day, title=spec, target=target, stance='neutral', severity=severity,
        summary=re.sub(r'\s+', ' ', regime.get('notes') or '')[:500],
        url=(acts[0]['url'] if acts and acts[0].get('url') else 'https://www.sanctionsmap.eu'),
        payload={'regime_id': regime['id'], 'adopted_by': adopted, 'programme': regime.get('programme') or [],
                 'measure_families': families, 'measures': measures, 'legal_acts': acts,
                 'amended': day.isoformat()})


def collect(session, last_event: Optional[date], today: Optional[date] = None, sleep=time.sleep) -> CollectResult:
    today = today or datetime.utcnow().date()
    since = today - timedelta(days=BACKFILL_DAYS)       # la carte donne des états : on relit tout, les doublons sont ignorés
    data = fetch(session, URL, sleep=sleep, as_json=True)
    result = CollectResult(since=since)
    for regime in data.get('data') or []:
        result.scanned += 1
        event = event_of(regime, since)
        if event:
            result.events.append(event)
        else:
            result.skipped += 1
    return result
