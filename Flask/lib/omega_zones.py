"""
Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et
quels événements racontent la même histoire.

Référence statique, rédigée le 22/10/2026 à partir de la décision de l'auteur :
- une zone est un **théâtre** (plusieurs pays et lieux d'une même histoire : Israël-Palestine, golfe Persique...) ou,
  à défaut, le pays lui-même ; « Global » est une zone sans lieu, jamais reliée à une géographie ;
- un événement n'atteint un détroit que si **sa propre zone** le borde (lien par l'acteur réel) : la guerre de Gaza ne
  touche pas Suez directement, une attaque au Yémen si. Les mandataires changent de zone : c'est l'événement là où il
  se produit qui porte le lien, pas une hypothèse sur ses commanditaires.

Ce découpage est géographique et volontairement grossier ; il ne suit pas les lignes de front, qui bougent.
"""

import logging
import re
from typing import Dict, Iterable, List, Optional, Set

logger = logging.getLogger(__name__)

GLOBAL = 'GLOBAL'

# Théâtres : pays (ISO 3166-1) et lieux qui ne sont pas des pays. Un pays absent d'ici est sa propre zone.
THEATRES: Dict[str, Dict[str, List[str]]] = {
    'ISRAEL_PALESTINE': {'countries': ['IL', 'PS'],
                         'places': ['Gaza', 'Cisjordanie', 'West Bank', 'Palestine', 'Israël', 'Israel']},
    'LEVANT': {'countries': ['LB', 'SY', 'JO'], 'places': ['Liban', 'Lebanon', 'Syrie', 'Syria', 'Golan']},
    'GULF': {'countries': ['IR', 'IQ', 'KW', 'SA', 'BH', 'QA', 'AE', 'OM'],
             'places': ['Golfe Persique', 'Persian Gulf', 'Hormuz', 'Ormuz', 'Golfe', "Détroit d'Ormuz",
                        'Strait of Hormuz']},
    'RED_SEA': {'countries': ['YE', 'ER', 'DJ', 'SO'],
                'places': ['Mer Rouge', 'Red Sea', 'Bab-el-Mandeb', 'Golfe d\'Aden', 'Gulf of Aden', 'Houthis',
                           'Corne Afrique', 'Horn of Africa', 'Assab']},
    # Kherson : lieu de théâtre (décision de l'auteur du 24/11/2026, addendum 117), comme les autres territoires disputés
    'UKRAINE_WAR': {'countries': ['UA'], 'places': ['Donbass', 'Donbas', 'Crimée', 'Crimea', 'Kharkiv', 'Zaporijia',
                                                    'Kherson']},
    'BLACK_SEA': {'countries': [], 'places': ['Mer Noire', 'Black Sea']},
    'TAIWAN_STRAIT': {'countries': ['TW'],
                      'places': ['Détroit de Taïwan', 'Taiwan Strait', 'Mer de Chine', 'South China Sea',
                                 'Mer de Chine méridionale', 'Sabina Shoal', 'Second Thomas Shoal', 'Scarborough Shoal',
                                 'Spratly', 'Paracel']},
    'KOREAN_PENINSULA': {'countries': ['KP', 'KR'], 'places': ['Corée', 'Korea']},
    'KASHMIR': {'countries': [], 'places': ['Cachemire', 'Kashmir', 'Jammu']},
    'SAHEL': {'countries': ['ML', 'BF', 'NE'], 'places': ['Sahel']},
    'GREAT_LAKES': {'countries': ['CD', 'RW', 'BI'], 'places': ['Grands Lacs', 'Kivu']},
    'CAUCASUS': {'countries': ['AM', 'AZ', 'GE'], 'places': ['Caucase', 'Caucasus', 'Haut-Karabakh', 'Karabakh']},
    'SOUTHEAST_ASIA_STRAITS': {'countries': ['MY', 'SG', 'ID'], 'places': ['Malacca', 'Détroit de Malacca']},
    # Régions larges, telles que l'Oracle les nomme : une seule source par orthographe, sans pays (aucun actif national
    # n'est touché par une région entière) ni détroit
    'MIDDLE_EAST': {'countries': [], 'places': ['Middle East', 'Moyen-Orient', 'Proche-Orient', 'Near East']},
    'EUROPE': {'countries': [], 'places': ['Europe']},
}

# Détroits des routes du LSI (Flask/modules/economic/logistics_stress_index.py, CHOKEPOINTS) et zones qui les bordent.
# Bab-el-Mandeb et le golfe d'Aden sont sur la route de Suez.
CHOKEPOINT_ZONES: Dict[str, Set[str]] = {
    'Hormuz': {'GULF'},
    'Suez': {'RED_SEA', 'EG'},
    'Malacca': {'SOUTHEAST_ASIA_STRAITS'},
    'Bosphore': {'TR', 'BLACK_SEA'},
    'Panama': {'PA'},
}

_GLOBAL_NAMES = {'global', 'monde', 'world', 'international', 'mondial'}

# Noms de pays riverains des détroits absents des dictionnaires du graphe (pays producteurs, analyseur géo-narratif)
EXTRA_NAMES: Dict[str, List[str]] = {
    'EG': ['Egypt', 'Égypte', 'Egypte'], 'MY': ['Malaisie', 'Malaysia'], 'SG': ['Singapour', 'Singapore'],
    'ID': ['Indonésie', 'Indonesia'], 'PA': ['Panama'], 'TR': ['Turquie', 'Turkey', 'Türkiye'],
    'YE': ['Yémen', 'Yemen'], 'ER': ['Érythrée', 'Eritrea'], 'DJ': ['Djibouti'], 'SO': ['Somalie', 'Somalia'],
    # Localisations fréquentes des conflits de l'Oracle (relevé du 22/10/2026) que les dictionnaires ne nomment pas
    'SD': ['Sudan', 'Soudan'], 'GE': ['Georgia', 'Géorgie'], 'KP': ['North Korea', 'Corée du Nord'],
    'CD': ['RDC', 'RD Congo', 'DRC', 'DR Congo', 'République démocratique du Congo'], 'VE': ['Venezuela'],
    'ET': ['Ethiopia', 'Éthiopie'], 'MM': ['Myanmar', 'Birmanie'], 'PK': ['Pakistan'],
    # Points chauds de l'indice de conflit (nom du nœud et zone)
    'PS': ['Palestine', 'Territoires palestiniens'], 'ML': ['Mali'], 'BF': ['Burkina Faso'],
    'SS': ['Soudan du Sud', 'South Sudan'], 'MZ': ['Mozambique'],
    # Noms anglais des pays que le détecteur d'événements doit reconnaître dans les titres (pas « Chad » ni « Jordan »,
    # prénoms courants en anglais)
    'CN': ['China'], 'DE': ['Germany'], 'GB': ['United Kingdom', 'Britain', 'UK'], 'JP': ['Japan'], 'IN': ['India'],
    'KR': ['South Korea'], 'VN': ['Vietnam'], 'BR': ['Brazil'], 'MX': ['Mexico'], 'ES': ['Spain'], 'IT': ['Italy'],
    'NL': ['Netherlands'], 'PL': ['Poland'], 'BE': ['Belgium'], 'CH': ['Switzerland'], 'AT': ['Austria'],
    'GR': ['Greece'], 'SE': ['Sweden'], 'NO': ['Norway'], 'FI': ['Finland'], 'DK': ['Denmark'], 'CO': ['Colombia'],
    'CM': ['Cameroon'], 'CI': ['Ivory Coast'], 'DZ': ['Algeria'], 'MA': ['Morocco'], 'TN': ['Tunisia'],
    'LY': ['Libya'], 'NG': ['Nigeria'], 'KE': ['Kenya'], 'AM': ['Armenia', 'Arménie'], 'AZ': ['Azerbaijan', 'Azerbaïdjan'],
    'BY': ['Belarus', 'Biélorussie'], 'RS': ['Serbia', 'Serbie'], 'XK': ['Kosovo'], 'MD': ['Moldova', 'Moldavie'],
    'QA': ['Qatar'], 'KW': ['Kuwait', 'Koweït'], 'OM': ['Oman'], 'BH': ['Bahrain', 'Bahreïn'], 'JO': ['Jordanie'],
    'ZA': ['South Africa'], 'AU': ['Australia'], 'TH': ['Thailand', 'Thaïlande'], 'BD': ['Bangladesh'],
    'HT': ['Haiti', 'Haïti'], 'CU': ['Cuba'], 'PH': ['Philippines'], 'AF': ['Afghanistan'],
    'LB': ['Liban', 'Lebanon'], 'SY': ['Syrie', 'Syria'], 'IL': ['Israël', 'Israel'], 'IR': ['Iran'],
    'UA': ['Ukraine'], 'TW': ['Taïwan', 'Taiwan'], 'SA': ['Saudi Arabia', 'Arabie saoudite'], 'RU': ['Russia', 'Russie'],
    'US': ['United States', 'USA', 'États-Unis'], 'IQ': ['Iraq', 'Irak'], 'AE': ['UAE', 'Émirats arabes unis'],
    # Pays dont le nom contient celui d'un autre (homonymes, 28/10/2026) : le plus long d'abord
    'GQ': ['Equatorial Guinea', 'Guinée équatoriale'], 'GW': ['Guinea-Bissau', 'Guinée-Bissau'],
    'PG': ['Papua New Guinea', 'Papouasie-Nouvelle-Guinée'],
}


# Tous les pays (règle de l'auteur du 29/10/2026 : le logiciel ne présuppose aucune aire d'étude). Constat du 14/11/2026 :
# le dictionnaire ne connaissait qu'environ la moitié des pays (« Démission du président du Paraguay » était située
# « Global », rattachée à aucun pays ; « Copper strike in Chile » aussi) et rattachait « Guinée-Bissao » à la Guinée,
# « Democratic Republic of the Congo » au Congo-Brazzaville. Les noms viennent des tables déjà vérifiées du système, lues
# dans cet ordre (le premier nom d'un pays est son nom affiché) : fiches françaises « Conseils aux voyageurs »
# (`advisory_geo_ext.FR_NAME_TO_ISO2`, 202), avis américains (`advisory_geo.US_NAME_TO_ISO2`, 216), membres de l'ONU
# (`un_names.MEMBERS`, 193, sans leur précision entre parenthèses). Ils passent après EXTRA_NAMES et les dictionnaires
# du graphe ; un lieu de PLACE_COUNTRIES garde sa règle (Hong Kong → Chine, Gaza → IL et PS) ; un nom qui est aussi un
# prénom ou un nom commun est dans AMBIGUOUS, sans pays par défaut (règle 8).
WORLD_VARIANTS: Dict[str, List[str]] = {
    'FJ': ['Fidji', 'Fiji'], 'FM': ['Micronésie', 'Micronesia'], 'PW': ['Palaos'], 'VA': ['Vatican', 'Saint-Siège',
    'Holy See'], 'CZ': ['Tchéquie', 'Czech Republic'], 'CF': ['Centrafrique'], 'KG': ['Kirghizistan', 'Kyrgyzstan'],
    'GM': ['Gambia', 'Gambie'], 'BS': ['Bahamas'], 'CV': ['Cape Verde'], 'SZ': ['Swaziland'], 'TL': ['East Timor'],
    'SV': ['El Salvador'], 'LA': ['Laos'], 'BO': ['Bolivia'], 'TZ': ['Tanzania'], 'MD': ['Moldova'],
}
# Noms des tables qui ne désignent pas un État où situer un événement
WORLD_EXCLUDED = ('Antarctique', 'Antarctica', 'Mexico Travel Advisory')
_WORLD: Dict[str, object] = {}


def _strip_parenthesis(name: str) -> str:
    """« Bolivia (Plurinational State of) » → « Bolivia » ; « Vatican (Saint-Siège) » → « Vatican »."""
    import re
    return re.sub(r'\s*\([^)]*\)', '', name or '').strip()


