"""
Recherche presse par actif — moteur unique Investo-meter.

Alimente la liste d'articles de la fiche actif, la barre de sentiment
(meme ensemble d'articles) et la route profil /economic/api/tickers/profile.

Principes :
  - correspondance par MOT ENTIER (PostgreSQL \\m...\\M, Python lookarounds) :
    "Intel" ne trouve plus "intelligence", "KO" ne trouve plus "KOREA" ;
  - marques d'un seul mot sensibles a la casse ("Apple"/"APPLE", pas "apple") ;
  - symboles boursiers en MAJUSCULES exactes, >= 3 caracteres ;
  - score de pertinence : une marque citee une fois dans le corps ne suffit pas ;
  - fenetre recente (90 j, titre + contenu) puis historique complet (titre),
    comme l'Analyse thematique du dashboard.
"""

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

RECENT_DAYS = 90
SENTIMENT_DAYS = 30
SOCIAL_DAYS = 7
MIN_RELEVANT = 8
MAX_ARTICLES = 12
SCORE_THRESHOLD = 3
CONTENT_CHARS = 20000

# ── Noms d'entreprise ────────────────────────────────────────────────────

NAME_SUFFIX_RE = re.compile(
    r'[\s,&]+(inc|incorporated|corp|corporation|co|company|group|holdings?|ltd|limited|'
    r'plc|s\.?a|s\.?e|ag|n\.?v|ab|asa|spa|llc|lp|adr|class [a-z])\.?$', re.I)

# Premiers mots trop generiques pour designer une entreprise a eux seuls
GENERIC_FIRST_WORDS = {
    'advanced', 'american', 'applied', 'bank', 'banco', 'british', 'canadian',
    'capital', 'central', 'china', 'chinese', 'credit', 'deutsche', 'digital',
    'eastern', 'energy', 'first', 'general', 'global', 'grupo', 'india', 'industrial',
    'international', 'japan', 'korea', 'marine', 'micro', 'national', 'northern',
    'pacific', 'pioneer', 'public', 'royal', 'saudi', 'southern', 'standard',
    'taiwan', 'texas', 'united', 'western', 'french', 'german', 'australian',
}


def clean_company_name(name):
    """'GOLDMAN SACHS GROUP INC' → 'GOLDMAN SACHS', 'Tesla, Inc.' → 'Tesla'."""
    n = re.sub(r'/[A-Za-z]{2,3}/?$', '', (name or '').strip())  # suffixe d'Etat SEC : "Inc./MD"
    prev = None
    while n and n != prev:
        prev = n
        n = NAME_SUFFIX_RE.sub('', n).strip(' ,.&')
    if n.lower().startswith('the '):
        n = n[4:]
    return n


def name_variants(name):
    """Nom nettoye + marque (1er mot) si distinctive :
    'JPMorgan Chase' → + 'JPMorgan', 'Exxon Mobil' → + 'Exxon'."""
    clean = clean_company_name(name)
    if not clean:
        return []
    variants = [clean]
    words = clean.split()
    if len(words) >= 2:
        first = words[0].strip(',.&')
        if len(first) >= 5 and first.lower() not in GENERIC_FIRST_WORDS and first[0].isalpha():
            variants.append(first)
    return variants


# ── Motifs mot entier ────────────────────────────────────────────────────

def _is_word_char(ch):
    return ch.isalnum() or ch == '_'


def py_word_pattern(text, case_sensitive=False):
    """Regex Python mot entier. Les bords non alphanumeriques ("AT&T", "S&P 500")
    ne recoivent pas de frontiere, qui echouerait sur un caractere non-mot."""
    left = r'(?<!\w)' if _is_word_char(text[0]) else ''
    right = r'(?!\w)' if _is_word_char(text[-1]) else ''
    return re.compile(left + re.escape(text) + right, 0 if case_sensitive else re.I)


def pg_escape(text):
    return re.sub(r'([\\.^$|?*+()\[\]{}-])', r'\\\1', text)


