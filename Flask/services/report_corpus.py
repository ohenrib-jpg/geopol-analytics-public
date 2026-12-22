"""
Flask/services/report_corpus.py
Corpus d'articles des rapports IA : sélection par DOMAINE, dédoublonnage, budget de contexte.

Avant (audit rapports, 8 octobre 2026) : le rapport prenait les 300 derniers articles de la base, TOUS thèmes confondus
(sport, culture, santé…), puis n'en transmettait au modèle que 60 (palier « 131 072 jetons ou plus » de
`get_adaptive_params`, y compris pour un modèle à 1 million de jetons). Le bandeau annonçait « 300 articles ».

Maintenant :
  1. fenêtre de temps (48 h économie, 72 h géopolitique) au lieu d'un nombre fixe d'articles ;
  2. PERTINENCE par domaine : thèmes de l'utilisateur rattachés au domaine (`theme_analyses`), catégorie du flux, et lexique
     français/anglais (titre + extrait) ; les articles hors sujet sont écartés ET comptés (on affiche la vérité) ;
  3. DÉDOUBLONNAGE par titre (dépêches reprises par plusieurs sources) : l'histoire est gardée une fois, le nombre de reprises
     devient un signal d'importance ;
  4. BUDGET en caractères selon la fenêtre de contexte du modèle : tous les articles pertinents entrent tant que le budget le
     permet, les extraits raccourcissent avant que des articles ne soient écartés ;
  5. numérotation `[n]` stable et regroupement par axe thématique : le texte envoyé au modèle, l'annexe et le bandeau du rapport
     parlent des mêmes articles.

Module pur (aucun accès base hors `fetch_pool`) : testable sans PostgreSQL.
"""

import heapq
import logging
import math
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

try:
    from Flask.services.report_sources import classify_source, type_label
except ImportError:                                               # exécution depuis le dossier Flask/
    from services.report_sources import classify_source, type_label

logger = logging.getLogger(__name__)

# ── Réglages ─────────────────────────────────────────────────────────────────

POOL_LIMIT = 40_000                # lignes lues au plus dans la fenêtre (garde-fou mémoire) ; au-delà, la troncature est signalée
POOL_CONTENT_CHARS = 1200          # texte lu par article : de quoi classer (1200 car.) et extraire (≤ 800 car.)
MAX_CORPUS_ARTICLES = 400          # plafond dur d'articles envoyés au modèle
AXIS_FLOOR_SHARE = 0.10            # chaque axe garde au moins 10 % du plafond (si assez d'articles) avant le classement général
AXIS_FLOOR_MIN_SCORE = 4.0         # un article en dessous n'occupe pas la part minimale d'un axe (et les articles sans mot du
                                   # lexique, rattachés au domaine par leur seul thème, n'ont pas de part minimale)
STORY_MIN_SHARED = 4               # deux titres ayant 4 radicaux en commun et la moitié du plus court racontent la même histoire
STORY_MIN_SHARE = 0.5
DIVERSITY_DECAY = 0.8              # chaque article déjà retenu sur la même histoire retire 20 % au rang du suivant…
DIVERSITY_MIN_FACTOR = 0.3         # …sans jamais descendre sous 30 % : une grande histoire reste représentée, sans occuper tout le corpus
AGE_BUCKET_HOURS = 12              # tranches d'âge (répartition dans le temps)
AGE_FLOOR_SHARE = 0.35             # chaque tranche d'âge garde au moins 35 % de sa part proportionnelle parmi les pertinents :
                                   # sans cela, quand beaucoup d'articles plafonnent au même score, la fraîcheur départage seule
                                   # et la fenêtre de 48/72 h se réduit aux dernières heures
MIN_RELEVANCE = 2.0                # sous ce score, l'article est hors sujet pour le domaine
THEME_BASE = 2.0                   # un thème du domaine suffit à rendre l'article pertinent
FEED_BONUS = 1.0                   # flux dont la catégorie correspond au domaine
# Points d'un mot du lexique : un mot fort (axe très spécifique) dans le titre suffit seul ; un mot courant seul ne suffit pas
POINTS = {('strong', True): 4.0, ('strong', False): 2.0, ('terms', True): 1.5, ('terms', False): 0.6}   # (type, dans le titre ?)
LEX_CAP = 8.0                      # plafond de la contribution du lexique
DUP_JACCARD = 0.6                  # similarité de titres (Jaccard) à partir de laquelle deux articles sont la même dépêche
DUP_CONTAINED = 0.9                # ou : un titre est contenu à 90 % dans l'autre (≥ 4 mots communs)
MAX_SOURCE_SHARE = 0.15            # un flux ne dépasse pas 15 % du corpus (au moins 8 articles autorisés)
MIN_EXTRACT = 150                  # extrait le plus court avant d'écarter des articles
LINE_OVERHEAD = 150                # caractères de structure par article (référence, source, date, sentiment)

# Heures de fenêtre par domaine : l'économie bouge vite (4 rapports/jour), la géopolitique a plus d'inertie (2/jour)
WINDOW_HOURS = {'eco': 48, 'geo': 72, 'both': 72}


def fold(text) -> str:
    """Minuscules sans accents : base de toute comparaison de textes."""
    if not text:
        return ''
    text = unicodedata.normalize('NFKD', str(text))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return text.lower()


# ── Lexiques par domaine ─────────────────────────────────────────────────────
# Chaque axe : libellés fr/en, mots forts (2 points par occurrence) et mots courants (1 point). Les termes sont écrits sans
# accent ; ≥ 5 lettres = préfixe de mot (« sanction » reconnaît sanctions, sanctionner) ; plus court = mot entier ;
# écritures non latines = sous-chaîne.

