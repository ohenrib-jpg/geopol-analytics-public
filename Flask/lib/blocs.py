"""
Blocs transnationaux et appartenances datées (décision de l'auteur du 29/10/2026).

Un flux porte le pays de son édition (`rss_feeds.country`) ; l'appartenance d'un pays à un bloc est un fait du pays, pas
du flux, et elle a une date (le Royaume-Uni a quitté l'Union le 31/01/2020). Deux tables, configurables par déploiement :
- `blocs` : code, libellé, nature (politique, économique, militaire, monétaire), rang (le politique avant l'économique :
  pour le Brésil, BRICS avant MERCOSUR), source ;
- `bloc_members` : bloc, pays (ISO 3166-1), entrée, sortie (vide : toujours membre), source.
Les blocs d'un flux se déduisent du pays de son édition, à la date voulue.

Référence initiale : l'Union européenne seule, le bloc dont le Politico-Meter a besoin (ses personnalités `EU`). Les
autres blocs entrent avec leurs sources quand un module en a besoin (lot 3), pas par avance.

Alliances (théorie des jeux, liste validée par l'auteur le 06/11/2026, addendum 89) : blocs militaires et traités de
défense, avec leurs appartenances datées, et `ENGAGEMENTS`, la nature de chaque lien et sa condition :
- `defense_mutuelle` : clause d'assistance, conditionnelle ; un engagement n'est « déclenché » que par un acte établi ;
- `force_commune` : une force constituée, sans clause propre ;
- `cooperation` : un lien sans obligation (renseignement, coordination), qui témoigne d'une proximité.
Une alliance n'est pas une belligérance : un membre n'est partie à un conflit que par ses actes (UCDP, Oracle). Les
codes des blocs ne sont jamais des codes de pays ISO 3166-1 (`is_bloc` refuse un bloc là où l'on attend un pays).
"""

import logging
from datetime import date
from typing import Dict, Iterable, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

_EU_SITE = ("Union européenne, « Pays de l'UE » (european-union.europa.eu/principles-countries-history/eu-countries), "
            "année d'adhésion relue le 29/10/2026 pour les 27 ; jour : traité d'adhésion, non relu")
_UK_EXIT = "accord de retrait du Royaume-Uni, entré en vigueur le 01/02/2020 (membre jusqu'au 31/01/2020)"

_UN_SITE = "Organisation des Nations unies (un.org) ; appartenances non renseignées"

_NATO_SITE = ("OTAN, « Member countries » (nato.int/cps/en/natohq/topics_52044.htm, relu le 06/11/2026 : 32 membres, "
              "dix élargissements) ; fondateurs : entrée en vigueur du traité (24/08/1949) ; jours d'adhésion "
              "non relus")
_CSTO_SRC = ("Traité de sécurité collective (Tachkent, 15/05/1992), entré en vigueur le 20/04/1994 ; jours d'adhésion "
             "non relus ; anciens membres (Azerbaïdjan, Géorgie, Ouzbékistan) non versés")
_RUKP_SRC = ("Traité de partenariat stratégique global Russie-Corée du Nord (signé à Pyongyang en juin 2024), "
             "en vigueur le 04/12/2024 (échange des instruments de ratification ; TASS, KCNA)")
_USJP_SRC = "Traité de coopération mutuelle et de sécurité États-Unis-Japon (19/01/1960), en vigueur le 23/06/1960"
_USPH_SRC = "Traité de défense mutuelle États-Unis-Philippines (30/08/1951), en vigueur le 27/08/1952"
_USKR_SRC = "Traité de défense mutuelle États-Unis-Corée du Sud (01/10/1953), en vigueur le 17/11/1954"
_ANZUS_SRC = "Traité ANZUS (01/09/1951), en vigueur le 29/04/1952"
_AES_SRC = ("Charte du Liptako-Gourma instituant l'Alliance des États du Sahel (16/09/2023), transmise à l'ONU "
            "(documents.un.org, n2328781)")
