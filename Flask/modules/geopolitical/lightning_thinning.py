"""
Réduction des frappes de foudre servies à /map (audit /map, A7 / C13).

Constat (mesuré le 6 octobre 2026) : /api/lightning/geojson renvoyait 36 603 frappes en 14 Mo (383 octets chacune, dont un
champ `description` HTML par frappe), que la 2D transformait en autant de marqueurs avec leur popup et que la 3D transformait
en autant de maillages. Toutes avaient moins de 30 minutes (Blitzortung ne sert pas davantage, même avec max_age_minutes=180) :
un échantillonnage « par âge » n'apporte rien ; c'est la DENSITÉ qui sature (un orage = des milliers de points superposés).

Deux réductions, demandées par le client (`compact`, `max_features`) :
  - compact : seuls les champs lus par la carte (l'âge, le signal, les stations, l'horodatage) ; plus de HTML par frappe ;
  - max_features : plafond de DENSITÉ par cellule de 0,1° (≈ 11 km), le plus grand possible sous le total demandé, les
    frappes les plus récentes puis les plus fortes d'abord — la couverture géographique est conservée, seuls les doublons
    visuels d'un même orage tombent.
Sans paramètre, la réponse est inchangée (autres lecteurs, API publique).
"""

from typing import Dict, List, Optional, Tuple

CELL_DEG = 0.1
KEEP_PROPS = ('age_minutes', 'signal_strength', 'signal_category', 'station_count', 'polarity')
COORD_DECIMALS = 3        # ≈ 110 m : bien en deçà de la précision d'une localisation par temps d'arrivée


def _age(f: dict) -> float:
    try:
        return float((f.get('properties') or {}).get('age_minutes'))
    except (TypeError, ValueError):
        return 999.0


def _signal(f: dict) -> float:
    try:
        return float((f.get('properties') or {}).get('signal_strength'))
    except (TypeError, ValueError):
        return 0.0


def _cell(f: dict) -> Optional[Tuple[int, int]]:
    try:
        lon, lat = f['geometry']['coordinates'][:2]
        return (int((float(lat) + 90.0) // CELL_DEG), int((float(lon) + 180.0) // CELL_DEG))
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def compact_feature(f: dict) -> dict:
    """La frappe sans ses champs lourds (HTML de description, identifiant, région, horodatage long) et à 3 décimales."""
    props = f.get('properties') or {}
    geom = f.get('geometry') or {}
    try:
        coords = [round(float(c), COORD_DECIMALS) for c in geom.get('coordinates', [])[:2]]
        geom = {'type': geom.get('type', 'Point'), 'coordinates': coords}
    except (TypeError, ValueError):
        pass
    return {'type': 'Feature', 'geometry': geom, 'properties': {k: props[k] for k in KEEP_PROPS if k in props}}


def thin_strikes(features: List[dict], max_features: Optional[int]) -> Tuple[List[dict], Dict]:
    """(frappes retenues, métadonnées). Plafond de densité par cellule de 0,1° sous `max_features` au total."""
    total = len(features)
    if not max_features or total <= max_features:
        return features, {'total': total, 'kept': total, 'per_cell_cap': None}
    ordered = sorted(features, key=lambda f: (_age(f), -_signal(f)))          # récentes d'abord, puis fortes
    seen: Dict[Tuple[int, int], int] = {}
    ranks = []
    for f in ordered:
        c = _cell(f)
        r = seen.get(c, 0)
        seen[c] = r + 1
        ranks.append(r)
    # histogramme des rangs : combien de frappes survivent pour un plafond k par cellule
    hist: Dict[int, int] = {}
    for r in ranks:
        hist[r] = hist.get(r, 0) + 1
    cap, kept = 0, 0
    while kept + hist.get(cap, 0) <= max_features and cap in hist:
        kept += hist[cap]
        cap += 1
    out = [f for f, r in zip(ordered, ranks) if r < cap]
    for f, r in zip(ordered, ranks):                                           # budget restant : le rang suivant, récentes d'abord
        if len(out) >= max_features:
            break
        if r == cap:
            out.append(f)
    return out, {'total': total, 'kept': len(out), 'per_cell_cap': cap}
