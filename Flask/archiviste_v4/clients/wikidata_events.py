# Flask/archiviste_v4/clients/wikidata_events.py
"""
Client pour Wikidata SPARQL — Événements historiques structurés
API gratuite et illimitée (endpoint SPARQL public)
"""

from typing import List, Dict, Any
import logging
import requests
import asyncio
import time
import unicodedata
from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)


class WikidataEventsClient(BaseArchiveClient):
    """Client pour rechercher des événements historiques via Wikidata SPARQL"""

    # Mapping mots-clés français → propriétés Wikidata Q-items
    KEYWORD_TO_QID = {
        'guerre': 'Q350604',      # war
        'conflit': 'Q180684',     # conflict
        'bataille': 'Q178561',    # battle
        'traité': 'Q131569',      # treaty
        'diplomatie': 'Q188987',  # diplomacy
        'révolution': 'Q10931',   # revolution
        'crise': 'Q849919',       # crisis
        'économie': 'Q8134',      # economics
        'élection': 'Q40231',     # election
        'sanction': 'Q1775066',   # sanction
        'terrorisme': 'Q7283',    # terrorism
        'paix': 'Q454',          # peace
        'invasion': 'Q660676',    # invasion
        'accord': 'Q1261561',     # agreement
        'alliance': 'Q11188308',  # alliance
    }

    def __init__(self):
        super().__init__()
        self.endpoint = "https://query.wikidata.org/sparql"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Archiviste/1.0 (research@example.com)',
            'Accept': 'application/sparql-results+json',
        })
        self.request_delay = 1.5  # Wikidata rate limit: ~5 req/s max

    def get_source_name(self) -> str:
        return "wikidata_events"

    def get_reliability_score(self) -> float:
        return 0.88  # Données structurées fiables mais pas d'articles de presse

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche d'événements historiques dans Wikidata"""
        self._increment_request_count()

        try:
            logger.info(f"[SEARCH] Wikidata: {keywords} ({start_year}-{end_year})")

            all_events = []

            # Recherche par mot-clé principal (limite Wikidata: ~500 résultats max)
            for keyword in keywords[:2]:
                events = await self._search_events(keyword, start_year, end_year, max_results // 2)
                all_events.extend(events)
                await asyncio.sleep(self.request_delay)

            # Dédupliquer
            seen_ids = set()
            unique_events = []
            for event in all_events:
                eid = event.get('id', '')
                if eid and eid not in seen_ids:
                    seen_ids.add(eid)
                    unique_events.append(event)

            logger.info(f"[OK] Wikidata: {len(unique_events)} événements trouvés")
            return unique_events[:max_results]

        except Exception as e:
            logger.error(f"[ERROR] Erreur Wikidata: {e}")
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
        """Recherche d'événements via SPARQL"""

        # P6 — Normaliser les accents pour éviter les échecs silencieux SPARQL
        keyword_ascii = self._escape_sparql_string(self._normalize_for_sparql(keyword.lower()))
        keyword_lower = self._escape_sparql_string(keyword.lower())

        # Chercher sur P585 (point in time) ET P580 (start time) pour couvrir plus d'événements
        sparql_query = f"""
        SELECT ?event ?eventLabel ?eventDescription ?date ?locationLabel ?countryLabel WHERE {{
          {{
            ?event wdt:P585 ?date .
          }} UNION {{
            ?event wdt:P580 ?date .
          }}
          FILTER(YEAR(?date) >= {start_year} && YEAR(?date) <= {end_year})

          ?event rdfs:label ?eventLabel .
          FILTER(LANG(?eventLabel) = "fr" || LANG(?eventLabel) = "en")
          FILTER(CONTAINS(LCASE(?eventLabel), "{keyword_ascii}") || CONTAINS(LCASE(?eventLabel), "{keyword_lower}"))

          OPTIONAL {{ ?event wdt:P276 ?location . }}
          OPTIONAL {{ ?event wdt:P17 ?country . }}
          OPTIONAL {{
            ?event schema:description ?eventDescription .
            FILTER(LANG(?eventDescription) = "fr" || LANG(?eventDescription) = "en")
          }}

          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "fr,en". }}
        }}
        ORDER BY DESC(?date)
        LIMIT {min(max_results, 20)}
        """

        try:
            start_time = time.time()

            # P8 — Retry avec backoff sur 429/503
            async def do_request():
                resp = await asyncio.to_thread(
                    self.session.get,
                    self.endpoint,
                    params={'query': sparql_query, 'format': 'json'},
                    timeout=7  # P2 — réduit pour tenir dans le timeout 8s
                )
                resp.raise_for_status()
                return resp

            response = await self._retry_request(do_request, max_retries=2)

            elapsed = time.time() - start_time
            logger.info(f"[API] Wikidata SPARQL: {response.status_code} ({elapsed:.1f}s, keyword={keyword})")

            data = response.json()

            results = data.get('results', {}).get('bindings', [])
            events = []

            for item in results:
                try:
                    event = self._parse_sparql_result(item, keyword)
                    if event:
                        events.append(event)
                except Exception as parse_err:
                    logger.debug(f"Erreur parsing Wikidata item: {parse_err}")
                    continue

            logger.info(f"[OK] Wikidata: {len(events)} événements parsés pour '{keyword}'")
            return events

        except requests.RequestException as e:
            logger.warning(f"[WARN] Erreur requête Wikidata pour '{keyword}': {e}")
            return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur Wikidata pour '{keyword}': {e}")
            return []

    def _parse_sparql_result(self, item: Dict, keyword: str) -> Dict[str, Any]:
        """Parse un résultat SPARQL en article standardisé"""

        # Extraire les champs
        event_uri = item.get('event', {}).get('value', '')
        label = item.get('eventLabel', {}).get('value', 'Événement historique')
        description = item.get('eventDescription', {}).get('value', '')
        date_str = item.get('date', {}).get('value', '')
        location = item.get('locationLabel', {}).get('value', '')
        country = item.get('countryLabel', {}).get('value', '')

        # Extraire l'année
        year = None
        if date_str:
            try:
                year = int(date_str[:4])
            except (ValueError, TypeError):
                pass

        if not year:
            return None

        # Extraire l'ID Wikidata (Q...)
        wikidata_id = event_uri.split('/')[-1] if event_uri else f'unknown_{hash(label)}'

        # Construire l'URL Wikidata
        url = f"https://www.wikidata.org/wiki/{wikidata_id}" if wikidata_id.startswith('Q') else ''

        # Construire la description enrichie
        full_description = description
        if location:
            full_description += f" | Lieu: {location}"
        if country:
            full_description += f" | Pays: {country}"

        # Score de pertinence — base réduite car source encyclopédique (pas presse)
        # Le tier_score dans l'orchestrateur compensera pour les vrais événements historiques
        text = f"{label} {description}".lower()
        relevance = 0.25  # Base basse : données structurées ≠ articles de presse
        if keyword.lower() in text:
            relevance += 0.35  # Forte récompense si keyword précisément trouvé
        if any(term in text for term in ['guerre', 'war', 'conflit', 'conflict', 'crise', 'crisis',
                                          'élection', 'election', 'traité', 'treaty', 'révolution', 'revolution']):
            relevance += 0.15

        return {
            'id': f"wikidata_{wikidata_id}",
            'title': label,
            'url': url,
            'date': date_str[:10] if date_str else f"{year}-01-01",
            'year': year,
            'newspaper': f"Wikidata ({country or location or 'International'})",
            'description': full_description or f"Événement historique — {keyword}",
            'source': 'wikidata_events',
            'relevance_score': min(relevance, 1.0),
            'keywords_found': [keyword] if keyword.lower() in text else [],
            'metadata': {
                'wikidata_id': wikidata_id,
                'location': location,
                'country': country,
                'source_type': 'structured_data'
            }
        }

    def health_check(self) -> bool:
        """Vérifie si le endpoint SPARQL est accessible"""
        try:
            test_query = "SELECT ?s WHERE { ?s wdt:P31 wd:Q5 . } LIMIT 1"
            response = self.session.get(
                self.endpoint,
                params={'query': test_query, 'format': 'json'},
                timeout=10
            )
            return response.status_code == 200
        except Exception:
            return False
