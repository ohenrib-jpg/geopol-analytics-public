"""
Territoires et souveraineté (décisions de l'auteur du 29/11/2026, addendum 122).

Règles de l'auteur :
1. Un territoire est rattaché à l'État dont il relève, sa souveraineté de droit : un événement à Nouméa touche la
   France. Raison géostratégique : par ses territoires, la France est présente sur presque toutes les zones du globe,
   avec la deuxième zone économique exclusive et des relations propres avec leurs voisins ; compté comme une unité
   autonome, un territoire serait exclu du système auquel il appartient.
2. Quand la souveraineté de droit est elle-même disputée, le territoire est rattaché à l'État qui l'administre de fait
   (Malouines, Chagos, Sahara occidental).
3. Les États en libre association avec la Nouvelle-Zélande (îles Cook, Niue) lui sont rattachés.
4. Tout problème de souveraineté porte un repère (« pastille ») qui sépare le de jure du de facto, sans spéculation :
   le rattachement ne change pas avec le repère (Groenland : Danemark seul, protectorat américain signalé).

Avant cette table, les territoires étaient comptés comme des pays (Groenland GL, Martinique MQ, Curaçao CW, Macao MO),
ou n'étaient situés nulle part (Nouvelle-Calédonie, Guyane, Porto Rico, Gibraltar, Malouines : « Global »). Hong Kong
était déjà compté avec la Chine (décision du 11/11/2026, addendum 103, `omega_zones.PLACE_COUNTRIES`).

Référence statique, rédigée le 29/11/2026 : codes ISO 3166-1 des territoires et leur État (ISO 3166-1, liste des
territoires non autonomes de l'ONU), repères sourcés ci-dessous.
"""
from typing import Dict, List, Optional

AS_OF = '2026-11-29'