LEXICON = {
    'eco': {
        'markets': {
            'fr': 'Marchés financiers et politique monétaire', 'en': 'Financial markets and monetary policy',
            'strong': ['banque centrale', 'central bank', 'taux directeur', 'federal reserve', 'fed', 'bce', 'ecb',
                       'bourse', 'wall street', 'stock market', 'obligataire', 'bond yield', 'treasury yield',
                       'inflation', 'recession', 's&p 500', 'nasdaq', 'cac 40', 'dow jones', 'vix', 'dollar',
                       'rate cut', 'rate hike', 'baisse des taux', 'hausse des taux', 'dette souveraine',
                       'sovereign debt', 'stagflation', 'bitcoin',
                       '经济', '股市', '通胀', 'экономик', 'инфляц', 'اقتصاد', 'تضخم'],
            'terms': ['marche', 'market', 'investisseur', 'investor', 'action', 'equity', 'devise', 'currency', 'forex',
                      'taux', 'dette', 'debt', 'deficit', 'pib', 'gdp', 'croissance', 'growth', 'chomage',
                      'unemployment', 'banque', 'bank', 'crypto', 'finance', 'financ', 'monetaire', 'monetary',
                      'budget', 'impot', 'tax', 'epargne', 'credit', 'faillite', 'bankruptcy'],
        },
        'energy': {
            'fr': 'Énergie et matières premières', 'en': 'Energy and commodities',
            'strong': ['petrole', 'oil price', 'crude', 'brent', 'wti', 'opep', 'opec', 'gaz naturel', 'natural gas',
                       'lng', 'gnl', 'uranium', 'terres rares', 'rare earth', 'lithium', 'cobalt', 'cuivre', 'copper',
                       'matiere premiere', 'commodit', 'metaux', 'precious metal', 'gold price', 'cours de l or',
                       '石油', 'нефть', 'нефти', 'газ', 'نفط', 'غاز'],
            'terms': ['energie', 'energy', 'electricite', 'electricity', 'pipeline', 'gazoduc', 'raffinerie', 'refinery',
                      'charbon', 'coal', 'minerai', 'mining', 'cereale', 'grain', 'wheat', 'engrais', 'fertilizer',
                      'carburant', 'fuel', 'gasoline', 'essence', 'renouvelable', 'renewable', 'nucleaire',
                      'nuclear power', 'centrale'],
        },
        'trade': {
            'fr': 'Commerce, sanctions et chaînes d\'approvisionnement', 'en': 'Trade, sanctions and supply chains',
            'strong': ['sanction', 'embargo', 'tarif douanier', 'tariff', 'droits de douane', 'export control',
                       'controle des exportations', 'restriction a l exportation', 'export restriction', 'supply chain',
                       'chaine d approvisionnement', 'chaines d approvisionnement', 'ormuz', 'hormuz', 'canal de suez',
                       'suez canal', 'mer rouge', 'red sea', 'detroit de malacca', 'malacca', 'bab el-mandeb',
                       'shipping', 'cargo', 'blocus', 'blockade',
                       '制裁', '关税', 'санкци', 'пошлин', 'عقوبات', 'رسوم جمركية'],
            'terms': ['commerce', 'trade', 'export', 'import', 'douane', 'customs', 'logistique', 'logistics', 'port',
                      'fret', 'freight', 'omc', 'wto', 'accord commercial', 'trade deal', 'trade war', 'guerre commerciale',
                      'dependance', 'dependence', 'pénurie', 'penurie', 'shortage', 'maritime', 'tanker', 'petrolier'],
        },
        'industry': {
            'fr': 'Industrie, technologie et souveraineté', 'en': 'Industry, technology and sovereignty',
            'strong': ['semi-conducteur', 'semiconductor', 'semi conducteur', 'puce electronique', 'chip', 'tsmc',
                       'nvidia', 'intelligence artificielle', 'artificial intelligence', 'souverainete',
                       'reindustrialisation', 'sovereignty', 'delocalisation', 'reshoring', 'nearshoring'],
            'terms': ['industrie', 'industry', 'usine', 'factory', 'manufactur', 'technolog', 'startup', 'investissement',
                      'investment', 'fusion', 'acquisition', 'merger', 'resultats', 'earnings', 'entreprise', 'company',
                      'constructeur', 'automobile', 'aeronautique', 'batterie', 'battery', 'robot'],
        },
        'macro': {
            'fr': 'Macroéconomie et gouvernance mondiale', 'en': 'Macroeconomy and global governance',
            'strong': ['fmi', 'imf', 'banque mondiale', 'world bank', 'g20', 'g7', 'brics', 'ocde', 'oecd',
                       'dedollarisation', 'de-dollarization', 'dedollarization', 'world economic outlook'],
            'terms': ['mondial', 'global', 'zone euro', 'eurozone', 'emergent', 'emerging', 'developpement',
                      'development', 'pauvrete', 'poverty', 'dette publique', 'public debt'],
        },
    },
    'geo': {
        'conflicts': {
            'fr': 'Conflits armés et opérations militaires', 'en': 'Armed conflicts and military operations',
            'strong': ['guerre', 'war ', 'offensive', 'frappe', 'airstrike', 'air strike', 'missile', 'drone',
                       'bombardement', 'shelling', 'cessez-le-feu', 'ceasefire', 'invasion', 'troupes', 'troops',
                       'ukraine', 'gaza', 'hamas', 'hezbollah', 'houthi', 'soudan', 'sudan', 'sahel', 'donbass',
                       'kharkiv', 'cisjordanie', 'west bank', 'liban', 'lebanon',
                       '战争', '冲突', 'война', 'войн', 'ракет', 'حرب', 'غارة'],
            'terms': ['militaire', 'military', 'armee', 'army', 'soldat', 'soldier', 'combat', 'attaque', 'attack',
                      'defense', 'defence', 'otan', 'nato', 'arme', 'weapon', 'conflit', 'conflict', 'front',
                      'mercenaire', 'wagner', 'milice', 'militia', 'rebelle', 'rebel', 'insurrection', 'junte',
                      'junta', 'coup d etat', 'coup '],
        },
        'diplomacy': {
            'fr': 'Diplomatie, alliances et sanctions', 'en': 'Diplomacy, alliances and sanctions',
            'strong': ['sommet', 'summit', 'traite', 'treaty', 'negociation', 'negotiation', 'sanction', 'onu',
                       'united nations', 'nations unies', 'conseil de securite', 'security council', 'union europeenne',
                       'european union', 'brics', 'g20', 'g7', 'ambassad', 'diplomat', 'embargo'],
            'terms': ['alliance', 'accord', 'agreement', 'election', 'gouvernement', 'government', 'president',
                      'premier ministre', 'prime minister', 'ministre des affaires', 'foreign minister', 'parlement',
                      'parliament', 'vote', 'resolution', 'visite officielle', 'state visit', 'tension', 'crise',
                      'crisis', 'relations bilaterales', 'bilateral', 'taiwan', 'coree', 'korea', 'cachemire',
                      'kashmir', 'caucase', 'balkans'],
        },
        'strategic': {
            'fr': 'Nucléaire, défense et rapports de force', 'en': 'Nuclear, defence and balance of power',
            'strong': ['nucleaire', 'nuclear', 'ogive', 'warhead', 'dissuasion', 'deterrence', 'iran', 'coree du nord',
                       'north korea', 'taiwan', 'mer de chine', 'south china sea', 'indo-pacifique', 'indo-pacific',
                       'budget de la defense', 'defense budget', 'defence budget', 'armement', 'rearmament',
                       'rearmement', 'porte-avions', 'aircraft carrier', 'sous-marin', 'submarine', 'hypersonic',
                       'hypersonique', 'aukus', 'quad'],
            'terms': ['strateg', 'puissance', 'hegemon', 'chine', 'china', 'russie', 'russia', 'etats-unis',
                      'united states', 'pentagone', 'pentagon', 'kremlin', 'pekin', 'beijing', 'washington', 'moscou',
                      'moscow', 'teheran', 'tehran', 'espace', 'militarisation'],
        },
        'cyber': {
            'fr': 'Cyber et menaces hybrides', 'en': 'Cyber and hybrid threats',
            'strong': ['cyberattaque', 'cyberattack', 'cyber attack', 'ransomware', 'rancongiciel', 'piratage',
                       'hacker', 'vulnerabilite', 'vulnerability', 'cve', 'zero-day', 'zero day', 'apt',
                       'espionnage', 'espionage', 'desinformation', 'disinformation', 'ingerence', 'interference',
                       'cyberespionnage', 'cybersecurity', 'cybersecurite', 'sabotage', 'cable sous-marin',
                       'undersea cable', '网络攻击', 'кибер', 'هجوم سيبراني'],
            'terms': ['cyber', 'malware', 'fuite de donnees', 'data breach', 'surveillance', 'propagande',
                      'propaganda', 'influence', 'bot ', 'deepfake', 'infrastructure critique',
                      'critical infrastructure'],
        },
        'terrorism': {
            'fr': 'Terrorisme et sécurité intérieure', 'en': 'Terrorism and internal security',
            'strong': ['terroris', 'attentat', 'jihad', 'djihad', 'daech', 'isis', 'al-qaida', 'al qaeda', 'aqmi',
                       'boko haram', 'al-shabaab', 'prise d otages', 'hostage', 'kamikaze', 'suicide bomb',
                       'إرهاب', 'террор', '恐怖'],
            'terms': ['extremis', 'radicalis', 'securite interieure', 'homeland security', 'police', 'crime organise',
                      'organized crime', 'cartel', 'trafic', 'traffick', 'migration', 'frontiere', 'border', 'refugie',
                      'refugee', 'piraterie', 'piracy', 'evasion', 'emeute', 'riot', 'manifestation', 'protest',
                      'mafia', 'narco'],
        },
    },
}