_GCC_SRC = ("Accord de défense commune du Conseil de coopération du Golfe (sommet de Manama, 31/12/2000 ; "
            "CRS RS20831) ; texte de la clause non retrouvé")
_NORDEFCO_SRC = "Protocole d'accord NORDEFCO (Helsinki, 04/11/2009)"
_RSII_SRC = ("Centre d'information commun de Bagdad, annoncé fin septembre 2015 (Al Jazeera, 14/10/2015 ; "
             "Times of Israel) ; jour approximatif ; classé « ancienne coopération » par Wikipédia, date de fin "
             "non établie")
_ASSAD_FALL = "chute du gouvernement de Bachar el-Assad, partie au centre de Bagdad, le 08/12/2024"

# Blocs économiques (étude d'événements multi-blocs, addendum 103 : en paix, la logique économique est première ; en
# tension, la militaire). Dates relues le 11/11/2026 ; un jour non relu le dit.
_EUTR_SRC = ("Décision n° 1/95 du Conseil d'association CE-Turquie (22/12/1995, JO L 35 du 13/02/1996, eur-lex), entrée "
             "en vigueur le 31/12/1995 selon une décision du Conseil de 2025 (WIPO : 01/01/1996 ; Commission : phase "
             "finale effective au 01/07/1996) ; membres de l'Union à leur date d'entrée")
_EUTR_UK_EXIT = ("fin de la période de transition du retrait du Royaume-Uni (31/12/2020) ; accord de libre-échange "
                 "Royaume-Uni-Turquie au 01/01/2021")
_BRICS_SRC = ("premier sommet du BRIC à Iekaterinbourg, 16/06/2009 (TASS) ; Afrique du Sud : élargissement décidé en "
              "2010, premier sommet comme membre à Sanya en 2011 (jour du sommet non relu) ; Égypte, Éthiopie, Iran, "
              "Émirats arabes unis au 01/01/2024 ; Indonésie au 06/01/2025 (TASS, Business Today) ; Arabie saoudite : "
              "statut non établi, non versée")
_SCO_SRC = ("Organisation de coopération de Shanghai, fondée à Shanghai le 15/06/2001 (eng.sectsco.org) ; Inde et "
            "Pakistan : membres en 2017 (sectsco), sommet d'Astana du 09/06/2017 ; Iran : 2023 (sommet de New Delhi, "
            "jour non relu) ; Biélorussie : sommet d'Astana de juillet 2024 (jour non relu). Niveau économique : "
            "décision de l'auteur du 11/11/2026 (sans clause d'assistance, « marchepied » de la route de la soie)")
_RCEP_SRC = ("RCEP, en vigueur le 01/01/2022 pour dix signataires (Secrétariat de l'ASEAN) ; Corée : 01/02/2022 "
             "(60 jours après le dépôt du 03/12/2021) ; Malaisie, Indonésie, Philippines : jours non relus")
_CPTPP_SRC = ("CPTPP, en vigueur le 30/12/2018 pour l'Australie, le Canada, le Japon, le Mexique, la Nouvelle-Zélande "
              "et Singapour (CNUCED) ; Royaume-Uni : 15/12/2024 (OMC, base des ALR ; CNUCED) ; Viêt Nam, Pérou, "
              "Malaisie, Chili, Brunei : jours non relus")
_EAEU_SRC = ("Traité sur l'Union économique eurasiatique, en vigueur le 01/01/2015 (art. 113, Recueil des traités de "
             "l'ONU, vol. 3049) ; Arménie : 02/01/2015 ; Kirghizistan : août 2015 (06/08 ou 12/08 selon les sources, "
             "12/08 retenu, non tranché)")
_NAFTA_SRC = ("ALENA en vigueur le 01/01/1994, remplacé par l'ACEUM (USMCA) le 01/07/2020, sans interruption ; dates de "
              "notoriété, non relues")