# code du territoire -> État de rattachement, libellé français (affiché), noms sûrs (cherchés dans le texte des
# articles, sans majuscule requise : un nom qui est aussi un mot courant ou un nom de personne n'y est pas), autres
# libellés (reconnus seulement comme lieu déjà lu, jamais cherchés dans le texte : « La Réunion » est aussi « la réunion
# des ministres » ; les villes et ces noms passent par le registre mondial, qui exige leurs majuscules)
TERRITORIES: Dict[str, dict] = {
    # France : départements, régions et collectivités d'outre-mer
    'NC': {'state': 'FR', 'label': 'Nouvelle-Calédonie',
           'names': ['Nouvelle-Calédonie', 'New Caledonia', 'Kanaky']},
    'PF': {'state': 'FR', 'label': 'Polynésie française',
           'names': ['Polynésie française', 'French Polynesia', 'Tahiti']},
    'GF': {'state': 'FR', 'label': 'Guyane', 'names': ['Guyane française', 'French Guiana', 'Guyane']},
    'GP': {'state': 'FR', 'label': 'Guadeloupe', 'names': ['Guadeloupe']},
    'MQ': {'state': 'FR', 'label': 'Martinique', 'names': ['Martinique']},
    # « La Réunion » n'est lu que si « Réunion » porte sa majuscule (`capital`) : « La réunion des ministres » n'est pas
    # l'île, même en tête de phrase
    'RE': {'state': 'FR', 'label': 'La Réunion',
           'names': ['La Réunion', 'Île de La Réunion', 'Reunion Island', 'Réunion Island'], 'labels': ['Réunion'],
           'capital': 'Réunion'},
    'YT': {'state': 'FR', 'label': 'Mayotte', 'names': ['Mayotte']},
    'PM': {'state': 'FR', 'label': 'Saint-Pierre-et-Miquelon',
           'names': ['Saint-Pierre-et-Miquelon', 'Saint Pierre and Miquelon']},
    'WF': {'state': 'FR', 'label': 'Wallis-et-Futuna', 'names': ['Wallis-et-Futuna', 'Wallis and Futuna']},
    'BL': {'state': 'FR', 'label': 'Saint-Barthélemy', 'names': []},
    'MF': {'state': 'FR', 'label': 'Saint-Martin', 'names': ['Collectivité de Saint-Martin']},
    'TF': {'state': 'FR', 'label': 'Terres australes et antarctiques françaises',
           'names': ['Terres australes et antarctiques françaises', 'Îles Kerguelen', 'Kerguelen',
                     'French Southern Territories', 'Terre Adélie', 'Terre-Adélie', 'Îles Crozet', 'Îles Éparses']},
    # États-Unis
    'PR': {'state': 'US', 'label': 'Porto Rico', 'names': ['Porto Rico', 'Puerto Rico']},
    'GU': {'state': 'US', 'label': 'Guam', 'names': ['Guam']},
    'VI': {'state': 'US', 'label': 'Îles Vierges des États-Unis',
           'names': ['Îles Vierges des États-Unis', 'Îles Vierges américaines', 'US Virgin Islands',
                     'U.S. Virgin Islands', 'United States Virgin Islands']},
    'AS': {'state': 'US', 'label': 'Samoa américaines', 'names': ['Samoa américaines', 'American Samoa']},
    'MP': {'state': 'US', 'label': 'Îles Mariannes du Nord',
           'names': ['Îles Mariannes du Nord', 'Northern Mariana Islands', 'Saipan', 'Tinian']},
    'UM': {'state': 'US', 'label': 'Îles mineures éloignées des États-Unis',
           'names': ['Wake Island', 'Île de Wake', 'Midway Atoll', 'Midway Islands', 'Atoll de Midway',
                     'Johnston Atoll', 'Palmyra Atoll']},
    # Royaume-Uni : territoires d'outre-mer et dépendances de la Couronne
    'GI': {'state': 'GB', 'label': 'Gibraltar', 'names': ['Gibraltar']},
    'BM': {'state': 'GB', 'label': 'Bermudes', 'names': []},
    'KY': {'state': 'GB', 'label': 'Îles Caïmans', 'names': ['Îles Caïmans', 'Îles Caïman', 'Cayman Islands']},
    'VG': {'state': 'GB', 'label': 'Îles Vierges britanniques',
           'names': ['Îles Vierges britanniques', 'British Virgin Islands']},
    'AI': {'state': 'GB', 'label': 'Anguilla', 'names': []},
    'MS': {'state': 'GB', 'label': 'Montserrat', 'names': []},
    'TC': {'state': 'GB', 'label': 'Îles Turques-et-Caïques',
           'names': ['Îles Turques-et-Caïques', 'Turks and Caicos Islands', 'Turks and Caicos']},
    'SH': {'state': 'GB', 'label': 'Sainte-Hélène',
           'names': ['Saint Helena', 'Ascension Island', 'Tristan da Cunha']},
    'PN': {'state': 'GB', 'label': 'Îles Pitcairn', 'names': ['Îles Pitcairn', 'Pitcairn Islands', 'Pitcairn']},
    'GG': {'state': 'GB', 'label': 'Guernesey', 'names': ['Guernesey', 'Guernsey']},
    'JE': {'state': 'GB', 'label': 'Jersey', 'names': []},
    'IM': {'state': 'GB', 'label': 'Île de Man', 'names': ['Île de Man', 'Isle of Man']},
    # Souveraineté disputée : l'État qui administre de fait (règle 2), avec un repère
    'FK': {'state': 'GB', 'label': 'Malouines',
           'names': ['Îles Malouines', 'Malouines', 'Falkland Islands', 'Falklands', 'Islas Malvinas', 'Malvinas']},
    'GS': {'state': 'GB', 'label': 'Géorgie du Sud-et-les îles Sandwich du Sud',
           'names': ['Géorgie du Sud', 'South Georgia Island', 'Îles Sandwich du Sud', 'South Sandwich Islands']},
    'IO': {'state': 'GB', 'label': 'Chagos',
           'names': ['Chagos', 'Archipel des Chagos', 'Chagos Islands', 'Chagos Archipelago',
                     'British Indian Ocean Territory', "Territoire britannique de l'océan Indien"],
           'labels': ['Diego Garcia']},
    'EH': {'state': 'MA', 'label': 'Sahara occidental', 'names': ['Sahara occidental', 'Western Sahara']},
    # Pays-Bas : pays constitutifs et communes à statut particulier des Caraïbes
    'AW': {'state': 'NL', 'label': 'Aruba', 'names': []},
    'CW': {'state': 'NL', 'label': 'Curaçao', 'names': []},
    'SX': {'state': 'NL', 'label': 'Sint Maarten', 'names': []},
    'BQ': {'state': 'NL', 'label': 'Bonaire', 'names': []},
    # Danemark
    'GL': {'state': 'DK', 'label': 'Groenland', 'names': []},
    'FO': {'state': 'DK', 'label': 'Îles Féroé', 'names': ['Îles Féroé', 'Féroé', 'Faroe Islands', 'Faeroe Islands']},
    # Norvège
    'SJ': {'state': 'NO', 'label': 'Svalbard', 'names': ['Svalbard', 'Spitzberg', 'Spitsbergen', 'Jan Mayen']},
    'BV': {'state': 'NO', 'label': 'Île Bouvet', 'names': ['Île Bouvet', 'Bouvet Island']},
    # Australie
    'CX': {'state': 'AU', 'label': 'Île Christmas', 'names': ['Île Christmas', 'Christmas Island']},
    'CC': {'state': 'AU', 'label': 'Îles Cocos', 'names': ['Îles Cocos', 'Cocos Islands']},
    'NF': {'state': 'AU', 'label': 'Île Norfolk', 'names': ['Île Norfolk', 'Norfolk Island']},
    'HM': {'state': 'AU', 'label': 'Îles Heard-et-MacDonald', 'names': ['Heard Island']},
    # Nouvelle-Zélande : États en libre association et territoire (règle 3)
    'CK': {'state': 'NZ', 'label': 'Îles Cook', 'names': ['Cook Islands']},
    'NU': {'state': 'NZ', 'label': 'Niue', 'names': []},
    'TK': {'state': 'NZ', 'label': 'Tokelau', 'names': ['Tokelau']},
    # Chine : région administrative spéciale (Hong Kong : omega_zones.PLACE_COUNTRIES, addendum 103)
    'MO': {'state': 'CN', 'label': 'Macao', 'names': []},
    # Finlande
    'AX': {'state': 'FI', 'label': 'Åland', 'names': ['Åland', 'Îles Åland', 'Åland Islands', 'Aland Islands']},
}

