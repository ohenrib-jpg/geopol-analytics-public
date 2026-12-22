# Flask/invidious_source.py
"""
Invidious Source - YouTube comments sans authentification
Invidious = Alternative YouTube privacy-friendly (comme Nitter pour Twitter)
API publique JSON - Pas d'auth
"""

import requests
import logging
import random
from datetime import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


class InvidiousSource:
    """
    Source Invidious pour commentaires YouTube
    """

    # Instances Invidious publiques
    INSTANCES = [
        'https://invidious.snopyta.org',
        'https://yewtu.be',
        'https://invidious.kavin.rocks',
        'https://vid.puffyan.us',
        'https://invidious.sethforprivacy.com',
        'https://inv.riverside.rocks',
        'https://invidious.flokinet.to',
    ]

    # Chaînes YouTube géopolitiques (IDs)
    GEOPOLITICS_CHANNELS = {
        'caspianreport': {
            'id': 'UCwnKziETDbHJtx78nIkfYug',
            'name': 'CaspianReport',
            'category': 'analysis'
        },
        'reallifelore': {
            'id': 'UCP5tjEmvPItGyLhmjdwP7Ww',
            'name': 'RealLifeLore',
            'category': 'education'
        },
        'wendover': {
            'id': 'UC9RM-iSvTu1uPJb8X5yp3EQ',
            'name': 'Wendover Productions',
            'category': 'analysis'
        },
        'polymatter': {
            'id': 'UCgNg3vwj3xt7QOrcIDaHdFg',
            'name': 'PolyMatter',
            'category': 'analysis'
        },
        'visualpolitik': {
            'id': 'UCJQQVLyM6wtPleV4wFBK06g',
            'name': 'VisualPolitik EN',
            'category': 'politics'
        },
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Geopol-Analytics-Invidious/1.0'
        })
        self.blacklist = set()

    def fetch(self, query: Optional[str] = None, limit: int = 30,
              max_comments_per_video: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère commentaires YouTube via Invidious

        Args:
            query: Requête de recherche (optionnel)
            limit: Nombre maximum de commentaires
            max_comments_per_video: Commentaires max par vidéo

        Returns:
            Liste de posts (commentaires)
        """
        logger.info(f"🎥 Récupération commentaires YouTube via Invidious")

        all_comments = []

        # Si query fournie, rechercher vidéos
        if query:
            videos = self._search_videos(query, limit=10)
        else:
            # Sinon, récupérer vidéos récentes des chaînes géopolitiques
            videos = self._get_latest_from_channels(limit=10)

        logger.info(f"📹 {len(videos)} vidéos trouvées")

        # Récupérer commentaires de chaque vidéo
        for video in videos:
            if len(all_comments) >= limit:
                break

            try:
                video_id = video.get('videoId') or video.get('id')
                comments = self._get_video_comments(
                    video_id,
                    limit=max_comments_per_video
                )

                # Enrichir commentaires avec info vidéo
                for comment in comments:
                    comment['video_title'] = video.get('title', '')
                    comment['video_id'] = video_id
                    comment['channel'] = video.get('author', '')

                all_comments.extend(comments)

            except Exception as e:
                logger.debug(f"Erreur récupération commentaires vidéo: {e}")
                continue

        logger.info(f"[OK] Invidious: {len(all_comments)} commentaires récupérés")
        return all_comments[:limit]

    def _get_instance(self) -> str:
        """Retourne une instance Invidious disponible"""
        available = [inst for inst in self.INSTANCES if inst not in self.blacklist]

        if not available:
            self.blacklist.clear()
            available = self.INSTANCES

        return random.choice(available)

    def _search_videos(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Recherche vidéos par requête

        Args:
            query: Requête de recherche
            limit: Nombre max de vidéos

        Returns:
            Liste de vidéos
        """
        instance = self._get_instance()
        url = f"{instance}/api/v1/search"

        params = {
            'q': query,
            'type': 'video',
            'sort_by': 'relevance'
        }

        try:
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            videos = response.json()
            return videos[:limit]

        except Exception as e:
            logger.warning(f"[WARN] Échec recherche {instance}: {e}")
            self.blacklist.add(instance)
            return []

    def _get_latest_from_channels(self, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère vidéos récentes des chaînes géopolitiques

        Args:
            limit: Nombre total de vidéos

        Returns:
            Liste de vidéos
        """
        videos = []

        videos_per_channel = max(1, limit // len(self.GEOPOLITICS_CHANNELS))

        for channel_key, channel_info in self.GEOPOLITICS_CHANNELS.items():
            try:
                channel_videos = self._get_channel_videos(
                    channel_info['id'],
                    limit=videos_per_channel
                )
                videos.extend(channel_videos)

            except Exception as e:
                logger.debug(f"Erreur chaîne {channel_info['name']}: {e}")
                continue

        return videos[:limit]

    def _get_channel_videos(self, channel_id: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Récupère vidéos d'une chaîne

        Args:
            channel_id: ID de la chaîne
            limit: Nombre de vidéos

        Returns:
            Liste de vidéos
        """
        instance = self._get_instance()
        url = f"{instance}/api/v1/channels/{channel_id}/videos"

        try:
            response = self.session.get(url, timeout=15)
            response.raise_for_status()

            videos = response.json()
            return videos[:limit]

        except Exception as e:
            logger.debug(f"Erreur récupération chaîne {channel_id}: {e}")
            self.blacklist.add(instance)
            return []

    def _get_video_comments(self, video_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère commentaires d'une vidéo

        Args:
            video_id: ID de la vidéo
            limit: Nombre max de commentaires

        Returns:
            Liste de commentaires formatés
        """
        instance = self._get_instance()
        url = f"{instance}/api/v1/comments/{video_id}"

        params = {
            'sort_by': 'top'  # Top comments
        }

        try:
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            data = response.json()
            raw_comments = data.get('comments', [])

            comments = []
            for comment in raw_comments[:limit]:
                formatted = self._format_comment(comment, video_id)
                if formatted:
                    comments.append(formatted)

            return comments

        except Exception as e:
            logger.debug(f"Erreur récupération commentaires {video_id}: {e}")
            self.blacklist.add(instance)
            return []

    def _format_comment(self, comment: Dict, video_id: str) -> Optional[Dict[str, Any]]:
        """
        Formate un commentaire au format standard

        Args:
            comment: Commentaire brut Invidious
            video_id: ID de la vidéo

        Returns:
            Commentaire formaté
        """
        try:
            comment_id = comment.get('commentId', '')
            author = comment.get('author', 'Unknown')
            content = comment.get('content', '')

            # Nettoyer HTML si présent
            if '<' in content:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(content, 'html.parser')
                content = soup.get_text(strip=True)

            likes = comment.get('likeCount', 0)
            published = comment.get('published', 0)  # Timestamp

            # Convertir timestamp
            if isinstance(published, int):
                pub_date = datetime.fromtimestamp(published)
            else:
                pub_date = datetime.now()

            return {
                'id': f"yt_{video_id}_{comment_id}",
                'title': content[:100] + '...' if len(content) > 100 else content,
                'content': content,
                'link': f"https://youtube.com/watch?v={video_id}",
                'pub_date': pub_date,
                'source': 'YouTube (Invidious)',
                'source_type': 'youtube',
                'author': author,
                'engagement': {
                    'likes': likes,
                    'replies': len(comment.get('replies', {}).get('replyCount', 0))
                }
            }

        except Exception as e:
            logger.debug(f"Erreur formatage commentaire: {e}")
            return None

    def get_trending_videos(self, region: str = 'US', limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère vidéos tendance

        Args:
            region: Code région (US, FR, etc.)
            limit: Nombre de vidéos

        Returns:
            Liste de vidéos
        """
        instance = self._get_instance()
        url = f"{instance}/api/v1/trending"

        params = {
            'region': region,
            'type': 'news'  # Focus sur actualités
        }

        try:
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            videos = response.json()
            return videos[:limit]

        except Exception as e:
            logger.warning(f"Erreur trending {instance}: {e}")
            self.blacklist.add(instance)
            return []


# Export
__all__ = ['InvidiousSource']