def _world_names() -> List[tuple]:
    """[(nom, ISO2)] des tables du système, dans l'ordre de lecture ; une table illisible est écartée et le journal le
    dit (le dictionnaire se replie alors sur ses autres sources, sans rien inventer)."""
    if 'names' in _WORLD:
        return _WORLD['names']
    from Flask.lib import sovereignty
    # Territoires (décisions de l'auteur du 29/11/2026, addendum 122) : leurs noms sûrs d'abord ; `countries_named` et
    # `zone_of` les rattachent à leur État
    out: List[tuple] = list(sovereignty.safe_names())
    tables = []
    try:
        from Flask.modules.game_theory.advisory_geo_ext import FR_NAME_TO_ISO2
        tables.append(FR_NAME_TO_ISO2)
    except Exception as e:
        logger.warning('[OMEGA_ZONES] noms français des pays illisibles : %s', e)
    tables.append({n: cc for cc, ns in WORLD_VARIANTS.items() for n in ns})
    for module, attr in (('Flask.modules.game_theory.advisory_geo', 'US_NAME_TO_ISO2'),
                         ('Flask.modules.relations.un_names', 'MEMBERS')):
        try:
            import importlib
            tables.append(getattr(importlib.import_module(module), attr))
        except Exception as e:
            logger.warning('[OMEGA_ZONES] table %s.%s illisible : %s', module, attr, e)
    places = {_norm(p) for p in PLACE_COUNTRIES}
    excluded = {_norm(n) for n in WORLD_EXCLUDED}
    for table in tables:
        for name, cc in table.items():
            name = _strip_parenthesis(name)
            if name.lower().startswith('the '):
                name = name[4:]
            key = _norm(name)
            if isinstance(cc, str) and key and key not in places and key not in excluded:
                out.append((name, cc))
    _WORLD['names'] = out
    return out


def _kept(ch: str) -> bool:
    """Caractère gardé après décomposition : l'ASCII, comme toujours, et l'alphabet cyrillique (addendum 115)."""
    return ch < '\x80' or '\u0430' <= ch <= '\u044f'


def _norm(text: str) -> str:
    """Nom comparé en entier (accents, casse et ponctuation ignorés) : « Mer de Chine » n'est pas « Chine ».
    L'alphabet cyrillique est gardé (addendum 115 : « Война на Украине » devenait une chaîne vide), en minuscules, sans
    signes diacritiques (« ё » devient « е », « й » devient « и », des deux côtés de toute comparaison) ; un texte latin
    se normalise exactement comme avant (les autres caractères sont toujours retirés sur place)."""
    import re
    import unicodedata
    text = re.sub(r"[\u2019\u2018'`\u00b4]", ' ', text or '')     # « France’s » : l'apostrophe sépare les mots
    plain = ''.join(ch for ch in unicodedata.normalize('NFKD', text.lower()) if _kept(ch))
    return ' '.join(re.findall(r'[a-z0-9\u0430-\u044f]+', plain.lower()))


def _place_index() -> Dict[str, str]:
    return {_norm(place): zone for zone, spec in THEATRES.items() for place in spec['places']}


def _country_zone() -> Dict[str, str]:
    return {cc: zone for zone, spec in THEATRES.items() for cc in spec['countries']}


def _place_country_zone() -> Dict[str, str]:
    """Lieux infranationaux de PLACE_COUNTRIES → zone de leur pays, quand tous leurs pays sont dans la même zone (Hong
    Kong → CN, Tigré → ET, Goma → GREAT_LAKES) ; sinon le lieu n'a pas de zone (règle 8). Décision de l'auteur du
    11/11/2026 (addendum 106) : avant, `zone_of` ignorait cette table, et une histoire située à Hong Kong n'avait aucune
    zone alors que `countries_named` la rattachait à la Chine."""
    czone = _country_zone()
    out = {}
    for place, ccs in PLACE_COUNTRIES.items():
        zones = {czone.get(cc, cc) for cc in ccs}
        if len(zones) == 1:
            out[_norm(place)] = zones.pop()
    return out


def _country_index(names: Optional[Dict[str, str]]) -> Dict[str, str]:
    if names is None:
        from Flask.lib.omega_graph import _country_names
        names = _country_names()
    index = {}
    for cc, name in names.items():
        index.setdefault(_norm(name), cc)
    for cc, extra in EXTRA_NAMES.items():
        for name in extra:
            index.setdefault(_norm(name), cc)
    for name, cc in _world_names():
        index.setdefault(_norm(name), cc)
    return index


