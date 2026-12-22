# Flask/archiviste_v4/clients/dbpedia_events.py
"""
Client pour DBpedia — Événements historiques depuis Wikipedia
API gratuite SPARQL (endpoint public)
"""

from typing import List, Dict, Any
import logging
import requests
import asyncio
import time
import unicodedata
from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)


class DBpediaEventsClient(BaseArchiveClient):
    """Client pour rechercher des événements historiques via DBpedia SPARQL"""

    def __init__(self):
        super().__init__()
        self.endpoint = "https://dbpedia.org/sparql"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Archiviste/1.0 (research@example.com)',
            'Accept': 'application/sparql-results+json',
        })
        self.request_delay = 1.5

    def get_source_name(self) -> str:
        return "dbpedia_events"

    def get_reliability_score(self) -> float:
        return 0.80  # Wikipedia-based, fiable mais pas primaire

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche d'événements dans DBpedia"""
        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] DBpedia: {keywords} ({start_year}-{end_year})")

            all_events = []

            for keyword in keywords[:2]:
                events = await self._search_events(keyword, start_year, end_year, max_results // 2)
                all_events.extend(events)
                await asyncio.sleep(self.request_delay)

            # Dédupliquer
            seen_uris = set()
            unique_events = []
            for event in all_events:
                uri = event.get('id', '')
                if uri and uri not in seen_uris:
                    seen_uris.add(uri)
                    unique_events.append(event)

            logger.info(f"[OK] DBpedia: {len(unique_events)} événements trouvés")
            return unique_events[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur DBpedia: {e}")
            self._increment_error_count()
            return []

    @staticmethod
    def _normalize_for_sparql(text: str) -> str:
        """P6 — Normalise les accents pour SPARQL (é→e, etc.)"""
        nfkd = unicodedata.normalize('NFD', text)
        return ''.join(c for c in nfkd if not unicodedata.combining(c))

    @staticmethod
    def _escape_sparql_string(value: str) -> str:
        """Échappe les guillemets pour éviter toute injection SPARQL"""
        return value.replace('\\', '\\\\').replace('"', '\\"')

    async def _search_events(
        self,
        keyword: str,
        start_year: int,
        end_year: int,
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Recherche d'événements via SPARQL DBpedia"""

        # P6 — Normaliser les accents pour éviter les échecs silencieux
        keyword_ascii = self._escape_sparql_string(self._normalize_for_sparql(keyword.lower()))
        keyword_lower = self._escape_sparql_string(keyword.lower())

        # Le FILTER de période doit être HORS du bloc OPTIONAL pour être effectif.
        # Avec OPTIONAL + FILTER intérieur, les événements sans date ou hors-période
        # sont retournés avec ?date non-lié, ce qui contourne le filtre temporel.
        # Ici : si ?date est lié, elle doit être dans la période ; sinon on accepte
        # (la détection d'année dans le label prendra le relais dans _parse_sparql_result).
        sparql_query = f"""
        SELECT ?event ?eventLabel ?eventDescription ?date ?location ?country WHERE {{
          ?event a dbo:Event .
          ?event rdfs:label ?eventLabel .
          FILTER(LANG(?eventLabel) = "fr" || LANG(?eventLabel) = "en")
          FILTER(CONTAINS(LCASE(?eventLabel), "{keyword_ascii}") || CONTAINS(LCASE(?eventLabel), "{keyword_lower}"))

          OPTIONAL {{ ?event dbo:date ?date . }}
          OPTIONAL {{ ?event dbo:location ?location . }}
          OPTIONAL {{ ?event dbo:country ?country . }}
          OPTIONAL {{ ?event dbo:abstract ?eventDescription . FILTER(LANG(?eventDescription) = "fr" || LANG(?eventDescription) = "en") }}

          FILTER(!BOUND(?date) || (YEAR(?date) >= {start_year} && YEAR(?date) <= {end_year}))
        }}
        LIMIT {max_results}
        """

        try:
            start_time = time.time()

            # P8 — Retry avec backoff sur 429/503
            async def do_request():
                resp = await asyncio.to_thread(
                    self.session.get,
                    self.endpoint,
                    params={
                        'query': sparql_query,
                        'format': 'application/sparql-results+json'
                    },
                    timeout=7  # P2 — réduit pour tenir dans le timeout 8s
                )
                resp.raise_for_status()
                return resp

            response = await self._retry_request(do_request, max_retries=2)

            elapsed = time.time() - start_time
            logger.info(f"[API] DBpedia SPARQL: {response.status_code} ({elapsed:.1f}s, keyword={keyword})")

            data = response.json()

            results = data.get('results', {}).get('bindings', [])
            events = []

            for item in results:
                try:
                    event = self._parse_sparql_result(item, keyword, start_year, end_year)
                    if event:
                        events.append(event)
                except Exception as parse_err:
                    logger.debug(f"Erreur parsing DBpedia item: {parse_err}")
                    continue

            logger.info(f"[OK] DBpedia: {len(events)} événements parsés pour '{keyword}'")
            return events

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête DBpedia pour '{keyword}': {e}")
            return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur DBpedia pour '{keyword}': {e}")
            return []

    def _parse_sparql_result(self, item: Dict, keyword: str, start_year: int, end_year: int) -> Dict[str, Any]:
        """Parse un résultat SPARQL DBpedia"""

        event_uri = item.get('event', {}).get('value', '')
        label = item.get('eventLabel', {}).get('value', 'Événement historique')
        description = item.get('eventDescription', {}).get('value', '')
        date_str = item.get('date', {}).get('value', '')
        location = item.get('location', {}).get('value', '').split('/')[-1].replace('_', ' ')
        country = item.get('country', {}).get('value', '').split('/')[-1].replace('_', ' ')

        # Extraire l'année
        year = None
        if date_str:
            try:
                year = int(date_str[:4])
            except (ValueError, TypeError):
                pass

        # Si pas de date dans DBpedia, essayer d'extraire du label (ex: "1979 Iranian Revolution")
        if not year:
            import re
            year_match = re.search(r'\b(1[89]\d{2}|20[0-2]\d)\b', label)
            if year_match:
                year = int(year_match.group())
                # Vérifier que c'est dans la période
                if not (start_year <= year <= end_year):
                    return None
            else:
                return None

        # Extraire le nom de la ressource DBpedia
        resource_name = event_uri.split('/')[-1] if event_uri else f'unknown_{hash(label)}'

        # URL DBpedia
        url = event_uri if event_uri.startswith('http') else f"http://dbpedia.org/resource/{resource_name}"

        # Description enrichie
        full_desc = description[:300] if description else f"Événement historique — {keyword}"
        if location and location not in full_desc:
            full_desc += f" | Lieu: {location}"
        if country and country not in full_desc:
            full_desc += f" | Pays: {country}"

        # Score de pertinence — base réduite car source encyclopédique (pas presse)
        text = f"{label} {description}".lower()
        relevance = 0.20  # Base très basse : graphe de connaissances ≠ articles de presse
        if keyword.lower() in text:
            relevance += 0.40  # Forte récompense si keyword précisément trouvé
        geo_terms = ['war', 'revolution', 'treaty', 'crisis', 'battle', 'election',
                     'guerre', 'révolution', 'traité', 'crise', 'bataille', 'élection',
                     'invasion', 'sanction', 'diplomacy', 'diplomatie']
        if any(t in text for t in geo_terms):
            relevance += 0.15

        return {
            'id': f"dbpedia_{resource_name}",
            'title': label,
            'url': url,
            'date': date_str[:10] if date_str else f"{year}-01-01",
            'year': year,
            'newspaper': f"DBpedia ({country or location or 'International'})",
            'description': full_desc,
            'source': 'dbpedia_events',
            'relevance_score': min(relevance, 1.0),
            'keywords_found': [keyword] if keyword.lower() in text else [],
            'metadata': {
                'dbpedia_uri': event_uri,
                'location': location,
                'country': country,
                'source_type': 'knowledge_graph'
            }
        }

    def health_check(self) -> bool:
        """Vérifie si le endpoint DBpedia est accessible"""
        try:
            test_query = "SELECT ?s WHERE { ?s a dbo:Event . } LIMIT 1"
            response = self.session.get(
                self.endpoint,
                params={
                    'query': test_query,
                    'format': 'application/sparql-results+json'
                },
                timeout=10
            )
            return response.status_code == 200
        except Exception:
            return False