# Thèmes de la plateforme rattachés à un domaine : la même correspondance que le menu « Géopolitique / Économie / Sécurité »
# du réseau OSoME (osome_topics.TOPIC_THEME_IDS), pour qu'il n'existe qu'une seule définition de ce qui est « économique » ou
# « géopolitique ». Sécurité relève du rapport Géopolitique & Sécurité.
try:
    from Flask.osome_topics import TOPIC_THEME_IDS as _TOPIC_THEME_IDS
except ImportError:                                               # exécution depuis le dossier Flask/
    try:
        from osome_topics import TOPIC_THEME_IDS as _TOPIC_THEME_IDS
    except ImportError:
        _TOPIC_THEME_IDS = {}

THEME_IDS = {
    'eco': frozenset(fold(t) for t in _TOPIC_THEME_IDS.get('economie', ())),
    'geo': frozenset(fold(t) for t in list(_TOPIC_THEME_IDS.get('geopolitique', ())) + list(_TOPIC_THEME_IDS.get('securite', ()))),
}

# Thèmes créés par l'utilisateur (hors correspondance ci-dessus) : rattachés par leur identifiant ou leur nom (sans accent),
# de même que les catégories de flux
THEME_PATTERNS = {
    'eco': ['econom', 'financ', 'march', 'bours', 'commerc', 'trade', 'energ', 'petrol', 'matiere', 'commodit',
            'industr', 'sanction', 'monetaire', 'banque', 'crypto', 'agricult', 'logisti', 'business', 'macro'],
    'geo': ['geopol', 'conflit', 'guerre', 'war', 'securit', 'defens', 'defence', 'milit', 'armee', 'diplomat',
            'terror', 'cyber', 'nucle', 'armement', 'strateg', 'renseign', 'international', 'world', 'monde'],
}

# Sujets sans rapport avec un rapport stratégique : écartés si le titre n'a pas au moins deux mots forts du domaine
EXCLUDE_TERMS = ['nba', 'nfl', 'mlb', 'nhl', 'football', 'soccer', 'ligue 1', 'premier league', 'champions league',
                 'cricket', 'rugby', 'tennis', 'formule 1', 'formula 1', 'olympi', 'ballon d or', 'tour de france',
                 'oscar', 'grammy', 'festival de cannes', 'celebrity', 'horoscope', 'recette', 'recipe',
                 'meteo', 'weather forecast', 'loto', 'jeux video', 'video game', 'netflix',
                 # conseils pratiques et promotions : le lexique les attire (mots « bitcoin », « marché »…) sans valeur d'analyse
                 ' tips to', ' tips for', ' tips on', 'astuces pour', ' how to buy', 'promo code', 'code promo', 'coupon',
                 'giveaway', 'sponsored', 'best apps', 'meilleures applications']

# Type de rapport → domaine de pertinence ('both' = union, pour la synthèse)
DOMAIN_OF_REPORT = {
    'economique-strategique': 'eco', 'economique': 'eco',
    'geopolitique-securite': 'geo', 'geopolitique': 'geo', 'securite': 'geo',
    'synthese': 'both',
}


def domain_of(report_type: str) -> Optional[str]:
    """'eco' | 'geo' | 'both' | None (type sans filtre thématique, p. ex. « oracle »)."""
    return DOMAIN_OF_REPORT.get(report_type or '')


def window_hours(report_type: str) -> int:
    return WINDOW_HOURS.get(domain_of(report_type) or 'both', 72)


# ── Reconnaissance du lexique ────────────────────────────────────────────────

_NON_LATIN = re.compile(r'[^\x00-ɏ]')
_compiled: Dict[str, List[Tuple[str, str, int, 're.Pattern', str]]] = {}


def _term_regex(term: str):
    term = fold(term).strip()
    if not term:
        return None
    if _NON_LATIN.search(term):
        return re.compile(re.escape(term))                      # CJK, arabe : sous-chaîne
    body = re.escape(term).replace(r'\ ', r'\s+')
    if len(term) >= 5:
        return re.compile(r'(?<![a-z0-9])' + body)              # préfixe de mot (pluriels, conjugaisons)
    return re.compile(r'(?<![a-z0-9])' + body + r'(?![a-z0-9])')   # mot entier


def _compile(domain: str):
    """[(axe, 'strong'|'terms', poids, regex, texte_brut)] pour un domaine ('both' = union des deux lexiques). Le texte brut du
    terme sert de test préalable : une sous-chaîne se cherche bien plus vite qu'une expression régulière, et un terme absent
    du texte ne peut pas correspondre (le gain compte à 20 000 articles × 400 termes)."""
    if domain in _compiled:
        return _compiled[domain]
    compiled = []
    for dom in (('eco', 'geo') if domain == 'both' else (domain,)):
        for axis, spec in LEXICON[dom].items():
            for kind, weight in (('strong', 2), ('terms', 1)):
                for term in spec[kind]:
                    rx = _term_regex(term)
                    if rx is not None:
                        compiled.append((axis, kind, weight, rx, ' '.join(fold(term).split())))
    _compiled[domain] = compiled
    return compiled