def zone_of(location: Optional[str], names: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Zone d'une localisation : théâtre, sinon code pays, sinon GLOBAL pour un lieu mondial, sinon None (inconnue).

    Une localisation composée (« Mer Rouge / Corne Afrique ») prend la zone de sa première partie reconnue."""
    import re
    loc = (location or '').strip()
    if not loc:
        return None
    places, countries = _place_index(), _country_index(names)
    for part in [loc] + [p for p in re.split(r'[/,;]', loc) if p.strip()]:
        key = _norm(part)
        if not key:
            continue
        if key in _GLOBAL_NAMES:
            return GLOBAL
        if key in places:
            return places[key]
        cc = (countries.get(key) or _territory_labels().get(key)
              or (key.upper() if len(key) == 2 and key.upper() in _all_codes(countries) else None))
        if cc:
            cc = state_of(cc)                      # un territoire a la zone de son État (addendum 122)
            return _country_zone().get(cc, cc)
        sub = _place_country_zone().get(key)
        if sub:
            return sub
    # Dernier recours : le vocabulaire commun du graphe (variantes anglaises, « China » = « Chine »), sur le nom de pays
    # entier seulement, jamais sur un lieu
    from Flask.lib.omega_graph import _match_tokens
    toks = frozenset(_match_tokens(loc))
    if toks:
        for name, cc in countries.items():
            if frozenset(_match_tokens(name)) == toks:
                cc = state_of(cc)
                return _country_zone().get(cc, cc)
    return None


def state_of(code: Optional[str]) -> Optional[str]:
    """État de rattachement d'un code (un territoire : son État ; addendum 122, `Flask/lib/sovereignty.py`)."""
    from Flask.lib.sovereignty import state_of as _state_of
    return _state_of(code)


def states_of(codes: List[str]) -> List[str]:
    """Codes rattachés à leur État, dans l'ordre, sans doublon."""
    from Flask.lib.sovereignty import states_of as _states_of
    return _states_of(codes)


def _territory_labels() -> Dict[str, str]:
    """{libellé normalisé : code du territoire} : libellés affichés et autres noms des territoires, pour reconnaître un
    lieu déjà lu (« La Réunion », lu par le registre mondial), jamais pour chercher dans le texte."""
    if 'territory_labels' not in _WORLD:
        from Flask.lib.sovereignty import labels
        _WORLD['territory_labels'] = {_norm(name): cc for name, cc in labels()}
    return _WORLD['territory_labels']


def _all_codes(countries: Dict[str, str]) -> Set[str]:
    return set(countries.values())


# Lieux qui ne sont pas des pays mais en désignent : un événement qui s'y produit touche ces pays-là (O2, correctif du
# 22/10/2026). Un détroit, une mer ou une région (Hormuz, mer Rouge, Sahel, Moyen-Orient) ne désigne aucun pays : ses
# effets passent par les corridors, pas par les marchés de tout un théâtre.
PLACE_COUNTRIES: Dict[str, List[str]] = {
    'Gaza': ['IL', 'PS'], 'Cisjordanie': ['IL', 'PS'], 'West Bank': ['IL', 'PS'], 'Palestine': ['PS'],
    'Donbass': ['UA'], 'Donbas': ['UA'], 'Crimée': ['UA'], 'Crimea': ['UA'], 'Kharkiv': ['UA'], 'Zaporijia': ['UA'],
    'Kherson': ['UA'],
    # Karabakh : souveraineté et contrôle azerbaïdjanais depuis septembre 2023, reconnus par l'Arménie (décision de
    # l'auteur du 29/11/2026, vérifiée sur les dernières sources, addendum 123 ; avant : Arménie et Azerbaïdjan)
    'Houthis': ['YE'], 'Kivu': ['CD'], 'Haut-Karabakh': ['AZ'], 'Karabakh': ['AZ'],
    'Cachemire': ['IN', 'PK'], 'Kashmir': ['IN', 'PK'], 'Jammu': ['IN'],
    'Tigré': ['ET'], 'Tigray': ['ET'], 'Amhara': ['ET'], 'Oromia': ['ET'], 'Darfour': ['SD'], 'Darfur': ['SD'],
    'Ituri': ['CD'], 'Goma': ['CD'], 'Cisjordanie occupée': ['IL', 'PS'],
    # Hong Kong compté dans l'ensemble chinois, par convention (décision de l'auteur du 11/11/2026, addendum 103) ; son
    # marché reste une série à part dans les études (relation « même État »)
    'Hong Kong': ['CN'], 'Hongkong': ['CN'], 'Hong-Kong': ['CN'],
    # Souveraineté contestée : l'État de la classification de l'ONU, avec un repère de souveraineté (décisions de l'auteur
    # du 29/11/2026, addendum 123 ; Flask/lib/sovereignty.py). Golan : résolution 497 (1981) du Conseil de sécurité ;
    # Abkhazie et Ossétie du Sud : résolution 77/293 (2023) de l'Assemblée générale ; Transnistrie : résolution 72/282
    # (2018) ; Chypre du Nord : résolution 541 (1983) du Conseil de sécurité. Les capitales désignent le même lieu.
    'Golan': ['SY'], 'Golan Heights': ['SY'], 'Plateau du Golan': ['SY'], 'Hauteurs du Golan': ['SY'],
    'Abkhazie': ['GE'], 'Abkhazia': ['GE'], 'Sukhumi': ['GE'], 'Soukhoumi': ['GE'], 'Sokhumi': ['GE'],
    'Ossétie du Sud': ['GE'], 'South Ossetia': ['GE'], 'Tskhinvali': ['GE'],
    'Transnistrie': ['MD'], 'Transnistria': ['MD'], 'Pridnestrovie': ['MD'], 'Tiraspol': ['MD'],
    'Chypre du Nord': ['CY'], 'Northern Cyprus': ['CY'], 'North Cyprus': ['CY'],
    'République turque de Chypre du Nord': ['CY'], 'Turkish Republic of Northern Cyprus': ['CY'],
}

# Villes et gentilés : ils désignent un pays sans être une zone (« French riots » → France, « Paris » → France). Utilisés
# par le détecteur d'événements de l'Oracle pour situer un article ; jamais par les marchés directement.
CITY_COUNTRIES: Dict[str, str] = {
    'Paris': 'FR', 'Marseille': 'FR', 'Lyon': 'FR', 'Lille': 'FR', 'Toulouse': 'FR', 'Bordeaux': 'FR', 'Nantes': 'FR',
    'Moscou': 'RU', 'Moscow': 'RU', 'Saint-Pétersbourg': 'RU', 'Saint Petersburg': 'RU', 'Kyiv': 'UA', 'Kiev': 'UA',
    'Odessa': 'UA', 'Pékin': 'CN', 'Beijing': 'CN', 'Shanghai': 'CN', 'Téhéran': 'IR', 'Tehran': 'IR',
    'Jérusalem': 'IL', 'Jerusalem': 'IL', 'Tel Aviv': 'IL', 'Beyrouth': 'LB', 'Beirut': 'LB', 'Damas': 'SY',
    'Damascus': 'SY', 'Bagdad': 'IQ', 'Baghdad': 'IQ', 'Sanaa': 'YE', 'Khartoum': 'SD', 'Kinshasa': 'CD',
    'Addis-Abeba': 'ET', 'Addis Ababa': 'ET', 'Asmara': 'ER', 'Mogadiscio': 'SO', 'Mogadishu': 'SO', 'Washington': 'US',
    'Londres': 'GB', 'London': 'GB', 'Berlin': 'DE', 'Rome': 'IT', 'Madrid': 'ES', 'Bruxelles': 'BE', 'Brussels': 'BE',
    'Taipei': 'TW', 'Pyongyang': 'KP', 'Séoul': 'KR', 'Seoul': 'KR', 'Tokyo': 'JP', 'Islamabad': 'PK',
    'New Delhi': 'IN', 'Caracas': 'VE', 'Bamako': 'ML', 'Niamey': 'NE', 'Ouagadougou': 'BF', 'Kaboul': 'AF',
    'Kabul': 'AF', 'Tripoli': 'LY', 'Ankara': 'TR', 'Istanbul': 'TR', 'Tbilissi': 'GE', 'Tbilisi': 'GE', 'Erevan': 'AM',
    'Yerevan': 'AM', 'Bakou': 'AZ', 'Baku': 'AZ', 'Minsk': 'BY', 'Varsovie': 'PL', 'Warsaw': 'PL', 'Le Caire': 'EG',
    'Cairo': 'EG', 'Riyad': 'SA', 'Riyadh': 'SA', 'Doha': 'QA', 'Abou Dhabi': 'AE', 'Abu Dhabi': 'AE', 'Dubaï': 'AE',
    'Dubai': 'AE', 'Naypyidaw': 'MM', 'Rangoon': 'MM', 'Yangon': 'MM', 'Atlanta': 'US',
}
DEMONYMS: Dict[str, str] = {
    'French': 'FR', 'français': 'FR', 'française': 'FR', 'Russian': 'RU', 'russe': 'RU', 'Chinese': 'CN',
    'chinois': 'CN', 'chinoise': 'CN', 'Ukrainian': 'UA', 'ukrainien': 'UA', 'ukrainienne': 'UA', 'Iranian': 'IR',
    'iranien': 'IR', 'iranienne': 'IR', 'Israeli': 'IL', 'israélien': 'IL', 'israélienne': 'IL', 'Palestinian': 'PS',
    'palestinien': 'PS', 'American': 'US', 'américain': 'US', 'américaine': 'US', 'British': 'GB', 'britannique': 'GB',
    'German': 'DE', 'allemand': 'DE', 'allemande': 'DE', 'Turkish': 'TR', 'turc': 'TR', 'turque': 'TR',
    'Syrian': 'SY', 'syrien': 'SY', 'Lebanese': 'LB', 'libanais': 'LB', 'Yemeni': 'YE', 'yéménite': 'YE',
    'Sudanese': 'SD', 'soudanais': 'SD', 'Ethiopian': 'ET', 'éthiopien': 'ET', 'éthiopienne': 'ET', 'Eritrean': 'ER',
    'érythréen': 'ER', 'érythréenne': 'ER', 'Pakistani': 'PK', 'pakistanais': 'PK', 'Japanese': 'JP', 'japonais': 'JP',
    'Taiwanese': 'TW', 'taïwanais': 'TW', 'North Korean': 'KP', 'nord-coréen': 'KP', 'Venezuelan': 'VE',
    'vénézuélien': 'VE', 'Malian': 'ML', 'malien': 'ML', 'Congolese': 'CD', 'congolais': 'CD', 'Afghan': 'AF',
    'Iraqi': 'IQ', 'irakien': 'IQ', 'Saudi': 'SA', 'saoudien': 'SA', 'Egyptian': 'EG', 'égyptien': 'EG', 'Somali': 'SO',
    'somalien': 'SO', 'Burmese': 'MM', 'birman': 'MM', 'Armenian': 'AM', 'arménien': 'AM', 'Azerbaijani': 'AZ',
    'azerbaïdjanais': 'AZ', 'Belarusian': 'BY', 'biélorusse': 'BY', 'Polish': 'PL', 'polonais': 'PL',
    'Spanish': 'ES', 'espagnol': 'ES', 'Italian': 'IT', 'italien': 'IT', 'Filipino': 'PH', 'philippin': 'PH',
    # gentilés des deux Congo : AMBIGUOUS tranche entre la RD Congo et le Congo (addendum 132)
    'congolaise': 'CD', 'congolaises': 'CD',
}

# Homonymes (décision de l'auteur du 28/10/2026). Seuls les noms de cette table peuvent tromper : un nom inconnu (Salem,
# Bayonne, La Nouvelle-Orléans) ne situe rien. Le doute se tranche par l'article lui-même, jamais par son média ni sa
# langue (l'anglais est la langue de la presse mondiale ; « la Géorgie » désigne aussi l'État américain en français) :
# - une ville suivie d'un État américain (« Odessa, Texas », « Moscow, Idaho ») désigne les États-Unis ;
# - un nom à plusieurs pays prend celui que confirment les autres lieux de l'article, sinon son sens par défaut, et
#   aucun pays quand il n'en a pas (Georgia : absent plutôt que faux) ;
# - un nom propre porte une majuscule dans le texte (« polish », « turkey », « chili » en minuscules ne sont pas des
#   pays), sauf les gentilés, qui s'écrivent en minuscules en français ;
# - un nom composé passe avant ses parties (le plus long d'abord) : Guinée équatoriale, Benin City, golfe du Mexique.
# Ajouter un lieu à ces tables, c'est vérifier ses homonymes.

# Les 50 États des États-Unis (référence fixe : U.S. Census Bureau), noms anglais et français ; la Géorgie est ambiguë
US_STATES = (
    'Alabama', 'Alaska', 'Arizona', 'Arkansas', 'California', 'Californie', 'Colorado', 'Connecticut', 'Delaware',
    'Florida', 'Floride', 'Hawaii', 'Hawaï', 'Idaho', 'Illinois', 'Indiana', 'Iowa', 'Kansas', 'Kentucky', 'Louisiana',
    'Louisiane', 'Maine', 'Maryland', 'Massachusetts', 'Michigan', 'Minnesota', 'Mississippi', 'Missouri', 'Montana',
    'Nebraska', 'Nevada', 'New Hampshire', 'New Jersey', 'New Mexico', 'Nouveau-Mexique', 'New York', 'North Carolina',
    'Caroline du Nord', 'North Dakota', 'Dakota du Nord', 'Ohio', 'Oklahoma', 'Oregon', 'Pennsylvania', 'Pennsylvanie',
    'Rhode Island', 'South Carolina', 'Caroline du Sud', 'South Dakota', 'Dakota du Sud', 'Tennessee', 'Texas', 'Utah',
    'Vermont', 'Virginia', 'Virginie', 'West Virginia', 'Virginie-Occidentale', 'Wisconsin', 'Wyoming')
# Noms qui désignent plusieurs pays : (pays par défaut, ou None ; pays possibles)
AMBIGUOUS: Dict[str, tuple] = {
    'georgia': (None, ('GE', 'US')), 'georgie': (None, ('GE', 'US')),
    'tripoli': ('LY', ('LY', 'LB')),                       # Tripoli du Liban
    # Pays dont le nom est aussi un prénom, un nom ou un nom commun (14/11/2026) : aucun pays sans confirmation par un
    # autre lieu de l'article (« Dominique de Villepin », « Michael Jordan », « Chad Smith », une grenade lancée)
    'chad': (None, ('TD',)), 'jordan': (None, ('JO',)), 'dominique': (None, ('DM',)), 'maurice': (None, ('MU',)),
    'grenade': (None, ('GD',)), 'salvador': (None, ('SV',)),
    # Gentilés des deux Congo (addendum 132) : la table écrite les donnait à la RD Congo, alors que les gentilés de
    # Wikidata les classent partagés (`world_demonyms.SHARED_DEMONYMS`) ; un autre lieu de l'article (Kinshasa, Goma,
    # Brazzaville) ou le pays et la langue de l'émetteur tranchent, sinon aucun pays
    'congolese': (None, ('CD', 'CG')), 'congolais': (None, ('CD', 'CG')), 'congolaise': (None, ('CD', 'CG')),
    'congolaises': (None, ('CD', 'CG')),
    # « Congo » seul (décision de l'auteur du 01/12/2026, addendum 132) : un autre lieu de l'article, puis l'émetteur, puis
    # l'usage de la langue (LANGUAGE_USAGE) ; il était toujours lu comme le Congo, et l'histoire « Congo » de novembre
    # était faite d'événements de la RD Congo (« rebels kill at least 22 in Congo's eastern region »)
    'congo': (None, ('CD', 'CG')),
}
# Usage d'une langue pour un nom que ni l'article ni l'émetteur ne tranchent (décision de l'auteur du 01/12/2026, addendum
# 132) : en anglais, « Congo » désigne la RD Congo (« Republic of Congo » le Congo) ; en français, le Congo (« RDC » la RD
# Congo). Langue mesurée de l'article ; incertaine : aucun pays (règle 8)
LANGUAGE_USAGE: Dict[str, Dict[str, str]] = {'congo': {'en': 'CD', 'fr': 'CG'}}
# Langues qui ne contredisent pas un émetteur de ces pays (Flask/lib/emitter.py) : ses langues nationales, et l'anglais
# et le français, langues d'une partie de la presse de chaque pays (civil.ge publie en anglais, L'Orient-Le Jour en
# français). Une autre langue mesurée contredit l'émetteur : aucun pays.
EMITTER_LANGUAGES: Dict[str, tuple] = {'GE': ('ka', 'en', 'fr'), 'US': ('en', 'es'), 'LY': ('ar', 'en', 'fr'),
                                       'LB': ('ar', 'fr', 'en'), 'CD': ('fr', 'sw', 'en'), 'CG': ('fr', 'en')}
# Noms composés qui contiennent un nom de pays sans le désigner : un autre pays, ou aucun (None : une mer)
COMPOUNDS: Dict[str, Optional[str]] = {
    'Benin City': 'NG',
    'Gulf of Mexico': None, 'Golfe du Mexique': None, 'Gulf of America': None, 'South Georgia': None,
    'Northern Ireland': 'GB', 'Irlande du Nord': 'GB', 'Île Maurice': 'MU',
    # Territoire des États-Unis (rattachement des territoires, addendum 122 ; « Samoa » seul est l'État indépendant)
    'American Samoa': 'AS', 'Samoa américaines': 'AS',
    # Un détroit n'est pas le territoire qui le borde (Gibraltar, rattaché au Royaume-Uni)
    'Strait of Gibraltar': None, 'Détroit de Gibraltar': None,
    # La Maison-Blanche, institution : aucun lieu ; le registre des lieux y lisait une localité d'Île-de-France et un
    # ancien nom de Casablanca (mesures du 27-28/11/2026)
    'White House': None, 'Maison Blanche': None, 'Maison-Blanche': None,
    # Un gentilé dans un nom de mer ou de continent ne désigne pas le pays (addendum 113)
    'Indian Ocean': None, 'océan Indien': None, 'West Indian': None, 'West Indians': None, 'American Indian': None,
    'Latin American': None, 'Latin Americans': None, 'latino-américain': None, 'latino-américaine': None,
    'latino-américains': None, 'latino-américaines': None, 'North American': None, 'North Americans': None,
    'nord-américain': None, 'nord-américaine': None, 'nord-américains': None, 'nord-américaines': None,
    'South American': None, 'South Americans': None, 'sud-américain': None, 'sud-américaine': None,
    'sud-américains': None, 'sud-américaines': None, 'Central American': None, 'Central Americans': None,
    'centraméricain': None, 'centraméricaine': None, 'centraméricains': None, 'centraméricaines': None,
}
# Sens d'un nom commun qui n'est pas le pays, même écrit en capitales dans un titre (« Thanksgiving Turkey Recipes »)
COMMON_SENSES: Dict[str, tuple] = {
    'turkey': ('thanksgiving', 'roast', 'recipe', 'recipes', 'stuffing', 'gravy', 'cold turkey', 'wild turkey'),
    'chili': ('chili pepper', 'chili peppers', 'chili con carne', 'chili sauce', 'chili powder', 'recipe', 'recipes'),
}
# Un gentilé suivi de ces mots désigne une langue ou une diaspora, pas le pays (« Spanish-language », « Chinese-American »)
LANGUAGE_NEXT = ('language', 'languages', 'speaking', 'speaker', 'speakers', 'american', 'americans', 'canadian',
                 'canadians')

def _all_demonyms() -> Dict[str, str]:
    """Gentilés écrits à la main (DEMONYMS, prioritaires), puis ceux de Wikidata pour les autres pays (addendum 113,
    `world_demonyms.py`, généré et daté) ; une table illisible est écartée et le journal le dit."""
    try:
        from Flask.lib.world_demonyms import WORLD_DEMONYMS
    except Exception as e:
        logger.warning('[OMEGA_ZONES] gentilés de Wikidata illisibles : %s', e)
        WORLD_DEMONYMS = {}
    hand = {_norm(d) for d in DEMONYMS}
    out = {d: cc for d, cc in WORLD_DEMONYMS.items() if _norm(d) not in hand}
    out.update(DEMONYMS)
    return out


ALL_DEMONYMS = _all_demonyms()
_DEMONYM_KEYS = {_norm(d) for d in ALL_DEMONYMS}
_LOWERCASE_DEMONYMS = {_norm(d) for d in ALL_DEMONYMS if d[:1].islower()}  # « français », « russe » : sans majuscule
_GAZETTEERS: Dict[int, tuple] = {}


def _capitalised(key: str, raw: str, word: Optional[str] = None) -> bool:
    """Le nom apparaît-il au moins une fois avec une majuscule initiale dans le texte brut (accents ignorés) ? Un nom
    composé l'est si l'un de ses mots en porte une (« l'île Maurice »), ou, avec `word`, si ce mot-là en porte une
    (« La Réunion » : « Réunion »). Les apostrophes typographiques séparent les mots, comme dans `_norm` (« Côte
    d’Ivoire » : avant le 14/11/2026, l'apostrophe disparaissait et le nom n'était pas lu)."""
    import re
    pat = r'[\W_]+'.join(re.escape(w) for w in key.split())
    plain = _strip_accents(re.sub(r"[\u2019\u2018`\u00b4]", "'", raw or ''))
    target = _norm(word) if word else None
    return any(any(w[:1].isupper() for w in re.split(r'[\W_]+', m.group(0)) if target is None or _norm(w) == target)
               for m in re.finditer(r'(?<![A-Za-z0-9])' + pat + r'(?![A-Za-z0-9])', plain, re.IGNORECASE))


def _capital_words() -> Dict[str, str]:
    """{nom normalisé : mot qui doit porter sa majuscule} (territoires, `sovereignty.capital_words`)."""
    if 'capital_words' not in _WORLD:
        from Flask.lib.sovereignty import capital_words
        _WORLD['capital_words'] = {_norm(k): v for k, v in capital_words().items()}
    return _WORLD['capital_words']


def _strip_accents(text: str) -> str:
    import unicodedata
    return unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()


def _by_usage(key: str, context: str) -> Optional[str]:
    """Homonyme que ni l'article ni l'émetteur ne tranchent : le pays que lui donne l'usage de la langue mesurée de
    l'article (LANGUAGE_USAGE), sinon None."""
    usage = LANGUAGE_USAGE.get(key)
    if not usage:
        return None
    from Flask.lib import emitter
    return usage.get(emitter.language(context) or '')


def _by_emitter(options: tuple, source: Optional[str], context: str) -> Optional[str]:
    """Homonyme que l'article laisse ambigu : le pays de l'émetteur, s'il est l'un des pays possibles (la presse locale
    omet la précision) et si la langue mesurée de l'article ne le contredit pas. Deux indices concordants, sinon None."""
    if not source:
        return None
    from Flask.lib import emitter
    cc = emitter.emitter_country(source)
    if cc not in options:
        return None
    lang = emitter.language(context)
    return cc if lang is not None and lang in EMITTER_LANGUAGES.get(cc, ()) else None


# Code postal français entre parenthèses après un nom de commune (décision de l'auteur du 29/11/2026, addendum 124) :
# « Résultats des élections municipales 2026 : Port-Louis (56290) » est Port-Louis du Morbihan, pas la capitale de
# Maurice. Cinq chiffres : départements 01 à 95, puis outre-mer 971 à 978 et 984 à 988, dont le code désigne le
# territoire (974 : La Réunion), compté pour la France ; seulement dans un article mesuré en français, où un nombre de
# cinq chiffres collé entre parenthèses après un nom suit cet usage (« Dow (44000) » n'est pas Nantes)
_FR_POSTCODE = re.compile(r'\(((?:0[1-9]|[1-8]\d|9[0-5])\d{3}|(?:97[1-8]|98[4-8])\d{2})\)')
_OVERSEAS_POSTCODES = {'971': 'GP', '972': 'MQ', '973': 'GF', '974': 'RE', '975': 'PM', '976': 'YT', '977': 'BL',
                       '978': 'MF', '984': 'TF', '986': 'WF', '987': 'PF', '988': 'NC'}


def _french_postcodes(norm: str, raw: str, display: Dict[str, str]) -> Dict[int, str]:
    """{position dans `norm` de l'espace qui précède le code (là où finit le nom de la commune) : lieu} pour les codes
    postaux français entre parenthèses de l'article : la France, ou le territoire d'outre-mer du code ; rien si
    l'article n'est pas mesuré en français."""
    codes = {m.group(1) for m in _FR_POSTCODE.finditer(raw or '')}
    if not codes:
        return {}
    from Flask.lib import emitter
    if emitter.language(raw) != 'fr':
        return {}
    out = {}
    for code in codes:
        cc = _OVERSEAS_POSTCODES.get(code[:3], 'FR')
        for m in re.finditer(rf' {code}\b', norm):
            out[m.start()] = display.get(cc, cc)
    return out


def place_matches(text: str, context: str = '', names: Optional[Dict[str, str]] = None,
                  source: Optional[str] = None, action: bool = False, institutions: bool = True) -> List[tuple]:
    """Lieux reconnus dans `text`, dans l'ordre : [(location canonique, priorité)]. `context` : titre et résumé bruts de
    l'article, qui tranchent les homonymes ; `source` : adresse du flux, dont le pays et la langue mesurée départagent un
    homonyme que l'article laisse ambigu. Un lieu qui ne désigne aucun pays (golfe du Mexique) est consommé sans
    rien désigner. `action` : lieux de l'action (`locate`) ; ni l'attaquant, ni le lieu de la
    parole ne comptent, et le pays d'une institution passe après les autres lieux (addenda 116 et 118). Sans `action`,
    les pays que le texte nomme, acteurs compris (`countries_in` : « Escalade militaire chinoise autour de Taïwan » →
    CN, TW)."""
    key = id(names)
    if key not in _GAZETTEERS:
        _GAZETTEERS.clear()
        _GAZETTEERS[key] = _gazetteer(names)
    pattern, entries, display, states = _GAZETTEERS[key]
    raw = context or text or ''
    ctx = f' {_norm(raw)} '
    norm = _norm(text or '')
    found, spans = [], []
    hard = []                                              # noms écrits qui ne désignent aucun lieu (« Maison Blanche »)
    posts, used = _french_postcodes(norm, raw, display), set()   # « Port-Louis (56290) » : une commune de France
    for m in pattern.finditer(norm):
        k = m.group(1)
        spans.append((m.start(), m.end()))
        canon, priority = entries[k]
        if canon is None:
            hard.append((m.start(), m.end()))
            continue
        if k in _DEMONYM_KEYS and any(f' {k} {w} ' in ctx for w in LANGUAGE_NEXT):
            continue                                       # langue ou diaspora
        if k not in _LOWERCASE_DEMONYMS and not _capitalised(k, raw):
            continue                                       # nom commun (« polish », « turkey »)
        if k in _capital_words() and not _capitalised(k, raw, _capital_words()[k]):
            continue                                       # « La réunion des ministres » (addendum 122)
        if any(f' {d} ' in ctx for d in COMMON_SENSES.get(k, ())):
            continue
        if priority == 0 and k not in states and any(norm[m.end():].startswith(f' {st}') for st in states):
            canon = display['US']                          # « Odessa, Texas » : une ville américaine
        if action and k in _DEMONYM_KEYS and _latin_attacker(norm, m.start(), m.end()):
            continue                                       # « Russian strikes on Kherson » (addendum 118)
        if action and priority == 1 and k not in _DEMONYM_KEYS and _latin_country_actor(norm, m.start(), m.end()):
            continue                                       # « El Salvador's troops » (addendum 118)
        if action and institutions and priority >= 1 and _latin_institution(norm, m.start(), m.end()):
            priority = INSTITUTION_PRIORITY                # « Russia's defence ministry » (addendum 118)
        if k in AMBIGUOUS:
            default, options = AMBIGUOUS[k]
            others = {cc for loc, _p in _plain_matches(pattern, entries, ctx, k) for cc in countries_named(loc, names)}
            confirmed = [cc for cc in options if cc in others]
            chosen = confirmed[0] if len(confirmed) == 1 else (_by_emitter(options, source, raw) or _by_usage(k, raw)
                                                                or default)
            if chosen is None:
                continue                                   # Georgia sans confirmation : aucun pays
            canon = display.get(chosen, chosen)
        if m.end() in posts:
            canon, priority = posts[m.end()], 0            # suivie d'un code postal français (addendum 124)
            used.add(m.end())
        found.append((m.start(), canon, priority))
    if action:
        world = world_matches(norm, raw, spans, found, display, states, names, text or '', hard)
        found = [f for f in found if not any(s <= f[0] < e for s, e, _c, _p in world)]   # « British » de « British Columbia »
        found += [(s, posts[e], 0) if e in posts else (s, canon, priority) for s, e, canon, priority in world]
        used |= {e for _s, e, _c, _p in world if e in posts}
    # une commune que les tables ne connaissent pas, ou dont l'homonyme reste indécis (« Valence (26000) ») : la France
    found += [(p, posts[p], 0) for p in sorted(set(posts) - used)]
    if action:
        found.sort(key=lambda f: f[0])
    found = [(canon, priority) for _start, canon, priority in found]
    from Flask.lib import russian
    if russian.has_cyrillic(text) and russian.available():
        found += russian_matches(text or '', display, action, institutions)
    return found


# Registre mondial des lieux (phase 1, décisions de l'auteur du 27/11/2026) : les localités de 15 000 habitants ou plus et
# les divisions de premier niveau de GeoNames, en écriture latine, générées par tools/build_world_places.py. Lu après
# les tables écrites, qui gardent leur sens, et seulement pour le lieu de l'action (`locate`).
_WORLD_REGISTRY: Dict[str, object] = {}
# Un homonyme que l'article ne tranche pas désigne le lieu le plus peuplé (décision de l'auteur du 24/11/2026), s'il
# l'est au moins 1,67 fois plus que le suivant (« 2/3 plus », décision de l'auteur du 28/11/2026) et s'il est aussi au
# moins aussi connu (articles Wikipédia) : la population ne dit pas de quel lieu parle la presse (Valencia du Venezuela,
# 1,62 million d'habitants, et d'Espagne, 824 000) ; sinon aucun (règle 8)
WORLD_DOMINANCE = 5 / 3
# Prépositions de lieu : un nom qui est aussi un mot courant du français, un nom de personne ou une marque ne compte
# qu'après l'une d'elles (« in Florence », « à Nancy » ; pas « Florence Pugh », « Toyota rappelle »)
WORLD_PREPOSITIONS = frozenset({'in', 'at', 'near', 'outside', 'around', 'across', 'into', 'inside', 'toward',
                                'towards', 'dans', 'vers', 'en'})
WORLD_PREPOSITION_PAIRS = frozenset({('pres', 'de'), ('pres', 'd'), ('autour', 'de'), ('autour', 'd'), ('abords', 'de'),
                                     ('abords', 'd'), ('environs', 'de'), ('environs', 'd'), ('loin', 'de'),
                                     ('loin', 'd'), ('large', 'de'), ('large', 'd'), ('outside', 'of'),
                                     ('outskirts', 'of'), ('north', 'of'), ('south', 'of'), ('east', 'of'),
                                     ('west', 'of')})
# Un lieu suivi de « in », « dans », « en » puis d'un lieu d'un autre pays est un homonyme de ce lieu-là, trop petit
# pour le registre (« Sosnovy Bor in the Kharkov Region » : un village de l'oblast de Kharkiv, pas la ville russe)
WORLD_INSIDE = frozenset({'in', 'dans', 'en'})


def _world_tables():
    if 'places' not in _WORLD_REGISTRY:
        import gzip
        import json
        import os
        import sys
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'world_places.json.gz')
        try:
            with gzip.open(path, 'rt', encoding='utf-8') as fh:
                data = json.load(fh)
            places = {k: (sys.intern(v[0]), sys.intern(v[1])) for k, v in data['places'].items()}
            ambiguous = {k: tuple((sys.intern(o[0]), sys.intern(o[1]), o[2], o[3] if len(o) > 3 else 0) for o in v)
                         for k, v in data['ambiguous'].items()}
            head, titled = frozenset(data['head']), frozenset(data.get('titled', ()))
            strict = frozenset(data.get('strict', ()))
        except Exception as e:                           # registre absent ou illisible : rien n'est deviné
            logger.warning('[OMEGA_ZONES] registre mondial des lieux illisible : %s', e)
            places, ambiguous, head, titled, strict = {}, {}, frozenset(), frozenset(), frozenset()
        _WORLD_REGISTRY['longest'] = max((len(k.split()) for k in list(places) + list(ambiguous)), default=0)
        _WORLD_REGISTRY['places'], _WORLD_REGISTRY['ambiguous'], _WORLD_REGISTRY['head'] = places, ambiguous, head
        _WORLD_REGISTRY['titled'], _WORLD_REGISTRY['strict'] = titled, strict
    return _WORLD_REGISTRY


