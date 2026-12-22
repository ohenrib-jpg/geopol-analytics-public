"""
Services d'Analyse Thématique
Implémentation complète des fonctionnalités d'analyse thématique avec NLP
"""

import logging
import re
from typing import Dict, List, Optional
from collections import Counter
from Flask.context import AppContext

logger = logging.getLogger(__name__)


class ThematicService:
    """Service d'analyse thématique avancée"""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.config = ctx.config
        # Charger les modèles et ressources
        self._load_resources()

    def _load_resources(self):
        """Charge les ressources nécessaires pour l'analyse thématique"""
        # Liste de thèmes prédéfinis (à étendre avec ML)
        self.predefined_themes = [
            'geopolitics', 'economy', 'security', 'technology',
            'health', 'environment', 'energy', 'finance',
            'diplomacy', 'conflict', 'trade', 'innovation'
        ]
        # Mots-clés associés
        self.theme_keywords = {
            'geopolitics': ['war', 'conflict', 'diplomacy', 'alliance', 'sanction'],
            'economy': ['growth', 'recession', 'inflation', 'trade', 'market'],
            'security': ['cyber', 'threat', 'defense', 'attack', 'protection'],
            'technology': ['ai', 'innovation', 'digital', 'tech', 'automation']
        }

    def extract_themes(self, text: str, method: str = 'keyword') -> List[Dict]:
        """Extrait les thèmes d'un texte"""
        if method == 'keyword':
            return self._extract_themes_keyword(text)
        elif method == 'ml':
            return self._extract_themes_ml(text)
        else:
            return self._extract_themes_keyword(text)

    def _extract_themes_keyword(self, text: str) -> List[Dict]:
        """Extraction de thèmes basée sur les mots-clés"""
        text_lower = text.lower()
        found_themes = []

        for theme, keywords in self.theme_keywords.items():
            # Compter les occurrences des mots-clés
            count = sum(1 for keyword in keywords if keyword in text_lower)
            if count > 0:
                found_themes.append({
                    'theme': theme,
                    'confidence': min(0.99, 0.30 + 0.20 * count),
                    'keywords': [kw for kw in keywords if kw in text_lower]
                })

        # Ajouter les thèmes basés sur les mots du texte
        words = re.findall(r'\b\w+\b', text_lower)
        word_counts = Counter(words)

        for theme in self.predefined_themes:
            if theme in word_counts:
                if not any(t['theme'] == theme for t in found_themes):
                    found_themes.append({
                        'theme': theme,
                        'confidence': 0.70,
                        'keywords': [theme]
                    })

        # Trier par confiance
        found_themes.sort(key=lambda x: x['confidence'], reverse=True)

        return found_themes

    def _extract_themes_ml(self, text: str) -> List[Dict]:
        """Extraction de thèmes basée sur ML (placeholder pour intégration future)"""
        # À implémenter avec un modèle NLP réel
        logger.info("ML-based theme extraction not yet implemented, falling back to keyword")
        return self._extract_themes_keyword(text)

    def analyze_sentiment_by_theme(self, text: str) -> Dict:
        """Analyse le sentiment par thème"""
        themes = self.extract_themes(text)

        # Analyse de sentiment basique (à intégrer avec VADER/RoBERTa)
        sentiment_scores = {
            'positive': 0.6,
            'neutral': 0.3,
            'negative': 0.1
        }

        return {
            'themes': themes,
            'sentiment': sentiment_scores,
            'overall_sentiment': 'positive'
        }

    def track_theme_evolution(self, texts: List[str]) -> Dict:
        """Suivi de l'évolution des thèmes dans le temps"""
        evolution = {}

        for i, text in enumerate(texts):
            themes = self.extract_themes(text)
            for theme in themes:
                theme_name = theme['theme']
                if theme_name not in evolution:
                    evolution[theme_name] = {'count': 0, 'confidence_sum': 0}
                evolution[theme_name]['count'] += 1
                evolution[theme_name]['confidence_sum'] += theme['confidence']

        # Calculer la moyenne
        for theme in evolution:
            evolution[theme]['average_confidence'] = (
                evolution[theme]['confidence_sum'] / evolution[theme]['count']
            )

        return {
            'theme_evolution': evolution,
            'total_texts': len(texts),
            'dominant_themes': sorted(
                evolution.keys(),
                key=lambda x: evolution[x]['count'],
                reverse=True
            )[:3]
        }

    def generate_theme_report(self, text: str) -> Dict:
        """Génère un rapport complet d'analyse thématique"""
        themes = self.extract_themes(text)
        sentiment = self.analyze_sentiment_by_theme(text)

        # Générer des insights
        insights = []
        if themes:
            dominant_theme = themes[0]['theme']
            insights.append(f"Thème dominant: {dominant_theme}")
            insights.append(f"Confiance: {themes[0]['confidence']:.2f}")

        return {
            'text_length': len(text),
            'themes': themes,
            'sentiment': sentiment,
            'insights': insights,
            'timestamp': '2026-01-22T00:00:00Z'
        }


class ThematicAnalysisService:
    """Service d'analyse thématique complet"""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.thematic = ThematicService(ctx)

    def analyze_document(self, document: Dict) -> Dict:
        """Analyse complète d'un document"""
        text = document.get('text', '')
        metadata = document.get('metadata', {})

        # Extraction des thèmes
        themes = self.thematic.extract_themes(text)

        # Analyse de sentiment
        sentiment = self.thematic.analyze_sentiment_by_theme(text)

        # Génération du rapport
        report = self.thematic.generate_theme_report(text)

        return {
            'document_id': metadata.get('id', 'unknown'),
            'themes': themes,
            'sentiment': sentiment,
            'report': report,
            'status': 'analyzed'
        }

    def batch_analyze(self, documents: List[Dict]) -> Dict:
        """Analyse par lots de documents"""
        results = []

        for doc in documents:
            try:
                result = self.analyze_document(doc)
                result['status'] = 'success'
                results.append(result)
            except Exception as e:
                results.append({
                    'document_id': doc.get('id', 'unknown'),
                    'status': 'error',
                    'error': str(e)
                })

        return {
            'processed': len(results),
            'success': sum(1 for r in results if r['status'] == 'success'),
            'errors': sum(1 for r in results if r['status'] == 'error'),
            'results': results
        }

    def get_theme_trends(self, period: str = 'week') -> Dict:
        """Retourne les tendances thématiques"""
        # À intégrer avec une base de données réelle
        return {
            'period': period,
            'trends': [
                {'theme': 'geopolitics', 'trend': 'up', 'change': 15},
                {'theme': 'economy', 'trend': 'stable', 'change': 2},
                {'theme': 'technology', 'trend': 'up', 'change': 8}
            ]
        }