SEED_BLOCS: List[Tuple[str, str, str, int, str]] = [
    ('EU', 'Union européenne', 'politique', 1, _EU_SITE),
    # Bloc des flux institutionnels de l'ONU (décision de l'auteur du 29/10/2026) ; ses 193 États membres ne sont pas
    # versés : la liste est ABSENTE, pas vide (`members_known`)
    ('UN', 'Organisation des Nations unies', 'institution', 1, _UN_SITE),
    # Blocs économiques (addendum 103), après le politique et avant le militaire
    ('EU-TR', 'Union douanière Union européenne-Turquie', 'économique', 2, _EUTR_SRC),
    ('BRICS', 'BRICS', 'économique', 2, _BRICS_SRC),
    ('SCO', 'Organisation de coopération de Shanghai', 'économique', 2, _SCO_SRC),
    ('RCEP', 'Partenariat économique régional global (RCEP)', 'économique', 2, _RCEP_SRC),
    ('CPTPP', 'Accord de partenariat transpacifique global et progressiste (CPTPP)', 'économique', 2, _CPTPP_SRC),
    ('EAEU', 'Union économique eurasiatique', 'économique', 2, _EAEU_SRC),
    ('USMCA', 'ALENA puis ACEUM (Amérique du Nord)', 'économique', 2, _NAFTA_SRC),
    # Alliances (addendum 89) : après le politique et l'économique
    ('NATO', 'Organisation du traité de l\'Atlantique Nord', 'militaire', 3, _NATO_SITE),
    ('CSTO', 'Organisation du traité de sécurité collective', 'militaire', 3, _CSTO_SRC),
    ('RU-KP', 'Traité de partenariat stratégique Russie-Corée du Nord', 'militaire', 3, _RUKP_SRC),
    ('US-JP', 'Traité de sécurité États-Unis-Japon', 'militaire', 3, _USJP_SRC),
    ('US-PH', 'Traité de défense mutuelle États-Unis-Philippines', 'militaire', 3, _USPH_SRC),
    ('US-KR', 'Traité de défense mutuelle États-Unis-Corée du Sud', 'militaire', 3, _USKR_SRC),
    ('ANZUS', 'Traité ANZUS (Australie, Nouvelle-Zélande, États-Unis)', 'militaire', 3, _ANZUS_SRC),
    ('AES', 'Alliance des États du Sahel', 'militaire', 3, _AES_SRC),
    ('GCC', 'Conseil de coopération du Golfe (défense commune)', 'militaire', 3, _GCC_SRC),
    ('NORDEFCO', 'Coopération nordique de défense', 'militaire', 3, _NORDEFCO_SRC),
    ('RSII', 'Coalition Russie-Syrie-Iran-Irak (renseignement)', 'militaire', 3, _RSII_SRC),
]
# (bloc, pays, entrée, sortie, source) : Communautés européennes (1958) puis Union (1993), continûment
SEED_MEMBERS: List[Tuple[str, str, date, Optional[date], str]] = (
    [('EU', cc, date(1958, 1, 1), None, _EU_SITE) for cc in ('BE', 'DE', 'FR', 'IT', 'LU', 'NL')]
    + [('EU', cc, date(1973, 1, 1), None, _EU_SITE) for cc in ('DK', 'IE')]
    + [('EU', 'GB', date(1973, 1, 1), date(2020, 1, 31), _UK_EXIT)]
    + [('EU', 'GR', date(1981, 1, 1), None, _EU_SITE)]
    + [('EU', cc, date(1986, 1, 1), None, _EU_SITE) for cc in ('ES', 'PT')]
    + [('EU', cc, date(1995, 1, 1), None, _EU_SITE) for cc in ('AT', 'FI', 'SE')]
    + [('EU', cc, date(2004, 5, 1), None, _EU_SITE) for cc in ('CY', 'CZ', 'EE', 'HU', 'LV', 'LT', 'MT', 'PL', 'SK',
                                                               'SI')]
    + [('EU', cc, date(2007, 1, 1), None, _EU_SITE) for cc in ('BG', 'RO')]
    + [('EU', 'HR', date(2013, 7, 1), None, _EU_SITE)]
    # OTAN : fondateurs, puis dix élargissements (nato.int)
    + [('NATO', cc, date(1949, 8, 24), None, _NATO_SITE) for cc in ('BE', 'CA', 'DK', 'FR', 'IS', 'IT', 'LU', 'NL',
                                                                    'NO', 'PT', 'GB', 'US')]
    + [('NATO', cc, date(1952, 2, 18), None, _NATO_SITE) for cc in ('GR', 'TR')]
    + [('NATO', 'DE', date(1955, 5, 6), None, _NATO_SITE)]
    + [('NATO', 'ES', date(1982, 5, 30), None, _NATO_SITE)]
    + [('NATO', cc, date(1999, 3, 12), None, _NATO_SITE) for cc in ('CZ', 'HU', 'PL')]
    + [('NATO', cc, date(2004, 3, 29), None, _NATO_SITE) for cc in ('BG', 'EE', 'LV', 'LT', 'RO', 'SK', 'SI')]
    + [('NATO', cc, date(2009, 4, 1), None, _NATO_SITE) for cc in ('AL', 'HR')]
    + [('NATO', 'ME', date(2017, 6, 5), None, _NATO_SITE)]
    + [('NATO', 'MK', date(2020, 3, 27), None, _NATO_SITE)]
    + [('NATO', 'FI', date(2023, 4, 4), None, _NATO_SITE)]
    + [('NATO', 'SE', date(2024, 3, 7), None, _NATO_SITE)]
    + [('CSTO', cc, date(1994, 4, 20), None, _CSTO_SRC) for cc in ('RU', 'BY', 'AM', 'KZ', 'KG', 'TJ')]
    + [('RU-KP', cc, date(2024, 12, 4), None, _RUKP_SRC) for cc in ('RU', 'KP')]
    + [('US-JP', cc, date(1960, 6, 23), None, _USJP_SRC) for cc in ('US', 'JP')]
    + [('US-PH', cc, date(1952, 8, 27), None, _USPH_SRC) for cc in ('US', 'PH')]
    + [('US-KR', cc, date(1954, 11, 17), None, _USKR_SRC) for cc in ('US', 'KR')]
    + [('ANZUS', cc, date(1952, 4, 29), None, _ANZUS_SRC) for cc in ('AU', 'NZ', 'US')]
    + [('AES', cc, date(2023, 9, 16), None, _AES_SRC) for cc in ('ML', 'BF', 'NE')]
    + [('GCC', cc, date(2000, 12, 31), None, _GCC_SRC) for cc in ('SA', 'AE', 'BH', 'KW', 'OM', 'QA')]
    + [('NORDEFCO', cc, date(2009, 11, 4), None, _NORDEFCO_SRC) for cc in ('DK', 'FI', 'IS', 'NO', 'SE')]
    + [('RSII', cc, date(2015, 9, 27), None, _RSII_SRC) for cc in ('RU', 'IR', 'IQ')]
    + [('RSII', 'SY', date(2015, 9, 27), date(2024, 12, 8), f'{_RSII_SRC} ; {_ASSAD_FALL}')]
    # Blocs économiques (addendum 103)
    + [('EU-TR', 'TR', date(1995, 12, 31), None, _EUTR_SRC)]
    + [('EU-TR', cc, date(1995, 12, 31), None, _EUTR_SRC) for cc in ('BE', 'DE', 'FR', 'IT', 'LU', 'NL', 'DK', 'IE',
                                                                     'GR', 'ES', 'PT', 'AT', 'FI', 'SE')]
    + [('EU-TR', 'GB', date(1995, 12, 31), date(2020, 12, 31), f'{_EUTR_SRC} ; {_EUTR_UK_EXIT}')]
    + [('EU-TR', cc, date(2004, 5, 1), None, _EUTR_SRC) for cc in ('CY', 'CZ', 'EE', 'HU', 'LV', 'LT', 'MT', 'PL',
                                                                   'SK', 'SI')]
    + [('EU-TR', cc, date(2007, 1, 1), None, _EUTR_SRC) for cc in ('BG', 'RO')]
    + [('EU-TR', 'HR', date(2013, 7, 1), None, _EUTR_SRC)]
    + [('BRICS', cc, date(2009, 6, 16), None, _BRICS_SRC) for cc in ('BR', 'RU', 'IN', 'CN')]
    + [('BRICS', 'ZA', date(2011, 4, 14), None, _BRICS_SRC)]
    + [('BRICS', cc, date(2024, 1, 1), None, _BRICS_SRC) for cc in ('EG', 'ET', 'IR', 'AE')]
    + [('BRICS', 'ID', date(2025, 1, 6), None, _BRICS_SRC)]
    + [('SCO', cc, date(2001, 6, 15), None, _SCO_SRC) for cc in ('CN', 'RU', 'KZ', 'KG', 'TJ', 'UZ')]
    + [('SCO', cc, date(2017, 6, 9), None, _SCO_SRC) for cc in ('IN', 'PK')]
    + [('SCO', 'IR', date(2023, 7, 4), None, _SCO_SRC), ('SCO', 'BY', date(2024, 7, 4), None, _SCO_SRC)]
    + [('RCEP', cc, date(2022, 1, 1), None, _RCEP_SRC) for cc in ('AU', 'BN', 'KH', 'CN', 'JP', 'LA', 'NZ', 'SG',
                                                                  'TH', 'VN')]
    + [('RCEP', 'KR', date(2022, 2, 1), None, _RCEP_SRC), ('RCEP', 'MY', date(2022, 3, 18), None, _RCEP_SRC),
       ('RCEP', 'ID', date(2023, 1, 2), None, _RCEP_SRC), ('RCEP', 'PH', date(2023, 6, 2), None, _RCEP_SRC)]
    + [('CPTPP', cc, date(2018, 12, 30), None, _CPTPP_SRC) for cc in ('AU', 'CA', 'JP', 'MX', 'NZ', 'SG')]
    + [('CPTPP', 'VN', date(2019, 1, 14), None, _CPTPP_SRC), ('CPTPP', 'PE', date(2021, 9, 19), None, _CPTPP_SRC),
       ('CPTPP', 'MY', date(2022, 11, 29), None, _CPTPP_SRC), ('CPTPP', 'CL', date(2023, 2, 21), None, _CPTPP_SRC),
       ('CPTPP', 'BN', date(2023, 7, 12), None, _CPTPP_SRC), ('CPTPP', 'GB', date(2024, 12, 15), None, _CPTPP_SRC)]
    + [('EAEU', cc, date(2015, 1, 1), None, _EAEU_SRC) for cc in ('RU', 'BY', 'KZ')]
    + [('EAEU', 'AM', date(2015, 1, 2), None, _EAEU_SRC), ('EAEU', 'KG', date(2015, 8, 12), None, _EAEU_SRC)]
    + [('USMCA', cc, date(1994, 1, 1), None, _NAFTA_SRC) for cc in ('US', 'CA', 'MX')]
)

