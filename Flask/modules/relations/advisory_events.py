"""
Flask/modules/relations/advisory_events.py
Changements d'avis aux voyageurs (lot 6a) -> événements de relation datés (couche `travel`, nature `advisory`), dans
la même table que les mesures d'État : un avis relevé par le Canada à l'égard des États-Unis s'y lit à côté des droits de
douane américains, et sert de famille de corroboration au détecteur de bascule.

Source : l'historique quotidien `travel_advisories` (table PostgreSQL `indicator_timeseries`, alimentée par
`travel_advisory_connector.refresh`). Chaque couple de relevés consécutifs est comparé ; les événements portent la date du
second relevé. Rejouer l'historique entier ne crée aucun doublon (clé d'unicité), donc l'enregistrement est rejoué à
chaque relevé quotidien, sans mémoire propre : il se rattrape tout seul après une panne.

Choix :
- acteur = l'émetteur (US, CA, GB, DE, NL), cible = le pays visé ;
- un trou de plus de 5 jours dans l'historique n'est pas comparé : la date du changement serait fausse ;
- sens : relèvement du niveau national ou d'une consigne partielle = durcit, abaissement = assouplit (la France qui ne
  classe plus un pays en rouge, `lapsed`, assouplit sans dire de combien) ; un rappel chinois qui sort de sa fenêtre d'un an
  ne produit aucun événement (voir `diff_snapshots`) ;
- intensité : le plus haut des deux niveaux nationaux (lever un « niveau 4 » est aussi grave que le poser) ; consigne
  partielle : 2 si relevée, 1 si abaissée.
"""

import logging
from datetime import date, datetime
from typing import Iterable, List, Optional

from Flask.modules.game_theory.travel_advisory_connector import HISTORY_NAME, diff_snapshots
from Flask.modules.relations.model import LAYER_TRAVEL, RelationEvent

logger = logging.getLogger(__name__)

SOURCE = 'travel_advisory'
MAX_GAP_DAYS = 5
HISTORY_DAYS = 60

_UP = ('escalation', 'regional_up')


def _event(change: dict, baseline: str, day: str) -> RelationEvent:
    issuer, country = change['issuer'], change['country']
    before, after, kind = change['from'], change['to'], change['kind']
    tighten = kind in _UP
    if kind == 'lapsed':
        # La France ne classe plus le pays « formellement déconseillé » ; son niveau actuel n'est pas lisible (rouge seulement)
        severity = before
        title = f"Avis aux voyageurs {issuer} sur {country} : n'est plus formellement déconseillé"
        summary = (f"Le pays n'est plus classé au niveau {before} (formellement déconseillé) ; le niveau actuel n'est pas "
                   f"lisible (seul le rouge se lit). Changement relevé entre les instantanés du {baseline} et du {day}.")
    elif kind in ('escalation', 'easing'):
        severity = max(before, after)
        title = f"Avis aux voyageurs {issuer} sur {country} : niveau {before} → {after}"
        partial = ' (consigne limitée à certaines régions)' if change['partial_to'] else ''
        summary = (f"Le niveau passe de {before} à {after} sur l'échelle commune de 1 à 4{partial}. "
                   f"Changement relevé entre les instantanés du {baseline} et du {day}.")
    else:
        severity = 2 if tighten else 1
        title = f"Avis aux voyageurs {issuer} sur {country} : consigne partielle {'relevée' if tighten else 'abaissée'}"
        partial = ' (consigne limitée à certaines régions)' if change['partial_to'] else ''
        summary = (f"Le niveau passe de {before} à {after} sur l'échelle commune de 1 à 4{partial}. "
                   f"Changement relevé entre les instantanés du {baseline} et du {day}.")
    return RelationEvent(
        source=SOURCE, source_id=f'{issuer}:{country}:{day}:{before}>{after}:{int(change["partial_from"])}{int(change["partial_to"])}',
        layer=LAYER_TRAVEL, kind='advisory', actor=issuer, target=country, event_date=date.fromisoformat(day),
        stance='tighten' if tighten else 'ease', severity=severity, title=title, summary=summary,
        payload={'issuer': issuer, 'country': country, 'from': before, 'to': after, 'partial_from': change['partial_from'],
                 'partial_to': change['partial_to'], 'change': kind, 'baseline_date': baseline})


def events_from_snapshots(snapshots: Iterable[dict], max_gap_days: int = MAX_GAP_DAYS) -> List[RelationEvent]:
    """Événements entre relevés consécutifs (instantanés au format de `compact_snapshot`)."""
    snaps = sorted((s for s in snapshots if isinstance(s, dict) and s.get('date')), key=lambda s: s['date'])
    out: List[RelationEvent] = []
    for old, new in zip(snaps, snaps[1:]):
        try:
            gap = (datetime.strptime(new['date'], '%Y-%m-%d') - datetime.strptime(old['date'], '%Y-%m-%d')).days
        except ValueError:
            continue
        if gap <= 0 or gap > max_gap_days:
            continue
        out.extend(_event(c, old['date'], new['date']) for c in diff_snapshots(old, new))
    return out


def record(store=None, history: Optional[list] = None) -> dict:
    """Relit l'historique des avis et enregistre les événements nouveaux. N'élève pas d'exception : appelée après le
    relevé quotidien, elle ne doit jamais le faire échouer."""
    try:
        if history is None:
            from Flask.utils.redis_cache import get_indicator_history
            history = [h.get('value') for h in (get_indicator_history(HISTORY_NAME, HISTORY_DAYS, 200) or [])
                       if isinstance(h, dict)]
        if store is None:
            from Flask.modules.relations.store import PgStore
            store = PgStore()
        events = events_from_snapshots(history)
        new = store.insert_many(events)
        return {'success': True, 'snapshots': len(history), 'events': len(events), 'new': new}
    except Exception as exc:
        logger.warning('[RELATIONS] avis aux voyageurs non enregistrés : %s', exc)
        return {'success': False, 'error': f'{type(exc).__name__}: {exc}'[:200]}
