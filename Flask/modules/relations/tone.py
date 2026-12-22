"""
Flask/modules/relations/tone.py
Ton GDELT des fichiers ouverts, lu dans les agrégats journaliers du module (`relation_daily`).

C'est la seule source de ton du système : `mode=artlist` de l'API de documents n'en porte pas. Les lecteurs (pont Maslow, ...)
passent par `open_files_tone` et ne reconstruisent rien.

Ce que mesure le ton : la moyenne, pondérée par les événements, du `AvgTone` des événements entre pays-clés (acteur 1 ≠ acteur 2,
tous deux dans `scope.KEY_COUNTRIES`), un événement n'étant compté qu'une fois par jour (article, couple, famille de faits). Le ton
d'un pays est celui des événements où il est acteur OU cible face à un autre pays-clé. Ce n'est ni un ton « intérieur » (les
événements d'un pays avec lui-même sont écartés par l'agrégation) ni un ton de conflit (les quatre classes d'événements sont
agrégées ensemble).

Jours retenus : ceux de la fenêtre dont la couverture des fichiers atteint 90 % et dont l'empreinte de périmètre est l'actuelle
(`gdelt_runner.is_valid_day`). Aucun jour valide, ou aucun événement : ton ABSENT (None) et sa raison, jamais 0.
"""

from datetime import datetime, timedelta
from typing import Dict, Optional

from Flask.modules.relations.gdelt_runner import is_valid_day

SOURCE = 'gdelt_open_files:relation_daily'
DEFAULT_DAYS = 7


def open_files_tone(store, now: Optional[datetime] = None, days: int = DEFAULT_DAYS,
                    signature: Optional[str] = None) -> dict:
    """Ton moyen et ton par pays sur les `days` derniers jours (jour courant compris), ou son absence expliquée."""
    now = now or datetime.utcnow()
    today = now.date()
    since = today - timedelta(days=days - 1)
    base = {'source': SOURCE, 'days_expected': days, 'window': {'from': since.isoformat(), 'to': today.isoformat()}}
    try:
        coverage = store.coverage(since)
        valid = {row['day'] if isinstance(row['day'], str) else row['day'].isoformat()
                 for row in coverage if is_valid_day(row, signature)}
        rows = [r for r in store.window(since, today)
                if (r['day'] if isinstance(r['day'], str) else r['day'].isoformat()) in valid] if valid else []
    except Exception as exc:
        return dict(base, success=False, error=f'{type(exc).__name__}: {exc}'[:200], avg_tone=None)

    total_n, total_tone = 0, 0.0
    per_country: Dict[str, list] = {}
    for r in rows:
        n = int(r['n_events'] or 0)
        if n <= 0:
            continue
        tone_sum = float(r['tone_sum'])
        total_n += n
        total_tone += tone_sum
        for country in (r['actor'], r['target']):
            acc = per_country.setdefault(country, [0, 0.0])
            acc[0] += n
            acc[1] += tone_sum

    out = dict(base, success=True, days_used=len(valid), n_events=total_n, avg_tone=None, by_country={}, reason=None)
    if not valid:
        out['reason'] = 'aucun jour valide dans la fenêtre (couverture des fichiers < 90 % ou périmètre différent)'
        return out
    if total_n == 0:
        out['reason'] = 'aucun événement dans les jours valides'
        return out
    out['avg_tone'] = round(total_tone / total_n, 4)
    out['by_country'] = {c: {'avg_tone': round(t / n, 4), 'n_events': n} for c, (n, t) in sorted(per_country.items())}
    return out
