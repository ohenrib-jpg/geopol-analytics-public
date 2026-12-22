"""
Base de données résiliente pour Archiviste v4.0

Gère :
- Mémoires de recherche (research_memories)
- Associations d'articles (article_associations)
- Enrichissements thématiques (thematic_enrichment)
- Articles archivés (archived_articles)
"""

import sqlite3
import json
import logging
import re
import threading
import unicodedata
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
import os

logger = logging.getLogger(__name__)


_COMBINING_MARKS = re.compile('[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]')

# Retour d'experience sur une chaine causale (validation manuelle, issue d'un trade) :
# effet sur sa confiance, borne
VALIDATION_STEP = 0.02
INVALIDATION_STEP = 0.03
CONFIDENCE_FLOOR = 0.05
CONFIDENCE_CEILING = 0.99


def fold_text(text) -> str:
    """Minuscules, sans accents, apostrophes typographiques unifiees.

    Les lexiques et les chaines semees sont souvent ecrits sans accents
    (« petrole », « geopolitique ») alors que les textes ingeres en portent
    (« pétrole ») : toute comparaison passe par cette forme commune.
    Appelee par SQLite sur chaque section lors d'une recherche : texte ASCII
    renvoye tel quel, diacritiques retires par expression reguliere.
    """
    if text is None:
        return ''
    text = str(text)
    if text.isascii():
        return text.lower()
    text = text.replace('\u2019', "'").replace('\u2018', "'")
    return _COMBINING_MARKS.sub('', unicodedata.normalize('NFKD', text)).lower()


# geopol_fold dans SQLite (lot 6 de l'audit fonctionnel, 20/12/2026) : une exception levée pendant l'appel de la fonction
# Python (la limite souple de Celery tombe là pendant un balayage plein texte) ressort de SQLite sous le seul message
# « user-defined function raised exception », sans son type ; les recherches l'avalaient et rendaient une liste vide,
# qu'OMEGA lisait comme l'absence de précédent (A18 : 130 fois en 30 jours dans geopol-worker ; aucune depuis C1, A24).
_UDF_ERROR = threading.local()


def _fold_sql(text) -> str:
    try:
        return fold_text(text)
    except BaseException as e:
        _UDF_ERROR.exc = e
        raise


def _search_failed(exc) -> BaseException:
    """Exception réelle d'une recherche : celle levée dans geopol_fold si SQLite l'a masquée. La limite souple de
    Celery remonte à l'appelant (une recherche interrompue n'est pas une recherche vide)."""
    inner = getattr(_UDF_ERROR, 'exc', None)
    _UDF_ERROR.exc = None
    if not (isinstance(exc, sqlite3.OperationalError) and 'user-defined function raised exception' in str(exc)):
        inner = None                    # l'erreur ne vient pas de geopol_fold : une exception notée plus tôt n'est pas la sienne
    for e in (exc, inner):
        if e is not None and type(e).__name__ == 'SoftTimeLimitExceeded':
            raise e
    return inner or exc


_ACCENT_CLASSES = {
    'a': 'aàâäáãå', 'e': 'eéèêë', 'i': 'iîïíì', 'o': 'oôöóòõ', 'u': 'uùûüú',
    'c': 'cç', 'n': 'nñ', 'y': 'yÿý',
}


def term_stem(term: str) -> str:
    """Terme replié, sans -s final (« crises » trouve aussi « crise »)."""
    term = fold_text(term).strip()
    return term[:-1] if len(term) > 4 and term.endswith('s') else term


def word_pattern(term: str) -> 're.Pattern':
    """Motif d'un terme replié (fold_text) : mot entier, accents et casse indifférents,
    pluriel en -s, -x ou -es toléré. Appliqué au texte d'origine, il situe l'extrait."""
    term = term_stem(term)
    body = ''.join(f'[{_ACCENT_CLASSES[ch]}]' if ch in _ACCENT_CLASSES else re.escape(ch)
                   for ch in term)
    return re.compile(rf'(?<!\w){body}(?:s|x|es)?(?!\w)', re.IGNORECASE)


STOPWORDS = frozenset({
    'les', 'des', 'une', 'aux', 'par', 'pour', 'sur', 'dans', 'avec', 'sans', 'est', 'sont',
    'que', 'qui', 'pas', 'plus', 'ses', 'son', 'leur', 'leurs', 'cette', 'ces', 'entre',
    'the', 'and', 'for', 'with', 'from', 'into', 'over', 'that', 'this', 'are', 'was', 'were',
})


def term_variants(term: str) -> List[str]:
    """Terme replié et ses équivalents français/anglais (lexique du graphe OMEGA :
    « oil » et « pétrole », « war » et « guerre »...)."""
    term = fold_text(term).strip()
    try:
        from Flask.lib.omega_graph import _TERM_EQUIVALENTS
    except Exception:
        return [term]
    canonical = _TERM_EQUIVALENTS.get(term, term)
    group = {term, canonical}
    group.update(k for k, v in _TERM_EQUIVALENTS.items() if v == canonical)
    return sorted(group)