# Mots de liaison d'un nom de lieu composé (« Saint-Laurent-du-Maroni », « Rio de Janeiro ») : sans majuscule
_WORLD_LINKS = frozenset({'of', 'the', 'and', 'on', 'upon', 'de', 'du', 'des', 'la', 'le', 'les', 'l', 'd', 'el', 'al',
                          'en', 'sur', 'et', 'y', 'am', 'an', 'der', 'im', 'in', 'del', 'di', 'da', 'do', 'dos', 'das',
                          'los', 'las', 'sous', 'aux', 's', 'au', 'a', 'e'})                  # « People's Republic »
# Un lieu suivi d'un autre nom propre est une partie d'un nom plus long (« David Lisnard », « Khor Mor », « Dakar
# Rally », « Jericho Turnpike », mesure du 27/11/2026), sauf si ce nom dit ce qu'est le lieu (« Kharkov Region »)
_WORLD_GEO_NOUNS = frozenset({'region', 'oblast', 'province', 'governorate', 'district', 'county', 'state', 'city',
                              'municipality', 'prefecture', 'island', 'islands', 'port', 'airport', 'bay', 'strait',
                              'river', 'valley', 'mountains', 'peninsula', 'coast', 'bridge', 'front', 'area',
                              'territory', 'republic', 'krai', 'raion', 'rayon', 'npp', 'refinery', 'border'})