# Niveaux de bloc lus par l'étude multi-blocs (addendum 103) : l'Union européenne compte au niveau économique (marché
# unique, union douanière) ; l'ONU n'est pas un bloc d'alignement.
ECONOMIC_LEVEL = ('EU',) + tuple(code for code, _l, kind, _r, _s in SEED_BLOCS if kind == 'économique')
MILITARY_LEVEL = tuple(code for code, _l, kind, _r, _s in SEED_BLOCS if kind == 'militaire')

# Nature et condition de chaque lien (addendum 89). `invoked` : invocations établies (date, par qui) ; `status` : ce que
# le tableau doit dire en plus ; `shown` : False pour un lien gardé en référence mais retiré de l'affichage (RSII,
# éteinte, décision de l'auteur du 06/11/2026). Un champ non relu le dit.
DEFENCE, JOINT_FORCE, COOPERATION = 'defense_mutuelle', 'force_commune', 'cooperation'
ENGAGEMENTS: List[Dict[str, object]] = [
    {'bloc': 'NATO', 'nature': DEFENCE, 'clause': 'art. 5',
     'condition': "attaque armée contre un ou plusieurs membres en Europe ou en Amérique du Nord ; art. 6 : "
                  "territoires, forces, navires et aéronefs de la zone (l'engagement ne couvre pas la guerre "
                  "qu'un allié mène au dehors) ; chaque allié prend « les mesures qu'il juge nécessaires, y "
                  "compris l'emploi de la force »",
     'invoked': ['septembre-octobre 2001, après les attentats du 11 septembre'], 'status': None, 'source': _NATO_SITE},
    {'bloc': 'EU', 'nature': DEFENCE, 'clause': 'art. 42.7 TUE', 'since': date(2009, 12, 1),
     'condition': "agression armée sur le territoire d'un État membre : aide et assistance « par tous les moyens "
                  "en leur pouvoir », sans préjudice de la politique de sécurité de certains États "
                  "(neutralité) ; l'OTAN reste le fondement de la défense collective de ses membres",
     'invoked': ['17/11/2015, par la France'], 'status': None,
     'source': "traité sur l'Union européenne, art. 42.7 (traité de Lisbonne, en vigueur le 01/12/2009)"},
    {'bloc': 'CSTO', 'nature': DEFENCE, 'clause': 'art. 4', 'condition': "agression contre un État membre",
     'invoked': ["2022, par l'Arménie, restée sans effet"],
     'status': "Arménie : participation gelée depuis février 2024, sans notification de retrait reconnue par l'OTSC",
     'source': _CSTO_SRC},
    {'bloc': 'RU-KP', 'nature': DEFENCE, 'clause': 'art. 4',
     'condition': "attaque armée contre l'une des parties, qui la met en état de guerre : assistance militaire "
                  "et autre, au titre de l'art. 51 de la Charte des Nations unies", 'invoked': [], 'status': None,
     'source': _RUKP_SRC},
    {'bloc': 'US-JP', 'nature': DEFENCE, 'clause': 'art. V',
     'condition': "attaque armée contre l'une des parties dans les territoires administrés par le Japon",
     'invoked': [], 'status': None, 'source': _USJP_SRC},
    {'bloc': 'US-PH', 'nature': DEFENCE, 'clause': 'art. IV',
     'condition': "attaque armée dans la zone Pacifique contre l'une des parties", 'invoked': [], 'status': None,
     'source': _USPH_SRC},
    {'bloc': 'US-KR', 'nature': DEFENCE, 'clause': 'art. III',
     'condition': "attaque armée dans la zone Pacifique contre les territoires de l'une des parties", 'invoked': [],
     'status': None, 'source': _USKR_SRC},
    {'bloc': 'ANZUS', 'nature': DEFENCE, 'clause': 'art. IV',
     'condition': "attaque armée dans la zone Pacifique contre l'une des parties", 'invoked': [],
     'status': "obligations des États-Unis envers la Nouvelle-Zélande suspendues depuis 1986 (non relu)",
     'source': _ANZUS_SRC},
    {'bloc': 'AES', 'nature': DEFENCE, 'clause': 'art. 6',
     'condition': "agression ou attaque armée contre une ou plusieurs parties, y compris contre leurs forces de "
                  "défense et de sécurité, et rébellion (y compris par des groupes armés opérant depuis le "
                  "territoire d'une partie) ; décisions à l'unanimité ; texte : extrait traduit de l'ONU, "
                  "original français non relu",
     'invoked': [], 'status': "confédération en 2024 (non relu)", 'source': _AES_SRC},
    {'bloc': 'GCC', 'nature': DEFENCE, 'clause': 'accord de défense commune (2000)',
     'condition': "« une attaque contre un membre est une attaque contre tous » (formule rapportée ; texte non "
                  "retrouvé)",
     'invoked': [], 'status': None, 'source': _GCC_SRC},
    {'bloc': 'GCC', 'nature': JOINT_FORCE, 'clause': 'Bouclier de la Péninsule', 'since': None,
     'condition': "force commune de réaction rapide (base d'Hafr al-Batin, Arabie saoudite)", 'invoked': [],
     'status': "date de création disputée : 1982, 1984 ou 1986 selon les sources",
     'source': "CRS RS20831 ; Asharq Al-Awsat ; The National"},
    {'bloc': 'NORDEFCO', 'nature': COOPERATION, 'clause': None,
     'condition': "coopération de défense, sans clause d'assistance", 'invoked': [], 'status': None,
     'source': _NORDEFCO_SRC},
    {'bloc': 'RSII', 'nature': COOPERATION, 'clause': None,
     'condition': "coopération de renseignement contre l'État islamique (centre de Bagdad), sans clause d'assistance",
     'invoked': [], 'status': "éteinte : classée « ancienne coopération », date de fin non établie",
     'source': _RSII_SRC, 'shown': False},                  # retirée de l'affichage par l'auteur le 06/11/2026
]