def pg_word_pattern(text):
    """Regex PostgreSQL (ARE) mot entier : \\m debut de mot, \\M fin de mot."""
    left = r'\m' if _is_word_char(text[0]) else ''
    right = r'\M' if _is_word_char(text[-1]) else ''
    return left + pg_escape(text) + right


def word_match(text, keyword):
    """Mot-cle present dans le texte comme mot entier (insensible a la casse)."""
    if not text or not keyword:
        return False
    return py_word_pattern(keyword).search(text) is not None


def compile_keywords(keywords):
    """Un seul regex mot entier pour une liste de mots-cles (insensible a la casse)."""
    parts = []
    for kw in keywords:
        kw = (kw or '').strip()
        if not kw:
            continue
        left = r'(?<!\w)' if _is_word_char(kw[0]) else ''
        right = r'(?!\w)' if _is_word_char(kw[-1]) else ''
        parts.append(left + re.escape(kw) + right)
    if not parts:
        return None
    return re.compile('|'.join(parts), re.I)


def pg_keywords_pattern(keywords):
    """Alternative PostgreSQL mot entier, a utiliser avec ~*."""
    parts = [pg_word_pattern(kw) for kw in keywords if kw]
    return '(' + '|'.join(parts) + ')' if parts else None


# Mots-clés des secteurs de l'Investo-Meter, en mots entiers : Facteur Z (titres d'articles et posts sociaux), couverture
# de presse par secteur du module des signaux faibles (`med.sector_share`, addendum 128). Table unique.
SECTOR_KEYWORDS = {
    'energy':  ['oil', 'gas', 'petrol', 'energy', 'nuclear', 'uranium',
                'pétrole', 'gaz', 'énergie', 'nucléaire', 'opep', 'opec'],
    # 'or', 'argent', 'fer' retires : conjonction, monnaie, homonymes trop frequents
    'metals':  ['copper', 'aluminium', 'aluminum', 'steel', 'metal', 'metals', 'gold',
                'silver', 'iron ore', 'cuivre', 'acier', 'métal', 'métaux', 'minerai de fer'],
    'rare':    ['rare earth', 'rare earths', 'cobalt', 'lithium', 'mining', 'neodymium',
                'terre rare', 'terres rares', 'minerai critique', 'critical mineral',
                'critical minerals'],
    'semi':    ['chip', 'chips', 'chipmaker', 'semiconductor', 'semiconductors', 'tsmc',
                'nvidia', 'intel', 'foundry', 'semi-conducteur', 'semi-conducteurs',
                'puce', 'puces', 'microprocesseur'],
    'agri':    ['wheat', 'grain', 'grains', 'food', 'corn', 'soy', 'soybean', 'agriculture',
                'blé', 'céréale', 'céréales', 'maïs', 'soja', 'alimentaire'],
    'defense': ['defense', 'military', 'weapon', 'missile', 'army', 'nato',
                'défense', 'militaire', 'arme', 'armée', 'otan'],
    # 'who' retire : pronom anglais omnipresent (l'OMS reste via 'oms')
    'tech':    ['software', 'logiciel', 'logiciels', 'cloud computing', 'saas', 'cybersecurity',
                'cybersécurité', 'cyberattack', 'cyberattaque', 'artificial intelligence',
                'intelligence artificielle', 'generative ai', 'data center', 'data centers',
                'datacenter', 'microsoft', 'openai', 'alphabet', 'big tech'],
    'health':  ['pharma', 'vaccine', 'vaccines', 'drug', 'drugs', 'biotech', 'medical',
                'health', 'hospital', 'santé', 'vaccin', 'médicament', 'pharmaceutique',
                'pandémie', 'pandemic', 'oms'],
}


# ── Termes de recherche ──────────────────────────────────────────────────

