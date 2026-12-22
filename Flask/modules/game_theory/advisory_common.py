"""
Flask/modules/game_theory/advisory_common.py
Briques communes des normaliseurs d'avis aux voyageurs (connecteur du lot 6a et émetteurs du lot 6b-3) : une entrée
par pays et par émetteur, fusion de deux entrées d'un même pays, codes ISO reconnus, nature de la couverture.
"""

from typing import Dict

from Flask.modules.game_theory.advisory_geo import ISO3_TO_ISO2

# Codes ISO 3166 alpha-2 connus (dont le Kosovo) : un code qui n'en fait pas partie (régions comme « IC » ou « PT-20 »)
# est signalé comme non reconnu, jamais attribué à un pays.
VALID_ISO2 = frozenset(ISO3_TO_ISO2.values())

# Nature de la couverture d'un émetteur — ce que dit l'ABSENCE d'un pays dans ses données :
# - full     : l'émetteur donne un niveau pour (presque) tous les pays ; absent = pas d'avis particulier (niveau 1) ;
# - events   : l'émetteur ne publie que des rappels datés (Chine) ; absent = aucun rappel en vigueur, pas « niveau 1 » ;
# - red_only : seul le rouge se lit (France) ; absent = inconnu (au plus « déconseillé »), pas « niveau 1 ».
COVERAGE_FULL, COVERAGE_EVENTS, COVERAGE_RED_ONLY = 'full', 'events', 'red_only'


def entry(level, partial=False, regional_level=None, updated=None) -> dict:
    return {'level': int(level), 'partial': bool(partial), 'regional_level': regional_level, 'updated': updated}


def isos(value) -> tuple:
    return tuple(value) if isinstance(value, (tuple, list)) else (value,)


def merge(results: Dict[str, dict], iso: str, new: dict) -> None:
    """Deux entrées d'un même émetteur pour un même pays (Cisjordanie et Gaza, par exemple) : on garde la plus haute."""
    cur = results.get(iso)
    if cur is None:
        results[iso] = new
        return
    cur['level'] = max(cur['level'], new['level'])
    cur['partial'] = cur['partial'] or new['partial']
    regional = [x for x in (cur['regional_level'], new['regional_level']) if x]
    cur['regional_level'] = max(regional) if regional else None
    dates = [d for d in (cur['updated'], new['updated']) if d]
    cur['updated'] = max(dates) if dates else None
