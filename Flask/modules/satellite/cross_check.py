"""
Contrôle croisé des points chauds FIRMS et Sentinel-3 SLSTR (audit satellite de décembre 2026, 0.6).

Deux sources indépendantes :
- NASA FIRMS : VIIRS de NOAA-20 et NOAA-21, pixel de 375 m, passages vers 01:30 et 13:30 heure locale ;
- EUMETView : SLSTR de Sentinel-3A et 3B, pixel de 1 km, passages vers 10:00 et 22:00 heure locale.

Sur les 24 dernières heures de chaque source, dans les cellules de 0,5° de la grille FIRMS, on compte :
- la part des détections SLSTR situées dans une cellule où FIRMS a au moins une détection retenue ;
- la part des détections FIRMS retenues situées dans une cellule où SLSTR a au moins une détection ;
- les cellules vues par les deux sources, par FIRMS seul, par SLSTR seul.

Toutes les cellules comptent, avant le plafond d'affichage de la grille. Les détections FIRMS retenues sont celles de la
grille : celles de confiance faible en sont écartées. Toutes les détections SLSTR comptent : leur confiance n'est pas
documentée (audit, § 16.2).

Lecture : ce n'est pas un taux d'erreur. Les heures de passage et les seuils de détection diffèrent, et un feu bref ou
petit peut n'être vu que d'un seul instrument. Aucun seuil ne juge une part bonne ou mauvaise : c'est la série qui dira
ce qui est habituel. Le contrôle compare la même cellule, sans ses voisines : un feu à cheval sur deux cellules peut y
compter comme non vu.

Une source en échec rend le contrôle absent, avec sa raison. Une source incomplète le rend partiel, et la raison est
donnée : un satellite en échec, ou le plafond de détections atteint. Sans dépendance à Flask, Celery ni Redis (testé
seul).
"""

from collections import Counter
from typing import Iterable, Optional

from .firms_grid import CELL_DEG, LOW, cell_key, confidence_class, detection_position

METHOD = ("cellules de 0,5° de la grille FIRMS ; une détection est dans une cellule de l'autre source si la même "
          "cellule contient au moins une détection de l'autre source sur ses 24 dernières heures (sans les cellules "
          "voisines) ; FIRMS : détections retenues par la grille (confiance faible écartée) ; SLSTR : toutes les "
          "détections ; aucun seuil de verdict")


def _share(part: int, whole: int) -> Optional[float]:
    return round(part / whole, 3) if whole else None


def _cells(features: Iterable[dict], cell_deg: float, keep) -> tuple:
    """Nombre de détections par cellule, et par satellite, pour les détections que `keep` retient."""
    cells, by_satellite = Counter(), Counter()
    for f in features or []:
        if not isinstance(f, dict):
            continue
        pos = detection_position(f)
        if pos is None or not keep(f):
            continue
        cells[cell_key(pos[0], pos[1], cell_deg)] += 1
        by_satellite[(f.get('properties') or {}).get('satellite') or 'inconnu'] += 1
    return cells, by_satellite


def _firms_kept(f: dict) -> bool:
    return confidence_class((f.get('properties') or {}).get('confidence')) != LOW


def cross_check(firms_features: Iterable[dict], firms_sources: Optional[dict], firms_window: Optional[dict],
                slstr: Optional[dict], cell_deg: float = CELL_DEG) -> dict:
    """Contrôle croisé FIRMS / SLSTR.

    Args:
        firms_features: détections FIRMS brutes de la grille (GeoJSON) ;
        firms_sources: statut de chaque source FIRMS (`metadata.sources` de FIRMSService) ;
        firms_window: {'window_start', 'window_end', 'window_hours'} de FIRMS ;
        slstr: réponse de `EUMETViewFRPService.get_hotspots('slstr', monde, 24, empty_is_failure=True)`.

    Returns:
        {'success', 'error', 'partial', 'incomplete', 'method', 'cell_deg', 'firms', 'slstr',
         'slstr_in_firms_cells', 'firms_in_slstr_cells', 'cells'} ; en échec, aucune part (absente, pas zéro).
    """
    out = {'success': False, 'error': None, 'partial': False, 'incomplete': [], 'method': METHOD, 'cell_deg': cell_deg}
    if not isinstance(slstr, dict) or not slstr.get('success'):
        out['error'] = 'SLSTR en échec : ' + str((slstr or {}).get('error') or 'réponse illisible')
        return out
    firms_cells, firms_sats = _cells(firms_features, cell_deg, _firms_kept)
    slstr_cells, slstr_sats = _cells(slstr.get('features'), cell_deg, lambda f: True)
    n_firms, n_slstr = sum(firms_cells.values()), sum(slstr_cells.values())
    if not n_firms:
        out['error'] = 'aucune détection FIRMS retenue sur le monde en 24 h : rien à comparer'
        return out
    if not n_slstr:
        out['error'] = 'aucune détection SLSTR lisible sur le monde en 24 h : rien à comparer'
        return out

    for st in (firms_sources or {}).values():
        if not (st or {}).get('success'):
            out['incomplete'].append(f"FIRMS {st.get('satellite') or '?'} en échec ({st.get('error') or 'raison inconnue'})")
    smeta = slstr.get('metadata') or {}
    for st in (smeta.get('satellites') or {}).values():
        if not st.get('success'):
            out['incomplete'].append(f"SLSTR {st.get('satellite') or '?'} en échec ({st.get('error') or 'raison inconnue'})")
        elif st.get('truncated'):
            out['incomplete'].append(f"SLSTR {st.get('satellite') or '?'} : plafond de détections atteint "
                                     f"(granules depuis {st.get('granules_since') or 'date inconnue'})")

    slstr_in = sum(n for k, n in slstr_cells.items() if k in firms_cells)
    firms_in = sum(n for k, n in firms_cells.items() if k in slstr_cells)
    both = sum(1 for k in firms_cells if k in slstr_cells)
    window = firms_window or {}
    out.update({
        'success': True,
        'partial': bool(out['incomplete']),
        'firms': {'detections': n_firms, 'cells': len(firms_cells), 'satellites': dict(firms_sats),
                  'window_start': window.get('window_start'), 'window_end': window.get('window_end')},
        'slstr': {'detections': n_slstr, 'cells': len(slstr_cells), 'satellites': dict(slstr_sats),
                  'window_start': smeta.get('window_start'), 'window_end': smeta.get('window_end')},
        'slstr_in_firms_cells': {'count': slstr_in, 'share': _share(slstr_in, n_slstr)},
        'firms_in_slstr_cells': {'count': firms_in, 'share': _share(firms_in, n_firms)},
        'cells': {'both': both, 'firms_only': len(firms_cells) - both, 'slstr_only': len(slstr_cells) - both},
    })
    return out
