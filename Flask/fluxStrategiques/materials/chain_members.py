"""
Membres des chaînes sectorielles (décisions de l'auteur du 11/11/2026, addenda 106 et 107) : la référence statique,
datée et sourcée, de la chaîne qu'une société sert, pour les vagues sectorielles (Flask/modules/tradebot/market_wave.py).

Règle de l'auteur : une chaîne retient les transformateurs et les utilisateurs finaux (ils apportent une valeur ajoutée
technologique par leurs moyens de production, inconnue des extracteurs et des raffineurs) et les fonds sectoriels ; les
producteurs et raffineurs suivent la vague de leur métal. Toute la liste est gardée ; la part de l'activité liée à la
chaîne est publiée, jamais un seuil d'exclusion (décision de l'auteur : une part peut évoluer).

Pourquoi une table à part : `actors_criticality.ACTORS_CRITICALITY` rattache une société à un matériau, jamais à un
usage. Appliquée mécaniquement, la règle y faisait entrer câbles (Nexans, Prysmian), solaire (LONGi, Tongwei, First
Solar), chimie (Honeywell, Solvay), ATI et EDF, et laissait dehors les puces RF (Qualcomm, Skyworks) : fausse
indication (règle 8, constat du 11/11/2026).

Chaque part est une valeur statique : exercice, base de calcul, source et qualité de la source (`primaire` : la
déclaration de la société ; `secondaire` : un résumé ou un communiqué repris). `share` absent (None) : non publié ici,
pas zéro ni cent. Une part notée `calcul` est le rapport de deux montants publiés, fait ici.
"""

from typing import Dict, List, Optional

_SEC = 'https://www.sec.gov/Archives/edgar/data'

