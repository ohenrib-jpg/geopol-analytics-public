"""
Périodes de l'Archiviste : les cycles séculaires de Peter Turchin.

Sources :
- P. Turchin et S. A. Nefedov, *Secular Cycles*, Princeton University Press, 2009
  (table des matières : chaque cycle et chacune de ses phases, datés) ;
- P. Turchin, *Ages of Discord. A Structural-Demographic Analysis of American History*,
  Beresta Books, 2016 (États-Unis : premier cycle 1780-1930, cycle actuel depuis 1930 ;
  phase désintégrative ouverte dans les années 1850, retournement des années 1970 ;
  pics d'instabilité du cycle « pères et fils » vers 1870, 1920 et 1970).

Un cycle séculaire enchaîne une tendance intégrative (expansion, puis stagflation) et
une tendance désintégrative (crise, souvent effondrement de l'État, puis dépression ou
intercycle). Chaque cycle est une période, et chacune de ses phases aussi.

Chine : le cycle dynastique (Mandat du Ciel) — ascension, prospérité, déclin, chute,
renouvellement. Chaque dynastie est une période ; ses étapes ne sont pas datées.

Les époques que ces travaux ne datent pas restent accessibles par « Toutes époques ».
"""

from datetime import date
from typing import Dict, Optional, Tuple

EARLIEST_YEAR = -3000           # « Toutes époques »

_PHASE_LABELS = {
    'expansion': 'Expansion',
    'stagflation': 'Stagflation',
    'crise': 'Crise',
    'depression': 'Dépression',
    'integrative': 'Phase intégrative',
    'desintegrative': 'Phase désintégrative',
}

_SECULAR = 'Turchin et Nefedov, Secular Cycles (2009)'
_DISCORD = 'Turchin, Ages of Discord (2016)'
_DYNASTIC = 'Cycle dynastique chinois (Mandat du Ciel)'

# (clé de société, société, clé de cycle, nom du cycle, début, fin (None : en cours),
#  phases [(phase, début, fin)], référence, note)
CYCLES = [
    ('chine', 'Chine', 'xia', 'Dynastie Xia', -2200, -1700, [], _DYNASTIC,
     'Première dynastie mythique, origine de la civilisation.'),
    ('chine', 'Chine', 'shang', 'Dynastie Shang', -1700, -1100, [], _DYNASTIC,
     "Début de l'âge du bronze, royaume dirigé par un souverain semi-divin."),
    ('chine', 'Chine', 'zhou', 'Dynastie Zhou', -1100, -221, [], _DYNASTIC,
     'Système féodal, période des Printemps et Automnes.'),
    ('chine', 'Chine', 'qin', 'Dynastie Qin', -221, -207, [], _DYNASTIC,
     'Unification de la Chine, début de la Grande Muraille.'),
    ('chine', 'Chine', 'han', 'Dynastie Han', -206, 220, [], _DYNASTIC,
     "Adoption du confucianisme, expansion de l'empire."),
    ('chine', 'Chine', 'tang', 'Dynastie Tang', 618, 907, [], _DYNASTIC,
     'Âge d’or culturel, prospérité économique.'),
    ('chine', 'Chine', 'song', 'Dynastie Song', 960, 1279, [], _DYNASTIC,
     'Innovations technologiques, division entre dynasties.'),
    ('chine', 'Chine', 'ming', 'Dynastie Ming', 1368, 1644, [], _DYNASTIC,
     'Rétablissement de la culture chinoise, voyages de Zheng He.'),
    ('chine', 'Chine', 'qing', 'Dynastie Qing', 1644, 1912, [], _DYNASTIC,
     'Dernière dynastie impériale, déclin face aux puissances occidentales.'),
    ('rome', 'Rome', 'republicain', 'Cycle républicain', -350, -30,
     [('expansion', -350, -180), ('stagflation', -180, -130), ('crise', -130, -30)],
     f'{_SECULAR}, ch. 6', "Une expansion d'une longueur inhabituelle ; crise de la fin de la République."),
    ('rome', 'Rome', 'principat', 'Cycle du Principat', -30, 285,
     [('expansion', -27, 96), ('stagflation', 96, 165), ('crise', 165, 197), ('depression', 197, 285)],
     f'{_SECULAR}, ch. 7', ''),
    ('angleterre', 'Angleterre', 'plantagenet', 'Cycle Plantagenêt', 1150, 1485,
     [('expansion', 1150, 1260), ('stagflation', 1260, 1315), ('crise', 1315, 1400), ('depression', 1400, 1485)],
     f'{_SECULAR}, ch. 2', ''),
    ('angleterre', 'Angleterre', 'tudor_stuart', 'Cycle Tudor-Stuart', 1485, 1730,
     [('expansion', 1485, 1580), ('stagflation', 1580, 1640), ('crise', 1640, 1660), ('depression', 1660, 1730)],
     f'{_SECULAR}, ch. 3', ''),
    ('france', 'France', 'capetien', 'Cycle capétien', 1150, 1450,
     [('expansion', 1150, 1250), ('stagflation', 1250, 1315), ('crise', 1315, 1365), ('depression', 1365, 1450)],
     f'{_SECULAR}, ch. 4', '« Un cycle multiséculaire presque parfait ».'),
    ('france', 'France', 'valois', 'Cycle Valois', 1450, 1660,
     [('expansion', 1450, 1520), ('stagflation', 1520, 1570), ('crise', 1570, 1600), ('depression', 1600, 1660)],
     f'{_SECULAR}, ch. 5', 'Prise du pouvoir personnel par Louis XIV en 1661.'),
    ('russie', 'Russie', 'moscovite', 'Cycle moscovite', 1460, 1620,
     [('expansion', 1460, 1530), ('stagflation', 1530, 1565), ('crise', 1565, 1615)],
     f'{_SECULAR}, ch. 8', ''),
    ('russie', 'Russie', 'romanov', 'Cycle Romanov', 1620, 1922,
     [('expansion', 1620, 1800), ('stagflation', 1800, 1905), ('crise', 1905, 1922)],
     f'{_SECULAR}, ch. 9', ''),
    ('etats_unis', 'États-Unis', 'premier', 'Premier cycle', 1780, 1930,
     [('integrative', 1780, 1850), ('desintegrative', 1850, 1930)],
     f'{_DISCORD}, partie III',
     "« Ère des bons sentiments » vers 1820 ; effondrement du consensus des élites dans les "
     "années 1850 ; pics d'instabilité vers 1870 et 1920."),
    ('etats_unis', 'États-Unis', 'actuel', 'Cycle actuel', 1930, None,
     [('integrative', 1930, 1970), ('desintegrative', 1970, None)],
     f'{_DISCORD}, partie IV',
     "Retournement des années 1970 ; pic d'instabilité vers 1970, le suivant attendu vers 2020."),
]