def engagements_of(rows: Iterable[tuple], country: str, on: Optional[date] = None) -> List[Dict[str, object]]:
    """Engagements d'un pays à une date : ceux des blocs dont il est membre ce jour-là (rows : appartenances), avec la
    nature, la clause et la condition. Une alliance n'est pas une belligérance."""
    on = on or date.today()
    mine = set(blocs_of(rows, country, on))
    return [dict(e) for e in ENGAGEMENTS if e['bloc'] in mine
            and (e.get('since') is None or e['since'] <= on)]


DDL = [
    """CREATE TABLE IF NOT EXISTS blocs (
           code   VARCHAR(16) PRIMARY KEY,
           label  TEXT NOT NULL,
           kind   VARCHAR(16) NOT NULL,
           rank   INTEGER,
           source TEXT NOT NULL
       )""",
    # Flux institutionnels transnationaux ou supranationaux (décision de l'auteur du 29/10/2026) : une institution n'a pas
    # de pays d'édition ; son flux porte le bloc de l'institution (Commission, CERT-EU : EU ; ONU, OCHA : UN)
    """CREATE TABLE IF NOT EXISTS feed_blocs (
           feed_url   TEXT PRIMARY KEY,
           bloc       VARCHAR(16) NOT NULL REFERENCES blocs(code),
           updated_at TIMESTAMP DEFAULT NOW()
       )""",
    """CREATE TABLE IF NOT EXISTS bloc_members (
           bloc    VARCHAR(16) NOT NULL REFERENCES blocs(code),
           country VARCHAR(2) NOT NULL,
           since   DATE NOT NULL,
           until   DATE,
           source  TEXT NOT NULL,
           PRIMARY KEY (bloc, country, since)
       )""",
]


