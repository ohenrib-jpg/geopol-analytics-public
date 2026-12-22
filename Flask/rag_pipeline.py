"""
RAG Pipeline - Retrieval-Augmented Generation
Système de recherche intelligent multi-sources pour enrichir les analyses Qwen
"""

import os
import re
import json
import logging
import hashlib
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

logger = logging.getLogger(__name__)

# Import du DemographicIndexer avec gestion robuste
try:
    from demographic_indexer import DemographicIndexer
    DEMOGRAPHIC_AVAILABLE = True
    logger.info("[OK] DemographicIndexer importé")
except (ImportError, ModuleNotFoundError):
    try:
        from Flask.demographic_indexer import DemographicIndexer
        DEMOGRAPHIC_AVAILABLE = True
        logger.info("[OK] DemographicIndexer importé depuis Flask")
    except (ImportError, ModuleNotFoundError):
        try:
            from .demographic_indexer import DemographicIndexer
            DEMOGRAPHIC_AVAILABLE = True
            logger.info("[OK] DemographicIndexer importé via relatif")
        except (ImportError, ModuleNotFoundError):
            DEMOGRAPHIC_AVAILABLE = False
            logger.warning("[WARN] DemographicIndexer non disponible")

@dataclass
class Document:
    """Représente un document récupéré"""
    content: str
    title: str
    source: str
    url: Optional[str] = None
    timestamp: Optional[datetime] = None
    relevance_score: float = 0.0
    source_type: str = "unknown"  # cache, database, web, rss
    metadata: Dict = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        if self.timestamp is None:
            self.timestamp = datetime.now()

    def to_dict(self) -> Dict:
        """Convertit en dictionnaire"""
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat() if self.timestamp else None
        return data


class RelevanceScorer:
    """Score la pertinence des documents par rapport à une requête"""

    def __init__(self):
        self.vectorizer = TfidfVectorizer(
            max_features=500,
            stop_words='english',  # TODO: ajouter stopwords français
            ngram_range=(1, 2),
            min_df=1
        )

    def score_documents(self, query: str, documents: List[Document]) -> List[Document]:
        """
        Score les documents par similarité TF-IDF
        Retourne les documents triés par pertinence décroissante
        """
        if not documents:
            return []

        try:
            # Préparer le corpus
            corpus = [query] + [f"{doc.title} {doc.content}" for doc in documents]

            # Vectorisation TF-IDF
            tfidf_matrix = self.vectorizer.fit_transform(corpus)

            # Calcul de la similarité cosinus
            query_vector = tfidf_matrix[0:1]
            doc_vectors = tfidf_matrix[1:]

            similarities = cosine_similarity(query_vector, doc_vectors)[0]

            # Assignation des scores
            for i, doc in enumerate(documents):
                doc.relevance_score = float(similarities[i])

            # Tri par pertinence décroissante
            sorted_docs = sorted(documents, key=lambda d: d.relevance_score, reverse=True)

            logger.info(f"[DATA] Scoring: {len(sorted_docs)} documents, meilleur score: {sorted_docs[0].relevance_score:.3f}")

            return sorted_docs

        except Exception as e:
            logger.error(f"[ERROR] Erreur scoring TF-IDF: {e}")
            # Fallback: retourner les documents sans scoring
            return documents


