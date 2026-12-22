"""
Flask/modules/game_theory/advisory_geo_ext.py
Rattachement des pays pour les émetteurs d'avis aux voyageurs du lot 6b-3 : Japon (code numérique du ministère), France
(nom français des fiches), Chine (nom chinois dans les titres des rappels). La Nouvelle-Zélande publie des codes ISO.

Même discipline que `advisory_geo.py` : un nom absent des tables n'est jamais deviné, il est rendu comme « non reconnu ».
Les tables ont été établies sur les listes réelles du 7 octobre 2026 (207 codes japonais, 202 noms français) et relues
contre elles par les tests.
"""

import re
from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------------------------------------------
# Japon : codes de pays du ministère des Affaires étrangères (`/info/pcinfectionspothazardinfo_NNN.html`,
# `/info/csv/MST_COUNTRY_NAME.csv`). Pas des indicatifs téléphoniques : un numéro d'ordre propre au ministère.
# ---------------------------------------------------------------------------------------------------------------

JP_CODE_TO_ISO2: Dict[str, str] = {
    '001': 'IN', '002': 'ID', '003': 'KR', '004': 'KH', '005': 'SG', '006': 'LK', '007': 'TH', '008': 'TW', '009': 'CN',
    '010': 'NP', '011': 'PK', '012': 'BD', '013': 'PH', '014': 'BN', '015': 'VN', '016': 'HK', '017': 'MY', '018': 'MM',
    '019': 'MN', '020': 'LA', '024': 'MV', '035': 'KP', '036': 'MO', '039': 'BT', '041': 'AF', '042': 'AE', '043': 'YE',
    '044': 'IL', '045': 'IQ', '046': 'IR', '047': 'OM', '048': 'QA', '049': 'KW', '050': 'SA', '051': 'SY', '052': 'TR',
    '053': 'BH', '054': 'JO', '055': 'LB', '071': 'AU', '072': 'SB', '073': 'WS', '074': 'NZ', '075': 'PG', '076': 'FJ',
    '078': 'VU', '079': 'PF', '091': 'DZ', '092': 'AO', '093': 'UG', '094': 'EG', '095': 'ET', '096': 'GH', '097': 'GA',
    '098': 'CM', '099': 'GN', '100': 'KE', '101': 'CI', '102': 'CG', '103': 'CD', '104': 'ZM', '105': 'SL', '106': 'ZW',
    '107': 'SD', '108': 'SC', '109': 'SN', '110': 'SO', '111': 'TZ', '112': 'CF', '113': 'TN', '114': 'TG', '115': 'NG',
    '116': 'NE', '117': 'BF', '118': 'BJ', '119': 'MG', '120': 'MW', '121': 'ML', '122': 'ZA', '123': 'MZ', '124': 'MA',
    '125': 'LY', '126': 'LR', '127': 'BI', '130': 'LS', '131': 'RW', '135': 'KM', '137': 'TD', '139': 'ER', '140': 'GW',
    '141': 'DJ', '142': 'EH', '143': 'NA', '151': 'IE', '152': 'AZ', '153': 'IT', '154': 'GB', '155': 'EE', '156': 'AT',
    '157': 'NL', '158': 'GR', '159': 'CH', '160': 'SE', '161': 'ES', '162': 'SI', '163': 'CZ', '164': 'DK', '165': 'DE',
    '166': 'NO', '167': 'VA', '168': 'HU', '169': 'FI', '170': 'FR', '171': 'BG', '172': 'BE', '173': 'PL', '174': 'PT',
    '175': 'RS', '176': 'LU', '177': 'RO', '178': 'RU', '179': 'ME', '180': 'XK', '182': 'UA', '183': 'UZ', '184': 'SK',
    '185': 'BY', '186': 'LV', '187': 'KZ', '188': 'HR', '191': 'BA', '192': 'LT', '193': 'CY', '195': 'MT', '196': 'AL',
    '197': 'GI', '198': 'MD', '199': 'AM', '200': 'GE', '201': 'TJ', '202': 'TM', '205': 'MK', '221': 'US', '222': 'CA',
    '223': 'MP', '224': 'GU', '241': 'AR', '242': 'UY', '243': 'EC', '244': 'SV', '245': 'CU', '246': 'GT', '247': 'CR',
    '248': 'CO', '249': 'JM', '250': 'SR', '251': 'CL', '252': 'DO', '253': 'TT', '254': 'NI', '255': 'HT', '256': 'PA',
    '257': 'BS', '258': 'PY', '259': 'BR', '260': 'VE', '261': 'PE', '262': 'BO', '263': 'HN', '264': 'MX', '265': 'KG',
    '268': 'KI', '269': 'MH', '270': 'FM', '271': 'NR', '272': 'PW', '273': 'TO', '274': 'TV', '275': 'CV', '276': 'GQ',
    '277': 'GM', '278': 'MR', '279': 'MU', '280': 'ST', '281': 'SZ', '282': 'IS', '283': 'LI', '284': 'MC', '285': 'SM',
    '286': 'AG', '287': 'BB', '288': 'BZ', '289': 'DM', '290': 'GD', '291': 'KN', '292': 'LC', '293': 'VC', '294': 'GY',
    '295': 'TL', '296': 'BW', '297': 'AD', '299': 'NC', '300': 'CK', '301': 'SS', '777': 'NU',
}
# Codes du ministère volontairement sans pays : 226 Hawaï (un État américain), 298 « non précisé ».

