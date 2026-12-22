"""
Flask/modules/relations/un_names.py
Noms des États membres de l'ONU (193) et observateurs tels que les documents officiels les écrivent (listes de vote du
Conseil de sécurité, comptes rendus). La table générale des pays (`countries.py`) vient des avis aux voyageurs américains :
elle ignore le Danemark, les États-Unis et le Royaume-Uni (pays émetteurs ou sans avis), noms qui reviennent pourtant à
chaque vote. Ici, une correspondance exacte (nom normalisé -> ISO2), vérifiée par les tests : 193 membres, codes distincts.
"""

import re
from typing import Dict, List

from Flask.modules.relations.countries import norm_text

MEMBERS = {
    'Afghanistan': 'AF', 'Albania': 'AL', 'Algeria': 'DZ', 'Andorra': 'AD', 'Angola': 'AO', 'Antigua and Barbuda': 'AG',
    'Argentina': 'AR', 'Armenia': 'AM', 'Australia': 'AU', 'Austria': 'AT', 'Azerbaijan': 'AZ', 'Bahamas': 'BS',
    'Bahrain': 'BH', 'Bangladesh': 'BD', 'Barbados': 'BB', 'Belarus': 'BY', 'Belgium': 'BE', 'Belize': 'BZ',
    'Benin': 'BJ', 'Bhutan': 'BT', 'Bolivia (Plurinational State of)': 'BO', 'Bosnia and Herzegovina': 'BA',
    'Botswana': 'BW', 'Brazil': 'BR', 'Brunei Darussalam': 'BN', 'Bulgaria': 'BG', 'Burkina Faso': 'BF',
    'Burundi': 'BI', 'Cabo Verde': 'CV', 'Cambodia': 'KH', 'Cameroon': 'CM', 'Canada': 'CA',
    'Central African Republic': 'CF', 'Chad': 'TD', 'Chile': 'CL', 'China': 'CN', 'Colombia': 'CO', 'Comoros': 'KM',
    'Congo': 'CG', 'Costa Rica': 'CR', "Côte d'Ivoire": 'CI', 'Croatia': 'HR', 'Cuba': 'CU', 'Cyprus': 'CY',
    'Czechia': 'CZ', "Democratic People's Republic of Korea": 'KP', 'Democratic Republic of the Congo': 'CD',
    'Denmark': 'DK', 'Djibouti': 'DJ', 'Dominica': 'DM', 'Dominican Republic': 'DO', 'Ecuador': 'EC', 'Egypt': 'EG',
    'El Salvador': 'SV', 'Equatorial Guinea': 'GQ', 'Eritrea': 'ER', 'Estonia': 'EE', 'Eswatini': 'SZ',
    'Ethiopia': 'ET', 'Fiji': 'FJ', 'Finland': 'FI', 'France': 'FR', 'Gabon': 'GA', 'Gambia': 'GM', 'Georgia': 'GE',
    'Germany': 'DE', 'Ghana': 'GH', 'Greece': 'GR', 'Grenada': 'GD', 'Guatemala': 'GT', 'Guinea': 'GN',
    'Guinea-Bissau': 'GW', 'Guyana': 'GY', 'Haiti': 'HT', 'Honduras': 'HN', 'Hungary': 'HU', 'Iceland': 'IS',
    'India': 'IN', 'Indonesia': 'ID', 'Iran (Islamic Republic of)': 'IR', 'Iraq': 'IQ', 'Ireland': 'IE',
    'Israel': 'IL', 'Italy': 'IT', 'Jamaica': 'JM', 'Japan': 'JP', 'Jordan': 'JO', 'Kazakhstan': 'KZ', 'Kenya': 'KE',
    'Kiribati': 'KI', 'Kuwait': 'KW', 'Kyrgyzstan': 'KG', "Lao People's Democratic Republic": 'LA', 'Latvia': 'LV',
    'Lebanon': 'LB', 'Lesotho': 'LS', 'Liberia': 'LR', 'Libya': 'LY', 'Liechtenstein': 'LI', 'Lithuania': 'LT',
    'Luxembourg': 'LU', 'Madagascar': 'MG', 'Malawi': 'MW', 'Malaysia': 'MY', 'Maldives': 'MV', 'Mali': 'ML',
    'Malta': 'MT', 'Marshall Islands': 'MH', 'Mauritania': 'MR', 'Mauritius': 'MU', 'Mexico': 'MX',
    'Micronesia (Federated States of)': 'FM', 'Monaco': 'MC', 'Mongolia': 'MN', 'Montenegro': 'ME', 'Morocco': 'MA',
    'Mozambique': 'MZ', 'Myanmar': 'MM', 'Namibia': 'NA', 'Nauru': 'NR', 'Nepal': 'NP', 'Netherlands (Kingdom of the)': 'NL',
    'New Zealand': 'NZ', 'Nicaragua': 'NI', 'Niger': 'NE', 'Nigeria': 'NG', 'North Macedonia': 'MK', 'Norway': 'NO',
    'Oman': 'OM', 'Pakistan': 'PK', 'Palau': 'PW', 'Panama': 'PA', 'Papua New Guinea': 'PG', 'Paraguay': 'PY',
    'Peru': 'PE', 'Philippines': 'PH', 'Poland': 'PL', 'Portugal': 'PT', 'Qatar': 'QA', 'Republic of Korea': 'KR',
    'Republic of Moldova': 'MD', 'Romania': 'RO', 'Russian Federation': 'RU', 'Rwanda': 'RW',
    'Saint Kitts and Nevis': 'KN', 'Saint Lucia': 'LC', 'Saint Vincent and the Grenadines': 'VC', 'Samoa': 'WS',
    'San Marino': 'SM', 'Sao Tome and Principe': 'ST', 'Saudi Arabia': 'SA', 'Senegal': 'SN', 'Serbia': 'RS',
    'Seychelles': 'SC', 'Sierra Leone': 'SL', 'Singapore': 'SG', 'Slovakia': 'SK', 'Slovenia': 'SI',
    'Solomon Islands': 'SB', 'Somalia': 'SO', 'South Africa': 'ZA', 'South Sudan': 'SS', 'Spain': 'ES',
    'Sri Lanka': 'LK', 'Sudan': 'SD', 'Suriname': 'SR', 'Sweden': 'SE', 'Switzerland': 'CH', 'Syrian Arab Republic': 'SY',
    'Tajikistan': 'TJ', 'Thailand': 'TH', 'Timor-Leste': 'TL', 'Togo': 'TG', 'Tonga': 'TO', 'Trinidad and Tobago': 'TT',
    'Tunisia': 'TN', 'Türkiye': 'TR', 'Turkmenistan': 'TM', 'Tuvalu': 'TV', 'Uganda': 'UG', 'Ukraine': 'UA',
    'United Arab Emirates': 'AE', 'United Kingdom of Great Britain and Northern Ireland': 'GB',
    'United Republic of Tanzania': 'TZ', 'United States of America': 'US', 'Uruguay': 'UY', 'Uzbekistan': 'UZ',
    'Vanuatu': 'VU', 'Venezuela (Bolivarian Republic of)': 'VE', 'Viet Nam': 'VN', 'Yemen': 'YE', 'Zambia': 'ZM',
    'Zimbabwe': 'ZW',
}
OBSERVERS = {'Palestine': 'PS', 'State of Palestine': 'PS', 'Holy See': 'VA'}
# Écritures courantes qui ne sont pas le nom officiel
VARIANTS = {'Turkey': 'TR', 'Russia': 'RU', 'United Kingdom': 'GB', 'United States': 'US', 'Iran': 'IR', 'Syria': 'SY',
            'Bolivia': 'BO', 'Venezuela': 'VE', 'Tanzania': 'TZ', 'Vietnam': 'VN', 'Laos': 'LA', 'Moldova': 'MD',
            'South Korea': 'KR', 'North Korea': 'KP', 'Ivory Coast': 'CI', 'Cape Verde': 'CV', 'Netherlands': 'NL',
            'Micronesia': 'FM', 'Brunei': 'BN', 'Czech Republic': 'CZ', 'Swaziland': 'SZ', 'Macedonia': 'MK',
            'Timor Leste': 'TL', 'Congo (Brazzaville)': 'CG', 'Democratic Republic of Congo': 'CD'}