def axis_label(axis: str, lang: str = 'fr') -> str:
    for dom in LEXICON.values():
        if axis in dom:
            return dom[axis]['fr' if lang == 'fr' else 'en']
    return 'Autres signaux pertinents' if lang == 'fr' else 'Other relevant signals'


def theme_ids_for(domain: str, themes: Dict[str, str]) -> set:
    """Identifiants des thèmes de l'utilisateur qui relèvent du domaine (`themes` = {id: nom}).
    Un thème de la correspondance THEME_IDS suit cette correspondance, et elle seule ; les autres (créés par l'utilisateur)
    sont rattachés par motifs sur leur identifiant et leur nom."""
    doms = ('eco', 'geo') if domain == 'both' else (domain,)
    mapped = set().union(*THEME_IDS.values())
    wanted = set().union(*(THEME_IDS[d] for d in doms))
    patterns = [p for d in doms for p in THEME_PATTERNS[d]]
    found = set()
    for tid, name in (themes or {}).items():
        key = fold(tid)
        if key in mapped:
            if key in wanted:
                found.add(tid)
            continue
        haystack = fold(f'{tid} {name}')
        if any(p in haystack for p in patterns):
            found.add(tid)
    return found


# ── Classement d'un article ──────────────────────────────────────────────────

def is_scored(article: dict) -> bool:
    """Faux seulement si l'article est marqué `deferred` ET ne porte aucune trace d'analyse (même critère que la barre de presse)."""
    if (article.get('analysis_model') or '') not in ('deferred', 'none'):     # mêmes marqueurs que UNSCORED_MODELS
        return True
    def num(key):
        try:
            return float(article.get(key) or 0.0)
        except (TypeError, ValueError):
            return 0.0
    return not (num('sentiment_score') == 0.0 and num('roberta_score') == 0.0 and num('sentiment_confidence') == 0.0)


def classify(article: dict, domain: str, domain_theme_ids: set = frozenset(), feed_matches: bool = False) -> dict:
    """{'score', 'axis', 'excluded', 'by_theme', 'hits'} : pertinence de l'article pour le domaine."""
    title = ' '.join(fold(article.get('title')).split())
    body = ' '.join(fold((article.get('content') or '')[:1200]).split())
    lex_score = 0.0
    axis_points: Dict[str, float] = {}
    strong_in_title = 0
    hits = 0
    for axis, kind, weight, rx, literal in _compile(domain):
        in_title = literal in title and rx.search(title) is not None
        in_body = (not in_title) and literal in body and rx.search(body) is not None
        if not (in_title or in_body):
            continue
        hits += 1
        points = POINTS[(kind, in_title)]
        lex_score += points
        axis_points[axis] = axis_points.get(axis, 0.0) + points
        if in_title and kind == 'strong':
            strong_in_title += 1
    lex_score = min(lex_score, LEX_CAP)

    theme_conf = 0.0
    for tag in article.get('themes') or []:
        try:
            tid, conf = tag.get('t'), float(tag.get('c') or 0.0)
        except AttributeError:
            continue
        if tid in domain_theme_ids and conf >= 0.15:
            theme_conf = max(theme_conf, conf)
    theme_score = (THEME_BASE + 2.0 * theme_conf) if theme_conf else 0.0

    score = lex_score + theme_score + (FEED_BONUS if feed_matches else 0.0)
    excluded = False
    if strong_in_title < 2 and any(rx_term in f' {title} ' for rx_term in _exclude_patterns()):
        excluded = True
    axis = max(axis_points, key=axis_points.get) if axis_points else None
    return {'score': round(score, 2), 'axis': axis, 'excluded': excluded,
            'by_theme': bool(theme_conf), 'hits': hits}


_exclude_cache: List[str] = []


def _exclude_patterns() -> List[str]:
    if not _exclude_cache:
        _exclude_cache.extend(f' {fold(t)}' if len(t) <= 4 else fold(t) for t in EXCLUDE_TERMS)
    return _exclude_cache


# ── Dédoublonnage ────────────────────────────────────────────────────────────

_TOKEN = re.compile(r'[a-z0-9]{4,}|[^\x00-ɏ]{2,}')
_STOP = {'dans', 'avec', 'pour', 'plus', 'cette', 'sont', 'selon', 'apres', 'avant', 'entre', 'sous', 'that', 'this',
         'with', 'from', 'have', 'been', 'will', 'after', 'about', 'over', 'into', 'their', 'says', 'said'}


def title_tokens(title: str) -> frozenset:
    return frozenset(t for t in _TOKEN.findall(fold(title)) if t not in _STOP)


def merge_duplicates(articles: List[dict]) -> Tuple[List[dict], int]:
    """Fusionne les titres quasi identiques (dépêches reprises). Le plus récent représente l'histoire ; les autres sources
    sont conservées dans `also_in`. Retourne (articles conservés, nombre de doublons retirés)."""
    ordered = sorted(articles, key=lambda a: str(a.get('pub_date') or ''), reverse=True)
    tokens = [title_tokens(a.get('title')) for a in ordered]
    index: Dict[str, List[int]] = {}
    kept_idx: List[int] = []
    merged_into: Dict[int, int] = {}
    for i, toks in enumerate(tokens):
        if len(toks) < 3:
            kept_idx.append(i)
            continue
        counts: Dict[int, int] = {}
        for t in toks:
            for j in index.get(t, ()):
                counts[j] = counts.get(j, 0) + 1
        target = None
        for j, common in sorted(counts.items(), key=lambda kv: -kv[1]):
            union = len(toks) + len(tokens[j]) - common
            smaller = min(len(toks), len(tokens[j]))
            if union and (common / union >= DUP_JACCARD or (common >= 4 and common / smaller >= DUP_CONTAINED)):
                target = merged_into.get(j, j)
                break
        if target is not None:
            merged_into[i] = target
            continue
        kept_idx.append(i)
        for t in toks:
            index.setdefault(t, []).append(i)
    kept = []
    extra: Dict[int, List[dict]] = {}
    for i, target in merged_into.items():
        extra.setdefault(target, []).append(ordered[i])
    for i in kept_idx:
        art = dict(ordered[i])
        dups = extra.get(i, [])
        art['dupes'] = len(dups)
        art['also_in'] = sorted({d.get('source') for d in dups if d.get('source') and d.get('source') != art.get('source')})
        kept.append(art)
    return kept, len(merged_into)


# ── Histoires : plusieurs articles sur le même événement ─────────────────────

def story_stems(title) -> frozenset:
    """Radicaux (5 premières lettres) des mots significatifs d'un titre : « Houthis » et « Houthi » se rejoignent."""
    return frozenset(t[:5] for t in _TOKEN.findall(fold(title)) if t not in _STOP and not t.isdigit())