def feed_key(url: Optional[str]) -> str:
    """Clé d'un flux : son adresse sans espaces ni barre finale (la même que l'émetteur)."""
    return (url or '').strip().rstrip('/')


def members_known(rows: Iterable[tuple], bloc: str) -> bool:
    """La liste des membres du bloc est-elle renseignée ? Sinon, un ensemble vide de `members_on` ne dit rien."""
    return any(r[0] == bloc for r in rows)


def members_on(rows: Iterable[tuple], bloc: str, on: Optional[date] = None) -> Set[str]:
    """Pays membres d'un bloc à une date (aujourd'hui par défaut). rows : (bloc, pays, entrée, sortie[, source])."""
    on = on or date.today()
    return {r[1] for r in rows if r[0] == bloc and r[2] <= on and (r[3] is None or on <= r[3])}


def blocs_of(rows: Iterable[tuple], country: str, on: Optional[date] = None) -> List[str]:
    on = on or date.today()
    cc = (country or '').upper()
    return sorted({r[0] for r in rows if r[1] == cc and r[2] <= on and (r[3] is None or on <= r[3])})


def ensure(conn) -> None:
    """Crée les tables et y verse la référence initiale ; ne réécrit jamais une ligne existante (configuration)."""
    cur = conn.cursor()
    for sql in DDL:
        cur.execute(sql)
    for code, label, kind, rank, source in SEED_BLOCS:
        cur.execute("INSERT INTO blocs (code, label, kind, rank, source) VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (code) DO NOTHING", (code, label, kind, rank, source))
    for bloc, cc, since, until, source in SEED_MEMBERS:
        cur.execute("INSERT INTO bloc_members (bloc, country, since, until, source) VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (bloc, country, since) DO NOTHING", (bloc, cc, since, until, source))
    conn.commit()