NAME_TO_ISO2: Dict[str, str] = {norm_text(name): iso for table in (MEMBERS, OBSERVERS, VARIANTS)
                                for name, iso in table.items()}


# L'extraction du PDF coupe parfois un mot (« Russian Federatio n ») : même nom sans aucun espace, unique par construction
_SQUEEZED: Dict[str, str] = {key.replace(' ', ''): iso for key, iso in NAME_TO_ISO2.items()}


def un_country(name: str):
    """ISO2 d'un nom d'État tel que l'écrivent les documents de l'ONU, ou None (jamais deviné)."""
    key = norm_text(name)
    return NAME_TO_ISO2.get(key) or _SQUEEZED.get(key.replace(' ', ''))


_STATES = re.compile(r'(?<![a-z0-9])(' + '|'.join(re.escape(k).replace(r'\ ', ' ') for k in sorted(NAME_TO_ISO2, key=len, reverse=True))
                     + r')(?![a-z0-9])')


def find_states(text) -> List[str]:
    """États nommés dans un texte, dans l'ordre, sans doublon. Le plus long nom l'emporte et son texte est consommé :
    « Northern Ireland », dans « United Kingdom of Great Britain and Northern Ireland », ne désigne pas l'Irlande."""
    out: List[str] = []
    for match in _STATES.finditer(norm_text(text)):
        iso = NAME_TO_ISO2[match.group(1)]
        if iso not in out:
            out.append(iso)
    return out