# Symboles qui sont aussi des mots courants : exiges sous la forme "$SYM" ou
# "NYSE: SYM" pour ne pas remonter chaque titre en majuscules.
COMMON_WORD_SYMBOLS = {
    'ALL', 'ANY', 'ARE', 'BIG', 'BOX', 'CAN', 'CAR', 'CASH', 'CAT', 'CEO', 'DAY',
    'EAT', 'FAST', 'FUN', 'GOLD', 'GOOD', 'HAS', 'HOME', 'HUGE', 'KEY', 'LIFE',
    'LOVE', 'LOW', 'MAIN', 'NEW', 'NOW', 'ONE', 'OPEN', 'OUT', 'PEAK', 'PLAY',
    'REAL', 'RUN', 'SAFE', 'SEE', 'TEAM', 'TRUE', 'USA', 'WELL', 'WIN', 'FOR',
    'AND', 'THE', 'NATO', 'OPEC', 'IMF', 'GDP', 'CPI', 'FED', 'ECB', 'SEC',
}

_EXCHANGE_PREFIX = r'(?:NYSE|NASDAQ|Nasdaq|AMEX|TSX|LSE|Euronext|XETRA|HKEX|ASX)\s*:\s*'

_TICKER_BASE_RE = re.compile(r'^\^|(=F|=X|-USD|-EUR)$|\.[A-Z]{1,3}$')


def ticker_symbol_base(ticker):
    """'MC.PA' → 'MC', 'BTC-USD' → 'BTC', 'CL=F' → 'CL', '^GSPC' → 'GSPC'."""
    return _TICKER_BASE_RE.sub('', (ticker or '').upper())


def _case_forms(word):
    """Formes capitalisees acceptees pour une marque d'un mot."""
    forms = {word, word.upper()}
    if word.isupper() or word.islower():
        forms.add(word[0].upper() + word[1:].lower())
    else:
        forms.add(word[0].upper() + word[1:])
    return sorted(forms)


def _term(text, kind, case_sensitive, py, pg):
    return {'text': text, 'kind': kind, 'cs': case_sensitive, 'py': py, 'pg': pg}


def build_terms(ticker, name=None, curated=None):
    """Termes de recherche d'un actif.

    kind : 'name' (nom de plusieurs mots, sans casse), 'brand' (un mot, casse
    "Apple"/"APPLE"), 'symbol' (majuscules exactes), 'keyword' (mots-cles cures,
    sans casse). Retourne au plus 12 termes, du plus au moins specifique.
    """
    tk = (ticker or '').upper().strip()
    terms, seen = [], set()

    def add(term):
        key = term['text'].lower()
        if key in seen:
            return
        seen.add(key)
        terms.append(term)

    if name and name.strip() and name.strip().upper() != tk:
        variants = name_variants(name)
        # Marque courte du ticker consulte ("Ford", "LVMH") : name_variants exige
        # 5 lettres car il sert aussi aux filiales d'un graphe, ou "Chase" serait du bruit
        words = variants[0].split() if variants else []
        if len(words) >= 2 and len(variants) == 1:
            first = words[0].strip(',.&')
            if len(first) == 4 and first[0].isalpha() and first.lower() not in GENERIC_FIRST_WORDS:
                variants.append(first)
        for variant in variants:
            variant = variant.strip()
            if len(variant) < 4 or variant.upper() == tk:
                continue
            if len(variant.split()) >= 2:
                add(_term(variant, 'name', False,
                          py_word_pattern(variant), pg_word_pattern(variant)))
            else:
                forms = _case_forms(variant)
                py = re.compile(
                    (r'(?<!\w)' if _is_word_char(variant[0]) else '')
                    + '(?:' + '|'.join(re.escape(f) for f in forms) + ')'
                    + (r'(?!\w)' if _is_word_char(variant[-1]) else ''))
                pg = ((r'\m' if _is_word_char(variant[0]) else '')
                      + '(' + '|'.join(pg_escape(f) for f in forms) + ')'
                      + (r'\M' if _is_word_char(variant[-1]) else ''))
                add(_term(variant, 'brand', True, py, pg))

    for kw in curated or []:
        kw = (kw or '').strip()
        if len(kw) >= 3:
            add(_term(kw, 'keyword', False, py_word_pattern(kw), pg_word_pattern(kw)))

    base = ticker_symbol_base(tk)
    if len(base) >= 3 and base.isalnum() and any(c.isalpha() for c in base):
        if base in COMMON_WORD_SYMBOLS:
            py = re.compile(r'(?:\$|' + _EXCHANGE_PREFIX + ')' + re.escape(base) + r'(?!\w)')
            pg = r'(\$|(NYSE|NASDAQ|Nasdaq|AMEX|TSX|LSE|Euronext|XETRA|HKEX|ASX)[[:space:]]*:[[:space:]]*)' + base + r'\M'
            add(_term(base, 'symbol', True, py, pg))
        else:
            add(_term(base, 'symbol', True, py_word_pattern(base, case_sensitive=True),
                      pg_word_pattern(base)))

    return terms[:12]


