# Flask/archiviste_v4/clients/herodote_client.py
"""
Client Herodote.net pour l'Archiviste — 484 dossiers macro-historiques.

Approche cliodynamique : TOUS les dossiers sont pertinents car les patterns
de causalite (crise fiscale, revolte, effondrement, transformation) se
repetent a travers les epoques. La Guerre de Cent Ans, la chute de Rome,
les Revolutions contiennent les memes mecanismes Boyer que les crises 2008.

Deux modes :
  1. Recherche temps-reel (search_by_period_theme) — pour OMEGA III-3
  2. Enrichissement continu (enrich_and_ingest) — Celery background,
     scrape les articles HTML et les injecte dans document_content

"L'histoire ne se repete pas, mais elle rime" — Mark Twain
"""

from typing import List, Dict, Any, Optional, Set
import logging
import requests
import asyncio
import re
import os
import time
import hashlib
from datetime import datetime

from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)

BASE_URL = 'https://www.herodote.net'

# Patterns d'extraction de dates dans les titres/URLs Herodote
DATE_PATTERN = re.compile(r'(\d{1,2})\s+(janvier|fevrier|mars|avril|mai|juin|'
                          r'juillet|aout|septembre|octobre|novembre|decembre)\s+(\d{3,4})',
                          re.IGNORECASE)
YEAR_PATTERN = re.compile(r'\b(\d{3,4})\b')
PERIOD_PATTERN = re.compile(r'(\d{3,4})\s*[-–]\s*(\d{3,4})')

MOIS_FR = {
    'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4,
    'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8,
    'septembre': 9, 'octobre': 10, 'novembre': 11, 'decembre': 12,
}


