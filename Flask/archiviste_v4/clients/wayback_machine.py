# Flask/archiviste_v4/clients/wayback_machine.py
"""
Client pour Internet Archive (Wayback Machine + Advanced Search)
Recherche full-text dans les collections de journaux et textes archivés
"""

from typing import List, Dict, Any, Optional
import logging
import requests
from datetime import datetime
import time
from urllib.parse import quote_plus, urlparse
import asyncio
import re
from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)


class WaybackMachineClient(BaseArchiveClient):
    """Client pour Internet Archive — recherche full-text via Advanced Search API"""

    def __init__(self):
        super().__init__()
        self.base_url = "https://web.archive.org"
        self.cdx_url = "https://web.archive.org/cdx/search/cdx"
        self.availability_url = "https://archive.org/wayback/available"
        self.search_url = "https://archive.org/advancedsearch.php"

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeoPolAnalyzer/1.0 (Educational Research)',
            'Accept': 'application/json, text/html',
        })
        self.request_delay = 0.5

    def get_source_name(self) -> str:
        return "wayback_machine"

    def get_reliability_score(self) -> float:
        return 0.92

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Recherche full-text via Internet Archive Advanced Search API.
        Cherche dans les collections newspapers et americana.
        """
        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] Internet Archive: {keywords} ({start_year}-{end_year})")

            all_articles = []

            # Recherche principale : mots-clés combinés, strictement dans collections presse
            # On exige au moins 2 mots-clés dans la requête pour éviter les résultats trop larges
            top_keywords = keywords[:5]
            keyword_query = " AND ".join(f'"{kw}"' for kw in top_keywords[:2])
            if len(top_keywords) > 2:
                keyword_query += " OR " + " OR ".join(f'"{kw}"' for kw in top_keywords[2:])

            # collection:americana exclue — fourre-tout (livres, pamphlets, cartes)
            # On cible uniquement les collections clairement presse/périodiques
            query = (
                f'({keyword_query}) AND mediatype:texts AND '
                f'(collection:newspapers OR collection:periodicals OR collection:pub_)'
                f' AND NOT subject:Fiction AND NOT subject:Novel'
            )

            articles = await self._search_advanced(
                query, start_year, end_year, max_results
            )
            all_articles.extend(articles)

            # Fallback : magazine/bulletin/gazette — toujours presse, pas livres
            if len(all_articles) < max_results // 3:
                query_press2 = (
                    f'({keyword_query}) AND mediatype:texts AND '
                    f'(collection:magazine OR collection:bulletin OR collection:gazette OR collection:herald)'
                    f' AND NOT subject:Fiction AND NOT subject:Novel'
                )
                articles_press2 = await self._search_advanced(
                    query_press2, start_year, end_year, max_results // 2
                )
                all_articles.extend(articles_press2)

            # Dédupliquer et trier
            unique_articles = self._deduplicate_articles(all_articles)
            sorted_articles = sorted(
                unique_articles,
                key=lambda x: x.get('relevance_score', 0),
                reverse=True
            )

            logger.info(f"[OK] Internet Archive: {len(sorted_articles)} articles trouvés")
            return sorted_articles[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur Internet Archive: {e}")
            self._increment_error_count()
            return []

    async def _search_advanced(
        self,
        query: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Exécute une recherche via l'API Advanced Search d'Internet Archive"""

        articles = []
        rows_per_page = min(max_results, 50)

        params = {
            'q': f'{query} AND date:[{start_year}-01-01 TO {end_year}-12-31]',
            'fl[]': ['identifier', 'title', 'description', 'date', 'creator', 'collection', 'year', 'subject', 'language'],
            'sort[]': 'date asc',
            'rows': rows_per_page,
            'page': 1,
            'output': 'json',
        }

        request_url = self.search_url

        try:
            start_time = time.time()
            response = await asyncio.to_thread(
                self.session.get, request_url, params=params, timeout=15
            )
            elapsed = time.time() - start_time

            logger.info(f"[API] Internet Archive request: {response.url} ({elapsed:.1f}s, status={response.status_code})")
            response.raise_for_status()

            data = response.json()
            response_data = data.get('response', {})
            docs = response_data.get('docs', [])
            total_found = response_data.get('numFound', 0)

            logger.info(f"[API] Internet Archive: {total_found} résultats totaux, {len(docs)} retournés")

            for doc in docs:
                article = self._parse_ia_document(doc)
                if article:
                    articles.append(article)

            # Page 2 si nécessaire et qu'il reste des résultats
            if total_found > rows_per_page and len(articles) < max_results:
                await asyncio.sleep(self.request_delay)
                params['page'] = 2

                try:
                    response2 = await asyncio.to_thread(
                        self.session.get, request_url, params=params, timeout=15
                    )
                    response2.raise_for_status()
                    data2 = response2.json()
                    docs2 = data2.get('response', {}).get('docs', [])

                    for doc in docs2:
                        article = self._parse_ia_document(doc)
                        if article:
                            articles.append(article)
                except Exception as e:
                    logger.debug(f"Erreur page 2 Internet Archive: {e}")

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête Internet Archive: {e}")
        except Exception as e:
            logger.error(f"[ERROR] Erreur parsing Internet Archive: {e}")

        return articles

    def _parse_ia_document(self, doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse un document de l'API Advanced Search d'Internet Archive"""
        try:
            identifier = doc.get('identifier', '')
            if not identifier:
                return None

            title = doc.get('title', '')
            if isinstance(title, list):
                title = title[0] if title else ''
            if not title:
                title = identifier.replace('_', ' ').replace('-', ' ').title()

            description = doc.get('description', '')
            if isinstance(description, list):
                description = ' '.join(description)
            if description:
                description = strip_html(description)[:500]

            # Date
            date_raw = doc.get('date', '')
            if isinstance(date_raw, list):
                date_raw = date_raw[0] if date_raw else ''
            date_str = str(date_raw)

            year = None
            year_field = doc.get('year', '')
            if year_field:
                if isinstance(year_field, list):
                    year_field = year_field[0]
                try:
                    year = int(str(year_field)[:4])
                except (ValueError, TypeError):
                    pass

            if not year and date_str:
                match = re.search(r'\d{4}', date_str)
                if match:
                    year = int(match.group())

            # Collection
            collection = doc.get('collection', '')
            if isinstance(collection, list):
                collection = ', '.join(collection[:3])

            # Rejeter les items clairement identifiés comme livres/entités non-presse
            collection_lower = collection.lower()
            BOOK_COLLECTIONS = ('openlibrary', 'booksbylanguage', 'gutenberg', 'librivox',
                                 'movies', 'audio', 'software', 'image')
            if any(bc in collection_lower for bc in BOOK_COLLECTIONS):
                return None
            # Accepter seulement si contient une indication presse ou pas de collection connue
            PRESS_COLLECTIONS = ('newspaper', 'periodical', 'magazine', 'gazette', 'herald',
                                  'bulletin', 'pub_', 'americana', 'press')
            has_press_signal = any(pc in collection_lower for pc in PRESS_COLLECTIONS)
            # Si la collection est connue mais pas presse → rejeter
            if collection and not has_press_signal and any(
                bc in collection_lower for bc in ('collection', 'texts')
            ):
                # Trop vague — on garde uniquement si le title/creator suggère un journal
                title_lower = (doc.get('title', '') if isinstance(doc.get('title', ''), str)
                               else (doc.get('title', [''])[0] if doc.get('title') else '')).lower()
                creator_lower = (doc.get('creator', '') if isinstance(doc.get('creator', ''), str)
                                 else (doc.get('creator', [''])[0] if doc.get('creator') else '')).lower()
                press_signals_in_meta = any(
                    p in title_lower or p in creator_lower
                    for p in ('times', 'gazette', 'herald', 'journal', 'tribune', 'post',
                              'daily', 'weekly', 'press', 'news', 'review', 'chronicle')
                )
                if not press_signals_in_meta:
                    return None

            # Creator (auteur/journal)
            creator = doc.get('creator', '')
            if isinstance(creator, list):
                creator = creator[0] if creator else ''

            # Subject
            subject = doc.get('subject', [])
            if isinstance(subject, str):
                subject = [subject]

            # URL
            url = f"https://archive.org/details/{identifier}"

            # Score de pertinence basé sur les métadonnées disponibles
            # Base réduite — les points s'accumulent avec la richesse des métadonnées
            relevance = 0.35
            if description:
                relevance += 0.15
            if creator:
                relevance += 0.10
            if year:
                relevance += 0.10
            if subject:
                relevance += 0.05
            # Bonus si la collection est clairement presse
            press_keywords_in_collection = any(
                p in collection.lower() for p in ['newspaper', 'americana', 'periodical', 'gazette', 'herald', 'bulletin']
            )
            if press_keywords_in_collection:
                relevance += 0.15

            newspaper_name = creator or collection or 'Internet Archive'

            # Extraire le pays depuis les sujets (pour géolocalisation carte)
            language_raw = doc.get('language', '')
            if isinstance(language_raw, list):
                language_raw = language_raw[0] if language_raw else ''
            country_guess = self._guess_country_from_metadata(creator, collection, subject, language_raw)

            # keywords_found : sujets réellement présents dans le titre/description
            kw_in_content = [
                s for s in (subject[:5] if subject else [])
                if isinstance(s, str) and s.lower() in f"{title} {description}".lower()
            ]

            return {
                'id': f"ia_{identifier}",
                'title': title[:200],
                'url': url,
                'original_url': url,
                'date': date_str or (f"{year}-01-01" if year else ''),
                'year': year or 0,
                'newspaper': newspaper_name[:100],
                'description': description or f"Document archivé: {title}",
                'source': 'wayback_machine',
                'relevance_score': min(relevance, 1.0),
                'keywords_found': kw_in_content,
                'metadata': {
                    'archive_source': 'internet_archive',
                    'identifier': identifier,
                    'collection': collection,
                    'creator': creator,
                    'country': country_guess,
                    'language': language_raw,
                }
            }

        except Exception as e:
            logger.debug(f"Erreur parsing document IA: {e}")
            return None

    @staticmethod
    def _guess_country_from_metadata(creator: str, collection: str, subject: list, language: str) -> str:
        """Détermine le pays probable à partir des métadonnées pour la carte."""
        text = f"{creator} {collection} {' '.join(subject[:5]) if subject else ''}".lower()
        # Mapping explicites
        if any(k in text for k in ('france', 'français', 'french', 'paris', 'lyon', 'marseille')):
            return 'France'
        if any(k in text for k in ('united states', 'american', 'new york', 'washington', 'chicago')):
            return 'United States'
        if any(k in text for k in ('united kingdom', 'british', 'england', 'london', 'guardian')):
            return 'United Kingdom'
        if any(k in text for k in ('germany', 'deutsch', 'berlin', 'münchen')):
            return 'Germany'
        if any(k in text for k in ('russia', 'soviet', 'moscow', 'ussr')):
            return 'Russia'
        if any(k in text for k in ('china', 'chinese', 'beijing', 'shanghai')):
            return 'China'
        if any(k in text for k in ('japan', 'japanese', 'tokyo')):
            return 'Japan'
        if any(k in text for k in ('spain', 'spanish', 'madrid', 'espagne')):
            return 'Spain'
        if any(k in text for k in ('italy', 'italian', 'rome', 'italie')):
            return 'Italy'
        # Fallback sur la langue
        lang_to_country = {'fr': 'France', 'en': 'United States', 'de': 'Germany',
                           'es': 'Spain', 'it': 'Italy', 'ru': 'Russia', 'zh': 'China',
                           'ja': 'Japan', 'pt': 'Portugal', 'nl': 'Netherlands',
                           'pl': 'Poland', 'ar': 'Egypt'}
        if language and language[:2] in lang_to_country:
            return lang_to_country[language[:2]]
        return ''

    async def _get_snapshots_for_url(
        self,
        url: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """
        Fallback : récupère les snapshots d'une URL via l'API CDX.
        Gardé pour usage direct sur des URLs spécifiques.
        """
        snapshots = []

        try:
            params = {
                'url': url,
                'output': 'json',
                'fl': 'timestamp,original,statuscode,mimetype,length',
                'from': str(start_year),
                'to': str(end_year),
                'filter': 'statuscode:200',
                'collapse': 'timestamp:6',
                'limit': max_results
            }

            response = await asyncio.to_thread(
                self.session.get, self.cdx_url, params=params, timeout=12
            )
            response.raise_for_status()

            data = response.json()

            if len(data) > 1:
                headers = data[0]
                for row in data[1:]:
                    snapshot = dict(zip(headers, row))
                    snapshots.append(snapshot)

        except requests.RequestException as e:
            logger.debug(f"Erreur CDX API pour {url}: {e}")
        except Exception as e:
            logger.debug(f"Erreur parsing snapshots: {e}")

        return snapshots

    def _deduplicate_articles(self, articles: List[Dict]) -> List[Dict]:
        """Déduplique les articles par ID ou URL"""
        seen = set()
        unique_articles = []

        for article in articles:
            key = article.get('id', article.get('url', ''))
            if key and key not in seen:
                seen.add(key)
                unique_articles.append(article)

        return unique_articles

    def check_url_availability(self, url: str) -> Dict[str, Any]:
        """Vérifie si une URL est disponible dans Wayback Machine"""
        try:
            params = {'url': url}
            response = self.session.get(self.availability_url, params=params, timeout=10)
            response.raise_for_status()

            data = response.json()

            if 'archived_snapshots' in data and data['archived_snapshots']:
                closest = data['archived_snapshots'].get('closest', {})
                return {
                    'available': closest.get('available', False),
                    'url': closest.get('url', ''),
                    'timestamp': closest.get('timestamp', ''),
                    'status': closest.get('status', '')
                }

            return {'available': False}

        except Exception as e:
            logger.debug(f"Erreur vérification disponibilité: {e}")
            return {'available': False, 'error': str(e)}

    def get_url_history(self, url: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Récupère l'historique des snapshots d'une URL spécifique"""
        try:
            params = {
                'url': url,
                'output': 'json',
                'fl': 'timestamp,statuscode',
                'filter': 'statuscode:200',
                'limit': limit
            }

            response = self.session.get(self.cdx_url, params=params, timeout=12)
            response.raise_for_status()

            data = response.json()

            history = []
            if len(data) > 1:
                headers = data[0]
                for row in data[1:]:
                    snapshot = dict(zip(headers, row))
                    timestamp = snapshot.get('timestamp', '')
                    year = int(timestamp[:4]) if len(timestamp) >= 4 else None

                    if year:
                        history.append({
                            'year': year,
                            'timestamp': timestamp,
                            'url': f"https://web.archive.org/web/{timestamp}/{url}"
                        })

            return history

        except Exception as e:
            logger.error(f"Erreur récupération historique: {e}")
            return []

    def health_check(self) -> bool:
        """Vérifie si Internet Archive est opérationnel"""
        try:
            response = self.session.get(
                self.search_url,
                params={'q': 'test', 'rows': 1, 'output': 'json'},
                timeout=10
            )
            return response.status_code == 200
        except Exception:
            return False
