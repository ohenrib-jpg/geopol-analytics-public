"""
Classification des régimes, année par année : V-Dem, « Regimes of the World » (Lührmann, Tannenberg et Lindberg), publiée
par Our World in Data (CC-BY, citation « V-Dem (2026) »). Essai du 08/11/2026 et du 11/11/2026 : 205 pays, 1789-2025.

Quatre classes : autocratie fermée, autocratie électorale, démocratie électorale, démocratie libérale. Une année que le
fichier ne publie pas encore (2026) laisse la classe ABSENTE, jamais reprise de l'année précédente (décision de l'auteur du
11/11/2026, étude multi-blocs, addendum 103, P9). Le fichier est relu à chaque lecture : une classe absente se remplit
d'elle-même quand V-Dem publie l'année.
"""

import csv
import io
import logging
from typing import Callable, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

URL = 'https://ourworldindata.org/grapher/political-regime.csv?v=1&csvType=full&useColumnShortNames=true'
SOURCE = 'V-Dem, Regimes of the World, via Our World in Data (CC-BY)'
COLUMN = 'regime_row_owid'

CLASSES = {
    'Closed autocracy': 'autocratie fermée',
    'Electoral autocracy': 'autocratie électorale',
    'Electoral democracy': 'démocratie électorale',
    'Liberal democracy': 'démocratie libérale',
}

# Codes ISO3 du fichier → ISO2 du système : la table du connecteur d'énergie OWID, plus Hong Kong, qu'elle n'a pas
_EXTRA_ISO3 = {'HKG': 'HK'}


def _iso2(iso3: str) -> Optional[str]:
    from Flask.modules.economic.connectors.owid_energy import ISO3_TO_ISO2
    return _EXTRA_ISO3.get(iso3) or ISO3_TO_ISO2.get(iso3)


def parse(text: str) -> Dict[Tuple[str, int], str]:
    """{(pays ISO2, année): classe} ; une ligne d'un pays sans code connu ou d'une classe inconnue est écartée."""
    out: Dict[Tuple[str, int], str] = {}
    for row in csv.DictReader(io.StringIO(text)):
        cc, label = _iso2((row.get('code') or '').strip()), (row.get(COLUMN) or '').strip()
        try:
            year = int(row.get('year') or '')
        except ValueError:
            continue
        if cc and label in CLASSES:
            out[(cc, year)] = CLASSES[label]
    return out


def fetch(get: Optional[Callable[[str], str]] = None) -> Dict[str, object]:
    """Lecture du fichier publié : {'success', 'classes', 'last_year', 'source'} ou un échec explicite."""
    try:
        text = (get or _http_get)(URL)
        classes = parse(text)
    except Exception as e:                                   # une source en échec le dit (règle 4)
        logger.warning('[REGIMES] lecture impossible : %s', e)
        return {'success': False, 'error': str(e), 'source': SOURCE}
    if not classes:
        return {'success': False, 'error': 'aucune classe lue', 'source': SOURCE}
    return {'success': True, 'classes': classes, 'last_year': max(y for _c, y in classes), 'source': SOURCE}


def class_of(classes: Dict[Tuple[str, int], str], country: str, year: int) -> Tuple[Optional[str], Optional[str]]:
    """(classe, None) ou (None, raison) : une année non publiée reste absente."""
    found = classes.get(((country or '').upper(), int(year)))
    if found:
        return found, None
    last = max((y for c, y in classes if c == (country or '').upper()), default=None)
    if last is None:
        return None, f'pays absent de {SOURCE}'
    return None, f'année {year} non publiée (dernière : {last})'


def _http_get(url: str) -> str:
    import requests
    r = requests.get(url, timeout=60, headers={'User-Agent': 'GeopolAnalytics/1.0 (regimes)'})
    r.raise_for_status()
    return r.text
