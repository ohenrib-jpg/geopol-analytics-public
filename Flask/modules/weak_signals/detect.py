"""
Flask/modules/weak_signals/detect.py
Lecture d'une série quotidienne : référence glissante, écart, niveau, persistance.

Règles (22.4) :
- référence = les `window_days` jours qui PRÉCÈDENT le jour lu (le jour lu et les jours exclus n'en font jamais partie) ;
- moins de `min_n` valeurs de référence : « base en constitution », jamais un écart ;
- surveiller : |z| ≥ 2,5 sur le dernier relevé ;
- actif : |z| ≥ 3,5 sur au moins 2 des 3 derniers relevés, tous du même sens ;
- extrême : actif et |z| ≥ 5 sur l'un de ces relevés.
"""

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from Flask.modules.weak_signals import stats

WINDOW_DAYS = 28
MIN_N = 14
WATCH_Z = 2.5
ACTIVE_Z = 3.5
EXTREME_Z = 5.0
PERSIST_OF = 3
PERSIST_MIN = 2

BUILDING = 'building'
NO_DISPERSION = 'no_dispersion'
NO_VALUE = 'no_value'
LOW_LEVEL = 'low_level'        # effectif trop faible pour que l'écart ait un sens (un navire de plus ou de moins)
OK = 'ok'


@dataclass(frozen=True)
class Reading:
    day: date
    status: str
    raw: Optional[float] = None
    value: Optional[float] = None            # valeur après transformation (log1p d'un comptage, par exemple)
    z: Optional[float] = None
    percentile: Optional[float] = None
    ref: Optional[stats.Reference] = None
    n: int = 0                               # valeurs de référence disponibles
    needed: int = MIN_N


def window_values(series: Dict[date, Optional[float]], day: date, window_days: int = WINDOW_DAYS,
                  exclude: Iterable[date] = ()) -> Tuple[List[float], Optional[date], Optional[date]]:
    """Valeurs finies des `window_days` jours qui précèdent `day` (jours exclus écartés), et premier/dernier jour retenus."""
    skipped = set(exclude)
    kept = [(d, v) for d, v in series.items()
            if day - timedelta(days=window_days) <= d < day and d not in skipped]
    kept = [(d, v) for d, v in kept if stats.finite([v])]
    kept.sort(key=lambda item: item[0])
    return [float(v) for _, v in kept], (kept[0][0] if kept else None), (kept[-1][0] if kept else None)


def read_day(series: Dict[date, Optional[float]], day: date, *, window_days: int = WINDOW_DAYS, min_n: int = MIN_N,
             transform: Optional[Callable[[float], Optional[float]]] = None, floor_rel: float = stats.FLOOR_REL_DEFAULT,
             floor_abs: float = 0.0, exclude: Iterable[date] = (), min_level: Optional[float] = None) -> Reading:
    """Écart de la valeur de `day` à la référence des jours précédents. `transform` s'applique à la valeur ET à la référence.
    `min_level` : médiane de référence (dans l'unité d'origine) sous laquelle aucun écart n'est calculé."""
    apply = transform or (lambda v: v)
    mapped: Dict[date, Optional[float]] = {}
    for d, v in series.items():
        mapped[d] = apply(v) if stats.finite([v]) else None
    raw = series.get(day)
    value = mapped.get(day)
    if value is None or not stats.finite([value]):
        return Reading(day=day, status=NO_VALUE, raw=raw if stats.finite([raw]) else None, needed=min_n)
    sample, start, end = window_values(mapped, day, window_days, exclude)
    if len(sample) < min_n:
        return Reading(day=day, status=BUILDING, raw=raw, value=value, n=len(sample), needed=min_n)
    ref = stats.reference(sample, floor_rel=floor_rel, floor_abs=floor_abs, start=start, end=end)
    if min_level is not None:
        raw_sample, _, _ = window_values(series, day, window_days, exclude)
        if len(raw_sample) < min_n or stats.median(raw_sample) < min_level:
            return Reading(day=day, status=LOW_LEVEL, raw=raw, value=value, ref=ref, n=len(sample), needed=min_n)
    z = stats.robust_z(value, ref)
    if z is None:
        return Reading(day=day, status=NO_DISPERSION, raw=raw, value=value, ref=ref, n=len(sample), needed=min_n)
    return Reading(day=day, status=OK, raw=raw, value=value, z=z, percentile=stats.percentile_rank(value, sample),
                   ref=ref, n=len(sample), needed=min_n)


@dataclass(frozen=True)
class Classification:
    level: str                     # 'none' | 'watch' | 'active' | 'extreme'
    direction: Optional[str]       # 'up' | 'down' | None
    persistence: Tuple[int, int]   # (relevés au-dessus du seuil actif, relevés lus) sur les derniers
    latest_z: Optional[float]


def classify(zs: Sequence[Optional[float]]) -> Classification:
    """Niveau d'après les écarts des derniers relevés quotidiens, du plus ancien au plus récent (None = relevé sans écart)."""
    last = list(zs)[-PERSIST_OF:]
    latest = last[-1] if last else None
    read = [z for z in last if z is not None and math.isfinite(z)]
    strong = [z for z in read if abs(z) >= ACTIVE_Z]
    persistence = (len(strong), len(read))
    if latest is None or not math.isfinite(latest):
        return Classification('none', None, persistence, None)
    if len(strong) >= PERSIST_MIN and (all(z > 0 for z in strong) or all(z < 0 for z in strong)):
        level = 'extreme' if any(abs(z) >= EXTREME_Z for z in strong) else 'active'
        return Classification(level, 'up' if strong[-1] > 0 else 'down', persistence, latest)
    if abs(latest) >= WATCH_Z:
        return Classification('watch', 'up' if latest > 0 else 'down', persistence, latest)
    return Classification('none', None, persistence, latest)


def detect(series: Dict[date, Optional[float]], day: date, **kwargs) -> Tuple[Reading, Classification]:
    """Lecture du jour et niveau, la persistance étant jugée sur les écarts des PERSIST_OF derniers jours (chacun contre sa
    propre référence glissante)."""
    readings = [read_day(series, day - timedelta(days=back), **kwargs) for back in range(PERSIST_OF - 1, -1, -1)]
    return readings[-1], classify([r.z for r in readings])
