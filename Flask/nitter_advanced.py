# Flask/nitter_advanced.py
"""
Nitter Advanced - Auto-discovery et rotation intelligente d'instances
Pas d'authentification requise - 100% portable
"""

import requests
import logging
import re
import random
import time
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
from collections import defaultdict
try:
    from article_dates import coerce_pub_date
except ImportError:           # lancé comme paquet
    from Flask.article_dates import coerce_pub_date

logger = logging.getLogger(__name__)


class NitterInstanceManager:
    """
    Gestion avancée des instances Nitter avec auto-discovery
    """

    # Sources de listes d'instances
    INSTANCE_LIST_URLS = [
        'https://raw.githubusercontent.com/wiki/zedeus/nitter/Instances.md',
        'https://github.com/zedeus/nitter/wiki/Instances',
    ]

    # Instances de secours (backup statique)
    FALLBACK_INSTANCES = [
        'https://nitter.net',
        'https://nitter.it',
        'https://nitter.privacydev.net',
        'https://nitter.poast.org',
        'https://nitter.kavin.rocks',
        'https://nitter.fdn.fr',
        'https://nitter.1d4.us',
    ]

    def __init__(self, cache_duration_hours: int = 6):
        """
        Args:
            cache_duration_hours: Durée de cache pour la liste d'instances
        """
        self.cache_duration = timedelta(hours=cache_duration_hours)
        self.instances_cache = []
        self.last_discovery = None
        self.instance_health = defaultdict(lambda: {'success': 0, 'errors': 0, 'last_check': None})
        self.blacklist = set()

    def discover_instances(self, force_refresh: bool = False) -> List[str]:
        """
        Auto-discovery des instances Nitter depuis GitHub wiki

        Args:
            force_refresh: Force le rafraîchissement même si cache valide

        Returns:
            Liste d'instances fonctionnelles
        """
        # Vérifier cache
        if not force_refresh and self._is_cache_valid():
            logger.info(f"📦 Cache valide: {len(self.instances_cache)} instances")
            return self.instances_cache

        logger.info("[SEARCH] Auto-discovery des instances Nitter...")

        discovered = set()

        # Essayer chaque source
        for source_url in self.INSTANCE_LIST_URLS:
            try:
                instances = self._scrape_instance_list(source_url)
                discovered.update(instances)
                logger.info(f"[OK] {source_url}: {len(instances)} instances trouvées")
                break  # Succès, pas besoin d'essayer les autres
            except Exception as e:
                logger.warning(f"[WARN] Échec scraping {source_url}: {e}")
                continue

        # Si aucune source n'a fonctionné, utiliser fallback
        if not discovered:
            logger.warning("[WARN] Auto-discovery échoué, utilisation fallback statique")
            discovered = set(self.FALLBACK_INSTANCES)

        # Tester la santé de chaque instance
        logger.info(f"🏥 Test de santé de {len(discovered)} instances...")
        healthy_instances = []

        for instance in discovered:
            if self._test_instance_health(instance):
                healthy_instances.append(instance)

        logger.info(f"[OK] {len(healthy_instances)} instances saines détectées")

        # Mettre à jour cache
        self.instances_cache = healthy_instances
        self.last_discovery = datetime.now()

        return healthy_instances

    def _scrape_instance_list(self, url: str) -> List[str]:
        """
        Scrape la liste d'instances depuis une URL

        Args:
            url: URL de la page contenant la liste

        Returns:
            Liste d'URLs d'instances
        """
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }

        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()

        # Parser markdown/HTML pour extraire URLs
        text = response.text

        # Regex pour extraire URLs Nitter (https://xxx.yyy/...)
        pattern = r'https?://(?:nitter\.|n\.)[a-zA-Z0-9.-]+\.[a-z]{2,}'
        urls = re.findall(pattern, text)

        # Nettoyer et dédupliquer
        instances = set()
        for url in urls:
            # Enlever trailing slash et chemins
            clean_url = re.sub(r'(https?://[^/]+).*', r'\1', url)
            instances.add(clean_url)

        return list(instances)

    def _test_instance_health(self, instance: str, timeout: int = 10) -> bool:
        """
        Test rapide de santé d'une instance

        Args:
            instance: URL de l'instance
            timeout: Timeout en secondes

        Returns:
            True si l'instance est fonctionnelle
        """
        try:
            # Test simple: recherche basique
            test_url = f"{instance}/search?q=test&f=tweets"
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }

            response = requests.get(test_url, headers=headers, timeout=timeout)

            # Vérifier status et absence d'indicateurs de blocage
            if response.status_code != 200:
                return False

            text = response.text.lower()
            blocked_indicators = ['captcha', 'blocked', 'rate limit', 'error 429', 'cloudflare']

            if any(indicator in text for indicator in blocked_indicators):
                logger.debug(f"[ERROR] {instance}: Indicateurs de blocage détectés")
                return False

            # Succès
            self.instance_health[instance]['success'] += 1
            self.instance_health[instance]['last_check'] = datetime.now()
            return True

        except requests.exceptions.Timeout:
            logger.debug(f"⏱ {instance}: Timeout")
            return False
        except Exception as e:
            logger.debug(f"[ERROR] {instance}: {type(e).__name__}")
            self.instance_health[instance]['errors'] += 1
            return False

    def _is_cache_valid(self) -> bool:
        """Vérifie si le cache est encore valide"""
        if not self.last_discovery or not self.instances_cache:
            return False

        age = datetime.now() - self.last_discovery
        return age < self.cache_duration

    def get_best_instance(self) -> str:
        """
        Retourne la meilleure instance disponible

        Returns:
            URL de la meilleure instance
        """
        # Récupérer instances (depuis cache ou discovery)
        instances = self.discover_instances()

        if not instances:
            logger.error("[ERROR] Aucune instance Nitter disponible!")
            raise Exception("No Nitter instances available")

        # Filtrer instances non blacklistées
        available = [inst for inst in instances if inst not in self.blacklist]

        if not available:
            logger.warning("[WARN] Toutes instances blacklistées, réinitialisation...")
            self.blacklist.clear()
            available = instances

        # Choisir selon health score
        def score_instance(instance):
            health = self.instance_health[instance]
            success = health['success']
            errors = health['errors']
            total = success + errors

            if total == 0:
                return 0.5  # Score neutre pour instances jamais testées

            return success / total if total > 0 else 0

        # Trier par score
        scored = [(inst, score_instance(inst)) for inst in available]
        scored.sort(key=lambda x: x[1], reverse=True)

        # Top 3 instances, choix aléatoire parmi elles (load balancing)
        top_instances = [inst for inst, score in scored[:3]]
        chosen = random.choice(top_instances)

        logger.debug(f"[TARGET] Instance choisie: {chosen} (score: {score_instance(chosen):.2f})")
        return chosen

    def mark_instance_failed(self, instance: str):
        """Marque une instance comme ayant échoué"""
        self.instance_health[instance]['errors'] += 1
        self.blacklist.add(instance)
        logger.warning(f"🚫 Instance blacklistée: {instance}")

    def mark_instance_success(self, instance: str):
        """Marque une instance comme ayant réussi"""
        self.instance_health[instance]['success'] += 1
        # Retirer de la blacklist si présent
        self.blacklist.discard(instance)

    def get_status(self) -> Dict[str, Any]:
        """
        Retourne le statut complet du gestionnaire

        Returns:
            Statistiques et état actuel
        """
        instances = self.discover_instances()

        return {
            'total_instances': len(instances),
            'blacklisted': len(self.blacklist),
            'cache_age_minutes': (datetime.now() - self.last_discovery).total_seconds() / 60 if self.last_discovery else None,
            'instance_health': {
                inst: {
                    'success': self.instance_health[inst]['success'],
                    'errors': self.instance_health[inst]['errors'],
                    'blacklisted': inst in self.blacklist
                }
                for inst in instances[:10]  # Top 10
            }
        }


