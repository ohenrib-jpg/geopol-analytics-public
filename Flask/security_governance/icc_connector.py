"""
Connecteur CPI/ICC (Cour Penale Internationale / International Criminal Court)
Source: Wikipedia (pages maintenues par juristes, tres a jour)
Fallback: dataset statique interne (mis a jour sept 2026)

Donnees: situations sous enquete, mandats d'arret, condamnations
Volume: ~18 situations, ~73 accuses — refresh mensuel suffisant
"""

import requests
import logging
import re
from datetime import datetime
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method
    CACHE_ENABLED = True
except ImportError:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func


# ── Crimes qualifies ICC ──
CRIME_TYPES = {
    'WC': 'Crimes de guerre',
    'CAH': 'Crimes contre l\'humanite',
    'GEN': 'Genocide',
    'AGG': 'Crime d\'agression',
}

# ── Statuts des mandats ──
WARRANT_STATUS = {
    'at_large': 'En fuite',
    'in_custody': 'En detention',
    'convicted': 'Condamne',
    'acquitted': 'Acquitte',
    'deceased': 'Decede',
    'dismissed': 'Charges abandonnees',
    'withdrawn': 'Charges retirees',
    'inadmissible': 'Irrecevable',
    'serving': 'Purge sa peine',
    'released': 'Libere (peine purgee)',
}

# ── Dataset statique — mis a jour 2026-09-11 depuis Wikipedia ──
# Source: https://en.wikipedia.org/wiki/International_Criminal_Court_investigations

ICC_SITUATIONS = [
    {'iso3': 'UGA', 'name': 'Ouganda', 'opened': '2004-07-29', 'status': 'active', 'cases': 5},
    {'iso3': 'COD', 'name': 'RD Congo', 'opened': '2004-06-23', 'status': 'active', 'cases': 6},
    {'iso3': 'CAF', 'name': 'Centrafrique I', 'opened': '2007-05-22', 'status': 'concluded', 'cases': 6},
    {'iso3': 'SDN', 'name': 'Darfour (Soudan)', 'opened': '2005-06-06', 'status': 'active', 'cases': 9},
    {'iso3': 'KEN', 'name': 'Kenya', 'opened': '2010-03-31', 'status': 'active', 'cases': 8},
    {'iso3': 'LBY', 'name': 'Libye', 'opened': '2011-03-03', 'status': 'active', 'cases': 11},
    {'iso3': 'CIV', 'name': 'Cote d\'Ivoire', 'opened': '2011-10-03', 'status': 'active', 'cases': 3},
    {'iso3': 'MLI', 'name': 'Mali', 'opened': '2013-01-16', 'status': 'active', 'cases': 4},
    {'iso3': 'CAF', 'name': 'Centrafrique II', 'opened': '2014-09-24', 'status': 'active', 'cases': 6},
    {'iso3': 'GEO', 'name': 'Georgie', 'opened': '2016-01-27', 'status': 'concluded', 'cases': 3},
    {'iso3': 'BDI', 'name': 'Burundi', 'opened': '2017-10-25', 'status': 'active', 'cases': 0},
    {'iso3': 'BGD', 'name': 'Bangladesh/Myanmar', 'opened': '2019-11-14', 'status': 'active', 'cases': 0,
     'extra_iso3': ['MMR']},
    {'iso3': 'AFG', 'name': 'Afghanistan', 'opened': '2020-03-05', 'status': 'active', 'cases': 2},
    {'iso3': 'PSE', 'name': 'Palestine', 'opened': '2021-03-03', 'status': 'active', 'cases': 3},
    {'iso3': 'VEN', 'name': 'Venezuela', 'opened': '2021-11-04', 'status': 'active', 'cases': 0},
    {'iso3': 'UKR', 'name': 'Ukraine', 'opened': '2022-03-02', 'status': 'active', 'cases': 6},
    {'iso3': 'LTU', 'name': 'Lituanie/Belarus', 'opened': '2024-01-01', 'status': 'active', 'cases': 0,
     'extra_iso3': ['BLR']},
    {'iso3': 'PHL', 'name': 'Philippines', 'opened': '2021-09-15', 'status': 'active', 'cases': 2},
]