# Mots à majuscule qui peuvent précéder un lieu sans faire partie de son nom
_WORLD_BEFORE = frozenset({'north', 'south', 'east', 'west', 'northern', 'southern', 'eastern', 'western', 'central',
                           'upper', 'lower', 'greater', 'downtown', 'occupied'})


def _sentence_initial(before: str) -> bool:
    """Le mot qui suit `before` est-il en tête de texte ou de phrase ?"""
    return not before.strip() or bool(re.search(r'[.!?:;"()\[\]\u2013\u2014\u00ab\u00bb\u201c\u2026\u2022|-]\s*$', before))


def _title_case(text: str) -> bool:
    """Titre à majuscules (« Russian Troops Liberate Two Communities ») : parmi au moins trois mots de quatre lettres ou
    plus après le premier, un sur dix au plus est en minuscules ; la majuscule d'un mot n'y dit rien. Les noms propres
    d'une phrase ordinaire n'en font pas un (« Protesters gathered in Manila on Sunday »)."""
    words = re.findall(r'[^\W\d_]{4,}', text or '')[1:]
    return len(words) >= 3 and sum(not w[:1].isupper() for w in words) <= 0.1 * len(words)


def _world_proper(k: str, text: str, strict: bool = False, known: frozenset = frozenset()) -> bool:
    """Le nom `k` est-il écrit comme un nom de lieu au moins une fois dans `text` ? Chacun de ses mots (sauf les mots de
    liaison) porte sa majuscule, il n'est pas un sigle (cinq lettres au plus, toutes capitales : « MAGA », « OTAN »,
    qui sont aussi des villes du Cameroun et du Nigeria), et, hors titre à majuscules, il n'est pas suivi d'un autre nom propre, possessif
    compris (« Prince George's County »), ni précédé d'un autre nom propre hors tête de phrase (« Nelson Mandela Bay »,
    « Barack Obama », « ABC's Four Corners » ; un pays ou une ville des tables écrites, `known`, n'en est pas un :
    « Russia's St. Petersburg »), ni de son préfixe (« Grande-Bretagne »). `strict` (un mot courant anglais ou un nom court, lieu notable : « Hamburg »,
    « Manila », « Qom ») : ni en tête de phrase, où la majuscule est grammaticale, ni après un autre mot à majuscule
    (« European Union », « Agent Orange »)."""
    pat = r'[\W_]+'.join(re.escape(w) for w in k.split())
    plain = _strip_accents(re.sub(r"[\u2019\u2018`\u00b4]", "'", text or ''))
    titled = _title_case(plain)
    for m in re.finditer(r'(?<![A-Za-z0-9])' + pat + r'(?![A-Za-z0-9])', plain, re.IGNORECASE):
        ws = [w for w in re.split(r'[\W_]+', m.group(0)) if w]
        letters = ''.join(ws)
        if 1 < len(letters) <= 5 and letters.isupper():
            continue                                       # sigle ; pas un lieu en capitales (« DUMAGUETE CITY — »)
        if not ws[0][:1].isupper() or not all(w[:1].isupper() or w.lower() in _WORLD_LINKS for w in ws):
            continue                                       # « Spanish village » : pas un nom propre
        before = plain[:m.start()]
        initial = _sentence_initial(before)
        joined = re.search(r'([^\W\d_][\w]*)-$', before)
        if joined and joined.group(1)[:1].isupper():
            continue                                       # « Grande-Bretagne » : pas la Bretagne
        tail = re.match(r'-([^\W\d_][\w]*)', plain[m.end():])
        if tail and tail.group(1)[:1].isupper() and _norm(tail.group(1)) not in known \
                and not _world_named(_norm(tail.group(1))):
            continue                                       # « Porto-Vecchio » ; pas « Lisichansk-Lugansk »
        if not titled:
            nxt = re.match(r"(?:'s)?[ \t]+([^\W\d_][\w-]*)", plain[m.end():])
            if nxt and nxt.group(1)[:1].isupper() and nxt.group(1).lower() not in _WORLD_GEO_NOUNS:
                continue                                   # « à David Lisnard »
            prev = re.search(r"([^\W\d_][\w-]*)(?:'s)?[ \t]+$", before)
            if prev and prev.group(1)[:1].isupper() and prev.group(1).lower() not in _WORLD_BEFORE \
                    and _norm(prev.group(1)) not in known and not _sentence_initial(before[:prev.start()]):
                continue                                   # « Nelson Mandela Bay », « l'ONG Save the Children »
        if strict and initial:
            continue                                       # tête de phrase : la majuscule est grammaticale
        return True
    return False


def _world_named(k: str) -> bool:
    tables = _world_tables()
    return k in tables['places'] or k in tables['ambiguous']


def _world_known() -> frozenset:
    """Noms d'un mot des tables écrites (pays, gentilés, villes) : un lieu qui les suit n'est pas une partie de leur nom
    (« Russia's St. Petersburg », « Ukraine's Zaporizhzhia »)."""
    if 'known' not in _WORLD_REGISTRY:
        entries = next(iter(_GAZETTEERS.values()))[1] if _GAZETTEERS else {}
        _WORLD_REGISTRY['known'] = frozenset(k for k in entries if ' ' not in k)
    return _WORLD_REGISTRY['known']


def _world_scan(norm: str, text: str, spans: List[tuple], hard: List[tuple] = ()) -> List[tuple]:
    """Noms du registre dans un texte normalisé `norm` (texte brut : `text`) : [(début, fin, indice du premier mot,
    indice après le dernier, clé)], le nom le plus long d'abord. Un nom des tables écrites (`spans`) garde son sens, sauf
    s'il est une partie d'un nom plus long du registre (« British Columbia », pas « British ») : le nom composé passe
    avant ses parties, comme dans les tables. Un nom doit être écrit comme un nom de lieu (`_world_proper`) ; un nom
    marqué (`head`) doit suivre une préposition de lieu ; un nom composé de mots courants (`titled` : « Cape Town »)
    ne compte pas dans un titre à majuscules."""
    tables = _world_tables()
    places, ambiguous, head, longest = tables['places'], tables['ambiguous'], tables['head'], tables['longest']
    if not longest:
        return []
    words = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r'\S+', norm)]
    tokens = [w for _s, _e, w in words]
    lowered = (text or '').lower()
    titled = _title_case(_strip_accents(text or ''))
    known = _world_known()
    out, i = [], 0
    while i < len(tokens):
        size = 0
        for n in range(min(longest, len(tokens) - i), 0, -1):
            k = ' '.join(tokens[i:i + n])
            if k not in places and k not in ambiguous:
                continue
            start, end = words[i][0], words[i + n - 1][1]
            inside = [(s, e) for s, e in spans if s < end and start < e]
            if any(s < start or e > end or (s, e) == (start, end) for s, e in inside) \
                    or any(s < end and start < e for s, e in hard):
                continue                                   # nom des tables écrites, à cheval sur l'un d'eux, ou nom écrit
                                                           # qui ne désigne aucun lieu (« la Maison Blanche »)
            if (titled and k in tables['titled']) or not _world_proper(k, text, k in tables['strict'], known):
                continue
            if k in head:
                before = tokens[max(0, i - 2):i]
                after_a = i and tokens[i - 1] == 'a' and 'à' in lowered     # « à Nancy », pas « a Nancy »
                if not (after_a or (before and before[-1] in WORLD_PREPOSITIONS)
                        or tuple(before) in WORLD_PREPOSITION_PAIRS):
                    continue
            size = n
            break
        if not size:
            i += 1
            continue
        out.append((words[i][0], words[i + size - 1][1], i, i + size, ' '.join(tokens[i:i + size])))
        i += size
    return out


_WORLD_COUNTRIES: Dict[tuple, List[str]] = {}


def _countries_of_place(location: str, names: Optional[Dict[str, str]]) -> List[str]:
    """`countries_named`, mémorisé pour le registre (il reconstruit l'index des pays à chaque appel : 7 ms par article
    lu, essai du 27/11/2026). Les tables ne changent pas pendant la vie du processus."""
    key = (id(names), location)
    if key not in _WORLD_COUNTRIES:
        if len(_WORLD_COUNTRIES) > 50_000:
            _WORLD_COUNTRIES.clear()
        _WORLD_COUNTRIES[key] = countries_named(location, names)
    return _WORLD_COUNTRIES[key]


def _world_place(place: str, display: Dict[str, str]) -> str:
    return display.get(place, place) if len(place) == 2 and place.isupper() else place


def world_matches(norm: str, raw: str, spans: List[tuple], found: List[tuple], display: Dict[str, str],
                  states: Set[str], names: Optional[Dict[str, str]] = None, text: str = '',
                  hard: Optional[List[tuple]] = None) -> List[tuple]:
    """Lieux du registre mondial dans `norm` (texte normalisé), hors des noms déjà lus par les tables écrites (`spans`) :
    [(début, fin, location canonique, priorité 0)]. `found` : lieux des tables écrites, [(début, location, priorité)]. Un
    homonyme désigne le lieu de même pays ou de même division qu'un autre lieu de l'article (`raw`), à défaut le plus
    peuplé s'il l'est nettement (WORLD_DOMINANCE) et au moins aussi connu, sinon rien. Un lieu suivi de « in X » où X est d'un autre pays ne
    compte pas (un homonyme trop petit pour le registre)."""
    tables = _world_tables()
    hits = _world_scan(norm, text or raw, spans, hard or [])
    if not hits:
        return []
    places, ambiguous = tables['places'], tables['ambiguous']
    tokens = norm.split()
    out = []
    context = None
    for start, end, _i, j, k in hits:
        if k in places:
            place, _divs = places[k]
            canon = _world_place(place, display)
        else:
            if context is None:
                context = _world_context(raw, names, display)
            canon = _world_resolve(ambiguous[k], context, display)
            if canon is None:
                continue
        if any(norm[end:].startswith(f' {st}') for st in states) and k not in states:
            canon = display.get('US', canon)              # « Victoria, Texas » : une ville américaine
        out.append((start, end, j, canon))
    every = sorted([(s, c) for s, c, _p in found] + [(s, c) for s, _e, _j, c in out], key=lambda f: f[0])
    kept = []
    for start, end, j, canon in out:
        if j < len(tokens) and tokens[j] in WORLD_INSIDE:
            limit = len(' '.join(tokens[:min(j + 5, len(tokens))]))
            after = [c for s, c in every if len(' '.join(tokens[:j + 1])) <= s <= limit]
            there = set(_countries_of_place(after[0], names)) if after else set()
            if there and not there & set(_countries_of_place(canon, names)):
                continue                                   # « Sosnovy Bor in the Kharkov Region »
        kept.append((start, end, canon, 0))
    return kept


def _world_context(raw: str, names: Optional[Dict[str, str]], display: Dict[str, str]) -> Set[str]:
    """Pays et divisions des lieux non ambigus de l'article (tables écrites et registre), pour trancher un homonyme."""
    pattern, entries, _display, _states = _GAZETTEERS[id(names)]
    ctx = _norm(raw or '')
    codes: Set[str] = set()
    spans, hard = [], []
    for m in pattern.finditer(ctx):
        spans.append((m.start(), m.end()))
        canon = entries[m.group(1)][0]
        if canon is None:
            hard.append((m.start(), m.end()))
        elif m.group(1) not in AMBIGUOUS:
            codes |= set(_countries_of_place(canon, names))
            own = _territory_labels().get(_norm(canon))
            if own:                                        # un territoire : son code aussi (« San Juan, Puerto Rico »)
                codes.add(own)
    places = _world_tables()['places']
    for _s, _e, _i, _j, k in _world_scan(ctx, raw, spans, hard):
        if k in places:
            divs = places[k][1].split()
            codes |= set(divs) | {d.split('.')[0] for d in divs}
    return codes