def excerpt(text: str, position: int, width: int = 320) -> str:
    """Extrait d'environ `width` caractères autour d'une position."""
    if not text:
        return ''
    start = max(0, position - width // 3)
    end = min(len(text), start + width)
    snippet = ' '.join(text[start:end].split())
    return ('\u2026 ' if start > 0 else '') + snippet + (' \u2026' if end < len(text) else '')


@dataclass
class ResearchMemory:
    """Mémoire de recherche qui s'affine avec le temps"""
    query_signature: str
    theme_id: int
    period_key: str
    selected_articles: List[str]  # IDs des articles sélectionnés
    relevance_scores: List[float]
    temporal_markers: List[str]  # Marqueurs temporels
    thematic_tags: List[str]
    reuse_count: int = 0
    cumulative_score: float = 0.0
    enrichment_level: int = 0
    quality_score: float = 0.0
    created_at: Optional[str] = None
    last_enhanced: Optional[str] = None


class ArchivisteDatabaseV4:
    """
    Base de données pour Archiviste v4.0 avec système de mémoire résiliente
    """

    def __init__(self, db_manager=None, db_path: str = None):
        """
        Initialise la base de données

        Args:
            db_manager: DatabaseManager existant (optionnel)
            db_path: Chemin vers la base SQLite (si db_manager non fourni)
        """
        self.db_manager = db_manager

        # Utiliser un chemin absolu dynamique basé sur instance_dir
        if db_path is None:
            from Flask.database_paths import get_database_path
            db_path = get_database_path('archiviste_v4.db')

        self.db_path = db_path

        # Créer le dossier instance si nécessaire
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

        self._init_database()

    def _get_connection(self) -> sqlite3.Connection:
        """Retourne une connexion SQLite thread-local (créée à la demande)"""
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, timeout=30)
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            # Comparaisons insensibles aux accents et a la casse (LIKE de SQLite
            # ne replie ni les accents ni les majuscules hors ASCII)
            self._local.conn.create_function('geopol_fold', 1, _fold_sql, deterministic=True)
        return self._local.conn

    def _init_database(self):
        """Initialise les tables de la base de données"""
        self._local = threading.local()
        self._pool_lock = threading.Lock()

        # Créer une connexion directe pour l'initialisation
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Table des mémoires de recherche
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS research_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query_signature TEXT UNIQUE,
                theme_id INTEGER,
                period_key TEXT,
                selected_articles TEXT,      -- JSON: liste des IDs
                relevance_scores TEXT,        -- JSON: scores
                temporal_markers TEXT,        -- JSON: patterns temporels
                thematic_tags TEXT,           -- JSON: tags thématiques
                reuse_count INTEGER DEFAULT 0,
                cumulative_score REAL DEFAULT 0.0,
                enrichment_level INTEGER DEFAULT 0,
                quality_score REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_enhanced TIMESTAMP,
                UNIQUE(query_signature)
            )
        """)

        # Table des associations d'articles
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS article_associations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_article_id TEXT,
                associated_article_id TEXT,
                association_type TEXT,        -- thematic, temporal, semantic
                strength REAL,
                confirmed_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(source_article_id, associated_article_id, association_type)
            )
        """)

        # Table d'enrichissement thématique
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS thematic_enrichment (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                theme_id INTEGER,
                period_key TEXT,
                discovered_patterns TEXT,     -- JSON
                refined_keywords TEXT,        -- JSON
                temporal_markers TEXT,        -- JSON
                confidence_score REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(theme_id, period_key)
            )
        """)

        # Table des articles archivés
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS archived_articles (
                id TEXT PRIMARY KEY,
                title TEXT,
                url TEXT,
                date TEXT,
                year INTEGER,
                newspaper TEXT,
                description TEXT,
                source_name TEXT,             -- google_news_archive, chronicling_america, etc.
                relevance_score REAL,
                source_quality REAL,
                geopolitical_relevance REAL,
                keywords_found TEXT,          -- JSON
                sentiment_data TEXT,          -- JSON: résultats RoBERTa
                metadata TEXT,                -- JSON: autres métadonnées
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ── Phase I : Documents ingérés (PDFs SOURCES/, rapports, etc.) ──
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS document_content (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL,
                source_file TEXT NOT NULL,
                page INTEGER,
                section_title TEXT,
                text_content TEXT NOT NULL,
                keywords TEXT,
                asset_classes TEXT,
                crisis_types TEXT,
                mechanisms TEXT,
                ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(source_file, page, section_title)
            )
        """)

        # Provenance des documents déposés (dépôt manuel, collecte hors du serveur) : origine, catégorie, date, empreinte
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS document_provenance (
                document_id TEXT PRIMARY KEY,
                source_file TEXT NOT NULL,
                source TEXT,
                url TEXT,
                category TEXT,
                collected_at TEXT,
                method TEXT,
                sha256 TEXT,
                ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ── Phase I : Chaînes causales (Boyer + crises + découvertes) ──
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS causal_chains (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chain_id TEXT UNIQUE NOT NULL,
                cause TEXT NOT NULL,
                effect TEXT NOT NULL,
                mechanism TEXT,
                confidence REAL DEFAULT 0.5,
                source_type TEXT DEFAULT 'seeded',
                source_document TEXT,
                keywords TEXT,
                asset_classes TEXT,
                historical_examples TEXT,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_validated TIMESTAMP,
                validation_count INTEGER DEFAULT 0,
                invalidation_count INTEGER DEFAULT 0
            )
        """)

        # Indexes pour performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_memories_theme_period ON research_memories(theme_id, period_key)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_memories_signature ON research_memories(query_signature)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_year ON archived_articles(year)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_source ON archived_articles(source_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_associations_source ON article_associations(source_article_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_doc_content_docid ON document_content(document_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_doc_content_source ON document_content(source_file)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_causal_chain_id ON causal_chains(chain_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_causal_source_type ON causal_chains(source_type)")

        # Chaines actuelles nees d'une analogie (OMEGA III-3) : elles expirent si la
        # variation qui les a fait naitre n'est plus confirmee (bases anterieures : ajout)
        cursor.execute("PRAGMA table_info(causal_chains)")
        if 'expires_at' not in {row[1] for row in cursor.fetchall()}:
            cursor.execute("ALTER TABLE causal_chains ADD COLUMN expires_at TIMESTAMP")

        # Historique de toutes les recherches : réutilisation (résultats déjà trouvés,
        # affichés aussitôt) et calibration (rendement et délai des sources, scores)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS search_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                kind TEXT NOT NULL,           -- internal (bases du système) | archives (sources externes)
                query TEXT NOT NULL,
                query_folded TEXT NOT NULL,
                period_key TEXT DEFAULT '',
                start_year INTEGER,
                end_year INTEGER,
                days INTEGER,
                total INTEGER DEFAULT 0,
                sources TEXT,                 -- JSON : {source: {status, count, elapsed, error}}
                results TEXT,                 -- JSON : [{source, id, title, url, date, score}]
                duration_ms INTEGER,
                from_cache INTEGER DEFAULT 0
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_search_history_query "
                       "ON search_history(query_folded, period_key, kind)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_search_history_kind ON search_history(kind, id)")

        conn.commit()
        conn.close()
        logger.info("[OK] Base de données Archiviste v4 initialisée (+ document_content + causal_chains)")

    # =========================================================================
    # GESTION DES MÉMOIRES DE RECHERCHE
    # =========================================================================

    def save_research_memory(self, memory: ResearchMemory) -> bool:
        """
        Sauvegarde une mémoire de recherche

        Args:
            memory: ResearchMemory à sauvegarder

        Returns:
            True si succès, False sinon
        """
        try:
            cursor = self._get_connection().cursor()

            now = datetime.now().isoformat()
            memory.created_at = memory.created_at or now

            cursor.execute("""
                INSERT OR REPLACE INTO research_memories
                (query_signature, theme_id, period_key, selected_articles, relevance_scores,
                 temporal_markers, thematic_tags, reuse_count, cumulative_score,
                 enrichment_level, quality_score, created_at, last_enhanced)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                memory.query_signature,
                memory.theme_id,
                memory.period_key,
                json.dumps(memory.selected_articles),
                json.dumps(memory.relevance_scores),
                json.dumps(memory.temporal_markers),
                json.dumps(memory.thematic_tags),
                memory.reuse_count,
                memory.cumulative_score,
                memory.enrichment_level,
                memory.quality_score,
                memory.created_at,
                memory.last_enhanced
            ))

            self._get_connection().commit()
            logger.debug(f"[OK] Mémoire sauvegardée: {memory.query_signature}")
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde mémoire: {e}")
            return False

    def find_similar_memories(
        self,
        query_signature: str,
        theme_id: int,
        period_key: str,
        limit: int = 5
    ) -> List[ResearchMemory]:
        """
        Trouve des mémoires similaires

        Args:
            query_signature: Signature de la requête
            theme_id: ID du thème
            period_key: Clé de période
            limit: Nombre max de résultats

        Returns:
            Liste de ResearchMemory
        """
        try:
            cursor = self._get_connection().cursor()

            # Chercher correspondance exacte d'abord
            cursor.execute("""
                SELECT * FROM research_memories
                WHERE query_signature = ?
                LIMIT 1
            """, (query_signature,))

            row = cursor.fetchone()
            if row:
                return [self._row_to_memory(row)]

            # Sinon, chercher même thème et période
            cursor.execute("""
                SELECT * FROM research_memories
                WHERE theme_id = ? AND period_key = ?
                ORDER BY reuse_count DESC, cumulative_score DESC
                LIMIT ?
            """, (theme_id, period_key, limit))

            rows = cursor.fetchall()
            return [self._row_to_memory(row) for row in rows]

        except Exception as e:
            logger.error(f"[ERROR] Erreur recherche mémoires: {e}")
            return []

    def update_memory_reuse(self, query_signature: str) -> bool:
        """
        Incrémente le compteur de réutilisation d'une mémoire

        Args:
            query_signature: Signature de la requête

        Returns:
            True si succès
        """
        try:
            cursor = self._get_connection().cursor()

            cursor.execute("""
                UPDATE research_memories
                SET reuse_count = reuse_count + 1,
                    last_enhanced = ?
                WHERE query_signature = ?
            """, (datetime.now().isoformat(), query_signature))

            self._get_connection().commit()
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur update reuse: {e}")
            return False

    def _row_to_memory(self, row: tuple) -> ResearchMemory:
        """Convertit une ligne DB en ResearchMemory"""
        return ResearchMemory(
            query_signature=row[1],
            theme_id=row[2],
            period_key=row[3],
            selected_articles=json.loads(row[4]) if row[4] else [],
            relevance_scores=json.loads(row[5]) if row[5] else [],
            temporal_markers=json.loads(row[6]) if row[6] else [],
            thematic_tags=json.loads(row[7]) if row[7] else [],
            reuse_count=row[8],
            cumulative_score=row[9],
            enrichment_level=row[10],
            quality_score=row[11],
            created_at=row[12],
            last_enhanced=row[13]
        )

    # =========================================================================
    # GESTION DES ASSOCIATIONS D'ARTICLES
    # =========================================================================

    def save_article_associations(self, associations: List[Dict[str, Any]]) -> int:
        """
        Sauvegarde des associations entre articles

        Args:
            associations: Liste de dicts avec keys: source_article_id, associated_article_id,
                         association_type, strength

        Returns:
            Nombre d'associations sauvegardées
        """
        try:
            cursor = self._get_connection().cursor()
            count = 0

            for assoc in associations:
                cursor.execute("""
                    INSERT OR REPLACE INTO article_associations
                    (source_article_id, associated_article_id, association_type, strength, confirmed_count)
                    VALUES (?, ?, ?, ?, COALESCE(
                        (SELECT confirmed_count + 1 FROM article_associations
                         WHERE source_article_id = ? AND associated_article_id = ? AND association_type = ?),
                        1
                    ))
                """, (
                    assoc['source_article_id'],
                    assoc['associated_article_id'],
                    assoc['association_type'],
                    assoc['strength'],
                    assoc['source_article_id'],
                    assoc['associated_article_id'],
                    assoc['association_type']
                ))
                count += 1

            self._get_connection().commit()
            logger.debug(f"[OK] {count} associations sauvegardées")
            return count

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde associations: {e}")
            return 0

    # =========================================================================
    # GESTION DES ENRICHISSEMENTS THÉMATIQUES
    # =========================================================================

    def get_enrichment_suggestions(
        self,
        theme_id: int,
        period_key: str
    ) -> Optional[Dict[str, Any]]:
        """
        Récupère des suggestions d'enrichissement

        Args:
            theme_id: ID du thème
            period_key: Clé de période

        Returns:
            Dict avec suggested_patterns, suggested_keywords, temporal_markers, confidence
        """
        try:
            cursor = self._get_connection().cursor()

            # Chercher enrichissements pour thème et période similaire
            period_prefix = period_key.split('-')[0]  # Ex: "1920" de "1920-1930"

            cursor.execute("""
                SELECT discovered_patterns, refined_keywords, temporal_markers, confidence_score
                FROM thematic_enrichment
                WHERE theme_id = ? AND period_key LIKE ?
                ORDER BY confidence_score DESC
                LIMIT 5
            """, (theme_id, f"{period_prefix}%"))

            rows = cursor.fetchall()

            if not rows:
                return None

            # Fusionner les enrichissements
            all_patterns = []
            all_keywords = []
            all_markers = []
            confidences = []

            for row in rows:
                if row[0]:
                    all_patterns.extend(json.loads(row[0]))
                if row[1]:
                    all_keywords.extend(json.loads(row[1]))
                if row[2]:
                    all_markers.extend(json.loads(row[2]))
                confidences.append(row[3])

            return {
                'suggested_patterns': list(set(all_patterns))[:10],
                'suggested_keywords': list(set(all_keywords))[:15],
                'temporal_markers': list(set(all_markers))[:8],
                'confidence': sum(confidences) / len(confidences) if confidences else 0.0,
                'enrichment_count': len(rows)
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur enrichment suggestions: {e}")
            return None

    def save_thematic_enrichment(
        self,
        theme_id: int,
        period_key: str,
        patterns: List[str],
        keywords: List[str],
        markers: List[str],
        confidence: float
    ) -> bool:
        """
        Sauvegarde un enrichissement thématique

        Returns:
            True si succès
        """
        try:
            cursor = self._get_connection().cursor()

            cursor.execute("""
                INSERT OR REPLACE INTO thematic_enrichment
                (theme_id, period_key, discovered_patterns, refined_keywords,
                 temporal_markers, confidence_score)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                theme_id,
                period_key,
                json.dumps(patterns),
                json.dumps(keywords),
                json.dumps(markers),
                confidence
            ))

            self._get_connection().commit()
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde enrichment: {e}")
            return False

    # =========================================================================
    # GESTION DES ARTICLES ARCHIVÉS
    # =========================================================================

    def save_articles_batch(self, articles: List[Dict[str, Any]]) -> int:
        """
        Sauvegarde un batch d'articles

        Args:
            articles: Liste d'articles avec structure standardisée

        Returns:
            Nombre d'articles sauvegardés
        """
        try:
            cursor = self._get_connection().cursor()
            count = 0

            for article in articles:
                cursor.execute("""
                    INSERT OR REPLACE INTO archived_articles
                    (id, title, url, date, year, newspaper, description, source_name,
                     relevance_score, source_quality, geopolitical_relevance,
                     keywords_found, sentiment_data, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    article.get('id'),
                    article.get('title'),
                    article.get('url'),
                    article.get('date'),
                    article.get('year'),
                    article.get('newspaper'),
                    article.get('description'),
                    article.get('source'),
                    article.get('relevance_score', 0.0),
                    article.get('source_quality', 0.5),
                    article.get('geopolitical_relevance', 0.0),
                    json.dumps(article.get('keywords_found', [])),
                    json.dumps(article.get('sentiment_data', {})),
                    json.dumps(article.get('metadata', {}))
                ))
                count += 1

            self._get_connection().commit()
            logger.info(f"[OK] {count} articles sauvegardés")
            return count

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde articles: {e}")
            return 0

    def persist_articles_to_document_content(
        self, articles: List[Dict[str, Any]], source_prefix: str = 'search'
    ) -> int:
        """
        Persiste les articles de recherche résiliente dans document_content
        pour que le RAG puisse les indexer via BGE-M3/FAISS.

        Args:
            articles: Articles issus de resilient_period_analysis
            source_prefix: Préfixe source (ex: 'search', 'nber', 'herodote')

        Returns:
            Nombre de sections insérées
        """
        if not articles:
            return 0

        try:
            cursor = self._get_connection().cursor()
            count = 0

            for article in articles:
                title = article.get('title', '')
                description = article.get('description', '')
                text = description or title
                if not text or len(text.strip()) < 20:
                    continue  # Pas assez de contenu pour être utile au RAG

                source_name = article.get('source', source_prefix)
                article_id = article.get('id', '')
                source_file = f"{source_name}:{article_id}"

                keywords = article.get('keywords_found', [])
                if isinstance(keywords, str):
                    try:
                        keywords = json.loads(keywords)
                    except (json.JSONDecodeError, TypeError):
                        keywords = [keywords]

                cursor.execute("""
                    INSERT OR IGNORE INTO document_content
                    (document_id, source_file, page, section_title, text_content,
                     keywords, asset_classes, crisis_types, mechanisms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    article_id,
                    source_file,
                    article.get('year'),  # page = year pour articles
                    title,
                    text,
                    json.dumps(keywords, ensure_ascii=False),
                    json.dumps([], ensure_ascii=False),
                    json.dumps([], ensure_ascii=False),
                    json.dumps([], ensure_ascii=False),
                ))
                if cursor.rowcount > 0:
                    count += 1

            self._get_connection().commit()
            if count > 0:
                logger.info(f"[ARCHIVISTE-RAG] {count} articles persistés dans document_content")
            return count

        except Exception as e:
            logger.error(f"[ARCHIVISTE-RAG] Erreur persistance document_content: {e}")
            return 0

    def get_articles_by_period(
        self,
        period_key: str,
        theme_id: Optional[int] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Récupère des articles pour une période

        Args:
            period_key: Clé de période (ex: "1920-1930")
            theme_id: ID du thème (optionnel)
            limit: Nombre max de résultats

        Returns:
            Liste d'articles
        """
        try:
            # Parser la période
            start_year, end_year = map(int, period_key.split('-'))

            cursor = self._get_connection().cursor()

            query = """
                SELECT * FROM archived_articles
                WHERE year BETWEEN ? AND ?
                ORDER BY relevance_score DESC, year DESC
                LIMIT ?
            """

            cursor.execute(query, (start_year, end_year, limit))
            rows = cursor.fetchall()

            articles = []
            for row in rows:
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'url': row[2],
                    'date': row[3],
                    'year': row[4],
                    'newspaper': row[5],
                    'description': row[6],
                    'source': row[7],
                    'relevance_score': row[8],
                    'source_quality': row[9],
                    'geopolitical_relevance': row[10],
                    'keywords_found': json.loads(row[11]) if row[11] else [],
                    'sentiment_data': json.loads(row[12]) if row[12] else {},
                    'metadata': json.loads(row[13]) if row[13] else {}
                })

            return articles

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération articles: {e}")
            return []

    def get_archived_articles(self, article_ids: List[str]) -> List[Dict[str, Any]]:
        """Articles archivés par identifiant (les mémoires ne stockent que les ids)."""
        ids = [i for i in dict.fromkeys(article_ids or []) if i]
        if not ids:
            return []
        try:
            cursor = self._get_connection().cursor()
            rows = []
            for chunk in (ids[i:i + 500] for i in range(0, len(ids), 500)):
                cursor.execute(f"""
                    SELECT id, title, url, date, year, newspaper, description, source_name,
                           relevance_score, metadata
                    FROM archived_articles WHERE id IN ({','.join('?' * len(chunk))})
                """, chunk)
                rows += cursor.fetchall()
            return [{
                'id': r[0], 'title': r[1], 'url': r[2], 'date': r[3], 'year': r[4],
                'newspaper': r[5], 'description': r[6], 'source': r[7],
                'relevance_score': r[8] or 0.0,
                'metadata': json.loads(r[9]) if r[9] else {},
                'from_memory': True,
            } for r in rows]
        except Exception as e:
            logger.error(f"[ERROR] Lecture articles archivés: {e}")
            return []

    # =========================================================================
    # HISTORIQUE DES RECHERCHES (réutilisation, calibration)
    # =========================================================================

    def record_search(self, kind: str, query: str, period_key: str = '',
                      start_year: Optional[int] = None, end_year: Optional[int] = None,
                      days: Optional[int] = None, sources: Optional[Dict] = None,
                      results: Optional[List[Dict]] = None, duration_ms: Optional[int] = None,
                      from_cache: bool = False) -> Optional[int]:
        """Mémorise une recherche : requête, filtres, état de chaque source et résultats
        (identifiant, titre, lien, date, score) ; toutes sont gardées."""
        try:
            results = results or []
            cursor = self._get_connection().cursor()
            cursor.execute("""
                INSERT INTO search_history
                (kind, query, query_folded, period_key, start_year, end_year, days, total,
                 sources, results, duration_ms, from_cache)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (kind, query, ' '.join(fold_text(query).split()), period_key or '', start_year,
                  end_year, days, len(results), json.dumps(sources or {}, ensure_ascii=False),
                  json.dumps(results, ensure_ascii=False, default=str), duration_ms,
                  1 if from_cache else 0))
            self._get_connection().commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"[ERROR] Mémorisation de la recherche: {e}")
            return None

    def previous_searches(self, query: str, kind: Optional[str] = None,
                          period_key: Optional[str] = None, limit: int = 5) -> List[Dict]:
        """Recherches antérieures de la même requête (la plus récente d'abord)."""
        try:
            sql = ("SELECT id, created_at, kind, period_key, total, sources, results "
                   "FROM search_history WHERE query_folded = ?")
            params = [' '.join(fold_text(query).split())]
            if kind:
                sql += " AND kind = ?"
                params.append(kind)
            if period_key is not None:
                sql += " AND period_key = ?"
                params.append(period_key or '')
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(limit)
            cursor = self._get_connection().cursor()
            cursor.execute(sql, params)
            return [{
                'id': r[0], 'created_at': r[1], 'kind': r[2], 'period_key': r[3], 'total': r[4],
                'sources': json.loads(r[5]) if r[5] else {},
                'results': json.loads(r[6]) if r[6] else [],
            } for r in cursor.fetchall()]
        except Exception as e:
            logger.error(f"[ERROR] Lecture de l'historique: {e}")
            return []

    def source_health(self, last: int = 50) -> Dict[str, Dict]:
        """État mesuré de chaque source d'archives, d'après les dernières recherches :
        dernier appel (statut, délai, nombre de résultats) et taux de réponses utiles."""
        try:
            cursor = self._get_connection().cursor()
            cursor.execute("SELECT created_at, sources FROM search_history WHERE kind = 'archives' "
                           "ORDER BY id DESC LIMIT ?", (last,))
            health: Dict[str, Dict] = {}
            for created_at, sources in cursor.fetchall():
                for name, info in (json.loads(sources) if sources else {}).items():
                    entry = health.setdefault(name, {'last': dict(info, at=info.get('at') or created_at),
                                                     'calls': 0, 'useful': 0, 'failures': 0})
                    entry['calls'] += 1
                    entry['useful'] += info.get('status') == 'ok'
                    entry['failures'] += info.get('status') in ('error', 'timeout')
            return health
        except Exception as e:
            logger.error(f"[ERROR] État des sources: {e}")
            return {}

    # =========================================================================
    # MAINTENANCE ET STATISTIQUES
    # =========================================================================

    def cleanup_old_memories(self, days: int = 90) -> int:
        """
        Nettoie les mémoires trop anciennes

        Args:
            days: Âge maximum en jours

        Returns:
            Nombre de mémoires supprimées
        """
        try:
            cursor = self._get_connection().cursor()

            cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()

            cursor.execute("""
                DELETE FROM research_memories
                WHERE created_at < ? AND reuse_count = 0
            """, (cutoff_date,))

            deleted = cursor.rowcount
            self._get_connection().commit()

            logger.info(f"🧹 {deleted} mémoires anciennes supprimées")
            return deleted

        except Exception as e:
            logger.error(f"[ERROR] Erreur cleanup: {e}")
            return 0

    def get_memory_stats(self) -> Dict[str, Any]:
        """
        Statistiques sur les mémoires

        Returns:
            Dict avec statistiques
        """
        try:
            cursor = self._get_connection().cursor()

            # Total mémoires
            cursor.execute("SELECT COUNT(*) FROM research_memories")
            total_memories = cursor.fetchone()[0]

            # Moyenne de réutilisation
            cursor.execute("SELECT AVG(reuse_count) FROM research_memories")
            avg_reuse = cursor.fetchone()[0] or 0.0

            # Moyenne d'enrichissement
            cursor.execute("SELECT AVG(enrichment_level) FROM research_memories")
            avg_enrichment = cursor.fetchone()[0] or 0.0

            # Total articles
            cursor.execute("SELECT COUNT(*) FROM archived_articles")
            total_articles = cursor.fetchone()[0]

            # Distribution par source (COALESCE pour éviter les clés None)
            cursor.execute("""
                SELECT COALESCE(source_name, 'unknown'), COUNT(*)
                FROM archived_articles
                GROUP BY source_name
            """)
            source_distribution = dict(cursor.fetchall())

            return {
                'total_memories': total_memories,
                'avg_reuse': round(avg_reuse, 2),
                'avg_enrichment': round(avg_enrichment, 2),
                'total_articles': total_articles,
                'source_distribution': source_distribution
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur stats: {e}")
            return {}

    def close(self):
        """Ferme la connexion thread-local si elle existe"""
        with self._pool_lock:
            if hasattr(self._local, 'conn') and self._local.conn:
                try:
                    self._local.conn.close()
                except Exception:
                    pass
                self._local.conn = None
            logger.debug("[OK] Connexion DB Archiviste v4 fermée")


    # =========================================================================
    # PHASE I — DOCUMENTS INGÉRÉS (PDFs SOURCES/)
    # =========================================================================

    def ingest_document(self, document_id: str, source_file: str,
                        sections: List[Dict[str, Any]]) -> int:
        """
        Ingère un document parsé (PDF) dans la base.

        Args:
            document_id: Identifiant unique du document (ex: 'boyer_2012')
            source_file: Chemin du fichier source
            sections: Liste de dicts {page, section_title, text_content,
                      keywords, asset_classes, crisis_types, mechanisms}

        Returns:
            Nombre de sections ingérées
        """
        try:
            cursor = self._get_connection().cursor()
            count = 0

            for section in sections:
                cursor.execute("""
                    INSERT OR REPLACE INTO document_content
                    (document_id, source_file, page, section_title, text_content,
                     keywords, asset_classes, crisis_types, mechanisms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    document_id,
                    source_file,
                    section.get('page'),
                    section.get('section_title', ''),
                    section.get('text_content', ''),
                    json.dumps(section.get('keywords', []), ensure_ascii=False),
                    json.dumps(section.get('asset_classes', []), ensure_ascii=False),
                    json.dumps(section.get('crisis_types', []), ensure_ascii=False),
                    json.dumps(section.get('mechanisms', []), ensure_ascii=False),
                ))
                count += 1

            self._get_connection().commit()
            logger.info("[ARCHIVISTE] Document '%s' ingere: %d sections", document_id, count)
            return count

        except Exception as e:
            logger.error("[ARCHIVISTE] Erreur ingestion document: %s", e)
            return 0

    def record_provenance(self, document_id: str, source_file: str, provenance: Dict[str, Any]) -> None:
        """Enregistre l'origine d'un document déposé (une ligne par document, remplacée à la réingestion)."""
        conn = self._get_connection()
        conn.execute("""
            INSERT OR REPLACE INTO document_provenance
            (document_id, source_file, source, url, category, collected_at, method, sha256)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (document_id, source_file, provenance.get('source'), provenance.get('url'), provenance.get('category'),
              provenance.get('collected_at'), provenance.get('method'), provenance.get('sha256')))
        conn.commit()

    def provenance_by_sha256(self, sha256: str) -> Optional[Dict[str, Any]]:
        row = self._get_connection().execute(
            "SELECT document_id, source_file, category FROM document_provenance WHERE sha256 = ?", (sha256,)).fetchone()
        return {'document_id': row[0], 'source_file': row[1], 'category': row[2]} if row else None

    def search_documents(self, query: str = None, keywords: List[str] = None,
                         asset_class: str = None, crisis_type: str = None,
                         mechanism: str = None, limit: int = 20) -> List[Dict]:
        """
        Recherche documentaire classique dans les documents ingérés.

        Args:
            query: Recherche plein texte dans text_content
            keywords: Liste de mots-clés à chercher dans le champ keywords
            asset_class: Classe d'actif (ex: 'gold', 'oil', 'equity')
            crisis_type: Type de crise (ex: 'financial', 'geopolitical')
            mechanism: Mécanisme Boyer (ex: 'A', 'B', 'C', 'D', 'E')
            limit: Nombre max de résultats

        Returns:
            Liste de documents pertinents
        """
        try:
            cursor = self._get_connection().cursor()
            conditions = []
            params = []

            if keywords:
                kw_conditions = []
                for kw in keywords:
                    kw_conditions.append("geopol_fold(keywords) LIKE ?")
                    params.append(f"%{fold_text(kw)}%")
                conditions.append(f"({' OR '.join(kw_conditions)})")

            if asset_class:
                conditions.append("asset_classes LIKE ?")
                params.append(f"%{asset_class}%")

            if crisis_type:
                conditions.append("crisis_types LIKE ?")
                params.append(f"%{crisis_type}%")

            if mechanism:
                conditions.append("mechanisms LIKE ?")
                params.append(f"%{mechanism}%")

            # Plein texte en dernier : le repliement des accents s'applique alors
            # aux seules sections retenues par les filtres de categories
            if query:
                conditions.append("geopol_fold(text_content) LIKE ?")
                params.append(f"%{fold_text(query)}%")

            where = " AND ".join(conditions) if conditions else "1=1"
            params.append(limit)

            cursor.execute(f"""
                SELECT document_id, source_file, page, section_title,
                       text_content, keywords, asset_classes, crisis_types,
                       mechanisms, ingested_at
                FROM document_content
                WHERE {where}
                ORDER BY ingested_at DESC
                LIMIT ?
            """, params)

            results = []
            for row in cursor.fetchall():
                results.append({
                    'document_id': row[0],
                    'source_file': row[1],
                    'page': row[2],
                    'section_title': row[3],
                    'text_content': row[4][:500],  # tronque pour la reponse
                    'text_length': len(row[4]) if row[4] else 0,
                    'keywords': json.loads(row[5]) if row[5] else [],
                    'asset_classes': json.loads(row[6]) if row[6] else [],
                    'crisis_types': json.loads(row[7]) if row[7] else [],
                    'mechanisms': json.loads(row[8]) if row[8] else [],
                    'ingested_at': row[9],
                })

            return results

        except Exception as e:
            real = _search_failed(e)
            logger.error("[ARCHIVISTE] Erreur recherche documents: %s (%s)", e, type(real).__name__)
            return []

    def search_documents_text(self, terms: List[str], limit: int = 20) -> List[Dict]:
        """Sections dont le texte, le titre ou la source contiennent chacun des termes,
        en mot entier, sans tenir compte des accents ni de la casse.

        Recherche manuelle : search_documents exige en plus que le terme figure dans les
        mots-clés attribués par le classificateur, qu'un nom propre (« Délos ») n'y
        figure jamais. Extrait centré sur la première occurrence ; les sections les plus
        riches en occurrences d'abord."""
        terms = [t for t in dict.fromkeys(fold_text(t).strip() for t in terms or []) if t]
        if not terms:
            return []
        try:
            conditions, params = [], []
            for t in terms:
                conditions.append("(geopol_fold(text_content) LIKE ? OR geopol_fold(section_title) LIKE ?"
                                  " OR geopol_fold(source_file) LIKE ?)")
                params += [f'%{term_stem(t)}%'] * 3
            cursor = self._get_connection().cursor()
            cursor.execute(f"""
                SELECT document_id, source_file, page, section_title, text_content,
                       keywords, asset_classes, crisis_types, mechanisms, ingested_at
                FROM document_content
                WHERE {' AND '.join(conditions)}
                LIMIT ?
            """, params + [max(limit * 20, 200)])
            patterns = [word_pattern(t) for t in terms]
            hits = []
            for row in cursor.fetchall():
                title, text = row[3] or '', row[4] or ''
                haystack = f"{title}\n{row[1]}\n{text}"
                counts = [len(p.findall(haystack)) for p in patterns]
                if not all(counts):
                    continue        # sous-chaîne seulement (« delos » dans « modelos »)
                first = patterns[0].search(text)
                hits.append({
                    'document_id': row[0],
                    'source_file': row[1],
                    'page': row[2],
                    'section_title': title,
                    'text_content': excerpt(text, first.start() if first else 0),
                    'text_length': len(text),
                    'keywords': json.loads(row[5]) if row[5] else [],
                    'asset_classes': json.loads(row[6]) if row[6] else [],
                    'crisis_types': json.loads(row[7]) if row[7] else [],
                    'mechanisms': json.loads(row[8]) if row[8] else [],
                    'ingested_at': row[9],
                    'match_count': sum(counts),
                    'title_match': any(p.search(title) for p in patterns),
                })
            hits.sort(key=lambda h: (h['title_match'], h['match_count']), reverse=True)
            return hits[:limit]
        except Exception as e:
            real = _search_failed(e)
            logger.error("[ARCHIVISTE] Erreur recherche plein texte: %s (%s)", e, type(real).__name__)
            return []

    # =========================================================================
    # PHASE I — CHAÎNES CAUSALES
    # =========================================================================

    def save_causal_chain(self, chain: Dict[str, Any]) -> bool:
        """
        Sauvegarde une chaîne causale.

        Args:
            chain: Dict avec chain_id, cause, effect, mechanism, confidence,
                   source_type, source_document, keywords, asset_classes,
                   historical_examples

        Returns:
            True si succès
        """
        try:
            cursor = self._get_connection().cursor()
            now = datetime.now().isoformat()

            existing = cursor.execute("""
                SELECT first_seen, last_validated, validation_count, invalidation_count
                FROM causal_chains WHERE chain_id = ?
            """, (chain['chain_id'],)).fetchone()
            first_seen, last_validated, val, inval = existing or (now, now, 0, 0)
            val, inval = val or 0, inval or 0
            # Le retour d'experience survit a la reecriture de la chaine
            # (re-ensemencement, analogie reconfirmee a chaque balayage OMEGA) :
            # il s'applique a la confiance fournie, comme validate_causal_chain
            confidence = chain.get('confidence', 0.5)
            if val or inval:
                confidence = min(CONFIDENCE_CEILING, max(
                    CONFIDENCE_FLOOR, confidence + VALIDATION_STEP * val - INVALIDATION_STEP * inval))

            cursor.execute("""
                INSERT OR REPLACE INTO causal_chains
                (chain_id, cause, effect, mechanism, confidence, source_type,
                 source_document, keywords, asset_classes, historical_examples,
                 first_seen, last_validated, validation_count, invalidation_count,
                 expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                chain['chain_id'],
                chain['cause'],
                chain['effect'],
                chain.get('mechanism', ''),
                round(confidence, 4),
                chain.get('source_type', 'seeded'),
                chain.get('source_document', ''),
                json.dumps(chain.get('keywords', []), ensure_ascii=False),
                json.dumps(chain.get('asset_classes', []), ensure_ascii=False),
                json.dumps(chain.get('historical_examples', []), ensure_ascii=False),
                first_seen or now,
                last_validated,
                val,
                inval,
                chain.get('expires_at'),
            ))

            self._get_connection().commit()
            return True

        except Exception as e:
            logger.error("[ARCHIVISTE] Erreur save causal chain: %s", e)
            return False

    def search_causal_chains(self, cause_keyword: str = None,
                             effect_keyword: str = None,
                             mechanism: str = None,
                             asset_class: str = None,
                             min_confidence: float = 0.0,
                             limit: int = 20,
                             exclude_source_types: List[str] = None,
                             include_expired: bool = False,
                             chain_id: str = None) -> List[Dict]:
        """
        Recherche dans les chaînes causales.

        Les chaînes expirées (analogies non reconfirmées) sont écartées, sauf
        include_expired=True.

        Returns:
            Liste de chaînes causales pertinentes avec score de fiabilité
        """
        try:
            cursor = self._get_connection().cursor()
            conditions = ["confidence >= ?"]
            params = [min_confidence]

            if not include_expired:
                conditions.append("(expires_at IS NULL OR expires_at > ?)")
                params.append(datetime.now().isoformat())

            for st in (exclude_source_types or []):
                conditions.append("source_type != ?")
                params.append(st)

            if chain_id:
                conditions.append("chain_id = ?")
                params.append(chain_id)

            if cause_keyword:
                folded = fold_text(cause_keyword)
                conditions.append("(geopol_fold(cause) LIKE ? OR geopol_fold(keywords) LIKE ?)")
                params.extend([f"%{folded}%", f"%{folded}%"])

            if effect_keyword:
                folded = fold_text(effect_keyword)
                conditions.append("(geopol_fold(effect) LIKE ? OR geopol_fold(keywords) LIKE ?)")
                params.extend([f"%{folded}%", f"%{folded}%"])

            if mechanism:
                conditions.append("mechanism LIKE ?")
                params.append(f"%{mechanism}%")

            if asset_class:
                conditions.append("asset_classes LIKE ?")
                params.append(f"%{asset_class}%")

            where = " AND ".join(conditions)
            params.append(limit)

            cursor.execute(f"""
                SELECT chain_id, cause, effect, mechanism, confidence,
                       source_type, source_document, keywords, asset_classes,
                       historical_examples, first_seen, last_validated,
                       validation_count, invalidation_count, expires_at
                FROM causal_chains
                WHERE {where}
                ORDER BY confidence DESC, validation_count DESC
                LIMIT ?
            """, params)

            results = []
            for row in cursor.fetchall():
                val = row[12] or 0
                inval = row[13] or 0
                total = val + inval
                reliability = val / total if total > 0 else row[4]

                results.append({
                    'chain_id': row[0],
                    'cause': row[1],
                    'effect': row[2],
                    'mechanism': row[3],
                    'confidence': row[4],
                    'source_type': row[5],
                    'source_document': row[6],
                    'keywords': json.loads(row[7]) if row[7] else [],
                    'asset_classes': json.loads(row[8]) if row[8] else [],
                    'historical_examples': json.loads(row[9]) if row[9] else [],
                    'first_seen': row[10],
                    'last_validated': row[11],
                    'validation_count': val,
                    'invalidation_count': inval,
                    'reliability': round(reliability, 3),
                    'expires_at': row[14],
                })

            return results

        except Exception as e:
            real = _search_failed(e)
            logger.error("[ARCHIVISTE] Erreur recherche causal chains: %s (%s)", e, type(real).__name__)
            return []

    def search_causal_chains_terms(self, terms: List[str], limit: int = 10,
                                   include_expired: bool = False) -> List[Dict]:
        """Chaînes dont la cause, l'effet, les mots-clés ou le mécanisme mentionnent
        les termes, avec leurs équivalents français/anglais (lexique du graphe OMEGA).

        search_causal_chains ne regarde que la cause et les mots-clés, sans équivalence
        (« oil » ne trouvait aucune chaîne du pétrole). Classement : nombre de termes
        retrouvés, puis confiance."""
        variants = [term_variants(t) for t in dict.fromkeys(fold_text(t).strip() for t in terms or [])
                    if t and t not in STOPWORDS]
        if not variants:
            return []
        patterns = [[word_pattern(v) for v in group] for group in variants]
        found = []
        for chain in self.search_causal_chains(limit=100000, include_expired=include_expired):
            haystack = ' '.join([chain.get('cause') or '', chain.get('effect') or '',
                                 ' '.join(chain.get('keywords') or []), chain.get('mechanism') or ''])
            matched = sum(1 for group in patterns if any(p.search(haystack) for p in group))
            if matched:
                found.append((matched, chain.get('confidence') or 0, chain))
        found.sort(key=lambda m: (m[0], m[1]), reverse=True)
        return [dict(chain, terms_matched=matched) for matched, _conf, chain in found[:limit]]

    def repair_self_loop_chains(self) -> int:
        """Répare les chaînes « découvertes » enregistrées comme X → X.

        Une corrélation OMEGA sans décalage (aucune série ne mène) était promue
        avec la même série en cause et en effet. Le mécanisme garde la paire
        (omega_resonance:A:B) : on rétablit A ↔ B, marquée co-mouvement.
        Idempotent. Retourne le nombre de chaînes réparées.
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT chain_id, mechanism, historical_examples FROM causal_chains
                WHERE source_type = 'discovered' AND cause = effect
                  AND mechanism LIKE 'omega_resonance:%'
            """)
            repaired = 0
            for chain_id, mechanism, examples_raw in cursor.fetchall():
                parts = (mechanism or '').split(':')
                if len(parts) != 3 or not parts[1] or not parts[2]:
                    continue
                try:
                    examples = json.loads(examples_raw) if examples_raw else []
                except (TypeError, ValueError):
                    examples = []
                for ex in examples:
                    if isinstance(ex, dict):
                        ex.setdefault('relation', 'co_movement')
                conn.execute(
                    "UPDATE causal_chains SET cause = ?, effect = ?, historical_examples = ? "
                    "WHERE chain_id = ?",
                    (parts[1], parts[2], json.dumps(examples, ensure_ascii=False), chain_id))
                repaired += 1
            conn.commit()
            if repaired:
                logger.info("[ARCHIVISTE] %d chaines decouvertes X -> X reparees", repaired)
            return repaired
        except Exception as e:
            logger.error("[ARCHIVISTE] Reparation chaines decouvertes: %s", e)
            return 0

    def get_causal_chain(self, chain_id: str) -> Optional[Dict]:
        """Une chaine par son identifiant, expiree ou non (None si inconnue)."""
        found = self.search_causal_chains(chain_id=chain_id, include_expired=True, limit=1)
        return found[0] if found else None

    def validate_causal_chain(self, chain_id: str, validated: bool) -> bool:
        """
        Valide ou invalide une chaîne causale (feedback loop).

        Args:
            chain_id: ID de la chaîne
            validated: True = la chaîne s'est vérifiée, False = elle a échoué
        """
        try:
            cursor = self._get_connection().cursor()
            now = datetime.now().isoformat()

            if validated:
                cursor.execute("""
                    UPDATE causal_chains
                    SET validation_count = COALESCE(validation_count, 0) + 1,
                        last_validated = ?,
                        confidence = MIN(?, confidence + ?)
                    WHERE chain_id = ?
                """, (now, CONFIDENCE_CEILING, VALIDATION_STEP, chain_id))
            else:
                cursor.execute("""
                    UPDATE causal_chains
                    SET invalidation_count = COALESCE(invalidation_count, 0) + 1,
                        last_validated = ?,
                        confidence = MAX(?, confidence - ?)
                    WHERE chain_id = ?
                """, (now, CONFIDENCE_FLOOR, INVALIDATION_STEP, chain_id))

            self._get_connection().commit()
            return cursor.rowcount > 0

        except Exception as e:
            logger.error("[ARCHIVISTE] Erreur validation chain: %s", e)
            return False

    def get_document_stats(self) -> Dict[str, Any]:
        """Statistiques sur les documents et chaînes causales."""
        try:
            cursor = self._get_connection().cursor()

            cursor.execute("SELECT COUNT(*) FROM document_content")
            total_sections = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(DISTINCT document_id) FROM document_content")
            total_documents = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM causal_chains")
            total_chains = cursor.fetchone()[0]

            cursor.execute("""
                SELECT source_type, COUNT(*) FROM causal_chains
                GROUP BY source_type
            """)
            chain_types = dict(cursor.fetchall())

            cursor.execute("SELECT AVG(confidence) FROM causal_chains")
            avg_confidence = cursor.fetchone()[0] or 0.0

            return {
                'total_documents': total_documents,
                'total_sections': total_sections,
                'total_causal_chains': total_chains,
                'chain_types': chain_types,
                'avg_chain_confidence': round(avg_confidence, 3),
            }

        except Exception as e:
            logger.error("[ARCHIVISTE] Erreur doc stats: %s", e)
            return {}


# Alias pour compatibilité
ResilientArchiveDatabase = ArchivisteDatabaseV4