# ── Pertinence ───────────────────────────────────────────────────────────

_WEIGHTS = {
    # kind : (titre, contenu)
    'name': (5, 3),
    'symbol': (4, 2),
    'keyword': (3, 1),
    'brand': (3, 1),
}

# Vocabulaire entreprise / marche (fr, en, es, de) : confirme qu'un article
# parle bien de la societe ou de l'actif et pas d'un homonyme.
CONTEXT_RE = compile_keywords([
    'shares', 'stock', 'stocks', 'earnings', 'revenue', 'profit', 'ceo', 'investors',
    'shareholders', 'market', 'markets', 'price', 'prices', 'company', 'quarter',
    'guidance', 'dividend', 'merger', 'acquisition', 'nasdaq', 'nyse', 'wall street',
    'action', 'actions', 'bourse', 'résultats', 'resultats', "chiffre d'affaires",
    'bénéfice', 'benefice', 'pdg', 'entreprise', 'groupe', 'marché', 'marche',
    'prix', 'cours', 'investisseurs', 'actionnaires', 'trimestre', 'baril', 'barrel',
    'tonne', 'futures', 'contrat', 'acciones', 'empresa', 'mercado', 'aktie', 'unternehmen',
])


def score_article(title, content, terms):
    """Score de pertinence d'un article pour un actif.

    Retourne (score, termes trouves, trouve dans le titre).
    """
    title = title or ''
    content = (content or '')[:CONTENT_CHARS]
    score = 0
    matched = []
    in_title = False
    for term in terms:
        w_title, w_content = _WEIGHTS.get(term['kind'], (3, 1))
        if term['py'].search(title):
            score += w_title
            matched.append(term['text'])
            in_title = True
        elif content:
            hits = len(term['py'].findall(content))
            if hits:
                score += w_content + (1 if hits >= 2 else 0)
                matched.append(term['text'])
    if matched and CONTEXT_RE is not None and CONTEXT_RE.search(title + ' ' + content[:3000]):
        score += 1
    return score, matched, in_title


# ── Acces base ───────────────────────────────────────────────────────────

def _col(row, idx, name):
    """Colonne d'une ligne : PgRow, sqlite3.Row, dict ou tuple."""
    if isinstance(row, dict):
        return row.get(name)
    try:
        return row[idx]
    except (IndexError, KeyError, TypeError):
        getter = getattr(row, 'get', None)
        return getter(name) if getter else None