def same_story(shared: int, len_a: int, len_b: int) -> bool:
    return shared >= STORY_MIN_SHARED and shared / max(min(len_a, len_b), 1) >= STORY_MIN_SHARE


class _StoryIndex:
    """Articles déjà retenus, indexés par radical : combien d'entre eux racontent la même histoire qu'un candidat ?"""

    def __init__(self):
        self.postings: Dict[str, List[int]] = {}
        self.stems: Dict[int, frozenset] = {}

    def similar(self, stems: frozenset) -> int:
        if len(stems) < STORY_MIN_SHARED:
            return 0
        counts: Dict[int, int] = {}
        for st in stems:
            for j in self.postings.get(st, ()):
                counts[j] = counts.get(j, 0) + 1
        return sum(1 for j, c in counts.items() if same_story(c, len(stems), len(self.stems[j])))

    def add(self, i: int, stems: frozenset):
        self.stems[i] = stems
        for st in stems:
            self.postings.setdefault(st, []).append(i)


def story_clusters(articles: List[dict], top: int = 5) -> List[Tuple[int, str]]:
    """[(nombre d'articles, titre d'exemple)] des histoires les plus couvertes (≥ 2 articles) : diagnostic de la simulation."""
    clusters: List[List[object]] = []                         # [radicaux du premier article, effectif, titre]
    for a in articles:
        stems = story_stems(a.get('title'))
        for cl in clusters:
            if same_story(len(stems & cl[0]), len(stems), len(cl[0])):
                cl[1] += 1
                break
        else:
            clusters.append([stems, 1, a.get('title') or ''])
    big = sorted((c for c in clusters if c[1] >= 2), key=lambda c: -c[1])[:top]
    return [(c[1], c[2]) for c in big]


# ── Sélection ────────────────────────────────────────────────────────────────

def _parse_dt(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(value).replace('T', ' ')[:19])
    except (TypeError, ValueError):
        return None


def budget_for(context_length: int) -> int:
    """Caractères d'articles que le modèle peut lire : une fraction prudente de sa fenêtre (≈ 3,5 caractères par jeton)."""
    ctx = int(context_length or 0)
    if ctx >= 500_000:
        return 160_000
    if ctx >= 131_072:
        return 90_000
    if ctx >= 32_768:
        return 30_000
    if ctx >= 8_192:
        return 10_000
    return 4_000


