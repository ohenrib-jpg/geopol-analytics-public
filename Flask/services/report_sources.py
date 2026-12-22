"""
Flask/services/report_sources.py
Nature des sources citées par un rapport (décision du 9 octobre 2026, après lecture du premier rapport réel : Reddit et un
média partisan cités pour des tendances structurelles, sans que rien ne le signale au lecteur ni au modèle).

Seules les EXCEPTIONS sont typées ; une source absente du registre est de la presse ordinaire et ne porte aucune étiquette :
  agency        agence de presse (Reuters, AFP, AP…)
  institution   organisme officiel ou intergouvernemental (FMI, BCE, ONU, OTAN…)
  thinktank     centre de recherche ou d'analyse
  trade         presse spécialisée (chaîne logistique, mines, pétrole, cyber…)
  state_media   média d'État ou contrôlé par un gouvernement (TASS, RT, Xinhua…)
  partisan      média ouvertement partisan
  opinion       rubrique d'opinion ou éditoriale d'un média
  social        réseau social, forum
  aggregator    agrégateur (Google Actualités, Flipboard…) : l'éditeur d'origine n'est pas connu

Les chaînes de service public indépendantes dans leur rédaction (BBC, France 24, DW…) et les médias financiers ordinaires restent
de la presse ordinaire. Le classement est éditorial : il se complète ici, dans REGISTRY, sans toucher à autre chose ; la simulation
du corpus (python -m Flask.services.report_corpus) affiche le type de chaque source présente.
"""

import re
import unicodedata
from typing import Dict, Optional, Tuple

# Fragiles = leurs affirmations sont à attribuer à la source, jamais présentées comme des faits établis sans recoupement
FRAGILE = frozenset({'state_media', 'partisan', 'opinion', 'social', 'aggregator'})

# (type, fragments du nom de la source ou de l'hôte du flux, sans accent, en minuscules). Premier type qui correspond.
REGISTRY: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ('social', ('reddit', 'r/', 'telegram', 'twitter', 'x.com', 'mastodon', 'bluesky', 'youtube', 'facebook', 'tiktok', '4chan',
                'weibo', 'vk.com')),
    ('aggregator', ('google news', 'google actus', 'google actualites', 'flipboard', 'feedly', 'newsnow', 'news.google', 'msn.com',
                    'yahoo news', 'apple news')),
    ('state_media', ('tass', 'rt news', 'rt.com', 'russia today', 'sputnik', 'ria novosti', 'xinhua', 'cgtn', 'global times',
                     'china daily', "people's daily", 'people daily', 'press tv', 'irib', 'kcna', 'prensa latina', 'telesur',
                     'al-manar', 'almanar', 'sana.sy', 'belta')),
    ('partisan', ('breitbart', 'zerohedge', 'zero hedge', 'epoch times', 'infowars', 'daily wire', 'gateway pundit', 'newsmax',
                  'oann', 'the federalist', 'daily kos', 'raw story')),
    ('opinion', ('opinion', 'editorial', 'op-ed', 'oped', 'tribune libre', 'chronique', 'commentary')),
    ('agency', ('reuters', 'associated press', 'ap news', 'afp', 'agence france', 'dpa', 'efe', 'ansa', 'kyodo', 'press association')),
    ('institution', ('imf', 'fmi', 'world bank', 'banque mondiale', 'oecd', 'ocde', 'european commission', 'commission europeenne',
                     'ecb', 'bce', 'federal reserve', 'bis.org', 'un news', 'nations unies', 'united nations', 'nato', 'otan',
                     'who.int', 'wto', 'omc', 'eurostat', 'insee', 'ministere', 'ministry', 'white house', 'maison blanche',
                     'state department', 'pentagon', 'elysee')),
    ('thinktank', ('chatham house', 'csis', 'ifri', 'rand corporation', 'brookings', 'carnegie', 'iiss', 'crisis group',
                   'atlantic council', 'lowy', 'ecfr', 'iris-france', 'fondation pour la recherche', 'cfr.org', 'cepa',
                   'bruegel', 'peterson institute', 'hudson institute')),
    ('trade', ('supplychainbrain', 'supply chain', 'mining weekly', 'miningweekly', 'oil price', 'oilprice', 'forex factory',
               'atlas des actus cyber', 'bleepingcomputer', 'the record', 'defense news', 'janes', 'breaking defense',
               'maritime executive', 'lloyd', 'freightwaves', 'argus', 'platts')),
)

# Catégories de flux saisies par l'administrateur qui valent type (les autres — économie, international… — sont des thèmes)
CATEGORY_TYPES = {'social': 'social', 'thinktank': 'thinktank', 'institution': 'institution'}


def _fold(text) -> str:
    text = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


_compiled: Optional[list] = None


def _rules():
    global _compiled
    if _compiled is None:
        rules = []
        for kind, fragments in REGISTRY:
            parts = []
            for frag in fragments:
                f = re.escape(_fold(frag))
                # les fragments courts (≤ 4 caractères) sont des mots entiers : « ap », « imf » ne se déclenchent pas dans « capital » ;
                # un fragment qui finit par un signe (« r/ ») est un préfixe : « r/CredibleDefense »
                whole = len(frag) <= 4 and frag[-1].isalnum()
                parts.append(rf'(?<![a-z0-9]){f}(?![a-z0-9])' if whole else rf'(?<![a-z0-9]){f}')
            rules.append((kind, re.compile('|'.join(parts))))
        _compiled = rules
    return _compiled


def classify_source(name: str = '', feed_url: str = '', category: str = '') -> str:
    """Type de la source ('' = presse ordinaire). Nom du flux et hôte de son adresse d'abord, catégorie du flux ensuite."""
    host = ''
    if feed_url:
        m = re.match(r'^[a-z][a-z0-9+.-]*://([^/:?#]+)', str(feed_url).lower())
        host = m.group(1).replace('www.', '') if m else ''
    haystack = f'{_fold(name)} {host}'
    for kind, rx in _rules():
        if rx.search(haystack):
            return kind
    return CATEGORY_TYPES.get(_fold(category).strip(), '')


def is_fragile(source_type: str) -> bool:
    return source_type in FRAGILE


def type_label(source_type: str, lang: str = 'fr') -> str:
    """Étiquette courte d'un type, dans la langue du rapport ('' si presse ordinaire ou type inconnu)."""
    pair = TYPE_LABELS.get(source_type)
    return pair[0 if (lang or 'en').lower()[:2] == 'fr' else 1] if pair else ''


TYPE_LABELS: Dict[str, Tuple[str, str]] = {
    'agency': ('agence de presse', 'news agency'),
    'institution': ('institution', 'institution'),
    'thinktank': ('think tank', 'think tank'),
    'trade': ('presse spécialisée', 'specialist press'),
    'state_media': ("média d'État", 'state media'),
    'partisan': ('média partisan', 'partisan outlet'),
    'opinion': ('opinion', 'opinion'),
    'social': ('réseau social', 'social media'),
    'aggregator': ('agrégateur', 'aggregator'),
}