# Repères de souveraineté (règle 4) : le rattachement de la table (ou d'omega_zones pour les lieux de théâtre) est
# inchangé ; le repère dit le de jure, le de facto et les revendications, avec sa source. Clés : code du territoire ou
# du pays, ou nom d'un lieu de théâtre d'omega_zones.
_UA_DE_JURE = ("Ukraine (intégrité territoriale : résolutions 68/262 du 27/03/2014 et ES-11/4 du 12/10/2022 de "
               "l'Assemblée générale de l'ONU)")
MARKERS: Dict[str, dict] = {
    'GL': {'status': 'protectorat', 'de_jure': ['DK'], 'de_facto': ['DK', 'US'],
           'note': "Souveraineté danoise (autonomie, loi de 2009) ; protectorat américain, statut en cours de "
                   "constitution (constat de l'auteur du 29/11/2026)."},
    'FK': {'status': 'disputé', 'de_jure': None, 'de_facto': ['GB'], 'claimants': ['AR'],
           'note': "Administré par le Royaume-Uni ; revendiqué par l'Argentine (territoire non autonome selon l'ONU)."},
    'GS': {'status': 'disputé', 'de_jure': None, 'de_facto': ['GB'], 'claimants': ['AR'],
           'note': "Administré par le Royaume-Uni ; revendiqué par l'Argentine."},
    'IO': {'status': 'disputé', 'de_jure': None, 'de_facto': ['GB'], 'claimants': ['MU'],
           'note': "Administré par le Royaume-Uni (base américano-britannique de Diego Garcia) ; revendiqué par "
                   "Maurice (avis consultatif de la CIJ du 25/02/2019) ; le traité de cession du 22/05/2025 n'est pas "
                   "en vigueur au 29/11/2026."},
    'EH': {'status': 'disputé', 'de_jure': None, 'de_facto': ['MA'], 'claimants': [],      # RASD : sans code ISO
           'note': "Contrôlé en majeure partie par le Maroc ; revendiqué par la RASD (Front Polisario) ; territoire "
                   "non autonome selon l'ONU, statut final non réglé."},
    'Crimea': {'status': 'occupé', 'de_jure': ['UA'], 'de_facto': ['RU'],
               'note': f"Annexée par la Russie en 2014 ; de jure : {_UA_DE_JURE}."},
    'Donbass': {'status': 'occupé', 'de_jure': ['UA'], 'de_facto': ['RU', 'UA'],
                'note': f"Occupé en majeure partie par la Russie, annexion proclamée en 2022 ; de jure : "
                        f"{_UA_DE_JURE}."},
    'Zaporijia': {'status': 'occupé', 'de_jure': ['UA'], 'de_facto': ['RU', 'UA'],
                  'note': f"Oblast occupé en partie par la Russie, annexion proclamée en 2022 ; de jure : "
                          f"{_UA_DE_JURE}."},
    'Kherson': {'status': 'occupé', 'de_jure': ['UA'], 'de_facto': ['RU', 'UA'],
                'note': f"Oblast occupé en partie (rive gauche du Dniepr), annexion proclamée en 2022 ; de jure : "
                        f"{_UA_DE_JURE}."},
    'Gaza': {'status': 'occupé', 'de_jure': ['PS'], 'de_facto': ['IL', 'PS'],
             'note': "Territoire palestinien occupé (avis consultatif de la CIJ du 19/07/2024) ; contrôle israélien et "
                     "administration palestinienne, chacun sur une partie."},
    'Cisjordanie': {'status': 'occupé', 'de_jure': ['PS'], 'de_facto': ['IL', 'PS'],
                    'note': "Territoire palestinien occupé (avis consultatif de la CIJ du 19/07/2024) ; occupation "
                            "militaire israélienne, administration palestinienne partielle."},
    'PS': {'status': 'occupé', 'de_jure': ['PS'], 'de_facto': ['IL', 'PS'],
           'note': "État reconnu par une majorité des membres de l'ONU ; territoires occupés par Israël (avis "
                   "consultatif de la CIJ du 19/07/2024)."},
    'Kashmir': {'status': 'disputé', 'de_jure': None, 'de_facto': ['IN', 'PK', 'CN'], 'claimants': ['IN', 'PK'],
                'note': "Partagé entre l'Inde, le Pakistan et la Chine (Aksai Chin), qui en administrent chacun une "
                        "partie ; l'Inde et le Pakistan revendiquent l'ensemble."},
    'XK': {'status': 'reconnaissance partielle', 'de_jure': None, 'de_facto': ['XK'], 'claimants': ['RS'],
           'note': "Indépendance proclamée le 17/02/2008 (conforme au droit international selon l'avis de la CIJ du "
                   "22/07/2010), reconnue par une partie des membres de l'ONU ; revendiqué par la Serbie."},
    # Classification de l'ONU (décisions de l'auteur du 29/11/2026, addendum 123) ; résolutions lues sur documents.un.org
    # le 29/11/2026 (Flask/modules/relations/un_docs.py). De facto : les États qui contrôlent (codes ISO) ; une autorité
    # qui n'est pas un État de l'ONU est nommée en clair à part (`de_facto_authority`), jamais comptée comme un pays
    'Golan': {'status': 'occupé', 'de_jure': ['SY'], 'de_facto': ['IL'],
              'note': "Plateau syrien occupé par Israël depuis 1967 ; l'imposition des lois israéliennes est « nulle et "
                      "non avenue » (résolution 497 du Conseil de sécurité, 17/12/1981) ; souveraineté israélienne "
                      "reconnue par les États-Unis (2019)."},
    'Abkhazia': {'status': 'sécession non reconnue', 'de_jure': ['GE'],
                 'de_facto': [], 'de_facto_authority': 'autorités séparatistes (soutien russe)', 'claimants': [],
                 'note': "Région de Géorgie selon l'ONU (« Abkhazia, Georgia » : résolution 77/293 de l'Assemblée "
                         "générale, 07/06/2023) ; autorités séparatistes, reconnues par la Russie, qui y stationne des "
                         "troupes."},
    'South Ossetia': {'status': 'sécession non reconnue', 'de_jure': ['GE'],
                      'de_facto': [], 'de_facto_authority': 'autorités séparatistes (soutien russe)',
                      'claimants': [],
                      'note': "Région de Géorgie selon l'ONU (« Tskhinvali region/South Ossetia, Georgia » : résolution "
                              "77/293 de l'Assemblée générale, 07/06/2023) ; autorités séparatistes, reconnues par la "
                              "Russie, qui y stationne des troupes."},
    'Transnistria': {'status': 'sécession non reconnue', 'de_jure': ['MD'],
                     'de_facto': [], 'de_facto_authority': 'autorités séparatistes (soutien russe)', 'claimants': [],
                     'note': "Région de Moldavie selon l'ONU (résolution 72/282 de l'Assemblée générale, 22/06/2018 : "
                             "retrait des forces militaires étrangères du territoire de la République de Moldova) ; "
                             "autorités séparatistes, politiquement rattachées à la Russie, qui y stationne des troupes."},
    'Northern Cyprus': {'status': 'sécession non reconnue', 'de_jure': ['CY'],
                        'de_facto': [], 'de_facto_authority': 'autorités chypriotes turques (soutien turc)',
                        'claimants': [],
                        'note': "Partie de la République de Chypre selon l'ONU (résolution 541 du Conseil de sécurité, "
                                "18/11/1983 : la sécession proclamée est « juridiquement nulle ») ; « République turque "
                                "de Chypre du Nord » reconnue par la seule Turquie, qui y stationne des troupes ; litige "
                                "de souveraineté ancien entre Chypre, soutenue par la Grèce, et la Turquie."},
    'TW': {'status': 'reconnaissance partielle', 'de_jure': None, 'de_facto': ['TW'], 'claimants': ['CN'],
           'note': "Gouverné par la République de Chine ; revendiqué par la République populaire de Chine ; reconnu "
                   "par une douzaine d'États."},
}
# Autres noms des lieux de théâtre d'omega_zones qui portent un repère (même lieu, autre orthographe)
_MARKER_ALIASES = {'Crimée': 'Crimea', 'Donbas': 'Donbass', 'West Bank': 'Cisjordanie',
                   'Cisjordanie occupée': 'Cisjordanie', 'Cachemire': 'Kashmir', 'Jammu': 'Kashmir',
                   'Golan Heights': 'Golan', 'Plateau du Golan': 'Golan', 'Hauteurs du Golan': 'Golan',
                   'Abkhazie': 'Abkhazia', 'Sukhumi': 'Abkhazia', 'Soukhoumi': 'Abkhazia', 'Sokhumi': 'Abkhazia',
                   'Ossétie du Sud': 'South Ossetia', 'Tskhinvali': 'South Ossetia',
                   'Transnistrie': 'Transnistria', 'Pridnestrovie': 'Transnistria', 'Tiraspol': 'Transnistria',
                   'Chypre du Nord': 'Northern Cyprus', 'North Cyprus': 'Northern Cyprus',
                   'République turque de Chypre du Nord': 'Northern Cyprus',
                   'Turkish Republic of Northern Cyprus': 'Northern Cyprus'}