def select_corpus(articles: List[dict], report_type: str, *, themes: Optional[Dict[str, str]] = None,
                  feed_categories: Optional[Dict[str, str]] = None, context_length: int = 131_072,
                  max_extract: int = 800, filter_domain: bool = True, now: Optional[datetime] = None,
                  window: Optional[int] = None, collect_rejected: int = 0, pool_truncated: bool = False) -> dict:
    """Corpus du rapport : {'articles': [...], 'stats': {...}}. Chaque article retenu reçoit `ref` (numéro [n] dans le
    rapport), `axis`, `relevance`, `dupes`, `also_in`, `scored`, `extract_chars`.
    `pool_truncated` : la lecture de la base s'est arrêtée à POOL_LIMIT avant d'atteindre le début de la fenêtre."""
    now = now or datetime.utcnow()
    domain = domain_of(report_type)
    window = window or window_hours(report_type)
    stats = {'domain': domain, 'window_hours': window, 'pool': len(articles), 'out_of_window': 0, 'off_topic': 0,
             'excluded_topics': 0, 'duplicates': 0, 'relevant': 0, 'dropped_budget': 0, 'dropped_share': 0,
             'dropped_cap': 0, 'omitted': 0, 'pool_truncated': bool(pool_truncated), 'pool_oldest': None,
             'age_relevant': None, 'age_selected': None,
             'selected': 0, 'unscored': 0, 'filtered': bool(filter_domain and domain), 'by_axis': {}, 'by_source': {}, 'by_source_type': {}}

    dated = [str(a.get('pub_date'))[:16] for a in articles if a.get('pub_date')]
    stats['pool_oldest'] = min(dated) if dated else None

    limit = now - timedelta(hours=window)
    in_window = []
    for art in articles:
        dt = _parse_dt(art.get('pub_date'))
        if dt is not None and dt < limit:
            stats['out_of_window'] += 1
            continue
        in_window.append(art)

    do_filter = bool(filter_domain and domain)
    domain_themes = theme_ids_for(domain, themes or {}) if do_filter else set()
    feed_hits = set()
    if do_filter and feed_categories:
        patterns = []
        for dom in (('eco', 'geo') if domain == 'both' else (domain,)):
            patterns.extend(THEME_PATTERNS[dom])
        feed_hits = {url for url, cat in feed_categories.items() if any(p in fold(cat) for p in patterns)}

    candidates, rejected = [], []
    for art in in_window:
        art = dict(art)
        art['scored'] = is_scored(art)
        if do_filter:
            c = classify(art, domain, domain_themes, feed_matches=(art.get('feed_url') in feed_hits))
            if c['excluded'] and not c['by_theme']:
                stats['excluded_topics'] += 1
                if len(rejected) < collect_rejected:
                    rejected.append((art.get('title'), c['score'], 'sujet exclu'))
                continue
            if c['score'] < MIN_RELEVANCE:
                stats['off_topic'] += 1
                if len(rejected) < collect_rejected:
                    rejected.append((art.get('title'), c['score'], 'hors sujet'))
                continue
            art['relevance'], art['axis'] = c['score'], c['axis']
        else:
            art['relevance'], art['axis'] = 1.0, None
        candidates.append(art)

    candidates, removed = merge_duplicates(candidates)
    stats['duplicates'] = removed
    stats['relevant'] = len(candidates)

    def rank(a):
        dt = _parse_dt(a.get('pub_date'))
        age_h = max((now - dt).total_seconds() / 3600.0, 0.0) if dt else window
        a['age_h'] = age_h
        freshness = 1.0 + 0.5 * math.exp(-age_h / 24.0)
        return a['relevance'] * freshness * (1.0 + 0.2 * math.log1p(a.get('dupes', 0)))
    for a in candidates:
        a['rank'] = round(rank(a), 3)
    candidates.sort(key=lambda a: a['rank'], reverse=True)

    # Choix des articles. Trois règles : (1) un média ne dépasse pas MAX_SOURCE_SHARE du corpus ; (2) chaque axe réel garde d'abord
    # sa part minimale (sinon l'axe le plus fourni, souvent les marchés, prendrait tout) ; (3) le rang d'un article baisse à
    # chaque article déjà retenu sur la même histoire (dix dépêches sur une même attaque ne doivent pas évincer le reste).
    cap_total = min(len(candidates), MAX_CORPUS_ARTICLES)
    per_source = max(8, int(math.ceil(cap_total * MAX_SOURCE_SHARE)))
    by_source: Dict[str, int] = {}
    chosen: List[int] = []
    taken_idx = set()
    blocked_idx = set()
    stems = [story_stems(a.get('title')) for a in candidates]
    story_index = _StoryIndex()

    def take(i: int) -> bool:
        src = candidates[i].get('source') or '?'
        if by_source.get(src, 0) >= per_source:
            blocked_idx.add(i)
            return False
        by_source[src] = by_source.get(src, 0) + 1
        chosen.append(i)
        taken_idx.add(i)
        story_index.add(i, stems[i])
        return True

    def pick(idxs, limit: int, min_score: float = 0.0) -> int:
        """Retient jusqu'à `limit` candidats, le mieux classé d'abord, rang pénalisé par la redondance (évaluation paresseuse :
        la pénalité ne fait que croître, un candidat n'est donc réévalué que lorsqu'il arrive en tête)."""
        heap = [(-candidates[i]['rank'], i) for i in idxs
                if i not in taken_idx and i not in blocked_idx and candidates[i]['relevance'] >= min_score]
        heapq.heapify(heap)
        got = 0
        while heap and got < limit and len(chosen) < MAX_CORPUS_ARTICLES:
            neg, i = heapq.heappop(heap)
            factor = max(DIVERSITY_DECAY ** story_index.similar(stems[i]), DIVERSITY_MIN_FACTOR)
            adjusted = candidates[i]['rank'] * factor
            if heap and adjusted < -neg - 1e-9 and adjusted < -heap[0][0]:
                heapq.heappush(heap, (-adjusted, i))
                continue
            if take(i):
                got += 1
        return got

    axes_present: Dict[Optional[str], List[int]] = {}
    for i, a in enumerate(candidates):
        axes_present.setdefault(a.get('axis'), []).append(i)
    real_axes = [k for k in axes_present if k is not None]
    if real_axes and len(candidates) > MAX_CORPUS_ARTICLES:
        floor = int(math.ceil(MAX_CORPUS_ARTICLES * AXIS_FLOOR_SHARE))
        for key in sorted(real_axes):
            pick(axes_present[key], floor, AXIS_FLOOR_MIN_SCORE)
    if len(candidates) > MAX_CORPUS_ARTICLES and window <= 24 * 14:
        nb = max(int(math.ceil(window / AGE_BUCKET_HOURS)), 1)
        members: List[List[int]] = [[] for _ in range(nb)]
        for i, a in enumerate(candidates):
            members[min(int(a.get('age_h', window) // AGE_BUCKET_HOURS), nb - 1)].append(i)
        for b, idxs in enumerate(members):                     # part proportionnelle de la tranche, moins ce qu'elle a déjà
            target = int(math.ceil(AGE_FLOOR_SHARE * MAX_CORPUS_ARTICLES * len(idxs) / len(candidates)))
            have = sum(1 for i in chosen if min(int(candidates[i].get('age_h', window) // AGE_BUCKET_HOURS), nb - 1) == b)
            if target > have:
                pick(idxs, target - have, AXIS_FLOOR_MIN_SCORE)
    pick(range(len(candidates)), MAX_CORPUS_ARTICLES)
    taken = sorted((candidates[i] for i in chosen), key=lambda a: a['rank'], reverse=True)
    stats['dropped_share'] = len([i for i in blocked_idx if i not in taken_idx])
    stats['dropped_cap'] = max(len(candidates) - len(taken) - stats['dropped_share'], 0)

    # Budget : tous les articles pertinents d'abord, extraits raccourcis avant d'écarter des articles
    budget = budget_for(context_length)
    n = len(taken)
    per_article = (budget / n - LINE_OVERHEAD) if n else 0
    if per_article >= MIN_EXTRACT:
        extract = int(min(max_extract, per_article))
    else:
        n = int(budget / (LINE_OVERHEAD + MIN_EXTRACT))
        extract = MIN_EXTRACT
    selected = taken[:n]
    stats['dropped_budget'] = len(taken) - len(selected)
    if not selected:
        extract = 0

    # Présentation : par axe (le plus fourni d'abord), du mieux classé au moins bien classé dans chaque axe
    by_axis: Dict[Optional[str], List[dict]] = {}
    for a in selected:
        by_axis.setdefault(a.get('axis'), []).append(a)
    order = sorted(by_axis, key=lambda k: (k is None, -len(by_axis[k])))
    final = []
    for key in order:
        final.extend(by_axis[key])
    type_cache: Dict[Tuple[str, str, str], str] = {}
    for i, a in enumerate(final, 1):
        a['ref'] = i
        a['extract_chars'] = extract
        key = (a.get('source') or '', a.get('feed_url') or '', a.get('feed_category') or (feed_categories or {}).get(a.get('feed_url'), ''))
        if key not in type_cache:
            type_cache[key] = classify_source(*key)
        a['source_type'] = type_cache[key]
        if a['source_type']:
            stats['by_source_type'][a['source_type']] = stats['by_source_type'].get(a['source_type'], 0) + 1
        stats['by_axis'][key_name(a.get('axis'))] = stats['by_axis'].get(key_name(a.get('axis')), 0) + 1
        src = a.get('source') or '?'
        stats['by_source'][src] = stats['by_source'].get(src, 0) + 1
        if not a['scored']:
            stats['unscored'] += 1
    stats['selected'] = len(final)
    if window <= 24 * 14:                                              # répartition dans le temps (pas de sens sans fenêtre)
        buckets = max(int(math.ceil(window / AGE_BUCKET_HOURS)), 1)

        def histogram(items):
            counts = [0] * buckets
            for it in items:
                counts[min(int(it.get('age_h', window) // AGE_BUCKET_HOURS), buckets - 1)] += 1
            return counts
        stats['age_relevant'], stats['age_selected'] = histogram(candidates), histogram(final)
    stats['omitted'] = max(stats['relevant'] - len(final), 0)         # pertinents mais non transmis au modèle
    stats['extract_chars'] = extract
    stats['budget_chars'] = budget
    return {'articles': final, 'stats': stats, 'rejected': rejected}


def key_name(axis: Optional[str]) -> str:
    return axis or 'other'


# ── Texte envoyé au modèle ───────────────────────────────────────────────────

def sentiment_label(article: dict, lang: str = 'fr') -> str:
    if not article.get('scored', True):
        return 'non analysé' if lang == 'fr' else 'not analysed'
    return article.get('detailed_sentiment') or article.get('sentiment') or article.get('sentiment_type') or 'N/A'


def sentiment_counts(articles: Iterable[dict]) -> Dict[str, int]:
    """Répartition du sentiment SANS compter les articles non analysés comme neutres (audit rapports B9)."""
    counts = {'positive': 0, 'neutral_positive': 0, 'neutral_negative': 0, 'neutral': 0, 'negative': 0, 'unscored': 0}
    for a in articles:
        if not a.get('scored', is_scored(a)):
            counts['unscored'] += 1
            continue
        s = str(a.get('detailed_sentiment') or a.get('sentiment_type') or a.get('sentiment') or 'neutral').lower()
        if 'positive' in s and 'neutral' in s:
            counts['neutral_positive'] += 1
        elif 'negative' in s and 'neutral' in s:
            counts['neutral_negative'] += 1
        elif 'positive' in s:
            counts['positive'] += 1
        elif 'negative' in s:
            counts['negative'] += 1
        else:
            counts['neutral'] += 1
    return counts


def render_for_prompt(corpus: dict, lang: str = 'fr') -> str:
    """Bloc « ARTICLE CORPUS » du prompt : articles regroupés par axe thématique, numérotés [n].
    Les intitulés d'axe sont dans la langue du rapport (le modèle peut les reprendre comme titres)."""
    articles = corpus.get('articles') or []
    stats = corpus.get('stats') or {}
    if not articles:
        return ''
    grouped = any(a.get('axis') for a in articles)
    counts: Dict[Optional[str], int] = {}
    for a in articles:
        counts[a.get('axis')] = counts.get(a.get('axis'), 0) + 1
    lines = []
    current = object()
    for a in articles:
        axis = a.get('axis')
        if grouped and axis != current:
            current = axis
            lines.append(f"\n### {axis_label(axis, lang) if axis else axis_label('other', lang)} ({counts[axis]})")
        date = str(a.get('pub_date') or '')[:10]
        extra = f" | also carried by {len(a['also_in'])} other source(s)" if a.get('also_in') else ''
        lines.append(f"[{a['ref']}] {a.get('title') or 'Untitled'}")
        tag = type_label(a.get('source_type') or '', 'en')
        tag = f" [{tag}]" if tag else ''
        lines.append(f"    {a.get('source') or 'Unknown source'}{tag} | {date} | {sentiment_label(a, 'en')}{extra}")
        content = (a.get('content') or '').strip().replace('\n', ' ')
        n = a.get('extract_chars', 0)
        if content and n > 0:
            lines.append(f"    {content[:n]}{'…' if len(content) > n else ''}")
    dropped = stats.get('off_topic', 0) + stats.get('excluded_topics', 0)
    selected = stats.get('selected', len(articles))
    omitted = stats.get('omitted', 0)
    window = stats.get('window_hours', '?')
    if omitted > 0:
        # Vérité d'abord : le modèle ne doit pas laisser croire qu'il a lu des articles qu'on ne lui a pas transmis
        scope = (f"the {selected} most relevant of {stats.get('relevant', selected)} on-topic articles; the other {omitted} could not "
                 f"be transmitted (size limit or per-source cap) — never claim to have read them")
    else:
        scope = f"{selected} relevant articles, ALL provided in full below"
    partial = ''
    if stats.get('pool_truncated') and stats.get('pool_oldest'):
        partial = f" Warning: the {window} h window was read only back to {stats['pool_oldest']} UTC."
    header = (
        f"ARTICLE CORPUS — {scope} "
        f"(selected from {stats.get('pool', len(articles))} articles of the last {window} h; "
        f"{dropped} off-topic discarded, {stats.get('duplicates', 0)} duplicate wire stories merged).{partial}"
    )
    return header + '\n' + '\n'.join(lines) + '\n'


# ── Lecture de la base ───────────────────────────────────────────────────────

def fetch_pool(db_manager, hours: int = 72, limit: int = POOL_LIMIT, content_chars: int = POOL_CONTENT_CHARS) -> dict:
    """Articles de la fenêtre avec tous leurs thèmes : {'articles', 'themes', 'feed_categories', 'truncated'}. Ne lève jamais
    (listes vides). `truncated` : la lecture s'est arrêtée à `limit` lignes (les plus récentes d'abord), donc le début de la
    fenêtre n'est pas couvert — à signaler, jamais à taire."""
    out = {'articles': [], 'themes': {}, 'feed_categories': {}, 'truncated': False}
    if db_manager is None:
        return out
    conn = None
    try:
        conn = db_manager.get_connection()
        cur = conn.cursor()
        feed_names, feed_cats = {}, {}
        try:
            cur.execute("SELECT url, name, category FROM rss_feeds")
            for r in cur.fetchall():
                feed_names[r[0]] = r[1]
                feed_cats[r[0]] = r[2] or ''
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            cur.execute("SELECT id, name FROM themes WHERE active = 1")
            out['themes'] = {r[0]: r[1] for r in cur.fetchall()}
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        cur.execute(
            "SELECT a.id, a.title, LEFT(a.content, %d), a.pub_date, a.sentiment_type, a.detailed_sentiment, "
            "a.feed_url, a.roberta_score, a.sentiment_score, a.analysis_model, a.sentiment_confidence, a.link, "
            "(SELECT json_agg(json_build_object('t', ta.theme_id, 'c', ta.confidence) ORDER BY ta.confidence DESC) "
            " FROM theme_analyses ta WHERE ta.article_id = a.id) "
            "FROM articles a WHERE a.pub_date <= NOW() AND a.pub_date > NOW() - make_interval(hours => %%s) "
            "ORDER BY a.pub_date DESC LIMIT %%s" % int(content_chars),
            (int(hours), int(limit)))
        import json as _json
        from urllib.parse import urlparse
        rows = cur.fetchall()
        out['truncated'] = len(rows) >= int(limit)
        if out['truncated']:
            logger.warning("[REPORT-CORPUS] lecture limitée à %d articles : le début de la fenêtre de %d h n'est pas couvert "
                           "(augmenter POOL_LIMIT)", int(limit), int(hours))
        for r in rows:
            pub = r[3]
            if pub is not None and hasattr(pub, 'strftime'):
                pub = pub.strftime('%Y-%m-%d %H:%M:%S')
            feed_url = r[6] or ''
            source = feed_names.get(feed_url, '')
            if not source and feed_url:
                try:
                    source = urlparse(feed_url).netloc.replace('www.', '')
                except Exception:
                    source = feed_url[:60]
            tags = r[12]
            if isinstance(tags, str):
                try:
                    tags = _json.loads(tags)
                except ValueError:
                    tags = []
            out['articles'].append({
                'id': r[0], 'title': r[1], 'content': r[2], 'pub_date': pub, 'sentiment_type': r[4],
                'detailed_sentiment': r[5], 'feed_url': feed_url, 'source': source or 'Source inconnue',
                'roberta_score': r[7], 'sentiment_score': r[8], 'analysis_model': r[9], 'sentiment_confidence': r[10],
                'link': r[11] or '', 'url': r[11] or '', 'themes': tags or [], 'feed_category': feed_cats.get(feed_url, ''),
                'theme': (tags[0].get('t') if tags else None),
            })
        out['feed_categories'] = feed_cats
    except Exception as e:
        logger.warning("[REPORT-CORPUS] lecture du corpus impossible : %s", e)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


# ── Simulation (sans appel au modèle) ────────────────────────────────────────

def simulate_text(db_manager, report_type: str, hours: Optional[int] = None, context_length: int = 1_048_576,
                  examples: int = 12, limit: int = POOL_LIMIT) -> str:
    """Compte rendu lisible de la sélection du corpus pour un type de rapport, SANS appeler le modèle : pour vérifier le tri
    thématique sur les données réelles avant de s'y fier (thèmes rattachés au domaine, articles retenus et écartés)."""
    window = hours or window_hours(report_type)
    pool = fetch_pool(db_manager, hours=window, limit=limit)
    arts = pool['articles']
    domain = domain_of(report_type)
    corpus = select_corpus(arts, report_type, themes=pool['themes'], feed_categories=pool['feed_categories'],
                           context_length=context_length, now=datetime.now(), window=window, collect_rejected=examples,
                           pool_truncated=pool.get('truncated', False))
    st = corpus['stats']
    lines = [f"SIMULATION DU CORPUS — {report_type} (domaine : {domain or 'aucun filtre'}) — fenêtre {window} h", '']
    dates = sorted(str(a.get('pub_date') or '')[:16] for a in arts if a.get('pub_date'))
    lines.append(f"Articles lus dans la base : {len(arts)}" + (f" (du {dates[0]} au {dates[-1]})" if dates else ''))
    if dates:
        oldest = _parse_dt(dates[0])
        covered = (datetime.now() - oldest).total_seconds() / 3600.0 if oldest else None
        if pool.get('truncated'):
            lines.append(f"  ⚠ LECTURE INCOMPLÈTE : limite de {limit} articles atteinte, la fenêtre de {window} h n'est couverte "
                         f"que sur {covered:.0f} h. Le début de la fenêtre n'est pas lu.")
        elif covered is not None and covered < window * 0.9:
            lines.append(f"  Couverture réelle : {covered:.0f} h sur {window} h (la base ne contient pas d'articles plus anciens).")
        else:
            lines.append(f"  Fenêtre de {window} h entièrement couverte.")
    if domain:
        linked = theme_ids_for(domain, pool['themes'])
        names = lambda ids: ', '.join(f"{i} ({pool['themes'][i]})" for i in sorted(ids)) or '—'
        lines.append(f"Thèmes de l'utilisateur rattachés au domaine : {names(linked)}")
        lines.append(f"Thèmes NON rattachés : {names(set(pool['themes']) - linked)}")
        cats = sorted({c for c in pool['feed_categories'].values() if c})
        lines.append(f"Catégories de flux présentes : {', '.join(cats) or '—'}")
    lines += ['',
              f"Écartés : hors fenêtre {st['out_of_window']} · hors sujet {st['off_topic']} · sujets exclus {st['excluded_topics']} "
              f"· doublons fusionnés {st['duplicates']}",
              f"Pertinents : {st['relevant']} · non transmis : plafond par source {st['dropped_share']} · plafond de "
              f"{MAX_CORPUS_ARTICLES} articles {st['dropped_cap']} · budget de caractères {st['dropped_budget']}",
              f"RETENUS : {st['selected']} articles (budget {st.get('budget_chars', 0)} caractères, extrait de {st.get('extract_chars', 0)} caractères)",
              f"Non analysés (sentiment absent) parmi les retenus : {st['unscored']}", '']
    lines.append('Par axe : ' + ' · '.join(f"{k} {v}" for k, v in sorted(st['by_axis'].items(), key=lambda kv: -kv[1])))
    top = sorted(st['by_source'].items(), key=lambda kv: -kv[1])[:10]
    stype = {a.get('source'): a.get('source_type') for a in corpus['articles']}
    lines.append('Sources les plus présentes : ' + ' · '.join(
        f"{k} {v}" + (f" [{type_label(stype.get(k), 'fr')}]" if stype.get(k) else '') for k, v in top))
    if st.get('by_source_type'):
        lines.append('Articles retenus par type de source (hors presse ordinaire) : ' + ' · '.join(
            f"{type_label(k, 'fr')} {v}" for k, v in sorted(st['by_source_type'].items(), key=lambda kv: -kv[1])))
    if st.get('age_selected'):
        pct = lambda counts: ' · '.join(f"{100 * c / max(sum(counts), 1):.0f} %" for c in counts)
        edges = ' · '.join(f"{b * AGE_BUCKET_HOURS}-{(b + 1) * AGE_BUCKET_HOURS} h" for b in range(len(st['age_selected'])))
        lines += [f"Âge des articles (tranches : {edges}) :",
                  f"  pertinents : {pct(st['age_relevant'])}", f"  retenus    : {pct(st['age_selected'])}"]
    stories = story_clusters(corpus['articles'])
    if stories:
        lines.append('Histoires les plus couvertes parmi les retenus :')
        lines += [f"  {n} articles · {str(title)[:100]}" for n, title in stories]
    lines += ['', f'Exemples RETENUS ({min(examples, len(corpus["articles"]))}) :']
    for a in corpus['articles'][:examples]:
        lines.append(f"  [{a['ref']:>3}] score {a['relevance']:>4} · {a.get('axis') or '—':<9} · {str(a.get('title'))[:100]}")
    lines += ['', f'Exemples ÉCARTÉS ({len(corpus["rejected"])}) — à relire : y a-t-il des articles utiles ?']
    for title, score, why in corpus['rejected']:
        lines.append(f"  score {score:>4} · {why:<11} · {str(title)[:100]}")
    return '\n'.join(lines)


def _main(argv=None) -> int:
    """python -m Flask.services.report_corpus <type> [--hours N] [--ctx N] [--env CHEMIN/.env]"""
    import argparse
    import os
    parser = argparse.ArgumentParser(description="Simulation du corpus d'un rapport IA (aucun appel au modèle)")
    parser.add_argument('report_type', nargs='?', default='economique-strategique', choices=sorted(DOMAIN_OF_REPORT))
    parser.add_argument('--hours', type=int, default=None)
    parser.add_argument('--ctx', type=int, default=1_048_576, help="fenêtre de contexte du modèle (défaut : 1 048 576)")
    parser.add_argument('--examples', type=int, default=12)
    parser.add_argument('--env', default=None, help="chemin du fichier .env (DATABASE_URL)")
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    url = os.environ.get('DATABASE_URL')
    if not url:
        print('DATABASE_URL absente : utilisez --env /chemin/.env')
        return 2
    import psycopg2
    from Flask.database_pg import PgConnection

    class _Db:
        def get_connection(self):
            return PgConnection(psycopg2.connect(url))
    print(simulate_text(_Db(), args.report_type, args.hours, args.ctx, args.examples))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