# Anciennes périodes par décennies : encore reconnues (mémoires et appels existants),
# plus proposées dans l'interface
LEGACY_PERIODS = {
    '1900-1920': {'name': 'Guerres mondiales I', 'start': 1900, 'end': 1920},
    '1920-1940': {'name': 'Entre-deux-guerres', 'start': 1920, 'end': 1940},
    '1940-1970': {'name': 'Guerre Froide début', 'start': 1940, 'end': 1970},
    '1970-1980': {'name': 'Crises pétrolières', 'start': 1970, 'end': 1980},
    '1980-1990': {'name': 'Fin Guerre Froide', 'start': 1980, 'end': 1990},
    '1990-2000': {'name': 'Mondialisation', 'start': 1990, 'end': 2000},
    '2000-2010': {'name': 'Terrorisme et crise', 'start': 2000, 'end': 2010},
    '2010-2020': {'name': 'Réseaux sociaux', 'start': 2010, 'end': 2020},
}


def current_year() -> int:
    return date.today().year


def format_year(year: int) -> str:
    return f'{-year} av. J.-C.' if year < 0 else str(year)


def _span(start: int, end: Optional[int]) -> str:
    return f"{format_year(start)} – {format_year(end) if end is not None else 'aujourd’hui'}"


def build_periods() -> Dict[str, Dict]:
    """Périodes proposées : chaque cycle, puis ses phases (ordre de la société)."""
    periods = {}
    for soc_key, society, cyc_key, cycle, start, end, phases, ref, note in CYCLES:
        key = f'{soc_key}_{cyc_key}'
        periods[key] = {
            'name': f'{cycle} ({_span(start, end)})',
            'start': start,
            'end': end if end is not None else current_year(),
            'ongoing': end is None,
            'society': society,
            'cycle': cycle,
            'phase': None,
            'reference': ref,
            'description': note,
        }
        for phase, p_start, p_end in phases:
            periods[f'{key}_{phase}'] = {
                'name': f'{_PHASE_LABELS[phase]} ({_span(p_start, p_end)})',
                'start': p_start,
                'end': p_end if p_end is not None else current_year(),
                'ongoing': p_end is None,
                'society': society,
                'cycle': cycle,
                'phase': phase,
                'parent': key,
                'reference': ref,
                'description': note,
            }
    return periods


PERIODS = build_periods()


def resolve_period(period_key: Optional[str]) -> Optional[Dict]:
    """Période d'une clé (cycles de Turchin, anciennes décennies) ; None si inconnue.
    Clé vide : toutes époques."""
    if not period_key:
        return {'name': 'Toutes époques', 'start': EARLIEST_YEAR, 'end': current_year()}
    if period_key in PERIODS:
        return PERIODS[period_key]
    if period_key in LEGACY_PERIODS:
        return LEGACY_PERIODS[period_key]
    return None


def clamp_to_coverage(start: int, end: int,
                      coverage: Tuple[Optional[int], Optional[int]]) -> Optional[Tuple[int, int]]:
    """Partie d'une période qu'une source peut servir (None : aucune)."""
    low, high = coverage
    s = max(start, low) if low is not None else start
    e = min(end, high) if high is not None else end
    return (s, e) if s <= e else None