def _world_resolve(options: tuple, context: Set[str], display: Dict[str, str]) -> Optional[str]:
    """Lieu d'un homonyme : celui que l'article confirme, à défaut le plus peuplé s'il l'est au moins WORLD_DOMINANCE
    fois plus que le suivant et s'il est au moins aussi connu (sa notoriété inconnue ne compte pas contre lui : Florence
    d'Italie, dont l'élément Wikidata porte un autre identifiant GeoNames) ; aucun si l'un des lieux en jeu est une
    division sans population."""
    def codes(o):
        divs = o[1].split()
        return set(divs) | {d.split('.')[0] for d in divs}
    confirmed = [o for o in options if codes(o) & context]
    pool = confirmed or list(options)
    if len(pool) == 1:
        return _world_place(pool[0][0], display)

    def one_state():
        # des homonymes qui relèvent tous du même État le désignent (« Saint-Denis » : Seine-Saint-Denis ou La Réunion,
        # la France ; addendum 122), le lieu restant indécis
        states = {state_of(o[0]) for o in pool}
        state = next(iter(states)) if len(states) == 1 else None
        return display.get(state, state) if state and len(state) == 2 and state.isupper() else None
    if any(o[2] is None for o in pool):
        return one_state()
    pool.sort(key=lambda o: -o[2])
    known = pool[0][3] > 0                         # notoriété inconnue (pas d'élément Wikidata relevé) : la population seule
    if pool[0][2] >= WORLD_DOMINANCE * pool[1][2] and (not known or pool[0][3] >= pool[1][3]):
        return _world_place(pool[0][0], display)
    return one_state()


_RU: Dict[str, tuple] = {}
# Tournure impersonnelle de la presse russe (décision de l'auteur du 23/11/2026, addendum 116) : « В России оценили… »,
# « В Ливии заявили… » nomment le lieu de celui qui parle, pas celui de l'action. Un lieu introduit par « в/во » (un mot
# au plus entre les deux : « в МИД России ») et suivi d'un verbe de parole ne situe pas l'article ; le lieu suivant le
# fait, sinon aucun (règle 8). Verbes à leur forme de base (pymorphy3), les deux aspects.
RU_SPEECH_VERBS = frozenset({
    'заявить', 'заявлять', 'оценить', 'оценивать', 'сообщить', 'сообщать', 'рассказать', 'рассказывать', 'потребовать',
    'требовать', 'предупредить', 'предупреждать', 'призвать', 'призывать', 'ответить', 'отвечать', 'назвать', 'называть',
    'раскрыть', 'раскрывать', 'обвинить', 'обвинять', 'допустить', 'допускать', 'высказаться', 'высказываться',
    'отреагировать', 'реагировать', 'усомниться', 'сомневаться', 'объяснить', 'объяснять', 'считать', 'отметить',
    'отмечать', 'указать', 'указывать', 'признать', 'признавать', 'опровергнуть', 'опровергать', 'пригрозить',
    'грозить', 'пообещать', 'обещать', 'выразить', 'выражать', 'прокомментировать', 'комментировать', 'констатировать',
    'заговорить', 'говорить', 'увидеть', 'видеть', 'прокомментировать', 'анонсировать', 'пожаловаться', 'посчитать',
    'возмутиться', 'осудить', 'осуждать', 'раскритиковать', 'критиковать', 'спрогнозировать', 'предсказать',
})


# Seuls mots admis entre « в » et le pays (« в МИД России заявили ») : une institution. Ailleurs, « в » ne l'introduit
# pas (« Кандидат в президенты Франции пригрозил… » : mesure du serveur du 24/11/2026)
RU_SPEAKER_INSTITUTIONS = frozenset({
    'мид', 'минобороны', 'министерство', 'минфин', 'минэнерго', 'правительство', 'парламент', 'администрация',
    'посольство', 'генштаб', 'сенат', 'конгресс', 'госдума', 'кремль', 'руководство', 'ведомство', 'разведка',
    'спецслужба', 'штаб', 'офис', 'совбез', 'минюст', 'генпрокуратура', 'прокуратура',
})


def _speaker_place(tokens: List[str], start: int, end: int) -> bool:
    """Le lieu des mots `tokens[start:end]` est-il celui de la parole (« в X заявили », « в МИД X заявили ») ?"""
    if end >= len(tokens) or tokens[end] not in RU_SPEECH_VERBS:
        return False
    if start >= 1 and tokens[start - 1] == 'в':
        return True
    return start >= 2 and tokens[start - 2] == 'в' and tokens[start - 1] in RU_SPEAKER_INSTITUTIONS


def _attacker(k: str, entry: tuple, found: list, start: int, end: int) -> bool:
    """Les mots `found[start:end]` (selon `russian.tokens`) désignent-ils l'attaquant ou la nationalité d'un acteur
    armé plutôt que le lieu (addendum 116) ? Un adjectif national juste devant un nom d'attaque ou d'acteur armé
    (« российского удара » : Камышеваха est en Ukraine ; « украинские беспилотники атаковали Краснодарский край »), un
    pays ou une capitale juste après un acteur armé (« ВС России ударили по … на Украине ») ou sujet d'un verbe d'attaque
    conjugué (« Украина атаковала » ; « Украину атаковали » situe en Ukraine)."""
    from Flask.lib import russian
    kind, _value, _priority, lower_ok, _form = entry
    if kind != 'cc':
        return False
    following = found[end][0] if end < len(found) else None
    if lower_ok:                                       # adjectif seulement : « ужаснувшей россиян атаке » (les
        if not found[start][0].endswith('кии'):         # victimes) situe en Russie (mesure du 24/11/2026)
            return False
        return following in russian.keys('ATTACK_NOUNS') or following in russian.keys('ARMED_NOUNS')
    if k in _ru_tables()['iso']:
        return False                                   # une localité ou un oblast : la cible (« Белгород атаковали »)
    if start >= 1 and found[start - 1][0] in russian.keys('ARMED_NOUNS'):
        return True
    return russian.attacker_role(found, start, end)


# Un lieu qui est aussi un nom commun (« Орёл », « Курган », « Свобода ») ne compte qu'après une préposition de lieu
# (« в Орле », « по Кургану ») : en tête de phrase c'est peut-être l'aigle, et une majuscule dans la phrase peut être
# celle d'un nom propre (« «Радио Свобода» » situait en Russie : mesure du 24/11/2026)
RU_PLACE_PREPOSITIONS = frozenset({'в', 'во', 'на', 'под', 'над', 'из', 'у', 'около', 'близ', 'возле', 'к', 'ко', 'по',
                                   'от', 'до', 'через', 'за', 'под', 'вблизи', 'окрестность'})


# Un nom suivi d'un mot de quartier ou de voie est celui d'un district ou d'une rue, pas d'une localité (« в Петровском
# районе Донецка » situait en Russie, par Petrovsk de la région de Saratov : mesure du 24/11/2026)
RU_STREET_WORDS = frozenset({'раион', 'микрораион', 'округ', 'улица', 'проспект', 'площадь', 'переулок', 'шоссе',
                             'бульвар', 'набережная', 'вокзал', 'аэропорт'})


# Un nom entre guillemets est celui d'une unité, d'un navire, d'un club (« «Азов» », « «Москва» »), sauf après un nom de
# lieu (« в порт "Одесса" » : mesure du 24/11/2026)
RU_PLACE_NOUNS = frozenset({'порт', 'город', 'поселок', 'село', 'деревня', 'станица', 'станция', 'аэродром', 'курорт',
                            'гавань', 'хутор'})


# Le pays d'une institution ou d'un responsable dit à qui elle appartient, pas où l'action se passe (décisions de l'auteur
# du 26/11/2026, addendum 118) : « Министерство обороны России сообщило » sur des frappes en Ukraine, « Посол России в
# Южной Корее », « Russia's defence ministry », « le ministère russe de la Défense ». Un tel pays ne situe pas l'article,
# même seul ; la règle vaut pour les actes qu'une institution rapporte ou ordonne (conflits, crises diplomatiques,
# sanctions), pas pour la vie politique de son pays (`event_detector_tasks.INSTITUTION_TYPES`).
INSTITUTION_PRIORITY = 3
RU_INSTITUTION_HEADS = frozenset({
    'министерство', 'минобороны', 'мид', 'минфин', 'минэнерго', 'минюст', 'минэкономразвития', 'правительство', 'кабмин',
    'посол', 'посольство', 'консульство', 'постпред', 'постпредство', 'представитель', 'спецпосланник', 'посланник',
    'делегация', 'президент', 'премьер', 'министр', 'глава', 'власть', 'лидер', 'канцлер', 'секретарь', 'спикер',
    'совбез', 'генпрокуратура', 'прокуратура', 'госдеп', 'администрация', 'дипломат', 'парламент', 'руководство',
    'коллега',
})
RU_INSTITUTION_COMPLEMENTS = frozenset({
    'оборона', 'иностранныи', 'дело', 'финансы', 'юстиция', 'энергетика', 'внутреннии', 'экономическии', 'развитие',
    'чрезвычаиныи', 'ситуация', 'безопасность', 'совет', 'пресс', 'президент', 'министр', 'премьер', 'генеральныи',
    'мид', 'посольство',
})
LATIN_INSTITUTION_HEADS = frozenset({
    'ministry', 'minister', 'ministers', 'president', 'presidency', 'government', 'ambassador', 'embassy', 'envoy',
    'spokesman', 'spokeswoman', 'spokesperson', 'authorities', 'officials', 'official', 'premier', 'chancellor', 'leader',
    'delegation', 'diplomat', 'diplomats', 'consulate', 'parliament', 'ministere', 'ministre', 'gouvernement',
    'ambassadeur', 'ambassade', 'emissaire', 'autorites', 'diplomatie', 'chancelier', 'dirigeant', 'dirigeants',
    'consulat', 'parlement', 'presidence', 'counterpart', 'counterparts', 'homologue', 'homologues',
})
LATIN_INSTITUTION_COMPLEMENTS = frozenset({
    's', 'of', 'the', 'foreign', 'defence', 'defense', 'interior', 'prime', 'deputy', 'economy', 'finance', 'energy',
    'state', 'national', 'security', 'top', 'de', 'du', 'des', 'la', 'l', 'd', 'le', 'affaires', 'etrangeres',
    'armees', 'interieur', 'porte', 'parole', 'premier',
})


def _ru_institution(tokens: List[str], start: int, end: int, adjective: bool) -> bool:
    """Le pays `tokens[start:end]` est-il celui d'une institution (« Министерство обороны России », « глава МИД
    России », « российский МИД ») ?"""
    if adjective:
        j = end
        while j < len(tokens) and j < end + 3 and tokens[j] in RU_INSTITUTION_COMPLEMENTS - RU_INSTITUTION_HEADS:
            j += 1
        return j < len(tokens) and tokens[j] in RU_INSTITUTION_HEADS
    j = start - 1
    while j >= 0 and j >= start - 4:
        if tokens[j] in RU_INSTITUTION_HEADS:
            return not (j >= 2 and tokens[j - 2] == 'кандидат' and tokens[j - 1] == 'в')   # « Кандидат в президенты »
        if tokens[j] not in RU_INSTITUTION_COMPLEMENTS:
            return False
        j -= 1
    return False


def _latin_institution(norm: str, start: int, end: int) -> bool:
    """Un pays ou un gentilé d'un texte latin normalisé est-il celui d'une institution ? « russia s defence ministry »,
    « the president of ukraine », « le ministere russe de la defense », « l ambassade de france »."""
    after = norm[end:].split()[:4]
    for w in after:
        if w in LATIN_INSTITUTION_HEADS:
            return True
        if w not in LATIN_INSTITUTION_COMPLEMENTS:
            break
    before = norm[:start].split()[-6:]
    for w in reversed(before):
        if w in LATIN_INSTITUTION_HEADS:
            return True
        if w not in LATIN_INSTITUTION_COMPLEMENTS:
            break
    return False


