# Flask/modules/politico_meter/service.py
"""
Politico-meter — Service principal
===================================
Analyse de popularité politique à partir des articles RSS et posts sociaux
déjà classifiés par XLM-RoBERTa (4 classes sentiment).

Tables PostgreSQL : pm_countries, pm_personalities, pm_personality_mentions, pm_daily_aggregates
"""

import json
import logging
import math
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

try:
    from langdetect import detect as _langdetect
    _LANGDETECT_OK = True
except ImportError:
    _LANGDETECT_OK = False

logger = logging.getLogger(__name__)

# Regex : detecter si un keyword contient des caracteres non-latins (CJK, cyrillique, arabe...)
# Pour ces keywords, \b word boundary ne fonctionne pas — on fait un match direct
_NON_LATIN_RE = re.compile(r'[^\x00-\x7F]')


def _compile_keyword(kw: str):
    """Compile un keyword en regex. Sans \\b pour les keywords non-latins."""
    if _NON_LATIN_RE.search(kw):
        return re.compile(re.escape(kw), re.IGNORECASE)
    return re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)

# ──────────────────────────────────────────────────────────────────────────────
# Seed France — personnalités politiques majeures (2026)
# ──────────────────────────────────────────────────────────────────────────────

_FRANCE_SEED = [
    {'name': 'Emmanuel Macron',      'role': 'Président de la République',    'affiliation': 'RE',         'born': '1977-12-21', 'keywords': ['Emmanuel Macron', 'Macron']},
    {'name': 'Marine Le Pen',        'role': 'Députée, ex-candidate présidentielle', 'affiliation': 'RN',  'born': '1968-08-05', 'keywords': ['Marine Le Pen', 'Le Pen']},
    {'name': 'Jean-Luc Mélenchon',   'role': 'Fondateur LFI',                'affiliation': 'LFI',        'born': '1951-08-19', 'keywords': ['Jean-Luc Mélenchon', 'Mélenchon', 'Melenchon']},
    {'name': 'Jordan Bardella',      'role': 'Président du RN',              'affiliation': 'RN',         'born': '1995-09-13', 'keywords': ['Jordan Bardella', 'Bardella']},
    {'name': 'Gabriel Attal',        'role': 'Ex-Premier ministre',          'affiliation': 'RE',         'born': '1989-03-16', 'keywords': ['Gabriel Attal', 'Attal']},
    {'name': 'François Bayrou',      'role': 'Premier ministre',             'affiliation': 'MoDem',      'born': '1951-05-25', 'keywords': ['François Bayrou', 'Bayrou']},
    {'name': 'Édouard Philippe',     'role': 'Maire du Havre, ex-PM',        'affiliation': 'Horizons',   'born': '1970-11-28', 'keywords': ['Édouard Philippe', 'Edouard Philippe']},
    {'name': 'Bruno Le Maire',       'role': 'Ex-ministre Économie',         'affiliation': 'RE',         'born': '1969-04-15', 'keywords': ['Bruno Le Maire']},
    {'name': 'Gérald Darmanin',      'role': 'Ex-ministre Intérieur',        'affiliation': 'RE',         'born': '1982-10-11', 'keywords': ['Gérald Darmanin', 'Gerald Darmanin', 'Darmanin']},
    {'name': 'Éric Ciotti',          'role': 'Député',                       'affiliation': 'LR',         'born': '1965-09-28', 'keywords': ['Éric Ciotti', 'Eric Ciotti', 'Ciotti']},
    {'name': 'Fabien Roussel',       'role': 'Secrétaire national PCF',      'affiliation': 'PCF',        'born': '1969-04-16', 'keywords': ['Fabien Roussel']},
    {'name': 'Sandrine Rousseau',    'role': 'Députée',                      'affiliation': 'EELV',       'born': '1972-09-13', 'keywords': ['Sandrine Rousseau']},
    {'name': 'Marion Maréchal',      'role': 'VP Reconquête',                'affiliation': 'Reconquête', 'born': '1989-12-10', 'keywords': ['Marion Maréchal', 'Marion Marechal']},
    {'name': 'Éric Zemmour',         'role': 'Fondateur Reconquête',         'affiliation': 'Reconquête', 'born': '1958-08-31', 'keywords': ['Éric Zemmour', 'Eric Zemmour', 'Zemmour']},
    {'name': 'Raphaël Glucksmann',   'role': 'Député européen',              'affiliation': 'PP',         'born': '1979-10-15', 'keywords': ['Raphaël Glucksmann', 'Raphael Glucksmann', 'Glucksmann']},
    {'name': 'François Ruffin',      'role': 'Député',                       'affiliation': 'Picardie Debout', 'born': '1975-10-18', 'keywords': ['François Ruffin', 'Francois Ruffin', 'Ruffin']},
    {'name': 'Yaël Braun-Pivet',     'role': 'Présidente Assemblée nationale', 'affiliation': 'RE',       'born': '1970-10-07', 'keywords': ['Yaël Braun-Pivet', 'Yael Braun-Pivet', 'Braun-Pivet']},
    {'name': 'Laurent Wauquiez',     'role': 'Président Auvergne-Rhône-Alpes', 'affiliation': 'LR',       'born': '1975-04-12', 'keywords': ['Laurent Wauquiez', 'Wauquiez']},
    {'name': 'Bruno Retailleau',     'role': 'Ministre Intérieur',           'affiliation': 'LR',         'born': '1960-11-20', 'keywords': ['Bruno Retailleau', 'Retailleau']},
    {'name': 'Élisabeth Borne',      'role': 'Ex-Première ministre',         'affiliation': 'RE',         'born': '1961-04-18', 'keywords': ['Élisabeth Borne', 'Elisabeth Borne']},
    {'name': 'Nicolas Dupont-Aignan', 'role': 'Président DLF',              'affiliation': 'DLF',        'born': '1961-03-07', 'keywords': ['Nicolas Dupont-Aignan', 'Dupont-Aignan']},
    {'name': 'Florian Philippot',    'role': 'Président Les Patriotes',     'affiliation': 'LP',         'born': '1981-10-24', 'keywords': ['Florian Philippot', 'Philippot']},
    {'name': 'Philippe de Villiers', 'role': 'Fondateur MPF',              'affiliation': 'Indépendant', 'born': '1949-03-25', 'keywords': ['Philippe de Villiers', 'de Villiers', 'De Villiers']},
]

# ──────────────────────────────────────────────────────────────────────────────
# Seed USA — personnalités politiques majeures (2026)
# ──────────────────────────────────────────────────────────────────────────────

_USA_SEED = [
    # Governors
    {'name': 'Gavin Newsom',        'role': 'Governor of California',          'affiliation': 'Democrat',    'born': '1967-10-10', 'keywords': ['Gavin Newsom', 'Newsom']},
    {'name': 'Jared Polis',         'role': 'Governor of Colorado',            'affiliation': 'Democrat',    'born': '1975-05-12', 'keywords': ['Jared Polis', 'Polis']},
    {'name': 'Matt Meyer',          'role': 'Governor of Delaware',            'affiliation': 'Democrat',    'born': '1976-07-17', 'keywords': ['Matt Meyer']},
    {'name': 'Ron DeSantis',        'role': 'Governor of Florida',             'affiliation': 'Republican',  'born': '1978-09-14', 'keywords': ['Ron DeSantis', 'DeSantis']},
    {'name': 'Kim Reynolds',        'role': 'Governor of Iowa',                'affiliation': 'Republican',  'born': '1959-08-04', 'keywords': ['Kim Reynolds']},
    {'name': 'Laura Kelly',         'role': 'Governor of Kansas',              'affiliation': 'Democrat',    'born': '1950-01-24', 'keywords': ['Laura Kelly']},
    {'name': 'Wes Moore',           'role': 'Governor of Maryland',            'affiliation': 'Democrat',    'born': '1978-10-15', 'keywords': ['Wes Moore']},
    {'name': 'Tim Walz',            'role': 'Vice President of the United States', 'affiliation': 'Democrat', 'born': '1964-04-06', 'keywords': ['Tim Walz', 'Walz']},
    {'name': 'Greg Gianforte',      'role': 'Governor of Montana',             'affiliation': 'Republican',  'born': '1961-04-17', 'keywords': ['Greg Gianforte', 'Gianforte']},
    {'name': 'Josh Shapiro',        'role': 'Governor of Pennsylvania',        'affiliation': 'Democrat',    'born': '1973-06-20', 'keywords': ['Josh Shapiro', 'Shapiro']},
    {'name': 'Dan McKee',           'role': 'Governor of Rhode Island',        'affiliation': 'Democrat',    'born': '1951-02-18', 'keywords': ['Dan McKee', 'McKee']},
    {'name': 'Henry McMaster',      'role': 'Governor of South Carolina',      'affiliation': 'Republican',  'born': '1947-05-27', 'keywords': ['Henry McMaster', 'McMaster']},
    {'name': 'Greg Abbott',         'role': 'Governor of Texas',               'affiliation': 'Republican',  'born': '1957-11-13', 'keywords': ['Greg Abbott', 'Abbott']},
    {'name': 'Bob Ferguson',        'role': 'Governor of Washington',          'affiliation': 'Democrat',    'born': '1965-05-15', 'keywords': ['Bob Ferguson']},
    {'name': 'Muriel Bowser',       'role': 'Mayor of Washington D.C.',        'affiliation': 'Democrat',    'born': '1972-08-02', 'keywords': ['Muriel Bowser', 'Bowser']},
    # Trump administration & allies
    {'name': 'Donald Trump',        'role': 'President of the United States',  'affiliation': 'Republican',  'born': '1946-06-14', 'keywords': ['Donald Trump', 'Trump']},
    {'name': 'Donald Trump Jr.',    'role': 'Political advisor',               'affiliation': 'Republican',  'born': '1977-12-31', 'keywords': ['Donald Trump Jr', 'Trump Jr']},
    {'name': 'Marco Rubio',         'role': 'Secretary of State',              'affiliation': 'Republican',  'born': '1971-05-28', 'keywords': ['Marco Rubio', 'Rubio']},
    {'name': 'Matt Gaetz',          'role': 'U.S. Representative (Florida)',   'affiliation': 'Republican',  'born': '1982-05-07', 'keywords': ['Matt Gaetz', 'Gaetz']},
    {'name': 'Pete Hegseth',        'role': 'Secretary of Defense',            'affiliation': 'Republican',  'born': '1980-06-06', 'keywords': ['Pete Hegseth', 'Hegseth']},
    {'name': 'Lindsey Graham',      'role': 'U.S. Senator (South Carolina)',   'affiliation': 'Republican',  'born': '1955-07-09', 'keywords': ['Lindsey Graham', 'Graham']},
    {'name': 'Elon Musk',           'role': 'Head of DOGE',                    'affiliation': 'Independent', 'born': '1971-06-28', 'keywords': ['Elon Musk', 'Musk']},
    {'name': 'Vivek Ramaswamy',     'role': 'Former co-head of DOGE',          'affiliation': 'Republican',  'born': '1985-08-09', 'keywords': ['Vivek Ramaswamy', 'Ramaswamy']},
    {'name': 'Robert F. Kennedy Jr', 'role': 'Secretary of HHS',              'affiliation': 'Independent', 'born': '1954-01-17', 'keywords': ['Robert F. Kennedy', 'RFK Jr', 'Kennedy Jr']},
    {'name': 'Mike Waltz',          'role': 'National Security Advisor',       'affiliation': 'Republican',  'born': '1974-01-31', 'keywords': ['Mike Waltz', 'Waltz']},
    {'name': 'John Ratcliffe',      'role': 'CIA Director',                    'affiliation': 'Republican',  'born': '1965-10-20', 'keywords': ['John Ratcliffe', 'Ratcliffe']},
    {'name': 'Mark Wahlberg',       'role': 'Actor, public figure',            'affiliation': 'Independent', 'born': '1971-06-05', 'keywords': ['Mark Wahlberg', 'Wahlberg']},
    {'name': 'Doug Burgum',         'role': 'Secretary of the Interior',       'affiliation': 'Republican',  'born': '1956-08-01', 'keywords': ['Doug Burgum', 'Burgum']},
    {'name': 'Chris Wright',        'role': 'Secretary of Energy',             'affiliation': 'Republican',  'born': '1960-01-01', 'keywords': ['Chris Wright']},
    {'name': 'Doug Collins',        'role': 'Secretary of Veterans Affairs',   'affiliation': 'Republican',  'born': '1966-08-16', 'keywords': ['Doug Collins', 'Collins']},
    {'name': 'Stephen Miller',      'role': 'White House Deputy Chief of Staff', 'affiliation': 'Republican', 'born': '1985-08-23', 'keywords': ['Stephen Miller']},
    {'name': 'Mike Huckabee',       'role': 'Ambassador to Israel',            'affiliation': 'Republican',  'born': '1955-08-24', 'keywords': ['Mike Huckabee', 'Huckabee']},
    {'name': 'Jared Kushner',       'role': 'Former Senior Advisor',           'affiliation': 'Republican',  'born': '1981-01-10', 'keywords': ['Jared Kushner', 'Kushner']},
]