CHAIN_MEMBERS: Dict[str, Dict[str, dict]] = {
    'semi': {
        # ── Fonds sectoriels ─────────────────────────────────────────────────────────────────────────────────────
        'SOXX': {'name': 'iShares Semiconductor ETF', 'role': 'fonds sectoriel', 'share': None},
        'SMH': {'name': 'VanEck Semiconductor ETF', 'role': 'fonds sectoriel', 'share': None},
        # ── Fabrication et transformation (activité entière de semi-conducteurs ; rapport annuel à joindre) ────────────
        'TSM': {'name': 'TSMC', 'role': 'fonderie', 'share': None},
        'GFS': {'name': 'GlobalFoundries', 'role': 'fonderie', 'share': None},
        'INTC': {'name': 'Intel', 'role': 'fabricant intégré', 'share': None},
        'NVDA': {'name': 'Nvidia', 'role': 'conception de puces (GPU)', 'share': None},
        'AMD': {'name': 'AMD', 'role': 'conception de puces', 'share': None},
        'ASML': {'name': 'ASML', 'role': 'machines de lithographie', 'share': None},
        'WOLF': {'name': 'Wolfspeed', 'role': 'composants SiC et GaN', 'share': None,
                 # Sortie du chapitre 11 le 29/09/2025, même ticker : anciennes actions annulées, nouvelles émises (forte
                 # dilution). Toute mesure coupe la série à cette date (décision de l'auteur du 11/11/2026).
                 'series_break': '2025-09-29',
                 'source': 'https://www.nasdaq.com/press-release/wolfspeed-successfully-completes-financial-'
                           'restructuring-emerges-financially-stronger', 'quality': 'secondaire'},
        'QRVO': {'name': 'Qorvo', 'role': 'puces radiofréquence (GaAs)', 'share': None,
                 # Fusion avec Skyworks annoncée le 28/10/2025, clôture prévue début 2027 : QRVO disparaîtra au profit
                 # de SWKS à la clôture (date à surveiller)
                 'event': {'kind': 'fusion', 'with': 'SWKS', 'announced': '2025-10-28', 'expected_close': 'début 2027'},
                 'source': 'https://www.qorvo.com/about/news-events/news-releases/2025/skyworks-and-qorvo-to-combine-'
                           'to-create-22-billion-us-based-leader', 'quality': 'primaire'},
        'SWKS': {'name': 'Skyworks Solutions', 'role': 'puces radiofréquence (GaAs)', 'share': None,
                 'event': {'kind': 'fusion', 'with': 'QRVO', 'announced': '2025-10-28', 'expected_close': 'début 2027'}},
        'AXTI': {'name': 'AXT', 'role': 'substrats InP, GaAs, Ge', 'share': None,
                 # Dans la table des acteurs, AXT est « raffineur » du gallium (ses coentreprises chinoises purifient le
                 # gallium) : juste pour le matériau ; son métier de la chaîne est la transformation (substrats)
                 'note': 'raffineur du gallium dans la table des acteurs ; substrats dans la chaîne'},
        # ── Activités mixtes : part publiée ────────────────────────────────────────────────────────────────────────
        'AMAT': {'name': 'Applied Materials', 'role': 'équipements de fabrication', 'share': 0.96,
                 'basis': 'calcul : Semiconductor Systems (20 798 M$) + Applied Global Services (6 385 M$) / chiffre '
                          "d'affaires (28 368 M$) ; écrans hors chaîne", 'period': 'exercice clos le 26/10/2025',
                 'source': f'{_SEC}/6951/000162828025056742/amat-20251026.htm', 'quality': 'secondaire'},
        'QCOM': {'name': 'Qualcomm', 'role': 'puces radiofréquence et modems', 'share': 0.87,
                 'basis': "calcul : QCT (38 367 M$) / chiffre d'affaires (44,3 Md$) ; le reste en licences (QTL)",
                 'period': 'exercice clos le 28/09/2025',
                 'source': f'{_SEC}/804328/000080432825000085/qcom-20250928.htm', 'quality': 'secondaire'},
        '4063.T': {'name': 'Shin-Etsu Chemical', 'role': 'plaquettes de silicium', 'share': 0.37,
                   'basis': "calcul : matériaux électroniques (939 Md¥) / chiffre d'affaires (2 561 Md¥) ; nom du "
                            'segment à confirmer dans le rapport intégré', 'period': 'exercice clos le 31/03/2025',
                   'source': 'https://uk.marketscreener.com/quote/stock/SHIN-ETSU-CHEMICAL-CO-LTD-6491197/company/',
                   'quality': 'secondaire'},
        'COHR': {'name': 'Coherent', 'role': 'photonique des centres de données, substrats composés', 'share': 0.59,
                 'basis': "calcul : Networking (3,42 Md$) / chiffre d'affaires (5,81 Md$) ; segments réorganisés au "
                          '01/07/2025 (Datacenter and Communications, Industrial)', 'period': 'exercice clos le 30/06/2025',
                 'source': 'https://www.panabee.com/news/coherent-earnings-2025-annual', 'quality': 'secondaire'},
        # ── Utilisateurs finaux : la puce au cœur du produit (décision de l'auteur : Apple, Amazon, Alphabet) ─────────
        'AAPL': {'name': 'Apple', 'role': 'utilisateur final (appareils)', 'share': 0.74,
                 'basis': "calcul : produits (307,0 Md$) / chiffre d'affaires (416,2 Md$)",
                 'period': 'exercice clos le 27/09/2025',
                 'source': f'{_SEC}/320193/000032019325000079/aapl-20250927.htm', 'quality': 'primaire'},
        'AMZN': {'name': 'Amazon', 'role': 'utilisateur final (centres de données, AWS)', 'share': 0.18,
                 'share_operating_income': 0.57,
                 'basis': "calcul : AWS (128,7 Md$) / chiffre d'affaires (716,9 Md$) ; résultat d'exploitation AWS "
                          '(45,6 Md$) / total (80,0 Md$)', 'period': 'exercice 2025',
                 'source': 'https://www.businesswire.com/news/home/20260204777163/en/Amazon.com-Announces-Fourth-'
                           'Quarter-Results', 'quality': 'primaire'},
        'GOOGL': {'name': 'Alphabet', 'role': 'utilisateur final (centres de données, Google Cloud)', 'share': 0.146,
                  'share_operating_income': 0.108,
                  'basis': "calcul : Google Cloud (≈ 58,7 Md$) / chiffre d'affaires (402,8 Md$) ; résultat "
                           "d'exploitation du cloud (13,9 Md$) / total (≈ 129,0 Md$) ; part faible, gardée (décision de "
                           "l'auteur : elle peut évoluer avec les investissements)", 'period': 'exercice 2025',
                  'source': 'https://www.panabee.com/news/google-earnings-2025-annual', 'quality': 'secondaire'},
    },
}


def members(sector: str) -> List[str]:
    """Tickers de la chaîne d'un secteur (liste vide pour un secteur sans référence)."""
    return sorted(CHAIN_MEMBERS.get(sector, {}))


def member(sector: str, ticker: str) -> Optional[dict]:
    return CHAIN_MEMBERS.get(sector, {}).get(ticker)


def series_break(sector: str, ticker: str) -> Optional[str]:
    """Date de rupture de la série d'un membre (actions annulées et réémises) : une mesure n'enjambe pas cette date."""
    return (member(sector, ticker) or {}).get('series_break')
