"""
Module de géocodage centralisé pour GEOPOL Analytics.

Source unique de coordonnées pays → utilise les capitales pour
meilleure lisibilité sur les cartes Leaflet.

Remplace les 5 dictionnaires dupliqués dans :
- geopol_map.js (COUNTRY_COORDS)
- signals_routes.py (COUNTRY_COORDS)
- routes.py (_coords, COORDS)
- conflict_detector.py (COUNTRY_COORDS)
- services.py (country_coordinates)

Usage Python:
    from Flask.modules.geopolitical.geo_coding import get_coords, COUNTRY_COORDS

Usage JS (via API):
    GET /api/geopol/country-coords → { "FR": [48.86, 2.35], ... }
"""

import logging
from typing import Tuple, Optional, Dict, List

logger = logging.getLogger(__name__)

# ============================================================================
# SOURCE UNIQUE — Coordonnées des capitales (ISO 2-letter → [lat, lon])
# ~150 pays couverts
# ============================================================================

COUNTRY_COORDS: Dict[str, List[float]] = {
    # Europe
    'FR': [48.8566, 2.3522],     # Paris
    'DE': [52.5200, 13.4050],    # Berlin
    'GB': [51.5074, -0.1278],    # Londres
    'UK': [51.5074, -0.1278],    # Londres (alias)
    'ES': [40.4168, -3.7038],    # Madrid
    'IT': [41.9028, 12.4964],    # Rome
    'PT': [38.7223, -9.1393],    # Lisbonne
    'NL': [52.3676, 4.9041],     # Amsterdam
    'BE': [50.8503, 4.3517],     # Bruxelles
    'AT': [48.2082, 16.3738],    # Vienne
    'CH': [46.9480, 7.4474],     # Berne
    'PL': [52.2297, 21.0122],    # Varsovie
    'CZ': [50.0755, 14.4378],    # Prague
    'SK': [48.1486, 17.1077],    # Bratislava
    'HU': [47.4979, 19.0402],    # Budapest
    'RO': [44.4268, 26.1025],    # Bucarest
    'BG': [42.6977, 23.3219],    # Sofia
    'GR': [37.9838, 23.7275],    # Athènes
    'HR': [45.8150, 15.9819],    # Zagreb
    'SI': [46.0569, 14.5058],    # Ljubljana
    'RS': [44.7866, 20.4489],    # Belgrade
    'BA': [43.8563, 18.4131],    # Sarajevo
    'ME': [42.4304, 19.2594],    # Podgorica
    'AL': [41.3275, 19.8187],    # Tirana
    'MK': [41.9973, 21.4280],    # Skopje
    'XK': [42.6629, 21.1655],    # Pristina
    'BY': [53.9006, 27.5590],    # Minsk
    'UA': [50.4501, 30.5234],    # Kiev
    'MD': [47.0105, 28.8594],    # Chisinau
    'LV': [56.9496, 24.1052],    # Riga
    'LT': [54.6872, 25.2797],    # Vilnius
    'EE': [59.4370, 24.7536],    # Tallinn
    'FI': [60.1699, 24.9384],    # Helsinki
    'SE': [59.3293, 18.0686],    # Stockholm
    'NO': [59.9139, 10.7522],    # Oslo
    'DK': [55.6761, 12.5683],    # Copenhague
    'IS': [64.1466, -21.9426],   # Reykjavik
    'IE': [53.3498, -6.2603],    # Dublin
    'LU': [49.6117, 6.1319],     # Luxembourg
    'MC': [43.7384, 7.4246],     # Monaco
    'AD': [42.5063, 1.5218],     # Andorre
    'SM': [43.9424, 12.4578],    # Saint-Marin
    'VA': [41.9029, 12.4534],    # Vatican
    'CY': [35.1856, 33.3823],    # Nicosie
    'MT': [35.8989, 14.5145],    # La Valette
    'TR': [39.9334, 32.8597],    # Ankara

    # Russie et ex-URSS
    'RU': [55.7558, 37.6173],    # Moscou
    'GE': [41.7151, 44.8271],    # Tbilissi
    'AM': [40.1792, 44.4991],    # Erevan
    'AZ': [40.4093, 49.8671],    # Bakou
    'KZ': [51.1694, 71.4491],    # Astana
    'UZ': [41.2995, 69.2401],    # Tachkent
    'TM': [37.9601, 58.3261],    # Achgabat
    'TJ': [38.5598, 68.7740],    # Douchanbé
    'KG': [42.8746, 74.5698],    # Bichkek

    # Moyen-Orient
    'SA': [24.7136, 46.6753],    # Riyad
    'AE': [24.4539, 54.3773],    # Abou Dabi
    'QA': [25.2854, 51.5310],    # Doha
    'BH': [26.0667, 50.5577],    # Manama
    'KW': [29.3759, 47.9774],    # Koweït
    'OM': [23.5880, 58.3829],    # Mascate
    'YE': [15.3694, 44.1910],    # Sanaa
    'IQ': [33.3152, 44.3661],    # Bagdad
    'IR': [35.6892, 51.3890],    # Téhéran
    'SY': [33.5138, 36.2765],    # Damas
    'LB': [33.8938, 35.5018],    # Beyrouth
    'JO': [31.9454, 35.9284],    # Amman
    'IL': [31.7683, 35.2137],    # Jérusalem
    'PS': [31.9522, 35.2331],    # Ramallah
    'AF': [34.5553, 69.2075],    # Kaboul
    'PK': [33.6844, 73.0479],    # Islamabad

    # Asie
    'CN': [39.9042, 116.4074],   # Pékin
    'JP': [35.6762, 139.6503],   # Tokyo
    'KR': [37.5665, 126.9780],   # Séoul
    'KP': [39.0194, 125.7474],   # Pyongyang
    'MN': [47.8864, 106.9057],   # Oulan-Bator
    'TW': [25.0330, 121.5654],   # Taipei
    'IN': [28.6139, 77.2090],    # New Delhi
    'BD': [23.8103, 90.4125],    # Dacca
    'LK': [6.9271, 79.8612],     # Colombo
    'NP': [27.7172, 85.3240],    # Katmandou
    'BT': [27.4728, 89.6390],    # Thimphou
    'MV': [4.1755, 73.5093],     # Malé
    'MM': [19.7633, 96.0785],    # Naypyidaw
    'TH': [13.7563, 100.5018],   # Bangkok
    'VN': [21.0278, 105.8342],   # Hanoï
    'LA': [17.9757, 102.6331],   # Vientiane
    'KH': [11.5564, 104.9282],   # Phnom Penh
    'MY': [3.1390, 101.6869],    # Kuala Lumpur
    'SG': [1.3521, 103.8198],    # Singapour
    'ID': [-6.2088, 106.8456],   # Jakarta
    'BN': [4.9031, 114.9398],    # Bandar Seri Begawan
    'PH': [14.5995, 120.9842],   # Manille
    'TL': [-8.5569, 125.5597],   # Dili

    # Afrique du Nord
    'EG': [30.0444, 31.2357],    # Le Caire
    'LY': [32.8872, 13.1913],    # Tripoli
    'TN': [36.8065, 10.1815],    # Tunis
    'DZ': [36.7538, 3.0588],     # Alger
    'MA': [33.9716, -6.8498],    # Rabat
    'EH': [24.2155, -12.8858],   # Laayoune (Sahara Occidental)
    'MR': [18.0735, -15.9582],   # Nouakchott

    # Afrique de l'Ouest
    'SN': [14.7167, -17.4677],   # Dakar
    'GM': [13.4548, -16.5790],   # Banjul
    'GW': [11.8631, -15.6022],   # Bissau
    'GN': [9.6412, -13.5784],    # Conakry
    'SL': [8.4657, -13.2317],    # Freetown
    'LR': [6.2907, -10.7605],    # Monrovia
    'CI': [6.8273, -5.3429],     # Yamoussoukro
    'BF': [12.3714, -1.5197],    # Ouagadougou
    'GH': [5.5600, -0.1969],     # Accra
    'TG': [6.1723, 1.2314],      # Lomé
    'BJ': [6.3672, 2.4184],      # Porto-Novo
    'NE': [13.5125, 2.1128],     # Niamey
    'NG': [9.0579, 7.4891],      # Abuja
    'CM': [3.8480, 11.5021],     # Yaoundé
    'TD': [12.1348, 15.0446],    # N'Djamena
    'CF': [4.3612, 18.5550],     # Bangui
    'SS': [4.8594, 31.5734],     # Djouba

    # Afrique Centrale
    'GQ': [1.6508, 10.5661],     # Malabo
    'GA': [0.3901, 9.4536],      # Libreville
    'CG': [-4.2634, 15.2429],    # Brazzaville
    'CD': [-4.4419, 15.2663],    # Kinshasa
    'ST': [0.1864, 6.6131],      # Sao Tomé

    # Afrique de l'Est
    'ET': [9.0250, 38.7469],     # Addis-Abeba
    'ER': [15.3229, 38.9318],    # Asmara
    'DJ': [11.5886, 43.1456],    # Djibouti
    'SO': [2.0469, 45.3182],     # Mogadiscio
    'KE': [-1.2921, 36.8219],    # Nairobi
    'UG': [0.3476, 32.5825],     # Kampala
    'TZ': [-6.7924, 39.2083],    # Dodoma
    'RW': [-1.9403, 29.8739],    # Kigali
    'BI': [-3.3731, 29.3500],    # Bujumbura
    'MG': [-18.8792, 47.5079],   # Antananarivo
    'MU': [-20.3484, 57.5522],   # Port Louis
    'KM': [-11.8750, 43.8722],   # Moroni
    'SC': [-4.6796, 55.4920],    # Victoria
    'SD': [15.5007, 32.5599],    # Khartoum

    # Afrique Australe
    'AO': [-8.8390, 13.2894],    # Luanda
    'ZM': [-15.3875, 28.3228],   # Lusaka
    'ZW': [-17.8252, 31.0335],   # Harare
    'MW': [-13.9667, 33.7878],   # Lilongwe
    'MZ': [-25.9692, 32.5732],   # Maputo
    'BW': [-24.6537, 25.9084],   # Gaborone
    'NA': [-22.5597, 17.0832],   # Windhoek
    'ZA': [-25.7461, 28.1881],   # Pretoria
    'LS': [-29.3100, 27.4800],   # Maseru
    'SZ': [-26.3054, 31.1367],   # Mbabane

    # Amériques du Nord
    'US': [38.9072, -77.0369],   # Washington D.C.
    'CA': [45.4215, -75.6972],   # Ottawa
    'MX': [19.4326, -99.1332],   # Mexico

    # Amériques Centrale et Caraïbes
    'GT': [14.6349, -90.5069],   # Guatemala
    'BZ': [17.1899, -88.4976],   # Belmopan
    'HN': [14.0723, -87.1921],   # Tegucigalpa
    'SV': [13.6929, -89.2182],   # San Salvador
    'NI': [12.1149, -86.2362],   # Managua
    'CR': [9.9281, -84.0907],    # San José
    'PA': [8.9824, -79.5199],    # Panama
    'CU': [23.1136, -82.3666],   # La Havane
    'JM': [18.1096, -77.2975],   # Kingston
    'HT': [18.5392, -72.3364],   # Port-au-Prince
    'DO': [18.4861, -69.9312],   # Saint-Domingue
    'PR': [18.4663, -66.1057],   # San Juan
    'TT': [10.6918, -61.2225],   # Port-d'Espagne

    # Amériques du Sud
    'CO': [4.7110, -74.0721],    # Bogotá
    'VE': [10.4806, -66.9036],   # Caracas
    'GY': [6.8013, -58.1553],    # Georgetown
    'SR': [5.8231, -55.1679],    # Paramaribo
    'EC': [-0.1807, -78.4678],   # Quito
    'PE': [-12.0464, -77.0428],  # Lima
    'BO': [-16.4897, -68.1193],  # La Paz
    'PY': [-25.2637, -57.5759],  # Asunción
    'CL': [-33.4489, -70.6693],  # Santiago
    'AR': [-34.6037, -58.3816],  # Buenos Aires
    'UY': [-34.9011, -56.1645],  # Montevideo
    'BR': [-15.7975, -47.8919],  # Brasília

    # Océanie
    'AU': [-35.2809, 149.1300],  # Canberra
    'NZ': [-41.2865, 174.7762],  # Wellington
    'PG': [-6.3150, 143.9555],   # Port Moresby
    'FJ': [-18.1416, 178.4419],  # Suva
    'SB': [-9.4456, 159.9743],   # Honiara
    'VU': [-17.7333, 168.3167],  # Port Vila
    'NC': [-22.2558, 166.4502],  # Nouméa
    'PF': [-17.5516, -149.5585], # Papeete
}