# ──────────────────────────────────────────────────────────────────────────────
# Seed Russie — dirigeants (2026)
# ──────────────────────────────────────────────────────────────────────────────

_RUSSIA_SEED = [
    {'name': 'Vladimir Putin',        'role': 'Président de la Fédération de Russie',     'affiliation': 'Russie unie',   'born': '1952-10-07', 'keywords': ['Vladimir Putin', 'Poutine', 'Putin', '\u0412\u043b\u0430\u0434\u0438\u043c\u0438\u0440 \u041f\u0443\u0442\u0438\u043d', '\u041f\u0443\u0442\u0438\u043d']},
    {'name': 'Mikhail Mishustin',     'role': 'Premier ministre',                         'affiliation': 'Russie unie',   'born': '1966-03-03', 'keywords': ['Mikhail Mishustin', 'Mishustin', 'Michoustine', '\u041c\u0438\u0448\u0443\u0441\u0442\u0438\u043d']},
    {'name': 'Sergei Lavrov',         'role': 'Ministre des Affaires étrangères',         'affiliation': 'Indépendant',   'born': '1950-03-21', 'keywords': ['Sergei Lavrov', 'Lavrov', 'Sergue\u00ef Lavrov', '\u041b\u0430\u0432\u0440\u043e\u0432']},
    {'name': 'Andrey Belousov',       'role': 'Ministre de la Défense',                   'affiliation': 'Russie unie',   'born': '1959-03-17', 'keywords': ['Andrey Belousov', 'Belousov', 'Beloussov', '\u0411\u0435\u043b\u043e\u0443\u0441\u043e\u0432']},
    {'name': 'Sergei Shoigu',         'role': 'Secrétaire du Conseil de sécurité',        'affiliation': 'Russie unie',   'born': '1955-05-21', 'keywords': ['Sergei Shoigu', 'Shoigu', 'Cho\u00efgou', '\u0428\u043e\u0439\u0433\u0443']},
    {'name': 'Dmitry Medvedev',       'role': 'VP Conseil de sécurité',                   'affiliation': 'Russie unie',   'born': '1965-09-14', 'keywords': ['Dmitry Medvedev', 'Medvedev', 'Dmitri Medvedev', '\u041c\u0435\u0434\u0432\u0435\u0434\u0435\u0432']},
    {'name': 'Nikolai Patrushev',     'role': 'Conseiller du Président',                  'affiliation': 'Russie unie',   'born': '1951-07-11', 'keywords': ['Nikolai Patrushev', 'Patrushev', 'Patrouchev', '\u041f\u0430\u0442\u0440\u0443\u0448\u0435\u0432']},
    {'name': 'Vyacheslav Volodin',    'role': 'Président de la Douma',                    'affiliation': 'Russie unie',   'born': '1964-02-04', 'keywords': ['Vyacheslav Volodin', 'Volodin', 'Volodine', '\u0412\u043e\u043b\u043e\u0434\u0438\u043d']},
    {'name': 'Valentina Matviyenko',  'role': 'Présidente du Conseil de la Fédération',   'affiliation': 'Russie unie',   'born': '1949-04-07', 'keywords': ['Valentina Matviyenko', 'Matviyenko', 'Matvienko', '\u041c\u0430\u0442\u0432\u0438\u0435\u043d\u043a\u043e']},
    {'name': 'Ramzan Kadyrov',        'role': 'Chef de la République tchétchène',         'affiliation': 'Russie unie',   'born': '1976-10-05', 'keywords': ['Ramzan Kadyrov', 'Kadyrov', '\u041a\u0430\u0434\u044b\u0440\u043e\u0432']},
    {'name': 'Alexander Bortnikov',   'role': 'Directeur du FSB',                         'affiliation': 'Indépendant',   'born': '1951-11-15', 'keywords': ['Alexander Bortnikov', 'Bortnikov', '\u0411\u043e\u0440\u0442\u043d\u0438\u043a\u043e\u0432']},
    {'name': 'Sergei Naryshkin',      'role': 'Directeur du SVR',                         'affiliation': 'Russie unie',   'born': '1954-10-27', 'keywords': ['Sergei Naryshkin', 'Naryshkin', 'Narychkine', '\u041d\u0430\u0440\u044b\u0448\u043a\u0438\u043d']},
    {'name': 'Dmitry Peskov',         'role': 'Porte-parole du Kremlin',                  'affiliation': 'Indépendant',   'born': '1967-10-17', 'keywords': ['Dmitry Peskov', 'Peskov', '\u041f\u0435\u0441\u043a\u043e\u0432']},
]

# ──────────────────────────────────────────────────────────────────────────────
# Seed Chine — dirigeants du PCC et de l'État (2026)
# ──────────────────────────────────────────────────────────────────────────────

_CHINA_SEED = [
    {'name': 'Xi Jinping',       'role': 'Président, Secrétaire général du PCC',  'affiliation': 'PCC',  'born': '1953-06-15', 'keywords': ['Xi Jinping', 'Xi', '\u4e60\u8fd1\u5e73']},
    {'name': 'Li Qiang',         'role': 'Premier ministre',                      'affiliation': 'PCC',  'born': '1959-07-23', 'keywords': ['Li Qiang', '\u674e\u5f3a']},
    {'name': 'Wang Yi',          'role': 'Ministre des Affaires étrangères',      'affiliation': 'PCC',  'born': '1953-10-19', 'keywords': ['Wang Yi', '\u738b\u6bc5']},
    {'name': 'Zhao Leji',        'role': 'Président du Comité permanent de l\'ANP', 'affiliation': 'PCC', 'born': '1957-03-01', 'keywords': ['Zhao Leji', '\u8d75\u4e50\u9645']},
    {'name': 'Wang Huning',      'role': 'Président de la CCPPC',                 'affiliation': 'PCC',  'born': '1955-10-06', 'keywords': ['Wang Huning', '\u6c6a\u6d0b']},
    {'name': 'Cai Qi',           'role': 'Premier secrétaire du Secrétariat du PCC', 'affiliation': 'PCC', 'born': '1955-12-19', 'keywords': ['Cai Qi', '\u8521\u5947']},
    {'name': 'Ding Xuexiang',    'role': 'Vice-Premier ministre exécutif',        'affiliation': 'PCC',  'born': '1962-09-01', 'keywords': ['Ding Xuexiang', '\u4e01\u859b\u7965']},
    {'name': 'Li Xi',            'role': 'Secrétaire de la CCID',                 'affiliation': 'PCC',  'born': '1956-10-01', 'keywords': ['Li Xi', '\u674e\u5e0c']},
    {'name': 'Han Zheng',        'role': 'Vice-Président de la RPC',              'affiliation': 'PCC',  'born': '1954-04-01', 'keywords': ['Han Zheng', '\u97e9\u6b63']},
    {'name': 'He Lifeng',        'role': 'Vice-Premier ministre',                 'affiliation': 'PCC',  'born': '1955-02-01', 'keywords': ['He Lifeng', '\u4f55\u7acb\u5cf0']},
    {'name': 'Zhang Guoqing',    'role': 'Vice-Premier ministre',                 'affiliation': 'PCC',  'born': '1964-08-01', 'keywords': ['Zhang Guoqing', '\u5f20\u56fd\u6e05']},
    {'name': 'Dong Jun',         'role': 'Ministre de la Défense nationale',      'affiliation': 'PCC',  'born': '1961-01-01', 'keywords': ['Dong Jun', '\u8463\u519b']},
]

# ──────────────────────────────────────────────────────────────────────────────
# Seed Europe — dirigeants UE + principaux chefs d'État/gouvernement (2026)
# ──────────────────────────────────────────────────────────────────────────────

_EUROPE_SEED = [
    # Institutions UE
    {'name': 'Ursula von der Leyen',  'role': 'Présidente de la Commission européenne',  'affiliation': 'PPE',       'born': '1958-10-08', 'keywords': ['Ursula von der Leyen', 'von der Leyen']},
    {'name': 'António Costa',         'role': 'Président du Conseil européen',           'affiliation': 'PSE',       'born': '1961-07-17', 'keywords': ['António Costa', 'Antonio Costa', 'Costa']},
    {'name': 'Roberta Metsola',       'role': 'Présidente du Parlement européen',        'affiliation': 'PPE',       'born': '1979-01-18', 'keywords': ['Roberta Metsola', 'Metsola']},
    {'name': 'Kaja Kallas',           'role': 'Haute représentante Affaires étrangères', 'affiliation': 'RE',        'born': '1977-06-18', 'keywords': ['Kaja Kallas', 'Kallas']},
    {'name': 'Mark Rutte',            'role': 'Secrétaire général de l\'OTAN',           'affiliation': 'Indépendant', 'born': '1967-02-14', 'keywords': ['Mark Rutte', 'Rutte']},
    # Chefs d'État / de gouvernement
    {'name': 'Friedrich Merz',        'role': 'Chancelier fédéral d\'Allemagne',         'affiliation': 'CDU',       'born': '1955-11-11', 'keywords': ['Friedrich Merz', 'Merz']},
    {'name': 'Keir Starmer',          'role': 'Premier ministre du Royaume-Uni',         'affiliation': 'Labour',    'born': '1962-09-02', 'keywords': ['Keir Starmer', 'Starmer']},
    {'name': 'Pedro Sánchez',         'role': 'Président du gouvernement d\'Espagne',    'affiliation': 'PSOE',      'born': '1972-02-29', 'keywords': ['Pedro Sánchez', 'Pedro Sanchez', 'Sánchez']},
    {'name': 'Giorgia Meloni',        'role': 'Présidente du Conseil d\'Italie',         'affiliation': 'FdI',       'born': '1977-01-15', 'keywords': ['Giorgia Meloni', 'Meloni']},
    {'name': 'Viktor Orbán',          'role': 'Premier ministre de Hongrie',             'affiliation': 'Fidesz',    'born': '1963-05-31', 'keywords': ['Viktor Orbán', 'Viktor Orban', 'Orbán', 'Orban']},
    {'name': 'Donald Tusk',           'role': 'Premier ministre de Pologne',             'affiliation': 'PO',        'born': '1957-04-22', 'keywords': ['Donald Tusk', 'Tusk']},
    {'name': 'Volodymyr Zelensky',    'role': 'Président de l\'Ukraine',                 'affiliation': 'Serviteur du peuple', 'born': '1978-01-25', 'keywords': ['Volodymyr Zelensky', 'Zelensky', 'Zelenskyy', 'Zelenski', '\u0417\u0435\u043b\u0435\u043d\u0441\u044c\u043a\u0438\u0439', '\u0417\u0435\u043b\u0435\u043d\u0441\u043a\u0438\u0439']},
    {'name': 'Recep Tayyip Erdogan',  'role': 'Président de la Turquie',                'affiliation': 'AKP',       'born': '1954-02-26', 'keywords': ['Recep Tayyip Erdogan', 'Erdogan', 'Erdoğan', '\u042d\u0440\u0434\u043e\u0433\u0430\u043d']},
    {'name': 'Alexander De Croo',     'role': 'Premier ministre de Belgique',            'affiliation': 'Open VLD',  'born': '1975-11-03', 'keywords': ['Alexander De Croo', 'De Croo']},
    {'name': 'Dick Schoof',           'role': 'Premier ministre des Pays-Bas',           'affiliation': 'Indépendant', 'born': '1957-10-03', 'keywords': ['Dick Schoof', 'Schoof']},
    {'name': 'Kyriakos Mitsotakis',   'role': 'Premier ministre de Grèce',              'affiliation': 'ND',        'born': '1968-03-04', 'keywords': ['Kyriakos Mitsotakis', 'Mitsotakis']},
]

