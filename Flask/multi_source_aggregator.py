# Flask/multi_source_aggregator.py
"""
Multi-Source Aggregator - Orchestration de toutes les sources sans auth
100% Portable - Pas d'authentification requise
"""

import logging
import sys
import io
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from collections import defaultdict

# Fix Windows console encoding for Unicode characters
# Note: We set error handlers instead of rewrapping to avoid I/O conflicts
if sys.platform == 'win32':
    try:
        sys.stdout.errors = 'replace'
        sys.stderr.errors = 'replace'
    except Exception:
        pass

logger = logging.getLogger(__name__)


class MultiSourceAggregator:
    """
    Agrégateur orchestrant toutes les sources sans authentification
    """

    def __init__(self, db_manager=None):
        """
        Initialise toutes les sources

        Args:
            db_manager: DatabaseManager pour charger les flux RSS depuis la DB (optionnel)
        """
        self.db_manager = db_manager
        self.sources = {}
        self.source_weights = {}
        self.source_stats = defaultdict(lambda: {'success': 0, 'errors': 0, 'posts': 0})

        self._init_sources()

    def _init_sources(self):
        """Initialise toutes les sources disponibles"""

        # 1. Nitter Advanced
        try:
            from nitter_advanced import NitterAdvancedSource
            self.sources['nitter'] = NitterAdvancedSource()
            self.source_weights['nitter'] = 0.20  # 20%
            logger.info("[OK] Nitter Advanced chargé")
        except Exception as e:
            logger.warning(f"[WARN] Nitter non disponible: {e}")

        # 2. RSS Aggregator
        try:
            from rss_aggregator import RSSAggregator, GoogleNewsRSS
            # Passer le db_manager au RSSAggregator s'il est disponible
            self.sources['rss'] = RSSAggregator(db_manager=self.db_manager)
            self.sources['google_news'] = GoogleNewsRSS()
            self.source_weights['rss'] = 0.30  # 30%
            self.source_weights['google_news'] = 0.15  # 15%
            logger.info("[OK] RSS Aggregator chargé")
        except Exception as e:
            logger.warning(f"[WARN] RSS non disponible: {e}")

        # 3. Hacker News
        try:
            from hackernews_source import HackerNewsSource
            self.sources['hackernews'] = HackerNewsSource()
            self.source_weights['hackernews'] = 0.20  # 20%
            logger.info("[OK] Hacker News chargé")
        except Exception as e:
            logger.warning(f"[WARN] Hacker News non disponible: {e}")

        # 4. Invidious (YouTube)
        try:
            from invidious_source import InvidiousSource
            self.sources['invidious'] = InvidiousSource()
            self.source_weights['invidious'] = 0.15  # 15%
            logger.info("[OK] Invidious chargé")
        except Exception as e:
            logger.warning(f"[WARN] Invidious non disponible: {e}")

        logger.info(f"[DATA] {len(self.sources)} sources initialisées")

    def fetch_all(self, query: Optional[str] = None, limit: int = 200,
                  min_freshness_hours: int = 168) -> List[Dict[str, Any]]:
        """
        Récupère posts depuis toutes les sources

        Args:
            query: Requête de recherche (optionnel)
            limit: Nombre total de posts
            min_freshness_hours: Age maximum des posts (défaut: 7 jours)

        Returns:
            Liste de posts agrégés
        """
        logger.info(f"[WEB] Agrégation multi-sources (limit={limit}, query={query})")

        all_posts = []
        cutoff_date = datetime.now() - timedelta(hours=min_freshness_hours)

        # Fetch depuis chaque source avec pondération
        for source_name, source in self.sources.items():
            weight = self.source_weights.get(source_name, 0.1)
            source_limit = int(limit * weight)

            if source_limit == 0:
                continue

            try:
                logger.info(f"📡 Fetching {source_name} (limit={source_limit})...")

                posts = self._fetch_from_source(source_name, source, query, source_limit)

                # Filtrer par fraîcheur
                fresh_posts = [
                    p for p in posts
                    if p.get('pub_date', datetime.now()) >= cutoff_date
                ]

                all_posts.extend(fresh_posts)

                # Stats
                self.source_stats[source_name]['success'] += 1
                self.source_stats[source_name]['posts'] += len(fresh_posts)

                logger.info(f"[OK] {source_name}: {len(fresh_posts)} posts récents")

            except Exception as e:
                logger.warning(f"[WARN] {source_name} échec: {e}")
                self.source_stats[source_name]['errors'] += 1
                continue

        # Dédupliquer par contenu similaire
        unique_posts = self._deduplicate_posts(all_posts)

        # Trier par date décroissante
        unique_posts.sort(key=lambda x: x.get('pub_date', datetime.now()), reverse=True)

        logger.info(f"[DATA] Total: {len(unique_posts)} posts uniques (avant: {len(all_posts)})")

        return unique_posts[:limit]

    def _fetch_from_source(self, source_name: str, source, query: Optional[str], limit: int) -> List[Dict]:
        """
        Fetch depuis une source spécifique

        Args:
            source_name: Nom de la source
            source: Instance de la source
            query: Requête (optionnel)
            limit: Limite

        Returns:
            Liste de posts
        """
        # Adapter selon le type de source
        if source_name == 'nitter':
            return source.fetch(query=query or "geopolitics OR diplomacy", limit=limit)

        elif source_name == 'rss':
            return source.fetch(query=query, limit=limit, categories=['thinktank', 'media'])

        elif source_name == 'google_news':
            return source.fetch(query=query or "geopolitics", lang='en', limit=limit)

        elif source_name == 'hackernews':
            return source.fetch(query=query, limit=limit, story_type='top')

        elif source_name == 'invidious':
            return source.fetch(query=query, limit=limit, max_comments_per_video=10)

        else:
            # Méthode générique
            return source.fetch(query=query, limit=limit)

    def _deduplicate_posts(self, posts: List[Dict]) -> List[Dict]:
        """
        Déduplique les posts par similarité de contenu

        Args:
            posts: Liste de posts

        Returns:
            Posts uniques
        """
        unique = []
        seen_contents = set()

        for post in posts:
            # Créer une signature du post
            content = post.get('content', post.get('title', ''))
            signature = self._create_signature(content)

            if signature not in seen_contents:
                seen_contents.add(signature)
                unique.append(post)

        return unique

    def _create_signature(self, text: str) -> str:
        """
        Crée une signature pour détecter doublons

        Args:
            text: Texte du post

        Returns:
            Signature
        """
        # Nettoyer et normaliser
        normalized = text.lower().strip()

        # Prendre premiers 200 caractères
        normalized = normalized[:200]

        # Retirer caractères spéciaux
        import re
        normalized = re.sub(r'[^\w\s]', '', normalized)

        return normalized

    def fetch_by_categories(self, categories: List[str], limit: int = 100) -> List[Dict[str, Any]]:
        """
        Fetch par catégories spécifiques

        Args:
            categories: Liste de catégories (thinktank, media, social, etc.)
            limit: Limite

        Returns:
            Posts filtrés
        """
        if 'rss' not in self.sources:
            logger.warning("RSS non disponible pour fetch par catégories")
            return []

        rss = self.sources['rss']
        return rss.fetch(limit=limit, categories=categories)

    def get_stats(self) -> Dict[str, Any]:
        """
        Retourne statistiques d'utilisation

        Returns:
            Stats par source
        """
        total_posts = sum(stats['posts'] for stats in self.source_stats.values())
        total_success = sum(stats['success'] for stats in self.source_stats.values())
        total_errors = sum(stats['errors'] for stats in self.source_stats.values())

        return {
            'total_posts': total_posts,
            'total_calls': total_success + total_errors,
            'success_rate': (total_success / (total_success + total_errors) * 100)
                           if (total_success + total_errors) > 0 else 0,
            'sources': {
                source_name: {
                    'posts': stats['posts'],
                    'success': stats['success'],
                    'errors': stats['errors'],
                    'success_rate': (stats['success'] / (stats['success'] + stats['errors']) * 100)
                                   if (stats['success'] + stats['errors']) > 0 else 0,
                    'weight': self.source_weights.get(source_name, 0) * 100
                }
                for source_name, stats in self.source_stats.items()
            }
        }

    def get_source_distribution(self, posts: List[Dict]) -> Dict[str, int]:
        """
        Calcule la distribution des posts par source

        Args:
            posts: Liste de posts

        Returns:
            Distribution {source_type: count}
        """
        distribution = defaultdict(int)

        for post in posts:
            source_type = post.get('source_type', 'unknown')
            distribution[source_type] += 1

        return dict(distribution)


# Instance singleton
_aggregator_instance = None
_db_manager = None


def get_multi_source_aggregator(db_manager=None) -> MultiSourceAggregator:
    """
    Retourne instance singleton de l'agrégateur

    Args:
        db_manager: DatabaseManager à passer au RSSAggregator (optionnel, utilisé uniquement lors de la première création)

    Returns:
        Instance de MultiSourceAggregator
    """
    global _aggregator_instance, _db_manager

    # Stocker le db_manager s'il est fourni
    if db_manager is not None:
        _db_manager = db_manager

    # Créer l'instance si elle n'existe pas
    if _aggregator_instance is None:
        _aggregator_instance = MultiSourceAggregator(db_manager=_db_manager)

    return _aggregator_instance


# Export
__all__ = ['MultiSourceAggregator', 'get_multi_source_aggregator']