# ---------------------------------------------------------------------------------------------------------------
# France : noms des fiches « Conseils aux voyageurs » (liste déroulante de la page des conseils, 202 entrées)
# ---------------------------------------------------------------------------------------------------------------

FR_NAME_TO_ISO2: Dict[str, object] = {
    'Afghanistan': 'AF', 'Afrique du Sud': 'ZA', 'Albanie': 'AL', 'Algérie': 'DZ', 'Allemagne': 'DE', 'Andorre': 'AD',
    'Angola': 'AO', 'Antarctique': 'AQ', 'Antigua-et-Barbuda': 'AG', 'Arabie saoudite': 'SA', 'Argentine': 'AR',
    'Arménie': 'AM', 'Australie': 'AU', 'Autriche': 'AT', 'Azerbaïdjan': 'AZ', 'Bahamas': 'BS', 'Bahreïn': 'BH',
    'Bangladesh': 'BD', 'Barbade': 'BB', 'Belgique': 'BE', 'Belize': 'BZ', 'Bénin': 'BJ', 'Bhoutan': 'BT',
    'Biélorussie': 'BY', 'Birmanie': 'MM', 'Bolivie': 'BO', 'Bosnie-Herzégovine': 'BA', 'Botswana': 'BW',
    'Brésil': 'BR', 'Brunei': 'BN', 'Bulgarie': 'BG', 'Burkina-Faso': 'BF', 'Burundi': 'BI', 'Cambodge': 'KH',
    'Cameroun': 'CM', 'Canada': 'CA', 'Cap-Vert': 'CV', 'Chili': 'CL', 'Chine': 'CN', 'Chypre': 'CY',
    'Colombie': 'CO', 'Comores': 'KM', 'Congo': 'CG', 'Corée du Nord': 'KP', 'Corée du Sud': 'KR',
    'Costa Rica': 'CR', "Côte d'Ivoire": 'CI', 'Croatie': 'HR', 'Cuba': 'CU', 'Danemark': 'DK', 'Djibouti': 'DJ',
    'Dominique': 'DM', 'Égypte': 'EG', 'Émirats arabes unis': 'AE', 'Équateur': 'EC', 'Erythrée': 'ER',
    'Espagne': 'ES', 'Estonie': 'EE', 'Eswatini': 'SZ', 'États fédérés de Micronésie': 'FM', 'États-Unis': 'US',
    'Éthiopie': 'ET', 'Finlande': 'FI', 'Gabon': 'GA', 'Gambie': 'GM', 'Géorgie': 'GE', 'Ghana': 'GH', 'Grèce': 'GR',
    'Grenade': 'GD', 'Groenland': 'GL', 'Guatemala': 'GT', 'Guinée': 'GN', 'Guinée équatoriale': 'GQ',
    'Guinée-Bissao': 'GW', 'Guyana': 'GY', 'Haïti': 'HT', 'Honduras': 'HN', 'Hong Kong': 'HK', 'Hongrie': 'HU',
    'Îles Cook': 'CK', 'Iles Fidji': 'FJ', 'Iles Marshall': 'MH', 'Iles Salomon': 'SB', 'Inde': 'IN',
    'Indonésie': 'ID', 'Irak': 'IQ', 'Iran': 'IR', 'Irlande': 'IE', 'Islande': 'IS', 'Israël/Palestine': ('IL', 'PS'),
    'Italie': 'IT', 'Jamaïque': 'JM', 'Japon': 'JP', 'Jordanie': 'JO', 'Kazakhstan': 'KZ', 'Kénya': 'KE',
    'Kirghizstan': 'KG', 'Kiribati': 'KI', 'Kosovo': 'XK', 'Koweït': 'KW', 'Laos': 'LA', 'Lésotho': 'LS',
    'Lettonie': 'LV', 'Liban': 'LB', 'Libéria': 'LR', 'Libye': 'LY', 'Liechtenstein': 'LI', 'Lituanie': 'LT',
    'Luxembourg': 'LU', 'Macao': 'MO', 'Macédoine du Nord': 'MK', 'Madagascar': 'MG', 'Malaisie': 'MY',
    'Malawi': 'MW', 'Maldives': 'MV', 'Mali': 'ML', 'Malte': 'MT', 'Maroc': 'MA', 'Maurice': 'MU',
    'Mauritanie': 'MR', 'Mexique': 'MX', 'Moldavie': 'MD', 'Monaco': 'MC', 'Mongolie': 'MN', 'Montenegro': 'ME',
    'Mozambique': 'MZ', 'Namibie': 'NA', 'Nauru': 'NR', 'Népal': 'NP', 'Nicaragua': 'NI', 'Niger': 'NE',
    'Nigéria': 'NG', 'Niue': 'NU', 'Norvège': 'NO', 'Nouvelle-Zélande': 'NZ', 'Oman': 'OM', 'Ouganda': 'UG',
    'Ouzbékistan': 'UZ', 'Pakistan': 'PK', 'Panama': 'PA', 'Papouasie-Nouvelle-Guinée': 'PG', 'Paraguay': 'PY',
    'Pays-Bas': 'NL', 'Pérou': 'PE', 'Philippines': 'PH', 'Pologne': 'PL', 'Portugal': 'PT', 'Qatar': 'QA',
    'République centrafricaine': 'CF', 'République démocratique du Congo': 'CD', 'République des Palaos': 'PW',
    'République dominicaine': 'DO', 'République tchèque': 'CZ', 'Roumanie': 'RO', 'Royaume-Uni': 'GB', 'Russie': 'RU',
    'Rwanda': 'RW', 'Saint-Christophe-et-Niévès': 'KN', 'Saint-Marin': 'SM', 'Saint-Vincent-et-les-Grenadines': 'VC',
    'Sainte-Hélène': 'SH', 'Sainte-Lucie': 'LC', 'Salvador': 'SV', 'Samoa': 'WS', 'Sao Tomé-et-Principe': 'ST',
    'Sénégal': 'SN', 'Serbie': 'RS', 'Seychelles': 'SC', 'Sierra Leone': 'SL', 'Singapour': 'SG', 'Slovaquie': 'SK',
    'Slovénie': 'SI', 'Somalie': 'SO', 'Soudan': 'SD', 'Soudan du Sud': 'SS', 'Sri Lanka': 'LK', 'Suède': 'SE',
    'Suisse': 'CH', 'Suriname': 'SR', 'Syrie': 'SY', 'Tadjikistan': 'TJ', 'Taïwan': 'TW', 'Tanzanie': 'TZ',
    'Tchad': 'TD', 'Thaïlande': 'TH', 'Timor oriental': 'TL', 'Togo': 'TG', 'Tonga': 'TO', 'Trinité-et-Tobago': 'TT',
    'Tunisie': 'TN', 'Turkménistan': 'TM', 'Turquie': 'TR', 'Tuvalu': 'TV', 'Ukraine': 'UA', 'Uruguay': 'UY',
    'Vanuatu': 'VU', 'Vatican (Saint-Siège)': 'VA', 'Vénézuéla': 'VE', 'Vietnam': 'VN', 'Yémen': 'YE', 'Zambie': 'ZM',
    'Zimbabwé': 'ZW',
}


