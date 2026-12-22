"""
Wrapper sentiment analysis pour Archiviste V5.
Reutilise le SentimentAnalyzer global (XLM-RoBERTa) au lieu de charger un modele separe.
"""

import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)


class RoBERTaArchivisteAnalyzer:
    """
    Wrapper leger autour du SentimentAnalyzer global.
    Adapte le format de sortie pour les besoins de l'Archiviste
    (articles historiques, contexte geopolitique).
    """

    def __init__(self, sentiment_analyzer=None):
        self.analyzer = sentiment_analyzer
        self._available = sentiment_analyzer is not None

    @property
    def is_available(self):
        return self._available

    def analyze_article(self, title: str, description: str = '') -> Dict[str, Any]:
        """Analyse sentiment d'un article d'archive."""
        if not self._available:
            return {'sentiment': 'neutral', 'score': 0.0, 'confidence': 0.0}

        try:
            text = f"{title}. {description}" if description else title
            result = self.analyzer.analyze_sentiment(text)
            return {
                'sentiment': result.get('sentiment_type', 'neutral'),
                'score': result.get('sentiment_score', 0.0),
                'confidence': result.get('confidence', 0.0),
                'label': result.get('label', ''),
            }
        except Exception as e:
            logger.debug(f"[ARCHIVISTE] Sentiment error: {e}")
            return {'sentiment': 'neutral', 'score': 0.0, 'confidence': 0.0}

    def analyze_batch(self, articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Analyse un batch d'articles et enrichit chacun avec le sentiment."""
        for article in articles:
            title = article.get('title', '')
            desc = article.get('description', '') or article.get('snippet', '')
            sentiment = self.analyze_article(title, desc)
            article['sentiment_data'] = sentiment
        return articles
