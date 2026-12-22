"""
Flask/modules/relations/countries.py
Reconnaître des pays (et le groupe « EU ») dans un texte libre anglais : titres du Federal Register, noms de régimes de
sanctions, intitulés de listes. Même discipline que `advisory_geo.py` : une entrée inconnue n'est jamais devinée.

Pièges traités :
- les noms qui en contiennent d'autres (« Papua New Guinea », « South Sudan », « Dominican Republic ») : le plus long
  l'emporte et son texte est consommé ;
- « Georgia » (l'État américain) n'est un pays que sous la forme « Republic of Georgia » ; « New Mexico » est consommé
  sans désigner le Mexique ;
- les adjectifs (« Canadian products », « Iranian regime ») désignent bien le pays ; « Indian » est exclu (tribus
  américaines) et « Korean » seul aussi (ambigu).
"""

import re
from typing import Dict, List, Optional

from Flask.modules.game_theory.advisory_geo import US_NAME_TO_ISO2

EU_GROUP = 'EU'


def norm_text(text) -> str:
    """Minuscules sans accents, ponctuation remplacée par des espaces : « Côte d'Ivoire » -> « cote d ivoire »."""
    import unicodedata
    text = str(text or '').translate({0x2019: ' ', 0x2018: ' ', 0x02BC: ' ', 0x2032: ' '})   # apostrophes typographiques
    ascii_text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', ascii_text).strip()


_EXTRA_NAMES = {
    'russian federation': 'RU', 'people s republic of china': 'CN', 'prc': 'CN', 'republic of korea': 'KR',
    'north korea': 'KP', 'democratic people s republic of korea': 'KP', 'dprk': 'KP', 'syrian arab republic': 'SY',
    'turkiye': 'TR', 'uae': 'AE', 'great britain': 'GB', 'palestinian territories': 'PS', 'state of palestine': 'PS',
    'gaza strip': 'PS', 'ivory coast': 'CI', 'czech republic': 'CZ', 'swaziland': 'SZ', 'macedonia': 'MK',
    'democratic republic of congo': 'CD', 'congo kinshasa': 'CD', 'republic of the congo': 'CG',
    'congo brazzaville': 'CG', 'cape verde': 'CV', 'east timor': 'TL', 'hong kong sar': 'HK', 'macao': 'MO',
    'holland': 'NL', 'american samoa': 'AS', 'myanmar': 'MM', 'republic of georgia': 'GE',
    'european union': EU_GROUP, 'the european union': EU_GROUP,
}

_ADJECTIVES = {
    'canadian': 'CA', 'chinese': 'CN', 'russian': 'RU', 'iranian': 'IR', 'syrian': 'SY', 'venezuelan': 'VE',
    'cuban': 'CU', 'belarusian': 'BY', 'mexican': 'MX', 'brazilian': 'BR', 'japanese': 'JP', 'ukrainian': 'UA',
    'turkish': 'TR', 'israeli': 'IL', 'saudi': 'SA', 'emirati': 'AE', 'egyptian': 'EG', 'nigerian': 'NG',
    'south african': 'ZA', 'argentine': 'AR', 'argentinian': 'AR', 'indonesian': 'ID', 'pakistani': 'PK',
    'afghan': 'AF', 'iraqi': 'IQ', 'libyan': 'LY', 'sudanese': 'SD', 'yemeni': 'YE', 'lebanese': 'LB',
    'palestinian': 'PS', 'german': 'DE', 'french': 'FR', 'british': 'GB', 'italian': 'IT', 'spanish': 'ES',
    'australian': 'AU', 'vietnamese': 'VN', 'thai': 'TH', 'taiwanese': 'TW', 'nicaraguan': 'NI', 'burmese': 'MM',
    'north korean': 'KP', 'south korean': 'KR', 'cambodian': 'KH', 'malaysian': 'MY', 'filipino': 'PH',
    'polish': 'PL', 'dutch': 'NL', 'swiss': 'CH', 'swedish': 'SE', 'norwegian': 'NO',
}

# Noms consommés sans désigner un pays
_CONSUMED = ('new mexico', 'south georgia', 'new guinea', 'district of columbia')

# Noms du tableau américain à ne pas laisser en nom nu
_EXCLUDED = {'georgia', 'mexico travel advisory'}


def _build_names() -> Dict[str, Optional[str]]:
    names: Dict[str, Optional[str]] = {}
    for name, iso in US_NAME_TO_ISO2.items():
        key = norm_text(name)
        if key in _EXCLUDED or isinstance(iso, tuple):
            continue
        if key.startswith('the '):
            names[key[4:]] = iso
        names[key] = iso
    names.update(_EXTRA_NAMES)
    names.update(_ADJECTIVES)
    for key in _CONSUMED:
        names[key] = None
    return names


NAME_TO_ISO2 = _build_names()
_PATTERN = re.compile(r'(?<![a-z0-9])(' + '|'.join(re.escape(n).replace(r'\ ', ' ') for n in
                                                       sorted(NAME_TO_ISO2, key=len, reverse=True)) + r')(?![a-z0-9])')


def find_countries(text, exclude=()) -> List[str]:
    """Codes ISO2 (ou « EU ») des pays nommés dans le texte, dans l'ordre d'apparition, sans doublon."""
    found: List[str] = []
    for match in _PATTERN.finditer(norm_text(text)):
        iso = NAME_TO_ISO2.get(match.group(1))
        if iso and iso not in found and iso not in exclude:
            found.append(iso)
    return found


_THEMATIC = re.compile(r'\b(cyber|human rights|anti corruption|chemical weapons|terroris[mt]|counter terror\w*|'
                       r'irregular migration|isil|al qa[ie]da|hybrid|magnitsky|narcotics|proliferation|'
                       r'weapons of mass destruction|global)\b')


def targets_of_regime(name) -> List[str]:
    """Cibles d'un régime ou d'un programme de sanctions d'après son nom ; « * » si thématique ou sans pays."""
    countries = find_countries(name)
    if countries:
        return countries
    return ['*']


def is_thematic(name) -> bool:
    return bool(_THEMATIC.search(norm_text(name)))
