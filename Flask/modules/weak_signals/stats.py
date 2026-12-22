"""
Flask/modules/weak_signals/stats.py
Statistiques de référence, en fonctions pures (aucune base, aucun réseau).

- Écart robuste : z = 0,6745 · (x − médiane) / MAD. Le facteur 0,6745 = Φ⁻¹(3/4) rend le z comparable à un écart-type pour une
  loi normale (MAD = 0,6745 · σ) sans que les valeurs extrêmes de la référence le déforment.
- Plancher de la MAD : une série presque constante a une MAD nulle ou minuscule, et le moindre écart donnerait un z géant.
  MAD effective = max(MAD, plancher relatif × |médiane|, plancher absolu). Sans dispersion mesurable, le z n'est pas défini (None).
- Rang percentile empirique : part de la référence strictement inférieure + moitié des égalités.
- Écart de corrélation : différence des atanh(ρ) de deux échantillons INDÉPENDANTS, divisée par son erreur-type de Fisher.
"""

import math
import statistics
from dataclasses import dataclass
from datetime import date
from typing import Optional, Sequence

Z_FACTOR = 0.6744897501960817           # Φ⁻¹(3/4) : MAD = Z_FACTOR · σ pour une loi normale
FLOOR_REL_DEFAULT = 0.01
R_CLAMP = 0.999999                      # atanh(±1) est infini


@dataclass(frozen=True)
class Reference:
    """Référence statistique d'une série : de quoi refaire le calcul."""
    n: int
    median: float
    mad: float
    mad_effective: float
    floored: bool
    start: Optional[date] = None
    end: Optional[date] = None

    def as_dict(self) -> dict:
        return {'method': 'median_mad', 'n': self.n, 'median': self.median, 'mad': self.mad,
                'mad_effective': self.mad_effective, 'floored': self.floored,
                'start': self.start.isoformat() if self.start else None, 'end': self.end.isoformat() if self.end else None}


def finite(values) -> list:
    """Les valeurs numériques finies (ni None, ni NaN, ni infini, ni booléen)."""
    return [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]


def median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def mad(values: Sequence[float], center: Optional[float] = None) -> float:
    """Écart absolu médian autour de `center` (la médiane par défaut)."""
    c = median(values) if center is None else center
    return float(statistics.median(abs(v - c) for v in values))


def reference(values: Sequence[float], floor_rel: float = FLOOR_REL_DEFAULT, floor_abs: float = 0.0,
              start: Optional[date] = None, end: Optional[date] = None) -> Optional[Reference]:
    """Médiane, MAD et MAD effective d'un échantillon de référence ; None si l'échantillon est vide."""
    sample = finite(values)
    if not sample:
        return None
    med = median(sample)
    dispersion = mad(sample, med)
    effective = max(dispersion, floor_rel * abs(med), floor_abs)
    return Reference(n=len(sample), median=med, mad=dispersion, mad_effective=effective,
                     floored=effective > dispersion, start=start, end=end)


def robust_z(x: float, ref: Reference) -> Optional[float]:
    """Écart robuste de `x` à la référence ; None si `x` n'est pas fini ou si la référence n'a aucune dispersion."""
    if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x):
        return None
    if ref.mad_effective <= 0:
        return None
    return Z_FACTOR * (x - ref.median) / ref.mad_effective


def percentile_rank(x: float, values: Sequence[float]) -> Optional[float]:
    """Rang percentile empirique de `x` dans `values` (0 à 100) : (nombre strictement inférieur + moitié des égalités) / n."""
    sample = finite(values)
    if not sample or not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x):
        return None
    below = sum(1 for v in sample if v < x)
    equal = sum(1 for v in sample if v == x)
    return 100.0 * (below + 0.5 * equal) / len(sample)


def fisher_z_difference(r_recent: float, n_recent: int, r_ref: float, n_ref: int) -> Optional[float]:
    """Écart entre deux corrélations de deux échantillons INDÉPENDANTS (fenêtres disjointes) :
    (atanh r₁ − atanh r₂) / √(1/(n₁−3) + 1/(n₂−3)). None si un effectif est ≤ 3 ou une corrélation n'est pas finie."""
    for r in (r_recent, r_ref):
        if not isinstance(r, (int, float)) or isinstance(r, bool) or not math.isfinite(r):
            return None
    if n_recent <= 3 or n_ref <= 3:
        return None
    clamp = lambda r: max(-R_CLAMP, min(R_CLAMP, r))      # noqa: E731
    se = math.sqrt(1.0 / (n_recent - 3) + 1.0 / (n_ref - 3))
    return (math.atanh(clamp(r_recent)) - math.atanh(clamp(r_ref))) / se


def log1p_count(x) -> Optional[float]:
    """log(1 + x) d'un comptage ; None pour une valeur négative ou non finie."""
    if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0:
        return None
    return math.log1p(x)
