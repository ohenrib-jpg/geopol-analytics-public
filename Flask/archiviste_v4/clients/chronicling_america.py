# Flask/archiviste_v4/clients/chronicling_america.py
"""
Client pour Chronicling America (Library of Congress)
Recherche full-text OCR dans les journaux américains 1777-1963
API : chroniclingamerica.loc.gov/search/pages/results/
"""

from typing import List, Dict, Any
import logging
import requests
from datetime import datetime
import time
from urllib.parse import quote_plus
import asyncio
import re
from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)


class ChroniclingAmericaClient(BaseArchiveClient):
    """Client pour Chronicling America — recherche full-text OCR"""

    def __init__(self):
        super().__init__()
        self.base_url = "https://chroniclingamerica.loc.gov"
        self.search_url = "https://chroniclingamerica.loc.gov/search/pages/results/"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeoPolAnalyzer/1.0 (Educational Research)',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
        })
        self.request_delay = 1

    def get_source_name(self) -> str:
        return "chronicling_america"

    def get_reliability_score(self) -> float:
        return 0.90

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Recherche full-text OCR dans Chronicling America.
        Couvre 1777-1963.
        """
        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] Chronicling America recherche: {keywords} ({start_year}-{end_year})")

            # Chronicling America couvre 1777-1963
            if start_year > 1963:
                logger.info(f"[SKIP] Chronicling America: période {start_year}-{end_year} hors limites (max 1963)")
                return []

            # Clamp aux limites valides
            start_year = max(1777, start_year)
            end_year = min(end_year, 1963)

            if not keywords:
                return []

            all_articles = []
            search_keywords = keywords[:3]  # 3 mots-clés au lieu de 2
            per_keyword = max(1, max_results // len(search_keywords))

            for keyword in search_keywords:
                articles = await self._search_keyword_period(keyword, start_year, end_year, per_keyword)
                all_articles.extend(articles)
                await asyncio.sleep(self.request_delay)

            unique_articles = self._deduplicate_articles(all_articles)

            logger.info(f"[OK] Chronicling America: {len(unique_articles)} articles trouvés")
            return unique_articles[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur Chronicling America: {e}")
            self._increment_error_count()
            return []

    async def _search_keyword_period(
        self,
        keyword: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Recherche full-text OCR pour un mot-clé"""

        articles = []

        # API Chronicling America : recherche full-text OCR
        params = {
            'andtext': keyword,
            'dateFilterType': 'yearRange',
            'date1': str(start_year),
            'date2': str(end_year),
            'format': 'json',
            'page': 1,
        }

        try:
            start_time = time.time()
            response = await asyncio.to_thread(
                self.session.get, self.search_url, params=params,
                timeout=15, allow_redirects=True
            )
            elapsed = time.time() - start_time

            logger.info(f"[API] Chronicling America request: {response.url} ({elapsed:.1f}s, status={response.status_code})")
            response.raise_for_status()

            data = response.json()

            total_items = data.get('totalItems', 0)
            items = data.get('items', [])

            logger.info(f"[API] Chronicling America: {total_items} résultats totaux, {len(items)} retournés")

            for item in items[:max_results]:
                try:
                    article = self._parse_chronam_item(item, keyword)
                    if article:
                        articles.append(article)
                except Exception as parse_error:
                    logger.debug(f"Erreur parsing article ChronAm: {parse_error}")
                    continue

            # Page 2 si nécessaire
            if total_items > len(items) and len(articles) < max_results:
                await asyncio.sleep(self.request_delay)
                params['page'] = 2

                try:
                    response2 = await asyncio.to_thread(
                        self.session.get, self.search_url, params=params,
                        timeout=15, allow_redirects=True
                    )
                    response2.raise_for_status()
                    data2 = response2.json()
                    items2 = data2.get('items', [])

                    for item in items2:
                        try:
                            article = self._parse_chronam_item(item, keyword)
                            if article:
                                articles.append(article)
                        except Exception:
                            continue
                except Exception as e:
                    logger.debug(f"Erreur page 2 Chronicling America: {e}")

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête Chronicling America pour '{keyword}': {e}")
            return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur recherche Chronicling America pour '{keyword}': {e}")
            return []

        return articles

    def _parse_chronam_item(self, item: Dict, keyword: str) -> Dict[str, Any]:
        """Parse un item de l'API Chronicling America (search/pages/results)"""
        try:
            # Titre : format typique "Newspaper Title. (City, State) YYYY-MM-DD [p PAGE]"
            raw_title = item.get('title', '')
            if isinstance(raw_title, list):
                raw_title = raw_title[0] if raw_title else ''

            # Extraire le nom du journal du titre
            newspaper = 'American Newspaper'
            if raw_title and '.' in raw_title:
                newspaper = raw_title.split('.')[0].strip()
            elif raw_title:
                newspaper = raw_title[:60]

            # URL directe vers la page du journal
            url = item.get('url', item.get('id', ''))
            if url and not url.startswith('http'):
                url = f"{self.base_url}{url}"

            # Date
            date_str = item.get('date', '')
            year = None
            if date_str:
                # Format YYYYMMDD ou YYYY-MM-DD
                match = re.search(r'(\d{4})', str(date_str))
                if match:
                    year = int(match.group(1))
                # Reformater en YYYY-MM-DD si format YYYYMMDD
                if len(str(date_str)) == 8 and str(date_str).isdigit():
                    date_str = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

            # Texte OCR (extrait)
            ocr_text = item.get('ocr_eng', item.get('ocr_fra', ''))
            if isinstance(ocr_text, list):
                ocr_text = ' '.join(ocr_text)

            description = ''
            if ocr_text:
                # Prendre un extrait autour du keyword si possible
                description = self._extract_context(ocr_text, keyword, max_len=300)

            if not description:
                description = f"Page de journal américain contenant '{keyword}'"

            # Titre affiché plus informatif
            display_title = raw_title[:150] if raw_title else f"{newspaper} — {keyword}"

            relevance = self._calculate_relevance(display_title, description, keyword)

            return {
                'id': f"chronam_{hash(url)}",
                'title': display_title,
                'url': url,
                'date': date_str or (f"{year}-01-01" if year else ''),
                'year': year or 0,
                'newspaper': newspaper[:100],
                'description': description,
                'source': 'chronicling_america',
                'relevance_score': relevance,
                'keywords_found': [keyword],
                'metadata': {
                    'archive_source': 'chronicling_america',
                    'language': 'en',
                    'ocr_available': bool(ocr_text),
                    'has_ocr_text': len(ocr_text) > 0 if ocr_text else False,
                }
            }
        except Exception as e:
            logger.debug(f"Erreur parsing ChronAm item: {e}")
            return None

    def _extract_context(self, text: str, keyword: str, max_len: int = 300) -> str:
        """Extrait un passage du texte OCR autour du mot-clé"""
        text_lower = text.lower()
        keyword_lower = keyword.lower()

        pos = text_lower.find(keyword_lower)
        if pos >= 0:
            # Centrer autour du mot-clé
            start = max(0, pos - max_len // 2)
            end = min(len(text), pos + len(keyword) + max_len // 2)
            excerpt = text[start:end].strip()
            if start > 0:
                excerpt = "..." + excerpt
            if end < len(text):
                excerpt = excerpt + "..."
            return excerpt

        # Sinon retourner le début
        return text[:max_len].strip() + ("..." if len(text) > max_len else "")

    def _calculate_relevance(self, title: str, text: str, keyword: str) -> float:
        """Calcule le score de pertinence"""
        content = f"{title} {text}".lower()
        keyword_lower = keyword.lower()

        base_score = 0.4 if keyword_lower in content else 0.2
        keyword_count = content.count(keyword_lower)
        base_score += min(keyword_count * 0.15, 0.4)

        return min(base_score, 1.0)

    def _deduplicate_articles(self, articles: List[Dict]) -> List[Dict]:
        """Dé-duplique les articles par URL"""
        seen_urls = set()
        unique_articles = []

        for article in articles:
            url = article.get('url', '')
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique_articles.append(article)

        return unique_articles

    def health_check(self) -> bool:
        """Vérifie si le service est opérationnel"""
        try:
            response = self.session.get(self.base_url, timeout=10)
            return response.status_code == 200
        except:
            return True