# Mapping noms complets → ISO codes (pour résolution depuis textes)
# Union des mappings de conflict_detector.py + autres sources
NAME_TO_ISO: Dict[str, str] = {}

def _build_name_mapping():
    """Construit le mapping nom → ISO à partir des données connues."""
    name_map = {
        # Europe
        'france': 'FR', 'allemagne': 'DE', 'germany': 'DE',
        'royaume-uni': 'GB', 'united kingdom': 'GB', 'angleterre': 'GB',
        'espagne': 'ES', 'spain': 'ES', 'italie': 'IT', 'italy': 'IT',
        'portugal': 'PT', 'pays-bas': 'NL', 'netherlands': 'NL', 'hollande': 'NL',
        'belgique': 'BE', 'belgium': 'BE', 'autriche': 'AT', 'austria': 'AT',
        'suisse': 'CH', 'switzerland': 'CH', 'pologne': 'PL', 'poland': 'PL',
        'tchéquie': 'CZ', 'czech republic': 'CZ', 'czechia': 'CZ',
        'slovaquie': 'SK', 'slovakia': 'SK', 'hongrie': 'HU', 'hungary': 'HU',
        'roumanie': 'RO', 'romania': 'RO', 'bulgarie': 'BG', 'bulgaria': 'BG',
        'grèce': 'GR', 'greece': 'GR', 'croatie': 'HR', 'croatia': 'HR',
        'slovénie': 'SI', 'slovenia': 'SI', 'serbie': 'RS', 'serbia': 'RS',
        'bosnie': 'BA', 'bosnia': 'BA', 'bosnia and herzegovina': 'BA',
        'montenegro': 'ME', 'monténégro': 'ME',
        'albanie': 'AL', 'albania': 'AL', 'macédoine': 'MK', 'macedonia': 'MK',
        'biélorussie': 'BY', 'belarus': 'BY',
        'ukraine': 'UA', 'ukrainia': 'UA', 'moldavie': 'MD', 'moldova': 'MD',
        'lettonie': 'LV', 'latvia': 'LV', 'lituanie': 'LT', 'lithuania': 'LT',
        'estonie': 'EE', 'estonia': 'EE', 'finlande': 'FI', 'finland': 'FI',
        'suède': 'SE', 'sweden': 'SE', 'norvège': 'NO', 'norway': 'NO',
        'danemark': 'DK', 'denmark': 'DK', 'islande': 'IS', 'iceland': 'IS',
        'irlande': 'IE', 'ireland': 'IE', 'turquie': 'TR', 'turkey': 'TR',

        # Russie et ex-URSS
        'russie': 'RU', 'russia': 'RU',
        'géorgie': 'GE', 'georgia': 'GE',
        'arménie': 'AM', 'armenia': 'AM', 'azerbaïdjan': 'AZ', 'azerbaijan': 'AZ',
        'kazakhstan': 'KZ', 'ouzbekistan': 'UZ', 'uzbekistan': 'UZ',
        'turkménistan': 'TM', 'turkmenistan': 'TM',
        'tadjikistan': 'TJ', 'tajikistan': 'TJ', 'kirghizistan': 'KG', 'kyrgyzstan': 'KG',

        # Moyen-Orient
        'arabie saoudite': 'SA', 'saudi arabia': 'SA',
        'émirats arabes unis': 'AE', 'united arab emirates': 'AE', 'uae': 'AE',
        'qatar': 'QA', 'bahreïn': 'BH', 'bahrain': 'BH',
        'koweït': 'KW', 'kuwait': 'KW', 'oman': 'OM',
        'yémen': 'YE', 'yemen': 'YE', 'irak': 'IQ', 'iraq': 'IQ',
        'iran': 'IR', 'syrie': 'SY', 'syria': 'SY',
        'liban': 'LB', 'lebanon': 'LB', 'jordanie': 'JO', 'jordan': 'JO',
        'israël': 'IL', 'israel': 'IL', 'palestine': 'PS',
        'afghanistan': 'AF', 'pakistan': 'PK',

        # Asie
        'chine': 'CN', 'china': 'CN', 'japon': 'JP', 'japan': 'JP',
        'corée du sud': 'KR', 'south korea': 'KR', 'coree du sud': 'KR',
        'corée du nord': 'KP', 'north korea': 'KP',
        'mongolie': 'MN', 'mongolia': 'MN', 'taïwan': 'TW', 'taiwan': 'TW',
        'inde': 'IN', 'india': 'IN', 'bangladesh': 'BD',
        'sri lanka': 'LK', 'népal': 'NP', 'nepal': 'NP',
        'bhoutan': 'BT', 'bhutan': 'BT', 'maldives': 'MV',
        'birmanie': 'MM', 'myanmar': 'MM', 'thaïlande': 'TH', 'thailand': 'TH',
        'vietnam': 'VN', 'laos': 'LA', 'cambodge': 'KH', 'cambodia': 'KH',
        'malaisie': 'MY', 'malaysia': 'MY', 'singapour': 'SG', 'singapore': 'SG',
        'indonésie': 'ID', 'indonesia': 'ID', 'brunei': 'BN',
        'philippines': 'PH', 'timor oriental': 'TL', 'east timor': 'TL',

        # Afrique du Nord
        'égypte': 'EG', 'egypt': 'EG', 'libye': 'LY', 'libya': 'LY',
        'tunisie': 'TN', 'tunisia': 'TN', 'algérie': 'DZ', 'algeria': 'DZ',
        'maroc': 'MA', 'morocco': 'MA', 'mauritanie': 'MR', 'mauritania': 'MR',

        # Afrique de l'Ouest
        'sénégal': 'SN', 'senegal': 'SN', 'gambie': 'GM', 'gambia': 'GM',
        'guinée-bissau': 'GW', 'guinea-bissau': 'GW',
        'guinée': 'GN', 'guinea': 'GN', 'sierra leone': 'SL',
        'libéria': 'LR', 'liberia': 'LR', 'côte d\'ivoire': 'CI', 'ivory coast': 'CI', 'ivory coast': 'CI',
        'burkina faso': 'BF', 'ghana': 'GH', 'togo': 'TG', 'bénin': 'BJ', 'benin': 'BJ',
        'niger': 'NE', 'nigeria': 'NG',

        # Afrique Centrale
        'cameroun': 'CM', 'cameroon': 'CM', 'tchad': 'TD', 'chad': 'TD',
        'centrafrique': 'CF', 'central african republic': 'CF',
        'guinée équatoriale': 'GQ', 'equatorial guinea': 'GQ',
        'gabon': 'GA', 'congo': 'CG', 'rdc': 'CD', 'dr congo': 'CD',
        'democratic republic of congo': 'CD',
        'sao tomé': 'ST', 'sao tome and principe': 'ST',
        'soudan du sud': 'SS', 'south sudan': 'SS',

        # Afrique de l'Est
        'éthiopie': 'ET', 'ethiopia': 'ET', 'érythrée': 'ER', 'eritrea': 'ER',
        'djibouti': 'DJ', 'somalie': 'SO', 'somalia': 'SO',
        'kenya': 'KE', 'kenya': 'KE', 'ouganda': 'UG', 'uganda': 'UG',
        'tanzanie': 'TZ', 'tanzania': 'TZ', 'rwanda': 'RW', 'rwanda': 'RW',
        'burundi': 'BI', 'madagascar': 'MG', 'maurice': 'MU', 'mauritius': 'MU',
        'comores': 'KM', 'comoros': 'KM', 'seychelles': 'SC',
        'soudan': 'SD', 'sudan': 'SD',

        # Afrique Australe
        'angola': 'AO', 'zambie': 'ZM', 'zambia': 'ZM',
        'zimbabwe': 'ZW', 'malawi': 'MW', 'mozambique': 'MZ',
        'botswana': 'BW', 'namibie': 'NA', 'namibia': 'NA',
        'afrique du sud': 'ZA', 'south africa': 'ZA',
        'lesotho': 'LS', 'eswatini': 'SZ', 'swaziland': 'SZ',

        # Amériques
        'états-unis': 'US', 'united states': 'US', 'usa': 'US', 'amerique': 'US',
        'canada': 'CA', 'mexique': 'MX', 'mexico': 'MX',
        'guatemala': 'GT', 'belize': 'BZ', 'honduras': 'HN',
        'el salvador': 'SV', 'salvador': 'SV',
        'nicaragua': 'NI', 'costa rica': 'CR', 'panama': 'PA',
        'cuba': 'CU', 'jamaïque': 'JM', 'jamaica': 'JM',
        'haïti': 'HT', 'haiti': 'HT', 'république dominicaine': 'DO', 'dominican republic': 'DO',
        'portorico': 'PR', 'puerto rico': 'PR', 'trinité-et-tobago': 'TT', 'trinidad and tobago': 'TT',
        'colombie': 'CO', 'colombia': 'CO', 'venezuela': 'VE',
        'guyane': 'GY', 'guyana': 'GY', 'suriname': 'SR',
        'équateur': 'EC', 'equator': 'EC', 'ecuador': 'EC',
        'pérou': 'PE', 'peru': 'PE', 'bolivie': 'BO', 'bolivia': 'BO',
        'paraguay': 'PY', 'chili': 'CL', 'chile': 'CL',
        'argentine': 'AR', 'argentina': 'AR', 'uruguay': 'UY',
        'brésil': 'BR', 'brazil': 'BR',

        # Océanie
        'australie': 'AU', 'australia': 'AU', 'nouvelle-zélande': 'NZ', 'new zealand': 'NZ',
        'papouasie-nouvelle-guinée': 'PG', 'papua new guinea': 'PG',
        'fidji': 'FJ', 'fiji': 'FJ', 'salomon': 'SB', 'solomon islands': 'SB',
        'vanuatu': 'VU', 'nouvelle-calédonie': 'NC', 'new caledonia': 'NC',
        'polynésie': 'PF', 'polynesia': 'PF',
    }
    return name_map


