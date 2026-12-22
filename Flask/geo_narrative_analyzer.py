# Flask/geo_narrative_analyzer.py — Option C : graphe co-occurrence entités
import math
import re
import logging
import html
import json
from collections import defaultdict, Counter
from datetime import datetime, timedelta
from typing import Dict, List, Any, Set, Optional, Generator
import unicodedata
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)



_COMBINING_MARKS = re.compile('[\u0300-\u036f]')
_WORD_PATTERNS: Dict[str, Any] = {}


def _fold(text: str) -> str:
    """Minuscules, sans accents, apostrophes typographiques unifiees."""
    text = (text or '').replace('\u2019', "'").replace('\u2018', "'")
    return _COMBINING_MARKS.sub('', unicodedata.normalize('NFKD', text)).lower()


def _word_position(folded_text: str, name: str) -> int:
    """Position du nom (mot ou expression entiere) dans le texte replie, -1 sinon.

    La recherche par sous-chaine trouvait « inde » dans « independance »,
    « usa » dans « usage », « mali » dans « Somalie », « rome » dans
    « barometre » : presque tous les clusters partageaient l'Inde et les
    Etats-Unis, et le graphe OMEGA les reliait tous entre eux.
    """
    pattern = _WORD_PATTERNS.get(name)
    if pattern is None:
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(_fold(name)) + r"(?![a-z0-9])")
        _WORD_PATTERNS[name] = pattern
    match = pattern.search(folded_text)
    return match.start() if match else -1

