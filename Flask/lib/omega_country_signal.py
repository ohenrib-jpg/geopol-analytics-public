"""
Signal d'OMEGA par pays, archivé chaque jour (étude multi-blocs, addendum 103, P12 ; décision de l'auteur du 11/11/2026 :
archiver dès maintenant pour un test d'anticipation sur les chocs à venir).

Définition validée : par jour et par pays (ISO 3166-1), le nombre d'événements du graphe d'OMEGA dont le lieu est établi
dans ce pays, et la somme de leurs poids. Le pays d'un lieu est lu par `omega_zones.countries_named` : un événement sans
pays établi (zone de théâtre seule, mer, détroit, « Global ») n'est compté pour aucun pays (règle 8) ; il est compté à
part (`unlocated`). Le graphe est reconstruit plusieurs fois par jour : un événement (son identifiant) n'est compté qu'une
fois par jour, avec le plus grand poids vu ce jour-là.

Clés : `omega:country_signal:history` (un point par jour, le point du jour réécrit à chaque passage, 90 points), lue par
l'archive (`archive/sources.py`) ; `omega:country_signal:today` (identifiants du jour, état de travail).
"""

from datetime import datetime, timezone
from typing import Callable, Dict, Optional

HISTORY_KEY = 'omega:country_signal:history'
TODAY_KEY = 'omega:country_signal:today'
HISTORY_POINTS = 90
TTL = 7 * 86400


def record(graph: Dict, get: Callable[[str], Optional[object]], put: Callable[[str, object, int], None],
           now: Optional[datetime] = None, names: Optional[Dict[str, str]] = None) -> Dict:
    """Ajoute les événements du graphe au point du jour ; rend le point écrit."""
    from Flask.lib.omega_zones import countries_named
    day = (now or datetime.now(timezone.utc)).date().isoformat()
    today = get(TODAY_KEY)
    if not isinstance(today, dict) or today.get('date') != day:
        today = {'date': day, 'ids': {}, 'unlocated': []}
    unlocated = set(today.get('unlocated') or [])
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'event' or not node.get('id'):
            continue
        weight = node.get('value')
        weight = float(weight) if isinstance(weight, (int, float)) and not isinstance(weight, bool) else None
        countries = countries_named(node.get('location'), names)
        if not countries:
            unlocated.add(node['id'])
            continue
        for cc in countries:
            seen = today['ids'].setdefault(cc, {})
            previous = seen.get(node['id'])
            seen[node['id']] = weight if previous is None else max(previous, weight or previous)
    today['unlocated'] = sorted(unlocated)
    point = {
        'date': day,
        'countries': {cc: {'events': len(ids),
                           'weight': round(sum(w for w in ids.values() if w is not None), 4),
                           'unweighted': sum(1 for w in ids.values() if w is None)}
                      for cc, ids in sorted(today['ids'].items())},
        'unlocated': len(unlocated),
        'definition': 'addendum 103, P12 : événements du graphe dont le lieu est établi dans le pays, et leurs poids',
    }
    history = get(HISTORY_KEY)
    history = [p for p in history if isinstance(p, dict) and p.get('date') != day] if isinstance(history, list) else []
    history = (history + [point])[-HISTORY_POINTS:]
    put(TODAY_KEY, today, 2 * 86400)
    put(HISTORY_KEY, history, TTL)
    return point