# L'attaquant ou la nationalité d'un acteur armé ne situe pas l'article (décision de l'auteur du 26/11/2026, addendum
# 118, comme en russe à l'addendum 116) : « Russian strikes on Kherson » situait en Russie ; le gentilé précède le mot en
# anglais, le suit en français (« frappes russes », « l'armée israélienne »)
EN_ATTACK_WORDS = frozenset({
    'strike', 'strikes', 'airstrike', 'airstrikes', 'attack', 'attacks', 'drone', 'drones', 'missile', 'missiles',
    'forces', 'troops', 'troop', 'army', 'military', 'shelling', 'bombardment', 'bombing', 'bombings', 'offensive',
    'soldiers', 'soldier', 'navy', 'warplanes', 'warplane', 'jets', 'artillery', 'raid', 'raids', 'assault', 'invasion',
    'occupation', 'occupying', 'fighters', 'militants', 'militia', 'gunfire', 'rocket', 'rockets',
    'warship', 'warships', 'corvette', 'frigate', 'submarine', 'destroyer', 'cruiser',     # mesure du 26/11/2026
})
EN_ATTACK_BETWEEN = frozenset({'air', 'drone', 'missile', 'ballistic', 'massive', 'overnight', 'naval', 'special',
                               'armed', 'military', 'cruise'})
FR_ATTACK_WORDS = frozenset({
    'frappe', 'frappes', 'attaque', 'attaques', 'drone', 'drones', 'missile', 'missiles', 'forces', 'troupes', 'armee',
    'armees', 'militaires', 'militaire', 'soldats', 'soldat', 'bombardement', 'bombardements', 'offensive', 'tirs', 'raid',
    'raids', 'assaut', 'invasion', 'occupation', 'aviation', 'marine', 'artillerie', 'chars', 'avions', 'roquettes',
    'corvette', 'fregate', 'marin', 'navire',
})
FR_ATTACK_BETWEEN = frozenset({'aerienne', 'aeriennes', 'aerien', 'aeriens', 'massive', 'massives', 'nocturne',
                               'nocturnes', 'armees', 'speciales'})


def _latin_attacker(norm: str, start: int, end: int) -> bool:
    """Le gentilé est-il celui de l'attaquant ou d'un acteur armé (« russian strikes », « frappes russes ») ?"""
    after = norm[end:].split()[:2]
    if after and (after[0] in EN_ATTACK_WORDS or (after[0] in EN_ATTACK_BETWEEN and after[1:2]
                                                  and after[1] in EN_ATTACK_WORDS)):
        return True
    before = norm[:start].split()[-2:]
    if before and (before[-1] in FR_ATTACK_WORDS or (before[-1] in FR_ATTACK_BETWEEN and len(before) == 2
                                                     and before[0] in FR_ATTACK_WORDS)):
        return True
    return False


_LATIN_LINKS = frozenset({'of', 'the', 'de', 'du', 'des', 'la', 'l', 'd'})


def _latin_country_actor(norm: str, start: int, end: int) -> bool:
    """Un nom de pays est-il celui d'un acteur armé ? « el salvador s troops », « the forces of russia », « les troupes
    du salvador », « l armee de la russie » (mesure du 27/11/2026 : « Haiti's prime minister… El Salvador's troops »)."""
    after = norm[end:].split()[:3]
    if len(after) >= 2 and after[0] == 's' and (after[1] in EN_ATTACK_WORDS or (
            after[1] in EN_ATTACK_BETWEEN and len(after) == 3 and after[2] in EN_ATTACK_WORDS)):
        return True
    before = norm[:start].split()[-3:]
    while before and before[-1] in _LATIN_LINKS:
        before.pop()
    return len(before) < len(norm[:start].split()[-3:]) and bool(before) and (
        before[-1] in EN_ATTACK_WORDS or before[-1] in FR_ATTACK_WORDS)


def _ru_tables():
    if 'entries' not in _RU:
        try:
            from Flask.lib import russian_places as rp
            _RU['entries'], _RU['ambiguous'] = rp.RU_PLACES, getattr(rp, 'RU_AMBIGUOUS', {})
            _RU['iso'], _RU['head'] = getattr(rp, 'RU_ISO', {}), getattr(rp, 'RU_HEAD_SENSITIVE', frozenset())
        except Exception as e:
            logger.warning('[OMEGA_ZONES] lieux russes illisibles : %s', e)
            _RU['entries'], _RU['ambiguous'], _RU['iso'], _RU['head'] = {}, {}, {}, frozenset()
        _RU['longest'] = max((len(k.split()) for k in list(_RU['entries']) + list(_RU['ambiguous'])), default=0)
    return _RU


def russian_matches(text: str, display: Dict[str, str], action: bool = True, institutions: bool = True) -> List[tuple]:
    """Lieux russes d'un texte (addendum 115), dans l'ordre : [(location canonique, priorité)], sur les formes de base
    des mots (`russian.lemmatize`), le nom le plus long d'abord. Un pays, une capitale ou un lieu doit porter sa
    majuscule dans le texte ; un gentilé ou un adjectif s'écrit en minuscules en russe ; un lieu qui est aussi un nom
    commun (« Орёл ») ne compte qu'après une préposition de lieu. Ni le lieu de la parole, ni l'attaquant ne situent l'article.
    Un nom que portent des lieux différents (« Покровск ») désigne celui dont un autre lieu de l'article partage la
    division, et à défaut le plus peuplé (décision de l'auteur du 24/11/2026, addendum 117)."""
    from Flask.lib import russian
    tables = _ru_tables()
    entries, ambiguous, longest = tables['entries'], tables['ambiguous'], tables['longest']
    if not longest:
        return []
    found = russian.tokens(text)
    tokens = [t for t, _c, _w in found]
    caps = [c for _t, c, _w in found]
    initial, in_quotes = russian.initials(text), russian.quoted(text)
    out, pending, divisions = [], [], set()
    i = 0
    while i < len(tokens):
        for size in range(min(longest, len(tokens) - i), 0, -1):
            k = ' '.join(tokens[i:i + size])
            if k in entries or k in ambiguous:
                break
        else:
            i += 1
            continue
        end = i + size
        entry = entries.get(k)
        lower_ok = entry[3] if entry else False
        skip = ((not lower_ok and not caps[i])                          # nom commun (« газа » : du gaz)
                or (k in tables['head'] and (initial[i] or i == 0 or tokens[i - 1] not in RU_PLACE_PREPOSITIONS))
                or (in_quotes[i] and not (i and tokens[i - 1] in RU_PLACE_NOUNS))   # « «Азова» » ; pas « порт «Одесса» »
                or (end < len(tokens) and tokens[end] in RU_STREET_WORDS)     # « в Петровском районе Донецка »
                or (action and _speaker_place(tokens, i, end))           # « В России заявили » (addendum 116)
                or (action and entry is not None and _attacker(k, entry, found, i, end)))   # « российского удара »
        if not skip:
            if entry is None:
                pending.append((len(out), k))
                out.append(None)
            elif entry[0] == 'none':
                pass                                       # « Гибралтарский пролив » : un détroit, ni lieu ni pays
            else:
                kind, value, priority, _l, _f = entry
                if (action and institutions and kind == 'cc' and k not in tables['iso']
                        and _ru_institution(tokens, i, end, entry[3])):
                    priority = INSTITUTION_PRIORITY                # « Минобороны России », « посол России »
                out.append((display.get(value, value) if kind == 'cc' else value, priority))
                divisions |= set(tables['iso'].get(k, ()))
        i = end
    for slot, k in pending:
        options = [(place, codes, size) for place, codes, size in ambiguous[k]]
        confirmed = [o for o in options if divisions & set(o[1])] or options
        confirmed.sort(key=lambda o: -o[2])
        if len(confirmed) == 1 or confirmed[0][2] > confirmed[1][2]:
            place = confirmed[0][0]                # confirmé par l'article, ou à défaut le plus peuplé
            is_cc = len(place) == 2 and place.isupper()
            out[slot] = (display.get(place, place) if is_cc else place, 0)
    return [m for m in out if m is not None]


def _plain_matches(pattern, entries, ctx: str, skip: str) -> List[tuple]:
    """Autres lieux non ambigus du contexte (pour confirmer un homonyme)."""
    return [entries[m.group(1)] for m in pattern.finditer(ctx)
            if m.group(1) != skip and m.group(1) not in AMBIGUOUS and entries[m.group(1)][0] is not None]


def countries_named(location: Optional[str], names: Optional[Dict[str, str]] = None) -> List[str]:
    """Pays qu'une localisation désigne : le pays nommé (Iran → IR, pas tout le golfe Persique ; Israël → IL, même si
    son nom est aussi un lieu de théâtre), ou ceux d'un lieu infranational (Gaza → IL, PS) ; aucun pour un détroit, une
    mer, une région ou « Global »."""
    import re
    loc = (location or '').strip()
    if not loc:
        return []
    countries, places = _country_index(names), _place_index()
    place_countries = {_norm(k): v for k, v in PLACE_COUNTRIES.items()}

    territories = _territory_labels()

    def exact(part):
        key = _norm(part)
        if not key or key in _GLOBAL_NAMES:
            return []
        if key in countries:                       # un pays nommé, même lieu de théâtre (Israël, Liban, Syrie : 28/10/2026)
            return [countries[key]]
        if key in territories:                     # un territoire lu par le registre (« La Réunion »)
            return [territories[key]]
        if key in places and key not in place_countries:
            return []                              # détroit, mer, région : aucun pays (« Mer de Chine » n'est pas la Chine)
        return list(place_countries.get(key, [])) or None

    # Un territoire désigne son État (décisions de l'auteur du 29/11/2026, addendum 122 : Nouméa → France)
    whole = exact(loc)
    if whole is not None:
        return states_of(whole)
    parts = [exact(p) for p in re.split(r'[/,;]', loc) if p.strip()]
    if any(p is not None for p in parts):          # « Ukraine / Russie » : les deux pays
        return states_of([cc for p in parts if p for cc in p])
    from Flask.lib.omega_graph import _match_tokens
    toks = frozenset(_match_tokens(loc))
    if toks:
        for name, cc in countries.items():
            if frozenset(_match_tokens(name)) == toks or frozenset(_match_tokens(cc)) == toks:
                return states_of([cc])
    return []