class HerodoteClient(BaseArchiveClient):
    """Client Herodote.net — scraping HTML d'articles historiques"""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (compatible; GeoPolAnalyzer/1.0; Academic Research)',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'fr-FR,fr;q=0.9',
        })
        # Politesse : 1.5s entre requetes (petit site editorial)
        self.request_delay = 1.5
        self._last_request_time = 0
        super().__init__()

    def get_source_name(self) -> str:
        return "herodote"

    def get_reliability_score(self) -> float:
        return 0.88  # Source editoriale francaise de qualite, pas academique peer-reviewed

    # ================================================================
    # INTERFACE ARCHIVISTE — recherche temps-reel (OMEGA III-3)
    # ================================================================

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche Herodote par periode et mots-cles."""
        self._increment_request_count()

        try:
            # Herodote couvre de l'Antiquite a nos jours
            if not self._validate_years_herodote(start_year, end_year):
                return []

            logger.info(f"[HERODOTE] Recherche: {keywords} ({start_year}-{end_year})")

            all_articles = []
            seen_urls = set()

            for kw in keywords[:5]:  # Max 5 keywords pour politesse
                results = await self._search_keyword(kw)
                for article in results:
                    url = article.get('url', '')
                    if url in seen_urls:
                        continue
                    seen_urls.add(url)

                    # Filtrer par periode. Avant notre ere, les titres ecrivent « 478 av.
                    # J.-C. » sans signe : l'annee lue est positive, elle ne filtre pas
                    year = article.get('year')
                    if year and start_year >= 0 and (year < start_year or year > end_year):
                        continue

                    # Scorer pertinence
                    article['relevance_score'] = self._score_relevance(
                        article, keywords, start_year, end_year
                    )
                    all_articles.append(article)

                await asyncio.sleep(self.request_delay)

            all_articles.sort(key=lambda x: x.get('relevance_score', 0), reverse=True)
            logger.info(f"[HERODOTE] {len(all_articles)} articles trouves")
            return all_articles[:max_results]

        except Exception as e:
            logger.error(f"[HERODOTE] Erreur recherche: {e}")
            self._increment_error_count()
            return []

    # ================================================================
    # ENRICHISSEMENT CONTINU — Celery background
    # ================================================================

    async def fetch_all_dossier_ids(self) -> List[Dict[str, str]]:
        """Recupere la liste des dossiers depuis la page index.

        Format : href='/dossier-{ID}.php' (guillemets simples ou doubles)
        """
        self._throttle()
        try:
            resp = self.session.get(
                f'{BASE_URL}/histoire/recits_liste.php', timeout=30
            )
            resp.raise_for_status()
            self._increment_request_count()

            dossiers = []
            # Pattern: href='/dossier-{ID}.php' ou href="/dossier-{ID}.php"
            # Herodote utilise des guillemets simples dans ses <li>
            pattern = re.compile(r'''href=['"][^'"]*?/dossier-(\d+)\.php['"][^>]*>([^<]+)<''')
            for match in pattern.finditer(resp.text):
                dossier_id = match.group(1)
                title = strip_html(match.group(2)).strip()
                if title and len(title) > 2:
                    dossiers.append({
                        'id': dossier_id,
                        'title': title,
                        'url': f'{BASE_URL}/dossier-{dossier_id}.php',
                    })

            # Dedup par ID
            seen = set()
            unique = []
            for d in dossiers:
                if d['id'] not in seen:
                    seen.add(d['id'])
                    unique.append(d)

            logger.info(f"[HERODOTE] {len(unique)} dossiers trouves")
            return unique

        except Exception as e:
            logger.error(f"[HERODOTE] Erreur fetch dossiers: {e}")
            self._increment_error_count()
            return []

    async def fetch_dossier_articles(self, dossier_id: str, dossier_url: str = None) -> List[Dict[str, str]]:
        """Recupere la liste des articles d'un dossier.

        Args:
            dossier_id: ID du dossier
            dossier_url: URL complete (optionnel). Fallback: dossier-{ID}.php
        """
        self._throttle()
        try:
            url = dossier_url or f'{BASE_URL}/dossier-{dossier_id}.php'
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
            self._increment_request_count()

            articles = []
            # Articles : -synthese-{ID}.php, -article-{ID}.php, -evenement-{DATE}.php
            # Support guillemets simples ET doubles
            pattern = re.compile(
                r'''href=['"]'''
                r'''((?:https?://(?:www\.)?herodote\.net)?/[^'"]*?'''
                r'''-(?:synthese|article|evenement)-[^'"]+\.php)['"][^>]*>'''
                r'''([^<]*(?:<[^>]*>[^<]*)*)</a>'''
            )
            seen_urls = set()
            for match in pattern.finditer(resp.text):
                url = match.group(1)
                if not url.startswith('http'):
                    url = BASE_URL + url
                title = strip_html(match.group(2)).strip()

                if url not in seen_urls and title and len(title) > 5:
                    seen_urls.add(url)
                    articles.append({
                        'url': url,
                        'title': title,
                        'dossier_id': dossier_id,
                    })

            return articles

        except Exception as e:
            logger.error(f"[HERODOTE] Erreur dossier {dossier_id}: {e}")
            self._increment_error_count()
            return []

    async def fetch_article_text(self, url: str) -> Optional[Dict[str, Any]]:
        """Scrape le texte complet d'un article Herodote."""
        self._throttle()
        try:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
            self._increment_request_count()

            html = resp.text
            result = self._parse_article_html(html, url)
            return result

        except Exception as e:
            logger.error(f"[HERODOTE] Erreur article {url}: {e}")
            self._increment_error_count()
            return None

    async def enrich_and_ingest(
        self,
        max_dossiers: int = 20,
        max_articles_per_dossier: int = 30,
        already_ingested: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        """
        Pipeline d'enrichissement : liste dossiers → articles → scrape texte.

        Returns:
            Stats d'enrichissement
        """
        if already_ingested is None:
            already_ingested = set()

        stats = {
            'dossiers_scanned': 0,
            'articles_found': 0,
            'articles_new': 0,
            'articles_scraped': 0,
            'errors': 0,
        }

        # Phase 1 : Liste des dossiers
        dossiers = await self.fetch_all_dossier_ids()
        if not dossiers:
            return stats

        # Prioriser les dossiers pas encore scrapes
        # (on pourra raffiner avec un fichier de progression)
        dossiers_to_process = dossiers[:max_dossiers]

        for dossier in dossiers_to_process:
            stats['dossiers_scanned'] += 1
            try:
                articles = await self.fetch_dossier_articles(dossier['id'])
                stats['articles_found'] += len(articles)

                new_articles = [
                    a for a in articles
                    if self._article_id(a['url']) not in already_ingested
                ]
                stats['articles_new'] += len(new_articles)

                # Scraper les nouveaux (avec limite par dossier)
                for article in new_articles[:max_articles_per_dossier]:
                    try:
                        text_data = await self.fetch_article_text(article['url'])
                        if text_data and text_data.get('text'):
                            article.update(text_data)
                            stats['articles_scraped'] += 1
                    except Exception as e:
                        logger.warning(f"[HERODOTE] Skip article: {e}")
                        stats['errors'] += 1

            except Exception as e:
                logger.warning(f"[HERODOTE] Skip dossier {dossier['id']}: {e}")
                stats['errors'] += 1

        logger.info(
            "[HERODOTE:enrich] %d dossiers, %d articles trouves, "
            "%d nouveaux, %d scrapes",
            stats['dossiers_scanned'], stats['articles_found'],
            stats['articles_new'], stats['articles_scraped']
        )
        return stats

    # ================================================================
    # PARSING HTML
    # ================================================================

    def _parse_article_html(self, html: str, url: str) -> Dict[str, Any]:
        """
        Extrait le contenu textuel d'un article Herodote depuis le HTML brut.
        Le contenu principal est dans les <p> de la zone article.
        """
        result = {
            'url': url,
            'title': '',
            'text': '',
            'date_str': '',
            'year': None,
            'author': '',
            'dossier_title': '',
        }

        # Titre : <title> ou <h1>/<h2>
        title_match = re.search(r'<title>([^<]+)</title>', html)
        if title_match:
            raw_title = strip_html(title_match.group(1))
            # Nettoyer " - Herodote.net"
            result['title'] = re.sub(r'\s*-\s*Herodote\.net\s*$', '', raw_title).strip()

        # Fil d'ariane → dossier parent
        breadcrumb = re.search(
            r'>> R.CITS.*?>\s*>\s*<a[^>]*>([^<]+)</a>', html, re.IGNORECASE
        )
        if breadcrumb:
            result['dossier_title'] = strip_html(breadcrumb.group(1)).strip()

        # Auteur
        author_match = re.search(r'par\s+<[^>]*>([^<]+)</[^>]*>', html)
        if author_match:
            result['author'] = strip_html(author_match.group(1)).strip()

        # Date dans le titre
        date_match = re.search(r'<h2[^>]*class="[^"]*date[^"]*"[^>]*>([^<]+)', html)
        if date_match:
            result['date_str'] = strip_html(date_match.group(1)).strip()

        # Extraire l'annee depuis l'URL ou le titre
        result['year'] = self._extract_year(url, result['title'], result['date_str'])

        # Contenu principal : tous les <p> dans la zone article
        # Exclure les commentaires/reactions (apres "Vos reactions")
        # Couper avant la section commentaires
        article_html = html
        reactions_pos = html.find('Vos r\u00e9actions')
        if reactions_pos == -1:
            reactions_pos = html.find('reactions')
        if reactions_pos > 0:
            article_html = html[:reactions_pos]

        # Extraire paragraphes
        paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', article_html, re.DOTALL)
        text_parts = []
        for p in paragraphs:
            clean = strip_html(p)
            # Filtrer les paragraphes trop courts ou publicitaires
            if len(clean) > 40 and not clean.startswith('Publicit'):
                text_parts.append(clean)

        # Extraire aussi les sections avec titres marques par ■
        section_titles = re.findall(
            r'<[^>]*class="[^"]*inter[^"]*"[^>]*>(.*?)</[^>]*>',
            article_html, re.DOTALL
        )
        for st in section_titles:
            clean = strip_html(st)
            if clean and len(clean) > 5:
                text_parts.append(f"\n## {clean}")

        result['text'] = '\n\n'.join(text_parts)
        return result

    # ================================================================
    # RECHERCHE — via le moteur interne Herodote
    # ================================================================

    async def _search_keyword(self, keyword: str) -> List[Dict[str, Any]]:
        """Recherche un mot-cle via le formulaire Herodote."""
        self._throttle()
        try:
            resp = self.session.get(
                f'{BASE_URL}/recherche.php',
                params={'query': keyword, 'search': 1, 's': 1},
                timeout=30
            )
            resp.raise_for_status()
            self._increment_request_count()

            articles = []
            # Liens de resultats
            pattern = re.compile(
                r'href="(https?://www\.herodote\.net/[^"]*?'
                r'-(?:synthese|article|evenement)-[^"]+\.php)"'
                r'[^>]*>\s*([^<]+)'
            )
            for match in pattern.finditer(resp.text):
                url = match.group(1)
                title = strip_html(match.group(2)).strip()
                if title and len(title) > 10:
                    year = self._extract_year(url, title, '')
                    articles.append({
                        'id': self._article_id(url),
                        'title': title,
                        'url': url,
                        'date': str(year) if year else '',
                        'year': year,
                        'newspaper': 'Herodote.net',
                        'description': title,
                        'source': 'herodote',
                        'relevance_score': 0.5,
                        'keywords_found': [keyword],
                        'metadata': {},
                    })

            return articles

        except Exception as e:
            logger.warning(f"[HERODOTE] Erreur recherche '{keyword}': {e}")
            return []

    # ================================================================
    # UTILITAIRES
    # ================================================================

    def _throttle(self):
        """Rate-limit poli — 1.5s minimum entre requetes."""
        now = time.time()
        elapsed = now - self._last_request_time
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)
        self._last_request_time = time.time()

    def _validate_years_herodote(self, start_year: int, end_year: int) -> bool:
        """Herodote couvre de -3000 a aujourd'hui."""
        try:
            if start_year > end_year:
                return False
            if end_year < -3000 or start_year > 2030:
                return False
            return True
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _article_id(url: str) -> str:
        """Genere un ID stable depuis l'URL."""
        # Extraire la partie significative de l'URL
        path = url.split('herodote.net/')[-1] if 'herodote.net/' in url else url
        path = path.rstrip('.php')
        return hashlib.md5(path.encode()).hexdigest()[:12]

    @staticmethod
    def _extract_year(url: str, title: str, date_str: str) -> Optional[int]:
        """Extrait l'annee depuis l'URL, le titre ou la date."""
        # URL evenement : -evenement-19291024.php
        evt_match = re.search(r'-evenement-(\d{4})\d{4}\.php', url)
        if evt_match:
            return int(evt_match.group(1))

        # Date explicite
        for text in [date_str, title]:
            if not text:
                continue
            # Periode "1929-1945" → prendre la premiere
            period = PERIOD_PATTERN.search(text)
            if period:
                return int(period.group(1))
            # Annee isolee
            years = YEAR_PATTERN.findall(text)
            for y in years:
                yi = int(y)
                if -3000 <= yi <= 2030 and yi != 0:
                    return yi

        return None

    def _score_relevance(
        self,
        article: Dict,
        keywords: List[str],
        start_year: int,
        end_year: int
    ) -> float:
        """Score de pertinence pour le tri."""
        score = 0.3  # Base Herodote

        title = (article.get('title', '') + ' ' +
                 article.get('description', '')).lower()

        # Bonus mots-cles trouves
        kw_found = 0
        for kw in keywords:
            if kw.lower() in title:
                kw_found += 1
        score += min(kw_found * 0.15, 0.45)

        # Bonus si annee dans la periode recherchee
        year = article.get('year')
        if year and start_year <= year <= end_year:
            score += 0.2

        return min(score, 1.0)