def state_of(code: Optional[str]) -> Optional[str]:
    """État de rattachement d'un code pays : le code lui-même s'il n'est pas un territoire de la table."""
    if not code:
        return code
    entry = TERRITORIES.get(code)
    return entry['state'] if entry else code


def states_of(codes: List[str]) -> List[str]:
    """Codes rattachés à leur État, dans l'ordre, sans doublon (« Martinique / Guadeloupe » → FR)."""
    return list(dict.fromkeys(state_of(c) for c in codes if c))


def safe_names() -> List[tuple]:
    """[(nom, code du territoire)] cherchés dans le texte des articles (index des pays d'omega_zones)."""
    return [(name, cc) for cc, entry in TERRITORIES.items() for name in [entry['label']] + entry['names']
            if name in entry['names']]


def capital_words() -> Dict[str, str]:
    """{nom sûr : mot qui doit porter sa majuscule dans le texte} (« La Réunion » : « Réunion »)."""
    return {name: entry['capital'] for entry in TERRITORIES.values() if entry.get('capital')
            for name in entry['names'] if entry['capital'].lower() in name.lower()}


def labels() -> List[tuple]:
    """[(libellé, code du territoire)] : libellé affiché, noms sûrs et autres libellés ; servent à reconnaître un lieu
    déjà lu (`countries_named`, `zone_of`), jamais à chercher dans le texte."""
    return [(name, cc) for cc, entry in TERRITORIES.items()
            for name in [entry['label']] + entry['names'] + entry.get('labels', [])]


def marker_for(key: Optional[str]) -> Optional[dict]:
    """Repère de souveraineté d'un code (territoire ou pays) ou d'un lieu de théâtre, ou None. Un nouveau dictionnaire
    à chaque appel, avec la date de la table (`as_of`)."""
    if not key:
        return None
    key = _MARKER_ALIASES.get(key, key)
    marker = MARKERS.get(key)
    if marker is None:
        return None
    out = {'status': marker['status'], 'de_jure': marker['de_jure'], 'de_facto': marker['de_facto'],
           'de_facto_authority': marker.get('de_facto_authority'), 'claimants': marker.get('claimants', []),
           'note': marker['note'], 'as_of': AS_OF}
    return out