def fr_slug(name: str) -> str:
    """Segment d'adresse d'une fiche française : le nom sans accents, en minuscules, séparé par des tirets. Vérifié sur
    les 202 fiches (201 identiques ; la fiche « Irak » est à `irak`, alors que la redirection de son identifiant mène à
    `iraq`, qui n'a pas de page de sécurité)."""
    import unicodedata
    ascii_name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', ascii_name).strip('-')


# ---------------------------------------------------------------------------------------------------------------
# Chine : noms de pays tels qu'ils figurent dans les titres des rappels de sécurité du ministère (cs.mfa.gov.cn).
# Le plus long l'emporte et son texte est consommé : « 刚果（金） » avant « 刚果（布） », « 几内亚比绍 » et « 赤道几内亚 »
# avant « 几内亚 », « 南苏丹 » avant « 苏丹 », « 印度尼西亚 » avant « 印度 », « 尼日利亚 » avant « 尼日尔 »…
# Taïwan, Hong Kong et Macao sont volontairement absents : la Chine ne les traite pas comme des pays étrangers.
# ---------------------------------------------------------------------------------------------------------------

ZH_NAME_TO_ISO2: Dict[str, str] = {
    '阿富汗': 'AF', '阿尔巴尼亚': 'AL', '阿尔及利亚': 'DZ', '安道尔': 'AD', '安哥拉': 'AO', '安提瓜和巴布达': 'AG',
    '阿根廷': 'AR', '亚美尼亚': 'AM', '澳大利亚': 'AU', '澳洲': 'AU', '奥地利': 'AT', '阿塞拜疆': 'AZ', '巴哈马': 'BS',
    '巴林': 'BH', '孟加拉国': 'BD', '孟加拉': 'BD', '巴巴多斯': 'BB', '白俄罗斯': 'BY', '比利时': 'BE', '伯利兹': 'BZ',
    '贝宁': 'BJ', '不丹': 'BT', '玻利维亚': 'BO', '波斯尼亚和黑塞哥维那': 'BA', '波黑': 'BA', '博茨瓦纳': 'BW',
    '巴西': 'BR', '文莱': 'BN', '保加利亚': 'BG', '布基纳法索': 'BF', '布隆迪': 'BI', '柬埔寨': 'KH', '喀麦隆': 'CM',
    '加拿大': 'CA', '佛得角': 'CV', '中非共和国': 'CF', '中非': 'CF', '乍得': 'TD', '智利': 'CL', '中国': 'CN',
    '哥伦比亚': 'CO', '科摩罗': 'KM', '刚果（布）': 'CG', '刚果(布)': 'CG', '刚果共和国': 'CG', '刚果（金）': 'CD',
    '刚果(金)': 'CD', '刚果民主共和国': 'CD', '哥斯达黎加': 'CR', '科特迪瓦': 'CI', '克罗地亚': 'HR', '古巴': 'CU',
    '塞浦路斯': 'CY', '捷克': 'CZ', '丹麦': 'DK', '吉布提': 'DJ', '多米尼克': 'DM', '多米尼加共和国': 'DO',
    '多米尼加': 'DO', '厄瓜多尔': 'EC', '埃及': 'EG', '萨尔瓦多': 'SV', '赤道几内亚': 'GQ', '厄立特里亚': 'ER',
    '爱沙尼亚': 'EE', '斯威士兰': 'SZ', '埃斯瓦蒂尼': 'SZ', '埃塞俄比亚': 'ET', '斐济': 'FJ', '芬兰': 'FI',
    '法国': 'FR', '加蓬': 'GA', '冈比亚': 'GM', '格鲁吉亚': 'GE', '德国': 'DE', '加纳': 'GH', '希腊': 'GR',
    '格林纳达': 'GD', '危地马拉': 'GT', '几内亚比绍': 'GW', '几内亚': 'GN', '圭亚那': 'GY', '海地': 'HT',
    '洪都拉斯': 'HN', '匈牙利': 'HU', '冰岛': 'IS', '印度尼西亚': 'ID', '印尼': 'ID', '印度': 'IN', '伊朗': 'IR',
    '伊拉克': 'IQ', '爱尔兰': 'IE', '以色列': 'IL', '意大利': 'IT', '牙买加': 'JM', '日本': 'JP', '约旦': 'JO',
    '哈萨克斯坦': 'KZ', '肯尼亚': 'KE', '基里巴斯': 'KI', '朝鲜': 'KP', '韩国': 'KR', '科威特': 'KW',
    '吉尔吉斯斯坦': 'KG', '老挝': 'LA', '拉脱维亚': 'LV', '黎巴嫩': 'LB', '莱索托': 'LS', '利比里亚': 'LR',
    '利比亚': 'LY', '列支敦士登': 'LI', '立陶宛': 'LT', '卢森堡': 'LU', '马达加斯加': 'MG', '马拉维': 'MW',
    '马来西亚': 'MY', '马尔代夫': 'MV', '马里': 'ML', '马耳他': 'MT', '马绍尔群岛': 'MH', '毛里塔尼亚': 'MR',
    '毛里求斯': 'MU', '墨西哥': 'MX', '密克罗尼西亚': 'FM', '摩尔多瓦': 'MD', '摩纳哥': 'MC', '蒙古': 'MN',
    '黑山': 'ME', '摩洛哥': 'MA', '莫桑比克': 'MZ', '缅甸': 'MM', '纳米比亚': 'NA', '瑙鲁': 'NR', '尼泊尔': 'NP',
    '荷兰': 'NL', '新西兰': 'NZ', '尼加拉瓜': 'NI', '尼日利亚': 'NG', '尼日尔': 'NE', '北马其顿': 'MK', '挪威': 'NO',
    '阿曼': 'OM', '巴基斯坦': 'PK', '帕劳': 'PW', '巴勒斯坦': 'PS', '巴拿马': 'PA', '巴布亚新几内亚': 'PG',
    '巴拉圭': 'PY', '秘鲁': 'PE', '菲律宾': 'PH', '波兰': 'PL', '葡萄牙': 'PT', '卡塔尔': 'QA', '罗马尼亚': 'RO',
    '俄罗斯': 'RU', '卢旺达': 'RW', '圣基茨和尼维斯': 'KN', '圣卢西亚': 'LC', '圣文森特和格林纳丁斯': 'VC',
    '萨摩亚': 'WS', '圣马力诺': 'SM', '圣多美和普林西比': 'ST', '沙特阿拉伯': 'SA', '沙特': 'SA', '塞内加尔': 'SN',
    '塞尔维亚': 'RS', '塞舌尔': 'SC', '塞拉利昂': 'SL', '新加坡': 'SG', '斯洛伐克': 'SK', '斯洛文尼亚': 'SI',
    '所罗门群岛': 'SB', '索马里': 'SO', '南非': 'ZA', '南苏丹': 'SS', '西班牙': 'ES', '斯里兰卡': 'LK', '苏丹': 'SD',
    '苏里南': 'SR', '瑞典': 'SE', '瑞士': 'CH', '叙利亚': 'SY', '塔吉克斯坦': 'TJ', '坦桑尼亚': 'TZ', '泰国': 'TH',
    '东帝汶': 'TL', '多哥': 'TG', '汤加': 'TO', '特立尼达和多巴哥': 'TT', '突尼斯': 'TN', '土耳其': 'TR',
    '土库曼斯坦': 'TM', '图瓦卢': 'TV', '乌干达': 'UG', '乌克兰': 'UA', '阿联酋': 'AE', '阿拉伯联合酋长国': 'AE',
    '英国': 'GB', '美国': 'US', '乌拉圭': 'UY', '乌兹别克斯坦': 'UZ', '瓦努阿图': 'VU', '梵蒂冈': 'VA',
    '委内瑞拉': 'VE', '越南': 'VN', '也门': 'YE', '赞比亚': 'ZM', '津巴布韦': 'ZW', '科索沃': 'XK',
}

_ZH_NAMES_BY_LENGTH = sorted(ZH_NAME_TO_ISO2, key=len, reverse=True)


def zh_countries(title: str) -> List[Tuple[str, int, int]]:
    """Pays nommés dans un titre chinois : [(code ISO, début, fin)], le plus long nom d'abord, son texte consommé.
    Une même occurrence ne sert qu'une fois (« 刚果（金） » ne donne pas aussi « 刚果 »)."""
    text = title or ''
    taken = [False] * len(text)
    found: List[Tuple[str, int, int]] = []
    for name in _ZH_NAMES_BY_LENGTH:
        start = 0
        while True:
            i = text.find(name, start)
            if i < 0:
                break
            if not any(taken[i:i + len(name)]):
                found.append((ZH_NAME_TO_ISO2[name], i, i + len(name)))
                for k in range(i, i + len(name)):
                    taken[k] = True
            start = i + len(name)
    return sorted(found, key=lambda x: x[1])
