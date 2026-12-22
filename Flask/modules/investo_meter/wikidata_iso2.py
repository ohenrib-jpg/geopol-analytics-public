"""Pays et territoires de Wikidata avec leur code ISO 3166-1 alpha-2 (propriété P297).

Sert à rattacher le pays (P17) d'une filiale ou d'une maison mère lue dans Wikidata. Table écrite à la main jusqu'au
20/12/2026 : 107 entrées, sans le Gabon (« Total Gabon », filiale de TotalEnergies, restait sans pays, constaté sur le site
le 20/12/2026). Générée le 20/12/2026 par la requête SPARQL suivante sur query.wikidata.org (224 entrées ; aucun conflit
avec la table écrite à la main, qui reste prioritaire) :

    SELECT ?c ?iso WHERE { ?c wdt:P297 ?iso . ?c wdt:P31 ?t .
      VALUES ?t { wd:Q6256 wd:Q3624078 wd:Q15634554 wd:Q46395 wd:Q1763527 wd:Q161243 } }

(pays, État souverain, État à reconnaissance limitée, territoire britannique d'outre-mer, État constitutif, territoire
dépendant). Les Pays-Bas (Q55) n'y figurent pas sous ce code : la table écrite à la main les garde.
"""

WIKIDATA_ISO2 = {
    'Q16': 'CA', 'Q17': 'JP', 'Q20': 'NO', 'Q27': 'IE', 'Q28': 'HU', 'Q29': 'ES', 'Q30': 'US', 'Q31': 'BE',
    'Q32': 'LU', 'Q33': 'FI', 'Q34': 'SE', 'Q35': 'DK', 'Q36': 'PL', 'Q37': 'LT', 'Q38': 'IT', 'Q39': 'CH',
    'Q40': 'AT', 'Q41': 'GR', 'Q43': 'TR', 'Q45': 'PT', 'Q77': 'UY', 'Q79': 'EG', 'Q96': 'MX', 'Q114': 'KE',
    'Q115': 'ET', 'Q117': 'GH', 'Q142': 'FR', 'Q145': 'GB', 'Q148': 'CN', 'Q155': 'BR', 'Q159': 'RU', 'Q183': 'DE',
    'Q184': 'BY', 'Q189': 'IS', 'Q191': 'EE', 'Q211': 'LV', 'Q212': 'UA', 'Q213': 'CZ', 'Q214': 'SK', 'Q215': 'SI',
    'Q217': 'MD', 'Q218': 'RO', 'Q219': 'BG', 'Q221': 'MK', 'Q222': 'AL', 'Q223': 'GL', 'Q224': 'HR', 'Q225': 'BA',
    'Q227': 'AZ', 'Q228': 'AD', 'Q229': 'CY', 'Q230': 'GE', 'Q232': 'KZ', 'Q233': 'MT', 'Q235': 'MC', 'Q236': 'ME',
    'Q237': 'VA', 'Q238': 'SM', 'Q241': 'CU', 'Q242': 'BZ', 'Q244': 'BB', 'Q252': 'ID', 'Q258': 'ZA', 'Q262': 'DZ',
    'Q265': 'UZ', 'Q298': 'CL', 'Q334': 'SG', 'Q347': 'LI', 'Q398': 'BH', 'Q399': 'AM', 'Q403': 'RS', 'Q408': 'AU',
    'Q414': 'AR', 'Q419': 'PE', 'Q423': 'KP', 'Q424': 'KH', 'Q574': 'TL', 'Q657': 'TD', 'Q664': 'NZ', 'Q668': 'IN',
    'Q672': 'TV', 'Q678': 'TO', 'Q683': 'WS', 'Q685': 'SB', 'Q686': 'VU', 'Q691': 'PG', 'Q695': 'PW', 'Q697': 'NR',
    'Q702': 'FM', 'Q709': 'MH', 'Q710': 'KI', 'Q711': 'MN', 'Q712': 'FJ', 'Q717': 'VE', 'Q730': 'SR', 'Q733': 'PY',
    'Q734': 'GY', 'Q736': 'EC', 'Q739': 'CO', 'Q750': 'BO', 'Q754': 'TT', 'Q757': 'VC', 'Q760': 'LC', 'Q763': 'KN',
    'Q766': 'JM', 'Q769': 'GD', 'Q774': 'GT', 'Q778': 'BS', 'Q781': 'AG', 'Q783': 'HN', 'Q784': 'DM', 'Q786': 'DO',
    'Q790': 'HT', 'Q792': 'SV', 'Q794': 'IR', 'Q796': 'IQ', 'Q800': 'CR', 'Q801': 'IL', 'Q804': 'PA', 'Q805': 'YE',
    'Q810': 'JO', 'Q811': 'NI', 'Q813': 'KG', 'Q817': 'KW', 'Q819': 'LA', 'Q822': 'LB', 'Q826': 'MV', 'Q833': 'MY',
    'Q836': 'MM', 'Q837': 'NP', 'Q842': 'OM', 'Q843': 'PK', 'Q846': 'QA', 'Q851': 'SA', 'Q854': 'LK', 'Q858': 'SY',
    'Q863': 'TJ', 'Q865': 'TW', 'Q869': 'TH', 'Q874': 'TM', 'Q878': 'AE', 'Q881': 'VN', 'Q884': 'KR', 'Q889': 'AF',
    'Q902': 'BD', 'Q912': 'ML', 'Q916': 'AO', 'Q917': 'BT', 'Q921': 'BN', 'Q924': 'TZ', 'Q928': 'PH', 'Q929': 'CF',
    'Q945': 'TG', 'Q948': 'TN', 'Q953': 'ZM', 'Q954': 'ZW', 'Q958': 'SS', 'Q962': 'BJ', 'Q963': 'BW', 'Q965': 'BF',
    'Q967': 'BI', 'Q970': 'KM', 'Q971': 'CG', 'Q974': 'CD', 'Q977': 'DJ', 'Q983': 'GQ', 'Q986': 'ER', 'Q1000': 'GA',
    'Q1005': 'GM', 'Q1006': 'GN', 'Q1007': 'GW', 'Q1008': 'CI', 'Q1009': 'CM', 'Q1011': 'CV', 'Q1013': 'LS', 'Q1014': 'LR',
    'Q1016': 'LY', 'Q1019': 'MG', 'Q1020': 'MW', 'Q1025': 'MR', 'Q1027': 'MU', 'Q1028': 'MA', 'Q1029': 'MZ', 'Q1030': 'NA',
    'Q1032': 'NE', 'Q1033': 'NG', 'Q1036': 'UG', 'Q1037': 'RW', 'Q1039': 'ST', 'Q1041': 'SN', 'Q1042': 'SC', 'Q1044': 'SL',
    'Q1045': 'SO', 'Q1049': 'SD', 'Q1050': 'SZ', 'Q1246': 'XK', 'Q1410': 'GI', 'Q5785': 'KY', 'Q8646': 'HK', 'Q9648': 'FK',
    'Q13353': 'MS', 'Q14773': 'MO', 'Q17012': 'GP', 'Q17054': 'MQ', 'Q17070': 'RE', 'Q18221': 'TC', 'Q21203': 'AW', 'Q23635': 'BM',
    'Q25228': 'AI', 'Q25279': 'CW', 'Q25305': 'VG', 'Q26273': 'SX', 'Q26988': 'CK', 'Q29999': 'NL', 'Q33788': 'NC', 'Q34020': 'NU',
    'Q35086': 'GS', 'Q35672': 'PN', 'Q36823': 'TK', 'Q43448': 'IO', 'Q129003': 'TF', 'Q161258': 'CP', 'Q192184': 'SH', 'Q219060': 'PS',
}
