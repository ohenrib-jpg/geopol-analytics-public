"""
Connecteur 4chan — boards /pol/ et /fr/ (API JSON publique, sans clé)
Destiné à la veille géopolitique : mesure du sentiment des communautés anonymes.

Activé par défaut : False (évite la contamination du Facteur Z par défaut).
Docs API : https://github.com/4chan/4chan-API
"""

import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

# Boards ciblés et mots-clés de pertinence géopolitique
BOARDS = ['pol', 'fr']
GEO_KEYWORDS = [
    'russia', 'ukraine', 'china', 'taiwan', 'nato', 'otan', 'guerre', 'war',
    'trump', 'election', 'sanctions', 'iran', 'israel', 'palestine', 'gaza',
    'europe', 'macron', 'geopolitics', 'géopolitique', 'france', 'usa',
    'ww3', 'nuclear', 'nucléaire', 'migration', 'immigration',
]
CATALOG_URL = 'https://a.4cdn.org/{board}/catalog.json'
THREAD_URL  = 'https://a.4cdn.org/{board}/thread/{no}.json'
REQUEST_DELAY = 1.1   # secondes entre requêtes (recommandation 4chan API)
MAX_THREADS_PER_BOARD = 10
MAX_POSTS_PER_THREAD  = 30


def _clean_html(text: str) -> str:
    """Supprime les balises HTML et les références >>N de 4chan."""
    if not text:
        return ''
    text = re.sub(r'<br\s*/?>', ' ', text)
    text = re.sub(r'<wbr>', '', text)
    text = re.sub(r'>>\d+', '', text)
    text = re.sub(r'<[^>]+>', '', text)
    return text.strip()


def _is_relevant(subject: str, comment: str) -> bool:
    """Retourne True si le thread contient au moins un mot-clé géopolitique."""
    haystack = (subject + ' ' + comment).lower()
    return any(kw in haystack for kw in GEO_KEYWORDS)


class FourchanConnector:
    """
    Collecte les posts géopolitiques de 4chan /pol/ et /fr/ sans clé API.
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'GeopolicyBot/1.0 (research)'})

    def _get_json(self, url: str) -> Any:
        try:
            time.sleep(REQUEST_DELAY)
            r = self.session.get(url, timeout=10)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            logger.warning(f"[4chan] GET {url} → {e}")
            return None

    def fetch_posts(self, days: int = 1) -> List[Dict[str, Any]]:
        """
        Récupère les posts récents des boards géopolitiques.
        Retourne une liste de dicts compatibles avec le schéma social_posts.
        """
        all_posts: List[Dict[str, Any]] = []

        for board in BOARDS:
            catalog = self._get_json(CATALOG_URL.format(board=board))
            if not catalog:
                continue

            # Aplatir le catalogue (liste de pages → liste de threads)
            threads = [t for page in catalog for t in page.get('threads', [])]

            relevant = []
            for t in threads:
                subject = t.get('sub', '') or ''
                comment = _clean_html(t.get('com', '') or '')
                if _is_relevant(subject, comment):
                    relevant.append(t)
                if len(relevant) >= MAX_THREADS_PER_BOARD:
                    break

            logger.info(f"[4chan] /{board}/ : {len(relevant)} threads pertinents / {len(threads)} total")

            for t in relevant:
                thread_no = t['no']
                thread_data = self._get_json(THREAD_URL.format(board=board, no=thread_no))
                if not thread_data:
                    continue

                posts_raw = thread_data.get('posts', [])[:MAX_POSTS_PER_THREAD]
                for p in posts_raw:
                    ts = p.get('time', 0)
                    pub_date = datetime.fromtimestamp(ts, tz=timezone.utc)

                    content = _clean_html(p.get('com', '') or '')
                    if not content:
                        continue

                    post_id = f"4chan_{board}_{p['no']}"
                    all_posts.append({
                        'id':          post_id,
                        'title':       _clean_html(p.get('sub', '') or f'4chan/{board} #{thread_no}'),
                        'content':     content,
                        'link':        f'https://boards.4chan.org/{board}/thread/{thread_no}#p{p["no"]}',
                        'pub_date':    pub_date,
                        'source':      f'4chan/{board}',
                        'source_type': 'fourchan',
                        'author':      p.get('name', 'Anonymous'),
                        'engagement':  {
                            'likes':    0,
                            'retweets': 0,
                            'comments': p.get('replies', 0),
                        },
                    })

        logger.info(f"[4chan] Total posts collectés : {len(all_posts)}")
        return all_posts


_instance: FourchanConnector | None = None


def get_fourchan_connector() -> FourchanConnector:
    global _instance
    if _instance is None:
        _instance = FourchanConnector()
    return _instance
