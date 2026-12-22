"""
Connecteur YouTube Data API v3
Récupère vidéos et commentaires via l'API officielle YouTube

Documentation: https://developers.google.com/youtube/v3
Quotas: 10 000 unités/jour gratuites
- search.list: 100 unités
- commentThreads.list: 1 unité
- videos.list: 1 unité
"""

import logging
import os
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)

# Clé Redis partagée pour le circuit breaker YouTube (toutes instances)
_YOUTUBE_CB_REDIS_KEY = 'youtube:quota_exhausted'


class YouTubeAPIConnector:
    """
    Connecteur pour YouTube Data API v3
    Utilise l'API officielle avec gestion des quotas
    """

    def __init__(self, api_key: str = None):
        """
        Initialise le connecteur YouTube API

        Args:
            api_key: Clé API YouTube (optionnelle, peut être lue depuis .env)
        """
        self.api_key = api_key or os.getenv('YOUTUBE_API_KEY')
        if not self.api_key:
            raise ValueError("Clé API YouTube non trouvée. Définissez YOUTUBE_API_KEY dans .env")

        # Initialiser le service YouTube
        self.youtube = build('youtube', 'v3', developerKey=self.api_key)

        # Compteur de quotas pour monitoring
        self.quota_usage = {
            'today': datetime.now().date(),
            'total_units': 0,
            'operations': {}
        }

        # Circuit breaker Redis partagé entre toutes les instances
        self._redis = None
        try:
            import redis as redis_lib
            redis_url = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
            self._redis = redis_lib.from_url(redis_url, decode_responses=True)
        except Exception:
            logger.warning("[YOUTUBE] Redis indisponible — circuit breaker local uniquement")

        # Fallback local si Redis indisponible
        self._quota_exhausted_local = False
        self._quota_exhausted_date = None

        logger.info(f"[OK] Connecteur YouTube API initialisé (clé: {self.api_key[:10]}...)")

    def _record_quota_usage(self, operation: str, units: int):
        """
        Enregistre l'utilisation des quotas

        Args:
            operation: Nom de l'opération (search, commentThreads, etc.)
            units: Nombre d'unités consommées
        """
        today = datetime.now().date()
        if self.quota_usage['today'] != today:
            # Nouveau jour, réinitialiser
            self.quota_usage = {
                'today': today,
                'total_units': 0,
                'operations': {}
            }

        self.quota_usage['total_units'] += units
        self.quota_usage['operations'][operation] = self.quota_usage['operations'].get(operation, 0) + units

        logger.debug(f"📊 Quota usage: {self.quota_usage['total_units']}/10000 unités")

    def get_quota_status(self) -> Dict[str, Any]:
        """
        Retourne l'état actuel des quotas

        Returns:
            Dict avec total utilisé, restant, par opération
        """
        remaining = max(0, 10000 - self.quota_usage['total_units'])
        return {
            'date': self.quota_usage['today'].isoformat(),
            'total_used': self.quota_usage['total_units'],
            'remaining': remaining,
            'percentage_used': (self.quota_usage['total_units'] / 10000) * 100,
            'operations': self.quota_usage['operations']
        }

    def _is_quota_exhausted(self) -> bool:
        """Vérifie le circuit breaker via Redis (partagé entre toutes les instances)."""
        if self._redis:
            try:
                return self._redis.exists(_YOUTUBE_CB_REDIS_KEY) > 0
            except Exception:
                pass
        # Fallback local
        today = datetime.now().date()
        if self._quota_exhausted_local and self._quota_exhausted_date != today:
            self._quota_exhausted_local = False
            self._quota_exhausted_date = None
        return self._quota_exhausted_local

    def _set_quota_exhausted(self):
        """Active le circuit breaker via Redis avec TTL jusqu'à minuit PT (UTC-7)."""
        self._quota_exhausted_local = True
        self._quota_exhausted_date = datetime.now().date()
        if self._redis:
            try:
                # Quota YouTube reset à minuit Pacific Time (UTC-7 standard, UTC-8 hiver)
                # Calculer le TTL exact jusqu'au prochain reset au lieu d'un fixe 18h
                now_utc = datetime.utcnow()
                # Prochain minuit PT = prochain 07:00 UTC (conservateur, couvre PDT)
                next_reset_hour = 7
                if now_utc.hour >= next_reset_hour:
                    # Demain 07:00 UTC
                    next_reset = now_utc.replace(hour=next_reset_hour, minute=0, second=0, microsecond=0) + timedelta(days=1)
                else:
                    # Aujourd'hui 07:00 UTC
                    next_reset = now_utc.replace(hour=next_reset_hour, minute=0, second=0, microsecond=0)
                ttl_seconds = max(int((next_reset - now_utc).total_seconds()), 600)  # min 10 min
                self._redis.setex(_YOUTUBE_CB_REDIS_KEY, ttl_seconds, '1')
                logger.info(f"[YOUTUBE] Circuit breaker Redis activé (TTL {ttl_seconds//3600}h{(ttl_seconds%3600)//60}m jusqu'à reset PT)")
            except Exception as e:
                logger.warning(f"[YOUTUBE] Redis set circuit breaker échoué: {e}")

    def search_videos(
        self,
        keywords: List[str],
        days: int = 1,
        region: str = 'FR',
        language: str = 'fr',
        max_results: int = 20,
        order: str = 'viewCount'
    ) -> List[Dict[str, Any]]:
        """
        Recherche des vidéos récentes par mots-clés

        Args:
            keywords: Liste de mots-clés à rechercher
            days: Nombre de jours en arrière
            region: Code région (FR, US, etc.)
            language: Code langue (fr, en, etc.)
            max_results: Nombre maximum de résultats par mot-clé
            order: Ordre de tri des résultats (viewCount, relevance, date, rating, title)

        Returns:
            Liste de vidéos avec métadonnées
        """
        videos = []
        published_after = (datetime.now() - timedelta(days=days)).isoformat() + "Z"

        # Circuit breaker Redis partagé (TTL = reste de la journée PT)
        if self._is_quota_exhausted():
            logger.warning("[YOUTUBE] Quota épuisé (circuit breaker Redis actif) — skip search")
            return videos

        for keyword in keywords:
            # Vérifier le circuit breaker à chaque itération
            if self._is_quota_exhausted():
                break

            # Vérifier le budget quotidien partagé via Redis (9000 unités max)
            if self._redis:
                try:
                    today_key = f"youtube:quota:used:{datetime.now().strftime('%Y-%m-%d')}"
                    used = int(self._redis.get(today_key) or 0)
                    if used >= 9000:
                        logger.warning(f"[YOUTUBE] Budget quotidien épuisé ({used}/10000) — stop")
                        self._set_quota_exhausted()
                        break
                except Exception:
                    pass

            try:
                logger.info(f"🔍 Recherche YouTube: '{keyword}' (derniers {days} jours)")

                request = self.youtube.search().list(
                    q=keyword,
                    type='video',
                    part='id,snippet',
                    publishedAfter=published_after,
                    relevanceLanguage=language,
                    regionCode=region,
                    maxResults=max_results,
                    order=order
                )

                response = request.execute()
                self._record_quota_usage('search', 100)  # search.list = 100 unités

                # Enregistrer dans Redis le compteur atomique partagé
                if self._redis:
                    try:
                        today_key = f"youtube:quota:used:{datetime.now().strftime('%Y-%m-%d')}"
                        self._redis.incrby(today_key, 100)
                        self._redis.expire(today_key, 86400)
                    except Exception:
                        pass

                for item in response.get('items', []):
                    video_data = {
                        'video_id': item['id']['videoId'],
                        'title': item['snippet']['title'],
                        'description': item['snippet']['description'],
                        'channel_id': item['snippet']['channelId'],
                        'channel_title': item['snippet']['channelTitle'],
                        'published_at': item['snippet']['publishedAt'],
                        'thumbnail_url': item['snippet']['thumbnails']['high']['url'],
                        'search_keyword': keyword
                    }
                    videos.append(video_data)

                logger.debug(f"✅ {len(response.get('items', []))} vidéos trouvées pour '{keyword}'")

            except HttpError as e:
                error_str = str(e)
                if e.resp.status == 429 or 'rateLimitExceeded' in error_str or 'quotaExceeded' in error_str:
                    logger.warning(f"[YOUTUBE] Quota/rate limit épuisé — circuit breaker Redis activé, {len(videos)} vidéos récupérées avant coupure")
                    self._set_quota_exhausted()
                    break
                logger.error(f"❌ Erreur YouTube API pour '{keyword}': {e}")
                continue
            except Exception as e:
                logger.error(f"❌ Erreur inattendue pour '{keyword}': {e}")
                continue

        return videos

    def get_video_comments(
        self,
        video_id: str,
        max_results: int = 100,
        order: str = 'relevance'
    ) -> List[Dict[str, Any]]:
        """
        Récupère les commentaires d'une vidéo

        Args:
            video_id: ID de la vidéo YouTube
            max_results: Nombre maximum de commentaires
            order: Ordre de tri (relevance, time)

        Returns:
            Liste de commentaires avec métadonnées
        """
        comments = []

        try:
            logger.info(f"💬 Récupération commentaires vidéo: {video_id}")

            request = self.youtube.commentThreads().list(
                part='snippet,replies',
                videoId=video_id,
                maxResults=max_results,
                order=order,
                textFormat='plainText'
            )

            response = request.execute()
            self._record_quota_usage('commentThreads', 1)  # commentThreads.list = 1 unité

            for item in response.get('items', []):
                top_comment = item['snippet']['topLevelComment']['snippet']

                comment_data = {
                    'comment_id': item['id'],
                    'video_id': video_id,
                    'content': top_comment['textDisplay'],
                    'author': top_comment['authorDisplayName'],
                    'author_channel_id': top_comment.get('authorChannelId', {}).get('value'),
                    'published_at': top_comment['publishedAt'],
                    'updated_at': top_comment.get('updatedAt'),
                    'like_count': top_comment['likeCount'],
                    'reply_count': item['snippet']['totalReplyCount'],
                    'is_edited': 'updatedAt' in top_comment,
                    'is_pinned': top_comment.get('isPublic', False)
                }

                # Ajouter les réplies si disponibles
                if 'replies' in item:
                    for reply in item['replies']['comments']:
                        reply_snippet = reply['snippet']
                        comment_data.setdefault('replies', []).append({
                            'reply_id': reply['id'],
                            'content': reply_snippet['textDisplay'],
                            'author': reply_snippet['authorDisplayName'],
                            'published_at': reply_snippet['publishedAt'],
                            'like_count': reply_snippet['likeCount']
                        })

                comments.append(comment_data)

            logger.debug(f"✅ {len(comments)} commentaires récupérés pour {video_id}")

        except HttpError as e:
            logger.error(f"❌ Erreur récupération commentaires {video_id}: {e}")
            if e.resp.status == 403 and 'commentsDisabled' in str(e):
                logger.warning(f"⚠️ Commentaires désactivés pour {video_id}")
            elif e.resp.status == 403 and 'quotaExceeded' in str(e):
                logger.error("⚠️ Quota YouTube dépassé!")
                raise
        except Exception as e:
            logger.error(f"❌ Erreur inattendue pour {video_id}: {e}")

        return comments

    def get_video_statistics(self, video_ids: List[str]) -> List[Dict[str, Any]]:
        """
        Récupère les statistiques des vidéos (vues, likes, etc.)

        Args:
            video_ids: Liste d'IDs de vidéos

        Returns:
            Liste de statistiques
        """
        if not video_ids:
            return []

        try:
            logger.info(f"📊 Récupération statistiques pour {len(video_ids)} vidéos")

            request = self.youtube.videos().list(
                part='statistics,contentDetails',
                id=','.join(video_ids[:50])  # Limite API: 50 IDs par requête
            )

            response = request.execute()
            self._record_quota_usage('videos', 1)  # videos.list = 1 unité

            stats_list = []
            for item in response.get('items', []):
                stats = {
                    'video_id': item['id'],
                    'view_count': int(item['statistics'].get('viewCount', 0)),
                    'like_count': int(item['statistics'].get('likeCount', 0)),
                    'dislike_count': int(item['statistics'].get('dislikeCount', 0)),
                    'comment_count': int(item['statistics'].get('commentCount', 0)),
                    'duration': item['contentDetails']['duration']
                }
                stats_list.append(stats)

            return stats_list

        except HttpError as e:
            logger.error(f"❌ Erreur récupération statistiques: {e}")
            return []
        except Exception as e:
            logger.error(f"❌ Erreur inattendue: {e}")
            return []

    def format_for_social_posts(
        self,
        videos: List[Dict[str, Any]],
        comments: List[Dict[str, Any]],
        source_name: str = 'YouTube API',
        max_replies: int = 8
    ) -> List[Dict[str, Any]]:
        """
        Formate les données YouTube en posts sociaux standardisés

        Args:
            videos: Liste de vidéos (de search_videos)
            comments: Liste de commentaires (de get_video_comments)
            source_name: Nom de la source pour identification
            max_replies: Nombre maximum de replies inline à inclure par commentaire

        Returns:
            Liste de posts au format standard (commentaires + replies)
        """
        posts = []

        # Créer un mapping vidéo_id -> vidéo
        video_map = {v['video_id']: v for v in videos}

        for comment in comments:
            video_id = comment['video_id']
            video = video_map.get(video_id)

            if not video:
                continue

            # Générer un ID unique pour le post
            post_id = f"yt_{video_id}_{comment['comment_id']}"

            # Formater la date
            try:
                pub_date = datetime.fromisoformat(comment['published_at'].replace('Z', '+00:00'))
            except:
                pub_date = datetime.now()

            post = {
                'id': post_id,
                'title': f"Commentaire sur: {video['title'][:100]}...",
                'content': comment['content'],
                'link': f"https://www.youtube.com/watch?v={video_id}&lc={comment['comment_id']}",
                'pub_date': pub_date,
                'source': source_name,
                'source_type': 'youtube',
                'author': comment['author'],
                'engagement': {
                    'likes': comment['like_count'],
                    'replies': comment['reply_count'],
                    'video_views': video.get('view_count', 0),
                    'video_likes': video.get('like_count', 0)
                },
                'metadata': {
                    'video_id': video_id,
                    'video_title': video['title'],
                    'video_channel': video['channel_title'],
                    'video_published': video['published_at'],
                    'comment_id': comment['comment_id'],
                    'search_keyword': video.get('search_keyword', '')
                }
            }
            posts.append(post)

            # Ajouter les replies comme posts distincts (jusqu'à max_replies)
            for reply in (comment.get('replies', []) or [])[:max_replies]:
                try:
                    reply_date = datetime.fromisoformat(reply['published_at'].replace('Z', '+00:00'))
                except Exception:
                    reply_date = pub_date
                reply_post = {
                    'id': f"yt_{video_id}_{reply['reply_id']}",
                    'title': f"↩ Réponse sur: {video['title'][:80]}...",
                    'content': reply['content'],
                    'link': f"https://www.youtube.com/watch?v={video_id}&lc={reply['reply_id']}",
                    'pub_date': reply_date,
                    'source': source_name,
                    'source_type': 'youtube',
                    'author': reply['author'],
                    'engagement': {
                        'likes': reply.get('like_count', 0),
                        'replies': 0,
                        'video_views': video.get('view_count', 0),
                        'video_likes': video.get('like_count', 0),
                        'is_reply': True,
                        'parent_comment_id': comment['comment_id']
                    },
                    'metadata': {
                        'video_id': video_id,
                        'video_title': video['title'],
                        'video_channel': video['channel_title'],
                        'video_published': video['published_at'],
                        'comment_id': reply['reply_id'],
                        'search_keyword': video.get('search_keyword', ''),
                        'is_reply': True,
                        'parent_comment_likes': comment.get('like_count', 0)
                    }
                }
                posts.append(reply_post)

        logger.info(f"📝 {len(posts)} posts formatés depuis YouTube")
        return posts

    def search_and_collect(
        self,
        keywords: List[str],
        days: int = 1,
        max_videos: int = 8,
        max_search_per_keyword: int = 10,
        max_comments_per_video: int = 25,
        max_replies_per_comment: int = 8,
    ) -> List[Dict[str, Any]]:
        """
        Pipeline: recherche par thèmes → tri par vues → top commentaires par likes → replies

        Args:
            keywords: Mots-clés de recherche
            days: Nombre de jours en arrière
            max_videos: Top vidéos retenues après tri view_count
            max_search_per_keyword: Résultats search par keyword
            max_comments_per_video: Commentaires par vidéo (re-triés par likes)
            max_replies_per_comment: Replies inline par commentaire

        Returns:
            Liste de posts sociaux formatés
        """
        logger.info(f"🚀 Collecte YouTube: {len(keywords)} thèmes, top {max_videos} vidéos")

        # 1. Rechercher vidéos pour chaque keyword (order=relevance pour pertinence thématique)
        all_videos = self.search_videos(
            keywords=keywords,
            days=days,
            max_results=max_search_per_keyword,
            order='relevance'
        )
        if not all_videos:
            logger.warning("[WARN] Aucune vidéo trouvée")
            return []

        # 2. Dédupliquer par video_id (un même résultat peut matcher plusieurs keywords)
        seen = set()
        unique_videos = []
        for v in all_videos:
            if v['video_id'] not in seen:
                seen.add(v['video_id'])
                unique_videos.append(v)

        logger.info(f"[INFO] {len(unique_videos)} vidéos uniques après dédoublonnage")

        # 3. Récupérer les statistiques réelles → tri par view_count DESC → top N
        video_ids = [v['video_id'] for v in unique_videos]
        stats_list = self.get_video_statistics(video_ids)
        stats_map = {s['video_id']: s for s in stats_list}

        for v in unique_videos:
            v['view_count'] = stats_map.get(v['video_id'], {}).get('view_count', 0)
            v['like_count'] = stats_map.get(v['video_id'], {}).get('like_count', 0)

        top_videos = sorted(unique_videos, key=lambda v: v['view_count'], reverse=True)[:max_videos]
        logger.info(
            f"[INFO] Top {len(top_videos)} vidéos retenues (plus vues aujourd'hui) — "
            f"top vues: {top_videos[0]['view_count'] if top_videos else 0:,}"
        )

        # 4. Récupérer commentaires pour chaque vidéo + re-trier par likes
        all_posts = []
        for i, video in enumerate(top_videos):
            vid = video['video_id']
            logger.debug(f"💬 Commentaires vidéo {i+1}/{len(top_videos)}: {vid} ({video['view_count']:,} vues)")

            raw_comments = self.get_video_comments(
                video_id=vid,
                max_results=50,     # Récupère 50, on re-trie et garde les meilleurs
                order='relevance'   # Corrélé aux likes (YouTube ne supporte pas order=likeCount)
            )

            # Re-trier côté serveur par like_count DESC, garder top max_comments_per_video
            raw_comments.sort(key=lambda c: c.get('like_count', 0), reverse=True)
            top_comments = raw_comments[:max_comments_per_video]

            # Formatter commentaires + leurs replies
            posts = self.format_for_social_posts(
                videos=[video],
                comments=top_comments,
                source_name='YouTube',
                max_replies=max_replies_per_comment
            )
            all_posts.extend(posts)

            import time
            if i < len(top_videos) - 1:
                time.sleep(0.5)

        logger.info(f"🎉 YouTube: {len(all_posts)} posts (commentaires + replies) générés")
        return all_posts