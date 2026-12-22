"""
Sujets du réseau OSoME (menu « Général / Géopolitique / Économie / Sécurité »
du dashboard).

La table `social_propagation` n'a pas de colonne sujet : le filtrage se fait sur
le texte des posts (titre + contenu) avec les mots-clés des thèmes de la
plateforme (table `themes` / `theme_keywords_weighted`), complétés par une liste
de secours fixe pour que le filtre fonctionne même si les thèmes sont absents.
Un sujet inconnu (hors menu) est traité comme un mot-clé libre.
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional

GENERAL = 'general'

# Sujet du menu → identifiants de thèmes de la plateforme dont on reprend les mots-clés
TOPIC_THEME_IDS = {
    'geopolitique': ['Middle-East', 'china', 'tensions_USA', 'sent_EUROPE', 'migration'],
    'economie': ['trade_war', 'energy_transition', 'rare_earth', 'semiconductor', 'food_water'],
    'securite': ['conflict_security', 'cyber_info', 'nuclear'],
}

# Libellés alternatifs acceptés pour les sujets du menu
_ALIASES = {
    'geopolitics': 'geopolitique', 'geopolitical': 'geopolitique', 'geopolitica': 'geopolitique',
    'economy': 'economie', 'economic': 'economie', 'economia': 'economie',
    'security': 'securite', 'securidad': 'securite',
    'all': GENERAL, 'tous': GENERAL, '': GENERAL,
}

# Mots-clés de secours. Un « * » final = préfixe (pas de borne de mot à droite).
_FALLBACK_KEYWORDS = {
    'geopolitique': [
        'geopolit*', 'diplomat*', 'sanction*', 'treaty', 'traité*', 'summit', 'sommet', 'nato', 'otan',
        'united nations', 'onu', 'ukrain*', 'russia*', 'russie', 'china', 'chine', 'taiwan', 'iran*',
        'israel*', 'israël', 'gaza', 'middle east', 'moyen-orient', 'sovereignty', 'souveraineté',
        'election*', 'élection*', 'embargo', 'brics', 'kremlin', 'pentagon', 'white house', 'maison blanche',
        'refugee*', 'réfugié*', 'migrant*',
    ],
    'economie': [
        'economy', 'économie', 'economic*', 'économique*', 'inflation', 'gdp', 'pib', 'recession',
        'récession', 'central bank', 'banque centrale', 'interest rate', "taux d'intérêt", 'tariff*',
        'droits de douane', 'trade war', 'guerre commerciale', 'oil', 'pétrole', 'natural gas', 'gaz',
        'market*', 'marché*', 'stock*', 'bourse', 'currency', 'devise*', 'dollar*', 'euro', 'supply chain',
        "chaîne d'approvisionnement", 'debt', 'dette', 'imf', 'fmi', 'opec', 'opep', 'semiconductor*',
        'semi-conducteur*', 'rare earth*', 'terres rares', 'bitcoin', 'crypto*',
    ],
    'securite': [
        'security', 'sécurité', 'military', 'militaire*', 'army', 'armée', 'missile*', 'nuclear', 'nucléaire',
        'cyber*', 'hack*', 'ransomware', 'terror*', 'attack*', 'attaque*', 'war', 'guerre', 'drone*',
        'troops', 'troupes', 'defense', 'defence', 'défense', 'weapon*', 'arme*', 'espionage', 'espionnage',
        'bomb*', 'strike*', 'frappe*', 'airstrike*', 'conflict*', 'conflit*', 'intelligence service*',
    ],
}

_MIN_KEYWORD_WEIGHT = 1.0   # on écarte les mots-clés de thème trop génériques


def _strip_accents(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')


def normalize_topic(topic: Optional[str]) -> str:
    """'Géopolitique' → 'geopolitique', 'ALL' → 'general'. Inconnu → texte normalisé (mot-clé libre)."""
    t = _strip_accents(str(topic or '')).strip().lower()[:40]
    return _ALIASES.get(t, t) or GENERAL


def is_menu_topic(topic: str) -> bool:
    return topic in TOPIC_THEME_IDS


def match_free_keyword(text: str, keyword: str) -> bool:
    """Sujet hors menu : le texte contient le mot (ou le préfixe) demandé."""
    pattern = compile_keywords([keyword + '*'])
    return bool(pattern and text and pattern.search(_strip_accents(text)))


def _keyword_regex_part(keyword: str) -> str:
    kw = _strip_accents(keyword).strip().lower()
    if not kw:
        return ''
    prefix = kw.endswith('*')
    kw = kw.rstrip('*').strip()
    if not kw:
        return ''
    part = re.escape(kw)
    return part if prefix else part + r'(?!\w)'


def compile_keywords(keywords: List[str]) -> Optional['re.Pattern']:
    """Un seul motif pour une liste de mots-clés (insensible à la casse et aux accents,
    borne de mot à gauche). Le texte doit être passé par `_strip_accents` avant recherche."""
    parts = [p for p in (_keyword_regex_part(k) for k in keywords) if p]
    if not parts:
        return None
    return re.compile(r'(?<!\w)(?:' + '|'.join(parts) + ')', re.IGNORECASE)


def build_topic_matchers(themes_weighted: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, 're.Pattern']:
    """{sujet: motif}. Mots-clés des thèmes de la plateforme + liste de secours."""
    themes_weighted = themes_weighted or {}
    matchers = {}
    for topic, theme_ids in TOPIC_THEME_IDS.items():
        keywords = list(_FALLBACK_KEYWORDS[topic])
        for theme_id in theme_ids:
            for kw in (themes_weighted.get(theme_id) or {}).get('keywords', []):
                if (kw.get('weight') or 1.0) >= _MIN_KEYWORD_WEIGHT and kw.get('word'):
                    keywords.append(kw['word'])
        pattern = compile_keywords(keywords)
        if pattern:
            matchers[topic] = pattern
    return matchers


def match_topics(text: str, matchers: Dict[str, 're.Pattern']) -> List[str]:
    """Sujets du menu auxquels appartient un texte (insensible aux accents)."""
    if not text:
        return []
    text = _strip_accents(text)
    return [topic for topic, pattern in matchers.items() if pattern.search(text)]