class NitterAdvancedSource:
    """
    Source Nitter avec rotation intelligente
    """

    def __init__(self):
        self.instance_manager = NitterInstanceManager()
        self.max_retries = 3
        self.retry_delay = 2

    def fetch(self, query: str, limit: int = 30) -> List[Dict[str, Any]]:
        """
        Récupère des tweets via Nitter avec fallback automatique

        Args:
            query: Requête de recherche
            limit: Nombre maximum de tweets

        Returns:
            Liste de posts
        """
        posts = []

        for attempt in range(self.max_retries):
            try:
                instance = self.instance_manager.get_best_instance()
                logger.info(f"[SEARCH] Tentative {attempt + 1}/{self.max_retries} avec {instance}")

                posts = self._fetch_from_instance(instance, query, limit)

                if posts:
                    self.instance_manager.mark_instance_success(instance)
                    logger.info(f"[OK] Succès: {len(posts)} tweets récupérés")
                    break
                else:
                    logger.warning(f"[WARN] Aucun tweet trouvé avec {instance}")

            except Exception as e:
                logger.warning(f"[ERROR] Échec {instance}: {e}")
                self.instance_manager.mark_instance_failed(instance)

                if attempt < self.max_retries - 1:
                    delay = self.retry_delay * (attempt + 1)
                    logger.info(f"⏳ Retry dans {delay}s...")
                    time.sleep(delay)

        return posts

    def _fetch_from_instance(self, instance: str, query: str, limit: int) -> List[Dict[str, Any]]:
        """
        Récupère depuis une instance spécifique

        Args:
            instance: URL de l'instance
            query: Requête de recherche
            limit: Limite de tweets

        Returns:
            Liste de posts
        """
        url = f"{instance}/search"
        params = {
            'f': 'tweets',
            'q': query,
            'limit': min(limit, 50)
        }

        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'en-US,en;q=0.5',
        }

        response = requests.get(url, params=params, headers=headers, timeout=15)
        response.raise_for_status()

        # Vérifier blocage
        if any(indicator in response.text.lower() for indicator in ['captcha', 'blocked', 'rate limit']):
            raise Exception("Instance bloquée")

        return self._parse_nitter_html(response.text, instance)

    def _parse_nitter_html(self, html: str, instance: str) -> List[Dict[str, Any]]:
        """Parse le HTML de Nitter"""
        soup = BeautifulSoup(html, 'html.parser')
        posts = []

        # Chercher tweets
        tweet_selectors = ['.timeline-item', '.tweet-body', '.main-tweet']

        tweets = []
        for selector in tweet_selectors:
            tweets = soup.select(selector)
            if tweets:
                break

        if not tweets:
            return []

        for i, tweet in enumerate(tweets[:30]):
            try:
                # Contenu
                content_elem = tweet.select_one('.tweet-content')
                if not content_elem:
                    continue

                content = content_elem.get_text(strip=True)

                # Date
                date_elem = tweet.select_one('.tweet-date a, time')
                pub_date = datetime.now()
                if date_elem:
                    date_str = date_elem.get('title') or date_elem.get('datetime') or date_elem.get_text()
                    pub_date = self._parse_date(date_str)

                # Auteur
                author_elem = tweet.select_one('.username, .fullname')
                author = author_elem.get_text(strip=True) if author_elem else 'unknown'

                # Link
                link_elem = tweet.select_one('.tweet-date a')
                link = f"{instance}{link_elem['href']}" if link_elem and link_elem.get('href') else ''

                # Stats
                stats = self._extract_stats(tweet)

                posts.append({
                    'id': f"nitter_{int(pub_date.timestamp())}_{i}",
                    'title': content[:100] + '...' if len(content) > 100 else content,
                    'content': content,
                    'link': link,
                    'pub_date': pub_date,
                    'source': 'Nitter',
                    'source_type': 'nitter',
                    'author': author,
                    'engagement': stats
                })

            except Exception as e:
                logger.debug(f"Erreur parsing tweet {i}: {e}")
                continue

        return posts

    def _parse_date(self, date_str: str) -> datetime:
        """Date d'un texte libre, en UTC sans fuseau (règle commune : article_dates.py).

        Remplace une lecture limitée à ISO et à « hour / minute / day » (anglais seulement)."""
        return coerce_pub_date(date_str)[0]

    def _extract_stats(self, tweet_element) -> Dict[str, int]:
        """Extrait les statistiques d'engagement"""
        stats = {'likes': 0, 'retweets': 0, 'comments': 0}

        # Chercher les stats dans le HTML
        stats_elem = tweet_element.select('.tweet-stats span')
        for elem in stats_elem:
            text = elem.get_text(strip=True)
            # Parser selon format Nitter
            if 'comment' in text.lower():
                stats['comments'] = self._parse_number(text)
            elif 'retweet' in text.lower() or 'repost' in text.lower():
                stats['retweets'] = self._parse_number(text)
            elif 'like' in text.lower() or 'heart' in text.lower():
                stats['likes'] = self._parse_number(text)

        return stats

    def _parse_number(self, text: str) -> int:
        """Parse un nombre depuis texte (ex: '1.2K' -> 1200)"""
        try:
            match = re.search(r'([\d.]+)\s*([KMB]?)', text, re.IGNORECASE)
            if not match:
                return 0

            num = float(match.group(1))
            suffix = match.group(2).upper()

            multipliers = {'K': 1000, 'M': 1000000, 'B': 1000000000}
            return int(num * multipliers.get(suffix, 1))

        except:
            return 0


# Export
__all__ = ['NitterInstanceManager', 'NitterAdvancedSource']
