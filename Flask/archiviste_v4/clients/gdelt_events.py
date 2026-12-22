# Flask/archiviste_v4/clients/gdelt_events.py
"""
Client pour GDELT (Global Database of Events, Language, and Tone)
API gratuite — articles géopolitiques mondiaux depuis 1979
"""

from typing import List, Dict, Any
import logging
import requests
import asyncio
import time
from datetime import datetime
from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)


class GDELTEventsClient(BaseArchiveClient):
    """Client pour rechercher des événements géopolitiques via GDELT"""

    def __init__(self):
        super().__init__()
        # GDELT 2.0 Doc API (gratuite, sans clé)
        self.doc_api = "https://api.gdeltproject.org/api/v2/doc/doc"
        # GDELT Events Database 2.0
        self.events_api = "https://api.gdeltproject.org/api/v2/events/events"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Archiviste/1.0',
        })
        self.request_delay = 1.0

    def get_source_name(self) -> str:
        return "gdelt_events"

    def get_reliability_score(self) -> float:
        return 0.82  # Données fiables mais agrégées automatiquement

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche d'événements dans GDELT"""
        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] GDELT: {keywords} ({start_year}-{end_year})")

            all_events = []

            # GDELT limite les recherches historiques à ~3 mois par requête
            # Pour les anciennes périodes, on utilise le Doc API avec mode=artlist
            for keyword in keywords[:2]:
                events = await self._search_doc_api(keyword, start_year, end_year, max_results // 2)
                all_events.extend(events)
                await asyncio.sleep(self.request_delay)

            # Dédupliquer par URL
            seen_urls = set()
            unique_events = []
            for event in all_events:
                url = event.get('url', '')
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    unique_events.append(event)

            logger.info(f"[OK] GDELT: {len(unique_events)} événements trouvés")
            return unique_events[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur GDELT: {e}")
            self._increment_error_count()
            return []

    async def _search_doc_api(
        self,
        keyword: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Recherche via GDELT Doc API"""

        # Format de date GDELT: YYYYMMDDHHmmss
        # Pour les recherches historiques, on limite la plage
        start_date = f"{start_year}0101000000"
        end_date = f"{end_year}1231235959"

        params = {
            'query': keyword,
            'mode': 'artlist',  # Liste d'articles
            'maxrecords': min(max_results, 250),  # GDELT limite à 250
            'startdatetime': start_date,
            'enddatetime': end_date,
            'format': 'json',
            'sort': 'datedesc',
            'timespan': 'FULL',  # Chercher toute la période
        }

        try:
            start_time = time.time()

            response = await asyncio.to_thread(
                self.session.get,
                self.doc_api,
                params=params,
                timeout=18
            )

            elapsed = time.time() - start_time
            logger.info(f"[API] GDELT Doc: {response.status_code} ({elapsed:.1f}s, keyword={keyword})")

            if response.status_code == 429:
                logger.warning("[WARN] GDELT rate limit, attente...")
                await asyncio.sleep(3)
                return []

            if response.status_code != 200:
                logger.warning(f"[WARN] GDELT retourne {response.status_code}")
                return []

            data = response.json()
            articles = data.get('articles', [])

            events = []
            for article in articles:
                try:
                    event = self._parse_gdelt_article(article, keyword)
                    if event:
                        events.append(event)
                except Exception as parse_err:
                    logger.debug(f"Erreur parsing GDELT: {parse_err}")
                    continue

            logger.info(f"[OK] GDELT: {len(events)} articles parsés pour '{keyword}'")
            return events

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête GDELT pour '{keyword}': {e}")
            return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur GDELT pour '{keyword}': {e}")
            return []

    def _parse_gdelt_article(self, article: Dict, keyword: str) -> Dict[str, Any]:
        """Parse un article GDELT en format standardisé"""

        title = article.get('title', 'Article GDELT')
        url = article.get('url', '')
        source_geoloc = article.get('sourcegeoloc', {}) or {}
        source_name = source_geoloc.get('name', '') or article.get('domain', 'GDELT')
        # Pays depuis la géolocalisation GDELT (champ sourcegeoloc.countryname ou sourcecountry)
        country = (source_geoloc.get('countryname', '') or
                   article.get('sourcecountry', '') or '')
        seendate = article.get('seendate', '')
        language = article.get('language', 'unknown')
        social_image = article.get('socialimage', '')

        # Parser la date
        year = None
        date_str = ''
        if seendate:
            try:
                # Format GDELT: 20240115T120000Z
                dt = datetime.strptime(seendate[:8], '%Y%m%d')
                year = dt.year
                date_str = dt.strftime('%Y-%m-%d')
            except (ValueError, TypeError):
                pass

        if not year:
            return None

        # Score de pertinence — vérifie titre ET domaine source
        text = f"{title}".lower()
        domain = article.get('domain', source_name)
        relevance = 0.30  # Base réduite
        if keyword.lower() in text:
            relevance += 0.40  # Forte récompense si keyword dans le titre
        # Bonus pour mots-clés géopolitiques dans le titre
        geo_terms = ['war', 'conflict', 'crisis', 'election', 'sanction', 'treaty',
                     'guerre', 'conflit', 'crise', 'élection', 'sanction', 'traité',
                     'military', 'nuclear', 'peace', 'summit', 'diplomacy',
                     'invasion', 'ceasefire', 'armistice', 'coup', 'protest']
        if any(t in text for t in geo_terms):
            relevance += 0.15
        # Pénalité titres trop courts (< 4 mots = souvent des titres génériques/placeholder)
        if len(title.split()) < 4:
            relevance -= 0.15

        # Description enrichie avec le domaine source
        description = f"[{language.upper()}] {domain} — {title[:150]}" if domain else f"[{language.upper()}] {title[:150]}"

        return {
            'id': f"gdelt_{hash(url)}",
            'title': title[:200],
            'url': url,
            'date': date_str or f"{year}-01-01",
            'year': year,
            'newspaper': source_name[:100],
            'description': description,
            'source': 'gdelt_events',
            'relevance_score': min(relevance, 1.0),
            'keywords_found': [keyword] if keyword.lower() in text else [],
            'metadata': {
                'gdelt_source': source_name,
                'country': country,
                'language': language,
                'thumbnail': social_image,
                'source_type': 'news_aggregator'
            }
        }

    def health_check(self) -> bool:
        """Vérifie si l'API GDELT est accessible"""
        try:
            response = self.session.get(
                self.doc_api,
                params={
                    'query': 'test',
                    'mode': 'artlist',
                    'maxrecords': 1,
                    'format': 'json',
                    'timespan': '1d'
                },
                timeout=10
            )
            return response.status_code == 200
        except Exception:
            return False