class GeoNarrativeAnalyzer:
    def __init__(self, db_manager, entity_extractor=None):
        self.db_manager = db_manager
        self.entity_extractor = entity_extractor

        # Lexique géopolitique (conservé pour filtrage de pertinence)
        self.geopolitical_lexicon = {
            "sanctions", "embargo", "restrictions", "mesures punitives",
            "négociations", "pourparlers", "dialogue", "médiation",
            "coopération", "collaboration", "partenariat", "alliance",
            "conflit", "tensions", "hostilités", "affrontements",
            "sécurité", "défense", "militaire", "stratégique",
            "économie", "commercial", "financier", "investissement",
            "énergie", "ressources", "pétrole", "gaz",
            "migratoire", "réfugiés", "déplacement", "asile",
            "climat", "environnement", "écologie", "développement durable",
            "droits humains", "démocratie", "gouvernance", "état de droit",
            "santé", "pandémie", "épidémie", "crise sanitaire"
        }

        self.stop_patterns = [
            r'https?://\S+', r'www\.\S+', r'\b\d{4}\b',
            r'\b\d{1,3}\s*%\b', r'\$\d+', r'\b[A-Z]{2,5}\b',
            r'\b(ref|cf|ibid|op\.cit|et al)\b\.?',
            r'\[.*?\]', r'\(.*?\)',
        ]

        logger.info("[OK] GeoNarrativeAnalyzer initialisé (Option C — co-occurrence)")

    # -------------------------------------------------------------------------
    # Redis helpers
    # -------------------------------------------------------------------------
    def _redis_read(self, key: str) -> Optional[Any]:
        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0,
                             decode_responses=True, socket_connect_timeout=1)
            val = _r.get(key)
            return json.loads(val) if val else None
        except Exception:
            return None

    def _redis_write(self, key: str, data: Any, ttl: int = 14400):
        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0,
                             decode_responses=True, socket_connect_timeout=2)
            _r.setex(key, ttl, json.dumps(data, default=str))
        except Exception as e:
            logger.warning(f"[Redis] Écriture {key} échouée: {e}")

    # -------------------------------------------------------------------------
    # HTML / texte
    # -------------------------------------------------------------------------
    def _clean_html(self, text: str) -> str:
        if not text:
            return ""
        if '<' not in text and '>' not in text:
            return text
        try:
            soup = BeautifulSoup(text, 'html.parser')
            for script in soup(["script", "style"]):
                script.decompose()
            clean = soup.get_text(separator=' ', strip=True)
            clean = re.sub(r'\s+', ' ', clean)
            for old, new in [('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'),
                             ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'")]:
                clean = clean.replace(old, new)
            return clean.strip()
        except Exception:
            return re.sub(r'<[^>]+>', ' ', text).strip()

    def _deep_clean_text(self, text: str) -> str:
        if not text:
            return ""
        text = html.unescape(text)
        text = unicodedata.normalize('NFC', text)
        for pattern in self.stop_patterns:
            text = re.sub(pattern, ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'[^\w\sÀ-ÿ.,;:!?()\-]', ' ', text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()

    # -------------------------------------------------------------------------
    # Mapping pays
    # -------------------------------------------------------------------------
    ENTITY_TO_ISO = {
        'france': 'FR', 'paris': 'FR', 'lyon': 'FR', 'marseille': 'FR',
        'états-unis': 'US', 'etats-unis': 'US', 'usa': 'US', 'amérique': 'US',
        'washington': 'US', 'new york': 'US', 'californie': 'US', 'texas': 'US',
        'chine': 'CN', 'pékin': 'CN', 'beijing': 'CN', 'shanghai': 'CN',
        'russie': 'RU', 'moscou': 'RU', 'kremlin': 'RU',
        'ukraine': 'UA', 'kiev': 'UA', 'kyiv': 'UA',
        'allemagne': 'DE', 'berlin': 'DE',
        'royaume-uni': 'GB', 'londres': 'GB', 'angleterre': 'GB', 'écosse': 'GB',
        'italie': 'IT', 'rome': 'IT',
        'espagne': 'ES', 'madrid': 'ES',
        'canada': 'CA', 'québec': 'CA', 'ottawa': 'CA', 'toronto': 'CA',
        'brésil': 'BR', 'brasilia': 'BR',
        'inde': 'IN', 'new delhi': 'IN', 'delhi': 'IN', 'mumbai': 'IN',
        'japon': 'JP', 'tokyo': 'JP',
        'corée du sud': 'KR', 'séoul': 'KR', 'corée du nord': 'KP', 'pyongyang': 'KP',
        'iran': 'IR', 'téhéran': 'IR',
        'irak': 'IQ', 'bagdad': 'IQ',
        'israël': 'IL', 'tel-aviv': 'IL', 'jérusalem': 'IL',
        'palestine': 'PS', 'gaza': 'PS', 'cisjordanie': 'PS',
        'syrie': 'SY', 'damas': 'SY',
        'turquie': 'TR', 'ankara': 'TR', 'istanbul': 'TR',
        'égypte': 'EG', 'le caire': 'EG',
        'arabie saoudite': 'SA', 'riyad': 'SA',
        'émirats arabes unis': 'AE', 'émirats': 'AE', 'dubaï': 'AE', 'abu dhabi': 'AE',
        'éthiopie': 'ET', 'addis-abeba': 'ET',
        'afrique du sud': 'ZA', 'pretoria': 'ZA',
        'pologne': 'PL', 'varsovie': 'PL',
        'pays-bas': 'NL', 'amsterdam': 'NL', 'la haye': 'NL',
        'belgique': 'BE', 'bruxelles': 'BE',
        'suisse': 'CH', 'genève': 'CH', 'zurich': 'CH',
        'autriche': 'AT', 'vienne': 'AT',
        'grèce': 'GR', 'athènes': 'GR',
        'portugal': 'PT', 'lisbonne': 'PT',
        'suède': 'SE', 'stockholm': 'SE',
        'norvège': 'NO', 'oslo': 'NO',
        'finlande': 'FI', 'helsinki': 'FI',
        'danemark': 'DK', 'copenhague': 'DK',
        'mexique': 'MX', 'mexico': 'MX',
        'argentine': 'AR', 'buenos aires': 'AR',
        'colombie': 'CO', 'bogota': 'CO',
        'australie': 'AU', 'sydney': 'AU', 'canberra': 'AU',
        'taïwan': 'TW', 'taipei': 'TW',
        'sénégal': 'SN', 'dakar': 'SN',
        'mali': 'ML', 'bamako': 'ML',
        'burkina faso': 'BF', 'ouagadougou': 'BF', 'burkina': 'BF',
        'niger': 'NE', 'niamey': 'NE',
        'tchad': 'TD', "n'djamena": 'TD', 'ndjamena': 'TD',
        'cameroun': 'CM', 'yaoundé': 'CM',
        "côte d'ivoire": 'CI', 'abidjan': 'CI',
        'gabon': 'GA', 'libreville': 'GA',
        'congo': 'CG', 'brazzaville': 'CG',
        'rdc': 'CD', 'kinshasa': 'CD',
        'guinée': 'GN', 'conakry': 'GN',
        'madagascar': 'MG', 'antananarivo': 'MG',
        'togo': 'TG', 'lomé': 'TG',
        'bénin': 'BJ', 'cotonou': 'BJ',
        'algérie': 'DZ', 'alger': 'DZ',
        'maroc': 'MA', 'rabat': 'MA', 'casablanca': 'MA',
        'tunisie': 'TN', 'tunis': 'TN',
        'libye': 'LY', 'tripoli': 'LY',
        'soudan': 'SD', 'khartoum': 'SD',
        'nigéria': 'NG', 'nigeria': 'NG', 'lagos': 'NG', 'abuja': 'NG',
        'somalie': 'SO', 'mogadiscio': 'SO',
        'kenya': 'KE', 'nairobi': 'KE',
        # Anglais courants
        'china': 'CN', 'russia': 'RU', 'germany': 'DE',
        'italy': 'IT', 'spain': 'ES', 'brazil': 'BR',
        'india': 'IN', 'japan': 'JP', 'iran': 'IR', 'iraq': 'IQ',
        'israel': 'IL', 'syria': 'SY', 'turkey': 'TR', 'egypt': 'EG',
        'united states': 'US', 'united kingdom': 'GB',
        'south korea': 'KR', 'north korea': 'KP',
        'saudi arabia': 'SA', 'south africa': 'ZA',
        'taiwan': 'TW', 'pakistan': 'PK', 'afghanistan': 'AF',
        'yemen': 'YE', 'lebanon': 'LB', 'liban': 'LB', 'beyrouth': 'LB',
        'libya': 'LY', 'sudan': 'SD', 'somalia': 'SO',
        'morocco': 'MA', 'algeria': 'DZ', 'tunisia': 'TN',
        'ethiopia': 'ET', 'kenya': 'KE',
    }

    # Entités à ignorer (trop génériques, provoquent du bruit)
    _ENTITY_BLACKLIST = {
        'le', 'la', 'les', 'un', 'une', 'des', 'est', 'sont',
        'the', 'a', 'an', 'is', 'are', 'was', 'were',
        'reuters', 'afp', 'ap', 'bbc', 'cnn', 'rfi',
        'http', 'https', 'www', 'com', 'org', 'fr',
        'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche',
        'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
        'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
        'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre',
    }

    def _extract_countries_from_text(self, text: str) -> Set[str]:
        """Extrait les codes ISO des pays mentionnés via SpaCy NER + dictionnaire."""
        countries = set()
        text_lower = text.lower()

        if self.entity_extractor:
            try:
                self.entity_extractor._ensure_model()
            except Exception:
                pass
        if self.entity_extractor and getattr(self.entity_extractor, 'nlp', None):
            try:
                doc = self.entity_extractor.nlp(text[:1000])
                for ent in doc.ents:
                    if ent.label_ in ('GPE', 'LOC'):
                        iso = self.ENTITY_TO_ISO.get(ent.text.lower())
                        if iso:
                            countries.add(iso)
            except Exception:
                pass

        folded = _fold(text_lower)
        for name, iso in self.ENTITY_TO_ISO.items():
            if _word_position(folded, name) >= 0:
                countries.add(iso)

        return countries

    # -------------------------------------------------------------------------
    # Pipeline principal — Option C
    # -------------------------------------------------------------------------
    def detect_transnational_patterns(self, days=7, min_countries=2,
                                      force_compute=False) -> List[Dict]:
        """Détecte les patterns transnationaux par co-occurrence d'entités.

        - force_compute=False (gunicorn) : lecture Redis, fallback si absent
        - force_compute=True  (Celery)   : pipeline NER complet, écriture Redis
        """
        redis_key = f"geo_narrative:patterns:{days}:{min_countries}"

        # Mode lecture (gunicorn) — jamais de NER
        if not force_compute:
            cached = self._redis_read(redis_key)
            if cached:
                return cached
            logger.info("[NARRATIVE] Cache Redis absent, retour fallback")
            return self._get_fallback_patterns()

        # Mode compute (Celery)
        try:
            logger.info(f"[NARRATIVE] Compute Option C — {days}j, min {min_countries} pays")
            graph_state = self._compute_graph(days)

            if not graph_state['cooccurrence']:
                logger.warning("[NARRATIVE] Graphe vide, aucune co-occurrence détectée")
                return self._get_fallback_patterns()

            clusters = self._detect_entity_clusters(graph_state, min_countries)
            if not clusters:
                logger.warning("[NARRATIVE] Aucun cluster transnational trouvé")
                return self._get_fallback_patterns()

            patterns = self._format_clusters(clusters, graph_state, days)
            patterns.sort(key=lambda p: p['strength'], reverse=True)
            patterns = patterns[:50]

            self._redis_write(redis_key, patterns, ttl=14400)
            self._redis_write('geo_narrative:last_computed',
                              datetime.utcnow().isoformat(), ttl=86400)

            logger.info(f"[NARRATIVE] {len(patterns)} patterns → Redis ({redis_key})")
            return patterns

        except Exception as e:
            logger.error(f"[NARRATIVE] Erreur compute: {e}", exc_info=True)
            return self._get_fallback_patterns()

    def _compute_graph(self, days: int) -> Dict:
        """Construit le graphe de co-occurrence par batches d'articles."""
        state = {
            'cooccurrence': Counter(),         # (ent_a, ent_b) → count
            'entity_countries': defaultdict(set),  # ent → {ISO, ...}
            'entity_types': Counter(),         # (ent, type) → count
            'entity_timestamps': defaultdict(list),  # ent → [pub_date, ...]
            'total_articles': 0,
            'articles_with_entities': 0,
        }

        nlp = None
        if self.entity_extractor:
            try:
                self.entity_extractor._ensure_model()
                nlp = self.entity_extractor.nlp
            except Exception as e:
                logger.warning(f"[NARRATIVE] SpaCy non disponible: {e}")

        for batch in self._get_recent_articles_batched(days, batch_size=500):
            state['total_articles'] += len(batch)

            # Préparer les textes pour nlp.pipe
            texts = []
            articles_meta = []
            for article in batch:
                title = self._clean_html(article.get('title', ''))
                content = self._clean_html(article.get('content', ''))
                detect_text = f"{title}. {content[:800]}"
                countries = self._extract_countries_from_text(detect_text)
                if not countries:
                    continue
                texts.append(detect_text)
                articles_meta.append({
                    'countries': countries,
                    'pub_date': article.get('pub_date', ''),
                })

            if not texts or not nlp:
                continue

            # NER par batch via nlp.pipe (plus rapide que nlp(text) en boucle)
            try:
                docs = nlp.pipe(texts, batch_size=50, disable=['parser', 'lemmatizer'])
            except Exception as e:
                logger.warning(f"[NARRATIVE] nlp.pipe échoué: {e}")
                continue

            for doc, meta in zip(docs, articles_meta):
                entities = self._extract_entities_from_doc(doc)
                if len(entities) < 2:
                    continue

                state['articles_with_entities'] += 1
                ent_list = list(entities.keys())

                # Enregistrer les co-occurrences (paires)
                for i in range(len(ent_list)):
                    e_a = ent_list[i]
                    # Enregistrer pays et timestamps pour chaque entité
                    state['entity_countries'][e_a].update(meta['countries'])
                    state['entity_timestamps'][e_a].append(meta['pub_date'])
                    state['entity_types'][(e_a, entities[e_a])] += 1

                    for j in range(i + 1, len(ent_list)):
                        e_b = ent_list[j]
                        pair = tuple(sorted([e_a, e_b]))
                        state['cooccurrence'][pair] += 1

            logger.debug(f"[NARRATIVE] Batch traité: {len(texts)} articles avec entités")

        logger.info(
            f"[NARRATIVE] Graphe: {state['total_articles']} articles, "
            f"{state['articles_with_entities']} avec entités, "
            f"{len(state['cooccurrence'])} paires co-occurrentes, "
            f"{len(state['entity_countries'])} entités uniques"
        )
        return state

    def _extract_entities_from_doc(self, doc) -> Dict[str, str]:
        """Extrait les entités nommées d'un doc SpaCy. Retourne {entity_text: type}."""
        entities = {}
        label_map = {
            'PER': 'person', 'PERSON': 'person',
            'ORG': 'organization',
            'GPE': 'location', 'LOC': 'location',
            'NORP': 'group', 'MISC': 'group',
        }

        for ent in doc.ents:
            etype = label_map.get(ent.label_)
            if not etype:
                continue
            text = ent.text.strip()
            if len(text) < 2 or len(text) > 60:
                continue
            # Normaliser : title case, strip
            normalized = text.title()
            if normalized.lower() in self._ENTITY_BLACKLIST:
                continue
            # Ignorer les entités purement numériques
            if re.match(r'^[\d\s.,%€$]+$', normalized):
                continue
            entities[normalized] = etype

        return entities

    # -------------------------------------------------------------------------
    # Articles — lecture paginée
    # -------------------------------------------------------------------------
    def _get_recent_articles_batched(self, days: int,
                                     batch_size: int = 500) -> Generator:
        """Génère les articles récents par batches paginés."""
        if not self.db_manager:
            return

        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
        offset = 0
        max_total = 15000  # cap raisonnable

        while offset < max_total:
            try:
                conn = self.db_manager.get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, title, content, feed_url, pub_date
                    FROM articles
                    WHERE pub_date >= ?
                      AND content IS NOT NULL
                      AND LENGTH(content) > 200
                    ORDER BY pub_date DESC
                    LIMIT ? OFFSET ?
                """, (cutoff, batch_size, offset))

                rows = cursor.fetchall()
                conn.close()

                if not rows:
                    break

                batch = []
                for row in rows:
                    batch.append({
                        "id": row[0],
                        "title": row[1] or "",
                        "content": row[2] or "",
                        "feed_url": row[3] or "",
                        "pub_date": row[4] or "",
                    })

                yield batch
                offset += batch_size

                if len(rows) < batch_size:
                    break

            except Exception as e:
                logger.error(f"[NARRATIVE] Erreur SQL batch offset={offset}: {e}")
                break

    # -------------------------------------------------------------------------
    # Articles groupés par pays — détection Python (compatibilité PostgreSQL)
    # -------------------------------------------------------------------------

    # Mapping mots-clés → code ISO (minuscule, sans accents pour le matching)
    _COUNTRY_KW = {
        'FR': ['france', 'paris', 'macron', 'élysée', 'elysee'],
        'US': ['états-unis', 'etats-unis', 'united states', 'washington', 'biden', 'trump', 'usa'],
        'CN': ['chine', 'china', 'pékin', 'beijing', 'xi jinping'],
        'RU': ['russie', 'russia', 'moscou', 'moscow', 'poutine', 'putin', 'kremlin'],
        'UA': ['ukraine', 'kiev', 'kyiv', 'zelensky'],
        'DE': ['allemagne', 'germany', 'berlin', 'scholz'],
        'UK': ['royaume-uni', 'britain', 'london', 'londres'],
        'BR': ['brésil', 'bresil', 'brazil', 'brasilia', 'lula'],
        'IN': ['inde', 'india', 'new delhi', 'modi'],
        'IR': ['iran', 'téhéran', 'tehran'],
        'SA': ['arabie saoudite', 'saudi', 'riyad', 'riyadh'],
        'IL': ['israël', 'israel', 'tel aviv', 'netanyahu'],
        'PS': ['palestine', 'gaza', 'hamas', 'cisjordanie'],
        'SY': ['syrie', 'syria', 'damas', 'damascus'],
        'EG': ['égypte', 'egypte', 'egypt', 'le caire', 'cairo'],
        'TR': ['turquie', 'turkey', 'ankara', 'erdogan'],
        'KP': ['corée du nord', 'north korea', 'pyongyang', 'kim jong'],
        'TW': ['taïwan', 'taiwan', 'taipei'],
        'ML': ['mali', 'bamako'],
        'BF': ['burkina faso', 'burkina', 'ouagadougou'],
        'NE': ['niger', 'niamey'],
        'TD': ['tchad', 'chad', 'ndjamena'],
        'CD': ['rdc', 'congo démocratique', 'kinshasa'],
        'ET': ['éthiopie', 'ethiopie', 'ethiopia', 'addis'],
        'SD': ['soudan', 'sudan', 'khartoum'],
        'LY': ['libye', 'libya', 'tripoli'],
        'CA': ['canada', 'ottawa', 'québec', 'quebec', 'trudeau'],
        'JP': ['japon', 'japan', 'tokyo'],
        'AU': ['australie', 'australia', 'canberra'],
        'IT': ['italie', 'italy', 'rome', 'roma'],
        'ES': ['espagne', 'spain', 'madrid'],
        'PL': ['pologne', 'poland', 'varsovie', 'warsaw'],
        'ZA': ['afrique du sud', 'south africa', 'pretoria'],
        'AE': ['émirats', 'emirats', 'emirates', 'abu dhabi', 'dubaï', 'dubai'],
        'MX': ['mexique', 'mexico'],
    }

    def _get_recent_articles_by_country(self, days: int,
                                         max_articles: int = 2000) -> Dict[str, List[Dict]]:
        """
        Récupère les articles récents groupés par pays.
        Détection côté Python (pas de LIKE SQL) pour compatibilité PostgreSQL.
        """
        result = defaultdict(list)
        count = 0

        for batch in self._get_recent_articles_batched(days, batch_size=500):
            for article in batch:
                if count >= max_articles:
                    break
                country = self._detect_country(article)
                if country:
                    result[country].append(article)
                    count += 1
            if count >= max_articles:
                break

        return dict(result)

    def _detect_country(self, article: Dict) -> Optional[str]:
        """Détecte le pays principal d'un article par mots-clés."""
        text = _fold(f"{article.get('title', '')} {article.get('feed_url', '')}")
        best = None
        best_pos = len(text) + 1  # position la plus précoce gagne

        for code, keywords in self._COUNTRY_KW.items():
            for kw in keywords:
                pos = _word_position(text, kw)
                if pos != -1 and pos < best_pos:
                    best = code
                    best_pos = pos
                    break  # premier kw trouvé pour ce pays suffit

        return best

    # -------------------------------------------------------------------------
    # Clusters — Union-Find sur co-occurrences
    # -------------------------------------------------------------------------
    def _detect_entity_clusters(self, state: Dict,
                                min_countries: int) -> List[Dict]:
        """Détecte les clusters d'entités via union-find sur les co-occurrences."""
        cooccurrence = state['cooccurrence']
        entity_countries = state['entity_countries']

        # Filtrer : garder seulement les paires avec co-occurrence ≥ 2
        significant_pairs = {pair: cnt for pair, cnt in cooccurrence.items() if cnt >= 2}
        if not significant_pairs:
            return []

        # Union-Find
        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for (e_a, e_b) in significant_pairs:
            parent.setdefault(e_a, e_a)
            parent.setdefault(e_b, e_b)
            union(e_a, e_b)

        # Regrouper par cluster
        clusters_map = defaultdict(set)
        for ent in parent:
            clusters_map[find(ent)].add(ent)

        # Filtrer par spread pays minimum
        valid_clusters = []
        for root, members in clusters_map.items():
            all_countries = set()
            for m in members:
                all_countries.update(entity_countries.get(m, set()))

            if len(all_countries) < min_countries:
                continue

            # Calculer le poids total des co-occurrences internes
            total_coocc = 0
            for (a, b), cnt in significant_pairs.items():
                if a in members and b in members:
                    total_coocc += cnt

            valid_clusters.append({
                'members': members,
                'countries': all_countries,
                'total_cooccurrences': total_coocc,
            })

        # Trier par nombre de pays × co-occurrences
        valid_clusters.sort(
            key=lambda c: (len(c['countries']), c['total_cooccurrences']),
            reverse=True
        )

        return valid_clusters[:60]

    # -------------------------------------------------------------------------
    # Trending temporel
    # -------------------------------------------------------------------------
    def _compute_temporal_trend(self, entity_timestamps: Dict[str, List[str]],
                                members: Set[str],
                                days: int) -> Dict:
        """Calcule le trend temporel d'un cluster."""
        now = datetime.utcnow()
        cutoff_3d = now - timedelta(days=min(3, days))
        cutoff_full = now - timedelta(days=days)

        count_3d = 0
        count_full = 0

        for m in members:
            for ts_str in entity_timestamps.get(m, []):
                try:
                    if isinstance(ts_str, str):
                        ts = datetime.fromisoformat(ts_str.replace('Z', '+00:00').split('+')[0])
                    else:
                        ts = ts_str
                    if ts >= cutoff_full:
                        count_full += 1
                    if ts >= cutoff_3d:
                        count_3d += 1
                except Exception:
                    count_full += 1

        ratio = count_3d / max(count_full, 1)

        if ratio > 0.55:
            trend = "emerging"
        elif ratio < 0.25:
            trend = "fading"
        else:
            trend = "stable"

        return {'trend': trend, 'trending_score': round(ratio, 3)}

    # -------------------------------------------------------------------------
    # Scoring multi-facteur
    # -------------------------------------------------------------------------
    def _score_pattern(self, country_count: int, entity_diversity: int,
                       recency_ratio: float, total_cooccurrences: int) -> float:
        """Score 1-10 non saturé."""
        spread = min(5.0, country_count * 0.7)
        diversity = min(2.5, entity_diversity * 0.5)
        recency = recency_ratio * 2.0
        volume = min(0.5, math.log1p(total_cooccurrences) * 0.1)
        return round(min(10.0, spread + diversity + recency + volume), 1)

    # -------------------------------------------------------------------------
    # Formatage des clusters → patterns (format rétro-compatible)
    # -------------------------------------------------------------------------
    def _format_clusters(self, clusters: List[Dict], state: Dict,
                         days: int) -> List[Dict]:
        """Convertit les clusters en format pattern standard."""
        entity_types = state['entity_types']
        entity_countries = state['entity_countries']
        entity_timestamps = state['entity_timestamps']

        patterns = []
        for cluster in clusters:
            members = cluster['members']
            countries = sorted(cluster['countries'])

            # Label : top-3 entités par spread pays × co-occurrence
            member_scores = []
            for m in members:
                spread = len(entity_countries.get(m, set()))
                member_scores.append((m, spread))
            member_scores.sort(key=lambda x: x[1], reverse=True)
            label = ' · '.join(m for m, _ in member_scores[:3])

            # Entités par type
            entities_by_type = defaultdict(list)
            for m in members:
                # Trouver le type dominant
                best_type = 'group'
                best_count = 0
                for (ent, etype), cnt in entity_types.items():
                    if ent == m and cnt > best_count:
                        best_type = etype
                        best_count = cnt
                entities_by_type[best_type].append(m)

            # Diversité = nombre de types d'entités distincts
            entity_diversity = len(entities_by_type)

            # Trend temporel
            trend_info = self._compute_temporal_trend(
                entity_timestamps, members, days
            )

            # Score multi-facteur
            strength = self._score_pattern(
                country_count=len(countries),
                entity_diversity=entity_diversity,
                recency_ratio=trend_info['trending_score'],
                total_cooccurrences=cluster['total_cooccurrences'],
            )

            patterns.append({
                "pattern": label,
                "countries": countries,
                "country_count": len(countries),
                "total_occurrences": cluster['total_cooccurrences'],
                "strength": strength,
                "entities": {
                    "locations": entities_by_type.get('location', [])[:5],
                    "organizations": entities_by_type.get('organization', [])[:5],
                    "persons": entities_by_type.get('person', [])[:5],
                    "groups": entities_by_type.get('group', [])[:3],
                    "events": [],
                    "all_entities": [m for m, _ in member_scores[:10]],
                },
                "first_detected": datetime.utcnow().isoformat(),
                "trend": trend_info['trend'],
                "trending_score": trend_info['trending_score'],
            })

        return patterns

    # -------------------------------------------------------------------------
    # Fallback
    # -------------------------------------------------------------------------
    def _get_fallback_patterns(self) -> List[Dict]:
        return []

    # -------------------------------------------------------------------------
    # Export CSV
    # -------------------------------------------------------------------------
    def export_patterns_to_csv(self, patterns: List[Dict]) -> str:
        import csv
        import io

        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow([
            'Pattern', 'Pays', 'Nombre_Pays', 'Occurrences',
            'Force', 'Entités', 'Trend', 'Date_Detection'
        ])
        for p in patterns:
            writer.writerow([
                p.get('pattern', ''),
                ','.join(p.get('countries', [])),
                p.get('country_count', 0),
                p.get('total_occurrences', 0),
                p.get('strength', 0),
                ','.join(p.get('entities', {}).get('all_entities', [])[:5]),
                p.get('trend', ''),
                p.get('first_detected', '')
            ])
        return output.getvalue()