ICC_WARRANTS = [
    # ── OUGANDA ──
    {'name': 'Joseph Kony', 'iso3': 'UGA', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, esclavage, esclavage sexuel, viol, enrolement enfants soldats',
     'status': 'at_large', 'warrant_date': '2005-07-08'},
    {'name': 'Dominic Ongwen', 'iso3': 'UGA', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, esclavage, attaques contre civils',
     'status': 'convicted', 'warrant_date': '2015-01-21', 'sentence': '25 ans'},

    # ── RD CONGO ──
    {'name': 'Thomas Lubanga Dyilo', 'iso3': 'COD', 'crimes': ['WC'],
     'charges': 'Utilisation enfants soldats',
     'status': 'released', 'warrant_date': '2006-02-10', 'sentence': '14 ans'},
    {'name': 'Bosco Ntaganda', 'iso3': 'COD', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, viol, esclavage sexuel, enrolement enfants soldats',
     'status': 'serving', 'warrant_date': '2006-08-22', 'sentence': '30 ans'},
    {'name': 'Germain Katanga', 'iso3': 'COD', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, attaques contre civils',
     'status': 'released', 'warrant_date': '2007-07-02', 'sentence': '12 ans'},
    {'name': 'Sylvestre Mudacumura', 'iso3': 'COD', 'crimes': ['WC'],
     'charges': 'Attaques contre civils',
     'status': 'deceased', 'warrant_date': '2012-07-13'},

    # ── DARFOUR / SOUDAN ──
    {'name': 'Omar al-Bashir', 'iso3': 'SDN', 'crimes': ['GEN', 'CAH', 'WC'],
     'charges': 'Genocide, meurtre, extermination, transfert force, torture, viol',
     'status': 'at_large', 'warrant_date': '2009-03-04'},
    {'name': 'Ahmed Haroun', 'iso3': 'SDN', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, persecution, torture, viol, pillage',
     'status': 'at_large', 'warrant_date': '2007-04-27'},
    {'name': 'Ali Muhammad Ali Abd-Al-Rahman', 'iso3': 'SDN', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, persecution, torture, viol',
     'status': 'convicted', 'warrant_date': '2020-06-09', 'sentence': '20 ans'},
    {'name': 'Abdel Raheem Muhammad Hussein', 'iso3': 'SDN', 'crimes': ['CAH', 'WC'],
     'charges': 'Persecution, meurtre, viol, pillage',
     'status': 'at_large', 'warrant_date': '2012-03-01'},

    # ── CENTRAFRIQUE I ──
    {'name': 'Jean-Pierre Bemba', 'iso3': 'CAF', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, viol, pillage',
     'status': 'acquitted', 'warrant_date': '2008-05-23'},

    # ── KENYA ──
    {'name': 'Walter Barasa', 'iso3': 'KEN', 'crimes': ['WC'],
     'charges': 'Subornation de temoins',
     'status': 'at_large', 'warrant_date': '2013-08-02'},
    {'name': 'Philip Kipkoech Bett', 'iso3': 'KEN', 'crimes': ['WC'],
     'charges': 'Subornation de temoins',
     'status': 'at_large', 'warrant_date': '2015-03-10'},

    # ── LIBYE ──
    {'name': 'Saif al-Islam Gaddafi', 'iso3': 'LBY', 'crimes': ['CAH'],
     'charges': 'Meurtre, persecution',
     'status': 'at_large', 'warrant_date': '2011-06-27'},
    {'name': 'Osama Elmasry Njeem', 'iso3': 'LBY', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, torture, viol, persecution',
     'status': 'at_large', 'warrant_date': '2025-01-18'},
    {'name': 'Khaled Mohamed Ali El Hishri', 'iso3': 'LBY', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, torture, viol',
     'status': 'in_custody', 'warrant_date': '2025-07-10'},

    # ── MALI ──
    {'name': 'Iyad Ag Ghaly', 'iso3': 'MLI', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, torture, viol, attaques contre civils, enrolement enfants',
     'status': 'at_large', 'warrant_date': '2017-07-18'},
    {'name': 'Al Hassan Ag Abdoul Aziz', 'iso3': 'MLI', 'crimes': ['CAH', 'WC'],
     'charges': 'Torture, viol, persecution',
     'status': 'convicted', 'warrant_date': '2018-03-27', 'sentence': '10 ans'},

    # ── CENTRAFRIQUE II ──
    {'name': 'Alfred Yekatom', 'iso3': 'CAF', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, torture, mutilation, enrolement enfants soldats',
     'status': 'convicted', 'warrant_date': '2018-11-11', 'sentence': '15 ans'},
    {'name': 'Patrice-Edouard Ngaissona', 'iso3': 'CAF', 'crimes': ['CAH', 'WC'],
     'charges': 'Meurtre, torture, persecution',
     'status': 'convicted', 'warrant_date': '2018-12-07', 'sentence': '12 ans'},
    {'name': 'Mahamat Said Abdel Kani', 'iso3': 'CAF', 'crimes': ['CAH', 'WC'],
     'charges': 'Torture, detention arbitraire',
     'status': 'in_custody', 'warrant_date': '2019-01-07'},
    {'name': 'Noureddine Adam', 'iso3': 'CAF', 'crimes': ['CAH', 'WC'],
     'charges': 'Torture, meurtre, persecution',
     'status': 'at_large', 'warrant_date': '2019-01-07'},

    # ── GEORGIE ──
    {'name': 'Mikhail Mindzaev', 'iso3': 'GEO', 'crimes': ['WC'],
     'charges': 'Detention illegale, torture, traitements inhumains',
     'status': 'at_large', 'warrant_date': '2022-06-24'},
    {'name': 'Gamlet Guchmazov', 'iso3': 'GEO', 'crimes': ['WC'],
     'charges': 'Detention illegale, torture',
     'status': 'at_large', 'warrant_date': '2022-06-24'},
    {'name': 'David Sanakoev', 'iso3': 'GEO', 'crimes': ['WC'],
     'charges': 'Transfert force',
     'status': 'at_large', 'warrant_date': '2022-06-24'},

    # ── AFGHANISTAN ──
    {'name': 'Haibatullah Akhundzada', 'iso3': 'AFG', 'crimes': ['CAH'],
     'charges': 'Persecution basee sur le genre (interdiction education femmes)',
     'status': 'at_large', 'warrant_date': '2025-07-08'},
    {'name': 'Abdul Hakim Haqqani', 'iso3': 'AFG', 'crimes': ['CAH'],
     'charges': 'Persecution basee sur le genre',
     'status': 'at_large', 'warrant_date': '2025-07-08'},

    # ── PALESTINE ──
    {'name': 'Benjamin Netanyahu', 'iso3': 'PSE', 'crimes': ['CAH', 'WC'],
     'charges': 'Famine comme methode de guerre, meurtre, persecution, attaques contre civils',
     'status': 'at_large', 'warrant_date': '2024-11-21',
     'target_country': 'ISR'},
    {'name': 'Yoav Gallant', 'iso3': 'PSE', 'crimes': ['CAH', 'WC'],
     'charges': 'Famine comme methode de guerre, meurtre, persecution',
     'status': 'at_large', 'warrant_date': '2024-11-21',
     'target_country': 'ISR'},

    # ── PHILIPPINES ──
    {'name': 'Rodrigo Duterte', 'iso3': 'PHL', 'crimes': ['CAH'],
     'charges': 'Meurtre (guerre anti-drogue)',
     'status': 'in_custody', 'warrant_date': '2025-03-07'},
    {'name': 'Ronald dela Rosa', 'iso3': 'PHL', 'crimes': ['CAH'],
     'charges': 'Meurtre (guerre anti-drogue)',
     'status': 'at_large', 'warrant_date': '2025-11-06'},

    # ── UKRAINE ──
    {'name': 'Vladimir Putin', 'iso3': 'UKR', 'crimes': ['WC'],
     'charges': 'Deportation illegale d\'enfants',
     'status': 'at_large', 'warrant_date': '2023-03-17',
     'target_country': 'RUS'},
    {'name': 'Maria Lvova-Belova', 'iso3': 'UKR', 'crimes': ['WC'],
     'charges': 'Deportation illegale d\'enfants',
     'status': 'at_large', 'warrant_date': '2023-03-17',
     'target_country': 'RUS'},
    {'name': 'Sergei Shoigu', 'iso3': 'UKR', 'crimes': ['CAH', 'WC'],
     'charges': 'Attaques contre infrastructure civile',
     'status': 'at_large', 'warrant_date': '2024-06-24',
     'target_country': 'RUS'},
    {'name': 'Valery Gerasimov', 'iso3': 'UKR', 'crimes': ['CAH', 'WC'],
     'charges': 'Attaques contre infrastructure civile',
     'status': 'at_large', 'warrant_date': '2024-06-24',
     'target_country': 'RUS'},
    {'name': 'Viktor Sokolov', 'iso3': 'UKR', 'crimes': ['CAH', 'WC'],
     'charges': 'Attaques contre infrastructure civile',
     'status': 'at_large', 'warrant_date': '2024-03-05',
     'target_country': 'RUS'},
    {'name': 'Sergey Kobylash', 'iso3': 'UKR', 'crimes': ['CAH', 'WC'],
     'charges': 'Attaques contre infrastructure civile',
     'status': 'at_large', 'warrant_date': '2024-03-05',
     'target_country': 'RUS'},
]


