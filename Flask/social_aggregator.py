# Flask/social_aggregator.py
"""
Module d'agrégation de flux de réseaux sociaux
Version améliorée avec gestion robuste des instances Nitter
"""

import requests
import logging
import re
import json
import random
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
from database import DatabaseManager
try:
    from article_dates import coerce_pub_date, resolve_pub_date
except ImportError:           # lancé comme paquet
    from Flask.article_dates import coerce_pub_date, resolve_pub_date
try:
    from stable_ids import rss_post_id, stable_hex, reuse_known_ids
except ImportError:           # lancé comme paquet
    from Flask.stable_ids import rss_post_id, stable_hex, reuse_known_ids
# SentimentAnalyzer lazy-loaded via property (évite chargement RoBERTa ~1.5G sur workers I/O)
_SentimentAnalyzer = None
def _get_sentiment_class():
    global _SentimentAnalyzer
    if _SentimentAnalyzer is None:
        from sentiment_analyzer import SentimentAnalyzer
        _SentimentAnalyzer = SentimentAnalyzer
    return _SentimentAnalyzer

# YouTube API Connector - import conditionnel
try:
    from youtube_api_connector import YouTubeAPIConnector
    YOUTUBE_API_AVAILABLE = True
except ImportError as e:
    YOUTUBE_API_AVAILABLE = False
    YouTubeAPIConnector = None
    logger = logging.getLogger(__name__)
    logger.warning(f"YouTube API Connector non disponible: {e}")

# Détection de langue - import conditionnel
try:
    from langdetect import detect, DetectorFactory
    DetectorFactory.seed = 0  # Pour des résultats reproductibles
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False
    logger = logging.getLogger(__name__)
    logger.warning("langdetect non installé. Le filtrage par langue sera désactivé.")

# Tweepy (Twitter API v2) - import conditionnel
try:
    import tweepy
    TWEEPY_AVAILABLE = True
except ImportError:
    TWEEPY_AVAILABLE = False
    tweepy = None
    logger = logging.getLogger(__name__)
    logger.warning("tweepy non installé. Twitter API v2 sera désactivé.")

# Telethon (Telegram) - import conditionnel
try:
    from telethon import TelegramClient
    TELETHON_AVAILABLE = True
except ImportError:
    TELETHON_AVAILABLE = False
    TelegramClient = None
    logger = logging.getLogger(__name__)
    logger.warning("telethon non installé. Telegram sera désactivé.")

import os

# Configuration des instances — import depuis social_config.py (source de vérité)
try:
    from social_config import NITTER_INSTANCES, REDLIB_INSTANCES, SCRAPING_CONFIG
except ImportError:
    # Fallback si social_config.py absent
    NITTER_INSTANCES = [
        'https://nitter.net',
        'https://nitter.kareem.one',
        'https://nitter.catsarch.com',
        'https://nitter.tiekoetter.com',
        'https://xcancel.com',
        'https://nitter.poast.org',
    ]
    REDLIB_INSTANCES = [
        'https://redlib.catsarch.com',
        'https://redlib.perennialte.ch',
        'https://redlib.r4fo.com',
        'https://redlib.cow.rip',
        'https://redlib.privadency.com',
    ]
    SCRAPING_CONFIG = {
        'timeout': 15,
        'max_retries': 3,
        'retry_delay': 2,
        'rate_limit_delay': 1,
        'user_agents': [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        ]
    }

logger = logging.getLogger(__name__)

