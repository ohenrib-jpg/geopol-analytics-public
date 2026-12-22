# Flask/topic_timeline.py
"""
Topic Timeline Analyzer - Évolution temporelle des topics
Inspiré de OSoMe trend tracking
"""

import logging
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from collections import defaultdict
import re

logger = logging.getLogger(__name__)


class TopicTimelineAnalyzer:
    """
    Analyse l'évolution temporelle des topics/événements
    """

    def __init__(self):
        self.timelines = {}
        self.keywords_catalog = self._load_keywords_catalog()

    def _load_keywords_catalog(self) -> Dict[str, List[str]]:
        """
        Catalogue de mots-clés par topic géopolitique

        Returns:
            {topic: [keywords]}
        """
        return {
            'ukraine': ['ukraine', 'kiev', 'kyiv', 'zelensky', 'donbass', 'crimea'],
            'china': ['china', 'chinese', 'beijing', 'xi jinping', 'taiwan', 'hong kong'],
            'russia': ['russia', 'russian', 'moscow', 'putin', 'kremlin'],
            'middle_east': ['israel', 'palestine', 'iran', 'saudi', 'gaza', 'lebanon', 'syria'],
            'nato': ['nato', 'alliance', 'article 5', 'collective defense'],
            'trade': ['trade war', 'sanctions', 'tariffs', 'export', 'import', 'wto'],
            'climate': ['climate', 'cop', 'emissions', 'carbon', 'green', 'renewable'],
            'energy': ['energy', 'oil', 'gas', 'opec', 'pipeline', 'lng'],
            'technology': ['technology', 'ai', 'artificial intelligence', 'semiconductor', 'chip'],
            'migration': ['migration', 'refugee', 'asylum', 'border', 'immigrant'],
        }

    def analyze_topic_evolution(self, posts: List[Dict[str, Any]],
                                topic_keywords: Optional[List[str]] = None,
                                topic_name: str = 'custom',
                                bucket_hours: int = 6) -> Dict[str, Any]:
        """
        Analyse l'évolution d'un topic dans le temps

        Args:
            posts: Liste de posts
            topic_keywords: Mots-clés du topic (optionnel)
            topic_name: Nom du topic
            bucket_hours: Taille des buckets temporels (heures)

        Returns:
            Timeline avec stats
        """
        logger.info(f"[CHART] Analyse évolution topic '{topic_name}' ({len(posts)} posts)")

        # Filtrer posts pertinents
        if topic_keywords:
            relevant_posts = self._filter_by_keywords(posts, topic_keywords)
        else:
            relevant_posts = posts

        logger.info(f"  Posts pertinents: {len(relevant_posts)}")

        # Créer buckets temporels
        timeline = self._create_time_buckets(relevant_posts, bucket_hours)

        # Calculer métriques par bucket
        for bucket_time, bucket_posts in timeline.items():
            timeline[bucket_time] = self._compute_bucket_metrics(bucket_posts)

        # Détecter pics et tendances
        peaks = self._detect_peaks(timeline)
        trend = self._calculate_trend(timeline)

        result = {
            'topic': topic_name,
            'keywords': topic_keywords,
            'timeline': timeline,
            'peaks': peaks,
            'trend': trend,
            'total_posts': len(relevant_posts),
            'time_span': self._get_time_span(relevant_posts),
            'metadata': {
                'bucket_hours': bucket_hours,
                'analyzed_at': datetime.now().isoformat()
            }
        }

        self.timelines[topic_name] = result
        return result

    def analyze_all_topics(self, posts: List[Dict[str, Any]],
                          bucket_hours: int = 6) -> Dict[str, Any]:
        """
        Analyse tous les topics du catalogue

        Args:
            posts: Liste de posts
            bucket_hours: Taille buckets

        Returns:
            {topic_name: timeline_data}
        """
        logger.info(f"[DATA] Analyse de {len(self.keywords_catalog)} topics")

        results = {}

        for topic_name, keywords in self.keywords_catalog.items():
            try:
                timeline = self.analyze_topic_evolution(
                    posts,
                    topic_keywords=keywords,
                    topic_name=topic_name,
                    bucket_hours=bucket_hours
                )
                results[topic_name] = timeline
            except Exception as e:
                logger.warning(f"[WARN] Erreur topic {topic_name}: {e}")
                continue

        # Trier par volume total
        sorted_topics = sorted(
            results.items(),
            key=lambda x: x[1]['total_posts'],
            reverse=True
        )

        return dict(sorted_topics)

    def _filter_by_keywords(self, posts: List[Dict], keywords: List[str]) -> List[Dict]:
        """Filtre posts contenant les mots-clés"""
        filtered = []

        for post in posts:
            text = f"{post.get('title', '')} {post.get('content', '')}".lower()

            if any(kw.lower() in text for kw in keywords):
                filtered.append(post)

        return filtered

    def _create_time_buckets(self, posts: List[Dict], bucket_hours: int) -> Dict[datetime, List[Dict]]:
        """
        Crée des buckets temporels

        Args:
            posts: Liste de posts
            bucket_hours: Taille des buckets

        Returns:
            {bucket_time: [posts]}
        """
        if not posts:
            return {}

        # Trouver plage temporelle
        dates = [p.get('pub_date', datetime.now()) for p in posts]
        min_date = min(dates)
        max_date = max(dates)

        # Créer buckets
        buckets = defaultdict(list)
        current_time = self._floor_to_bucket(min_date, bucket_hours)

        while current_time <= max_date:
            buckets[current_time] = []
            current_time += timedelta(hours=bucket_hours)

        # Assigner posts aux buckets
        for post in posts:
            pub_date = post.get('pub_date', datetime.now())
            bucket_time = self._floor_to_bucket(pub_date, bucket_hours)

            if bucket_time in buckets:
                buckets[bucket_time].append(post)

        return dict(buckets)

    def _floor_to_bucket(self, dt: datetime, bucket_hours: int) -> datetime:
        """Arrondit datetime au bucket inférieur"""
        hours_since_epoch = int(dt.timestamp() / 3600)
        bucket_hours_since_epoch = (hours_since_epoch // bucket_hours) * bucket_hours
        return datetime.fromtimestamp(bucket_hours_since_epoch * 3600)

    def _compute_bucket_metrics(self, bucket_posts: List[Dict]) -> Dict[str, Any]:
        """Calcule métriques pour un bucket temporel"""
        if not bucket_posts:
            return {
                'count': 0,
                'avg_sentiment': 0.0,
                'total_engagement': 0,
                'sources': []
            }

        # Sentiments
        sentiments = [p.get('sentiment_score', 0.0) for p in bucket_posts
                     if 'sentiment_score' in p]

        avg_sentiment = sum(sentiments) / len(sentiments) if sentiments else 0.0

        # Engagement total
        total_engagement = sum(
            self._extract_engagement_score(p.get('engagement', {}))
            for p in bucket_posts
        )

        # Sources uniques
        sources = list(set(p.get('source', 'Unknown') for p in bucket_posts))

        return {
            'count': len(bucket_posts),
            'avg_sentiment': round(avg_sentiment, 3),
            'std_sentiment': round(self._std(sentiments), 3) if len(sentiments) > 1 else 0.0,
            'total_engagement': total_engagement,
            'avg_engagement': round(total_engagement / len(bucket_posts), 1),
            'sources': sources,
            'source_diversity': len(sources)
        }

    def _extract_engagement_score(self, engagement: Dict) -> int:
        """Extrait score d'engagement"""
        score = 0
        score += engagement.get('likes', 0)
        score += engagement.get('retweets', 0) * 2
        score += engagement.get('comments', 0)
        score += engagement.get('upvotes', 0)
        score += engagement.get('score', 0)
        return score

    def _std(self, values: List[float]) -> float:
        """Calcule écart-type"""
        if len(values) < 2:
            return 0.0

        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / (len(values) - 1)
        return variance ** 0.5

    def _detect_peaks(self, timeline: Dict[datetime, Dict]) -> List[Dict[str, Any]]:
        """
        Détecte les pics d'activité

        Returns:
            Liste de pics
        """
        if len(timeline) < 3:
            return []

        # Convertir en liste triée
        sorted_timeline = sorted(timeline.items(), key=lambda x: x[0])

        # Calculer moyenne et seuil
        counts = [data['count'] for time, data in sorted_timeline]
        avg_count = sum(counts) / len(counts)
        threshold = avg_count * 2  # Pic = 2x la moyenne

        peaks = []

        for i in range(1, len(sorted_timeline) - 1):
            prev_time, prev_data = sorted_timeline[i - 1]
            curr_time, curr_data = sorted_timeline[i]
            next_time, next_data = sorted_timeline[i + 1]

            curr_count = curr_data['count']

            # Pic si > voisins ET > threshold
            if (curr_count > prev_data['count'] and
                curr_count > next_data['count'] and
                curr_count > threshold):

                peaks.append({
                    'time': curr_time.isoformat(),
                    'count': curr_count,
                    'sentiment': curr_data['avg_sentiment'],
                    'engagement': curr_data['total_engagement'],
                    'intensity': round(curr_count / avg_count, 2)
                })

        return peaks

    def _calculate_trend(self, timeline: Dict[datetime, Dict]) -> Dict[str, Any]:
        """
        Calcule la tendance (croissant/décroissant)

        Returns:
            Trend analysis
        """
        if len(timeline) < 2:
            return {'direction': 'stable', 'slope': 0.0}

        # Conversion temporelle
        sorted_timeline = sorted(timeline.items(), key=lambda x: x[0])

        # Régression linéaire simple
        n = len(sorted_timeline)
        x_values = list(range(n))
        y_values = [data['count'] for time, data in sorted_timeline]

        # Calcul slope
        x_mean = sum(x_values) / n
        y_mean = sum(y_values) / n

        numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, y_values))
        denominator = sum((x - x_mean) ** 2 for x in x_values)

        slope = numerator / denominator if denominator != 0 else 0

        # Déterminer direction
        if slope > 0.5:
            direction = 'growing'
        elif slope < -0.5:
            direction = 'declining'
        else:
            direction = 'stable'

        return {
            'direction': direction,
            'slope': round(slope, 3),
            'start_count': y_values[0],
            'end_count': y_values[-1],
            'change_pct': round(((y_values[-1] - y_values[0]) / y_values[0] * 100) if y_values[0] > 0 else 0, 1)
        }

    def _get_time_span(self, posts: List[Dict]) -> Dict[str, Any]:
        """Calcule l'étendue temporelle"""
        if not posts:
            return {}

        dates = [p.get('pub_date', datetime.now()) for p in posts]
        min_date = min(dates)
        max_date = max(dates)

        return {
            'start': min_date.isoformat(),
            'end': max_date.isoformat(),
            'duration_hours': int((max_date - min_date).total_seconds() / 3600)
        }

    def export_plotly_timeline(self, topic_name: str) -> str:
        """
        Export timeline en HTML Plotly interactif

        Args:
            topic_name: Nom du topic

        Returns:
            HTML avec graphique
        """
        if topic_name not in self.timelines:
            raise ValueError(f"Topic '{topic_name}' non analysé")

        timeline_data = self.timelines[topic_name]['timeline']

        # Préparer données
        times = sorted(timeline_data.keys())
        counts = [timeline_data[t]['count'] for t in times]
        sentiments = [timeline_data[t]['avg_sentiment'] for t in times]

        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Topic Timeline: {topic_name}</title>
    <script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
</head>
<body>
    <div id="timeline" style="width:100%;height:600px;"></div>

    <script>
        const times = {json.dumps([t.isoformat() for t in times])};
        const counts = {json.dumps(counts)};
        const sentiments = {json.dumps(sentiments)};

        const trace1 = {{
            x: times,
            y: counts,
            type: 'scatter',
            mode: 'lines+markers',
            name: 'Volume',
            line: {{color: '#1f77b4', width: 2}},
            yaxis: 'y1'
        }};

        const trace2 = {{
            x: times,
            y: sentiments,
            type: 'scatter',
            mode: 'lines',
            name: 'Sentiment',
            line: {{color: '#ff7f0e', width: 2, dash: 'dot'}},
            yaxis: 'y2'
        }};

        const layout = {{
            title: 'Topic Evolution: {topic_name.upper()}',
            xaxis: {{title: 'Time'}},
            yaxis: {{title: 'Post Volume', side: 'left'}},
            yaxis2: {{title: 'Avg Sentiment', side: 'right', overlaying: 'y'}},
            hovermode: 'x unified'
        }};

        Plotly.newPlot('timeline', [trace1, trace2], layout);
    </script>
</body>
</html>
"""
        return html


# Export
__all__ = ['TopicTimelineAnalyzer']