# Initialiser le mapping au chargement du module
NAME_TO_ISO = _build_name_mapping()


def get_coords(iso_code: str) -> Optional[List[float]]:
    """
    Retourne [lat, lon] pour un code ISO 2 lettres.

    Args:
        iso_code: Code ISO 2 lettres (ex: 'FR', 'US')

    Returns:
        [latitude, longitude] ou None si pays inconnu
    """
    return COUNTRY_COORDS.get(iso_code.upper())


def get_coords_by_name(country_name: str) -> Optional[List[float]]:
    """
    Retourne [lat, lon] pour un nom de pays (EN/FR).

    Args:
        country_name: Nom du pays en anglais ou français

    Returns:
        [latitude, longitude] ou None si pays inconnu
    """
    if not country_name:
        return None

    name_lower = country_name.lower().strip()
    iso = NAME_TO_ISO.get(name_lower)
    if iso:
        return COUNTRY_COORDS.get(iso)
    return None


def resolve_country(identifier: str) -> Optional[str]:
    """
    Résout un identifiant pays (ISO ou nom) en code ISO.

    Args:
        identifier: Code ISO ou nom de pays

    Returns:
        Code ISO 2 lettres en majuscules, ou None
    """
    if not identifier:
        return None

    # D'abord essayer comme code ISO
    iso = identifier.upper()
    if iso in COUNTRY_COORDS:
        return iso

    # Sinon essayer comme nom
    name_lower = identifier.lower().strip()
    return NAME_TO_ISO.get(name_lower)


def get_all_iso_codes() -> List[str]:
    """Retourne la liste de tous les codes ISO disponibles."""
    return list(COUNTRY_COORDS.keys())


def get_stats() -> Dict[str, any]:
    """Retourne des statistiques sur le module de géocodage."""
    return {
        'total_countries': len(COUNTRY_COORDS),
        'total_name_mappings': len(NAME_TO_ISO),
        'sample_codes': list(COUNTRY_COORDS.keys())[:10]
    }


# Export pour utilisation par les autres modules
__all__ = [
    'COUNTRY_COORDS',
    'NAME_TO_ISO',
    'get_coords',
    'get_coords_by_name',
    'resolve_country',
    'get_all_iso_codes',
    'get_stats',
]
