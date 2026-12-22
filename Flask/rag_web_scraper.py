"""
RAG Web Scraper - Scraping asynchrone avec parallélisation
Récupère du contenu web de manière optimisée et sécurisée
"""

import asyncio
import aiohttp
import logging
import time
import json
import hashlib
from typing import Dict, List, Optional
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
import os

logger = logging.getLogger(__name__)

class AsyncWebScraper:
    """
    Scraper web asynchrone avec parallélisation et cache intelligent
    """

    # Sélecteurs CSS spécifiques par site pour une extraction optimale
    SITE_SELECTORS = {
        'wikipedia.org': {
            'content': '#mw-content-text .mw-parser-output',
            'title': '#firstHeading',
            'remove': ['.infobox', '.navbox', '.reflist', '.mw-editsection']
        },
        'lemonde.fr': {
            'content': 'article.article__content',
            'title': 'h1.article__title',
            'remove': ['.article__status', '.article__author', '.lmd-pub']
        },
        'france24.com': {
            'content': 'div.t-content__body',
            'title': 'h1.t-content__title',
            'remove': ['.m-aside', '.t-content__share']
        },
        'reuters.com': {
            'content': 'article[data-testid="article-body"]',
            'title': 'h1[data-testid="Heading"]',
            'remove': ['.related-topics', '.trust-badge']
        },
        'bbc.com': {
            'content': 'article',
            'title': 'h1',
            'remove': ['.ssrcss-1q0x1qg-Metadata', 'aside']
        },
        'aljazeera.com': {
            'content': 'div.wysiwyg',
            'title': 'h1.post-title',
            'remove': ['.related-content', '.sidebar']
        }
    }

    def __init__(self, config: Dict = None, cache_dir: str = None):
        self.config = config or self._default_config()
        self.cache_dir = cache_dir or os.path.join(os.path.dirname(__file__), 'web_cache')

        # Statistiques
        self.stats = {
            'requests_made': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'errors': 0,
            'avg_response_time': 0
        }

        os.makedirs(self.cache_dir, exist_ok=True)
        logger.info(f"[OK] AsyncWebScraper initialisé")

    def _default_config(self) -> Dict:
        """Configuration par défaut"""
        return {
            'max_concurrent': 5,
            'timeout': 15,
            'user_agent': 'GEOPOL-Analyzer/2.0',
            'delay': 2.0,
            'max_retries': 3,
            'cache_ttl_hours': 24
        }

    async def scrape_urls(self, urls: List[str]) -> List[Dict]:
        """
        Scrape plusieurs URLs en parallèle

        Args:
            urls: Liste d'URLs à scraper

        Returns:
            Liste de résultats (succès et échecs)
        """
        if not urls:
            return []

        logger.info(f"[WEB] Scraping de {len(urls)} URLs en parallèle (max concurrent: {self.config['max_concurrent']})")
        start_time = time.time()

        # Créer un semaphore pour limiter la concurrence
        semaphore = asyncio.Semaphore(self.config['max_concurrent'])

        async with aiohttp.ClientSession() as session:
            tasks = [
                self._scrape_url_with_semaphore(session, url, semaphore)
                for url in urls
            ]

            # Exécuter toutes les tâches en parallèle
            results = await asyncio.gather(*tasks, return_exceptions=True)

        # Filtrer les exceptions
        valid_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"[ERROR] Erreur scraping {urls[i]}: {result}")
                self.stats['errors'] += 1
            elif result:
                valid_results.append(result)

        elapsed = time.time() - start_time
        logger.info(f"[OK] Scraping terminé: {len(valid_results)}/{len(urls)} réussis en {elapsed:.2f}s")

        return valid_results

    async def _scrape_url_with_semaphore(self, session: aiohttp.ClientSession,
                                        url: str, semaphore: asyncio.Semaphore) -> Optional[Dict]:
        """Scrape une URL avec limitation de concurrence"""
        async with semaphore:
            return await self._scrape_url(session, url)

    async def _scrape_url(self, session: aiohttp.ClientSession, url: str) -> Optional[Dict]:
        """
        Scrape une seule URL de manière asynchrone

        Args:
            session: Session aiohttp
            url: URL à scraper

        Returns:
            Dictionnaire avec le contenu extrait ou None
        """
        # Vérifier le cache d'abord
        cached = self._load_from_cache(url)
        if cached:
            self.stats['cache_hits'] += 1
            return cached

        self.stats['cache_misses'] += 1

        # Vérifier si le domaine est autorisé
        if not self._is_allowed_domain(url):
            logger.warning(f"[WARN] Domaine non autorisé: {url}")
            return None

        # Délai pour respecter les politiques
        await asyncio.sleep(self.config['delay'])

        try:
            start_time = time.time()

            headers = {
                'User-Agent': self.config['user_agent'],
                'Accept': 'text/html,application/xhtml+xml',
                'Accept-Language': 'fr-FR,fr;q=0.9,en-US;q=0.8',
                'Accept-Encoding': 'gzip, deflate',
            }

            timeout = aiohttp.ClientTimeout(total=self.config['timeout'])

            async with session.get(url, headers=headers, timeout=timeout, ssl=True) as response:
                if response.status != 200:
                    logger.warning(f"[WARN] HTTP {response.status} pour {url}")
                    return None

                html = await response.text()

                # Extraction du contenu
                result = self._extract_content(html, url)

                # Sauvegarder dans le cache
                if result:
                    self._save_to_cache(url, result)

                # Mise à jour des stats
                elapsed = time.time() - start_time
                self.stats['requests_made'] += 1

                # Moyenne mobile du temps de réponse
                if self.stats['avg_response_time'] == 0:
                    self.stats['avg_response_time'] = elapsed
                else:
                    self.stats['avg_response_time'] = (
                        self.stats['avg_response_time'] * 0.9 + elapsed * 0.1
                    )

                logger.info(f"[OK] Scraped {url} en {elapsed:.2f}s")

                return result

        except asyncio.TimeoutError:
            logger.error(f"⏱ Timeout scraping {url}")
            self.stats['errors'] += 1
            return None

        except Exception as e:
            logger.error(f"[ERROR] Erreur scraping {url}: {e}")
            self.stats['errors'] += 1
            return None

    def _extract_content(self, html: str, url: str) -> Dict:
        """
        Extrait le contenu pertinent du HTML

        Args:
            html: Code HTML
            url: URL source

        Returns:
            Dictionnaire avec title, content, etc.
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            domain = self._extract_domain(url)

            # Utiliser les sélecteurs spécifiques au site si disponibles
            selectors = self.SITE_SELECTORS.get(domain, {})

            # Extraction du titre
            if 'title' in selectors:
                title_elem = soup.select_one(selectors['title'])
                title = title_elem.get_text().strip() if title_elem else None
            else:
                title = soup.title.string.strip() if soup.title else "Sans titre"

            # Suppression des éléments non pertinents
            if 'remove' in selectors:
                for selector in selectors['remove']:
                    for elem in soup.select(selector):
                        elem.decompose()

            # Suppression globale des éléments standard
            for tag in soup(['script', 'style', 'nav', 'header', 'footer',
                            'aside', 'form', 'iframe', 'button']):
                tag.decompose()

            # Extraction du contenu principal
            if 'content' in selectors:
                main_content = soup.select_one(selectors['content'])
            else:
                # Fallback: recherche heuristique
                main_content = (
                    soup.find('main') or
                    soup.find('article') or
                    soup.find('div', {'class': ['content', 'main', 'post', 'article']})
                )

            if not main_content:
                # Dernier recours: trouver le div avec le plus de paragraphes
                all_divs = soup.find_all('div')
                if all_divs:
                    main_content = max(all_divs,
                                      key=lambda d: len(d.find_all('p')),
                                      default=soup)
                else:
                    main_content = soup

            # Extraire le texte
            paragraphs = main_content.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'])
            text_parts = []

            for elem in paragraphs:
                text = elem.get_text().strip()
                if text and len(text) > 20:  # Ignorer les paragraphes trop courts
                    if elem.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                        text_parts.append(f"\n\n### {text}")
                    else:
                        text_parts.append(text)

            content = ' '.join(text_parts).strip()

            # Limiter la taille
            if len(content) > 5000:
                content = content[:5000] + "..."

            result = {
                'url': url,
                'title': title,
                'content': content,
                'source': domain,
                'timestamp': datetime.now().isoformat(),
                'content_length': len(content)
            }

            return result

        except Exception as e:
            logger.error(f"[ERROR] Erreur extraction contenu: {e}")
            return None

    def _is_allowed_domain(self, url: str) -> bool:
        """Vérifie si le domaine est dans la whitelist"""
        # TODO: Charger depuis la config
        allowed_domains = [
            'wikipedia.org', 'lemonde.fr', 'france24.com', 'rfi.fr',
            'reuters.com', 'bbc.com', 'aljazeera.com', 'un.org',
            'fao.org', 'imf.org', 'worldbank.org', 'gov.fr', 'gouv.fr'
        ]

        domain = self._extract_domain(url)
        return any(allowed in domain for allowed in allowed_domains)

    def _extract_domain(self, url: str) -> str:
        """Extrait le domaine de l'URL"""
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.replace('www.', '')
            return domain
        except:
            return url

    def _get_cache_path(self, url: str) -> str:
        """Génère le chemin de cache pour une URL"""
        url_hash = hashlib.md5(url.encode()).hexdigest()
        return os.path.join(self.cache_dir, f"{url_hash}.json")

    def _load_from_cache(self, url: str) -> Optional[Dict]:
        """Charge depuis le cache si valide"""
        cache_path = self._get_cache_path(url)

        if not os.path.exists(cache_path):
            return None

        # Vérifier l'âge du cache
        cache_time = datetime.fromtimestamp(os.path.getmtime(cache_path))
        age = datetime.now() - cache_time

        if age > timedelta(hours=self.config['cache_ttl_hours']):
            return None

        try:
            with open(cache_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return None

    def _save_to_cache(self, url: str, data: Dict):
        """Sauvegarde dans le cache"""
        try:
            cache_path = self._get_cache_path(url)
            with open(cache_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde cache: {e}")

    def generate_search_urls(self, query: str, max_urls: int = 10) -> List[str]:
        """
        Génère des URLs de recherche pertinentes

        Args:
            query: Requête de recherche
            max_urls: Nombre maximum d'URLs

        Returns:
            Liste d'URLs à scraper
        """
        keywords = self._extract_keywords(query)
        urls = []

        # Wikipedia
        if len(keywords) >= 2:
            wiki_term = '_'.join(keywords[:2])
            urls.append(f"https://fr.wikipedia.org/wiki/{wiki_term}")
        if keywords:
            urls.append(f"https://fr.wikipedia.org/wiki/{keywords[0]}")

        # Le Monde
        search_term = '+'.join(keywords)
        urls.append(f"https://www.lemonde.fr/recherche/?search_keywords={search_term}")

        # France24
        urls.append(f"https://www.france24.com/fr/recherche?q={search_term}")

        # Reuters
        urls.append(f"https://www.reuters.com/search/news?blob={search_term}")

        # BBC
        urls.append(f"https://www.bbc.com/news/search?q={search_term}")

        return urls[:max_urls]

    def _extract_keywords(self, query: str) -> List[str]:
        """Extrait les mots-clés d'une requête"""
        import re
        query = re.sub(r'[^\w\s]', '', query.lower())
        words = query.split()

        stopwords = {
            'le', 'la', 'les', 'de', 'des', 'du', 'et', 'en', 'un', 'une',
            'à', 'au', 'aux', 'dans', 'sur', 'par', 'pour', 'avec', 'sans'
        }

        keywords = [w for w in words if len(w) > 3 and w not in stopwords]
        return keywords[:5]

    def get_stats(self) -> Dict:
        """Retourne les statistiques de scraping"""
        total = self.stats['cache_hits'] + self.stats['cache_misses']
        cache_rate = (self.stats['cache_hits'] / total * 100) if total > 0 else 0

        return {
            **self.stats,
            'cache_hit_rate': f"{cache_rate:.1f}%",
            'total_requests': total
        }


# Fonction utilitaire pour appeler depuis du code synchrone
def scrape_urls_sync(urls: List[str], config: Dict = None) -> List[Dict]:
    """
    Version synchrone du scraping (wrapper)

    Args:
        urls: Liste d'URLs à scraper
        config: Configuration optionnelle

    Returns:
        Liste de résultats
    """
    scraper = AsyncWebScraper(config=config)

    # Créer une nouvelle event loop si nécessaire
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    results = loop.run_until_complete(scraper.scrape_urls(urls))
    return results