# Langues par pays (pour scope NAT/INT des posts sociaux via langdetect)
_COUNTRY_LANGS = {
    'FR': ['fr'],
    'US': ['en'],
    'RU': ['ru'],
    'CN': ['zh-cn', 'zh-tw'],
    # EU : chaque personnalité a country_code='EU', on mappe par langue native
    'EU': ['de', 'es', 'it', 'nl', 'pl', 'uk', 'tr', 'el', 'pt', 'hu', 'et', 'en'],
    # Pays individuels (pour extension future)
    'GB': ['en'], 'DE': ['de'], 'ES': ['es'], 'IT': ['it'],
    'PT': ['pt'], 'BR': ['pt'],
}

# Mapping inverse : langue → pays possibles (pour scope NAT)
# Un post en français mentionnant un politique FR = scope NAT
# Un post en anglais mentionnant un politique US = scope NAT
# Un post en anglais mentionnant un politique FR = scope INT (presse étrangère)
_LANG_TO_COUNTRIES = {}
for _cc, _langs in _COUNTRY_LANGS.items():
    for _l in _langs:
        _LANG_TO_COUNTRIES.setdefault(_l, set()).add(_cc)


class PoliticoMeterService:
    """Service principal du module Politico-meter."""

    def __init__(self, db_manager):
        self.db_manager = db_manager
        self._init_database()
        self._seed_france()
        self._seed_usa()
        self._seed_russia()
        self._seed_china()
        self._seed_europe()
        self._seed_missing_personalities()
        self._dedup_personalities()

    # ──────────────────────────────────────────────────────────────────────
    # DDL — Création des tables (idempotent)
    # ──────────────────────────────────────────────────────────────────────

    def _init_database(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS pm_countries (
                    code       VARCHAR(4) PRIMARY KEY,
                    label      VARCHAR(64) NOT NULL,
                    flag       VARCHAR(8) NOT NULL DEFAULT '',
                    lang       VARCHAR(8),
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """)
            conn.commit()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS pm_personalities (
                    id            SERIAL PRIMARY KEY,
                    country_code  VARCHAR(4) NOT NULL,
                    name          VARCHAR(128) NOT NULL,
                    role          VARCHAR(256),
                    affiliation   VARCHAR(64),
                    keywords      TEXT,
                    wiki_url      VARCHAR(512),
                    wiki_summary  TEXT,
                    wiki_photo_url VARCHAR(512),
                    born          VARCHAR(128),
                    enabled       BOOLEAN DEFAULT TRUE,
                    created_at    TIMESTAMP DEFAULT NOW()
                )
            """)
            conn.commit()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS pm_personality_mentions (
                    id             SERIAL PRIMARY KEY,
                    personality_id INTEGER NOT NULL,
                    source_type    VARCHAR(8) NOT NULL,
                    source_id      TEXT NOT NULL,
                    scope          VARCHAR(4),
                    match_score    REAL DEFAULT 1.0,
                    created_at     TIMESTAMP DEFAULT NOW()
                )
            """)
            conn.commit()

            # Index unique pour éviter doublons
            for idx_sql in [
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_mentions_uniq ON pm_personality_mentions (personality_id, source_type, source_id)",
                "CREATE INDEX IF NOT EXISTS idx_pm_mentions_pid ON pm_personality_mentions (personality_id, source_type)",
                "CREATE INDEX IF NOT EXISTS idx_pm_mentions_src ON pm_personality_mentions (source_id, source_type)",
                "CREATE INDEX IF NOT EXISTS idx_pm_mentions_date ON pm_personality_mentions (created_at)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_pers_name_uniq ON pm_personalities (country_code, name)",
                "CREATE INDEX IF NOT EXISTS idx_pm_mentions_srcid_int ON pm_personality_mentions ((CAST(source_id AS INTEGER)))",
            ]:
                try:
                    cur.execute(idx_sql)
                    conn.commit()
                except Exception:
                    conn.rollback()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS pm_daily_aggregates (
                    id               SERIAL PRIMARY KEY,
                    personality_id   INTEGER NOT NULL,
                    day              DATE NOT NULL,
                    rss_count_nat    INTEGER DEFAULT 0,
                    rss_count_int    INTEGER DEFAULT 0,
                    social_count_nat INTEGER DEFAULT 0,
                    social_count_int INTEGER DEFAULT 0,
                    rss_sent_nat     TEXT,
                    rss_sent_int     TEXT,
                    social_sent_nat  TEXT,
                    social_sent_int  TEXT,
                    composite_score  INTEGER DEFAULT 0
                )
            """)
            conn.commit()

            try:
                cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_pm_agg_uniq ON pm_daily_aggregates (personality_id, day)")
                conn.commit()
            except Exception:
                conn.rollback()

            # Blocs transnationaux et appartenances datées (Flask/lib/blocs.py, décision de l'auteur du 29/10/2026)
            try:
                from Flask.lib import blocs
                blocs.ensure(conn)
            except Exception as e:
                conn.rollback()
                logger.warning("[POLITICO] Tables des blocs non créées : %s", e)

            # Migration : ajouter colonne country à rss_feeds si absente
            try:
                cur.execute("ALTER TABLE rss_feeds ADD COLUMN country VARCHAR(4)")
                conn.commit()
                logger.info("[POLITICO] Colonne country ajoutée à rss_feeds")
            except Exception:
                conn.rollback()  # Colonne existe déjà

            # Migration : ajouter score_nat / score_int (remplacement du composite unique)
            for col in ('score_nat', 'score_int'):
                try:
                    cur.execute(f"ALTER TABLE pm_daily_aggregates ADD COLUMN {col} INTEGER DEFAULT 0")
                    conn.commit()
                    logger.info("[POLITICO] Colonne %s ajoutée à pm_daily_aggregates", col)
                except Exception:
                    conn.rollback()

            # Migration : compteurs RSS bruts (avant anti-spam)
            for col in ('rss_raw_nat', 'rss_raw_int'):
                try:
                    cur.execute(f"ALTER TABLE pm_daily_aggregates ADD COLUMN {col} INTEGER DEFAULT 0")
                    conn.commit()
                    logger.info("[POLITICO] Colonne %s ajoutée à pm_daily_aggregates", col)
                except Exception:
                    conn.rollback()

            logger.info("[POLITICO] Tables PostgreSQL initialisées")
        except Exception as e:
            logger.error("[POLITICO] Erreur DDL : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Seed France
    # ──────────────────────────────────────────────────────────────────────

    def _seed_france(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            # Vérifier si FR existe déjà
            cur.execute("SELECT code FROM pm_countries WHERE code = ?", ('FR',))
            if cur.fetchone():
                conn.close()
                return

            cur.execute(
                "INSERT INTO pm_countries (code, label, flag, lang) VALUES (?, ?, ?, ?)",
                ('FR', 'France', '\U0001f1eb\U0001f1f7', 'fr')
            )
            conn.commit()

            for p in _FRANCE_SEED:
                cur.execute("""
                    INSERT INTO pm_personalities
                    (country_code, name, role, affiliation, keywords, born)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    'FR', p['name'], p['role'], p['affiliation'],
                    json.dumps(p['keywords'], ensure_ascii=False),
                    p.get('born', ''),
                ))
            conn.commit()
            logger.info("[POLITICO] Seed France : %d personnalités insérées", len(_FRANCE_SEED))
        except Exception as e:
            logger.error("[POLITICO] Erreur seed France : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Seed USA
    # ──────────────────────────────────────────────────────────────────────

    def _seed_usa(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code FROM pm_countries WHERE code = ?", ('US',))
            if cur.fetchone():
                conn.close()
                return

            cur.execute(
                "INSERT INTO pm_countries (code, label, flag, lang) VALUES (?, ?, ?, ?)",
                ('US', 'United States', '\U0001f1fa\U0001f1f8', 'en')
            )
            conn.commit()

            for p in _USA_SEED:
                cur.execute("""
                    INSERT INTO pm_personalities
                    (country_code, name, role, affiliation, keywords, born)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    'US', p['name'], p['role'], p['affiliation'],
                    json.dumps(p['keywords'], ensure_ascii=False),
                    p.get('born', ''),
                ))
            conn.commit()
            logger.info("[POLITICO] Seed USA : %d personnalités insérées", len(_USA_SEED))
        except Exception as e:
            logger.error("[POLITICO] Erreur seed USA : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Seed Russia
    # ──────────────────────────────────────────────────────────────────────

    def _seed_russia(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code FROM pm_countries WHERE code = ?", ('RU',))
            if cur.fetchone():
                conn.close()
                return
            cur.execute(
                "INSERT INTO pm_countries (code, label, flag, lang) VALUES (?, ?, ?, ?)",
                ('RU', 'Russie', '\U0001f1f7\U0001f1fa', 'ru')
            )
            conn.commit()
            for p in _RUSSIA_SEED:
                cur.execute("""
                    INSERT INTO pm_personalities
                    (country_code, name, role, affiliation, keywords, born)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, ('RU', p['name'], p['role'], p['affiliation'],
                      json.dumps(p['keywords'], ensure_ascii=False), p.get('born', '')))
            conn.commit()
            logger.info("[POLITICO] Seed Russie : %d personnalités insérées", len(_RUSSIA_SEED))
        except Exception as e:
            logger.error("[POLITICO] Erreur seed Russie : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Seed China
    # ──────────────────────────────────────────────────────────────────────

    def _seed_china(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code FROM pm_countries WHERE code = ?", ('CN',))
            if cur.fetchone():
                conn.close()
                return
            cur.execute(
                "INSERT INTO pm_countries (code, label, flag, lang) VALUES (?, ?, ?, ?)",
                ('CN', 'Chine', '\U0001f1e8\U0001f1f3', 'zh')
            )
            conn.commit()
            for p in _CHINA_SEED:
                cur.execute("""
                    INSERT INTO pm_personalities
                    (country_code, name, role, affiliation, keywords, born)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, ('CN', p['name'], p['role'], p['affiliation'],
                      json.dumps(p['keywords'], ensure_ascii=False), p.get('born', '')))
            conn.commit()
            logger.info("[POLITICO] Seed Chine : %d personnalités insérées", len(_CHINA_SEED))
        except Exception as e:
            logger.error("[POLITICO] Erreur seed Chine : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Seed Europe (UE + chefs d'État majeurs)
    # ──────────────────────────────────────────────────────────────────────

    def _seed_europe(self):
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code FROM pm_countries WHERE code = ?", ('EU',))
            if cur.fetchone():
                conn.close()
                return
            cur.execute(
                "INSERT INTO pm_countries (code, label, flag, lang) VALUES (?, ?, ?, ?)",
                ('EU', 'Europe', '\U0001f1ea\U0001f1fa', 'en')
            )
            conn.commit()
            for p in _EUROPE_SEED:
                cur.execute("""
                    INSERT INTO pm_personalities
                    (country_code, name, role, affiliation, keywords, born)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, ('EU', p['name'], p['role'], p['affiliation'],
                      json.dumps(p['keywords'], ensure_ascii=False), p.get('born', '')))
            conn.commit()
            logger.info("[POLITICO] Seed Europe : %d personnalités insérées", len(_EUROPE_SEED))
        except Exception as e:
            logger.error("[POLITICO] Erreur seed Europe : %s", e)
            conn.rollback()
        finally:
            conn.close()

    def _seed_missing_personalities(self):
        """Insere les personnalites manquantes et synchronise les keywords de tous les seeds."""
        all_seeds = [('FR', _FRANCE_SEED), ('US', _USA_SEED), ('RU', _RUSSIA_SEED),
                     ('CN', _CHINA_SEED), ('EU', _EUROPE_SEED)]
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            added = 0
            updated_kw = 0
            for cc, seed_list in all_seeds:
                cur.execute("SELECT name, keywords FROM pm_personalities WHERE country_code = ?", (cc,))
                existing = {r[0]: r[1] for r in cur.fetchall()}
                for p in seed_list:
                    seed_kw = json.dumps(p['keywords'], ensure_ascii=False)
                    if p['name'] not in existing:
                        cur.execute("""
                            INSERT INTO pm_personalities
                            (country_code, name, role, affiliation, keywords, born)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (
                            cc, p['name'], p['role'], p['affiliation'],
                            seed_kw, p.get('born', ''),
                        ))
                        added += 1
                    else:
                        db_kw = existing[p['name']]
                        if db_kw != seed_kw:
                            cur.execute("""
                                UPDATE pm_personalities SET keywords = ?
                                WHERE country_code = ? AND name = ?
                            """, (seed_kw, cc, p['name']))
                            updated_kw += 1
            if added or updated_kw:
                conn.commit()
                if added:
                    logger.info("[POLITICO] Seed complement : %d personnalites ajoutees", added)
                if updated_kw:
                    logger.info("[POLITICO] Keywords synchronises : %d personnalites", updated_kw)
        except Exception as e:
            logger.error("[POLITICO] Erreur seed complement : %s", e)
            conn.rollback()
        finally:
            conn.close()

    def _dedup_personalities(self):
        """Supprime les doublons (garde le plus ancien id par country_code+name)."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT country_code, name, COUNT(*) as cnt
                FROM pm_personalities
                GROUP BY country_code, name
                HAVING COUNT(*) > 1
            """)
            dups = cur.fetchall()
            if not dups:
                return
            removed = 0
            for cc, name, cnt in dups:
                cur.execute("""
                    SELECT id FROM pm_personalities
                    WHERE country_code = ? AND name = ?
                    ORDER BY id
                """, (cc, name))
                ids = [r[0] for r in cur.fetchall()]
                keep_id = ids[0]
                remove_ids = ids[1:]
                for rid in remove_ids:
                    # Migrer les mentions vers l'id conserve
                    cur.execute("""
                        UPDATE pm_personality_mentions SET personality_id = ?
                        WHERE personality_id = ?
                    """, (keep_id, rid))
                    cur.execute("""
                        UPDATE pm_daily_aggregates SET personality_id = ?
                        WHERE personality_id = ?
                    """, (keep_id, rid))
                    cur.execute("DELETE FROM pm_personalities WHERE id = ?", (rid,))
                    removed += 1
            conn.commit()
            logger.info("[POLITICO] Dedup : %d doublons supprimes (%d noms)", removed, len(dups))
        except Exception as e:
            logger.error("[POLITICO] Erreur dedup : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Helpers internes
    # ──────────────────────────────────────────────────────────────────────

    def _get_personalities(self, country_code: Optional[str] = None,
                           enabled_only: bool = True) -> List[Dict]:
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            sql = "SELECT id, country_code, name, role, affiliation, keywords, wiki_url, wiki_summary, wiki_photo_url, born, enabled FROM pm_personalities"
            params = []
            clauses = []
            if country_code:
                clauses.append("country_code = ?")
                params.append(country_code)
            if enabled_only:
                clauses.append("enabled = TRUE")
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY name"
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
            result = []
            for r in rows:
                kw = []
                try:
                    kw = json.loads(r[5]) if r[5] else []
                except Exception:
                    pass
                result.append({
                    'id': r[0], 'country_code': r[1], 'name': r[2],
                    'role': r[3], 'affiliation': r[4], 'keywords': kw,
                    'wiki_url': r[6], 'wiki_summary': r[7],
                    'wiki_photo_url': r[8], 'born': r[9], 'enabled': r[10],
                })
            return result
        finally:
            conn.close()

    def _build_feed_country_map(self) -> Dict[str, str]:
        """Construit un mapping feed_url → country depuis rss_feeds."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT url, country FROM rss_feeds WHERE country IS NOT NULL AND country != ''")
            return {r[0]: r[1] for r in cur.fetchall()}
        except Exception:
            return {}
        finally:
            conn.close()

    def _bloc_map(self) -> Dict[str, set]:
        """{bloc: pays membres aujourd'hui} (Flask/lib/blocs.py) : une personnalité d'un bloc (EU) a pour presse
        nationale celle des pays membres (UE à 27, décision de l'auteur du 29/10/2026)."""
        return self._bloc_ref()[0]

    def _bloc_ref(self) -> Tuple[Dict[str, set], Dict[str, str]]:
        """({bloc: pays membres aujourd'hui}, {flux institutionnel: bloc de son institution}) (Flask/lib/blocs.py)."""
        from Flask.lib import blocs
        conn = self.db_manager.get_connection()
        try:
            ref = blocs.load(conn)
        finally:
            conn.close()
        return ({code: blocs.members_on(ref['members'], code) for code in ref['codes']},
                dict(ref.get('feed_blocs') or {}))

    def _determine_scope_rss(self, feed_url: str, personality_country: str,
                             feed_country_map: Dict[str, str], bloc_map: Optional[Dict[str, set]] = None,
                             feed_blocs: Optional[Dict[str, str]] = None) -> str:
        """Détermine si un article RSS est NAT ou INT pour une personnalité : NAT si le flux est du pays de la
        personnalité, d'un pays membre du bloc de la personnalité (EU : un flux allemand est national pour une
        personnalité européenne), ou un flux institutionnel de ce bloc (CERT-EU, Commission : EU ; décision de l'auteur
        du 29/10/2026). Un flux encore étiqueté du code du bloc reste national pour ce bloc."""
        from Flask.lib.blocs import feed_key
        if (feed_blocs or {}).get(feed_key(feed_url), '').upper() == personality_country.upper():
            return 'nat'
        source_country = feed_country_map.get(feed_url, '')
        if not source_country:
            # Essai fuzzy : chercher sans trailing slash
            normalized = feed_url.rstrip('/')
            for url, country in feed_country_map.items():
                if url.rstrip('/') == normalized:
                    source_country = country
                    break
        src, pc = source_country.upper(), personality_country.upper()
        if src and src == pc:
            return 'nat'
        return 'nat' if src and src in (bloc_map or {}).get(pc, ()) else 'int'

    def _determine_scope_social(self, post: Dict, personality_country: str) -> str:
        """Scope social basé uniquement sur source_country.

        Logique :
        - source_country correspond au pays de la personnalité → NAT
        - source_country vide ou différent → INT

        langdetect retiré du social (l'anglais domine le web social,
        rendant la distinction NAT/INT impossible par la langue seule).
        """
        pc = personality_country.upper()
        src_country = post.get('source_country', '').upper()
        if src_country and src_country == pc:
            return 'nat'
        return 'int'

    def recalc_scope(self) -> Dict:
        """Recalcule le scope NAT/INT de toutes les mentions RSS existantes
        à partir de la config country actuelle des flux dans rss_feeds.
        Ne re-scanne pas les articles — met juste à jour le champ scope."""
        feed_country_map = self._build_feed_country_map()
        if not feed_country_map:
            return {'updated': 0, 'error': 'Aucun flux marque NAT — configurez les flux dans /config'}
        bloc_map, feed_blocs = self._bloc_ref()

        personalities = self._get_personalities()
        pers_map = {p['id']: p['country_code'] for p in personalities}

        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            # Récupérer toutes les mentions RSS avec le feed_url de l'article
            cur.execute("""
                SELECT m.id, m.personality_id, m.scope, a.feed_url
                FROM pm_personality_mentions m
                JOIN articles a ON CAST(m.source_id AS INTEGER) = a.id
                WHERE m.source_type = 'rss'
            """)
            rows = cur.fetchall()
            updated = 0
            for mid, pid, old_scope, feed_url in rows:
                country_code = pers_map.get(pid, 'FR')
                new_scope = self._determine_scope_rss(feed_url or '', country_code, feed_country_map, bloc_map,
                                                       feed_blocs)
                if new_scope != old_scope:
                    cur.execute("UPDATE pm_personality_mentions SET scope = ? WHERE id = ?",
                                (new_scope, mid))
                    updated += 1
            conn.commit()
            logger.info("[POLITICO] recalc_scope: %d/%d mentions mises à jour", updated, len(rows))
            return {'total': len(rows), 'updated': updated}
        except Exception as e:
            logger.error("[POLITICO] recalc_scope: %s", e)
            conn.rollback()
            return {'updated': 0, 'error': str(e)}
        finally:
            conn.close()

    def recalc_scope_social(self) -> Dict:
        """Recalcule le scope NAT/INT des mentions sociales existantes
        via langdetect sur le contenu du post source."""
        if not _LANGDETECT_OK:
            return {'updated': 0, 'error': 'langdetect non installé'}

        personalities = self._get_personalities()
        pers_map = {p['id']: p['country_code'] for p in personalities}

        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT m.id, m.personality_id, m.scope, s.title, s.content, s.engagement
                FROM pm_personality_mentions m
                JOIN social_posts s ON CAST(m.source_id AS VARCHAR) = CAST(s.id AS VARCHAR)
                WHERE m.source_type = 'social'
            """)
            rows = cur.fetchall()
            updated = 0
            for row in rows:
                mid, pid, old_scope, title, content, engagement_raw = row
                country_code = pers_map.get(pid, 'FR')
                # Extraire source_country depuis engagement JSON
                src_country = ''
                if engagement_raw:
                    try:
                        eng = json.loads(engagement_raw) if isinstance(engagement_raw, str) else engagement_raw
                        src_country = eng.get('source_country', '') if isinstance(eng, dict) else ''
                    except (json.JSONDecodeError, TypeError):
                        pass
                new_scope = self._determine_scope_social(
                    {'title': title or '', 'content': content or '',
                     'source_country': src_country},
                    country_code
                )
                if new_scope != old_scope:
                    cur.execute("UPDATE pm_personality_mentions SET scope = ? WHERE id = ?",
                                (new_scope, mid))
                    updated += 1
            conn.commit()
            logger.info("[POLITICO] recalc_scope_social: %d/%d mentions mises à jour", updated, len(rows))
            return {'total': len(rows), 'updated': updated}
        except Exception as e:
            logger.error("[POLITICO] recalc_scope_social: %s", e)
            conn.rollback()
            return {'updated': 0, 'error': str(e)}
        finally:
            conn.close()

    def backfill_source_country(self) -> Dict:
        """Injecte source_country dans le JSON engagement des social_posts existants
        en se basant sur le champ source (nom de la source sociale)."""
        # Mapping source_name → country (doit refléter social_aggregator.default_sources)
        SOURCE_COUNTRY_MAP = {
            'Mastodon - Géopolitique FR': 'FR',
            'YouTube FR - Géopolitique': 'FR',
            'Redlib - r/france': 'FR',
            'Redlib - r/geopolitique': 'FR',
            'Redlib - r/europe': 'EU',
            'Redlib - r/Geopolitik (DE)': 'DE',
            'Redlib - r/geopolitica (ES)': 'ES',
            'Redlib - r/Internacional (ES)': 'ES',
            'Redlib - r/russia': 'RU',
            '4chan /pol/ & /fr/  — Veille communautés anonymes': 'US',
            'Brookings Institution': 'US',
            'Carnegie Endowment': 'US',
            'RAND Corporation': 'US',
            'Atlantic Council': 'US',
            'Foreign Affairs': 'US',
            'ECFR': 'EU',
            'Institut Montaigne': 'FR',
            'Le Monde Diplomatique': 'FR',
            'Bluesky - Géopolitique FR': 'FR',
            'Redlib - r/politics': 'US',
            'Redlib - r/news': 'US',
            'Hacker News - Top Stories': 'US',
            'Hacker News - Best Stories': 'US',
            'Telegram FR': 'FR',
            'Telegram RU': 'RU',
            'YouTube US - Politics': 'US',
            'YouTube RU - Politics': 'RU',
            'Bluesky - Geopolitics US': 'US',
            'Redlib - r/China': 'CN',
            'VK - Actualités RU': 'RU',
            'VK - Politique RU': 'RU',
            'Gab - Politics': 'US',
            'Weibo - Trending CN': 'CN',
            'Mastodon - World News': 'INT',
            'Mastodon - Thématiques Configurées': 'INT',
            'Telegram OSINT/Conflits': 'INT',
            # Sources PM collectees par fetch_pm_social_for_country
            'pm_FR_bluesky': 'FR', 'pm_FR_mastodon': 'FR',
            'pm_US_bluesky': 'US', 'pm_US_mastodon': 'US',
            'pm_EU_bluesky': 'EU', 'pm_EU_mastodon': 'EU',
            'pm_RU_bluesky': 'RU', 'pm_RU_mastodon': 'RU',
            'pm_CN_bluesky': 'CN', 'pm_CN_mastodon': 'CN',
        }
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, source, engagement FROM social_posts")
            rows = cur.fetchall()
            updated = 0
            for post_id, source_name, engagement_raw in rows:
                country = SOURCE_COUNTRY_MAP.get(source_name, '')
                if not country:
                    continue
                try:
                    eng = json.loads(engagement_raw) if isinstance(engagement_raw, str) else (engagement_raw or {})
                    if not isinstance(eng, dict):
                        eng = {}
                except (json.JSONDecodeError, TypeError):
                    eng = {}
                if eng.get('source_country') == country:
                    continue  # Déjà correct
                eng['source_country'] = country
                cur.execute("UPDATE social_posts SET engagement = ? WHERE id = ?",
                            (json.dumps(eng), post_id))
                updated += 1
            conn.commit()
            logger.info("[POLITICO] backfill_source_country: %d/%d posts mis à jour", updated, len(rows))
            return {'total': len(rows), 'updated': updated}
        except Exception as e:
            logger.error("[POLITICO] backfill_source_country: %s", e)
            conn.rollback()
            return {'updated': 0, 'error': str(e)}
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Scan — Matching personnalités dans les articles/posts
    # ──────────────────────────────────────────────────────────────────────

    def scan_articles(self, personality_id: Optional[int] = None,
                      since: Optional[datetime] = None,
                      batch_size: int = 5000) -> Dict[str, int]:
        """
        Scanne les articles RSS pour trouver les mentions de personnalités.
        Retourne {'articles_scanned': N, 'mentions_found': N}.
        """
        personalities = self._get_personalities(enabled_only=False)
        if personality_id:
            personalities = [p for p in personalities if p['id'] == personality_id]
        if not personalities:
            return {'articles_scanned': 0, 'mentions_found': 0}

        # Préparer les regex par personnalité
        compiled = []
        for p in personalities:
            regexes = []
            for kw in p['keywords']:
                try:
                    rx = _compile_keyword(kw)
                    regexes.append((kw, rx))
                except re.error:
                    continue
            compiled.append((p, regexes))

        feed_country_map = self._build_feed_country_map()
        bloc_map, feed_blocs = self._bloc_ref()
        total_scanned = 0
        total_mentions = 0
        offset = 0

        while True:
            conn = self.db_manager.get_connection()
            try:
                cur = conn.cursor()
                sql = "SELECT id, title, content, feed_url FROM articles"
                params = []
                if since:
                    sql += " WHERE pub_date > ?"
                    params.append(since.isoformat())
                sql += " ORDER BY id LIMIT ? OFFSET ?"
                params.extend([batch_size, offset])
                cur.execute(sql, tuple(params))
                rows = cur.fetchall()
            finally:
                conn.close()

            if not rows:
                break

            mentions_batch = []
            for row in rows:
                art_id = str(row[0])
                title = row[1] or ''
                content = row[2] or ''
                feed_url = row[3] or ''

                for p, regexes in compiled:
                    matched = False
                    for kw, rx in regexes:
                        is_full_name = len(kw.split()) > 1
                        if rx.search(title):
                            matched = True
                            break
                        if is_full_name and rx.search(content):
                            matched = True
                            break
                    if matched:
                        scope = self._determine_scope_rss(feed_url, p['country_code'], feed_country_map,
                                                           bloc_map, feed_blocs)
                        mentions_batch.append((p['id'], 'rss', art_id, scope))

            if mentions_batch:
                conn = self.db_manager.get_connection()
                try:
                    cur = conn.cursor()
                    for pid, stype, sid, scope in mentions_batch:
                        try:
                            cur.execute("""
                                INSERT INTO pm_personality_mentions
                                (personality_id, source_type, source_id, scope)
                                VALUES (?, ?, ?, ?)
                                ON CONFLICT DO NOTHING
                            """, (pid, stype, sid, scope))
                        except Exception:
                            pass
                    conn.commit()
                    total_mentions += len(mentions_batch)
                finally:
                    conn.close()

            total_scanned += len(rows)
            offset += batch_size

            if total_scanned % 10000 == 0:
                logger.info("[POLITICO] Scan RSS — %d articles, %d mentions", total_scanned, total_mentions)

            if len(rows) < batch_size:
                break

        logger.info("[POLITICO] Scan RSS terminé — %d articles, %d mentions", total_scanned, total_mentions)
        return {'articles_scanned': total_scanned, 'mentions_found': total_mentions}

    def scan_social_posts(self, personality_id: Optional[int] = None,
                          since: Optional[datetime] = None,
                          batch_size: int = 5000) -> Dict[str, int]:
        """Scanne les posts sociaux pour trouver les mentions."""
        personalities = self._get_personalities(enabled_only=False)
        if personality_id:
            personalities = [p for p in personalities if p['id'] == personality_id]
        if not personalities:
            return {'posts_scanned': 0, 'mentions_found': 0}

        compiled = []
        for p in personalities:
            regexes = []
            for kw in p['keywords']:
                try:
                    rx = _compile_keyword(kw)
                    regexes.append((kw, rx))
                except re.error:
                    continue
            compiled.append((p, regexes))

        total_scanned = 0
        total_mentions = 0
        offset = 0

        while True:
            conn = self.db_manager.get_connection()
            try:
                cur = conn.cursor()
                sql = "SELECT id, title, content, source_type, engagement FROM social_posts"
                params = []
                if since:
                    sql += " WHERE pub_date > ?"
                    params.append(since.isoformat())
                sql += " ORDER BY id LIMIT ? OFFSET ?"
                params.extend([batch_size, offset])
                cur.execute(sql, tuple(params))
                rows = cur.fetchall()
            finally:
                conn.close()

            if not rows:
                break

            mentions_batch = []
            for row in rows:
                post_id = str(row[0])
                title = row[1] or ''
                content = row[2] or ''
                engagement_raw = row[4] or '{}'
                try:
                    engagement = json.loads(engagement_raw) if isinstance(engagement_raw, str) else engagement_raw
                except (json.JSONDecodeError, TypeError):
                    engagement = {}
                text = title + ' ' + content

                for p, regexes in compiled:
                    matched = False
                    for kw, rx in regexes:
                        is_full_name = len(kw.split()) > 1
                        if rx.search(title):
                            matched = True
                            break
                        if is_full_name and rx.search(content):
                            matched = True
                            break
                    if matched:
                        scope = self._determine_scope_social(
                            {'content': content, 'title': title,
                             'source_country': engagement.get('source_country', '')},
                            p['country_code']
                        )
                        mentions_batch.append((p['id'], 'social', post_id, scope))

            if mentions_batch:
                conn = self.db_manager.get_connection()
                try:
                    cur = conn.cursor()
                    for pid, stype, sid, scope in mentions_batch:
                        try:
                            cur.execute("""
                                INSERT INTO pm_personality_mentions
                                (personality_id, source_type, source_id, scope)
                                VALUES (?, ?, ?, ?)
                                ON CONFLICT DO NOTHING
                            """, (pid, stype, sid, scope))
                        except Exception:
                            pass
                    conn.commit()
                    total_mentions += len(mentions_batch)
                finally:
                    conn.close()

            total_scanned += len(rows)
            offset += batch_size

            if len(rows) < batch_size:
                break

        logger.info("[POLITICO] Scan social terminé — %d posts, %d mentions", total_scanned, total_mentions)
        return {'posts_scanned': total_scanned, 'mentions_found': total_mentions}

    # ──────────────────────────────────────────────────────────────────────
    # Agrégation quotidienne
    # ──────────────────────────────────────────────────────────────────────

    def compute_daily_aggregates(self, personality_id: Optional[int] = None,
                                 days: int = 30) -> int:
        """Recalcule les agrégats quotidiens. Retourne le nombre de jours traités."""
        personalities = self._get_personalities(enabled_only=False)
        if personality_id:
            personalities = [p for p in personalities if p['id'] == personality_id]

        now = datetime.utcnow()
        n_updated = 0

        for p in personalities:
            pid = p['id']
            for d in range(days):
                day = (now - timedelta(days=d)).strftime('%Y-%m-%d')
                day_start = day + ' 00:00:00'
                day_end = day + ' 23:59:59'

                conn = self.db_manager.get_connection()
                try:
                    cur = conn.cursor()

                    # Comptages RSS par scope
                    counts = {'rss_nat': 0, 'rss_int': 0, 'social_nat': 0, 'social_int': 0}
                    raw_counts = {'rss_nat': 0, 'rss_int': 0}  # bruts avant anti-spam
                    sents = {'rss_nat': {}, 'rss_int': {}, 'social_nat': {}, 'social_int': {}}

                    for stype in ['rss', 'social']:
                        for scope in ['nat', 'int']:
                            key = f"{stype}_{scope}"
                            art_table = 'articles' if stype == 'rss' else 'social_posts'
                            sent_col = 'sentiment_type'

                            if stype == 'rss':
                                # Anti-spam : pondération par source (feed_url)
                                cur.execute("""
                                    SELECT a.feed_url, a.sentiment_type, COUNT(*)
                                    FROM pm_personality_mentions m
                                    JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
                                    WHERE m.personality_id = ?
                                      AND m.source_type = 'rss'
                                      AND m.scope = ?
                                      AND a.pub_date BETWEEN ? AND ?
                                    GROUP BY a.feed_url, a.sentiment_type
                                """, (pid, scope, day_start, day_end))

                                # Calculer poids par source puis distribuer au prorata du sentiment
                                source_counts = {}  # {feed_url: total}
                                source_sent = {}    # {feed_url: {sent: count}}
                                for feed_url, sent, cnt in cur.fetchall():
                                    fu = feed_url or ''
                                    source_counts[fu] = source_counts.get(fu, 0) + cnt
                                    if fu not in source_sent:
                                        source_sent[fu] = {}
                                    source_sent[fu][sent or 'unknown'] = cnt

                                sent_dist = {}
                                total_weighted = 0.0
                                for fu, raw_total in source_counts.items():
                                    weight = self._antispam_weight(raw_total)
                                    ratio = weight / raw_total if raw_total > 0 else 0
                                    for sent_class, cnt in source_sent.get(fu, {}).items():
                                        weighted_cnt = cnt * ratio
                                        sent_dist[sent_class] = sent_dist.get(sent_class, 0) + weighted_cnt
                                        total_weighted += weighted_cnt

                                # Arrondir pour stocker des entiers
                                raw_counts[key] = sum(source_counts.values())
                                sent_dist = {k: round(v) for k, v in sent_dist.items()}
                                counts[key] = round(total_weighted)
                                sents[key] = sent_dist
                            else:
                                # Social : anti-spam par PLATEFORME (source_type)
                                # Meme logique que RSS par feed_url : cap logarithmique
                                # pour eviter qu'une plateforme dominante ecrase le score
                                cur.execute(f"""
                                    SELECT a.source_type, a.{sent_col}, COUNT(*)
                                    FROM pm_personality_mentions m
                                    JOIN {art_table} a ON CAST(a.id AS TEXT) = m.source_id
                                    WHERE m.personality_id = ?
                                      AND m.source_type = ?
                                      AND m.scope = ?
                                      AND a.pub_date BETWEEN ? AND ?
                                    GROUP BY a.source_type, a.{sent_col}
                                """, (pid, stype, scope, day_start, day_end))

                                platform_counts = {}
                                platform_sent = {}
                                for row in cur.fetchall():
                                    st = row[0] or 'unknown'
                                    sent_class = row[1] or 'unknown'
                                    cnt = row[2]
                                    platform_counts[st] = platform_counts.get(st, 0) + cnt
                                    if st not in platform_sent:
                                        platform_sent[st] = {}
                                    platform_sent[st][sent_class] = cnt

                                sent_dist = {}
                                total_weighted = 0.0
                                p_country = p.get('country_code', '')
                                for st, raw_total in platform_counts.items():
                                    weight = self._antispam_weight(raw_total)
                                    # Ponderation geographique NAT :
                                    # plateforme native du pays = 1.0, etrangere = 0.3
                                    # INT : toutes = 1.0 (perception internationale reelle)
                                    if scope == 'nat':
                                        geo_w = self._platform_geo_weight(st, p_country)
                                    else:
                                        geo_w = 1.0
                                    weight *= geo_w
                                    ratio = weight / raw_total if raw_total > 0 else 0
                                    for sent_class, cnt in platform_sent.get(st, {}).items():
                                        weighted_cnt = cnt * ratio
                                        sent_dist[sent_class] = sent_dist.get(sent_class, 0) + weighted_cnt
                                        total_weighted += weighted_cnt

                                sent_dist = {k: round(v) for k, v in sent_dist.items()}
                                counts[key] = round(total_weighted)
                                sents[key] = sent_dist

                    # UPSERT agrégat
                    cur.execute("""
                        INSERT INTO pm_daily_aggregates
                        (personality_id, day, rss_count_nat, rss_count_int,
                         social_count_nat, social_count_int,
                         rss_raw_nat, rss_raw_int,
                         rss_sent_nat, rss_sent_int, social_sent_nat, social_sent_int,
                         composite_score)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                        ON CONFLICT (personality_id, day) DO UPDATE SET
                            rss_count_nat = EXCLUDED.rss_count_nat,
                            rss_count_int = EXCLUDED.rss_count_int,
                            social_count_nat = EXCLUDED.social_count_nat,
                            social_count_int = EXCLUDED.social_count_int,
                            rss_raw_nat = EXCLUDED.rss_raw_nat,
                            rss_raw_int = EXCLUDED.rss_raw_int,
                            rss_sent_nat = EXCLUDED.rss_sent_nat,
                            rss_sent_int = EXCLUDED.rss_sent_int,
                            social_sent_nat = EXCLUDED.social_sent_nat,
                            social_sent_int = EXCLUDED.social_sent_int
                    """, (
                        pid, day,
                        counts['rss_nat'], counts['rss_int'],
                        counts['social_nat'], counts['social_int'],
                        raw_counts['rss_nat'], raw_counts['rss_int'],
                        json.dumps(sents['rss_nat']),
                        json.dumps(sents['rss_int']),
                        json.dumps(sents['social_nat']),
                        json.dumps(sents['social_int']),
                    ))
                    conn.commit()
                    n_updated += 1
                finally:
                    conn.close()

        # Recalculer les composite scores (comparatif entre personnalités)
        self._compute_composite_scores(days)

        logger.info("[POLITICO] Agrégation — %d jours×personnalités traités", n_updated)
        return n_updated

    @staticmethod
    def _antispam_weight(n: int) -> float:
        """Poids effectif anti-spam : cap logarithmique au-delà de 3 articles/source/personnalité/jour."""
        if n <= 3:
            return float(n)
        return 3.0 + math.log(n - 2)

    # Plateformes "natives" par pays — pour ponderation geographique NAT
    _NATIVE_PLATFORMS = {
        'FR': {'mastodon', 'youtube'},       # Mastodon forte presence FR, YouTube FR
        'US': {'bluesky', 'youtube'},        # Bluesky = demographiquement US
        'RU': {'vkontakte', 'telegram'},     # VK + Telegram = reseaux russes
        'CN': {'weibo'},                     # Weibo = voix chinoise
        'EU': {'mastodon', 'youtube'},       # Europe diverse, Mastodon fort en EU
    }

    @classmethod
    def _platform_geo_weight(cls, platform: str, country_code: str) -> float:
        """Poids geographique d'une plateforme pour le score NAT d'un pays.

        Plateforme native du pays = 1.0 (signal fort, audience locale)
        Plateforme etrangere = 0.3 (signal faible mais pas ignore)
        """
        native = cls._NATIVE_PLATFORMS.get(country_code, set())
        return 1.0 if platform in native else 0.3

    def _compute_weighted_rss(self, cur, personality_id: int, day: str, scope: str) -> float:
        """Calcule le volume RSS pondéré anti-spam pour un jour/scope donné."""
        cur.execute("""
            SELECT a.feed_url, COUNT(*)
            FROM pm_personality_mentions m
            JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
            WHERE m.personality_id = ? AND m.source_type = 'rss' AND m.scope = ?
              AND m.created_at::date = ?::date
            GROUP BY a.feed_url
        """, (personality_id, scope, day))
        total_weight = 0.0
        for _, count in cur.fetchall():
            total_weight += self._antispam_weight(count)
        return total_weight

    def _compute_composite_scores(self, days: int = 30):
        """Calcule les scores NAT et INT — Net Opinion Index.

        Formule par scope (indice d'opinion pondéré) :
          weighted_avg = (pos×1.0 + neup×0.25 - neun×0.25 - neg×1.0) / total
          score = (weighted_avg + 1) / 2 × 100   →  [0-100], 50 = neutre

        - positive = signal fort d'adhésion
        - neutral_positive = factuel/léger soutien (poids faible 0.25)
        - neutral_negative = léger critique (-0.25)
        - negative = rejet fort (-1.0)
        - Si total_mentions < 5 pour un scope → score = 0 (données insuffisantes)
        """
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).strftime('%Y-%m-%d')

            # Volumes par personnalité et par scope (30j)
            cur.execute("""
                SELECT personality_id,
                       SUM(rss_count_nat + social_count_nat) as total_nat,
                       SUM(rss_count_int + social_count_int) as total_int
                FROM pm_daily_aggregates
                WHERE day >= ?
                GROUP BY personality_id
            """, (cutoff,))
            volumes = {}
            for r in cur.fetchall():
                volumes[r[0]] = {'nat': r[1] or 0, 'int': r[2] or 0}

            if not volumes:
                return

            # Sentiment par personnalité et par scope
            cur.execute("""
                SELECT personality_id, rss_sent_nat, rss_sent_int, social_sent_nat, social_sent_int
                FROM pm_daily_aggregates WHERE day >= ?
            """, (cutoff,))
            sent_by_scope = {}
            for row in cur.fetchall():
                pid = row[0]
                if pid not in sent_by_scope:
                    sent_by_scope[pid] = {
                        'nat': {'positive': 0, 'neutral_positive': 0, 'neutral_negative': 0, 'negative': 0},
                        'int': {'positive': 0, 'neutral_positive': 0, 'neutral_negative': 0, 'negative': 0},
                    }
                for col_idx, scope in [(1, 'nat'), (2, 'int'), (3, 'nat'), (4, 'int')]:
                    try:
                        d = json.loads(row[col_idx]) if row[col_idx] else {}
                    except Exception:
                        d = {}
                    for k, v in d.items():
                        if k in sent_by_scope[pid][scope]:
                            sent_by_scope[pid][scope][k] += v

            for pid, vol in volumes.items():
                # --- Score NAT ---
                total_nat = vol['nat']
                if total_nat < 10:
                    score_nat = 0
                else:
                    s_nat = sent_by_scope.get(pid, {}).get('nat', {})
                    total_s_nat = sum(s_nat.values()) or 1
                    weighted_avg = (
                        s_nat.get('positive', 0) * 1.0 +
                        s_nat.get('neutral_positive', 0) * 0.10 +
                        s_nat.get('neutral_negative', 0) * (-0.25) +
                        s_nat.get('negative', 0) * (-1.0)
                    ) / total_s_nat
                    score_nat = int((weighted_avg + 1.0) / 2.0 * 100)
                    score_nat = max(0, min(100, score_nat))

                # --- Score INT ---
                total_int = vol['int']
                if total_int < 10:
                    score_int = 0
                else:
                    s_int = sent_by_scope.get(pid, {}).get('int', {})
                    total_s_int = sum(s_int.values()) or 1
                    weighted_avg = (
                        s_int.get('positive', 0) * 1.0 +
                        s_int.get('neutral_positive', 0) * 0.10 +
                        s_int.get('neutral_negative', 0) * (-0.25) +
                        s_int.get('negative', 0) * (-1.0)
                    ) / total_s_int
                    score_int = int((weighted_avg + 1.0) / 2.0 * 100)
                    score_int = max(0, min(100, score_int))

                composite = int((score_nat + score_int) / 2) if (score_nat or score_int) else 0

                # Écrire sur le dernier jour avec des données pour cette personnalité
                cur.execute("""
                    SELECT day FROM pm_daily_aggregates
                    WHERE personality_id = ? AND day >= ?
                    ORDER BY day DESC LIMIT 1
                """, (pid, cutoff))
                last_day_row = cur.fetchone()
                target_day = last_day_row[0] if last_day_row else datetime.utcnow().strftime('%Y-%m-%d')

                cur.execute("""
                    UPDATE pm_daily_aggregates
                    SET composite_score = ?, score_nat = ?, score_int = ?
                    WHERE personality_id = ? AND day = ?
                """, (composite, score_nat, score_int, pid, target_day))

            conn.commit()
        except Exception as e:
            logger.error("[POLITICO] Erreur composite scores : %s", e)
            conn.rollback()
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Queries pour les vues
    # ──────────────────────────────────────────────────────────────────────

    def get_countries(self) -> List[Dict]:
        """Liste des pays avec nombre de personnalités."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT c.code, c.label, c.flag, c.lang,
                       COUNT(p.id) as n_personalities
                FROM pm_countries c
                LEFT JOIN pm_personalities p ON p.country_code = c.code AND p.enabled = TRUE
                GROUP BY c.code, c.label, c.flag, c.lang
                ORDER BY c.code
            """)
            return [{'code': r[0], 'label': r[1], 'flag': r[2], 'lang': r[3],
                     'n_personalities': r[4]} for r in cur.fetchall()]
        finally:
            conn.close()

    def get_personalities_with_aggregates(self, country_code: str = 'FR',
                                          days: int = 30,
                                          skip_live_counts: bool = False) -> List[Dict]:
        """Personnalités avec agrégats pour la vue principale.
        skip_live_counts=True pour le snapshot Redis (évite les JOINs lourds sur articles/social_posts)."""
        personalities = self._get_personalities(country_code, enabled_only=False)
        if not personalities:
            return []

        cutoff = (datetime.utcnow() - timedelta(days=days)).strftime('%Y-%m-%d')
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            for p in personalities:
                pid = p['id']
                cur.execute("""
                    SELECT SUM(rss_count_nat), SUM(rss_count_int),
                           SUM(social_count_nat), SUM(social_count_int),
                           SUM(COALESCE(rss_raw_nat, rss_count_nat)),
                           SUM(COALESCE(rss_raw_int, rss_count_int))
                    FROM pm_daily_aggregates
                    WHERE personality_id = ? AND day >= ?
                """, (pid, cutoff))
                row = cur.fetchone()
                p['rss_count_nat'] = row[0] or 0 if row else 0
                p['rss_count_int'] = row[1] or 0 if row else 0
                p['social_count_nat'] = row[2] or 0 if row else 0
                p['social_count_int'] = row[3] or 0 if row else 0
                p['rss_raw_nat'] = row[4] or 0 if row else 0
                p['rss_raw_int'] = row[5] or 0 if row else 0

                # Détection push médiatique par jour (7 derniers jours)
                # Un jour est "push" si l'anti-spam filtre ≥20% ET raw≥30,
                # OU si ≥15 articles filtrés, OU si raw≥20 ET raw > w*1.5
                push_cutoff = (datetime.utcnow() - timedelta(days=7)).strftime('%Y-%m-%d')
                cur.execute("""
                    SELECT COALESCE(rss_raw_nat, rss_count_nat) as raw_n,
                           rss_count_nat as w_n,
                           COALESCE(rss_raw_int, rss_count_int) as raw_i,
                           rss_count_int as w_i
                    FROM pm_daily_aggregates
                    WHERE personality_id = ? AND day >= ?
                """, (pid, push_cutoff))
                push_nat_days = 0
                push_int_days = 0
                for pr in cur.fetchall():
                    rn, wn, ri, wi = pr[0] or 0, pr[1] or 0, pr[2] or 0, pr[3] or 0
                    pn, pi = rn - wn, ri - wi
                    ratn = pn / rn if rn > 0 else 0
                    rati = pi / ri if ri > 0 else 0
                    if (rn >= 30 and ratn >= 0.20) or (pn >= 15) or (rn >= 20 and wn > 0 and rn > wn * 1.5):
                        push_nat_days += 1
                    if (ri >= 30 and rati >= 0.20) or (pi >= 15) or (ri >= 20 and wi > 0 and ri > wi * 1.5):
                        push_int_days += 1
                p['push_nat_days'] = push_nat_days
                p['push_int_days'] = push_int_days

                # Compléter avec les mentions live du jour si agrégat absent
                # (skip_live_counts=True pour le snapshot Redis — évite 4 JOINs lourds par personnalité)
                if not skip_live_counts:
                    today = datetime.utcnow().strftime('%Y-%m-%d')
                    cur.execute("""
                        SELECT 1 FROM pm_daily_aggregates
                        WHERE personality_id = ? AND day = ?
                    """, (pid, today))
                    if not cur.fetchone():
                        # Agrégat du jour absent — comptage live des mentions
                        today_start = today + ' 00:00:00'
                        today_end = today + ' 23:59:59'
                        for scope, rss_key, raw_key in [
                            ('nat', 'rss_count_nat', 'rss_raw_nat'),
                            ('int', 'rss_count_int', 'rss_raw_int')
                        ]:
                            cur.execute("""
                                SELECT COUNT(*) FROM pm_personality_mentions m
                                JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
                                WHERE m.personality_id = ? AND m.source_type = 'rss'
                                  AND m.scope = ? AND a.pub_date BETWEEN ? AND ?
                            """, (pid, scope, today_start, today_end))
                            live_cnt = (cur.fetchone()[0] or 0)
                            p[rss_key] += live_cnt
                            p[raw_key] += live_cnt
                        for scope, soc_key in [('nat', 'social_count_nat'), ('int', 'social_count_int')]:
                            cur.execute("""
                                SELECT COUNT(*) FROM pm_personality_mentions m
                                JOIN social_posts a ON CAST(a.id AS TEXT) = m.source_id
                                WHERE m.personality_id = ? AND m.source_type = 'social'
                                  AND m.scope = ? AND a.pub_date BETWEEN ? AND ?
                            """, (pid, scope, today_start, today_end))
                            p[soc_key] += (cur.fetchone()[0] or 0)

                p['total_mentions'] = p['rss_count_nat'] + p['rss_count_int'] + p['social_count_nat'] + p['social_count_int']

                # Derniers scores NAT/INT — jour le plus récent dans la fenêtre
                cur.execute("""
                    SELECT composite_score, score_nat, score_int FROM pm_daily_aggregates
                    WHERE personality_id = ? AND day >= ?
                    ORDER BY day DESC LIMIT 1
                """, (pid, cutoff))
                cs = cur.fetchone()
                p['composite_score'] = cs[0] if cs else 0
                p['score_nat'] = cs[1] if cs and cs[1] is not None else 0
                p['score_int'] = cs[2] if cs and cs[2] is not None else 0

                # Sentiment agrégé (30j)
                cur.execute("""
                    SELECT rss_sent_nat, rss_sent_int, social_sent_nat, social_sent_int
                    FROM pm_daily_aggregates
                    WHERE personality_id = ? AND day >= ?
                """, (pid, cutoff))
                sent_agg = {'positive': 0, 'neutral_positive': 0,
                            'neutral_negative': 0, 'negative': 0}
                for sr in cur.fetchall():
                    for col_idx in range(4):
                        try:
                            d = json.loads(sr[col_idx]) if sr[col_idx] else {}
                        except Exception:
                            d = {}
                        for k, v in d.items():
                            if k in sent_agg:
                                sent_agg[k] += v
                p['sentiment'] = sent_agg
                total_s = sum(sent_agg.values()) or 1
                p['sentiment_pct'] = {k: round(v / total_s * 100, 1) for k, v in sent_agg.items()}

            # Tri alphabetique — neutralite de presentation (pas de classement)
            personalities.sort(key=lambda x: x.get('name', ''))
            return personalities
        finally:
            conn.close()

    def get_personality_articles(self, personality_id: int, origin: str = 'all',
                                 sentiment_class: Optional[str] = None,
                                 limit: int = 20) -> Dict:
        """Articles mentionnant une personnalité, avec compteurs total + 30j."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            # Base WHERE commune
            base_where = "m.personality_id = ? AND m.source_type = 'rss'"
            base_params: list = [personality_id]
            if origin in ('nat', 'int'):
                base_where += " AND m.scope = ?"
                base_params.append(origin)
            if sentiment_class:
                base_where += " AND a.sentiment_type = ?"
                base_params.append(sentiment_class)

            # Compteur total (toutes périodes)
            cur.execute("""
                SELECT COUNT(*)
                FROM pm_personality_mentions m
                JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
                WHERE """ + base_where, tuple(base_params))
            total_count = cur.fetchone()[0]

            # Compteur 30 jours
            cutoff_30d = (datetime.utcnow() - timedelta(days=30)).strftime('%Y-%m-%d')
            cur.execute("""
                SELECT COUNT(*)
                FROM pm_personality_mentions m
                JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
                WHERE """ + base_where + " AND a.pub_date >= ?",
                tuple(base_params + [cutoff_30d]))
            count_30d = cur.fetchone()[0]

            # Articles récents (affichage)
            sql = """
                SELECT a.id, a.title, a.link, a.pub_date, a.sentiment_type,
                       a.roberta_score, a.feed_url, m.scope
                FROM pm_personality_mentions m
                JOIN articles a ON a.id = CAST(m.source_id AS INTEGER)
                WHERE """ + base_where + " ORDER BY a.pub_date DESC LIMIT ?"
            cur.execute(sql, tuple(base_params + [limit]))
            articles = [
                {'id': r[0], 'title': r[1], 'link': r[2],
                 'pub_date': r[3].isoformat() if hasattr(r[3], 'isoformat') else str(r[3] or ''),
                 'sentiment_type': r[4], 'roberta_score': r[5],
                 'feed_url': r[6], 'scope': r[7]}
                for r in cur.fetchall()
            ]
            return {'articles': articles, 'total_count': total_count, 'count_30d': count_30d}
        finally:
            conn.close()

    def get_sparkline_data(self, personality_id: int, days: int = 30) -> List[Dict]:
        """Données sparkline : mentions par jour."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).strftime('%Y-%m-%d')
            cur.execute("""
                SELECT day,
                       rss_count_nat + rss_count_int + social_count_nat + social_count_int as total
                FROM pm_daily_aggregates
                WHERE personality_id = ? AND day >= ?
                ORDER BY day
            """, (personality_id, cutoff))
            return [{'day': str(r[0]), 'total': r[1]} for r in cur.fetchall()]
        finally:
            conn.close()

    def get_summary_stats(self, country_code: str = 'FR') -> Dict:
        """Statistiques résumées pour la barre du haut."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cutoff_30d = (datetime.utcnow() - timedelta(days=30)).strftime('%Y-%m-%d')

            # Nombre de personnalités
            cur.execute("SELECT COUNT(*) FROM pm_personalities WHERE country_code = ? AND enabled = TRUE",
                        (country_code,))
            n_pers = cur.fetchone()[0]

            # Mentions 30j
            cur.execute("""
                SELECT SUM(rss_count_nat), SUM(rss_count_int),
                       SUM(social_count_nat), SUM(social_count_int)
                FROM pm_daily_aggregates a
                JOIN pm_personalities p ON p.id = a.personality_id
                WHERE p.country_code = ? AND a.day >= ?
            """, (country_code, cutoff_30d))
            row = cur.fetchone()
            rss_nat = row[0] or 0 if row else 0
            rss_int = row[1] or 0 if row else 0
            social_nat = row[2] or 0 if row else 0
            social_int = row[3] or 0 if row else 0

            return {
                'n_personalities': n_pers,
                'rss_30d_nat': rss_nat,
                'rss_30d_int': rss_int,
                'rss_30d_total': rss_nat + rss_int,
                'social_30d_nat': social_nat,
                'social_30d_int': social_int,
                'social_30d_total': social_nat + social_int,
                'model': 'XLM-RoBERTa (4 classes)',
            }
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Wikipedia — Scraping photo + résumé via API REST
    # ──────────────────────────────────────────────────────────────────────

    def scrape_wikipedia(self, personality_id: int) -> Dict:
        """Enrichit une personnalite avec photo + resume Wikipedia.
        Utilise l'API REST Wikipedia (pas de scraping HTML).
        Retourne {'ok': bool, 'name': str, 'photo': str|None, 'summary': str|None}.
        """
        import requests
        from urllib.parse import quote as url_quote

        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, name, wiki_url FROM pm_personalities WHERE id = ?",
                        (personality_id,))
            row = cur.fetchone()
        finally:
            conn.close()

        if not row:
            return {'ok': False, 'error': 'personality not found'}

        pid, name, wiki_url = row

        # Determiner le titre Wikipedia
        wiki_title = None
        if wiki_url:
            parts = wiki_url.rstrip('/').split('/wiki/')
            if len(parts) > 1:
                wiki_title = parts[-1]

        if not wiki_title:
            wiki_title = name.replace(' ', '_')

        # Decoder d'abord si deja URL-encode, puis re-encoder proprement
        from urllib.parse import unquote as url_unquote
        wiki_title = url_unquote(wiki_title)
        encoded_title = url_quote(wiki_title, safe='')

        photo_url = None
        summary = None
        found_wiki_url = wiki_url

        for lang in ['fr', 'en']:
            try:
                url = f'https://{lang}.wikipedia.org/api/rest_v1/page/summary/{encoded_title}'
                resp = requests.get(url, timeout=15, headers={
                    'User-Agent': 'GeopolAnalytics/1.0 (politico-meter)',
                    'Accept': 'application/json',
                })
                logger.info("[POLITICO] Wikipedia %s/%s → HTTP %d", lang, wiki_title, resp.status_code)
                if resp.status_code != 200:
                    continue
                data = resp.json()
                if data.get('type') == 'disambiguation':
                    logger.warning("[POLITICO] Wikipedia %s/%s: page de desambiguation", lang, wiki_title)
                    continue
                if not summary and data.get('extract'):
                    summary = data['extract'][:500]
                # Essayer thumbnail puis originalimage
                if not photo_url:
                    photo_url = (data.get('thumbnail') or {}).get('source')
                if not photo_url:
                    photo_url = (data.get('originalimage') or {}).get('source')
                if not found_wiki_url:
                    found_wiki_url = (data.get('content_urls', {}).get('desktop', {}) or {}).get('page')
                if photo_url and summary:
                    break
            except Exception as e:
                logger.warning("[POLITICO] Wikipedia API %s/%s: %s", lang, wiki_title, e)
                continue

        # Mettre a jour en DB
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            updates = []
            params = []
            if photo_url:
                updates.append("wiki_photo_url = ?")
                params.append(photo_url)
            if summary:
                updates.append("wiki_summary = ?")
                params.append(summary)
            if found_wiki_url:
                updates.append("wiki_url = ?")
                params.append(found_wiki_url)
            if updates:
                params.append(pid)
                cur.execute(f"UPDATE pm_personalities SET {', '.join(updates)} WHERE id = ?",
                            tuple(params))
                conn.commit()
                logger.info("[POLITICO] Wikipedia OK: %s → photo=%s, summary=%d chars",
                            name, bool(photo_url), len(summary or ''))
            else:
                logger.warning("[POLITICO] Wikipedia: rien trouve pour %s (%s)", name, wiki_title)
        finally:
            conn.close()

        return {'ok': True, 'name': name, 'photo': photo_url,
                'summary': summary[:80] if summary else None,
                'wiki_url': found_wiki_url}

    def scrape_all_wikipedia(self, force: bool = False) -> List[Dict]:
        """Scrape Wikipedia pour toutes les personnalites.
        force=True : re-scrape meme si la photo existe deja.
        """
        import time
        personalities = self._get_personalities(enabled_only=False)
        results = []
        for p in personalities:
            if not force and p.get('wiki_photo_url'):
                results.append({'ok': True, 'name': p['name'], 'skipped': True})
                continue
            r = self.scrape_wikipedia(p['id'])
            results.append(r)
            time.sleep(0.5)  # Respecter rate-limit Wikipedia
        return results

    # ──────────────────────────────────────────────────────────────────────
    # CRUD — Personnalités et pays
    # ──────────────────────────────────────────────────────────────────────

    def add_country(self, code: str, label: str, flag: str = '', lang: str = '') -> bool:
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO pm_countries (code, label, flag, lang)
                VALUES (?, ?, ?, ?)
                ON CONFLICT DO NOTHING
            """, (code.upper(), label, flag, lang))
            conn.commit()
            return True
        except Exception as e:
            logger.error("[POLITICO] add_country: %s", e)
            conn.rollback()
            return False
        finally:
            conn.close()

    def add_personality(self, country_code: str, name: str, role: str = '',
                        affiliation: str = '', keywords: Optional[List[str]] = None,
                        wiki_url: str = '', born: str = '') -> Optional[int]:
        if not keywords:
            # Auto-générer : nom complet + nom de famille
            parts = name.split()
            keywords = [name]
            if len(parts) > 1:
                keywords.append(parts[-1])

        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO pm_personalities
                (country_code, name, role, affiliation, keywords, wiki_url, born)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (country_code.upper(), name, role, affiliation,
                  json.dumps(keywords, ensure_ascii=False), wiki_url, born))
            conn.commit()
            cur.execute("SELECT id FROM pm_personalities WHERE name = ? AND country_code = ?",
                        (name, country_code.upper()))
            row = cur.fetchone()
            return row[0] if row else None
        except Exception as e:
            logger.error("[POLITICO] add_personality: %s", e)
            conn.rollback()
            return None
        finally:
            conn.close()

    def update_personality(self, personality_id: int, **kwargs) -> bool:
        allowed = ['name', 'role', 'affiliation', 'keywords', 'wiki_url',
                    'wiki_summary', 'wiki_photo_url', 'born', 'enabled']
        updates = []
        params = []
        for k, v in kwargs.items():
            if k in allowed:
                if k == 'keywords' and isinstance(v, list):
                    v = json.dumps(v, ensure_ascii=False)
                updates.append(f"{k} = ?")
                params.append(v)
        if not updates:
            return False
        params.append(personality_id)
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"UPDATE pm_personalities SET {', '.join(updates)} WHERE id = ?",
                        tuple(params))
            conn.commit()
            return True
        except Exception as e:
            logger.error("[POLITICO] update_personality: %s", e)
            conn.rollback()
            return False
        finally:
            conn.close()

    def delete_personality(self, personality_id: int) -> bool:
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("DELETE FROM pm_personality_mentions WHERE personality_id = ?",
                        (personality_id,))
            cur.execute("DELETE FROM pm_daily_aggregates WHERE personality_id = ?",
                        (personality_id,))
            cur.execute("DELETE FROM pm_personalities WHERE id = ?",
                        (personality_id,))
            conn.commit()
            return True
        except Exception as e:
            logger.error("[POLITICO] delete_personality: %s", e)
            conn.rollback()
            return False
        finally:
            conn.close()

    # ──────────────────────────────────────────────────────────────────────
    # Flux RSS — configuration NAT/INT
    # ──────────────────────────────────────────────────────────────────────

    def get_rss_feeds(self, country_code: str = '') -> List[Dict]:
        """Retourne tous les flux RSS avec leur country actuel.
        Si country_code fourni, marque is_nat=True pour ceux dont country == country_code."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, name, url, category, language, country, enabled
                FROM rss_feeds
                ORDER BY name
            """)
            rows = cur.fetchall()
            feeds = []
            cc = country_code.upper() if country_code else ''
            from Flask.lib.blocs import feed_key
            bloc_map, feed_blocs = self._bloc_ref() if cc else ({}, {})
            members = bloc_map.get(cc, set())
            for r in rows:
                feed_country = (r[5] or '').upper()
                feed_bloc = (feed_blocs.get(feed_key(r[2])) or '').upper()
                feeds.append({
                    'id': r[0],
                    'name': r[1] or '',
                    'url': r[2] or '',
                    'category': r[3] or '',
                    'language': r[4] or '',
                    'country': r[5] or '',
                    'active': bool(r[6]) if r[6] is not None else True,
                    # bloc (EU) : national si le pays du flux en est membre, déduit et non coché à la main
                    'is_nat': bool(cc and (feed_country == cc or feed_country in members or feed_bloc == cc)),
                    'derived': cc in bloc_map,
                    'bloc': feed_bloc or None,
                })
            return feeds
        except Exception as e:
            logger.error("[POLITICO] get_rss_feeds: %s", e)
            return []
        finally:
            conn.close()

    def set_feed_country(self, feed_id: int, country_code: Optional[str]) -> bool:
        """Met à jour le champ country d'un flux RSS.
        country_code=None ou '' → remet à NULL (international)."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            val = country_code.upper().strip() if country_code else None
            cur.execute("UPDATE rss_feeds SET country = ? WHERE id = ?", (val, feed_id))
            conn.commit()
            logger.info("[POLITICO] Feed %d → country=%s", feed_id, val)
            return True
        except Exception as e:
            logger.error("[POLITICO] set_feed_country: %s", e)
            conn.rollback()
            return False
        finally:
            conn.close()

    def set_feeds_country_bulk(self, feed_ids: List[int], country_code: str) -> int:
        """Marque un lot de flux comme NAT pour un pays donné.
        Les flux NON présents dans feed_ids qui avaient ce country sont remis à NULL.
        Un bloc (EU) ne s'écrit jamais dans les flux : la colonne porte le pays de l'édition, et la presse nationale
        d'un bloc se déduit de ses pays membres (ValueError)."""
        if (country_code or '').strip().upper() in self._bloc_map():
            raise ValueError(f"{country_code} est un bloc : sa presse nationale se déduit du pays de chaque flux "
                             "(configuration des flux RSS)")
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cc = country_code.upper().strip()
            # 1) Remettre à NULL tous les flux qui étaient marqués pour ce pays
            cur.execute("UPDATE rss_feeds SET country = NULL WHERE country = ?", (cc,))
            # 2) Marquer les flux sélectionnés
            updated = 0
            for fid in feed_ids:
                cur.execute("UPDATE rss_feeds SET country = ? WHERE id = ?", (cc, fid))
                updated += 1
            conn.commit()
            logger.info("[POLITICO] Bulk set %d feeds → country=%s", updated, cc)
            return updated
        except Exception as e:
            logger.error("[POLITICO] set_feeds_country_bulk: %s", e)
            conn.rollback()
            return 0
        finally:
            conn.close()

    def delete_country(self, code: str) -> bool:
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            # Supprimer toutes les mentions et agrégats des personnalités du pays
            cur.execute("""
                DELETE FROM pm_personality_mentions
                WHERE personality_id IN (SELECT id FROM pm_personalities WHERE country_code = ?)
            """, (code.upper(),))
            cur.execute("""
                DELETE FROM pm_daily_aggregates
                WHERE personality_id IN (SELECT id FROM pm_personalities WHERE country_code = ?)
            """, (code.upper(),))
            cur.execute("DELETE FROM pm_personalities WHERE country_code = ?", (code.upper(),))
            cur.execute("DELETE FROM pm_countries WHERE code = ?", (code.upper(),))
            conn.commit()
            return True
        except Exception as e:
            logger.error("[POLITICO] delete_country: %s", e)
            conn.rollback()
            return False
        finally:
            conn.close()
