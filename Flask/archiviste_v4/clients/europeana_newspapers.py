# Flask/archiviste_v4/clients/europeana_newspapers.py
"""
Client pour Europeana Newspapers
Archives de journaux européens
"""

from typing import List, Dict, Any
import logging
import requests
from datetime import datetime
import time
import asyncio
from urllib.parse import quote_plus
import os
from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)


class EuropeanaNewspapersClient(BaseArchiveClient):
    """Client pour Europeana Newspapers — requêtes simplifiées"""

    def __init__(self):
        self.api_key = os.getenv('EUROPEANA_API_KEY', '')
        super().__init__()
        self.base_url = "https://api.europeana.eu"
        self.search_url = "https://api.europeana.eu/record/v2/search.json"

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json',
        })
        self.request_delay = 1

    def get_source_name(self) -> str:
        return "europeana_newspapers"

    def get_reliability_score(self) -> float:
        return 0.85 if self.api_key else 0.75

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche dans Europeana Newspapers"""
        if not self.api_key:
            logger.warning("[WARN] Europeana API key manquante (EUROPEANA_API_KEY) - source inactive")
            return []

        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] Europeana recherche: {keywords} ({start_year}-{end_year})")

            all_articles = []

            for keyword in keywords[:3]:
                articles = await self._search_keyword_period(
                    keyword, start_year, end_year, max(1, max_results // max(len(keywords[:3]), 1))
                )
                all_articles.extend(articles)
                await asyncio.sleep(self.request_delay)

            unique_articles = self._deduplicate_articles(all_articles)

            logger.info(f"[OK] Europeana: {len(unique_articles)} articles trouvés")
            return unique_articles[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur Europeana: {e}")
            self._increment_error_count()
            return []

    async def _search_keyword_period(
        self,
        keyword: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Recherche simplifiée pour un mot-clé — sans filtre PROVIDER"""

        articles = []
        rows = max(min(max_results, 50), 1)  # Garantir au moins 1 résultat demandé

        # Requête ciblée presse : keyword + TYPE:TEXT + YEAR + filtre DATA_PROVIDER journaux
        params = {
            'wskey': self.api_key,
            'query': f'"{keyword}"',
            'qf': [
                'TYPE:TEXT',
                f'YEAR:[{start_year} TO {end_year}]',
                # Restreindre aux fournisseurs de type presse/bibliothèque numérique
                # PROVIDER:Europeana Newspapers cible le projet EU de numérisation presse
                'PROVIDER:Europeana Newspapers',
            ],
            'rows': rows,
            'start': 1,
            'profile': 'standard',
        }

        try:
            start_time = time.time()
            response = await asyncio.to_thread(
                self.session.get, self.search_url, params=params, timeout=15
            )
            elapsed = time.time() - start_time

            logger.info(f"[API] Europeana request: {response.url} ({elapsed:.1f}s, status={response.status_code})")
            response.raise_for_status()

            data = response.json()
            total_results = data.get('totalResults', 0)
            items = data.get('items', [])

            logger.info(f"[API] Europeana: {total_results} résultats totaux, {len(items)} retournés")

            for item in items:
                try:
                    article = self._parse_article_item(item, keyword)
                    if article:
                        articles.append(article)
                except Exception as parse_error:
                    logger.debug(f"Erreur parsing article: {parse_error}")
                    continue

            # Si moins de 3 résultats avec filtre PROVIDER strict, retenter sans filtre PROVIDER
            if len(articles) < 3 and 'PROVIDER:Europeana Newspapers' in params.get('qf', []):
                try:
                    params_broad = dict(params)
                    params_broad['qf'] = [q for q in params['qf'] if not q.startswith('PROVIDER:')]
                    params_broad['rows'] = rows
                    params_broad['start'] = 1
                    await asyncio.sleep(self.request_delay)
                    response_broad = await asyncio.to_thread(
                        self.session.get, self.search_url, params=params_broad, timeout=15
                    )
                    if response_broad.status_code == 200:
                        items_broad = response_broad.json().get('items', [])
                        for item in items_broad:
                            try:
                                article = self._parse_article_item(item, keyword)
                                if article:
                                    articles.append(article)
                            except Exception:
                                continue
                        logger.info(f"[API] Europeana fallback (sans PROVIDER): {len(items_broad)} items")
                except Exception as e:
                    logger.debug(f"Europeana fallback échoué: {e}")

            # Pagination : page 2 si il reste des résultats
            if total_results > rows and len(articles) < max_results:
                await asyncio.sleep(self.request_delay)
                params['start'] = rows + 1

                try:
                    response2 = await asyncio.to_thread(
                        self.session.get, self.search_url, params=params, timeout=15
                    )
                    response2.raise_for_status()
                    data2 = response2.json()
                    items2 = data2.get('items', [])

                    for item in items2:
                        try:
                            article = self._parse_article_item(item, keyword)
                            if article:
                                articles.append(article)
                        except Exception:
                            continue
                except Exception as e:
                    logger.debug(f"Erreur page 2 Europeana: {e}")

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête Europeana pour '{keyword}': {e}")
        except Exception as e:
            logger.error(f"[ERROR] Erreur recherche Europeana pour '{keyword}': {e}")

        return articles

    def _parse_article_item(self, item: Dict, keyword: str) -> Dict[str, Any]:
        """Parse un item d'article Europeana"""

        try:
            # ID
            article_id = item.get('id', '')
            if article_id.startswith('/'):
                article_id = f"https://www.europeana.eu{article_id}"

            # Titre
            title = ''
            if item.get('title'):
                title = item['title'][0] if isinstance(item['title'], list) else item['title']
            if not title:
                title = f"Article — {keyword}"

            # URL
            url = item.get('guid', article_id)

            # Date / Année
            date_str = ""
            year = None

            if item.get('year'):
                year_data = item['year'][0] if isinstance(item['year'], list) else item['year']
                date_str = str(year_data)
                try:
                    year = int(str(year_data)[:4])
                except (ValueError, TypeError):
                    pass

            # Journal / Data provider
            newspaper = "Journal européen"
            provider = None
            if item.get('dataProvider'):
                provider = item['dataProvider'][0] if isinstance(item['dataProvider'], list) else item['dataProvider']
                newspaper = provider

            # Description
            description = ""
            if item.get('dcDescription'):
                desc = item['dcDescription'][0] if isinstance(item['dcDescription'], list) else item['dcDescription']
                clean_desc = strip_html(str(desc))
                description = clean_desc[:300] + "..." if len(clean_desc) > 300 else clean_desc

            # Thumbnail
            thumbnail = None
            if item.get('edmPreview'):
                preview = item['edmPreview']
                thumbnail = preview[0] if isinstance(preview, list) else preview

            # Filtre pertinence : exige la présence du keyword dans titre ou description
            if not self._is_relevant(title, description, keyword):
                return None

            # keywords_found : honnête — seulement si keyword trouvé dans le contenu
            content_lower = f"{title} {description}".lower()
            keywords_found = [keyword] if keyword.lower() in content_lower else []

            # Extraire le pays depuis les métadonnées Europeana
            countries = item.get('country', [])
            country_str = countries[0] if isinstance(countries, list) and countries else (
                countries if isinstance(countries, str) else ''
            )

            # Score de pertinence
            relevance_score = self._calculate_relevance(title, description, keyword)

            return {
                'id': article_id,
                'title': title[:200],
                'url': url,
                'date': date_str,
                'year': year,  # None si pas de date — sera filtré par le hard-filter période
                'newspaper': newspaper[:100],
                'description': description or f"Document historique — {keyword}",
                'source': 'europeana_newspapers',
                'relevance_score': relevance_score,
                'keywords_found': keywords_found,
                'thumbnail': thumbnail,
                'metadata': {
                    'archive_source': 'europeana_newspapers',
                    'data_provider': item.get('dataProvider', []),
                    'country': country_str,
                    'type': item.get('type', 'TEXT'),
                    'language': item.get('language', []),
                }
            }

        except Exception as e:
            logger.debug(f"Erreur parsing Europeana item: {e}")
            return None

    def _is_relevant(self, title: str, description: str, keyword: str) -> bool:
        """Filtre de pertinence : le keyword doit être présent dans titre ou description.
        Cas spéciaux : si pas de description du tout, on accepte (métadonnées incomplètes).
        """
        content = f"{title} {description}".lower()
        keyword_lower = keyword.lower()

        # Règle principale : keyword présent → accepté
        if keyword_lower in content:
            return True

        # Items sans description ni titre → on ne peut pas juger, rejeter par précaution
        if not title and not description:
            return False

        # Items avec titre mais sans description : accepter seulement si termes géopolitiques
        # forts (pas juste "politique", trop générique)
        if not description:
            strong_geo_terms = [
                'guerre', 'war', 'conflit', 'conflict', 'crise', 'crisis',
                'invasion', 'révolution', 'revolution', 'traité', 'treaty',
                'bataille', 'battle', 'armistice', 'ceasefire',
            ]
            return any(t in title.lower() for t in strong_geo_terms)

        return False

    def _calculate_relevance(self, title: str, text: str, keyword: str) -> float:
        """Calcule le score de pertinence"""
        content = f"{title} {text}".lower()
        keyword_lower = keyword.lower()

        # Score basé sur la présence du mot-clé
        # 0.0 si absent (éliminé par _is_relevant de toute façon sauf cas sans description)
        base_score = 0.4 if keyword_lower in content else 0.0

        # Bonus pour fréquence du mot-clé
        keyword_count = content.count(keyword_lower)
        base_score += min(keyword_count * 0.15, 0.3)

        # Bonus pour termes géopolitiques
        geopolitical_terms = [
            'politique', 'gouvernement', 'diplomatie', 'traité', 'guerre',
            'conflit', 'économie', 'commerce', 'international',
            'politics', 'government', 'diplomacy', 'treaty', 'war',
            'conflict', 'economy', 'trade', 'international'
        ]
        geo_matches = sum(1 for t in geopolitical_terms if t in content)
        base_score += min(geo_matches * 0.05, 0.15)

        return min(base_score, 1.0)

    def _deduplicate_articles(self, articles: List[Dict]) -> List[Dict]:
        """Dé-duplique les articles par ID"""
        seen_ids = set()
        unique_articles = []

        for article in articles:
            article_id = article.get('id', '')
            if article_id and article_id not in seen_ids:
                seen_ids.add(article_id)
                unique_articles.append(article)

        return unique_articles

    def health_check(self) -> bool:
        """Vérifie si le service est opérationnel"""
        try:
            test_params = {
                'wskey': self.api_key if self.api_key else 'anonymous',
                'query': 'newspaper',
                'rows': 1
            }
            response = self.session.get(self.search_url, params=test_params, timeout=10)
            return response.status_code == 200
        except:
            return False