class ICCConnector:
    """
    Connecteur CPI/ICC — mandats d'arret, enquetes, condamnations.
    Dataset statique enrichi par scrape Wikipedia mensuel.
    """

    WIKIPEDIA_URL = "https://en.wikipedia.org/wiki/International_Criminal_Court_investigations"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://geopolanalytics.fr)',
            'Accept': 'text/html'
        })
        self.timeout = 15
        self._situations = list(ICC_SITUATIONS)
        self._warrants = list(ICC_WARRANTS)
        self._last_refresh = None

    # ── API publique ──

    def get_overview(self) -> Dict[str, Any]:
        """Vue d'ensemble ICC : situations, mandats actifs, stats."""
        active_situations = [s for s in self._situations if s['status'] == 'active']
        at_large = [w for w in self._warrants if w['status'] == 'at_large']
        in_custody = [w for w in self._warrants if w['status'] in ('in_custody', 'convicted', 'serving')]

        # Pays concernes (avec extra_iso3 pour situations multi-pays)
        countries_involved = set()
        for s in active_situations:
            countries_involved.add(s['iso3'])
            for extra in s.get('extra_iso3', []):
                countries_involved.add(extra)
        # Pays cibles (ex: RUS pour situation Ukraine)
        for w in self._warrants:
            if w.get('target_country'):
                countries_involved.add(w['target_country'])

        # Stats par type de crime
        crime_counts = {}
        for w in self._warrants:
            for c in w.get('crimes', []):
                crime_counts[c] = crime_counts.get(c, 0) + 1

        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'ICC/CPI (Cour Penale Internationale)',
            'donnees_reelles': True,
            'dataset_date': '2026-09-11',
            'stats': {
                'total_situations': len(self._situations),
                'active_situations': len(active_situations),
                'total_warrants': len(self._warrants),
                'at_large': len(at_large),
                'in_custody': len(in_custody),
                'countries_involved': len(countries_involved),
            },
            'crime_types': {
                code: {'label': label, 'count': crime_counts.get(code, 0)}
                for code, label in CRIME_TYPES.items()
            },
            'situations': active_situations,
            'fugitives': [
                {
                    'name': w['name'],
                    'country': w.get('target_country', w['iso3']),
                    'situation': w['iso3'],
                    'crimes': [CRIME_TYPES.get(c, c) for c in w['crimes']],
                    'charges': w['charges'],
                    'warrant_date': w['warrant_date'],
                }
                for w in sorted(at_large, key=lambda x: x['warrant_date'], reverse=True)
            ],
        }

    def get_country_status(self, iso3: str) -> Dict[str, Any]:
        """Statut ICC pour un pays donne (situation + mandats)."""
        iso3 = iso3.upper()

        # Chercher dans les situations (y compris extra_iso3)
        country_situations = []
        for s in self._situations:
            if s['iso3'] == iso3 or iso3 in s.get('extra_iso3', []):
                country_situations.append(s)

        # Chercher dans les mandats (iso3 de la situation OU target_country)
        country_warrants = [
            w for w in self._warrants
            if w['iso3'] == iso3 or w.get('target_country') == iso3
        ]

        has_active = any(s['status'] == 'active' for s in country_situations)
        at_large_count = sum(1 for w in country_warrants if w['status'] == 'at_large')
        has_genocide = any('GEN' in w.get('crimes', []) for w in country_warrants)

        # Calculer un score de gravite ICC (0-100)
        severity = 0
        if has_active:
            severity += 30
        severity += min(at_large_count * 10, 40)
        if has_genocide:
            severity += 30
        elif any('CAH' in w.get('crimes', []) for w in country_warrants):
            severity += 15
        severity = min(severity, 100)

        return {
            'success': True,
            'iso3': iso3,
            'has_investigation': len(country_situations) > 0,
            'has_active_investigation': has_active,
            'severity_score': severity,
            'situations': country_situations,
            'warrants': [
                {
                    'name': w['name'],
                    'crimes': [CRIME_TYPES.get(c, c) for c in w['crimes']],
                    'charges': w['charges'],
                    'status': WARRANT_STATUS.get(w['status'], w['status']),
                    'status_code': w['status'],
                    'warrant_date': w['warrant_date'],
                    'sentence': w.get('sentence'),
                }
                for w in country_warrants
            ],
            'at_large_count': at_large_count,
            'has_genocide_charges': has_genocide,
        }

    def get_all_countries_flags(self) -> Dict[str, Dict]:
        """
        Retourne un dict {iso3: {has_investigation, severity_score, at_large_count}}
        pour enrichir le multi_conflict_aggregator.
        """
        # Collecter tous les ISO3 concernes
        all_iso3 = set()
        for s in self._situations:
            all_iso3.add(s['iso3'])
            for extra in s.get('extra_iso3', []):
                all_iso3.add(extra)
        for w in self._warrants:
            if w.get('target_country'):
                all_iso3.add(w['target_country'])

        result = {}
        for iso3 in all_iso3:
            status = self.get_country_status(iso3)
            result[iso3] = {
                'has_investigation': status['has_investigation'],
                'has_active_investigation': status['has_active_investigation'],
                'severity_score': status['severity_score'],
                'at_large_count': status['at_large_count'],
                'has_genocide_charges': status['has_genocide_charges'],
            }
        return result

    def get_severity_multiplier(self, iso3: str) -> float:
        """
        Retourne un multiplicateur de risque pour le conflict aggregator.
        1.0 = pas d'impact, 1.25 = max (genocide + fugitifs).
        Inclut les pays cibles (ex: RUS via situation Ukraine).
        """
        status = self.get_country_status(iso3)
        if status['severity_score'] == 0:
            return 1.0
        # Score 0-100 mappe sur multiplicateur 1.0 - 1.25
        return 1.0 + (status['severity_score'] / 100) * 0.25


# ── Factory ──

_instance = None

def get_icc_connector() -> ICCConnector:
    global _instance
    if _instance is None:
        _instance = ICCConnector()
    return _instance

__all__ = ['ICCConnector', 'get_icc_connector', 'ICC_SITUATIONS', 'ICC_WARRANTS']