def load(conn) -> Dict[str, object]:
    """{'codes': {code: (libellé, nature, rang)}, 'members': [(bloc, pays, entrée, sortie)], 'feed_blocs': {flux: bloc},
    'origin': 'base' | 'référence'}. Base illisible : la référence initiale, signalée comme telle (le journal le dit)."""
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, label, kind, rank FROM blocs")
        codes = {r[0]: (r[1], r[2], r[3]) for r in cur.fetchall()}
        cur.execute("SELECT bloc, country, since, until FROM bloc_members")
        members = [(r[0], r[1], _as_date(r[2]), _as_date(r[3])) for r in cur.fetchall()]
    except Exception as e:
        logger.warning('[BLOCS] tables illisibles (%s) : référence initiale utilisée', e)
        try:
            conn.rollback()
        except Exception:
            pass
        return seed()
    try:
        cur.execute("SELECT feed_url, bloc FROM feed_blocs")
        feed_blocs = {feed_key(r[0]): r[1] for r in cur.fetchall()}
    except Exception as e:                                   # table pas encore créée : aucun flux institutionnel
        logger.warning('[BLOCS] flux institutionnels illisibles (%s) : aucun bloc de flux', e)
        try:
            conn.rollback()
        except Exception:
            pass
        feed_blocs = {}
    return {'codes': codes, 'members': members, 'feed_blocs': feed_blocs, 'origin': 'base'}