class RAGPipeline:
    """
    Pipeline RAG en 3 étapes:
    1. RETRIEVE: Récupération multi-sources
    2. RANK: Scoring et tri par pertinence (FAISS sémantique si dispo, TF-IDF sinon)
    3. AUGMENT: Injection dans le contexte LLM
    """

    def __init__(self, db_manager=None, cache_dir: str = None, rag_indexer=None):
        self.db_manager = db_manager
        self.cache_dir = cache_dir or os.path.join(os.path.dirname(__file__), 'web_cache')
        self.scorer = RelevanceScorer()
        # RAG Indexer v2 (FAISS + BGE-M3) — optionnel, enrichit le ranking
        self.rag_indexer = rag_indexer

        # Initialiser le DemographicIndexer si disponible
        self.demographic_indexer = None
        if DEMOGRAPHIC_AVAILABLE and db_manager:
            try:
                self.demographic_indexer = DemographicIndexer(db_manager)
                logger.info("[OK] DemographicIndexer initialisé dans RAG Pipeline")
            except Exception as e:
                logger.warning(f"[WARN] Erreur init DemographicIndexer: {e}")

        # Configuration
        self.config = {
            'cache_enabled': True,
            'database_enabled': True,
            'web_enabled': True,
            'rss_enabled': True,
            'demographic_enabled': True,
            'max_results_per_source': 10,
            'min_relevance_score': 0.1,
            'cache_ttl_hours': 24
        }

        os.makedirs(self.cache_dir, exist_ok=True)
        logger.info(f"[OK] RAG Pipeline initialisé (cache: {self.cache_dir})")

    def retrieve(self, query: str, sources: List[str] = None) -> List[Document]:
        """
        Étape 1: RETRIEVE
        Récupère des documents depuis plusieurs sources

        Args:
            query: Requête de recherche
            sources: Liste des sources à utiliser ['cache', 'database', 'rss', 'web', 'demographic']
                    Si None, utilise toutes les sources activées

        Returns:
            Liste de documents non triés
        """
        if sources is None:
            sources = ['cache', 'faiss', 'database', 'demographic', 'rss', 'web']

        all_documents = []

        logger.info(f"[SEARCH] Retrieve: '{query}' depuis {sources}")

        # 1. Cache local (le plus rapide)
        if 'cache' in sources and self.config['cache_enabled']:
            cached_docs = self._retrieve_from_cache(query)
            all_documents.extend(cached_docs)
            logger.info(f"  [CACHE] Cache: {len(cached_docs)} documents")

        # 2. FAISS sémantique (recherche vectorielle directe)
        if 'faiss' in sources:
            faiss_docs = self._retrieve_from_faiss(query)
            all_documents.extend(faiss_docs)
            logger.info(f"  [FAISS] FAISS: {len(faiss_docs)} documents")

        # 3. Base de données locale (articles RSS déjà collectés)
        if 'database' in sources and self.config['database_enabled'] and self.db_manager:
            db_docs = self._retrieve_from_database(query)
            all_documents.extend(db_docs)
            logger.info(f"  [DB] Database: {len(db_docs)} documents")

        # 4. Données démographiques (OECD, Eurostat, World Bank, INSEE)
        if 'demographic' in sources and self.config['demographic_enabled'] and self.demographic_indexer:
            demo_docs = self._retrieve_from_demographic(query)
            all_documents.extend(demo_docs)
            logger.info(f"  [DATA] Demographic: {len(demo_docs)} documents")

        # 5. Flux RSS (stub — données dans DB + FAISS)
        if 'rss' in sources and self.config['rss_enabled']:
            rss_docs = self._retrieve_from_rss(query)
            all_documents.extend(rss_docs)

        # 6. Web scraping (le plus lent, seulement si nécessaire)
        if 'web' in sources and self.config['web_enabled']:
            threshold = self.config['max_results_per_source'] * 2
            if len(all_documents) < threshold:
                web_docs = self._retrieve_from_web(query)
                all_documents.extend(web_docs)
                logger.info(f"  [WEB] Web: {len(web_docs)} documents")

        # Déduplication (title[:80], source) avant ranking
        seen = set()
        deduped = []
        for doc in all_documents:
            key = ((doc.title or '')[:80], doc.source)
            if key not in seen:
                seen.add(key)
                deduped.append(doc)

        logger.info(f"[OK] Retrieve: {len(deduped)} documents ({len(all_documents) - len(deduped)} doublons retirés)")
        return deduped

    def rank(self, documents: List[Document], query: str, top_k: int = 10) -> List[Document]:
        """
        Étape 2: RANK
        Score et trie les documents par pertinence.
        Stratégie hybride :
          - Si rag_indexer disponible → recherche sémantique FAISS + boost de score sur matches
          - Fallback TF-IDF sur les documents déjà récupérés

        Args:
            documents: Liste de documents à scorer
            query: Requête originale
            top_k: Nombre maximum de documents à retourner

        Returns:
            Documents triés par pertinence (meilleurs en premier)
        """
        if not documents:
            return []

        logger.info(f"[DATA] Rank: scoring de {len(documents)} documents")

        # ── Boost sémantique FAISS (si indexer disponible) ──────────────────
        faiss_scores: dict = {}
        if self.rag_indexer and getattr(self.rag_indexer, 'embedder', None) and \
                self.rag_indexer.embedder.is_available():
            try:
                faiss_results = self.rag_indexer.search(query, k=top_k * 2)
                for r in faiss_results:
                    # Clé de correspondance : titre tronqué (identique à la dédup de FaissIndex)
                    key = r.get('title', '')[:80]
                    faiss_scores[key] = r.get('relevance_score', 0.0)
                logger.info(f"  [FAISS] {len(faiss_scores)} résultats sémantiques obtenus")
            except Exception as e:
                logger.warning(f"  [FAISS] Erreur rank sémantique: {e}")

        # ── Scoring TF-IDF (base) ────────────────────────────────────────────
        scored_docs = self.scorer.score_documents(query, documents)

        # ── Fusion : TF-IDF + boost FAISS ───────────────────────────────────
        if faiss_scores:
            for doc in scored_docs:
                title_key = (doc.title or '')[:80]
                semantic_boost = faiss_scores.get(title_key, 0.0)
                # Combinaison linéaire : 40% TF-IDF + 60% FAISS (sémantique prioritaire)
                doc.relevance_score = 0.4 * doc.relevance_score + 0.6 * semantic_boost
            scored_docs.sort(key=lambda d: d.relevance_score, reverse=True)

        # Filtrage par score minimum
        min_score = self.config['min_relevance_score']
        filtered_docs = [doc for doc in scored_docs if doc.relevance_score >= min_score]

        logger.info(f"  [OK] {len(filtered_docs)} documents au-dessus du seuil ({min_score})")

        top_docs = filtered_docs[:top_k]
        logger.info(f"[OK] Rank: {len(top_docs)} documents sélectionnés ({'FAISS+TF-IDF' if faiss_scores else 'TF-IDF seul'})")
        return top_docs

    def augment(self, query: str, documents: List[Document], max_length: int = 6000) -> str:
        """
        Étape 3: AUGMENT
        Construit le contexte enrichi pour le LLM

        Args:
            query: Requête originale
            documents: Documents pertinents (déjà triés)
            max_length: Longueur maximale du contexte (en caractères)

        Returns:
            Contexte formaté prêt pour injection dans le prompt
        """
        if not documents:
            return ""

        logger.info(f"[NOTE] Augment: construction du contexte ({len(documents)} documents)")

        context_parts = [
            "=== CONTEXTE ENRICHI (SOURCES MULTIPLES) ===\n"
        ]

        current_length = len(context_parts[0])
        docs_included = 0

        for i, doc in enumerate(documents, 1):
            # Formater le document
            doc_text = self._format_document(doc, index=i)
            doc_length = len(doc_text)

            # Vérifier si on peut ajouter ce document
            if current_length + doc_length > max_length:
                logger.warning(f"[WARN] Limite de contexte atteinte ({current_length}/{max_length} caractères)")
                break

            context_parts.append(doc_text)
            current_length += doc_length
            docs_included += 1

        context_parts.append(f"\n=== FIN DU CONTEXTE ({docs_included} sources) ===\n")

        context = "\n".join(context_parts)
        logger.info(f"[OK] Augment: contexte de {len(context)} caractères avec {docs_included} documents")

        return context

    def search(self, query: str, top_k: int = 10, sources: List[str] = None) -> Tuple[List[Document], str]:
        """
        Pipeline complet: RETRIEVE -> RANK -> AUGMENT

        Args:
            query: Requête de recherche
            top_k: Nombre de documents à retourner
            sources: Sources à utiliser (None = toutes)

        Returns:
            (documents triés, contexte formaté)
        """
        logger.info(f"[LAUNCH] RAG Pipeline: '{query}' (top_k={top_k})")

        # Étape 1: Retrieve
        documents = self.retrieve(query, sources=sources)

        # Étape 2: Rank
        ranked_docs = self.rank(documents, query, top_k=top_k)

        # Étape 3: Augment
        context = self.augment(query, ranked_docs)

        logger.info(f"[OK] RAG Pipeline terminé: {len(ranked_docs)} documents, contexte de {len(context)} caractères")

        return ranked_docs, context

    # ==================== Méthodes de récupération ====================

    def _retrieve_from_cache(self, query: str) -> List[Document]:
        """Récupère depuis le cache local"""
        documents = []

        try:
            # Lister tous les fichiers de cache
            if not os.path.exists(self.cache_dir):
                return documents

            cache_files = [f for f in os.listdir(self.cache_dir) if f.endswith('.json')]

            # Rechercher dans chaque fichier
            query_lower = query.lower()
            keywords = self._extract_keywords(query)

            for cache_file in cache_files:
                cache_path = os.path.join(self.cache_dir, cache_file)

                # Vérifier si le cache est valide
                if not self._is_cache_valid(cache_path):
                    continue

                try:
                    with open(cache_path, 'r', encoding='utf-8') as f:
                        cached_data = json.load(f)

                    # Vérifier la pertinence
                    content = f"{cached_data.get('title', '')} {cached_data.get('content', '')}".lower()

                    # Simple keyword matching pour le cache
                    if any(kw in content for kw in keywords) or query_lower in content:
                        doc = Document(
                            content=cached_data.get('content', ''),
                            title=cached_data.get('title', 'Sans titre'),
                            source=cached_data.get('source', 'cache'),
                            url=cached_data.get('url'),
                            timestamp=datetime.fromisoformat(cached_data.get('timestamp', datetime.now().isoformat())),
                            source_type='cache'
                        )
                        documents.append(doc)

                        if len(documents) >= self.config['max_results_per_source']:
                            break

                except Exception as e:
                    logger.error(f"Erreur lecture cache {cache_file}: {e}")
                    continue

        except Exception as e:
            logger.error(f"[ERROR] Erreur retrieve cache: {e}")

        return documents

    def _retrieve_from_database(self, query: str) -> List[Document]:
        """Récupère depuis la base de données locale (articles RSS)"""
        documents = []

        if not self.db_manager:
            return documents

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Recherche dans les articles
            keywords = self._extract_keywords(query)
            search_pattern = f"%{query}%"

            cursor.execute("""
                SELECT id, title, content, link, pub_date, feed_url
                FROM articles
                WHERE (title LIKE ? OR content LIKE ?)
                ORDER BY pub_date DESC
                LIMIT ?
            """, (search_pattern, search_pattern, self.config['max_results_per_source']))

            rows = cursor.fetchall()

            for row in rows:
                # Extraire un nom de source lisible depuis feed_url
                source_name = 'database'
                if row[5]:  # feed_url
                    # Extraire le domaine de l'URL
                    try:
                        from urllib.parse import urlparse
                        parsed = urlparse(row[5])
                        source_name = parsed.netloc.replace('www.', '') or 'database'
                    except:
                        source_name = 'database'

                doc = Document(
                    content=row[2] or '',
                    title=row[1] or 'Sans titre',
                    source=source_name,
                    url=row[3],
                    timestamp=datetime.fromisoformat(row[4]) if row[4] else None,
                    source_type='database'
                )
                documents.append(doc)

        except Exception as e:
            logger.error(f"[ERROR] Erreur retrieve database: {e}")

        return documents

    def _retrieve_from_faiss(self, query: str) -> List[Document]:
        """Récupère directement depuis les index FAISS (recherche sémantique)"""
        documents = []
        if not self.rag_indexer or not getattr(self.rag_indexer, 'embedder', None):
            return documents
        if not self.rag_indexer.embedder.is_available():
            return documents

        try:
            faiss_results = self.rag_indexer.search(query, k=self.config.get('max_results_per_source', 10))
            for r in faiss_results:
                # Parser la date de façon sécurisée
                ts = None
                date_str = r.get('date', '')
                if date_str:
                    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
                        try:
                            ts = datetime.strptime(date_str[:19], fmt)
                            break
                        except (ValueError, TypeError):
                            continue

                # Extraire metadata domaine
                meta = {}
                for key in ('sentiment', 'theme', 'category', 'region', 'country',
                            'indicator', 'domain', 'chunk_index', 'total_chunks',
                            'author', 'unit'):
                    if key in r and r[key] is not None and r[key] != '':
                        meta[key] = r[key]

                doc = Document(
                    content=r.get('content', r.get('text', '')),
                    title=r.get('title', 'Sans titre'),
                    source=r.get('source', 'faiss'),
                    url=r.get('url') or None,
                    timestamp=ts,
                    relevance_score=r.get('relevance_score', 0.0),
                    source_type='faiss',
                    metadata=meta,
                )
                documents.append(doc)
        except Exception as e:
            logger.error(f"[ERROR] Erreur retrieve FAISS: {e}")

        return documents

    def _retrieve_from_rss(self, query: str) -> List[Document]:
        """Récupère depuis les flux RSS en temps réel"""
        documents = []
        # Les RSS sont déjà dans la database + indexés dans FAISS
        return documents

    def _retrieve_from_web(self, query: str) -> List[Document]:
        """Récupère depuis le web scraping async"""
        documents = []

        try:
            from rag_web_scraper import AsyncWebScraper, scrape_urls_sync

            # Créer le scraper
            scraper = AsyncWebScraper(cache_dir=self.cache_dir)

            # Générer les URLs de recherche
            urls = scraper.generate_search_urls(query, max_urls=self.config['max_results_per_source'])

            logger.info(f"[WEB] Web scraping: {len(urls)} URLs générées")

            # Scraper les URLs (version synchrone pour compatibilité)
            results = scrape_urls_sync(urls)

            # Convertir en documents
            for result in results:
                if result and result.get('content'):
                    doc = Document(
                        content=result['content'],
                        title=result.get('title', 'Sans titre'),
                        source=result.get('source', 'web'),
                        url=result.get('url'),
                        timestamp=datetime.fromisoformat(result['timestamp']) if result.get('timestamp') else datetime.now(),
                        source_type='web'
                    )
                    documents.append(doc)

            logger.info(f"[OK] Web scraping: {len(documents)} documents récupérés")

        except Exception as e:
            logger.error(f"[ERROR] Erreur retrieve web: {e}")

        return documents

    def _retrieve_from_demographic(self, query: str) -> List[Document]:
        """
        Récupère depuis les données démographiques indexées
        (OECD, Eurostat, World Bank, INSEE)
        """
        documents = []

        if not self.demographic_indexer:
            return documents

        try:
            # Rechercher dans l'index démographique
            demo_results = self.demographic_indexer.search_documents(
                query,
                limit=self.config['max_results_per_source']
            )

            # Convertir en objets Document
            for demo_dict in demo_results:
                doc = Document(
                    content=demo_dict['content'],
                    title=demo_dict['title'],
                    source=demo_dict['source'],
                    url=demo_dict.get('url'),
                    timestamp=datetime.fromisoformat(demo_dict['timestamp']) if demo_dict.get('timestamp') else datetime.now(),
                    relevance_score=demo_dict.get('relevance_score', 0.0),
                    source_type='demographic',
                    metadata=demo_dict.get('metadata', {})
                )
                documents.append(doc)

            logger.info(f"[OK] Demographic retrieve: {len(documents)} documents")

        except Exception as e:
            logger.error(f"[ERROR] Erreur retrieve demographic: {e}", exc_info=True)

        return documents

    # ==================== Méthodes utilitaires ====================

    def _is_cache_valid(self, cache_path: str) -> bool:
        """Vérifie si le cache est toujours valide"""
        if not os.path.exists(cache_path):
            return False

        cache_time = datetime.fromtimestamp(os.path.getmtime(cache_path))
        age = datetime.now() - cache_time

        return age < timedelta(hours=self.config['cache_ttl_hours'])

    def _extract_keywords(self, query: str) -> List[str]:
        """Extrait les mots-clés importants de la requête"""
        query = re.sub(r'[^\w\s]', '', query.lower())
        words = query.split()

        # Stopwords français basiques
        stopwords = {
            'le', 'la', 'les', 'de', 'des', 'du', 'et', 'en', 'un', 'une',
            'à', 'au', 'aux', 'dans', 'sur', 'par', 'pour', 'avec', 'sans',
            'plus', 'moins', 'très', 'bien', 'mal', 'trop', 'peu', 'car',
            'mais', 'ou', 'donc', 'or', 'ni', 'que', 'qui', 'quoi', 'dont'
        }

        keywords = [word for word in words
                   if len(word) > 3 and word not in stopwords]

        return keywords[:5]

    def _format_structured_content(self, content: str, meta: dict) -> str:
        """Formate les signaux quantitatifs en blocs structurés lisibles."""
        source = meta.get('source', '')
        domain = meta.get('domain', '')
        _STRUCTURED_SOURCES = (
            'market_fg', 'facteur_z', 'flux_strategiques', 'sec_corruption',
            'space_weather', 'carry_trade', 'cascade_index', 'correlation_regime',
            'market_regime', 'oracle', 'bond_signal',
        )
        if domain in ('economic', 'intelligence') or source in _STRUCTURED_SOURCES:
            # Couper les phrases en lignes pour préserver la structure clé-valeur
            lines = content.replace('. ', '.\n').split('\n')
            return '\n'.join(f"  {line.strip()}" for line in lines if line.strip())
        return content

    def _format_document(self, doc: Document, index: int) -> str:
        """Formate un document pour l'injection dans le prompt"""
        meta = doc.metadata or {}
        content = self._format_structured_content(doc.content, meta)

        formatted = f"\n### Source {index}: {doc.title}\n"
        formatted += f"**Type**: {doc.source_type} | **Source**: {doc.source} | **Pertinence**: {doc.relevance_score:.2f}\n"

        # Metadata domaine (sentiment, pays, catégorie, etc.)
        meta_parts = []
        for key, label in [('country', 'Pays'), ('region', 'Région'),
                           ('sentiment', 'Sentiment'), ('category', 'Catégorie'),
                           ('indicator', 'Indicateur'), ('theme', 'Thème'),
                           ('unit', 'Unité'), ('author', 'Auteur')]:
            val = meta.get(key)
            if val is not None and val != '':
                if isinstance(val, float):
                    meta_parts.append(f"**{label}**: {val:.2f}")
                else:
                    meta_parts.append(f"**{label}**: {val}")
        if meta_parts:
            formatted += ' | '.join(meta_parts) + '\n'

        formatted += f"{content}\n"

        if doc.url:
            formatted += f"**URL**: {doc.url}\n"

        formatted += "---"

        return formatted

    def update_config(self, **kwargs):
        """Met à jour la configuration du pipeline"""
        self.config.update(kwargs)
        logger.info(f"⚙ Configuration mise à jour: {kwargs}")


# Fonction factory
def create_rag_pipeline(db_manager=None, cache_dir: str = None, rag_indexer=None) -> RAGPipeline:
    """Crée une instance du pipeline RAG (avec indexer FAISS optionnel pour le ranking sémantique)"""
    return RAGPipeline(db_manager=db_manager, cache_dir=cache_dir, rag_indexer=rag_indexer)