def sovereignty_of(location: Optional[str], names: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """Repère de souveraineté d'une localisation (règle 4 de l'auteur du 29/11/2026, addendum 122) : statut, de jure
    (None : disputé), de facto, revendications, note et date de la table, avec les noms français des pays et le
    rattachement retenu (`attached_to`, ce que `countries_named` rend). None sans problème de souveraineté connu. Une
    localisation composée prend le repère de sa première partie qui en a un."""
    from Flask.lib import sovereignty
    loc = (location or '').strip()
    if not loc:
        return None
    by_place = {_norm(k): k for k in list(sovereignty.MARKERS) + list(sovereignty._MARKER_ALIASES) if len(k) > 2}
    countries = _country_index(names)
    for part in [loc] + [p for p in re.split(r'[/,;]', loc) if p.strip()]:
        key = _norm(part)
        marker = sovereignty.marker_for(by_place.get(key)) if key in by_place else None
        if marker is None:
            code = countries.get(key) or _territory_labels().get(key)
            marker = sovereignty.marker_for(code)
        if marker is not None:
            if id(names) not in _GAZETTEERS:
                _GAZETTEERS.clear()
                _GAZETTEERS[id(names)] = _gazetteer(names)
            display = _GAZETTEERS[id(names)][2]

            def named(codes):
                return [display.get(c, c) for c in codes or []]
            authority = [marker['de_facto_authority']] if marker.get('de_facto_authority') else []
            marker.update({'attached_to': countries_named(part, names), 'de_jure_names': named(marker['de_jure']),
                           'de_facto_names': named(marker['de_facto']) + authority,   # « autorités séparatistes »
                           'claimant_names': named(marker['claimants'])})
            marker['attached_to_names'] = named(marker['attached_to'])
            return marker
    return None


def country_label(code: str, names: Optional[Dict[str, str]] = None) -> str:
    """Nom d'un pays tel que `locate` le rend (« US » → « États-Unis »), ou le code s'il est inconnu."""
    if id(names) not in _GAZETTEERS:
        _GAZETTEERS.clear()
        _GAZETTEERS[id(names)] = _gazetteer(names)
    return _GAZETTEERS[id(names)][2].get(code, code)


def countries_in(text: Optional[str], names: Optional[Dict[str, str]] = None) -> List[str]:
    """Pays que nomme un texte libre (titre d'événement, cause d'une chaîne), gentilés compris : « Escalade militaire
    chinoise autour de Taïwan » → CN, TW. Aucun lieu reconnu : liste vide."""
    out = []
    for loc, _p in place_matches(text or '', names=names):
        for cc in countries_named(loc, names):
            if cc not in out:
                out.append(cc)
    return out


# Ce qui suit ces mots, dans le titre d'une sanction, est ce qu'elle vise (« Sanctions américaines contre le Rwanda »)
_SANCTION_TARGET = re.compile(r"\b(?:contre|visant|against|targeting)\b(.*)$")


def sanction_targets(text: Optional[str], names: Optional[Dict[str, str]] = None) -> List[str]:
    """Pays visés par une sanction, lus par leur nom après « contre », « visant », « against » ou « targeting » ; jamais
    par un gentilé (« l'embargo américain » ne vise pas les États-Unis ; « des commandants soudanais » ne nomme pas le
    Soudan comme cible d'État) ni par le pays émetteur. Aucun pays nommé : liste vide (la cible n'est pas établie)."""
    m = _SANCTION_TARGET.search(_norm(text or ''))
    if not m:
        return []
    target = f' {m.group(1)} '
    out = []
    for name, cc in sorted(_country_index(names).items(), key=lambda kv: -len(kv[0])):
        if len(name) >= 4 and f' {name} ' in target and cc not in out:
            out.append(cc)
            target = target.replace(f' {name} ', ' ')
    return out


# Contrôles à l'exportation (addendum 84) : la destination suit « vers », « à destination de », « to » ou « towards »
# après le mot d'exportation (« interdiction d'exporter du gallium vers les États-Unis », « gallium exports to the US »)
_EXPORT_WORD = re.compile(r"\b(?:export\w*|exportation\w*|exporter)\b")
_EXPORT_TARGET = re.compile(r"\b(?:export\w*|exportation\w*|exporter)\b(?:\s+\S+){0,6}?\s+"
                            r"(?:vers|to|towards|a destination d\S*)\b(.*)$")
_EU_NAMES = (' ue ', ' union europeenne ', ' european union ', ' eu ')   # « Europe » n'est pas l'Union


def is_export_control(text: Optional[str]) -> bool:
    """Le titre parle-t-il d'exportations (interdiction, restriction, contrôle) ?"""
    return bool(_EXPORT_WORD.search(_norm(text or '')))


def export_targets(text: Optional[str], names: Optional[Dict[str, str]] = None) -> List[str]:
    """Destinations visées par un contrôle à l'exportation : pays nommés après « vers », « à destination de », « to »
    ou « towards » qui suivent le mot d'exportation, ou après « contre », « visant » (sanction_targets) ; l'Union
    européenne (« UE », « Union européenne », pas « Europe ») vaut EU. Un ensemble flou (« l'Occident », « les pays
    occidentaux ») ne nomme rien : la destination n'est pas établie (règle 8)."""
    norm = _norm(text or '')
    out = list(sanction_targets(text, names))
    m = _EXPORT_TARGET.search(norm)
    if m:
        target = f' {m.group(1)} '
        for name, cc in sorted(_country_index(names).items(), key=lambda kv: -len(kv[0])):
            if len(name) >= 3 and f' {name} ' in target and cc not in out:
                out.append(cc)
                target = target.replace(f' {name} ', ' ')
        if any(eu in target for eu in _EU_NAMES) and 'EU' not in out:
            out.append('EU')
    return out


_REGION_PLACES = {_norm(p) for p in ('Sahel', 'Grands Lacs', 'Corne Afrique', 'Horn of Africa', 'Golfe')}
_WIDE_THEATRES = {'MIDDLE_EAST', 'EUROPE'}


def theatres_in(text: Optional[str], names: Optional[Dict[str, str]] = None) -> Set[str]:
    """Théâtres que nomme un texte par un lieu qui n'est pas un pays : détroit, mer, région précise (« détroit
    d'Hormuz », « mer Rouge », « Houthis » → GULF, RED_SEA). Ni un nom de pays (les pays se comparent par
    `countries_in`), ni une région large (Moyen-Orient, Europe), ni un mot générique (« Golfe », « Sahel »). Sert au
    déclenchement des chaînes : un événement placé dans un détroit que nomme la cause d'une chaîne en établit
    l'occurrence (audit, addendum 75)."""
    ctx = f' {_norm(text or "")} '
    if not ctx.strip():
        return set()
    country_names = set(_country_index(names))
    out = set()
    for zone, spec in THEATRES.items():
        if zone in _WIDE_THEATRES:
            continue
        for place in spec['places']:
            key = _norm(place)
            if key and key not in _REGION_PLACES and key not in country_names and f' {key} ' in ctx:
                out.add(zone)
                break
    return out


def _gazetteer(names: Optional[Dict[str, str]] = None):
    """(motif, {nom normalisé: (location canonique, priorité)}) : lieux et villes (priorité 0, là où se passe l'action),
    puis pays et gentilés (1), puis régions entières (2). La location canonique est un nom que `zone_of` reconnaît."""
    import re
    if names is None:
        from Flask.lib.omega_graph import _country_names
        names = _country_names()
    from Flask.lib.sovereignty import TERRITORIES
    display = {cc: n for cc, n in names.items()}
    for cc, entry in TERRITORIES.items():
        display[cc] = entry['label']                  # libellé français d'un territoire (« Nouvelle-Calédonie »)
    for cc, extra in EXTRA_NAMES.items():
        display.setdefault(cc, extra[0])
    for name, cc in _world_names():
        display.setdefault(cc, name)
    entries: Dict[str, tuple] = {}
    for zone, spec in THEATRES.items():
        for place in spec['places']:
            # une région entière (Moyen-Orient, Europe, Sahel, Corne de l'Afrique) passe après un pays
            region = not spec['countries'] or _norm(place) in _REGION_PLACES
            entries.setdefault(_norm(place), (place, 2 if region else 0))
    for place, ccs in PLACE_COUNTRIES.items():
        canon = place if zone_of(place, names) else display.get(ccs[0], place)
        entries.setdefault(_norm(place), (canon, 0))
    for city, cc in CITY_COUNTRIES.items():
        entries.setdefault(_norm(city), (display.get(cc, city), 0))
    for name, cc in _country_index(names).items():
        entries.setdefault(name, (display.get(cc, name), 1))
    for dem, cc in ALL_DEMONYMS.items():
        entries.setdefault(_norm(dem), (display.get(cc, dem), 1))
    states = set()
    for state in US_STATES:
        k = _norm(state)
        states.add(k)
        entries.setdefault(k, (display.get('US', 'États-Unis'), 0))
    for place, cc in COMPOUNDS.items():
        entries[_norm(place)] = (display.get(cc, place) if cc else None, 0)
    keys = sorted((k for k in entries if k), key=len, reverse=True)       # le plus long d'abord : « mer de chine »
    pattern = re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys) + r')\b')
    return pattern, entries, display, states


# Nom du média à la fin d'un titre (agrégateurs : « … - The Times of India », « … | France 24 ») : il ne situe pas
# l'article (défaut relevé en production le 27/11/2026, addendum 118). Dernier segment après « - » ou « | », de six mots au plus, tous à
# majuscule sauf les mots de liaison, après un titre d'au moins quatre mots ; « Ukraine war - live: Russia strikes
# Kyiv » le garde (« live »).
_PUBLISHER = re.compile(r'\s+[-|]\s+([^-|]+?)\s*$')
_PUBLISHER_LINKS = frozenset({'of', 'the', 'and', '&', 'de', 'du', 'des', 'la', 'le', 'les', 'et', 'on', 'for', 'in'})


def without_publisher(title: Optional[str]) -> str:
    """Le titre sans le nom du média qui le termine (« Tanker seized off Oman - The Times of India »)."""
    title = title or ''
    m = _PUBLISHER.search(title)
    if not m:
        return title
    words = m.group(1).split()
    if (len(words) <= 6 and len(title[:m.start()].split()) >= 4
            and all(w[:1].isupper() or w[:1].isdigit() or w.lower() in _PUBLISHER_LINKS for w in words)):
        return title[:m.start()]
    return title


def locate(title: str, summary: str = '', names: Optional[Dict[str, str]] = None, source: Optional[str] = None,
           institutions: bool = False) -> str:
    """Lieu d'un article pour le détecteur d'événements : mots entiers (« Mali » n'est pas dans « Somalie », « Niger »
    pas dans « Nigeria »), le nom le plus long d'abord (« Mer de Chine » avant « Chine »), un lieu ou une ville avant un
    pays ou un gentilé (« la Chine suit un navire près du banc Sabina » → banc Sabina), le titre avant le résumé, puis
    l'ordre d'apparition ; un homonyme selon les règles ci-dessus (contexte de l'article, puis pays et langue de
    l'émetteur `source`). « Global » si rien n'est reconnu.
    `institutions` : le pays d'une institution ou d'un responsable (« Министерство обороны России », « Russia's defence
    ministry ») ne situe pas l'article, même seul (décision de l'auteur du 26/11/2026, addendum 118 : conflits, crises
    diplomatiques, sanctions, `event_detector_tasks.INSTITUTION_TYPES`) ; sans, il le situe comme un autre nom de pays
    (vie politique d'un pays : « Iran's president resigns »). Sans `institutions`, un titre qui ne nomme aucun lieu mais une
    personnalité inscrite au Politico-Meter, d'un seul pays, désigne ce pays (addendum 129)."""
    title = without_publisher(title)
    context = f"{title or ''} {summary or ''}"
    candidates = []
    for part, text in enumerate((title, summary)):
        for order, (loc, priority) in enumerate(place_matches(text or '', context, names, source, action=True,
                                                              institutions=institutions)):
            if priority < INSTITUTION_PRIORITY:
                candidates.append(((part, priority, order), loc))
    if not institutions and title and not any(key[0] == 0 for key, _loc in candidates):
        # Le titre ne nomme aucun lieu mais une personnalité inscrite au Politico-Meter, d'un seul pays : ce pays, avant les
        # lieux du résumé (décision de l'auteur du 29/11/2026, addendum 129 : « Netanyahu… », « Пашинян… » prenaient le
        # Golan ou le Karabakh de leur résumé). Pas pour un conflit, une crise diplomatique ni des sanctions : le pays d'un
        # responsable n'y situe pas l'article (addendum 118). Plusieurs pays (« Trump, Xi, Putin summit ») : aucun (règle 8)
        from Flask.lib import personalities
        named = personalities.countries_named(title)
        if len(named) == 1:
            candidates.append(((0, 1, 0), country_label(next(iter(named)), names)))
    return min(candidates)[1] if candidates else 'Global'


def countries_of(zone: Optional[str]) -> List[str]:
    """Pays d'une zone (un code pays est sa propre zone ; GLOBAL et les zones sans pays n'en ont pas)."""
    if not zone or zone == GLOBAL:
        return []
    if zone in THEATRES:
        return list(THEATRES[zone]['countries'])
    return [zone] if len(zone) == 2 else []


def chokepoints_of(zone: Optional[str]) -> List[str]:
    """Détroits que la zone borde."""
    return sorted(cp for cp, zones in CHOKEPOINT_ZONES.items() if zone in zones)


def dedup_key(event: Dict, names: Optional[Dict[str, str]] = None) -> tuple:
    """Clé d'une histoire : (zone, type). Une localisation inconnue garde sa propre clé (pas de fusion au hasard)."""
    zone = zone_of(event.get('location'), names)
    return (zone or f"?{(event.get('location') or '').strip().lower()}", event.get('type') or event.get('_etype'))


def merge_events(events: Iterable[Dict], strength_key: str, names: Optional[Dict[str, str]] = None) -> List[Dict]:
    """Une source par histoire : les événements de même zone et de même type sont fusionnés dans le plus fort (pas
    sommés). Le retenu porte la zone et la liste des fusionnés (`merged`)."""
    groups: Dict[tuple, List[Dict]] = {}
    for evt in events:
        groups.setdefault(dedup_key(evt, names), []).append(evt)
    out = []
    for (zone, _etype), members in groups.items():
        members.sort(key=lambda e: e.get(strength_key) or 0, reverse=True)
        head = dict(members[0])
        head['zone'] = None if zone.startswith('?') else zone
        head['merged'] = [{'id': m.get('id'), 'label': m.get('label'), 'location': m.get('location')}
                          for m in members[1:]]
        out.append(head)
    out.sort(key=lambda e: e.get(strength_key) or 0, reverse=True)
    return out