def seed() -> Dict[str, object]:
    return {'codes': {c: (lab, kind, rank) for c, lab, kind, rank, _s in SEED_BLOCS},
            'members': [(b, cc, s, u) for b, cc, s, u, _src in SEED_MEMBERS], 'feed_blocs': {}, 'origin': 'référence'}


def set_feed_bloc(conn, url: str, bloc: Optional[str]) -> None:
    """Associe un flux institutionnel au bloc de son institution, ou retire l'association (bloc vide). Sans commit."""
    cur = conn.cursor()
    if bloc:
        cur.execute("INSERT INTO feed_blocs (feed_url, bloc, updated_at) VALUES (%s, %s, NOW()) "
                    "ON CONFLICT (feed_url) DO UPDATE SET bloc = EXCLUDED.bloc, updated_at = NOW()",
                    (feed_key(url), bloc.strip().upper()))
    else:
        cur.execute("DELETE FROM feed_blocs WHERE feed_url = %s", (feed_key(url),))


def is_bloc(code: Optional[str], codes: Optional[Iterable[str]] = None) -> bool:
    known = set(codes) if codes is not None else {c for c, *_ in SEED_BLOCS}
    return str(code or '').strip().upper() in known


def _as_date(v) -> Optional[date]:
    if v is None or isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])
