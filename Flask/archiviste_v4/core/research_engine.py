# Flask/archiviste_v4/core/research_engine.py
"""
Moteur de recherche résiliente avec apprentissage progressif pour Archiviste v4.0
"""

import logging
import hashlib
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor  # used by executor

from .database import ArchivisteDatabaseV4, ResearchMemory
from ..config import (
    ENHANCEMENT_THRESHOLD,
    STRATEGIC_SELECTION_SIZE,
    MAX_ARTICLES_PER_SOURCE,
    MAX_ARTICLES_PER_DECADE,
    REQUEST_TIMEOUT,
    RATE_LIMIT_PER_SECOND
)

logger = logging.getLogger(__name__)


class ResilientResearchEngine:
    """
    Moteur de recherche résilient qui s'enrichit progressivement
    """

    def __init__(self, database: ArchivisteDatabaseV4):
        """
        Initialise le moteur de recherche

        Args:
            database: Instance de ArchivisteDatabaseV4
        """
        self.database = database
        self.enhancement_threshold = ENHANCEMENT_THRESHOLD
        self.executor = ThreadPoolExecutor(max_workers=4)

    # CORRECTION : Retirer 'async' - c'est une méthode synchrone
    def resilient_search(
        self,
        theme_id: int,
        period_key: str,
        keywords: List[str],
        current_results: List[Dict[str, Any]]
    ) -> Tuple[List[Dict], Dict]:
        """
        Recherche résiliente qui s'enrichit avec l'expérience

        Args:
            theme_id: ID du thème
            period_key: Clé de période (ex: "1920-1930")
            keywords: Mots-clés de recherche
            current_results: Résultats actuels des sources

        Returns:
            (articles_enrichis, metadata_apprentissage)
        """

        # 1. Générer signature de requête
        query_signature = self._generate_query_signature(theme_id, period_key, keywords)

        # 2. Utiliser les résultats déjà collectés par MultiSourceResilientArchivist
        # (_parallel_search est inutile ici : le vrai travail est fait en amont)
        results = current_results

        # 3. Chercher mémoires similaires
        existing_memories = self.database.find_similar_memories(
            query_signature, theme_id, period_key
        )

        # 3. Dédupliquer les résultats des sources (les mémoires contiennent des IDs, pas des dicts)
        combined_results = self._combine_results(results, [])

        # 4. Enrichir avec mémoire ou créer nouvelle
        if existing_memories:
            logger.info(f"📚 {len(existing_memories)} mémoires trouvées - enrichissement")
            return self._enhance_with_memory(
                query_signature, current_results, existing_memories
            )
        else:
            logger.info("🆕 Nouvelle recherche - création de mémoire")
            # Utiliser combined_results (sources) en priorité, fallback sur current_results
            data = combined_results if combined_results else current_results
            return self._create_new_memory(
                query_signature, theme_id, period_key, data
            )

    def _combine_results(
        self,
        source_results: List[Dict],
        memory_results: List[Dict]
    ) -> List[Dict[str, Any]]:
        """
        Combine les résultats des sources avec les mémoires

        Args:
            source_results: Résultats des sources
            memory_results: Résultats des mémoires

        Returns:
            Liste combinée et dédoublonnée
        """
        combined = source_results + memory_results

        # Dédupliquer par ID
        seen_ids = set()
        unique_results = []
        for article in combined:
            article_id = article.get('id')
            if article_id and article_id not in seen_ids:
                seen_ids.add(article_id)
                unique_results.append(article)

        return unique_results

    def _enhance_with_memory(
        self,
        query_signature: str,
        current_results: List[Dict],
        existing_memories: List
    ) -> Tuple[List[Dict], Dict]:
        """Enrichit les résultats avec les mémoires existantes"""
        try:
            # Les mémoires ne gardent que les ids : sans titre, les articles retrouvés
            # étaient écartés par la sélection. On les relit dans archived_articles.
            memory_ids = []
            for mem in existing_memories:
                memory_ids.extend(getattr(mem, 'selected_articles', None) or [])
            memory_articles = self.database.get_archived_articles(memory_ids)

            strategic_selection = self._strategic_article_selection(
                current_results, memory_articles
            )

            self.database.update_memory_reuse(query_signature)

            metadata = {
                'strategy': 'memory_enhanced',
                'memories_used': len(existing_memories),
                'total_articles_before': len(current_results),
                'total_articles_after': len(strategic_selection),
                'confidence_score': self._calculate_confidence(
                    existing_memories, strategic_selection
                )
            }
            return strategic_selection, metadata

        except Exception as e:
            logger.error(f"[ERROR] _enhance_with_memory: {e}")
            return self._create_new_memory(
                query_signature,
                getattr(existing_memories[0], 'theme_id', 0) if existing_memories else 0,
                getattr(existing_memories[0], 'period_key', '') if existing_memories else '',
                current_results
            )

    def _create_new_memory(
        self,
        query_signature: str,
        theme_id: int,
        period_key: str,
        results: List[Dict]
    ) -> Tuple[List[Dict], Dict]:
        """Crée une nouvelle mémoire à partir des résultats"""

        # 1. Sélection stratégique initiale
        selected_articles = self._strategic_selection_initial(results)

        # 2. Analyser patterns temporels
        temporal_markers = self._extract_temporal_patterns(selected_articles)

        # 3. Générer tags thématiques
        thematic_tags = self._generate_thematic_tags(selected_articles)

        # 4. Calculer scores de pertinence
        relevance_scores = self._calculate_relevance_scores(selected_articles)

        # 5. Créer et sauvegarder mémoire
        memory = ResearchMemory(
            query_signature=query_signature,
            theme_id=theme_id,
            period_key=period_key,
            selected_articles=[a.get('id') for a in selected_articles],
            relevance_scores=relevance_scores,
            temporal_markers=temporal_markers,
            thematic_tags=thematic_tags,
            cumulative_score=sum(relevance_scores) / len(relevance_scores) if relevance_scores else 0.0
        )

        self.database.save_research_memory(memory)

        metadata = {
            'strategy': 'new_memory',
            'articles_selected': len(selected_articles),
            'temporal_markers_found': len(temporal_markers),
            'thematic_tags': len(thematic_tags),
            'avg_relevance': memory.cumulative_score,
            'enrichment_level': 0
        }

        return selected_articles, metadata

    # =========================================================================
    # SÉLECTION STRATÉGIQUE
    # =========================================================================

    def _strategic_article_selection(
        self,
        current: List[Dict],
        memory: List[Dict]
    ) -> List[Dict]:
        """
        Sélection stratégique : 20 premiers + 20 derniers

        Algorithme:
        1. Top 10 pertinents (current)
        2. Top 10 pertinents (memory)
        3. Plus anciens 10 (current)
        4. Plus anciens 10 (memory)
        5. Dédupliquer et diversifier
        """

        # Filtrer les stubs mémoire (objets sans titre = IDs seuls sans données complètes)
        current = [a for a in current if a.get('title')]
        memory = [a for a in memory if a.get('title')]

        # Trier par pertinence
        current_sorted = sorted(
            current,
            key=lambda x: x.get('relevance_score', 0),
            reverse=True
        )
        memory_sorted = sorted(
            memory,
            key=lambda x: x.get('relevance_score', 0),
            reverse=True
        )

        selection = []

        # Top 10 pertinents (current)
        selection.extend(current_sorted[:10])

        # Top 10 pertinents (memory)
        selection.extend(memory_sorted[:10])

        # Plus anciens (diversification temporelle)
        current_by_date = sorted(current, key=lambda x: x.get('year', 9999))
        memory_by_date = sorted(memory, key=lambda x: x.get('year', 9999))

        selection.extend(current_by_date[:10])
        selection.extend(memory_by_date[:10])

        # Dédupliquer
        seen_ids = set()
        unique_selection = []

        for article in selection:
            article_id = article.get('id')
            if article_id and article_id not in seen_ids:
                seen_ids.add(article_id)
                unique_selection.append(article)

        # Diversification finale
        if len(unique_selection) > STRATEGIC_SELECTION_SIZE:
            unique_selection = self._diversify_selection(unique_selection)

        return unique_selection[:STRATEGIC_SELECTION_SIZE]

    def _strategic_selection_initial(self, results: List[Dict]) -> List[Dict]:
        """Sélection stratégique pour nouvelle mémoire"""
        # Filtrer les stubs sans titre (mémoires incomplètes)
        results = [a for a in results if a.get('title')]
        if not results:
            return []

        # Trier par pertinence
        sorted_results = sorted(
            results,
            key=lambda x: x.get('relevance_score', 0),
            reverse=True
        )

        # Trier par date (plus anciens)
        by_date = sorted(results, key=lambda x: x.get('year', 9999))

        # Combiner: 20 pertinents + 20 anciens
        selection = []
        selection.extend(sorted_results[:20])
        selection.extend(by_date[:20])

        # Dédupliquer
        seen = set()
        unique = []
        for article in selection:
            aid = article.get('id')
            if aid and aid not in seen:
                seen.add(aid)
                unique.append(article)

        return unique[:STRATEGIC_SELECTION_SIZE]

    def _diversify_selection(self, articles: List[Dict]) -> List[Dict]:
        """Diversifie la sélection pour éviter la redondance"""

        diverse = []
        used_sources = {}
        used_periods = {}

        for article in articles:
            source = article.get('source', 'unknown')
            period = str(article.get('year', 0))[:3]  # Décennie

            # Compter usage source et période
            source_count = used_sources.get(source, 0)
            period_count = used_periods.get(period, 0)

            # Limiter par source et période
            if source_count < MAX_ARTICLES_PER_SOURCE and period_count < MAX_ARTICLES_PER_DECADE:
                diverse.append(article)
                used_sources[source] = source_count + 1
                used_periods[period] = period_count + 1

        return diverse

    # =========================================================================
    # APPRENTISSAGE ET ASSOCIATIONS
    # =========================================================================

    # CORRECTION : Retirer 'async' 
    def _learn_associations(
        self,
        current: List[Dict],
        memory: List[Dict]
    ) -> List[Dict[str, Any]]:
        """Apprend des associations entre articles"""

        associations = []

        for curr_article in current[:10]:  # Limiter pour performance
            curr_id = curr_article.get('id')
            if not curr_id:
                continue

            for mem_article in memory[:10]:
                mem_id = mem_article.get('id')
                if not mem_id or mem_id == curr_id:
                    continue

                # Calculer force de l'association
                strength = self._calculate_association_strength(
                    curr_article, mem_article
                )

                if strength > 0.3:  # Seuil de pertinence
                    # Déterminer type d'association
                    assoc_type = self._determine_association_type(
                        curr_article, mem_article
                    )

                    associations.append({
                        'source_article_id': curr_id,
                        'associated_article_id': mem_id,
                        'association_type': assoc_type,
                        'strength': strength
                    })

        return associations

    def _calculate_association_strength(
        self,
        article1: Dict,
        article2: Dict
    ) -> float:
        """Calcule la force d'association entre deux articles"""

        strength = 0.0

        # 1. Similarité de mots-clés
        keywords1 = set(article1.get('keywords_found', []))
        keywords2 = set(article2.get('keywords_found', []))

        if keywords1 and keywords2:
            intersection = keywords1 & keywords2
            union = keywords1 | keywords2
            if union:
                strength += (len(intersection) / len(union)) * 0.4

        # 2. Proximité temporelle
        year1 = article1.get('year', 0)
        year2 = article2.get('year', 0)

        if year1 and year2:
            year_diff = abs(year1 - year2)
            if year_diff <= 2:
                strength += 0.3
            elif year_diff <= 5:
                strength += 0.2

        # 3. Même source ou type
        if article1.get('newspaper') == article2.get('newspaper'):
            strength += 0.1

        return min(strength, 1.0)

    def _determine_association_type(
        self,
        article1: Dict,
        article2: Dict
    ) -> str:
        """Détermine le type d'association"""

        year_diff = abs(article1.get('year', 0) - article2.get('year', 0))

        if year_diff <= 1:
            return 'temporal'

        keywords1 = set(article1.get('keywords_found', []))
        keywords2 = set(article2.get('keywords_found', []))

        if keywords1 and keywords2:
            overlap = len(keywords1 & keywords2) / len(keywords1 | keywords2)
            if overlap > 0.5:
                return 'thematic'

        return 'semantic'

    # =========================================================================
    # EXTRACTION DE PATTERNS ET TAGS
    # =========================================================================

    def _extract_temporal_patterns(self, articles: List[Dict]) -> List[str]:
        """Extrait les patterns temporels des articles"""

        markers = set()

        for article in articles:
            year = article.get('year')
            if year:
                # Décennie
                decade = f"{str(year)[:3]}0s"
                markers.add(decade)

                # Année exacte pour événements importants
                title = article.get('title', '').lower()
                if any(word in title for word in ['guerre', 'crise', 'traité', 'accord']):
                    markers.add(str(year))

        return list(markers)[:8]

    def _generate_thematic_tags(self, articles: List[Dict]) -> List[str]:
        """Génère des tags thématiques à partir des articles"""

        tag_counts = {}

        for article in articles:
            keywords = article.get('keywords_found', [])
            for keyword in keywords:
                tag_counts[keyword] = tag_counts.get(keyword, 0) + 1

        # Trier par fréquence et retourner top tags
        sorted_tags = sorted(
            tag_counts.items(),
            key=lambda x: x[1],
            reverse=True
        )

        return [tag for tag, count in sorted_tags[:10]]

    def _refine_thematic_tags(
        self,
        existing_tags: List[str],
        new_articles: List[Dict]
    ) -> List[str]:
        """Affine les tags thématiques avec nouveaux articles"""

        new_tags = self._generate_thematic_tags(new_articles)

        # Fusionner avec tags existants
        combined = list(set(existing_tags + new_tags))

        # Recalculer importance
        tag_scores = {}
        for tag in combined:
            score = 0.0
            if tag in existing_tags:
                score += 0.6  # Bonus pour tags existants
            if tag in new_tags:
                score += 0.4  # Bonus pour nouveaux tags
            tag_scores[tag] = score

        # Trier et retourner top
        sorted_tags = sorted(
            tag_scores.items(),
            key=lambda x: x[1],
            reverse=True
        )

        return [tag for tag, score in sorted_tags[:15]]

    def _calculate_relevance_scores(self, articles: List[Dict]) -> List[float]:
        """Calcule les scores de pertinence pour chaque article"""
        return [article.get('relevance_score', 0.5) for article in articles]

    # =========================================================================
    # UTILITAIRES
    # =========================================================================

    def _generate_query_signature(
        self,
        theme_id: int,
        period_key: str,
        keywords: List[str]
    ) -> str:
        """Génère une signature unique pour la requête"""

        # Normaliser keywords
        normalized_keywords = sorted([k.lower().strip() for k in keywords])
        keyword_str = '_'.join(normalized_keywords)

        # Combiner avec thème et période
        signature_str = f"{theme_id}_{period_key}_{keyword_str}"

        # Hash pour signature compacte
        return hashlib.md5(signature_str.encode()).hexdigest()

    def _calculate_confidence(
        self,
        memories: List[ResearchMemory],
        selection: List[Dict]
    ) -> float:
        """Calcule un score de confiance global"""

        if not memories or not selection:
            return 0.5

        # Facteurs de confiance
        memory_quality = sum(m.quality_score for m in memories) / len(memories)
        memory_reuse = min(sum(m.reuse_count for m in memories) / (len(memories) * 10), 1.0)
        selection_quality = sum(a.get('relevance_score', 0) for a in selection) / len(selection)

        # Pondération
        confidence = (
            memory_quality * 0.4 +
            memory_reuse * 0.3 +
            selection_quality * 0.3
        )

        return min(confidence, 1.0)

    # CORRECTION : Retirer 'async'
    def get_enrichment_suggestions(
        self,
        theme_id: int,
        period_key: str
    ) -> Optional[Dict[str, Any]]:
        """
        Retourne des suggestions d'enrichissement basées sur l'historique

        Args:
            theme_id: ID du thème
            period_key: Clé de période

        Returns:
            Dict avec suggested_patterns, suggested_keywords, temporal_markers, confidence
        """
        try:
            return self.database.get_enrichment_suggestions(theme_id, period_key)
        except Exception as e:
            logger.error(f"[ERROR] Failed to get enrichment suggestions: {e}")
            return {
                'suggested_patterns': [],
                'suggested_keywords': [],
                'temporal_markers': [],
                'confidence': 0.0
            }

    def cleanup_old_memories(self, days: int = 90) -> int:
        """
        Nettoie les mémoires trop anciennes

        Args:
            days: Âge maximum en jours

        Returns:
            Nombre de mémoires supprimées
        """
        return self.database.cleanup_old_memories(days)


# Alias pour compatibilité avec les imports existants
ResearchEngine = ResilientResearchEngine