"""
ConflictRSSAnalyzer - Analyse des conflits via les articles RSS
Hérite de GeoNarrativeAnalyzer et se spécialise dans la détection de conflits
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Set, Tuple, Optional
from collections import defaultdict, Counter
import re

from .conflict_lexicon import CONFLICT_LEXICON, detect_conflict_keywords
from ..geo_narrative_analyzer import GeoNarrativeAnalyzer

logger = logging.getLogger(__name__)


class ConflictRSSAnalyzer(GeoNarrativeAnalyzer):
    """
    Analyseur spécialisé pour détecter les conflits dans les articles RSS
    Hérite de GeoNarrativeAnalyzer et étend ses capacités
    """

    def __init__(self, db_manager, entity_extractor=None, sentiment_analyzer=None):
        """
        Initialise l'analyseur de conflits RSS

        Args:
            db_manager: Gestionnaire de base de données pour accéder aux articles
            entity_extractor: Extracteur d'entités (optionnel)
            sentiment_analyzer: Analyseur de sentiment (optionnel)
        """
        super().__init__(db_manager, entity_extractor)
        self.sentiment_analyzer = sentiment_analyzer

        # Étendre le lexique géopolitique avec les termes de conflits
        self._extend_geopolitical_lexicon()

        # Configurations spécifiques aux conflits
        self.conflict_min_confidence = 0.7
        self.conflict_min_articles = 3
        self.sentiment_threshold = -0.3  # Seuil de sentiment négatif pour escalade

        logger.info("[OK] ConflictRSSAnalyzer initialisé")

    def _extend_geopolitical_lexicon(self):
        """Étend le lexique géopolitique avec les termes de conflits"""
        # Ajouter tous les termes français du lexique conflits
        for category, data in CONFLICT_LEXICON.items():
            for term in data['terms_fr']:
                self.geopolitical_lexicon.add(term)

        logger.info(f"[LEXICON] Lexique étendu: {len(self.geopolitical_lexicon)} termes")

    def extract_conflict_events(self, days: int = 7, min_confidence: float = 0.7,
                                language: str = 'fr') -> Dict[str, Any]:
        """
        Extrait les événements de conflits des articles RSS

        Args:
            days: Nombre de jours à analyser
            min_confidence: Seuil minimum de confiance
            language: Langue des articles ('fr' ou 'en')

        Returns:
            Analyse des conflits avec événements, statistiques et scores
        """
        try:
            logger.info(f"[CONFLICT RSS] Extraction sur {days} jours (min confidence: {min_confidence})")

            # 1. Récupérer les articles récents
            articles_by_country = self._get_recent_articles_by_country(days)
            total_articles = sum(len(articles) for articles in articles_by_country.values())

            if total_articles == 0:
                logger.warning("[CONFLICT RSS] Aucun article trouvé")
                return self._get_fallback_conflict_analysis(days)

            logger.info(f"[CONFLICT RSS] {total_articles} articles dans {len(articles_by_country)} pays")

            # 2. Analyser chaque article pour détecter les conflits
            conflict_articles = []
            article_analysis = []

            for country, articles in articles_by_country.items():
                for article in articles:
                    analysis = self._analyze_article_for_conflict(article, language)

                    if analysis['is_conflict'] and analysis['confidence'] >= min_confidence:
                        conflict_articles.append(article)
                        article_analysis.append({
                            **analysis,
                            'country': country,
                            'article_id': article.get('id'),
                            'title': article.get('title', '')[:100]
                        })

            logger.info(f"[CONFLICT RSS] {len(conflict_articles)} articles de conflits détectés")

            # 3. Agréger par pays et type de conflit
            by_country = defaultdict(list)
            by_category = defaultdict(int)
            by_type = defaultdict(int)

            for analysis in article_analysis:
                country = analysis['country']
                by_country[country].append(analysis)

                for category in analysis.get('categories', []):
                    by_category[category] += 1

                event_type = analysis.get('event_type', 'Unknown')
                by_type[event_type] += 1

            # 4. Calculer les métriques de gravité
            severity_metrics = self._calculate_severity_metrics(article_analysis)

            # 5. Identifier les hotspots
            hotspots = self._identify_conflict_hotspots(by_country)

            # 6. Analyser les tendances temporelles
            trends = self._analyze_temporal_trends(conflict_articles, days)

            result = {
                'success': True,
                'period_days': days,
                'total_articles_analyzed': total_articles,
                'conflict_articles_count': len(conflict_articles),
                'conflict_ratio': len(conflict_articles) / total_articles if total_articles > 0 else 0,
                'by_country': {
                    country: {
                        'count': len(analyses),
                        'avg_confidence': sum(a['confidence'] for a in analyses) / len(analyses) if analyses else 0,
                        'avg_sentiment': sum(a.get('sentiment', 0) for a in analyses) / len(analyses) if analyses else 0
                    }
                    for country, analyses in by_country.items()
                },
                'by_category': dict(by_category),
                'by_type': dict(by_type),
                'severity_metrics': severity_metrics,
                'hotspots': hotspots,
                'temporal_trends': trends,
                'sample_articles': [
                    {
                        'title': analysis['title'],
                        'country': analysis['country'],
                        'confidence': analysis['confidence'],
                        'categories': analysis.get('categories', []),
                        'event_type': analysis.get('event_type', 'Unknown')
                    }
                    for analysis in article_analysis[:10]  # Échantillon de 10 articles
                ],
                'timestamp': datetime.now().isoformat(),
                'language': language,
                'min_confidence': min_confidence
            }

            logger.info(f"[OK] Conflict RSS analysis: {len(conflict_articles)} conflits détectés")
            return result

        except Exception as e:
            logger.error(f"[ERROR] Conflict RSS extraction error: {e}", exc_info=True)
            return self._get_fallback_conflict_analysis(days)

    def _analyze_article_for_conflict(self, article: Dict, language: str = 'fr') -> Dict[str, Any]:
        """
        Analyse un article pour détecter la présence de conflit

        Args:
            article: Données de l'article
            language: Langue de l'article

        Returns:
            Résultat d'analyse avec scores de confiance
        """
        title = article.get('title', '')
        content = article.get('content', '')
        full_text = f"{title}. {content}"

        # 1. Détection de mots-clés de conflit
        has_conflict, matched_terms, confidence, categories = detect_conflict_keywords(
            full_text, language, min_matches=2
        )

        if not has_conflict:
            return {
                'is_conflict': False,
                'confidence': 0.0,
                'categories': [],
                'matched_terms': []
            }

        # 2. Analyse de sentiment (si disponible)
        sentiment_score = 0.0
        if self.sentiment_analyzer:
            try:
                sentiment_result = self.sentiment_analyzer.analyze_sentiment(full_text)
                sentiment_score = sentiment_result.get('score', 0.0)
            except Exception as e:
                logger.debug(f"Erreur analyse sentiment: {e}")

        # 3. Extraction d'entités (si disponible)
        entities = {}
        if self.entity_extractor and len(full_text) > 100:
            try:
                entities = self.entity_extractor.extract_entities(full_text)
            except Exception as e:
                logger.debug(f"Erreur extraction entités: {e}")

        # 4. Déterminer le type d'événement basé sur les catégories
        event_type = self._classify_conflict_type(categories, matched_terms)

        # 5. Calculer le score de confiance final
        final_confidence = self._calculate_final_confidence(
            confidence, sentiment_score, len(matched_terms), entities
        )

        return {
            'is_conflict': True,
            'confidence': final_confidence,
            'categories': categories,
            'matched_terms': matched_terms,
            'sentiment': sentiment_score,
            'entities': entities,
            'event_type': event_type,
            'article_length': len(full_text)
        }

    def _classify_conflict_type(self, categories: List[str], matched_terms: List[Dict]) -> str:
        """Classifie le type de conflit basé sur les catégories détectées"""
        category_weights = defaultdict(float)

        for term in matched_terms:
            category = term['category']
            weight = term['weight']
            category_weights[category] += weight

        if not category_weights:
            return 'Unknown'

        # Déterminer la catégorie dominante
        dominant_category = max(category_weights.items(), key=lambda x: x[1])[0]

        # Mapping vers les types UCDP/ACLED
        type_mapping = {
            'armed_conflict': 'Battles',
            'violence_against_civilians': 'Violence against civilians',
            'explosions_remote_violence': 'Explosions/Remote violence',
            'terrorism_extremism': 'Terrorism',
            'conflict_types': 'Other conflict',
            'humanitarian_consequences': 'Humanitarian crisis',
            'diplomacy_resolution': 'Diplomatic tensions'
        }

        return type_mapping.get(dominant_category, 'Other conflict')

    def _calculate_final_confidence(self, keyword_confidence: float, sentiment_score: float,
                                    term_count: int, entities: Dict) -> float:
        """Calcule le score de confiance final pour un événement de conflit"""
        confidence = keyword_confidence

        # Bonus pour sentiment négatif (escalade)
        if sentiment_score < self.sentiment_threshold:
            confidence += 0.1

        # Bonus pour nombre élevé de termes détectés
        if term_count >= 5:
            confidence += 0.05
        elif term_count >= 3:
            confidence += 0.02

        # Bonus pour présence d'entités géographiques
        if entities and entities.get('locations'):
            confidence += 0.05

        # Bonus pour présence d'organisations (groupes armés)
        if entities and entities.get('organizations'):
            confidence += 0.03

        return min(1.0, max(0.0, confidence))

    def _calculate_severity_metrics(self, article_analysis: List[Dict]) -> Dict[str, Any]:
        """Calcule les métriques de gravité des conflits détectés"""
        if not article_analysis:
            return {
                'overall_severity': 'low',
                'avg_confidence': 0.0,
                'avg_sentiment': 0.0,
                'conflict_intensity': 0.0
            }

        confidences = [a['confidence'] for a in article_analysis if 'confidence' in a]
        sentiments = [a.get('sentiment', 0) for a in article_analysis]

        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0
        avg_sentiment = sum(sentiments) / len(sentiments) if sentiments else 0.0

        # Calculer l'intensité du conflit
        intensity = avg_confidence * (1 - (avg_sentiment + 1) / 2)  # Normaliser sentiment entre 0 et 1

        # Déterminer la sévérité globale
        if intensity > 0.7:
            severity = 'high'
        elif intensity > 0.4:
            severity = 'medium'
        else:
            severity = 'low'

        return {
            'overall_severity': severity,
            'avg_confidence': avg_confidence,
            'avg_sentiment': avg_sentiment,
            'conflict_intensity': intensity,
            'high_confidence_count': len([c for c in confidences if c >= 0.8]),
            'negative_sentiment_count': len([s for s in sentiments if s < -0.3])
        }

    def _identify_conflict_hotspots(self, by_country: Dict[str, List]) -> List[Dict[str, Any]]:
        """Identifie les zones de conflit (hotspots)"""
        hotspots = []

        for country, analyses in by_country.items():
            if len(analyses) >= self.conflict_min_articles:
                confs = [a['confidence'] for a in analyses if 'confidence' in a]
                sents = [a.get('sentiment', 0) for a in analyses]
                avg_confidence = sum(confs) / len(confs) if confs else 0.0
                avg_sentiment = sum(sents) / len(sents) if sents else 0.0

                # Catégories dominantes
                all_categories = []
                for a in analyses:
                    all_categories.extend(a.get('categories', []))

                category_counter = Counter(all_categories)
                dominant_categories = [cat for cat, count in category_counter.most_common(3)]

                hotspots.append({
                    'country': country,
                    'article_count': len(analyses),
                    'avg_confidence': avg_confidence,
                    'avg_sentiment': avg_sentiment,
                    'dominant_categories': dominant_categories,
                    'severity': 'high' if avg_confidence >= 0.8 else 'medium' if avg_confidence >= 0.6 else 'low'
                })

        # Trier par nombre d'articles et confiance
        hotspots.sort(key=lambda x: (x['article_count'], x['avg_confidence']), reverse=True)

        return hotspots[:10]  # Top 10 hotspots

    def _analyze_temporal_trends(self, conflict_articles: List[Dict], days: int) -> Dict[str, Any]:
        """Analyse les tendances temporelles des conflits"""
        if not conflict_articles:
            return {'daily_counts': {}, 'trend': 'stable'}

        # Compter par jour (simplifié - utilise la date de publication)
        daily_counts = defaultdict(int)
        for article in conflict_articles:
            pub_date = article.get('pub_date')
            if isinstance(pub_date, str):
                date_part = pub_date[:10]  # YYYY-MM-DD
                daily_counts[date_part] += 1
            elif isinstance(pub_date, datetime):
                date_part = pub_date.strftime('%Y-%m-%d')
                daily_counts[date_part] += 1

        # Déterminer la tendance
        dates = sorted(daily_counts.keys())
        if len(dates) >= 3:
            recent_counts = [daily_counts[d] for d in dates[-3:]]
            if recent_counts[-1] > recent_counts[0] * 1.5:
                trend = 'increasing'
            elif recent_counts[-1] < recent_counts[0] * 0.7:
                trend = 'decreasing'
            else:
                trend = 'stable'
        else:
            trend = 'insufficient_data'

        return {
            'daily_counts': dict(daily_counts),
            'trend': trend,
            'peak_day': max(daily_counts.items(), key=lambda x: x[1])[0] if daily_counts else None,
            'peak_count': max(daily_counts.values()) if daily_counts else 0
        }

    def _get_fallback_conflict_analysis(self, days: int) -> Dict[str, Any]:
        """Retourne une analyse de fallback en cas d'erreur"""
        return {
            'success': True,
            'period_days': days,
            'total_articles_analyzed': 0,
            'conflict_articles_count': 0,
            'conflict_ratio': 0,
            'by_country': {},
            'by_category': {},
            'by_type': {},
            'severity_metrics': {
                'overall_severity': 'low',
                'avg_confidence': 0.0,
                'avg_sentiment': 0.0,
                'conflict_intensity': 0.0
            },
            'hotspots': [],
            'temporal_trends': {'daily_counts': {}, 'trend': 'stable'},
            'sample_articles': [],
            'timestamp': datetime.now().isoformat(),
            'language': 'fr',
            'min_confidence': self.conflict_min_confidence,
            'message': 'Données temporairement indisponibles'
        }

    def get_conflict_entity_network(self, days: int = 7, min_occurrences: int = 2) -> Dict[str, Any]:
        """
        Construit un réseau d'entités co-occurentes dans les articles de conflits

        Args:
            days: Nombre de jours
            min_occurrences: Occurrence minimum pour inclure une entité

        Returns:
            Réseau d'entités pour visualisation
        """
        try:
            articles_by_country = self._get_recent_articles_by_country(days)
            all_articles = []
            for articles in articles_by_country.values():
                all_articles.extend(articles)

            if not all_articles:
                return {'success': False, 'error': 'No articles found', 'nodes': [], 'edges': []}

            # Extraire les entités de chaque article
            entity_cooccurrences = defaultdict(lambda: defaultdict(int))
            entity_articles = defaultdict(list)

            for article in all_articles[:100]:  # Limiter pour la performance
                text = f"{article.get('title', '')}. {article.get('content', '')}"
                if self.entity_extractor:
                    entities = self.entity_extractor.extract_entities(text)
                    # Regrouper par type d'entité
                    all_entity_texts = []
                    for entity_type, entity_list in entities.items():
                        if entity_type != 'all_entities':
                            for entity in entity_list[:5]:  # Limiter le nombre
                                entity_text = entity.get('text', '')
                                if entity_text:
                                    all_entity_texts.append(entity_text)

                    # Compter les co-occurrences
                    for i, entity1 in enumerate(all_entity_texts):
                        entity_articles[entity1].append(article.get('id', ''))
                        for entity2 in all_entity_texts[i+1:]:
                            if entity1 != entity2:
                                entity_cooccurrences[entity1][entity2] += 1
                                entity_cooccurrences[entity2][entity1] += 1

            # Filtrer les entités peu fréquentes
            frequent_entities = {
                entity for entity, articles in entity_articles.items()
                if len(articles) >= min_occurrences
            }

            # Construire les nœuds et les arêtes
            nodes = []
            edges = []

            for entity in frequent_entities:
                nodes.append({
                    'id': entity,
                    'label': entity,
                    'size': len(entity_articles[entity]),
                    'type': self._classify_entity_type(entity)
                })

            for entity1 in frequent_entities:
                for entity2, weight in entity_cooccurrences[entity1].items():
                    if entity2 in frequent_entities and entity1 < entity2 and weight >= 2:
                        edges.append({
                            'source': entity1,
                            'target': entity2,
                            'weight': weight,
                            'label': f'{weight} co-occurrences'
                        })

            return {
                'success': True,
                'period_days': days,
                'nodes': nodes[:50],  # Limiter à 50 nœuds
                'edges': edges[:100],  # Limiter à 100 arêtes
                'total_entities': len(frequent_entities),
                'total_cooccurrences': sum(len(coocs) for coocs in entity_cooccurrences.values()) // 2,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"[ERROR] Conflict entity network error: {e}")
            return {
                'success': False,
                'error': str(e),
                'nodes': [],
                'edges': []
            }

    def _classify_entity_type(self, entity: str) -> str:
        """Classifie le type d'une entité basé sur des motifs"""
        entity_lower = entity.lower()

        # Détection simple basée sur les mots-clés
        if any(keyword in entity_lower for keyword in ['army', 'forces', 'military', 'rebels', 'militia']):
            return 'armed_group'
        elif any(keyword in entity_lower for keyword in ['un', 'nato', 'eu', 'organization', 'coalition']):
            return 'international_organization'
        elif any(keyword in entity_lower for keyword in ['city', 'region', 'province', 'district', 'zone']):
            return 'location'
        elif any(keyword in entity_lower for keyword in ['minister', 'president', 'leader', 'commander']):
            return 'person'
        elif any(keyword in entity_lower for keyword in ['agreement', 'treaty', 'resolution', 'sanctions']):
            return 'legal_instrument'
        else:
            return 'other'


# Factory function
def get_conflict_rss_analyzer(db_manager, entity_extractor=None, sentiment_analyzer=None) -> ConflictRSSAnalyzer:
    """Retourne une instance de ConflictRSSAnalyzer"""
    return ConflictRSSAnalyzer(db_manager, entity_extractor, sentiment_analyzer)


# Export
__all__ = ['ConflictRSSAnalyzer', 'get_conflict_rss_analyzer']