def _parse_date(value):
    """Date naive (UTC) depuis un TIMESTAMP PostgreSQL ou une chaine ISO."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if not value:
        return None
    s = str(value).strip().replace('Z', '')
    try:
        return datetime.fromisoformat(s).replace(tzinfo=None)
    except ValueError:
        pass
    try:
        return datetime.strptime(s[:10], '%Y-%m-%d')
    except ValueError:
        return None


def _norm_title(title):
    return re.sub(r'[^0-9a-z]+', ' ', (title or '').lower()).strip()


_ARTICLE_COLS = ('id, title, LEFT(content, %d) AS content, link, pub_date, feed_url, '
                 'sentiment_score, roberta_score, detailed_sentiment, sentiment_type, analysis_model, sentiment_confidence'
                 % CONTENT_CHARS)

# Articles enregistrés sans analyse de sentiment (score 0,0 et type neutre par défaut) : le gestionnaire RSS marque
# `analysis_model = 'deferred'` quand aucun analyseur n'est disponible au moment de la collecte (cause racine relevée par
# l'administrateur : collecte sur un worker sans RoBERTa). Ils ne sont pas neutres, ils sont NON ANALYSÉS : ni la barre ni la
# pastille de la liste ne doivent les compter comme un sentiment. Une ligne marquée `deferred` mais qui porte un score non nul
# ou une confiance (ré-analyse par un script qui n'aurait pas mis à jour le marqueur) est considérée comme analysée.
# `none` : texte vide ou de moins de 10 caractères, que l'analyseur notait 0,05 (« léger biais positif », valeur inventée ;
# lot 8 de l'audit fonctionnel, 20/12/2026) et qu'il note désormais 0,0, confiance 0,0, comme les articles différés.
UNSCORED_MODELS = ('deferred', 'none')


def _query(db, sql, params):
    try:
        return db.execute_query(sql, tuple(params)) or []
    except Exception as e:
        logger.debug("[INVESTO] press query: %s", e)
        return None


def _fetch_candidates(db, terms, since, historical=False):
    """Lignes candidates (regex PostgreSQL, repli LIKE)."""
    if historical:
        where = ' OR '.join(('title ~ %s' if t['cs'] else 'title ~* %s') for t in terms)
        # Bandit B608 : fragments fixes, valeurs en parametres
        sql = ('SELECT %s FROM articles WHERE (%s) AND (pub_date <= %%s OR pub_date IS NULL) '  # nosec B608
               'ORDER BY pub_date DESC NULLS LAST LIMIT 200' % (_ARTICLE_COLS, where))
        params = [t['pg'] for t in terms] + [since]
    else:
        where = ' OR '.join(
            ('(title ~ %s OR content ~ %s)' if t['cs'] else '(title ~* %s OR content ~* %s)')
            for t in terms)
        # Bandit B608 : fragments fixes, valeurs en parametres
        sql = ('SELECT %s FROM articles WHERE (%s) AND pub_date > %%s '  # nosec B608
               'ORDER BY pub_date DESC LIMIT 400' % (_ARTICLE_COLS, where))
        params = [p for t in terms for p in (t['pg'], t['pg'])] + [since]
    rows = _query(db, sql, params)
    if rows is not None:
        return rows

    # Repli sans regex (base sans operateur ~) : le score Python filtre ensuite
    cols = _ARTICLE_COLS.replace('LEFT(content, %d) AS content' % CONTENT_CHARS, 'content')
    if historical:
        where = ' OR '.join(['LOWER(title) LIKE %s'] * len(terms))
        # Bandit B608 : fragments fixes, valeurs en parametres
        sql = ('SELECT %s FROM articles WHERE (%s) AND pub_date <= %%s '  # nosec B608
               'ORDER BY pub_date DESC LIMIT 200' % (cols, where))
        params = ['%%%s%%' % t['text'].lower() for t in terms] + [since]
    else:
        where = ' OR '.join(['(LOWER(title) LIKE %s OR LOWER(content) LIKE %s)'] * len(terms))
        # Bandit B608 : fragments fixes, valeurs en parametres
        sql = ('SELECT %s FROM articles WHERE (%s) AND pub_date > %%s '  # nosec B608
               'ORDER BY pub_date DESC LIMIT 400' % (cols, where))
        params = [p for t in terms for p in ('%%%s%%' % t['text'].lower(),) * 2] + [since]
    return _query(db, sql, params) or []


def _source_of(feed_url, link):
    for url in (feed_url, link):
        if url:
            try:
                host = urlparse(url).netloc
                if host:
                    return host.replace('www.', '')
            except Exception:
                continue
    return ''


def _score_value(row):
    score = _col(row, 6, 'sentiment_score')
    if score is None:
        score = _col(row, 7, 'roberta_score')
    try:
        return float(score) if score is not None else None
    except (TypeError, ValueError):
        return None


def _roberta_value(row):
    """Score RoBERTa de la ligne, ou None. NB : le gestionnaire RSS écrit 0,0 (et non NULL) dans `roberta_score` pour un article non
    analysé ; seule une valeur non nulle est une trace d'analyse."""
    try:
        value = _col(row, 7, 'roberta_score')
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _article_score(row):
    """Score de l'article : `sentiment_score`, ou à défaut un score RoBERTa non nul (ligne marquée `deferred` puis ré-analysée sans mise à jour du score)."""
    score = _score_value(row)
    roberta = _roberta_value(row)
    if score in (None, 0.0) and roberta not in (None, 0.0):
        return roberta
    return score


