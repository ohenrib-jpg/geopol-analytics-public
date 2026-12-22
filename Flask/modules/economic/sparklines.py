"""
Mini-courbes des cours (dashboard) : séances de clôture lues dans l'archive de prix quotidiens (`series_archive`, source
`prices:yfinance`, voir Flask/modules/archive/prices.py).

- La clôture BRUTE (`close`) : la clôture ajustée (`adj_close`) réécrit tout le passé d'un actif à chaque dividende ou
  fractionnement, ce n'est pas le cours que le lecteur a vu.
- Une séance sans clôture numérique est écartée, jamais remplacée (ni par la clôture ajustée, ni par la veille, ni par 0). Une
  clôture négative est valide (pétrole WTI, 20 avril 2020).
- La séance du jour (UTC) est marquée `partial` par l'archive : elle est réécrite au passage suivant, la courbe le dit.
- Moins de deux séances : pas de courbe (None), jamais une ligne plate inventée.
"""

import math
from datetime import timezone
from typing import Any, Dict, Iterable, List, Optional

DEFAULT_SESSIONS = 20
MAX_SESSIONS = 250


def _close(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def sparkline_from_rows(rows: Iterable[Dict[str, Any]], sessions: int = DEFAULT_SESSIONS) -> Optional[Dict[str, Any]]:
    """Mini-courbe à partir des lignes de l'archive ({'ts', 'granularity', 'value'}), ou None s'il y a moins de deux séances."""
    by_day: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        value = row.get('value') or {}
        close = _close(value.get('close'))
        ts = row.get('ts')
        if close is None or ts is None:
            continue
        day = (ts.astimezone(timezone.utc) if hasattr(ts, 'astimezone') else ts).date().isoformat()
        by_day[day] = {'d': day, 'c': close, 'partial': bool(value.get('partial'))}
    points: List[Dict[str, Any]] = [by_day[d] for d in sorted(by_day)][-max(2, int(sessions)):]
    if len(points) < 2:
        return None
    first, last = points[0]['c'], points[-1]['c']
    return {
        'points': points,
        'n': len(points),
        'last_day': points[-1]['d'],
        'partial_last': points[-1]['partial'],
        'change_pct': ((last / first) - 1) * 100 if first not in (0, 0.0) and first > 0 and last > 0 else None,
    }