class SocialAggregator:
    """
    Agrégateur de flux de réseaux sociaux avec gestion robuste des instances Nitter
    """
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self._sentiment_analyzer = None  # lazy-load RoBERTa

        # Gestion avancée des instances
        self.nitter_instances = NITTER_INSTANCES.copy()
        self.instance_stats = {instance: {'success': 0, 'errors': 0, 'last_used': None} for instance in self.nitter_instances}
        self.blacklisted_instances = set()

        # Redlib instances (fallback si Tor indisponible)
        self.redlib_instances = REDLIB_INSTANCES.copy()
        self.redlib_stats = {inst: {'success': 0, 'errors': 0, 'last_used': None} for inst in self.redlib_instances}
        self.redlib_blacklisted = set()

        # Tor SOCKS5 proxy (Reddit direct + Nitter durci)
        self._tor_proxy = 'socks5h://127.0.0.1:9050'
        self._tor_available = None  # None = pas encore testé

        # Configuration
        self.scraping_config = SCRAPING_CONFIG

        # Reddit OAuth (client_credentials flow) — legacy, gardé si clés configurées
        self._reddit_token = None
        self._reddit_token_expires = 0
        self._reddit_client_id = os.getenv('REDDIT_CLIENT_ID', '')
        self._reddit_client_secret = os.getenv('REDDIT_CLIENT_SECRET', '')

        # Sources par défaut
        self.default_sources = [
            {
                'id': 'mastodon_fr_geo',
                'name': 'Mastodon - Géopolitique FR',
                'type': 'mastodon',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'instance': 'https://mastodon.social',
                    'hashtags': ['geopolitique', 'politique', 'france', 'ukraine', 'diplomatie'],
                    'limit': 60
                }
            },
            {
                'id': 'mastodon_world',
                'name': 'Mastodon - World News',
                'type': 'mastodon',
                'country': '',
                'enabled': True,
                'config': {
                    'instance': 'https://mastodon.social',
                    'hashtags': ['worldnews', 'geopolitics', 'nato', 'europe', 'guerra', 'krieg', 'guerra', 'sanctions'],
                    'limit': 60
                }
            },
            {
                'id': 'mastodon_themes_dynamic',
                'name': 'Mastodon - Thématiques Configurées',
                'type': 'mastodon',
                'country': '',
                'enabled': True,
                'config': {
                    'instance': 'https://mastodon.social',
                    'hashtags': [],           # Rempli dynamiquement depuis la table themes
                    'use_theme_keywords': True,
                    'limit': 45,
                    'max_hashtags': 6
                }
            },
            {
                'id': 'reddit_search_themes',
                'name': 'Reddit - Recherche Thématique',
                'type': 'reddit_search',
                'country': '',
                'enabled': False,  # 2026-08-03: Reddit 403 via Tor — en attente instance Redlib locale
                'config': {
                    'use_theme_keywords': True,
                    'max_keywords': 5,        # Top 5 mots-clés utilisés pour la recherche
                    'limit_per_keyword': 15,
                    'sort': 'hot',
                    'time': 'day',
                    'top_posts_for_comments': 3,
                    'max_comments_per_post': 15,
                    'max_replies_per_comment': 3
                }
            },
            {
                'id': 'youtube_fr_geopolitics',
                'name': 'YouTube FR - Géopolitique',
                'type': 'youtube_api',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'keywords': ['géopolitique france', 'guerre ukraine', 'conflit proche-orient'],
                    'days': 1,
                    'region': 'FR',
                    'language': 'fr',
                    'use_theme_keywords': True,
                    '_max_keywords': 4,
                    'max_videos': 6,
                    'max_search_per_keyword': 8,
                    'max_comments_per_video': 20,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'youtube_us_politics',
                'name': 'YouTube US - Politics',
                'type': 'youtube_api',
                'country': 'US',
                'enabled': True,
                'config': {
                    'keywords': ['US foreign policy', 'Congress', 'geopolitics'],
                    'days': 1,
                    'region': 'US',
                    'language': 'en',
                    'use_theme_keywords': True,
                    '_max_keywords': 4,
                    'max_videos': 6,
                    'max_search_per_keyword': 8,
                    'max_comments_per_video': 20,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'youtube_ru_politics',
                'name': 'YouTube RU - Politics',
                'type': 'youtube_api',
                'country': 'RU',
                'enabled': True,
                'config': {
                    'keywords': ['Россия политика', 'Russian foreign policy'],
                    'days': 1,
                    'region': 'RU',
                    'language': 'ru',
                    'use_theme_keywords': True,
                    '_max_keywords': 4,
                    'max_videos': 6,
                    'max_search_per_keyword': 8,
                    'max_comments_per_video': 20,
                    'max_replies_per_comment': 5
                }
            },
            # ── Redlib (Reddit via proxy, sans OAuth) ────────────────────────
            # Philosophie : 50 posts max (repérer les sujets chauds/clivants),
            # mais BEAUCOUP de commentaires (le vrai ressenti émotionnel).
            # Gros subs (>500k) : 10 top posts × 30 commentaires × 8 replies
            # Petits subs (<500k) : 8 top posts × 25 commentaires × 5 replies
            {
                'id': 'reddit_france',
                'name': 'Redlib - r/france',
                'type': 'redlib',
                'country': 'FR',
                'enabled': False,  # 2026-08-03: Reddit/Redlib 403 — en attente instance Redlib locale
                'config': {
                    'subreddit': 'france',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_geopolitique',
                'name': 'Redlib - r/geopolitique',
                'type': 'redlib',
                'country': 'FR',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'geopolitique',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'reddit_worldnews',
                'name': 'Redlib - r/worldnews',
                'type': 'redlib',
                'country': '',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'worldnews',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_europe',
                'name': 'Redlib - r/europe',
                'type': 'redlib',
                'country': 'EU',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'europe',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_geopolitics',
                'name': 'Redlib - r/geopolitics',
                'type': 'redlib',
                'country': '',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'geopolitics',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_geopolitik_de',
                'name': 'Redlib - r/Geopolitik (DE)',
                'type': 'redlib',
                'country': 'DE',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'Geopolitik',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'reddit_es_geopolitica',
                'name': 'Redlib - r/geopolitica (ES)',
                'type': 'redlib',
                'country': 'ES',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'geopolitica',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'reddit_internacional',
                'name': 'Redlib - r/Internacional (ES)',
                'type': 'redlib',
                'country': 'ES',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'Internacional',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'reddit_russia',
                'name': 'Redlib - r/russia',
                'type': 'redlib',
                'country': 'RU',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'russia',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            {
                'id': 'reddit_politics',
                'name': 'Redlib - r/politics',
                'type': 'redlib',
                'country': 'US',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'politics',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_news',
                'name': 'Redlib - r/news',
                'type': 'redlib',
                'country': 'US',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'news',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 10,
                    'max_comments_per_post': 30,
                    'max_replies_per_comment': 8
                }
            },
            {
                'id': 'reddit_china',
                'name': 'Redlib - r/China',
                'type': 'redlib',
                'country': 'CN',
                'enabled': False,  # 2026-08-03: Reddit 403
                'config': {
                    'subreddit': 'China',
                    'limit': 50,
                    'sort': 'hot',
                    'top_posts_for_comments': 8,
                    'max_comments_per_post': 25,
                    'max_replies_per_comment': 5
                }
            },
            # ── 4chan /pol/ & /fr/ (API publique JSON, sans clé) ────────────
            {
                'id': 'fourchan_pol_fr',
                'name': '4chan /pol/ & /fr/  — Veille communautés anonymes',
                'type': 'fourchan',
                'country': 'US',
                'enabled': False,   # Activer manuellement pour éviter contamination Facteur Z
                'config': {
                    'days': 1,
                }
            },
            # ── Think Tanks & Institutions (RSS) ────────────────────────────
            {
                'id': 'thinktank_brookings',
                'name': 'Brookings Institution',
                'type': 'rss_institutional',
                'country': 'US',
                'enabled': True,
                'config': {
                    'url': 'https://www.brookings.edu/feed/',
                    'category': 'thinktank',
                    'limit': 20
                }
            },
            {
                'id': 'thinktank_carnegie',
                'name': 'Carnegie Endowment',
                'type': 'rss_institutional',
                'country': 'US',
                'enabled': True,
                'config': {
                    'url': 'https://carnegieendowment.org/rss/solr?query=&getformat=rss',
                    'category': 'thinktank',
                    'limit': 20
                }
            },
            {
                'id': 'thinktank_rand',
                'name': 'RAND Corporation',
                'type': 'rss_institutional',
                'country': 'US',
                'enabled': True,
                'config': {
                    'url': 'https://www.rand.org/content/rand/publications.rss',
                    'category': 'thinktank',
                    'limit': 20
                }
            },
            {
                'id': 'thinktank_ecfr',
                'name': 'ECFR',
                'country': 'EU',
                'type': 'rss_institutional',
                'enabled': True,
                'config': {
                    'url': 'https://ecfr.eu/feed/',
                    'category': 'thinktank',
                    'limit': 20
                }
            },
            {
                'id': 'thinktank_atlantic_council',
                'name': 'Atlantic Council',
                'type': 'rss_institutional',
                'country': 'US',
                'enabled': True,
                'config': {
                    'url': 'https://www.atlanticcouncil.org/feed/',
                    'category': 'thinktank',
                    'limit': 20
                }
            },
            {
                'id': 'thinktank_montaigne',
                'name': 'Institut Montaigne',
                'type': 'rss_institutional',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'url': 'https://www.institutmontaigne.org/rss/publications.xml',
                    'category': 'thinktank',
                    'limit': 15
                }
            },
            # ── Médias stratégiques (RSS) ────────────────────────────────────
            {
                'id': 'media_monde_diplo',
                'name': 'Le Monde Diplomatique',
                'type': 'rss_institutional',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'url': 'https://www.monde-diplomatique.fr/rss/en.xml',
                    'category': 'media',
                    'limit': 25
                }
            },
            {
                'id': 'media_foreign_affairs',
                'name': 'Foreign Affairs',
                'type': 'rss_institutional',
                'country': 'US',
                'enabled': True,
                'config': {
                    'url': 'https://www.foreignaffairs.com/rss.xml',
                    'category': 'media',
                    'limit': 20
                }
            },
            # ── Bluesky (AT Protocol, API publique) ───────────────────────────
            {
                'id': 'bluesky_geopol_fr',
                'name': 'Bluesky - Géopolitique FR',
                'type': 'bluesky',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'queries': ['géopolitique', 'diplomatie', 'conflit international', 'OTAN', 'Union européenne'],
                    'lang': 'fr',
                    'limit': 40
                }
            },
            {
                'id': 'bluesky_geopol_en',
                'name': 'Bluesky - Geopolitics US',
                'type': 'bluesky',
                'country': 'US',
                'enabled': True,
                'config': {
                    'queries': ['geopolitics', 'foreign policy', 'international conflict', 'NATO', 'diplomacy'],
                    'lang': 'en',
                    'limit': 40
                }
            },
            # ── Hacker News (API Firebase publique) ───────────────────────────
            {
                'id': 'hackernews_top',
                'name': 'Hacker News - Top Stories',
                'type': 'hackernews',
                'country': 'US',
                'enabled': True,
                'config': {
                    'story_type': 'top',
                    'limit': 45
                }
            },
            {
                'id': 'hackernews_best',
                'name': 'Hacker News - Best Stories',
                'type': 'hackernews',
                'country': 'US',
                'enabled': True,
                'config': {
                    'story_type': 'best',
                    'limit': 30
                }
            },
            # ── Telegram (scraping t.me/s/ — preview publique, zéro API) ────
            {
                'id': 'telegram_fr',
                'name': 'Telegram FR',
                'type': 'telegram',
                'country': 'FR',
                'enabled': True,
                'config': {
                    'channels': ['france24_fr', 'RFI_Fr', 'cestlagrevefr'],
                    'limit_per_channel': 30
                }
            },
            {
                'id': 'telegram_int',
                'name': 'Telegram INT',
                'type': 'telegram',
                'country': '',
                'enabled': True,
                'config': {
                    'channels': ['BBCWorld', 'AlJazeera', 'CNBCi', 'nytimes', 'washingtonpost'],
                    'limit_per_channel': 30
                }
            },
            {
                'id': 'telegram_ru',
                'name': 'Telegram RU',
                'type': 'telegram',
                'country': 'RU',
                'enabled': True,
                'config': {
                    'channels': ['meduzalive', 'bbcrussian', 'currenttime'],
                    'limit_per_channel': 30
                }
            },
            {
                'id': 'telegram_osint',
                'name': 'Telegram OSINT/Conflits',
                'type': 'telegram',
                'country': '',
                'enabled': True,
                'config': {
                    'channels': ['nexta_live', 'ukraine_watch', 'wartranslated', 'intelslava'],
                    'limit_per_channel': 30
                }
            },
            # ── VKontakte (API publique, perspective russe/post-soviétique) ────
            {
                'id': 'vk_news_ru',
                'name': 'VK - Actualités RU',
                'type': 'vkontakte',
                'country': 'RU',
                'enabled': True,
                'config': {
                    # Groupes populaires russes (owner_id négatif = groupe)
                    'groups': [
                        {'id': -15755094, 'name': 'РИА Новости'},
                        {'id': -26284064, 'name': 'ТАСС'},
                        {'id': -25534370, 'name': 'Lenta.ru'},
                        {'id': -76982440, 'name': 'RT на русском'},
                        {'id': -40316705, 'name': 'Известия'},
                    ],
                    'count_per_group': 45,
                    'top_posts_for_comments': 5,
                    'max_comments_per_post': 20,
                }
            },
            {
                'id': 'vk_politics_ru',
                'name': 'VK - Politique RU',
                'type': 'vkontakte',
                'country': 'RU',
                'enabled': True,
                'config': {
                    'groups': [
                        {'id': -28551727, 'name': 'Meduza'},
                        {'id': -189498535, 'name': 'Новая газета Европа'},
                        {'id': -20629724, 'name': 'Дождь'},
                        {'id': -57846937, 'name': 'Политика'},
                    ],
                    'count_per_group': 45,
                    'top_posts_for_comments': 5,
                    'max_comments_per_post': 20,
                }
            },
            # ── Gab (API Mastodon-compatible, communautés politisées US/EU) ───
            {
                'id': 'gab_politics',
                'name': 'Gab - Politics',
                'type': 'gab',
                'country': 'US',
                'enabled': True,
                'config': {
                    'keywords': ['politics', 'Trump', 'Biden', 'war', 'NATO',
                                 'immigration', 'election', 'China', 'Russia',
                                 'geopolitics', 'foreign policy'],
                    'limit': 60,
                }
            },
            # ── Weibo (trending + search suggestions, sans auth) ────────────
            {
                'id': 'weibo_trending',
                'name': 'Weibo - Trending CN',
                'type': 'weibo',
                'country': 'CN',
                'enabled': True,
                'config': {
                    # Mots-clés géopolitiques pour filtrer les trending
                    'geo_keywords': [
                        '政', '军', '美', '俄', '战', '外交', '经济', '台',
                        '核', '制裁', '导弹', '冲突', '联合国', '北约', '欧',
                        '日本', '韩', '朝', '中东', '以色列', '巴勒斯坦',
                        '乌克兰', '叙利亚', '非洲', '印度', '南海', '领土',
                        '主权', '安全', '贸易', '关税', '芯片', '一带一路',
                        '习近平', '国防', '解放军', '航母', '中国',
                    ],
                    # Mots-clés de recherche pour les suggestions liées
                    'search_keywords': [
                        '台湾', '中美关系', '俄乌冲突', '南海',
                        '一带一路', '国际政治', '中欧关系', '朝鲜',
                    ],
                    # Inclure tous les trending (pas seulement géopol) ?
                    'include_all_trending': False,
                }
            },
            # ── Twitter API v2 (officiel, nécessite BEARER_TOKEN) ─────────────
            {
                'id': 'twitter_api_geopol',
                'name': 'Twitter API v2 - Géopolitique',
                'type': 'twitter_api',
                'country': '',
                'enabled': True,  # Nécessite TWITTER_BEARER_TOKEN
                'config': {
                    'queries': [
                        'géopolitique OR diplomatie OR conflit lang:fr -is:retweet',
                        'geopolitics OR diplomacy OR conflict lang:en -is:retweet'
                    ],
                    'max_results_per_query': 75,
                    'tweet_fields': ['created_at', 'public_metrics', 'author_id', 'lang']
                }
            }
        ]
        
        # Thèmes émotionnels
        self.emotion_themes = {
            'anger': ['colère', 'rage', 'fureur', 'indignation', 'anger', 'mad', 'furious'],
            'sadness': ['tristesse', 'peine', 'détresse', 'sad', 'sorrow', 'grief', 'depression'],
            'joy': ['joie', 'bonheur', 'contentement', 'joy', 'happiness', 'celebration', 'happy'],
            'fear': ['peur', 'crainte', 'appréhension', 'fear', 'worry', 'anxiety', 'concern'],
            'surprise': ['surprise', 'étonnement', 'stupéfaction', 'surprise', 'shock', 'amazement']
        }
        
        logger.info(f"[MIGRATION] SocialAggregator initialisé avec {len(self.nitter_instances)} instances Nitter")

    @property
    def sentiment_analyzer(self):
        """Lazy-load SentimentAnalyzer (RoBERTa ~1.5G) — chargé au 1er appel uniquement."""
        if self._sentiment_analyzer is None:
            SentimentAnalyzer = _get_sentiment_class()
            self._sentiment_analyzer = SentimentAnalyzer()
            logger.info("[SOCIAL] SentimentAnalyzer (RoBERTa) chargé à la demande")
        return self._sentiment_analyzer

    @sentiment_analyzer.setter
    def sentiment_analyzer(self, value):
        self._sentiment_analyzer = value

    def _detect_language(self, text: str, target_lang: str = 'fr') -> bool:
        """
        Détecte si un texte est dans la langue cible
        Utilise langdetect si disponible, sinon heuristiques simples
        """
        if not text or len(text.strip()) < 20:
            return False

        # 1. Tentative avec langdetect
        if LANGDETECT_AVAILABLE:
            try:
                detected = detect(text)
                return detected == target_lang
            except:
                pass  # Fallback sur heuristiques

        # 2. Heuristiques simples pour français
        french_indicators = [' le ', ' la ', ' les ', ' de ', ' et ', ' à ', ' un ', ' une ', ' est ', ' dans ']
        text_lower = text.lower()

        # Compter les occurrences d'indicateurs français
        french_count = sum(1 for indicator in french_indicators if indicator in text_lower)

        # Si au moins 3 indicateurs trouvés, considérer comme français
        return french_count >= 3

    def _get_theme_keywords(self) -> List[str]:
        """
        Récupère les mots-clés de tous les thèmes actifs
        Combine les mots-clés des tables themes et theme_keywords_weighted
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # 1. Mots-clés simples depuis les thèmes actifs
            cursor.execute("SELECT keywords FROM themes")
            theme_rows = cursor.fetchall()

            all_keywords = set()

            for row in theme_rows:
                if row[0]:
                    try:
                        keywords = json.loads(row[0])
                        if isinstance(keywords, list):
                            all_keywords.update([kw.strip() for kw in keywords if kw.strip()])
                    except:
                        # Si pas du JSON, traiter comme string séparée par virgules
                        keywords_str = row[0]
                        if keywords_str:
                            keywords = [kw.strip() for kw in keywords_str.split(',') if kw.strip()]
                            all_keywords.update(keywords)

            # 2. Mots-clés pondérés depuis theme_keywords_weighted
            cursor.execute("SELECT keyword FROM theme_keywords_weighted")
            weighted_rows = cursor.fetchall()
            for row in weighted_rows:
                if row[0]:
                    all_keywords.add(row[0].strip())

            conn.close()

            keywords_list = list(all_keywords)
            logger.info(f"[OK] {len(keywords_list)} mots-clés récupérés depuis les thèmes")
            return keywords_list

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération mots-clés thèmes: {e}")
            # Fallback: retourner une liste par défaut
            return ['géopolitique', 'politique internationale', 'diplomatie française', 'union européenne']

    def _get_pm_keywords(self) -> List[str]:
        """
        Récupère les noms des personnalités du Politico-meter depuis la DB.
        Retourne les keywords multi-mots (noms complets) pour enrichir la collecte.
        Séparé des thèmes pour ne pas fausser le Facteur Z.
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT keywords FROM pm_personalities WHERE enabled = true")
            rows = cursor.fetchall()
            conn.close()

            all_names = set()
            for row in rows:
                if row[0]:
                    try:
                        kws = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        if isinstance(kws, list):
                            # Ne garder que les noms multi-mots (≥2 mots) pour éviter
                            # les faux positifs sur des mots courants
                            for kw in kws:
                                if kw and len(kw.split()) >= 2:
                                    all_names.add(kw.strip())
                    except (json.JSONDecodeError, TypeError):
                        pass

            names_list = list(all_names)
            if names_list:
                logger.info(f"[PM] {len(names_list)} noms de personnalités récupérés pour collecte enrichie")
            return names_list

        except Exception as e:
            logger.debug(f"[PM] Table pm_personalities non disponible: {e}")
            return []

    def _get_pm_keywords_by_country(self, country_code: str) -> List[str]:
        """
        Récupère les noms multi-mots des personnalités PM actives pour un pays donné.
        Utilisé par les tâches Celery dédiées par pays (round-robin exhaustif).
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT keywords FROM pm_personalities WHERE enabled = true AND country_code = %s",
                (country_code,)
            )
            rows = cursor.fetchall()
            conn.close()

            all_names = []
            for row in rows:
                if row[0]:
                    try:
                        kws = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        if isinstance(kws, list):
                            for kw in kws:
                                if kw and len(kw.split()) >= 2:
                                    all_names.append(kw.strip())
                    except (json.JSONDecodeError, TypeError):
                        pass

            # Dédupliquer en gardant l'ordre
            seen = set()
            unique = []
            for n in all_names:
                if n not in seen:
                    seen.add(n)
                    unique.append(n)

            logger.info(f"[PM:{country_code}] {len(unique)} noms pour collecte sociale dédiée")
            return unique

        except Exception as e:
            logger.debug(f"[PM:{country_code}] Erreur récupération personnalités: {e}")
            return []

    def fetch_pm_social_for_country(self, country_code: str, max_per_platform: int = 20) -> Dict[str, Any]:
        """
        Collecte exhaustive des posts sociaux pour TOUTES les personnalités d'un pays.
        Round-robin déterministe : chaque personnalité est recherchée sur chaque plateforme.

        Plateformes couvertes : Bluesky, Nitter, Reddit Search, Mastodon
        (YouTube géré séparément via quotas API, Telegram/VK = canaux fixes)

        Args:
            country_code: 'FR', 'US', 'RU', 'CN', 'EU'
            max_per_platform: max posts par personnalité par plateforme

        Returns:
            {'country': str, 'total_posts': int, 'by_platform': {platform: count}, 'saved': int}
        """
        names = self._get_pm_keywords_by_country(country_code)
        if not names:
            logger.info(f"[PM:{country_code}] Aucune personnalité active, skip")
            return {'country': country_code, 'total_posts': 0, 'by_platform': {}, 'saved': 0}

        all_posts = []
        by_platform = {}
        seen_ids = set()

        # ── Bluesky ──
        bsky_session = self._get_bluesky_session()
        bsky_headers = {'Accept': 'application/json', 'User-Agent': 'GEOPOLIS/2.0'}
        if bsky_session.get('accessJwt'):
            bsky_headers['Authorization'] = f"Bearer {bsky_session['accessJwt']}"
            bsky_base = 'https://bsky.social/xrpc/app.bsky.feed.searchPosts'
        else:
            bsky_base = 'https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts'

        bsky_count = 0
        for name in names:
            try:
                params = {'q': name, 'limit': min(max_per_platform, 25), 'sort': 'latest'}
                resp = requests.get(bsky_base, params=params, headers=bsky_headers, timeout=15)
                if resp.status_code != 200:
                    continue
                for post_data in resp.json().get('posts', []):
                    record = post_data.get('record', {})
                    text = record.get('text', '')
                    if not text:
                        continue
                    uri = post_data.get('uri', '')
                    post_id = f"bluesky_{uri.split('/')[-1]}" if uri else f"bluesky_{len(all_posts)}"
                    if post_id in seen_ids:
                        continue
                    seen_ids.add(post_id)
                    author = post_data.get('author', {})
                    try:
                        pub_date = datetime.fromisoformat(record.get('createdAt', '').replace('Z', '+00:00'))
                    except Exception:
                        pub_date = datetime.now(timezone.utc)
                    handle = author.get('handle', '')
                    rkey = uri.split('/')[-1] if uri else ''
                    all_posts.append({
                        'id': post_id,
                        'title': text[:100] + '...' if len(text) > 100 else text,
                        'content': text,
                        'link': f"https://bsky.app/profile/{handle}/post/{rkey}" if handle and rkey else '',
                        'pub_date': pub_date,
                        'source': f'pm_{country_code}_bluesky',
                        'source_type': 'bluesky',
                        'author': author.get('displayName') or handle or 'unknown',
                        'engagement': {
                            'likes': post_data.get('likeCount', 0),
                            'reposts': post_data.get('repostCount', 0),
                            'comments': post_data.get('replyCount', 0)
                        }
                    })
                    bsky_count += 1
                time.sleep(0.4)
            except Exception as e:
                logger.debug(f"[PM:{country_code}] Bluesky '{name}': {e}")
        by_platform['bluesky'] = bsky_count

        # ── Reddit Search ──
        reddit_count = 0
        reddit_base = 'https://www.reddit.com'
        tor_session = self._get_tor_session()
        for name in names:
            try:
                url = f"{reddit_base}/search.json"
                params = {'q': name, 'sort': 'new', 't': 'day', 'limit': min(max_per_platform, 25)}
                headers = self._get_headers()
                if tor_session:
                    tor_session.headers.update(headers)
                    resp = tor_session.get(url, params=params, timeout=15)
                else:
                    resp = requests.get(url, params=params, headers=headers, timeout=15)
                if resp.status_code != 200:
                    continue
                data = resp.json()
                children = data.get('data', {}).get('children', [])
                for child in children:
                    d = child.get('data', {})
                    post_id = f"reddit_{d.get('id', '')}"
                    if post_id in seen_ids or not d.get('title'):
                        continue
                    seen_ids.add(post_id)
                    try:
                        pub_date = datetime.fromtimestamp(d.get('created_utc', 0), tz=timezone.utc)
                    except Exception:
                        pub_date = datetime.now(timezone.utc)
                    all_posts.append({
                        'id': post_id,
                        'title': d.get('title', ''),
                        'content': d.get('selftext', '') or d.get('title', ''),
                        'link': f"https://reddit.com{d.get('permalink', '')}",
                        'pub_date': pub_date,
                        'source': f'pm_{country_code}_reddit',
                        'source_type': 'reddit',
                        'author': d.get('author', 'unknown'),
                        'engagement': {
                            'likes': d.get('ups', 0),
                            'reposts': 0,
                            'comments': d.get('num_comments', 0)
                        }
                    })
                    reddit_count += 1
                time.sleep(1.0)  # Reddit rate limit
            except Exception as e:
                logger.debug(f"[PM:{country_code}] Reddit '{name}': {e}")
        by_platform['reddit'] = reddit_count

        # ── Nitter ──
        nitter_count = 0
        for name in names:
            instance = self._get_best_instance()
            try:
                pm_source = {
                    'name': f'pm_{country_code}_nitter',
                    'config': {'query': name, 'limit': min(max_per_platform, 15)}
                }
                posts = self._nitter_request(instance, pm_source)
                for p in posts:
                    if p.get('id') not in seen_ids:
                        seen_ids.add(p['id'])
                        p['source'] = f'pm_{country_code}_nitter'
                        all_posts.append(p)
                        nitter_count += 1
                self.instance_stats[instance]['success'] += 1
                time.sleep(self.scraping_config.get('rate_limit_delay', 1.0))
            except Exception as e:
                self.instance_stats.get(instance, {}).get('errors', 0)
                logger.debug(f"[PM:{country_code}] Nitter '{name}': {e}")
        by_platform['nitter'] = nitter_count

        # ── Mastodon ──
        mastodon_count = 0
        mastodon_instance = 'https://mastodon.social'
        for name in names:
            try:
                ht = re.sub(r'[^a-z0-9_]', '', name.lower().replace(' ', ''))
                url = f"{mastodon_instance}/api/v1/timelines/tag/{ht}"
                resp = requests.get(url, params={'limit': min(max_per_platform, 20)},
                                    headers={'User-Agent': 'GEOPOLIS/2.0'}, timeout=10)
                if resp.status_code != 200:
                    continue
                from bs4 import BeautifulSoup as _BS
                for item in resp.json():
                    post_id = f"mastodon_{item.get('id', '')}"
                    if post_id in seen_ids:
                        continue
                    seen_ids.add(post_id)
                    text = _BS(item.get('content', ''), 'html.parser').get_text()
                    if not text:
                        continue
                    try:
                        pub_date = datetime.fromisoformat(item.get('created_at', '').replace('Z', '+00:00'))
                    except Exception:
                        pub_date = datetime.now(timezone.utc)
                    acct = item.get('account', {})
                    all_posts.append({
                        'id': post_id,
                        'title': text[:100] + '...' if len(text) > 100 else text,
                        'content': text,
                        'link': item.get('url', ''),
                        'pub_date': pub_date,
                        'source': f'pm_{country_code}_mastodon',
                        'source_type': 'mastodon',
                        'author': acct.get('display_name') or acct.get('username', 'unknown'),
                        'engagement': {
                            'likes': item.get('favourites_count', 0),
                            'reposts': item.get('reblogs_count', 0),
                            'comments': item.get('replies_count', 0)
                        }
                    })
                    mastodon_count += 1
                time.sleep(0.3)
            except Exception as e:
                logger.debug(f"[PM:{country_code}] Mastodon '{name}': {e}")
        by_platform['mastodon'] = mastodon_count

        # ── Sauvegarder les posts collectés ──
        saved = 0
        if all_posts:
            neutral_posts = [{**p, 'sentiment_score': 0.0, 'sentiment_label': 'neutral'} for p in all_posts]
            saved = self.save_social_posts(neutral_posts)

        logger.info(f"[PM:{country_code}] Collecte terminée — {len(all_posts)} posts, "
                     f"{saved} sauvegardés, par plateforme: {by_platform}")
        return {
            'country': country_code,
            'total_posts': len(all_posts),
            'by_platform': by_platform,
            'saved': saved
        }

    def _get_best_instance(self) -> str:
        """Retourne la meilleure instance disponible"""
        available_instances = [inst for inst in self.nitter_instances if inst not in self.blacklisted_instances]
        
        if not available_instances:
            # Réinitialiser les blacklists si toutes sont bloquées
            self.blacklisted_instances.clear()
            available_instances = self.nitter_instances.copy()
            logger.warning("[MIGRATION] Réinitialisation de toutes les instances Nitter")
        
        # Choisir une instance aléatoire parmi les disponibles
        return random.choice(available_instances)
    
    def _test_instance_health(self, instance: str) -> bool:
        """Teste la santé d'une instance Nitter"""
        try:
            test_url = f"{instance}/search?f=tweets&q=test&limit=1"
            headers = self._get_headers()
            
            response = requests.get(test_url, headers=headers, timeout=10)
            return response.status_code == 200
            
        except Exception as e:
            logger.debug(f"[ERROR] Instance {instance} en échec: {e}")
            return False
    
    def _get_headers(self) -> Dict[str, str]:
        """Retourne des headers réalistes avec rotation d'User-Agent"""
        headers = {
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        headers['User-Agent'] = random.choice(self.scraping_config['user_agents'])
        return headers
    
    def _fetch_from_nitter_robust(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupération robuste avec fallback sur multiple instances
        """
        max_retries = self.scraping_config['max_retries']
        posts = []
        
        for attempt in range(max_retries):
            instance = self._get_best_instance()
            logger.info(f"[SEARCH] Tentative {attempt + 1} avec {instance}")
            
            try:
                posts = self._nitter_request(instance, source)
                
                if posts:
                    # Succès - mettre à jour les stats
                    self.instance_stats[instance]['success'] += 1
                    self.instance_stats[instance]['last_used'] = datetime.now()
                    logger.info(f"[OK] Succès avec {instance}: {len(posts)} posts")
                    break
                else:
                    # Aucun post trouvé mais pas d'erreur
                    logger.warning(f"[WARN] Aucun post trouvé avec {instance}")
                    
            except Exception as e:
                # Erreur - blacklist temporairement l'instance
                self.instance_stats[instance]['errors'] += 1
                self.blacklisted_instances.add(instance)
                logger.warning(f"🚫 Instance {instance} blacklistée: {e}")
                
                if attempt < max_retries - 1:
                    # Attente progressive
                    delay = self.scraping_config['retry_delay'] * (attempt + 1)
                    logger.info(f"⏳ Attente de {delay}s avant prochaine tentative...")
                    time.sleep(delay)
                else:
                    logger.error(f"[ERROR] Échec après {max_retries} tentatives")
        
        # Respecter la rate limit
        time.sleep(self.scraping_config['rate_limit_delay'])

        return posts

    def _nitter_request(self, instance: str, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Effectue la requête vers Nitter"""
        config = source.get('config', {})
        
        # Construction de l'URL
        url = f"{instance}/search"
        params = {
            'f': 'tweets',
            'q': config.get('query', 'geopolitics'),
            'limit': min(config.get('limit', 30), 50)  # Limiter pour éviter le blocage
        }
        
        # Paramètres optionnels
        if config.get('lang'):
            params['lang'] = config['lang']
        if config.get('since'):
            params['since'] = config['since']
        
        logger.debug(f"[WEB] Requête Nitter: {url} avec params: {params}")

        headers = self._get_headers()

        # Router via Tor si disponible (rotation IP, moins de bans)
        tor_session = self._get_tor_session()
        if tor_session:
            tor_session.headers.update(headers)
            response = tor_session.get(url, params=params, timeout=self.scraping_config['timeout'])
        else:
            response = requests.get(url, params=params, headers=headers, timeout=self.scraping_config['timeout'])
        response.raise_for_status()
        
        # Vérifier si on est bloqué (captcha, page d'erreur)
        if any(indicator in response.text.lower() for indicator in ['captcha', 'error', 'blocked', 'rate limit']):
            raise Exception("Instance bloquée ou avec CAPTCHA")
        
        return self._parse_nitter_html(response.text, source, instance)
    
    def _parse_nitter_html(self, html: str, source: Dict[str, Any], instance: str) -> List[Dict[str, Any]]:
        """Parse le HTML de Nitter"""
        soup = BeautifulSoup(html, 'html.parser')
        posts = []
        
        # Chercher les tweets dans différents sélecteurs possibles
        tweet_selectors = [
            '.main-tweet', '.tweet', '[data-testid="tweet"]', 
            '.timeline-item', '.main-timeline .tweet'
        ]
        
        tweets_found = False
        for selector in tweet_selectors:
            tweets = soup.select(selector)
            if tweets:
                tweets_found = True
                logger.info(f"Found {len(tweets)} tweets with selector: {selector}")
                break
        
        if not tweets_found:
            logger.warning("[WARN] No tweets found in Nitter response")
            return []
        
        for i, tweet in enumerate(tweets[:30]):  # Limite à 30 tweets
            try:
                post = self._extract_tweet_data(tweet, source, i, instance)
                if post:
                    posts.append(post)
            except Exception as e:
                logger.debug(f"Error parsing tweet {i}: {e}")
                continue
        
        return posts
    
    def _extract_tweet_data(self, tweet_element, source: Dict[str, Any], index: int, instance: str) -> Optional[Dict[str, Any]]:
        """Extrait les données d'un tweet"""
        try:
            # Titre/Contenu
            content_selectors = [
                '.tweet-content', '.tweet-text', '.main-tweet .tweet-content',
                '[data-testid="tweetText"]', '.timeline-item .tweet-content'
            ]
            
            content = ""
            for selector in content_selectors:
                element = tweet_element.select_one(selector)
                if element:
                    content = element.get_text(strip=True)
                    break
            
            if not content:
                return None
            
            # Date
            date_selectors = [
                '.tweet-date a', '.tweet-date', 'time', '.tweet-published'
            ]
            
            pub_date = datetime.now()
            for selector in date_selectors:
                element = tweet_element.select_one(selector)
                if element:
                    date_text = element.get('datetime') or element.get('title') or element.get_text(strip=True)
                    if date_text:
                        try:
                            pub_date = self._parse_date(date_text)
                            break
                        except:
                            continue
            
            # Auteur
            author_selectors = [
                '.tweet-header .username', '.tweet-header .display-name',
                '[data-testid="User-Name"]', '.tweet .username'
            ]
            
            author = "unknown"
            for selector in author_selectors:
                element = tweet_element.select_one(selector)
                if element:
                    author = element.get_text(strip=True)
                    break
            
            # URL du tweet
            link_selectors = ['.tweet-date a', 'a[href*="/status/"]']
            link = ""
            for selector in link_selectors:
                element = tweet_element.select_one(selector)
                if element:
                    href = element.get('href', '')
                    if href:
                        link = f"{instance}{href}" if not href.startswith('http') else href
                        break
            
            # Métriques d'engagement
            engagement = self._extract_engagement(tweet_element)
            
            return {
                'id': link or f"nitter_{int(pub_date.timestamp())}_{index}",
                'title': content[:100] + '...' if len(content) > 100 else content,
                'content': content,
                'link': link,
                'pub_date': pub_date,
                'source': source['name'],
                'source_type': 'nitter',
                'author': author,
                'engagement': engagement
            }
            
        except Exception as e:
            logger.debug(f"Error extracting tweet data: {e}")
            return None
    
    def _parse_date(self, date_text: str) -> datetime:
        """Date d'un texte libre écrit par un site (Nitter, sources multilingues), en UTC.

        Lecture dans article_dates.py : relatifs (« il y a 3 heures », « vor 3 Stunden »,
        « 3 часа назад », « 3小时前 »), mois en toutes lettres (FR/EN/ES/IT/DE/PT/RU/UK),
        2026年10月4日, jour/mois ou mois/jour tranché par la vraisemblance. Un texte illisible
        ou une date future/absurde donne l'heure courante, jamais une date inventée dans le futur.
        """
        pub_date, fix = coerce_pub_date(date_text)
        if fix:
            logger.warning(f"[DATE] '{date_text}' non retenue ({fix}) : heure courante utilisée")
        return pub_date.replace(tzinfo=timezone.utc)

    def _extract_engagement(self, tweet_element) -> Dict[str, Any]:
        """Extrait les métriques d'engagement"""
        engagement = {'likes': 0, 'retweets': 0, 'comments': 0}
        
        # Compter les icônes/emojis
        tweet_text = tweet_element.get_text()
        engagement['likes'] = len(re.findall(r'❤|[THUMBS_UP]|like', tweet_text, re.IGNORECASE))
        engagement['retweets'] = len(re.findall(r'🔁|↻|RT', tweet_text, re.IGNORECASE))
        engagement['comments'] = len(re.findall(r'[CHAT]|comment', tweet_text, re.IGNORECASE))
        
        return engagement
    
    def _fetch_reddit_comments(
        self,
        post_id: str,
        subreddit: str,
        source_name: str,
        max_comments: int = 20,
        max_replies: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Récupère les top commentaires d'un post Reddit (triés par score)
        + leurs replies imbriquées.
        API: GET /r/{sub}/comments/{id}.json?sort=top&limit=N
        """
        url = f"https://www.reddit.com/r/{subreddit}/comments/{post_id}.json"
        headers = {'User-Agent': 'GEOPOLIS:analytics:v1.0 (by /u/geopolis_app)'}
        posts = []
        try:
            resp = requests.get(url, params={'sort': 'top', 'limit': max_comments, 'depth': 2},
                                headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            # data[1] = comment listing, data[0] = post listing
            if len(data) < 2:
                return []
            comment_listing = data[1].get('data', {}).get('children', [])

            for child in comment_listing:
                if child.get('kind') != 't1':   # t1 = comment
                    continue
                cd = child.get('data', {})
                body = (cd.get('body') or '').strip()
                if not body or body == '[deleted]' or body == '[removed]':
                    continue

                comment_id = cd.get('id', '')
                comment_post = {
                    'id': f"reddit_c_{comment_id}",
                    'title': body[:100] + ('…' if len(body) > 100 else ''),
                    'content': body,
                    'link': f"https://www.reddit.com{cd.get('permalink', '')}",
                    'pub_date': datetime.fromtimestamp(cd.get('created_utc', 0), tz=timezone.utc),
                    'source': source_name,
                    'source_type': 'reddit',
                    'author': cd.get('author', 'unknown'),
                    'engagement': {
                        'upvotes': cd.get('ups', 0),
                        'comments': cd.get('replies_count', 0),
                        'ratio': 1.0,
                        'is_comment': True,
                        'parent_post_id': post_id
                    }
                }
                posts.append(comment_post)

                # Replies imbriquées
                replies_data = cd.get('replies')
                if replies_data and isinstance(replies_data, dict):
                    reply_children = replies_data.get('data', {}).get('children', [])
                    for r_child in reply_children[:max_replies]:
                        if r_child.get('kind') != 't1':
                            continue
                        rd = r_child.get('data', {})
                        r_body = (rd.get('body') or '').strip()
                        if not r_body or r_body in ('[deleted]', '[removed]'):
                            continue
                        posts.append({
                            'id': f"reddit_c_{rd.get('id', '')}",
                            'title': r_body[:100] + ('…' if len(r_body) > 100 else ''),
                            'content': r_body,
                            'link': f"https://www.reddit.com{rd.get('permalink', '')}",
                            'pub_date': datetime.fromtimestamp(rd.get('created_utc', 0), tz=timezone.utc),
                            'source': source_name,
                            'source_type': 'reddit',
                            'author': rd.get('author', 'unknown'),
                            'engagement': {
                                'upvotes': rd.get('ups', 0),
                                'comments': 0,
                                'ratio': 1.0,
                                'is_comment': True,
                                'is_reply': True,
                                'parent_comment_id': comment_id
                            }
                        })

        except Exception as e:
            logger.warning(f"[WARN] Reddit comments {post_id}: {e}")
        return posts

    # ── Tor proxy (Reddit direct + Nitter durci) ────────────────────────

    def _get_tor_session(self) -> Optional[requests.Session]:
        """
        Retourne une requests.Session routée via Tor SOCKS5.
        Retourne None si Tor est indisponible (fallback Redlib).
        """
        if self._tor_available is False:
            return None

        try:
            session = requests.Session()
            session.proxies = {
                'http': self._tor_proxy,
                'https': self._tor_proxy,
            }
            session.headers.update({
                'User-Agent': random.choice(self.scraping_config['user_agents']),
                'Accept': 'application/json',
            })

            # Test de connectivité au premier appel
            if self._tor_available is None:
                resp = session.get('https://check.torproject.org/api/ip', timeout=10)
                if resp.status_code == 200:
                    tor_ip = resp.json().get('IP', '?')
                    self._tor_available = True
                    logger.info(f"[TOR] Connecté — IP: {tor_ip}")
                else:
                    self._tor_available = False
                    logger.warning("[TOR] check.torproject.org non accessible — fallback Redlib")
                    return None

            return session

        except Exception as e:
            self._tor_available = False
            logger.warning(f"[TOR] Indisponible ({e}) — fallback Redlib")
            return None

    # ── Reddit via Tor / Redlib (fallback) ─────────────────────────────

    def _get_redlib_instance(self) -> str:
        """Sélectionne la meilleure instance Redlib (même logique que Nitter)."""
        available = [i for i in self.redlib_instances if i not in self.redlib_blacklisted]
        if not available:
            self.redlib_blacklisted.clear()
            available = self.redlib_instances.copy()
        available.sort(key=lambda i: (
            self.redlib_stats.get(i, {}).get('errors', 0),
            -(self.redlib_stats.get(i, {}).get('success', 0))
        ))
        return available[0]

    def _fetch_from_redlib(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des posts Reddit.
        Priorité : Tor → old.reddit.com (JSON natif, sans OAuth)
        Fallback : instances Redlib (si Tor indisponible)
        """
        config = source.get('config', {})
        subreddit = config.get('subreddit', 'worldnews')
        limit = config.get('limit', 50)
        sort = config.get('sort', 'hot')
        max_retries = self.scraping_config.get('max_retries', 3)

        # Tenter Tor → old.reddit.com en priorité
        tor_session = self._get_tor_session()
        if tor_session:
            tor_posts = self._fetch_reddit_via_tor(tor_session, source)
            if tor_posts:
                return tor_posts
            logger.warning(f"[REDDIT] Tor echoue pour r/{subreddit} — Redlib desactive (toutes instances 403)")

        # Redlib desactive — toutes les instances retournent 403 (2026-07-30)
        # Reactiver quand les instances Redlib seront de nouveau operationnelles
        return []

        # Fallback Redlib (instances proxy) — DESACTIVE
        for attempt in range(max_retries):
            instance = self._get_redlib_instance()
            try:
                url = f"{instance}/r/{subreddit}/{sort}.json"
                headers = {
                    'User-Agent': random.choice(self.scraping_config['user_agents']),
                    'Accept': 'application/json',
                }
                resp = requests.get(url, params={'limit': limit, 'raw_json': 1},
                                    headers=headers, timeout=20)

                if resp.status_code in (403, 429, 502, 503):
                    logger.warning(f"[REDLIB] {resp.status_code} on {instance}")
                    self.redlib_blacklisted.add(instance)
                    if resp.status_code == 429:
                        time.sleep(2)
                    continue

                resp.raise_for_status()
                data = resp.json()
                posts = self._parse_reddit_listing(data, source)
                all_posts = self._fetch_comments_for_top_posts(posts, subreddit, source, instance=instance)
                logger.info(f"[OK] Redlib r/{subreddit}: {len(posts)} posts + {len(all_posts)-len(posts)} commentaires")
                return all_posts

            except Exception as e:
                self.redlib_blacklisted.add(instance)
                logger.warning(f"[REDLIB] {instance} erreur ({e}), tentative {attempt+1}/{max_retries}")
                if attempt < max_retries - 1:
                    time.sleep(self.scraping_config.get('retry_delay', 2) * (attempt + 1))

        logger.error(f"[ERROR] Reddit r/{subreddit}: échec (Tor + Redlib)")
        return []

    def _fetch_reddit_via_tor(self, session: requests.Session, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Fetch Reddit via Tor → old.reddit.com (JSON natif)."""
        config = source.get('config', {})
        subreddit = config.get('subreddit', 'worldnews')
        limit = config.get('limit', 50)
        sort = config.get('sort', 'hot')

        url = f"https://old.reddit.com/r/{subreddit}/{sort}.json"
        try:
            resp = session.get(url, params={'limit': limit, 'raw_json': 1}, timeout=20)
            if resp.status_code == 429:
                retry_after = int(resp.headers.get('Retry-After', 5))
                logger.warning(f"[TOR/REDDIT] 429 r/{subreddit} — retry after {retry_after}s")
                time.sleep(min(retry_after, 10))
                resp = session.get(url, params={'limit': limit, 'raw_json': 1}, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.warning(f"[TOR/REDDIT] r/{subreddit} erreur: {e}")
            return []

        posts = self._parse_reddit_listing(data, source)
        all_posts = self._fetch_comments_for_top_posts(posts, subreddit, source, tor_session=session)
        logger.info(f"[OK] TOR/Reddit r/{subreddit}: {len(posts)} posts + {len(all_posts)-len(posts)} commentaires")
        return all_posts

    def _parse_reddit_listing(self, data: Dict, source: Dict) -> List[Dict[str, Any]]:
        """Parse un listing Reddit JSON (commun Tor et Redlib)."""
        config = source.get('config', {})
        posts = []
        for child in data.get('data', {}).get('children', []):
            post_data = child.get('data', {})
            post = {
                'id': f"reddit_{post_data.get('id', '')}",
                'title': post_data.get('title', ''),
                'content': post_data.get('selftext', post_data.get('title', '')),
                'link': f"https://www.reddit.com{post_data.get('permalink', '')}",
                'pub_date': datetime.fromtimestamp(post_data.get('created_utc', 0), tz=timezone.utc),
                'source': source['name'],
                'source_type': 'reddit',
                'author': post_data.get('author', 'unknown'),
                'engagement': {
                    'upvotes': post_data.get('ups', 0),
                    'comments': post_data.get('num_comments', 0),
                    'ratio': post_data.get('upvote_ratio', 0)
                }
            }
            filter_lang = config.get('filter_language')
            if filter_lang:
                text_to_check = f"{post['title']} {post['content']}"
                if not self._detect_language(text_to_check, filter_lang):
                    continue
            posts.append(post)
        return posts

    def _fetch_comments_for_top_posts(
        self, posts: List[Dict], subreddit: str, source: Dict,
        tor_session: Optional[requests.Session] = None, instance: str = None
    ) -> List[Dict[str, Any]]:
        """Fetch les commentaires des top posts (par upvotes). Tor ou Redlib."""
        config = source.get('config', {})
        top_n = config.get('top_posts_for_comments', 5)
        max_comments = config.get('max_comments_per_post', 20)
        max_replies = config.get('max_replies_per_comment', 5)

        all_posts = list(posts)
        if not posts:
            return all_posts

        top_posts = sorted(posts, key=lambda p: p['engagement'].get('upvotes', 0), reverse=True)[:top_n]
        via = 'Tor' if tor_session else instance
        logger.info(f"[REDDIT] Fetch commentaires pour {len(top_posts)} top posts (r/{subreddit}) via {via}")

        for p in top_posts:
            raw_id = p['id'].replace('reddit_', '')
            comments = self._fetch_redlib_comments(
                post_id=raw_id,
                subreddit=subreddit,
                source_name=source['name'],
                tor_session=tor_session,
                instance=instance,
                max_comments=max_comments,
                max_replies=max_replies
            )
            all_posts.extend(comments)
            time.sleep(2.0 if tor_session else 1.5)

        return all_posts

    def _fetch_redlib_comments(
        self,
        post_id: str,
        subreddit: str,
        source_name: str,
        tor_session: Optional[requests.Session] = None,
        instance: str = None,
        max_comments: int = 20,
        max_replies: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Récupère les commentaires d'un post.
        Tor → old.reddit.com ou Redlib instance.
        """
        if tor_session:
            url = f"https://old.reddit.com/r/{subreddit}/comments/{post_id}.json"
            session = tor_session
        elif instance:
            url = f"{instance}/r/{subreddit}/comments/{post_id}.json"
            session = requests.Session()
            session.headers.update({
                'User-Agent': random.choice(self.scraping_config['user_agents']),
                'Accept': 'application/json',
            })
        else:
            return []

        posts = []
        try:
            resp = session.get(url, params={'sort': 'top', 'limit': max_comments, 'depth': 2},
                               timeout=15)
            resp.raise_for_status()
            data = resp.json()

            if len(data) < 2:
                return []
            comment_listing = data[1].get('data', {}).get('children', [])

            for child in comment_listing:
                if child.get('kind') != 't1':
                    continue
                cd = child.get('data', {})
                body = (cd.get('body') or '').strip()
                if not body or body in ('[deleted]', '[removed]'):
                    continue

                comment_id = cd.get('id', '')
                posts.append({
                    'id': f"reddit_c_{comment_id}",
                    'title': body[:100] + ('…' if len(body) > 100 else ''),
                    'content': body,
                    'link': f"https://www.reddit.com{cd.get('permalink', '')}",
                    'pub_date': datetime.fromtimestamp(cd.get('created_utc', 0), tz=timezone.utc),
                    'source': source_name,
                    'source_type': 'reddit',
                    'author': cd.get('author', 'unknown'),
                    'engagement': {
                        'upvotes': cd.get('ups', 0),
                        'comments': cd.get('replies_count', 0),
                        'ratio': 1.0,
                        'is_comment': True,
                        'parent_post_id': post_id
                    }
                })

                # Replies imbriquées
                replies_data = cd.get('replies')
                if replies_data and isinstance(replies_data, dict):
                    reply_children = replies_data.get('data', {}).get('children', [])
                    for r_child in reply_children[:max_replies]:
                        if r_child.get('kind') != 't1':
                            continue
                        rd = r_child.get('data', {})
                        r_body = (rd.get('body') or '').strip()
                        if not r_body or r_body in ('[deleted]', '[removed]'):
                            continue
                        posts.append({
                            'id': f"reddit_c_{rd.get('id', '')}",
                            'title': r_body[:100] + ('…' if len(r_body) > 100 else ''),
                            'content': r_body,
                            'link': f"https://www.reddit.com{rd.get('permalink', '')}",
                            'pub_date': datetime.fromtimestamp(rd.get('created_utc', 0), tz=timezone.utc),
                            'source': source_name,
                            'source_type': 'reddit',
                            'author': rd.get('author', 'unknown'),
                            'engagement': {
                                'upvotes': rd.get('ups', 0),
                                'comments': 0,
                                'ratio': 1.0,
                                'is_comment': True,
                                'is_reply': True,
                                'parent_comment_id': comment_id
                            }
                        })

        except Exception as e:
            logger.warning(f"[WARN] Redlib comments {post_id}: {e}")
        return posts

    # ── Reddit OAuth (legacy) ──────────────────────────────────────────────

    def _get_reddit_session(self) -> requests.Session:
        """
        Retourne une session Reddit authentifiée (OAuth2 client_credentials).
        Si REDDIT_CLIENT_ID/SECRET non configurés, retourne une session simple.
        Token mis en cache (durée = 1h, Reddit en donne pour 2h).
        """
        session = requests.Session()
        ua = 'GEOPOLIS:analytics:v2.0 (by /u/geopolis_app)'
        session.headers.update({
            'User-Agent': ua,
            'Accept': 'application/json',
        })

        if not self._reddit_client_id or not self._reddit_client_secret:
            return session  # Pas d'OAuth — fallback non-authentifié

        now = time.time()
        if self._reddit_token and now < self._reddit_token_expires:
            session.headers['Authorization'] = f'Bearer {self._reddit_token}'
            return session

        try:
            auth_resp = requests.post(
                'https://www.reddit.com/api/v1/access_token',
                auth=(self._reddit_client_id, self._reddit_client_secret),
                data={'grant_type': 'client_credentials'},
                headers={'User-Agent': ua},
                timeout=10
            )
            auth_resp.raise_for_status()
            token_data = auth_resp.json()
            self._reddit_token = token_data['access_token']
            self._reddit_token_expires = now + 3600  # cache 1h
            session.headers['Authorization'] = f'Bearer {self._reddit_token}'
            logger.info("[REDDIT] OAuth token obtenu — requêtes via oauth.reddit.com")
        except Exception as e:
            logger.warning(f"[REDDIT] OAuth échoué ({e}) — fallback non-authentifié")

        return session

    def _fetch_from_reddit(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des données depuis Reddit.
        Utilise OAuth (oauth.reddit.com) si REDDIT_CLIENT_ID/SECRET configurés.
        """
        try:
            config = source.get('config', {})
            url = config.get('url', 'https://www.reddit.com/r/worldnews')
            limit = config.get('limit', 50)
            sort = config.get('sort', 'hot')

            session = self._get_reddit_session()

            # Si authentifié, utiliser oauth.reddit.com
            if 'Authorization' in session.headers:
                reddit_url = url.replace('https://www.reddit.com', 'https://oauth.reddit.com')
                reddit_url = f"{reddit_url}/{sort}.json?limit={limit}&raw_json=1"
            else:
                reddit_url = f"{url}/{sort}.json?limit={limit}&raw_json=1"

            response = session.get(reddit_url, timeout=20)
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 60))
                logger.warning(f"[REDDIT] Rate limited — retry after {retry_after}s")
                return []
            if response.status_code == 403:
                logger.warning(f"[REDDIT] 403 Blocked: {url} — OAuth requis (REDDIT_CLIENT_ID/SECRET)")
                return []
            response.raise_for_status()
            
            data = response.json()
            posts = []
            filtered_count = 0

            for child in data.get('data', {}).get('children', []):
                post_data = child.get('data', {})
                
                post = {
                    'id': f"reddit_{post_data.get('id', '')}",
                    'title': post_data.get('title', ''),
                    'content': post_data.get('selftext', post_data.get('title', '')),
                    'link': f"https://www.reddit.com{post_data.get('permalink', '')}",
                    'pub_date': datetime.fromtimestamp(post_data.get('created_utc', 0), tz=timezone.utc),
                    'source': source['name'],
                    'source_type': 'reddit',
                    'author': post_data.get('author', 'unknown'),
                    'engagement': {
                        'upvotes': post_data.get('ups', 0),
                        'comments': post_data.get('num_comments', 0),
                        'ratio': post_data.get('upvote_ratio', 0)
                    }
                }

                # Filtrer par langue si configuré
                filter_lang = config.get('filter_language')
                if filter_lang:
                    # Combiner titre et contenu pour la détection
                    text_to_check = f"{post['title']} {post['content']}"
                    if self._detect_language(text_to_check, filter_lang):
                        posts.append(post)
                    else:
                        filtered_count += 1
                        continue  # Post ignoré car pas dans la langue cible
                else:
                    posts.append(post)
            
            if filtered_count > 0:
                logger.info(f"[OK] Reddit fetch success: {len(posts)} posts (langue filtrée: {filtered_count} ignorés)")
            else:
                logger.info(f"[OK] Reddit fetch success: {len(posts)} posts")

            # Récupérer les commentaires des top posts par upvotes
            all_posts = list(posts)  # posts = les posts déjà collectés
            top_posts_for_comments = config.get('top_posts_for_comments', 5)
            max_comments = config.get('max_comments_per_post', 20)
            max_replies = config.get('max_replies_per_comment', 5)

            # Extraire le subreddit depuis l'URL (ex: https://www.reddit.com/r/france → france)
            sub_match = re.search(r'/r/([^/]+)', config.get('url', ''))
            subreddit = sub_match.group(1) if sub_match else None

            if subreddit and posts:
                top_posts = sorted(posts, key=lambda p: p['engagement'].get('upvotes', 0), reverse=True)
                top_posts = top_posts[:top_posts_for_comments]
                logger.info(f"[REDDIT] Fetch commentaires pour {len(top_posts)} top posts (/{subreddit}/)")
                for p in top_posts:
                    raw_id = p['id'].replace('reddit_', '')
                    comments = self._fetch_reddit_comments(
                        post_id=raw_id,
                        subreddit=subreddit,
                        source_name=source['name'],
                        max_comments=max_comments,
                        max_replies=max_replies
                    )
                    all_posts.extend(comments)
                    time.sleep(1.0)  # Respecter le rate limit Reddit

            logger.info(f"[OK] Reddit: {len(posts)} posts + {len(all_posts)-len(posts)} commentaires/replies")
            return all_posts

        except Exception as e:
            logger.error(f"[ERROR] Reddit fetch error: {e}")
            return []

    def _fetch_from_mastodon(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des posts depuis Mastodon via l'API publique (sans authentification)
        Endpoint: {instance}/api/v1/timelines/tag/{hashtag}
        Si use_theme_keywords=True, les hashtags sont construits dynamiquement depuis la table themes.
        """
        from bs4 import BeautifulSoup as _BS
        config = source.get('config', {})
        instance = config.get('instance', 'https://mastodon.social').rstrip('/')
        hashtags = list(config.get('hashtags', ['geopolitique']))
        limit = config.get('limit', 40)

        # Couplage dynamique avec les thématiques configurées
        if config.get('use_theme_keywords', False):
            max_ht = config.get('max_hashtags', 6)
            try:
                theme_kws = self._get_theme_keywords()
                # Convertir en hashtags valides : minuscules, sans espaces ni caractères spéciaux
                dynamic_ht = []
                for kw in theme_kws[:max_ht * 3]:  # Prendre plus pour filtrer
                    ht = re.sub(r'[^a-z0-9_]', '', kw.lower().replace(' ', '_').replace('-', '_'))
                    if ht and len(ht) >= 3 and ht not in hashtags:
                        dynamic_ht.append(ht)
                    if len(dynamic_ht) >= max_ht:
                        break
                if dynamic_ht:
                    hashtags = dynamic_ht
                    logger.info(f"[THEMES] Mastodon hashtags dynamiques: {hashtags}")
            except Exception as dyn_err:
                logger.warning(f"[WARN] Mastodon hashtags dynamiques: {dyn_err}")

            # Enrichissement PM : ajouter 2 noms de personnalités comme hashtags
            try:
                pm_names = self._get_pm_keywords()
                if pm_names:
                    pm_sample = random.sample(pm_names, min(2, len(pm_names)))
                    for name in pm_sample:
                        ht = re.sub(r'[^a-z0-9_]', '', name.lower().replace(' ', ''))
                        if ht and len(ht) >= 4 and ht not in hashtags:
                            hashtags.append(ht)
                    logger.info(f"[PM] Mastodon enrichi avec personnalités")
            except Exception:
                pass

        all_posts = []
        seen_ids = set()

        for tag in hashtags[:6]:  # Max 6 hashtags par source
            try:
                response = requests.get(
                    f'{instance}/api/v1/timelines/tag/{tag}',
                    params={'limit': min(limit, 40)},
                    headers={'User-Agent': 'GEOPOLIS:analytics:v1.0'},
                    timeout=10
                )
                response.raise_for_status()
                statuses = response.json()

                for status in (statuses if isinstance(statuses, list) else []):
                    sid = f"mastodon_{status.get('id', '')}"
                    if sid in seen_ids:
                        continue
                    seen_ids.add(sid)

                    # Nettoyer le HTML du contenu
                    raw_content = status.get('content', '')
                    try:
                        text = _BS(raw_content, 'html.parser').get_text(separator=' ').strip()
                    except Exception:
                        text = raw_content

                    if not text or len(text) < 10:
                        continue

                    account = status.get('account', {})
                    created_at = status.get('created_at', '')
                    try:
                        pub_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    except Exception:
                        pub_date = datetime.now(timezone.utc)

                    all_posts.append({
                        'id': sid,
                        'title': text[:100] + '...' if len(text) > 100 else text,
                        'content': text,
                        'link': status.get('url', ''),
                        'pub_date': pub_date,
                        'source': source['name'],
                        'source_type': 'mastodon',
                        'author': account.get('display_name') or account.get('username', 'unknown'),
                        'engagement': {
                            'likes':    status.get('favourites_count', 0),
                            'reposts':  status.get('reblogs_count', 0),
                            'comments': status.get('replies_count', 0)
                        }
                    })

                time.sleep(0.2)

            except Exception as e:
                logger.warning(f"[WARN] Mastodon #{tag}: {e}")
                continue

        logger.info(f"[OK] Mastodon: {len(all_posts)} posts récupérés pour {source['name']}")
        return all_posts

    def _fetch_from_reddit_search(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Recherche Reddit par mots-clés thématiques (endpoint /search.json).
        Utilisé quand use_theme_keywords=True pour coller aux thèmes configurés.
        """
        config = source.get('config', {})
        sort = config.get('sort', 'hot')
        time_filter = config.get('time', 'day')
        limit_per_kw = config.get('limit_per_keyword', 15)
        max_keywords = config.get('max_keywords', 5)

        session = self._get_reddit_session()
        use_oauth = 'Authorization' in session.headers

        # Récupérer les mots-clés depuis les thèmes DB
        keywords = []
        if config.get('use_theme_keywords', False):
            try:
                keywords = self._get_theme_keywords()[:max_keywords]
            except Exception:
                pass
        if not keywords:
            keywords = ['geopolitics', 'international relations', 'diplomacy']

        # Enrichissement PM : ajouter des noms de personnalités politiques
        # pour améliorer la couverture du Politico-meter
        # (max 3 noms pour ne pas saturer le quota, rotation aléatoire)
        try:
            pm_names = self._get_pm_keywords()
            if pm_names:
                pm_sample = random.sample(pm_names, min(3, len(pm_names)))
                keywords.extend(pm_sample)
                logger.info(f"[PM] +{len(pm_sample)} personnalités ajoutées à la recherche Reddit")
        except Exception:
            pass

        all_posts = []
        seen_ids = set()

        # Tor session pour fallback non-OAuth
        tor_session = None if use_oauth else self._get_tor_session()

        for kw in keywords:
            try:
                if use_oauth:
                    base = 'https://oauth.reddit.com'
                    req_session = session
                elif tor_session:
                    # Tor → old.reddit.com (JSON natif)
                    base = 'https://old.reddit.com'
                    req_session = tor_session
                else:
                    # Fallback Redlib (peut 403)
                    base = self._get_redlib_instance()
                    req_session = requests.Session()
                    req_session.headers.update({
                        'User-Agent': random.choice(self.scraping_config['user_agents']),
                        'Accept': 'application/json',
                    })
                url = (f"{base}/search.json"
                       f"?q={requests.utils.quote(kw)}&sort={sort}&t={time_filter}&limit={limit_per_kw}")
                resp = req_session.get(url, timeout=12)
                if resp.status_code == 403:
                    logger.warning(f"[REDDIT] Search 403 pour '{kw}' — instance bloquée")
                    continue
                resp.raise_for_status()
                data = resp.json()

                for child in data.get('data', {}).get('children', []):
                    pd = child.get('data', {})
                    pid = f"reddit_{pd.get('id', '')}"
                    if pid in seen_ids or not pd.get('id'):
                        continue
                    seen_ids.add(pid)

                    all_posts.append({
                        'id': pid,
                        'title': pd.get('title', ''),
                        'content': pd.get('selftext', pd.get('title', ''))[:500],
                        'link': f"https://www.reddit.com{pd.get('permalink', '')}",
                        'pub_date': datetime.fromtimestamp(pd.get('created_utc', 0), tz=timezone.utc),
                        'source': source['name'],
                        'source_type': 'reddit',
                        'author': pd.get('author', 'unknown'),
                        'engagement': {
                            'upvotes': pd.get('ups', 0),
                            'comments': pd.get('num_comments', 0),
                            'ratio': pd.get('upvote_ratio', 0)
                        },
                        '_matched_keyword': kw
                    })
                time.sleep(0.5)  # Respecter le rate limit Reddit
            except Exception as kw_err:
                logger.warning(f"[WARN] Reddit search '{kw}': {kw_err}")
                continue

        logger.info(f"[OK] Reddit search thématique: {len(all_posts)} posts ({len(keywords)} mots-clés)")

        # Récupérer les commentaires des top posts (meilleur score global)
        top_posts_for_comments = config.get('top_posts_for_comments', 3)
        max_comments = config.get('max_comments_per_post', 15)
        max_replies = config.get('max_replies_per_comment', 3)

        top_posts = sorted(all_posts, key=lambda p: p['engagement'].get('upvotes', 0), reverse=True)
        top_posts = top_posts[:top_posts_for_comments]

        comment_posts = []
        for p in top_posts:
            # Extraire subreddit depuis le lien du post
            sub_match = re.search(r'/r/([^/]+)/', p.get('link', ''))
            if not sub_match:
                continue
            subreddit = sub_match.group(1)
            raw_id = p['id'].replace('reddit_', '')
            if use_oauth:
                comments = self._fetch_reddit_comments(
                    post_id=raw_id,
                    subreddit=subreddit,
                    source_name=source['name'],
                    max_comments=max_comments,
                    max_replies=max_replies
                )
            else:
                comments = self._fetch_redlib_comments(
                    post_id=raw_id,
                    subreddit=subreddit,
                    source_name=source['name'],
                    tor_session=tor_session,
                    instance=None if tor_session else self._get_redlib_instance(),
                    max_comments=max_comments,
                    max_replies=max_replies
                )
            comment_posts.extend(comments)
            time.sleep(1.0)

        if comment_posts:
            logger.info(f"[REDDIT] Search: +{len(comment_posts)} commentaires/replies pour top posts")
            all_posts.extend(comment_posts)

        return all_posts

    def _fetch_from_rss_institutional(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Collecte depuis un flux RSS institutionnel (think tanks, médias stratégiques).
        Utilise feedparser si disponible, sinon requests + xml.etree.
        """
        config = source.get('config', {})
        url = config.get('url', '')
        limit = config.get('limit', 15)
        category = config.get('category', 'thinktank')

        if not url:
            return []

        try:
            import feedparser
            resp = requests.get(url, timeout=15, headers={'User-Agent': 'GEOPOLIS:analytics:v1.0'})
            feed = feedparser.parse(resp.content)
            entries = feed.entries[:limit]
        except (ImportError, requests.exceptions.RequestException) as feed_err:
            # Fallback minimaliste via requests + xml.etree
            try:
                resp = requests.get(url, timeout=12, headers={'User-Agent': 'GEOPOLIS:analytics:v1.0'})
                resp.raise_for_status()
                from xml.etree import ElementTree as ET
                root = ET.fromstring(resp.content)
                raw_items = root.findall('.//item') or root.findall('.//{http://www.w3.org/2005/Atom}entry')

                class _E(dict):
                    def get(self, k, d=None): return super().get(k, d)

                entries = []
                for item in raw_items[:limit]:
                    e = _E()
                    for child in item:
                        tag = child.tag.split('}')[-1]
                        e[tag] = child.text or ''
                    entries.append(e)
            except Exception as xml_err:
                logger.warning(f"[WARN] RSS fallback xml failed for {source['name']}: {xml_err}")
                return []

        posts = []
        for entry in entries:
            try:
                # Date : règle unique (article_dates.py) — y compris le texte brut que feedparser
                # ne sait pas lire (mois russes, 2026年10月4日…) et le repli XML
                pub_date, _fix = resolve_pub_date(entry)
                pub_date = pub_date.replace(tzinfo=timezone.utc)

                # Contenu
                content = ''
                for attr in ('summary', 'description'):
                    val = getattr(entry, attr, None) or (entry.get(attr, '') if isinstance(entry, dict) else '')
                    if val:
                        content = BeautifulSoup(val, 'html.parser').get_text(separator=' ').strip()
                        break
                if not content:
                    for clist in (getattr(entry, 'content', None) or []):
                        try:
                            content = BeautifulSoup(clist.value, 'html.parser').get_text(separator=' ').strip()
                            break
                        except Exception:
                            pass

                # Titre
                title = getattr(entry, 'title', None) or (entry.get('title', '') if isinstance(entry, dict) else '')

                # Lien
                link = getattr(entry, 'link', None) or (entry.get('link', '') if isinstance(entry, dict) else '')

                # Auteur
                author = (getattr(entry, 'author', None) or
                          (entry.get('author', '') if isinstance(entry, dict) else '') or
                          source['name'])

                # ID déterministe (stable_ids.py : le hash() de Python est salé à chaque démarrage de processus)
                raw_id = link or title or str(pub_date)
                post_id = rss_post_id(source['id'], raw_id)

                if not title and not content:
                    continue

                posts.append({
                    'id': post_id,
                    'title': (title or '')[:120],
                    'content': (content or '')[:500],
                    'link': link or '',
                    'pub_date': pub_date,
                    'source': source['name'],
                    'source_type': category,
                    'author': (author or source['name'])[:100],
                    'engagement': {'likes': 0, 'reposts': 0, 'comments': 0}
                })
            except Exception as entry_err:
                logger.debug(f"[DEBUG] RSS entry skip ({source['name']}): {entry_err}")
                continue

        logger.info(f"[OK] RSS institutional ({source['name']}): {len(posts)} articles")
        return posts

    def _get_bluesky_session(self) -> dict:
        """
        Authentification Bluesky via createSession.
        Retourne {'accessJwt': ..., 'did': ...} ou {} si non configuré.
        Token mis en cache (2h).
        """
        now = time.time()
        if hasattr(self, '_bsky_session') and self._bsky_session and now < self._bsky_token_expires:
            return self._bsky_session

        handle = os.getenv('BLUESKY_HANDLE', '')
        password = os.getenv('BLUESKY_APP_PASSWORD', '')
        if not handle or not password:
            return {}

        try:
            resp = requests.post(
                'https://bsky.social/xrpc/com.atproto.server.createSession',
                json={'identifier': handle, 'password': password},
                timeout=10
            )
            resp.raise_for_status()
            self._bsky_session = resp.json()
            self._bsky_token_expires = now + 7200  # 2h
            logger.info(f"[BLUESKY] Session créée pour {handle}")
            return self._bsky_session
        except Exception as e:
            logger.warning(f"[BLUESKY] Auth échouée: {e}")
            self._bsky_session = {}
            self._bsky_token_expires = 0
            return {}

    def _fetch_from_bluesky(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des posts depuis Bluesky via l'API AT Protocol.
        Utilise auth si BLUESKY_HANDLE/APP_PASSWORD configurés, sinon public API.
        """
        config = source.get('config', {})
        queries = config.get('queries', ['géopolitique'])
        limit = config.get('limit', 25)
        lang = config.get('lang')

        # Session auth si disponible
        bsky_session = self._get_bluesky_session()
        headers = {'Accept': 'application/json', 'User-Agent': 'GEOPOLIS/2.0'}
        if bsky_session.get('accessJwt'):
            headers['Authorization'] = f"Bearer {bsky_session['accessJwt']}"
            search_base = 'https://bsky.social/xrpc/app.bsky.feed.searchPosts'
        else:
            search_base = 'https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts'

        all_posts = []
        seen_ids = set()

        for query in queries[:4]:  # Max 4 requêtes par source
            try:
                params = {'q': query, 'limit': min(limit, 25), 'sort': 'latest'}
                if lang:
                    params['lang'] = lang

                response = requests.get(search_base, params=params, headers=headers, timeout=15)
                if response.status_code == 403 and not bsky_session.get('accessJwt'):
                    logger.warning(f"[BLUESKY] 403 pour '{query}' — auth requise (BLUESKY_HANDLE/APP_PASSWORD)")
                    continue
                if response.status_code != 200:
                    logger.warning(f"[BLUESKY] HTTP {response.status_code} pour '{query}': {response.text[:200]}")
                response.raise_for_status()

                data = response.json()
                posts_data = data.get('posts', [])

                for post_data in posts_data:
                    record = post_data.get('record', {})
                    author = post_data.get('author', {})
                    text = record.get('text', '')

                    if not text:
                        continue

                    uri = post_data.get('uri', '')
                    post_id = f"bluesky_{uri.split('/')[-1]}" if uri else f"bluesky_{len(all_posts)}"
                    if post_id in seen_ids:
                        continue
                    seen_ids.add(post_id)

                    # Date
                    created_at = record.get('createdAt', '')
                    try:
                        pub_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    except Exception:
                        pub_date = datetime.now(timezone.utc)

                    # URL web Bluesky
                    handle = author.get('handle', '')
                    rkey = uri.split('/')[-1] if uri else ''
                    link = f"https://bsky.app/profile/{handle}/post/{rkey}" if handle and rkey else ''

                    all_posts.append({
                        'id': post_id,
                        'title': text[:100] + '...' if len(text) > 100 else text,
                        'content': text,
                        'link': link,
                        'pub_date': pub_date,
                        'source': source['name'],
                        'source_type': 'bluesky',
                        'author': author.get('displayName') or author.get('handle', 'unknown'),
                        'engagement': {
                            'likes': post_data.get('likeCount', 0),
                            'reposts': post_data.get('repostCount', 0),
                            'comments': post_data.get('replyCount', 0)
                        }
                    })

                time.sleep(0.3)  # Respecter les rate limits

            except Exception as e:
                logger.warning(f"[WARN] Bluesky query '{query}': {e}")
                continue

        logger.info(f"[OK] Bluesky: {len(all_posts)} posts récupérés pour {source['name']}")
        return all_posts

    def _fetch_from_hackernews(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des stories depuis Hacker News via l'API Firebase publique.
        Filtre automatiquement les stories géopolitiques.
        """
        from hackernews_source import HackerNewsSource

        config = source.get('config', {})
        story_type = config.get('story_type', 'top')
        limit = config.get('limit', 30)

        try:
            hn = HackerNewsSource()
            # fetch() filtre déjà par pertinence géopolitique
            posts = hn.fetch(limit=limit, story_type=story_type)

            # Normaliser le format pour le dispatcher
            for post in posts:
                post['source'] = source['name']
                post['source_type'] = 'hackernews'

            logger.info(f"[OK] HackerNews ({story_type}): {len(posts)} stories récupérées")
            return posts

        except Exception as e:
            logger.error(f"[ERROR] HackerNews fetch error: {e}")
            return []

    def _fetch_from_telegram(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des messages depuis des canaux Telegram publics
        via scraping t.me/s/{channel} (preview HTML, zéro API).
        Utilise Tor si disponible pour anonymat.
        """
        config = source.get('config', {})
        channels = config.get('channels', [])
        limit = config.get('limit_per_channel', 20)

        session = self._get_tor_session()
        if not session:
            session = requests.Session()
            session.headers.update({
                'User-Agent': random.choice(self.scraping_config['user_agents']),
            })

        all_posts = []

        for channel_name in channels:
            try:
                url = f"https://t.me/s/{channel_name}"
                resp = session.get(url, timeout=15, allow_redirects=False)

                # 302 = preview désactivée pour ce canal
                if resp.status_code == 302:
                    logger.warning(f"[SKIP] Telegram @{channel_name}: preview désactivée (302)")
                    continue
                if resp.status_code != 200:
                    logger.warning(f"[SKIP] Telegram @{channel_name}: HTTP {resp.status_code}")
                    continue

                soup = BeautifulSoup(resp.text, 'html.parser')
                messages = soup.select('.tgme_widget_message[data-post]')

                ch_count = 0
                for msg_el in messages:
                    if ch_count >= limit:
                        break

                    data_post = msg_el.get('data-post', '')
                    # data-post = "ChannelName/12345"
                    post_id = data_post.split('/')[-1] if '/' in data_post else ''
                    if not post_id:
                        continue

                    # Texte du message
                    text_el = msg_el.select_one('.tgme_widget_message_text')
                    if not text_el:
                        continue
                    text = text_el.get_text(separator=' ', strip=True)
                    if not text or len(text) < 10:
                        continue

                    # Date
                    time_el = msg_el.select_one('time[datetime]')
                    if time_el:
                        dt_str = time_el.get('datetime', '')
                        try:
                            pub_date = datetime.fromisoformat(dt_str.replace('+00:00', '+00:00'))
                            if pub_date.tzinfo is None:
                                pub_date = pub_date.replace(tzinfo=timezone.utc)
                        except (ValueError, AttributeError):
                            pub_date = datetime.now(timezone.utc)
                    else:
                        pub_date = datetime.now(timezone.utc)

                    # Vues
                    views = 0
                    views_el = msg_el.select_one('.tgme_widget_message_views')
                    if views_el:
                        views = self._parse_tg_views(views_el.get_text(strip=True))

                    title = text[:100] + '...' if len(text) > 100 else text

                    all_posts.append({
                        'id': f"tg_{channel_name}_{post_id}",
                        'title': title,
                        'content': text,
                        'link': f"https://t.me/{channel_name}/{post_id}",
                        'pub_date': pub_date,
                        'source': source['name'],
                        'source_type': 'telegram',
                        'author': channel_name,
                        'engagement': {
                            'views': views,
                            'forwards': 0
                        }
                    })
                    ch_count += 1

                logger.debug(f"  Telegram @{channel_name}: {ch_count} messages")
                time.sleep(1.5)  # Rate limiting entre canaux

            except requests.exceptions.RequestException as e:
                logger.warning(f"[WARN] Telegram @{channel_name}: {e}")
                continue
            except Exception as e:
                logger.warning(f"[WARN] Telegram @{channel_name}: {e}")
                continue

        logger.info(f"[OK] Telegram: {len(all_posts)} messages récupérés depuis {len(channels)} canaux")
        return all_posts

    @staticmethod
    def _parse_tg_views(text: str) -> int:
        """Parse les vues Telegram (ex: '1.5K' → 1500, '2.3M' → 2300000)."""
        text = text.strip().upper()
        try:
            if text.endswith('K'):
                return int(float(text[:-1]) * 1000)
            elif text.endswith('M'):
                return int(float(text[:-1]) * 1000000)
            return int(text)
        except (ValueError, TypeError):
            return 0

    def _fetch_from_vkontakte(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des posts depuis VKontakte via l'API publique (wall.get).
        Nécessite VK_ACCESS_TOKEN dans .env (service token gratuit).
        Utilise Tor en fallback si accès direct échoue.
        """
        access_token = os.environ.get('VK_ACCESS_TOKEN', '')
        if not access_token:
            logger.warning("[SKIP] VK_ACCESS_TOKEN non configuré → VKontakte désactivé")
            return []

        config = source.get('config', {})
        groups = config.get('groups', [])
        count_per_group = config.get('count_per_group', 30)
        top_for_comments = config.get('top_posts_for_comments', 5)
        max_comments = config.get('max_comments_per_post', 20)

        VK_API_VERSION = '5.199'
        BASE_URL = 'https://api.vk.com/method'

        # Session : Tor en fallback
        session = requests.Session()
        session.headers.update({
            'User-Agent': random.choice(self.scraping_config['user_agents']),
            'Accept-Language': 'ru-RU,ru;q=0.9,en;q=0.5',
        })

        # Test accès direct, fallback Tor si blocage
        use_tor = False
        try:
            test_resp = session.get(f"{BASE_URL}/utils.getServerTime",
                                    params={'access_token': access_token, 'v': VK_API_VERSION},
                                    timeout=10)
            if test_resp.status_code != 200 or 'error' in test_resp.json():
                raise ConnectionError("VK direct access failed")
        except Exception:
            tor_session = self._get_tor_session()
            if tor_session:
                session = tor_session
                use_tor = True
                logger.info("[VK] Accès direct échoué → Tor activé")
            else:
                logger.warning("[SKIP] VK inaccessible (pas de Tor non plus)")
                return []

        all_posts = []

        for group_info in groups:
            group_id = group_info['id']
            group_name = group_info.get('name', str(abs(group_id)))

            try:
                # wall.get — récupère les derniers posts
                resp = session.get(f"{BASE_URL}/wall.get", params={
                    'owner_id': group_id,
                    'count': count_per_group,
                    'filter': 'owner',
                    'access_token': access_token,
                    'v': VK_API_VERSION,
                }, timeout=15)

                if resp.status_code != 200:
                    logger.warning(f"[WARN] VK {group_name}: HTTP {resp.status_code}")
                    continue

                data = resp.json()
                if 'error' in data:
                    err = data['error']
                    logger.warning(f"[WARN] VK {group_name}: {err.get('error_msg', err)}")
                    continue

                items = data.get('response', {}).get('items', [])
                if not items:
                    continue

                # Trier par engagement (likes + comments + reposts)
                for item in items:
                    likes = item.get('likes', {}).get('count', 0)
                    comments_cnt = item.get('comments', {}).get('count', 0)
                    reposts = item.get('reposts', {}).get('count', 0)
                    item['_engagement_score'] = likes + comments_cnt * 3 + reposts * 2

                items.sort(key=lambda x: x.get('_engagement_score', 0), reverse=True)

                # Traiter les posts
                for idx, item in enumerate(items):
                    text = item.get('text', '').strip()
                    if not text or len(text) < 15:
                        continue

                    post_id = item.get('id', 0)
                    pub_ts = item.get('date', 0)
                    try:
                        pub_date = datetime.fromtimestamp(pub_ts, tz=timezone.utc)
                    except (ValueError, OSError):
                        pub_date = datetime.now(timezone.utc)

                    likes = item.get('likes', {}).get('count', 0)
                    comments_cnt = item.get('comments', {}).get('count', 0)
                    reposts = item.get('reposts', {}).get('count', 0)
                    views = item.get('views', {}).get('count', 0)

                    title = text[:100] + '...' if len(text) > 100 else text

                    post_data = {
                        'id': f"vk_{abs(group_id)}_{post_id}",
                        'title': title,
                        'content': text,
                        'link': f"https://vk.com/wall{group_id}_{post_id}",
                        'pub_date': pub_date,
                        'source': source['name'],
                        'source_type': 'vkontakte',
                        'author': group_name,
                        'engagement': {
                            'likes': likes,
                            'comments': comments_cnt,
                            'reposts': reposts,
                            'views': views,
                        }
                    }

                    # Récupérer les commentaires pour les top posts
                    if idx < top_for_comments and comments_cnt > 0:
                        post_comments = self._fetch_vk_comments(
                            session, access_token, VK_API_VERSION,
                            group_id, post_id, max_comments, group_name
                        )
                        if post_comments:
                            all_posts.extend(post_comments)

                    all_posts.append(post_data)

                logger.debug(f"  VK {group_name}: {len(items)} posts traités")
                time.sleep(0.35)  # VK rate limit : 3 req/s

            except requests.exceptions.RequestException as e:
                logger.warning(f"[WARN] VK {group_name}: {e}")
                continue
            except Exception as e:
                logger.warning(f"[WARN] VK {group_name}: {e}")
                continue

        logger.info(f"[OK] VKontakte: {len(all_posts)} posts+commentaires depuis {len(groups)} groupes"
                     + (" (via Tor)" if use_tor else ""))
        return all_posts

    def _fetch_vk_comments(self, session, access_token: str, api_version: str,
                           owner_id: int, post_id: int, max_comments: int,
                           group_name: str) -> List[Dict[str, Any]]:
        """Récupère les commentaires d'un post VK."""
        try:
            resp = session.get('https://api.vk.com/method/wall.getComments', params={
                'owner_id': owner_id,
                'post_id': post_id,
                'count': max_comments,
                'sort': 'desc',
                'need_likes': 1,
                'access_token': access_token,
                'v': api_version,
            }, timeout=10)

            if resp.status_code != 200:
                return []

            data = resp.json()
            if 'error' in data:
                return []

            comments = []
            for item in data.get('response', {}).get('items', []):
                text = item.get('text', '').strip()
                if not text or len(text) < 5:
                    continue

                cid = item.get('id', 0)
                pub_ts = item.get('date', 0)
                try:
                    pub_date = datetime.fromtimestamp(pub_ts, tz=timezone.utc)
                except (ValueError, OSError):
                    pub_date = datetime.now(timezone.utc)

                likes = item.get('likes', {}).get('count', 0)
                title = text[:80] + '...' if len(text) > 80 else text

                comments.append({
                    'id': f"vk_{abs(owner_id)}_{post_id}_c{cid}",
                    'title': title,
                    'content': text,
                    'link': f"https://vk.com/wall{owner_id}_{post_id}?reply={cid}",
                    'pub_date': pub_date,
                    'source': f"VK comment @{group_name}",
                    'source_type': 'vkontakte',
                    'author': f"vk_user_{item.get('from_id', 0)}",
                    'engagement': {
                        'likes': likes,
                        'is_comment': True,
                        'parent_post': f"vk_{abs(owner_id)}_{post_id}",
                    }
                })

            time.sleep(0.35)  # Rate limit
            return comments

        except Exception as e:
            logger.debug(f"[VK] Erreur commentaires {group_name}/{post_id}: {e}")
            return []

    def _fetch_from_gab(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des posts depuis Gab via l'API Mastodon-compatible.
        Gab est un fork Mastodon — endpoint /api/v1/timelines/public + /api/v2/search.
        Utilise Tor pour anonymat.
        """
        from bs4 import BeautifulSoup as _BS

        config = source.get('config', {})
        keywords = config.get('keywords', ['politics', 'geopolitics'])
        limit = config.get('limit', 40)

        GAB_BASE = 'https://gab.com'

        # Préférer Tor pour anonymat
        session = self._get_tor_session()
        if not session:
            session = requests.Session()
        session.headers.update({
            'User-Agent': random.choice(self.scraping_config['user_agents']),
            'Accept': 'application/json',
        })

        all_posts = []
        seen_ids = set()

        # Méthode 1 : Timeline publique (pas d'auth requise)
        try:
            resp = session.get(
                f'{GAB_BASE}/api/v1/timelines/public',
                params={'limit': min(limit, 40), 'local': 'true'},
                timeout=15
            )
            if resp.status_code == 200:
                statuses = resp.json()
                for status in (statuses if isinstance(statuses, list) else []):
                    post = self._parse_gab_status(status, source, _BS, seen_ids)
                    if post:
                        all_posts.append(post)
                logger.debug(f"  Gab public timeline: {len(all_posts)} posts")
        except Exception as e:
            logger.warning(f"[WARN] Gab timeline publique: {e}")

        # Méthode 2 : Recherche par mots-clés (complète la timeline)
        for kw in keywords[:6]:
            try:
                resp = session.get(
                    f'{GAB_BASE}/api/v2/search',
                    params={'q': kw, 'type': 'statuses', 'limit': 20},
                    timeout=12
                )
                if resp.status_code == 200:
                    data = resp.json()
                    statuses = data.get('statuses', [])
                    kw_count = 0
                    for status in statuses:
                        post = self._parse_gab_status(status, source, _BS, seen_ids)
                        if post:
                            all_posts.append(post)
                            kw_count += 1
                    if kw_count:
                        logger.debug(f"  Gab search '{kw}': {kw_count} posts")
                elif resp.status_code == 429:
                    logger.warning(f"[WARN] Gab rate limited sur '{kw}' — arrêt recherches")
                    break

                time.sleep(1.0)  # Rate limit prudent

            except Exception as e:
                logger.warning(f"[WARN] Gab search '{kw}': {e}")
                continue

        logger.info(f"[OK] Gab: {len(all_posts)} posts récupérés")
        return all_posts

    def _parse_gab_status(self, status: dict, source: dict, _BS, seen_ids: set) -> Optional[Dict[str, Any]]:
        """Parse un status Gab (format Mastodon) en post normalisé."""
        sid = f"gab_{status.get('id', '')}"
        if sid in seen_ids:
            return None
        seen_ids.add(sid)

        raw_content = status.get('content', '')
        try:
            text = _BS(raw_content, 'html.parser').get_text(separator=' ').strip()
        except Exception:
            text = raw_content

        if not text or len(text) < 10:
            return None

        account = status.get('account', {})
        created_at = status.get('created_at', '')
        try:
            pub_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
        except Exception:
            pub_date = datetime.now(timezone.utc)

        return {
            'id': sid,
            'title': text[:100] + '...' if len(text) > 100 else text,
            'content': text,
            'link': status.get('url', f"https://gab.com/{account.get('username', '')}/posts/{status.get('id', '')}"),
            'pub_date': pub_date,
            'source': source['name'],
            'source_type': 'gab',
            'author': account.get('display_name') or account.get('username', 'unknown'),
            'engagement': {
                'likes':    status.get('favourites_count', 0),
                'reposts':  status.get('reblogs_count', 0),
                'comments': status.get('replies_count', 0)
            }
        }

    def _fetch_from_weibo(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère les trending topics et suggestions de recherche Weibo
        via les endpoints AJAX publics (sans authentification).
        Endpoints:
          - /ajax/side/hotSearch → trending topics (52 items, rank, volume)
          - /ajax/statuses/hot_band → trending + catégories + hotgov (sujet gouvernemental)
          - /ajax/side/search?q={kw} → suggestions de recherche liées
        """
        config = source.get('config', {})
        geo_keywords = config.get('geo_keywords', [])
        search_keywords = config.get('search_keywords', [])
        include_all = config.get('include_all_trending', False)

        WEIBO_HEADERS = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.5',
            'Referer': 'https://weibo.com/',
            'X-Requested-With': 'XMLHttpRequest',
        }

        session = requests.Session()
        session.headers.update(WEIBO_HEADERS)

        all_posts = []
        seen_ids = set()
        now = datetime.now(timezone.utc)
        _post_index = 0  # compteur pour decaler pub_date (+1s par post, evite timestamps identiques)

        # ── 1. Trending topics (hotSearch + hot_band) ──
        try:
            # hot_band a plus de données (catégories, hotgov)
            resp = session.get('https://weibo.com/ajax/statuses/hot_band', timeout=12)
            if resp.status_code == 200:
                data = resp.json().get('data', {})
                band_list = data.get('band_list', [])
                hotgov = data.get('hotgov', {})

                # Sujet gouvernemental promu — signal politique direct
                if hotgov and hotgov.get('name'):
                    gov_name = hotgov['name'].strip('#').strip()
                    gov_id = f"weibo_gov_{stable_hex(gov_name)}"
                    if gov_id not in seen_ids:
                        seen_ids.add(gov_id)
                        _post_index += 1
                        all_posts.append({
                            'id': gov_id,
                            'title': f"[GOV] {gov_name}",
                            'content': f"Sujet officiel promu par le gouvernement chinois : {gov_name}",
                            'link': hotgov.get('url', f"https://s.weibo.com/weibo?q=%23{gov_name}%23"),
                            'pub_date': now - timedelta(seconds=_post_index),
                            'source': source['name'],
                            'source_type': 'weibo',
                            'author': 'Weibo Official',
                            'engagement': {
                                'is_gov_promoted': True,
                                'category': 'government',
                            }
                        })

                # Trending topics
                for item in band_list:
                    word = item.get('word', '').strip()
                    if not word:
                        continue

                    is_geo = include_all or any(k in word for k in geo_keywords)
                    if not is_geo:
                        continue

                    raw_hot = item.get('raw_hot', 0)
                    category = item.get('category', '')
                    field_tag = item.get('field_tag', '')
                    onboard_ts = item.get('onboard_time', 0)

                    try:
                        onboard_dt = datetime.fromtimestamp(onboard_ts, tz=timezone.utc) if onboard_ts else now
                    except (ValueError, OSError):
                        onboard_dt = now

                    tid = f"weibo_trend_{stable_hex(word)}"
                    if tid in seen_ids:
                        continue
                    seen_ids.add(tid)

                    content_parts = [word]
                    if category:
                        content_parts.append(f"Catégorie: {category}")
                    if field_tag:
                        content_parts.append(field_tag)

                    all_posts.append({
                        'id': tid,
                        'title': word,
                        'content': ' — '.join(content_parts),
                        'link': f"https://s.weibo.com/weibo?q=%23{word}%23",
                        'pub_date': onboard_dt,
                        'source': source['name'],
                        'source_type': 'weibo',
                        'author': 'Weibo Trending',
                        'engagement': {
                            'mentions': raw_hot,
                            'category': category,
                            'is_trending': True,
                        }
                    })

                logger.debug(f"  Weibo trending: {len(all_posts)} topics géopolitiques / {len(band_list)} total")

        except Exception as e:
            logger.warning(f"[WARN] Weibo trending: {e}")

        # Fallback si hot_band échoue : utiliser hotSearch
        if not all_posts:
            try:
                resp = session.get('https://weibo.com/ajax/side/hotSearch', timeout=12)
                if resp.status_code == 200:
                    realtime = resp.json().get('data', {}).get('realtime', [])
                    for item in realtime:
                        word = item.get('word', '').strip()
                        if not word:
                            continue
                        is_geo = include_all or any(k in word for k in geo_keywords)
                        if not is_geo:
                            continue

                        tid = f"weibo_hot_{stable_hex(word)}"
                        if tid in seen_ids:
                            continue
                        seen_ids.add(tid)

                        _post_index += 1
                        all_posts.append({
                            'id': tid,
                            'title': word,
                            'content': word,
                            'link': f"https://s.weibo.com/weibo?q=%23{word}%23",
                            'pub_date': now - timedelta(seconds=_post_index),
                            'source': source['name'],
                            'source_type': 'weibo',
                            'author': 'Weibo Trending',
                            'engagement': {
                                'mentions': item.get('num', 0),
                                'rank': item.get('rank', 0),
                                'is_trending': True,
                            }
                        })
            except Exception as e:
                logger.warning(f"[WARN] Weibo hotSearch fallback: {e}")

        # ── 2. Search suggestions (ce que les Chinois recherchent) ──
        for kw in search_keywords[:8]:
            try:
                kw_enc = urllib.parse.quote(kw)
                resp = session.get(f'https://weibo.com/ajax/side/search?q={kw_enc}', timeout=10)
                if resp.status_code != 200:
                    continue

                sdata = resp.json()
                # La structure est {ok:1, data:{hotquery:[...], ...}} ou directe {hotquery:[...]}
                if 'data' in sdata and isinstance(sdata['data'], dict):
                    hotquery = sdata['data'].get('hotquery', [])
                else:
                    hotquery = sdata.get('hotquery', [])

                for suggestion in hotquery[:5]:  # Top 5 suggestions par keyword
                    text = suggestion.get('suggestion', '').strip()
                    if not text or len(text) < 4:
                        continue

                    sid = f"weibo_search_{stable_hex(text)}"
                    if sid in seen_ids:
                        continue
                    seen_ids.add(sid)

                    count = suggestion.get('count', 0)

                    _post_index += 1
                    all_posts.append({
                        'id': sid,
                        'title': f"[搜索] {text}",
                        'content': f"Suggestion de recherche Weibo pour '{kw}' : {text}",
                        'link': f"https://s.weibo.com/weibo?q={urllib.parse.quote(text)}",
                        'pub_date': now - timedelta(seconds=_post_index),
                        'source': source['name'],
                        'source_type': 'weibo',
                        'author': f'Weibo Search ({kw})',
                        'engagement': {
                            'mentions': count,
                            'search_keyword': kw,
                            'is_search_suggestion': True,
                        }
                    })

                time.sleep(0.5)  # Rate limit prudent

            except Exception as e:
                logger.warning(f"[WARN] Weibo search '{kw}': {e}")
                continue

        logger.info(f"[OK] Weibo: {len(all_posts)} items (trending + search suggestions)")
        return all_posts

    def _fetch_from_twitter_api(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des tweets via l'API v2 officielle (tweepy).
        Nécessite TWITTER_BEARER_TOKEN dans .env.
        """
        if not TWEEPY_AVAILABLE:
            logger.warning("[SKIP] tweepy non installé → Twitter API désactivé")
            return []

        bearer_token = os.environ.get('TWITTER_BEARER_TOKEN')
        if not bearer_token:
            logger.warning("[SKIP] TWITTER_BEARER_TOKEN non configuré → Twitter API désactivé")
            return []

        config = source.get('config', {})
        queries = config.get('queries', [])
        max_results = config.get('max_results_per_query', 50)
        tweet_fields = config.get('tweet_fields', ['created_at', 'public_metrics', 'lang'])

        try:
            client = tweepy.Client(bearer_token=bearer_token)

            all_posts = []
            seen_ids = set()

            for query in queries[:2]:  # Max 2 queries pour respecter rate limits
                try:
                    tweets = client.search_recent_tweets(
                        query=query,
                        max_results=min(max_results, 100),
                        tweet_fields=tweet_fields
                    )

                    if not tweets.data:
                        continue

                    users = {u.id: u for u in (tweets.includes.get('users', []) if tweets.includes else [])}

                    for tweet in tweets.data:
                        if tweet.id in seen_ids:
                            continue
                        seen_ids.add(tweet.id)

                        # Récupérer l'auteur
                        author_name = 'unknown'
                        if hasattr(tweet, 'author_id') and tweet.author_id in users:
                            author_name = users[tweet.author_id].username

                        # Métriques
                        metrics = tweet.public_metrics if hasattr(tweet, 'public_metrics') else {}

                        pub_date = tweet.created_at if hasattr(tweet, 'created_at') else datetime.now(timezone.utc)
                        if pub_date.tzinfo is None:
                            pub_date = pub_date.replace(tzinfo=timezone.utc)

                        all_posts.append({
                            'id': f"tw_{tweet.id}",
                            'title': tweet.text[:100] + '...' if len(tweet.text) > 100 else tweet.text,
                            'content': tweet.text,
                            'link': f"https://twitter.com/{author_name}/status/{tweet.id}",
                            'pub_date': pub_date,
                            'source': source['name'],
                            'source_type': 'twitter',
                            'author': author_name,
                            'engagement': {
                                'likes': metrics.get('like_count', 0),
                                'retweets': metrics.get('retweet_count', 0),
                                'replies': metrics.get('reply_count', 0),
                                'quotes': metrics.get('quote_count', 0)
                            }
                        })

                    logger.debug(f"  Twitter query '{query[:50]}...': {len(tweets.data)} tweets")
                    time.sleep(1)  # Rate limiting: 50 req/15min → ~3 req/min

                except tweepy.TooManyRequests:
                    logger.warning("[WARN] Twitter API rate limit atteint")
                    time.sleep(60)
                    continue
                except Exception as e:
                    logger.warning(f"[WARN] Twitter query '{query[:30]}': {e}")
                    continue

            logger.info(f"[OK] Twitter API v2: {len(all_posts)} tweets récupérés")
            return all_posts

        except Exception as e:
            logger.error(f"[ERROR] Twitter API fetch error: {e}")
            return []

    def _fetch_from_youtube_api(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère des données depuis YouTube via l'API officielle
        """
        # Vérifier si YouTube API est disponible
        if not YOUTUBE_API_AVAILABLE or YouTubeAPIConnector is None:
            logger.info("[INFO] YouTube API indisponible → fallback Invidious")
            return self._fetch_from_youtube_invidious(source)

        try:
            config = source.get('config', {})
            # Utiliser les mots-clés des thèmes si configuré, sinon ceux de la config
            use_theme_keywords = config.get('use_theme_keywords', True)
            if use_theme_keywords:
                theme_keywords = self._get_theme_keywords()
                if theme_keywords:
                    # Combiner chaque mot-clé avec un contexte géopolitique pour éviter
                    # les résultats hors-sujet (ex: "oil" → vidéos cuisine)
                    GEO_CONTEXT = ['geopolitics', 'géopolitique', 'politics', 'conflict',
                                   'war', 'sanctions', 'diplomacy', 'international']
                    keywords = []
                    for kw in theme_keywords[:10]:
                        # Si le mot-clé est déjà géopolitique, le garder tel quel
                        kw_lower = kw.lower()
                        if any(gc in kw_lower for gc in GEO_CONTEXT):
                            keywords.append(kw)
                        else:
                            # Sinon, ajouter un contexte géopolitique
                            keywords.append(f"{kw} geopolitics")
                else:
                    keywords = ['géopolitique', 'politique internationale']
                # Enrichissement PM : ajouter 2 noms de personnalités
                try:
                    pm_names = self._get_pm_keywords()
                    if pm_names:
                        pm_sample = random.sample(pm_names, min(2, len(pm_names)))
                        keywords.extend(pm_sample)
                except Exception:
                    pass
                # Appliquer la limite de keywords par région (budget quota partagé)
                max_kw = config.get('_max_keywords', 10)
                if len(keywords) > max_kw:
                    keywords = keywords[:max_kw]
                logger.info(f"[THEMES] YouTube: {len(keywords)} mots-clés contextualisés")
            else:
                keywords = config.get('keywords', ['géopolitique', 'politique internationale'])

            days = config.get('days', 1)
            region = config.get('region', 'FR')
            language = config.get('language', 'fr')
            max_videos = config.get('max_videos', 8)
            max_search_per_keyword = config.get('max_search_per_keyword', 10)
            max_comments_per_video = config.get('max_comments_per_video', 25)
            max_replies_per_comment = config.get('max_replies_per_comment', 8)

            # Initialiser le connecteur YouTube
            youtube_connector = YouTubeAPIConnector()

            # Lancer la collecte
            posts = youtube_connector.search_and_collect(
                keywords=keywords,
                days=days,
                max_videos=max_videos,
                max_search_per_keyword=max_search_per_keyword,
                max_comments_per_video=max_comments_per_video,
                max_replies_per_comment=max_replies_per_comment
            )

            # Ajouter les informations de source
            for post in posts:
                post['source'] = source['name']
                post['source_type'] = 'youtube'

            logger.info(f"[OK] YouTube API fetch success: {len(posts)} posts")
            if posts:
                logger.debug(f"[YOUTUBE] First post structure: {posts[0].keys()}")
                logger.debug(f"[YOUTUBE] Sample post ID: {posts[0].get('id')}, source_type: {posts[0].get('source_type')}, pub_date: {posts[0].get('pub_date')}")
            return posts

        except Exception as e:
            logger.error(f"[ERROR] YouTube API fetch error: {e}")
            return []

    def _fetch_from_youtube_invidious(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Fallback YouTube via Invidious (sans clé API).
        Les posts retournés n'ont pas de sentiment_score : le pipeline principal les analysera.
        """
        try:
            from .youtube_social_integration import YouTubeSocialIntegration
            yt = YouTubeSocialIntegration(self.db_manager)
            config = source.get('config', {})
            days = config.get('days', 1)
            posts = yt.fetch_youtube_comments(days=days)
            # Supprimer tout sentiment déjà calculé pour laisser le pipeline principal analyser
            for post in posts:
                post.pop('sentiment_score', None)
                post.pop('sentiment_type', None)
            logger.info(f"[OK] YouTube Invidious fallback: {len(posts)} posts")
            return posts
        except Exception as e:
            logger.error(f"[ERROR] YouTube Invidious fallback error: {e}")
            return []

    def _fetch_from_fourchan(self, source: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Récupère les posts géopolitiques de 4chan /pol/ et /fr/ via l'API JSON publique.
        """
        try:
            from .fourchan_connector import get_fourchan_connector
            connector = get_fourchan_connector()
            config = source.get('config', {})
            days = config.get('days', 1)
            return connector.fetch_posts(days=days)
        except Exception as e:
            logger.error(f"[ERROR] 4chan fetch error: {e}")
            return []

    def get_top_emotion_themes(self, days: int = 1) -> List[Dict[str, Any]]:
        """
        Identifie les 5 thèmes émotionnels les plus discussés
        """
        cutoff_date = datetime.now() - timedelta(days=days)
        
        # Récupérer tous les posts récents
        all_posts = self.fetch_recent_posts(cutoff_date)
        
        if not all_posts:
            return []
        
        # Analyser les émotions
        emotion_scores = {}
        
        for emotion, keywords in self.emotion_themes.items():
            score = 0
            matched_posts = 0
            
            for post in all_posts:
                text = f"{post['title']} {post['content']}".lower()
                
                # Compter les correspondances
                for keyword in keywords:
                    score += text.count(keyword.lower())
                
                if any(keyword.lower() in text for keyword in keywords):
                    matched_posts += 1
            
            # Score pondéré par le nombre de posts et l'engagement
            total_engagement = sum(
                post['engagement'].get('likes', 0) + 
                post['engagement'].get('retweets', 0) + 
                post['engagement'].get('comments', 0)
                for post in all_posts
                if any(keyword.lower() in f"{post['title']} {post['content']}".lower() 
                       for keyword in keywords)
            )
            
            emotion_scores[emotion] = {
                'score': score,
                'posts_count': matched_posts,
                'total_engagement': total_engagement,
                'final_score': score * (1 + total_engagement / 100)  # Pondération par engagement
            }
        
        # Trier par score final et prendre les 5 premiers
        top_themes = sorted(
            emotion_scores.items(),
            key=lambda x: x[1]['final_score'],
            reverse=True
        )[:5]
        
        return [
            {
                'theme': theme,
                'score': data['score'],
                'posts_count': data['posts_count'],
                'total_engagement': data['total_engagement'],
                'final_score': data['final_score']
            }
            for theme, data in top_themes
        ]
    
    # Délais de la collecte (constantes de classe : les tests les raccourcissent)
    # Timeouts par type de source — YouTube est très lent (recherche + commentaires multi-keywords)
    FETCH_SOURCE_TIMEOUTS = {
        'youtube_api': 120,   # 2 min — recherche + commentaires sur 6+ keywords
        'vkontakte': 90,      # 1.5 min — wall.get + commentaires, 9 groupes
        'redlib': 60,         # 1 min — commentaires-first (gros volume)
    }
    FETCH_DEFAULT_TIMEOUT = 45     # secondes par défaut pour les sources rapides
    FETCH_GLOBAL_TIMEOUT = 300     # 5 min max — 20+ sources × 6 threads

    def fetch_recent_posts(self, cutoff_date: datetime, on_source_done=None) -> List[Dict[str, Any]]:
        """
        Récupère tous les posts récents depuis les sources activées.
        Séquentiel avec timeout par source (45s max) et timeout global (5 min).

        `on_source_done(nom, posts)` est appelé dès qu'une source a répondu : l'appelant enregistre alors ses posts sans
        attendre la fin de la collecte (audit OSoME, C17 : un dépassement de limite de temps ne perd plus tout). Une
        erreur de ce rappel est journalisée et n'interrompt pas la collecte ; une limite de temps de Celery, elle, est
        propagée. Après l'appel, `self.last_fetch_report` résume la collecte (sources attendues, sources trop lentes).
        """
        import threading

        # Assurer que cutoff_date a un timezone UTC pour compatibilité avec les dates YouTube
        if cutoff_date.tzinfo is None:
            cutoff_date = cutoff_date.replace(tzinfo=timezone.utc)

        # Fonction helper pour normaliser les timezones
        def normalize_dt(dt):
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt

        _SOURCE_TIMEOUTS = self.FETCH_SOURCE_TIMEOUTS
        DEFAULT_TIMEOUT = self.FETCH_DEFAULT_TIMEOUT
        GLOBAL_TIMEOUT = self.FETCH_GLOBAL_TIMEOUT
        global_start = time.time()

        def _fetch_with_timeout(fetch_fn, source):
            """Exécute fetch_fn dans un thread avec timeout adapté au type."""
            timeout = _SOURCE_TIMEOUTS.get(source['type'], DEFAULT_TIMEOUT)
            result = []
            error = [None]

            def target():
                try:
                    result.extend(fetch_fn(source))
                except Exception as e:
                    error[0] = e

            t = threading.Thread(target=target, daemon=True)
            t.start()
            t.join(timeout=timeout)
            if t.is_alive():
                logger.warning(f"[SKIP] {source['name']} timeout après {timeout}s")
                return []
            if error[0]:
                raise error[0]
            return result

        all_posts = []
        sources = self.default_sources
        self.last_fetch_report = None

        def _reraise_time_limit(exc):
            """La limite de temps de Celery ne doit jamais être avalée par un `except Exception`."""
            if type(exc).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                raise exc

        def _deliver(name, source_posts):
            if on_source_done is None or not source_posts:
                return
            try:
                on_source_done(name, source_posts)
            except Exception as cb_err:
                _reraise_time_limit(cb_err)
                logger.error(f"[ERROR] enregistrement des posts de {name}: {cb_err}")

        fetch_map = {
            'mastodon': self._fetch_from_mastodon,
            'bluesky': self._fetch_from_bluesky,
            'nitter': self._fetch_from_nitter_robust,
            'reddit': self._fetch_from_reddit,
            'redlib': self._fetch_from_redlib,
            'youtube_api': self._fetch_from_youtube_api,
            'rss_institutional': self._fetch_from_rss_institutional,
            'reddit_search': self._fetch_from_reddit_search,
            'fourchan': self._fetch_from_fourchan,
            'hackernews': self._fetch_from_hackernews,
            'telegram': self._fetch_from_telegram,
            'vkontakte': self._fetch_from_vkontakte,
            'gab': self._fetch_from_gab,
            'weibo': self._fetch_from_weibo,
            'twitter_api': self._fetch_from_twitter_api,
        }

        enabled_sources = [s for s in sources if s.get('enabled', True) and s['type'] in fetch_map]

        # ── Séparer YouTube (séquentiel) des autres (parallèle) ─────────
        # YouTube doit être séquentiel pour :
        # 1. Partager le quota 10,000 unités/jour entre FR/US/RU
        # 2. Permettre au circuit breaker de couper AVANT la région suivante
        # 3. Garantir un nombre équilibré de posts par perspective géopolitique
        youtube_sources = [s for s in enabled_sources if s['type'] == 'youtube_api']
        other_sources = [s for s in enabled_sources if s['type'] != 'youtube_api']

        # Tri par vitesse pour les sources NON-YouTube
        _PRIORITY = {
            'redlib': 1, 'reddit': 2, 'reddit_search': 3,
            'hackernews': 4, 'rss_institutional': 5, 'fourchan': 6,
            'bluesky': 7, 'twitter_api': 8,
            'nitter': 9, 'mastodon': 10, 'telegram': 11, 'vkontakte': 12, 'gab': 13, 'weibo': 14,
        }
        other_sources.sort(key=lambda s: _PRIORITY.get(s['type'], 99))

        # ── Phase 1 : YouTube séquentiel avec rotation équitable ─────────
        # Rotation de l'ordre FR→US→RU pour éviter le biais de priorité
        if youtube_sources:
            # Rotation basée sur l'heure : chaque run commence par une région différente
            rotation_idx = int(datetime.now(timezone.utc).timestamp() // 3600) % len(youtube_sources)
            youtube_sources = youtube_sources[rotation_idx:] + youtube_sources[:rotation_idx]

            # Budget par région : ~3000 unités search (30 search.list) + marge commentaires
            BUDGET_PER_REGION = 3000  # unités search.list
            _yt_redis = None
            try:
                import redis as _redis_lib
                redis_url = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
                _yt_redis = _redis_lib.from_url(redis_url, decode_responses=True)
            except Exception:
                pass

            today_key = f"youtube:quota:used:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"

            for yt_source in youtube_sources:
                # Vérifier le circuit breaker AVANT chaque région
                if _yt_redis:
                    try:
                        if _yt_redis.exists('youtube:quota_exhausted'):
                            logger.warning(f"[YOUTUBE] Circuit breaker actif — skip {yt_source['name']}")
                            continue
                        # Vérifier le budget global restant
                        used = int(_yt_redis.get(today_key) or 0)
                        if used >= 9000:
                            logger.warning(f"[YOUTUBE] Budget quotidien épuisé ({used}/10000) — skip {yt_source['name']}")
                            continue
                    except Exception:
                        pass

                # Limiter les keywords par région pour respecter le budget
                # 3000 unités / 100 par search = 30 recherches max par région
                # Mais on veut garder de la marge pour commentaires → max 8 keywords
                config = yt_source.get('config', {})
                config['_max_keywords'] = 8  # Limite pour respecter le budget

                try:
                    fetch_fn = fetch_map['youtube_api']
                    posts = _fetch_with_timeout(fetch_fn, yt_source)
                    recent = [p for p in posts if normalize_dt(p['pub_date']) >= cutoff_date]
                    src_country = yt_source.get('country', '')
                    if src_country:
                        for p in recent:
                            eng = p.get('engagement', {})
                            if isinstance(eng, dict):
                                eng['source_country'] = src_country
                                p['engagement'] = eng
                    logger.info(f"[OK] {yt_source['name']}: {len(recent)} recent posts")
                    all_posts.extend(recent)
                    _deliver(yt_source['name'], recent)

                    # Enregistrer la consommation dans Redis pour les régions suivantes
                    if _yt_redis:
                        try:
                            _yt_redis.incrby(today_key, len(recent) * 10 + 800)  # estimation
                            _yt_redis.expire(today_key, 86400)
                        except Exception:
                            pass

                except Exception as e:
                    _reraise_time_limit(e)
                    logger.error(f"[ERROR] {yt_source['name']}: {e}")

                # Cooldown entre régions : laisser l'API respirer
                if youtube_sources.index(yt_source) < len(youtube_sources) - 1:
                    time.sleep(2)

        # ── Phase 2 : Autres sources en parallèle ───────────────────────
        logger.info(f"📡 Collecte parallèle de {len(other_sources)} sources non-YouTube "
                     f"(ordre: {[s['type'] for s in other_sources]})")

        from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError

        def _fetch_source(source):
            fetch_fn = fetch_map[source['type']]
            posts = _fetch_with_timeout(fetch_fn, source)
            recent = [p for p in posts if normalize_dt(p['pub_date']) >= cutoff_date]
            # Injecter source_country dans engagement pour scope PM NAT/INT
            src_country = source.get('country', '')
            if src_country:
                for p in recent:
                    eng = p.get('engagement', {})
                    if isinstance(eng, dict):
                        eng['source_country'] = src_country
                        p['engagement'] = eng
            logger.info(f"[OK] {source['name']}: {len(recent)} recent posts")
            return source['name'], recent

        # Pas de `with` : sa sortie attend la fin de TOUS les threads, donc au-delà du délai global (les sources encore en
        # file auraient été lancées quand même, puis leurs posts jetés) ; on récupère ce qui est prêt, on annule le reste.
        executor = ThreadPoolExecutor(max_workers=6)
        futures = {executor.submit(_fetch_source, s): s for s in other_sources}
        taken = set()
        timed_out = []

        def _take(future):
            taken.add(future)
            source = futures[future]
            try:
                name, posts = future.result()
                all_posts.extend(posts)
                _deliver(name, posts)
            except Exception as e:
                _reraise_time_limit(e)
                logger.error(f"[ERROR] {source['name']}: {e}")

        try:
            try:
                for future in as_completed(futures, timeout=GLOBAL_TIMEOUT):
                    _take(future)
            except TimeoutError:
                for future, source in futures.items():
                    if future in taken:
                        continue
                    if future.done():
                        _take(future)              # terminée juste après la dernière attente
                    else:
                        future.cancel()            # encore en file : jamais lancée ; déjà lancée : finit seule (délai propre à sa source)
                        timed_out.append(source['name'])
                logger.warning(f"[TIMEOUT] Global {GLOBAL_TIMEOUT}s atteint — {len(futures) - len(timed_out)}/{len(futures)} "
                               f"sources terminées ; sans réponse : {', '.join(timed_out)}")
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        # Trier par date décroissante
        all_posts.sort(key=lambda x: normalize_dt(x['pub_date']), reverse=True)

        elapsed = time.time() - global_start
        logger.info(f"[DATA] Total recent posts: {len(all_posts)} en {elapsed:.0f}s")
        self.last_fetch_report = {'sources_expected': len(enabled_sources), 'timed_out': timed_out, 'seconds': round(elapsed, 1)}
        return all_posts
    
    def analyze_social_sentiment(self, posts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Analyse le sentiment des posts sociaux via RoBERTa (fallback VADER/TextBlob).
        Pour les commentaires, évite la duplication titre/contenu.
        """
        posts_with_sentiment = []
        roberta_count = 0
        fallback_count = 0
        error_count = 0

        for post in posts:
            try:
                title   = post.get('title', '') or ''
                content = post.get('content', '') or ''

                # Éviter la duplication : pour les commentaires, title = content[:N]
                # On analyse uniquement content si title est un préfixe de content
                title_stripped = title.rstrip('…').rstrip('.')
                if content.startswith(title_stripped) and len(title_stripped) >= 10:
                    text_to_analyze = content
                else:
                    text_to_analyze = f"{title} {content}".strip()

                sentiment_result = self.sentiment_analyzer.analyze_sentiment(text_to_analyze)

                model_used = sentiment_result.get('model', '')
                if 'roberta' in model_used:
                    roberta_count += 1
                else:
                    fallback_count += 1

                posts_with_sentiment.append({
                    **post,
                    'sentiment_score':      sentiment_result['score'],
                    'sentiment_type':       sentiment_result['type'],
                    'sentiment_confidence': sentiment_result['confidence'],
                })

            except Exception as e:
                error_count += 1
                logger.warning(
                    f"[WARN] Analyse sentiment échouée — post={post.get('id','?')} "
                    f"source={post.get('source_type','?')}: {e}"
                )
                posts_with_sentiment.append({
                    **post,
                    'sentiment_score':      0.0,
                    'sentiment_type':       'neutral',
                    'sentiment_confidence': 0.0,
                })

        total = len(posts_with_sentiment)
        logger.info(
            f"[SENTIMENT] {total} posts analysés — "
            f"RoBERTa: {roberta_count} | Fallback: {fallback_count} | Erreurs: {error_count}"
        )
        return posts_with_sentiment
    
    KNOWN_ID_DAYS = 7          # horizon de la recherche d'un identifiant existant (les flux ne rendent que des articles récents)

    def _reuse_known_rss_ids(self, conn, cursor, posts: List[Dict[str, Any]]) -> int:
        """Remplace l'identifiant des articles RSS déjà enregistrés (même source, même lien, KNOWN_ID_DAYS derniers jours).
        Ne bloque jamais l'enregistrement : en cas d'erreur, les identifiants restent ceux calculés."""
        rss = [p for p in posts if str(p.get('id', '')).startswith('rss_') and p.get('link')]
        if not rss:
            return 0
        try:
            links = sorted({p['link'] for p in rss})
            cursor.execute(
                "SELECT id, source, link FROM social_posts "
                "WHERE id LIKE 'rss\\_%' AND link = ANY(%s) AND created_at > NOW() - INTERVAL '" + str(int(self.KNOWN_ID_DAYS)) + " days' "
                "ORDER BY created_at, id", (links,))
            known = {}
            for row in cursor.fetchall():
                known.setdefault((row[1] or '', row[2]), row[0])        # le plus ancien l'emporte
            renamed = reuse_known_ids(rss, known)
            if renamed:
                logger.info("[SAVE] %d article(s) RSS déjà enregistré(s) : identifiant existant conservé (ex. %s -> %s)",
                            len(renamed), renamed[0][0], renamed[0][1])
            return len(renamed)
        except Exception as e:
            logger.warning("[SAVE] identifiants RSS existants non recherchés : %s", e)
            try:
                conn.rollback()          # une requête en échec empoisonnerait la transaction de l'enregistrement
            except Exception:
                pass
            return 0

    def save_social_posts(self, posts: List[Dict[str, Any]]) -> int:
        """
        Sauvegarde les posts sociaux dans la base de données
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            # Créer la table si elle n'existe pas
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS social_posts (
                    id TEXT PRIMARY KEY,
                    title TEXT,
                    content TEXT,
                    link TEXT,
                    pub_date DATETIME,
                    source TEXT,
                    source_type TEXT,
                    author TEXT,
                    sentiment_score REAL,
                    sentiment_type TEXT,
                    sentiment_confidence REAL,
                    engagement TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            saved_count = 0
            source_types = {}

            # Log des posts reçus
            logger.info(f"[SAVE] Received {len(posts)} posts to save")
            for post in posts:
                source_type = post.get('source_type', 'unknown')
                source_types[source_type] = source_types.get(source_type, 0) + 1
            for source_type, count in source_types.items():
                logger.info(f"[SAVE] Source type '{source_type}': {count} posts")

            # Un article RSS déjà en base sous un autre identifiant (ancien schéma salé, par exemple) garde cet identifiant :
            # il est mis à jour au lieu d'être enregistré une seconde fois (doublon vu comme une propagation)
            self._reuse_known_rss_ids(conn, cursor, posts)

            # Aucune date future ou absurde n'entre en base, quel que soit le connecteur qui l'a produite
            # (elles bloquaient le traitement des sentiments) ; UTC sans fuseau, comme articles.pub_date
            corrected = {}
            for post in posts:
                post['pub_date'], fix = coerce_pub_date(post.get('pub_date'))
                if fix in ('future', 'invalid'):
                    key = post.get('source') or post.get('source_type') or 'unknown'
                    corrected[key] = corrected.get(key, 0) + 1
            if corrected:
                logger.warning(f"[SAVE] Dates incohérentes remplacées par l'heure d'ingestion : {corrected}")

            for post in posts:
                try:
                    # Log détaillé pour débogage YouTube
                    if post.get('source_type') == 'youtube':
                        logger.debug(f"[SAVE] YouTube post ID: {post['id']}, author: {post.get('author', 'N/A')}, engagement keys: {list(post.get('engagement', {}).keys())}")

                    cursor.execute("""
                        INSERT INTO social_posts
                        (id, title, content, link, pub_date, source, source_type,
                         author, sentiment_score, sentiment_type, sentiment_confidence, engagement)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT(id) DO UPDATE SET
                            engagement           = EXCLUDED.engagement,
                            sentiment_score      = CASE
                                WHEN social_posts.sentiment_score != 0.0
                                     AND social_posts.sentiment_type != 'neutral'
                                THEN social_posts.sentiment_score
                                ELSE EXCLUDED.sentiment_score
                            END,
                            sentiment_type       = CASE
                                WHEN social_posts.sentiment_score != 0.0
                                     AND social_posts.sentiment_type != 'neutral'
                                THEN social_posts.sentiment_type
                                ELSE EXCLUDED.sentiment_type
                            END,
                            sentiment_confidence = CASE
                                WHEN social_posts.sentiment_score != 0.0
                                     AND social_posts.sentiment_type != 'neutral'
                                THEN social_posts.sentiment_confidence
                                ELSE EXCLUDED.sentiment_confidence
                            END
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
                        json.dumps(post.get('engagement', {}), ensure_ascii=False)
                    ))
                    saved_count += 1

                except Exception as e:
                    if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                        raise                           # la limite de temps de Celery ne doit pas être avalée
                    logger.error(f"Error saving post {post.get('id', 'unknown')} (source_type: {post.get('source_type', 'unknown')}): {e}")
                    continue

            conn.commit()
            logger.info(f"💾 Saved {saved_count} social posts")
            return saved_count

        except Exception as e:
            conn.rollback()
            if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                raise
            logger.error(f"Error saving social posts: {e}")
            return 0
        finally:
            conn.close()
    
    def get_social_statistics(self, days: int = 7) -> Dict[str, Any]:
        """
        Récupère les statistiques des posts sociaux.
        neutral_count inclut neutral_positive et neutral_negative (types RoBERTa).
        """
        cutoff_date = datetime.now() - timedelta(days=days)
        
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            # Statistiques générales
            cursor.execute("""
                SELECT
                    COUNT(*) as total_posts,
                    AVG(sentiment_score) as avg_sentiment,
                    COUNT(CASE WHEN sentiment_type = 'positive' THEN 1 END) as positive_count,
                    COUNT(CASE WHEN sentiment_type = 'negative' THEN 1 END) as negative_count,
                    COUNT(CASE WHEN sentiment_type = 'neutral_positive' THEN 1 END) as neutral_positive_count,
                    COUNT(CASE WHEN sentiment_type = 'neutral_negative' THEN 1 END) as neutral_negative_count,
                    COUNT(CASE WHEN sentiment_type = 'neutral' OR sentiment_type IS NULL THEN 1 END) as unanalyzed_count
                FROM social_posts
                WHERE pub_date >= %s
            """, (cutoff_date,))
            
            row = cursor.fetchone()
            total_posts = row[0] if row else 0
            
            # Distribution par source
            cursor.execute("""
                SELECT source, source_type, COUNT(*) as count
                FROM social_posts
                WHERE pub_date >= %s
                GROUP BY source, source_type
                ORDER BY count DESC
            """, (cutoff_date,))
            
            source_stats = [{'source': row[0], 'type': row[1], 'count': row[2]} for row in cursor.fetchall()]
            
            # Posts par jour (total)
            cursor.execute("""
                SELECT DATE(pub_date) as date, COUNT(*) as count
                FROM social_posts
                WHERE pub_date >= %s
                GROUP BY DATE(pub_date)
                ORDER BY date
            """, (cutoff_date,))

            daily_stats = [{'date': row[0], 'count': row[1]} for row in cursor.fetchall()]

            # Évolution quotidienne par catégorie de sentiment (4 courbes)
            cursor.execute("""
                SELECT
                    DATE(pub_date) as date,
                    COUNT(CASE WHEN sentiment_type = 'positive' THEN 1 END)                                      as positive,
                    COUNT(CASE WHEN sentiment_type = 'neutral_positive' THEN 1 END)                              as neutral_positive,
                    COUNT(CASE WHEN sentiment_type = 'neutral_negative' THEN 1 END)               as neutral_negative,
                    COUNT(CASE WHEN sentiment_type = 'negative' THEN 1 END)                     as negative
                FROM social_posts
                WHERE pub_date >= %s
                GROUP BY DATE(pub_date)
                ORDER BY date
            """, (cutoff_date,))

            daily_sentiment = [
                {
                    'date':             r[0],
                    'positive':         r[1],
                    'neutral_positive': r[2],
                    'neutral_negative': r[3],
                    'negative':         r[4],
                }
                for r in cursor.fetchall()
            ]

            return {
                'total_posts': total_posts,
                'average_sentiment': row[1] if row else 0.0,
                'sentiment_distribution': {
                    'positive': row[2] if row else 0,
                    'negative': row[3] if row else 0,
                    'neutral_positive': row[4] if row else 0,
                    'neutral_negative': row[5] if row else 0,
                    'unanalyzed': row[6] if row else 0,
                    'neutral': (row[4] + row[5]) if row else 0,
                },
                'source_distribution': source_stats,
                'daily_stats': daily_stats,
                'daily_sentiment': daily_sentiment,
                'period_days': days
            }
            
        except Exception as e:
            logger.error(f"Error getting social statistics: {e}")
            return {}
        finally:
            conn.close()

    # NOUVELLES MÉTHODES DE GESTION DES INSTANCES
    def get_instance_status(self) -> Dict[str, Any]:
        """Retourne le statut de toutes les instances"""
        status = {}
        for instance in self.nitter_instances:
            stats = self.instance_stats.get(instance, {'success': 0, 'errors': 0})
            status[instance] = {
                'success': stats['success'],
                'errors': stats['errors'],
                'blacklisted': instance in self.blacklisted_instances,
                'health': self._test_instance_health(instance) if instance not in self.blacklisted_instances else False,
                'last_used': stats.get('last_used')
            }
        return status
    
    def reset_blacklist(self):
        """Réinitialise la blacklist des instances"""
        self.blacklisted_instances.clear()
        logger.info("[MIGRATION] Blacklist des instances réinitialisée")
    
    def add_custom_instance(self, instance_url: str):
        """Ajoute une instance Nitter personnalisée"""
        if instance_url not in self.nitter_instances:
            self.nitter_instances.append(instance_url)
            self.instance_stats[instance_url] = {'success': 0, 'errors': 0, 'last_used': None}
            logger.info(f"➕ Instance personnalisée ajoutée: {instance_url}")
    
    def remove_instance(self, instance_url: str):
        """Supprime une instance"""
        if instance_url in self.nitter_instances:
            self.nitter_instances.remove(instance_url)
            self.instance_stats.pop(instance_url, None)
            self.blacklisted_instances.discard(instance_url)
            logger.info(f"➖ Instance supprimée: {instance_url}")

# Instance globale
_social_aggregator = None

def get_social_aggregator(db_manager: DatabaseManager) -> SocialAggregator:
    """Retourne l'instance singleton du social aggregator"""
    global _social_aggregator
    if _social_aggregator is None:
        _social_aggregator = SocialAggregator(db_manager)
    return _social_aggregator