def _is_scored(row):
    """Faux seulement si l'article est marqué non analysé ET ne porte aucune trace d'analyse (score nul ou absent, confiance nulle)."""
    if _col(row, 10, 'analysis_model') not in UNSCORED_MODELS:
        return True
    score = _score_value(row)
    roberta = _roberta_value(row)
    try:
        confidence = float(_col(row, 11, 'sentiment_confidence') or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return not (score in (None, 0.0) and roberta in (None, 0.0) and confidence == 0.0)


def search_articles(db, terms, now=None):
    """Articles pertinents pour un actif, du plus recent au plus ancien.

    Retourne la liste complete des articles retenus (dicts), chacun avec
    'historical' = True au-dela de RECENT_DAYS.
    """
    if not db or not terms:
        return []
    now = now or datetime.utcnow()
    since = (now - timedelta(days=RECENT_DAYS)).isoformat()

    relevant, seen = [], set()

    def ingest(rows, historical):
        for row in rows:
            title = _col(row, 1, 'title') or ''
            key = _norm_title(title)
            if not key or key in seen:
                continue
            score, matched, in_title = score_article(title, _col(row, 2, 'content'), terms)
            if score < SCORE_THRESHOLD:
                continue
            seen.add(key)
            pub = _col(row, 4, 'pub_date')
            pub_dt = _parse_date(pub)
            scored = _is_scored(row)
            relevant.append({
                'id': _col(row, 0, 'id'),
                'title': title,
                'link': _col(row, 3, 'link') or '',
                'source': _source_of(_col(row, 5, 'feed_url'), _col(row, 3, 'link')),
                'pub_date': pub_dt.isoformat() if pub_dt else (str(pub) if pub else ''),
                'score': _article_score(row) if scored else None,
                'scored': scored,
                'sentiment': (_col(row, 8, 'detailed_sentiment') or _col(row, 9, 'sentiment_type') or '') if scored else '',
                'relevance': score,
                'matched': matched,
                'in_title': in_title,
                'historical': historical or (pub_dt is not None and pub_dt < now - timedelta(days=RECENT_DAYS)),
            })

    ingest(_fetch_candidates(db, terms, since), False)
    if len(relevant) < MIN_RELEVANT:
        ingest(_fetch_candidates(db, terms, since, historical=True), True)

    relevant.sort(key=lambda a: a['pub_date'] or '', reverse=True)
    return relevant


def search_social(db, terms, now=None):
    """Posts sociaux pertinents (7 jours), meme appariement que les articles."""
    if not db or not terms:
        return []
    now = now or datetime.utcnow()
    since = (now - timedelta(days=SOCIAL_DAYS)).isoformat()
    where = ' OR '.join(
        ('(title ~ %s OR content ~ %s)' if t['cs'] else '(title ~* %s OR content ~* %s)')
        for t in terms)
    # Bandit B608 : fragments fixes, valeurs en parametres
    cols = 'title, LEFT(content, 2000) AS content, sentiment_score, source_type, sentiment_type, sentiment_confidence'
    sql = ('SELECT %s FROM social_posts WHERE (%s) AND pub_date > %%s AND sentiment_score IS NOT NULL '  # nosec B608
           'ORDER BY pub_date DESC LIMIT 300' % (cols, where))
    rows = _query(db, sql, [p for t in terms for p in (t['pg'], t['pg'])] + [since]) or []
    posts = []
    for row in rows:
        text = ((_col(row, 0, 'title') or '') + ' ' + (_col(row, 1, 'content') or '')).strip()
        # Posts courts : le texte entier compte comme un titre
        score, _, _ = score_article(text[:600], '', terms)
        if score < SCORE_THRESHOLD:
            continue
        try:
            s = float(_col(row, 2, 'sentiment_score'))
        except (TypeError, ValueError):
            continue
        # Un post collecté est enregistré à 0,0 / neutre / confiance 0, puis ré-analysé par lots (`reanalyze_neutral_loop`) : tant qu'il
        # n'est pas passé, ce 0,0 n'est pas un sentiment. La boucle écrit une confiance d'au moins 0,15 sur tout post analysé : un post
        # neutre à 0,0 mais de confiance non nulle a bien été analysé (la boucle, elle, le sélectionnerait encore : critère moins précis).
        kind = _col(row, 4, 'sentiment_type')
        try:
            confidence = float(_col(row, 5, 'sentiment_confidence') or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        posts.append({'score': s, 'source': _col(row, 3, 'source_type') or '',
                      'scored': not (s == 0.0 and kind in ('neutral', None, '') and confidence == 0.0)})
    return posts


def _bucket(score):
    if score > 0.15:
        return 'positive'
    if score >= 0:
        return 'neutral_positive'
    if score >= -0.15:
        return 'neutral_negative'
    return 'negative'


def sentiment_breakdown(articles, social_posts, now=None):
    """Barre de sentiment calculee sur les MEMES articles que la liste.

    Fenetre SENTIMENT_DAYS ; a defaut d'article recent, l'ensemble des
    articles retenus (window_days = None). Les articles et posts NON ANALYSES
    (voir UNSCORED_MODELS) ne sont comptes dans aucune part : ils sont rapportes
    a part (`unscored_count`). Retourne None sans donnees.
    """
    now = now or datetime.utcnow()
    cutoff = (now - timedelta(days=SENTIMENT_DAYS)).isoformat()
    scored = [a for a in articles if a.get('score') is not None]
    unscored_articles = [a for a in articles if a.get('scored') is False]
    social_scored = [p for p in social_posts if p.get('scored', True)]
    unscored_social = len(social_posts) - len(social_scored)
    recent = [a for a in scored if (a.get('pub_date') or '') >= cutoff]
    unscored_recent = [a for a in unscored_articles if (a.get('pub_date') or '') >= cutoff]
    window = SENTIMENT_DAYS
    if not recent and not social_scored:
        recent, unscored_recent, window = scored, unscored_articles, None
    counts = {'positive': 0, 'neutral_positive': 0, 'neutral_negative': 0, 'negative': 0}
    sources = set()
    for a in recent:
        counts[_bucket(a['score'])] += 1
        if a.get('source'):
            sources.add(a['source'])
    for p in social_scored:
        counts[_bucket(p['score'])] += 1
        if p.get('source'):
            sources.add(p['source'])
    total = sum(counts.values())
    unscored = len(unscored_recent) + unscored_social
    if total == 0 and not unscored:
        return None
    result = {k: round(v / total * 100, 1) if total else 0.0 for k, v in counts.items()}
    result.update({
        'articles_count': len(recent),
        'social_count': len(social_scored),
        'sources_count': len(sources),
        'window_days': window,
        'unscored_count': unscored,
    })
    return result
