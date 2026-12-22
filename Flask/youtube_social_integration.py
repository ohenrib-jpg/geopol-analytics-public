"""
Intégration YouTube/Invidious avec le système de réseaux sociaux
Étend social_aggregator pour supporter les commentaires YouTube
"""

import logging
from datetime import datetime
from typing import List, Dict, Any
from .invidious_connector import get_invidious_connector
from .database import DatabaseManager

logger = logging.getLogger(__name__)


class YouTubeSocialIntegration:
    """
    Intégration YouTube dans le système social
    Récupère et formate les commentaires pour la base de données
    """

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.invidious = get_invidious_connector()

    def fetch_youtube_comments(self, days: int = 1, comments_per_video: int = 50) -> List[Dict[str, Any]]:
        """
        Récupère les commentaires YouTube et les formate pour social_posts

        Returns:
            Liste de posts formatés pour la base de données
        """
        try:
            logger.info(f"📺 Fetch YouTube comments (derniers {days} jours)...")

            # Récupérer commentaires via Invidious
            raw_comments = self.invidious.get_news_comments(
                days=days,
                comments_per_video=comments_per_video
            )

            if not raw_comments:
                logger.warning("[WARN] Aucun commentaire YouTube récupéré")
                return []

            # Formater pour la base de données
            formatted_posts = []

            for comment in raw_comments:
                post = {
                    'id': comment['id'],
                    'title': f"Comment on: {comment.get('video_title', 'Unknown')}",
                    'content': comment['content'],
                    'link': comment.get('video_url', ''),
                    'pub_date': comment['published'],
                    'source': 'YouTube via Invidious',
                    'source_type': 'youtube',
                    'author': comment['author'],

                    # Engagement metrics
                    'engagement': {
                        'likes': comment['like_count'],
                        'replies': comment['reply_count'],
                        'is_pinned': comment['is_pinned'],
                        'is_edited': comment['is_edited']
                    },

                    # Métadonnées vidéo
                    'video_id': comment['video_id'],
                    'video_title': comment.get('video_title'),
                    'video_author': comment.get('video_author'),
                    'video_published': comment.get('video_published')
                }

                formatted_posts.append(post)

            logger.info(f"[OK] {len(formatted_posts)} commentaires YouTube formatés")
            return formatted_posts

        except Exception as e:
            logger.error(f"[ERROR] Erreur fetch YouTube comments: {e}")
            import traceback
            traceback.print_exc()
            return []

    def save_youtube_posts(self, posts: List[Dict[str, Any]]) -> int:
        """
        Sauvegarde les posts YouTube dans la base de données

        Returns:
            Nombre de posts sauvegardés
        """
        import json

        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            saved_count = 0

            for post in posts:
                try:
                    # Convertir engagement en JSON
                    engagement_json = json.dumps(post.get('engagement', {}), ensure_ascii=False)

                    cursor.execute("""
                        INSERT OR REPLACE INTO social_posts
                        (id, title, content, link, pub_date, source, source_type,
                         author, sentiment_score, sentiment_type, sentiment_confidence, engagement)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        post['id'],
                        post['title'],
                        post['content'],
                        post['link'],
                        post['pub_date'],
                        post['source'],
                        post['source_type'],
                        post['author'],
                        post.get('sentiment_score', 0.0),
                        post.get('sentiment_type', 'neutral'),
                        post.get('sentiment_confidence', 0.0),
                        engagement_json
                    ))

                    saved_count += 1

                except Exception as e:
                    logger.debug(f"Erreur sauvegarde post {post.get('id')}: {e}")
                    continue

            conn.commit()
            logger.info(f"💾 {saved_count} commentaires YouTube sauvegardés")
            return saved_count

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde YouTube: {e}")
            conn.rollback()
            return 0

        finally:
            conn.close()

    def fetch_and_save_youtube(self, days: int = 1, analyze_sentiment: bool = True) -> Dict[str, Any]:
        """
        Pipeline complet: fetch + analyse sentiment + sauvegarde

        Returns:
            Statistiques de l'opération
        """
        try:
            logger.info("=" * 70)
            logger.info("[MOVIE] FETCH YOUTUBE COMMENTS - DÉBUT")
            logger.info("=" * 70)

            # 1. Fetch
            posts = self.fetch_youtube_comments(days=days)

            if not posts:
                return {
                    'success': False,
                    'error': 'Aucun commentaire récupéré',
                    'fetched': 0,
                    'saved': 0
                }

            # 2. Analyse sentiment (optionnel)
            if analyze_sentiment:
                logger.info("[DATA] Analyse de sentiment...")
                try:
                    from .sentiment_analyzer import SentimentAnalyzer
                    analyzer = SentimentAnalyzer()

                    for post in posts:
                        sentiment = analyzer.analyze_text(post['content'])
                        post['sentiment_score'] = sentiment.get('score', 0.0)
                        post['sentiment_type'] = sentiment.get('type', 'neutral')
                        post['sentiment_confidence'] = sentiment.get('confidence', 0.0)

                    logger.info("[OK] Sentiment analysé")

                except Exception as e:
                    logger.warning(f"[WARN] Analyse sentiment échouée: {e}")

            # 3. Sauvegarde
            saved = self.save_youtube_posts(posts)

            # 4. Mise à jour stats source
            try:
                from .social_source_manager import get_social_source_manager
                source_manager = get_social_source_manager(self.db_manager)
                source_manager.update_source_stats('youtube_news', saved, error=False)
            except Exception as e:
                logger.warning(f"[WARN] MAJ stats source échouée: {e}")

            logger.info("=" * 70)
            logger.info(f"[OK] SUCCÈS: {saved}/{len(posts)} commentaires sauvegardés")
            logger.info("=" * 70)

            return {
                'success': True,
                'fetched': len(posts),
                'saved': saved,
                'timestamp': datetime.now().isoformat(),
                'source': 'YouTube via Invidious'
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur pipeline YouTube: {e}")
            import traceback
            traceback.print_exc()

            return {
                'success': False,
                'error': str(e),
                'fetched': 0,
                'saved': 0
            }

    def get_youtube_statistics(self, days: int = 7) -> Dict[str, Any]:
        """
        Récupère les statistiques des commentaires YouTube

        Returns:
            Statistiques détaillées
        """
        from datetime import timedelta

        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cutoff_date = datetime.now() - timedelta(days=days)

            # Stats générales
            cursor.execute("""
                SELECT
                    COUNT(*) as total,
                    AVG(sentiment_score) as avg_sentiment,
                    COUNT(CASE WHEN sentiment_type = 'positive' THEN 1 END) as positive,
                    COUNT(CASE WHEN sentiment_type = 'negative' THEN 1 END) as negative,
                    COUNT(CASE WHEN sentiment_type = 'neutral' THEN 1 END) as neutral
                FROM social_posts
                WHERE source_type = 'youtube'
                AND pub_date >= ?
            """, (cutoff_date,))

            row = cursor.fetchone()

            stats = {
                'total_comments': row[0] if row else 0,
                'avg_sentiment': float(row[1]) if row and row[1] else 0.0,
                'positive_count': row[2] if row else 0,
                'negative_count': row[3] if row else 0,
                'neutral_count': row[4] if row else 0,
                'period_days': days,
                'timestamp': datetime.now().isoformat()
            }

            # Top auteurs
            cursor.execute("""
                SELECT author, COUNT(*) as count
                FROM social_posts
                WHERE source_type = 'youtube'
                AND pub_date >= ?
                GROUP BY author
                ORDER BY count DESC
                LIMIT 10
            """, (cutoff_date,))

            stats['top_authors'] = [
                {'author': row[0], 'count': row[1]}
                for row in cursor.fetchall()
            ]

            conn.close()
            return stats

        except Exception as e:
            logger.error(f"[ERROR] Erreur stats YouTube: {e}")
            conn.close()
            return {}


def get_youtube_integration(db_manager: DatabaseManager) -> YouTubeSocialIntegration:
    """Factory pour obtenir l'intégration"""
    return YouTubeSocialIntegration(db_manager)


__all__ = ['YouTubeSocialIntegration', 'get_youtube_integration']
