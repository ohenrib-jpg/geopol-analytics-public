"""
Connecteur Invidious pour YouTube
Récupère vidéos et commentaires via API Invidious (sans authentification)

Invidious = Interface alternative YouTube avec API publique
https://docs.invidious.io/api/
"""

import requests
import logging
import random
import time
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import hashlib

logger = logging.getLogger(__name__)


class InvidiousConnector:
    """
    Connecteur pour Invidious (interface alternative YouTube)
    Récupère vidéos et commentaires sans API key
    """

    # Instances publiques Invidious (mises à jour - Décembre 2025)
    # Note: La disponibilité des instances Invidious varie
    # Liste mise à jour des instances les plus stables
    INSTANCES = [
        'https://inv.nadeko.net',
        'https://invidious.snopyta.org',
        'https://yewtu.be',
        'https://invidious.kavin.rocks',
        'https://vid.puffyan.us',
        'https://invidious.lunar.icu',
        'https://inv.riverside.rocks',
        'https://invidious.namazso.eu'
    ]

    # Chaînes d'actualité à suivre (par défaut)
    DEFAULT_NEWS_CHANNELS = [
        'UCupvZG-5ko_eiXAupbDfxWw',  # CNN
        'UCeY0bbntWzzVIaj2z3QigXg',  # NBC News
        'UCXIJgqnII2ZOINSWNOGFThA',  # Fox News
        'UC16niRr50-MSBwiO3YDb3RA',  # BBC News
        'UCF9IOB2TExg3QIBupFtBDxg',  # BBC World News
        'UCi7GJNg51C3jgmYTUwqoUXA',  # Sky News
        'UCeY0bbntWzzVIaj2z3QigXg',  # NBC News
        'UCupvZG-5ko_eiXAupbDfxWw'   # CNN
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://github.com/geopol)',
            'Accept': 'application/json'
        })

        # Gestion instances
        self.instances = self.INSTANCES.copy()
        self.instance_stats = {inst: {'success': 0, 'errors': 0} for inst in self.instances}
        self.blacklisted = set()

    def _get_best_instance(self) -> str:
        """Retourne la meilleure instance disponible"""
        available = [i for i in self.instances if i not in self.blacklisted]

        if not available:
            # Réinitialiser si toutes blacklistées
            self.blacklisted.clear()
            available = self.instances.copy()
            logger.warning("[MIGRATION] Réinitialisation instances Invidious")

        # Choisir aléatoirement parmi les disponibles
        return random.choice(available)

    def _make_request(self, endpoint: str, params: Dict = None) -> Optional[Dict]:
        """
        Effectue une requête avec gestion multi-instances
        """
        max_retries = 3

        for attempt in range(max_retries):
            instance = self._get_best_instance()
            url = f"{instance}{endpoint}"

            try:
                logger.debug(f"📡 Requête: {url}")
                response = self.session.get(url, params=params, timeout=15)
                response.raise_for_status()

                data = response.json()

                # Succès
                self.instance_stats[instance]['success'] += 1
                logger.debug(f"[OK] Succès avec {instance}")
                return data

            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 500:
                    # Erreur serveur - blacklister temporairement
                    self.blacklisted.add(instance)
                    self.instance_stats[instance]['errors'] += 1
                    logger.warning(f"🚫 Instance {instance} blacklistée (500)")
                else:
                    logger.error(f"[ERROR] HTTP error {e.response.status_code}: {e}")

            except Exception as e:
                self.instance_stats[instance]['errors'] += 1
                logger.error(f"[ERROR] Erreur {instance}: {e}")

            # Attente avant retry
            if attempt < max_retries - 1:
                time.sleep(1 * (attempt + 1))

        logger.error(f"[ERROR] Échec après {max_retries} tentatives")
        return None

    def get_trending_videos(self, region: str = 'US', limit: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère les vidéos trending (populaires)
        """
        try:
            data = self._make_request('/api/v1/trending', {'region': region})

            if not data:
                return []

            videos = []
            for item in data[:limit]:
                video = {
                    'video_id': item.get('videoId'),
                    'title': item.get('title'),
                    'description': item.get('description', ''),
                    'author': item.get('author'),
                    'author_id': item.get('authorId'),
                    'published': datetime.fromtimestamp(item.get('published', 0)),
                    'view_count': item.get('viewCount', 0),
                    'like_count': item.get('likeCount', 0),
                    'length_seconds': item.get('lengthSeconds', 0),
                    'url': f"https://youtube.com/watch?v={item.get('videoId')}"
                }
                videos.append(video)

            logger.info(f"[OK] Trending: {len(videos)} vidéos récupérées")
            return videos

        except Exception as e:
            logger.error(f"[ERROR] Erreur trending: {e}")
            return []

    def search_videos(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Recherche de vidéos par mots-clés
        """
        try:
            params = {
                'q': query,
                'type': 'video',
                'sort_by': 'relevance'
            }

            data = self._make_request('/api/v1/search', params)

            if not data:
                return []

            videos = []
            for item in data[:limit]:
                if item.get('type') != 'video':
                    continue

                video = {
                    'video_id': item.get('videoId'),
                    'title': item.get('title'),
                    'description': item.get('description', ''),
                    'author': item.get('author'),
                    'author_id': item.get('authorId'),
                    'published': datetime.fromtimestamp(item.get('published', 0)),
                    'view_count': item.get('viewCount', 0),
                    'length_seconds': item.get('lengthSeconds', 0),
                    'url': f"https://youtube.com/watch?v={item.get('videoId')}"
                }
                videos.append(video)

            logger.info(f"[OK] Search '{query}': {len(videos)} vidéos")
            return videos

        except Exception as e:
            logger.error(f"[ERROR] Erreur search: {e}")
            return []

    def get_video_comments(self, video_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Récupère les commentaires d'une vidéo
        """
        try:
            params = {}
            endpoint = f'/api/v1/comments/{video_id}'

            data = self._make_request(endpoint, params)

            if not data:
                return []

            comments_data = data.get('comments', [])
            comments = []

            for item in comments_data[:limit]:
                # Générer un ID unique pour le commentaire
                comment_id = f"yt_comment_{video_id}_{item.get('commentId', hashlib.md5(item.get('content', '').encode()).hexdigest()[:8])}"

                comment = {
                    'id': comment_id,
                    'video_id': video_id,
                    'content': item.get('content', ''),
                    'author': item.get('author'),
                    'author_id': item.get('authorId'),
                    'published': datetime.fromtimestamp(item.get('published', 0)),
                    'like_count': item.get('likeCount', 0),
                    'reply_count': item.get('replyCount', 0),
                    'is_edited': item.get('isEdited', False),
                    'is_pinned': item.get('isPinned', False),
                    'is_author': item.get('authorIsChannelOwner', False)
                }
                comments.append(comment)

            logger.info(f"[OK] Comments pour {video_id}: {len(comments)} récupérés")
            return comments

        except Exception as e:
            logger.error(f"[ERROR] Erreur comments {video_id}: {e}")
            return []

    def get_channel_videos(self, channel_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère les vidéos récentes d'une chaîne
        """
        try:
            endpoint = f'/api/v1/channels/{channel_id}/videos'
            params = {'sort_by': 'newest'}

            data = self._make_request(endpoint, params)

            if not data:
                return []

            videos = []
            for item in data[:limit]:
                video = {
                    'video_id': item.get('videoId'),
                    'title': item.get('title'),
                    'description': item.get('description', ''),
                    'author': item.get('author'),
                    'author_id': channel_id,
                    'published': datetime.fromtimestamp(item.get('published', 0)),
                    'view_count': item.get('viewCount', 0),
                    'like_count': item.get('likeCount', 0),
                    'length_seconds': item.get('lengthSeconds', 0),
                    'url': f"https://youtube.com/watch?v={item.get('videoId')}"
                }
                videos.append(video)

            logger.info(f"[OK] Channel {channel_id}: {len(videos)} vidéos")
            return videos

        except Exception as e:
            logger.error(f"[ERROR] Erreur channel {channel_id}: {e}")
            return []

    def get_news_comments(self, days: int = 1, comments_per_video: int = 50) -> List[Dict[str, Any]]:
        """
        Récupère les commentaires des vidéos d'actualité récentes

        Stratégie:
        1. Rechercher vidéos d'actualité récentes
        2. Récupérer commentaires de chaque vidéo
        3. Retourner tous les commentaires avec métadonnées
        """
        try:
            all_comments = []
            cutoff_date = datetime.now() - timedelta(days=days)

            # Rechercher vidéos d'actualité
            queries = [
                'world news',
                'breaking news',
                'geopolitics',
                'international news',
                'current events'
            ]

            videos_seen = set()

            for query in queries[:2]:  # Limiter à 2 queries pour performance
                videos = self.search_videos(query, limit=5)

                for video in videos:
                    video_id = video['video_id']

                    # Éviter doublons
                    if video_id in videos_seen:
                        continue
                    videos_seen.add(video_id)

                    # Vérifier date
                    if video['published'] < cutoff_date:
                        continue

                    # Récupérer commentaires
                    comments = self.get_video_comments(video_id, limit=comments_per_video)

                    # Enrichir avec métadonnées vidéo
                    for comment in comments:
                        comment['video_title'] = video['title']
                        comment['video_author'] = video['author']
                        comment['video_published'] = video['published']
                        comment['video_url'] = video['url']

                    all_comments.extend(comments)

                    # Rate limiting
                    time.sleep(0.5)

                    # Limiter le total
                    if len(all_comments) >= 200:
                        break

                if len(all_comments) >= 200:
                    break

            logger.info(f"[OK] News comments: {len(all_comments)} récupérés de {len(videos_seen)} vidéos")
            return all_comments

        except Exception as e:
            logger.error(f"[ERROR] Erreur news comments: {e}")
            return []

    def get_instance_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques des instances"""
        return {
            'instances': len(self.instances),
            'blacklisted': len(self.blacklisted),
            'stats': self.instance_stats
        }


def get_invidious_connector() -> InvidiousConnector:
    """Factory pour obtenir le connecteur"""
    return InvidiousConnector()


__all__ = ['InvidiousConnector', 'get_invidious_connector']
