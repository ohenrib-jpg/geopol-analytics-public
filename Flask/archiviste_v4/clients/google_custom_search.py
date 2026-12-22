# Flask/archiviste_v4/clients/google_custom_search.py
"""
Client pour Google Custom Search API (solution officielle Google)
Permet la recherche d'articles historiques avec filtres de date précis
"""

from typing import List, Dict, Any
import logging
import requests
import os
import asyncio
from datetime import datetime
from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)


class GoogleCustomSearchClient(BaseArchiveClient):
    """Client utilisant Google Custom Search JSON API pour la recherche historique"""

    def __init__(self, api_key: str = None, cx: str = None):
        super().__init__()

        # Clés API (depuis env ou paramètres)
        self.api_key = api_key or os.getenv('GOOGLE_CUSTOM_SEARCH_API_KEY')
        self.cx = cx or os.getenv('GOOGLE_CUSTOM_SEARCH_CX')

        if not self.api_key or not self.cx:
            logger.warning("[WARN] Clés Google Custom Search non configurées (GOOGLE_CUSTOM_SEARCH_API_KEY, GOOGLE_CUSTOM_SEARCH_CX)")
        elif self.api_key and not self.api_key.startswith('AIza'):
            logger.error(
                f"[ERROR] GOOGLE_CUSTOM_SEARCH_API_KEY a un format invalide (préfixe '{self.api_key[:6]}...'). "
                "L'endpoint Custom Search JSON API exige une API Key (préfixe 'AIza...'). "
                "La valeur actuelle ressemble à un OAuth Client Secret. "
                "Créez une API Key dans Google Cloud Console > Credentials > Create Credentials > API Key."
            )

        self.base_url = "https://www.googleapis.com/customsearch/v1"
        self.session = requests.Session()
        self.request_delay = 0.3  # Respecter rate limits Google

    def get_source_name(self) -> str:
        return "google_custom_search"

    def get_reliability_score(self) -> float:
        return 0.95  # Google = très fiable

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Recherche dans Google Custom Search avec filtre de date

        Args:
            start_year: Année de début
            end_year: Année de fin
            keywords: Liste de mots-clés
            max_results: Nombre maximum de résultats

        Returns:
            Liste d'articles trouvés
        """
        self._increment_request_count()

        if not self.api_key or not self.cx:
            logger.error("[ERROR] Google Custom Search non configuré")
            self._increment_error_count()
            return []

        try:
            logger.info(f"[SEARCH] Google Custom Search: {keywords} ({start_year}-{end_year})")

            all_articles = []

            # P7 — Requête plus permissive : les 2 premiers mots-clés requis, les suivants optionnels
            required = []
            optional = []
            for i, kw in enumerate(keywords[:6]):
                kw = kw.strip()
                if i < 2:
                    # Deux premiers mots-clés requis
                    required.append(f'"{kw}"' if ' ' in kw else kw)
                else:
                    # Suivants optionnels (OR implicite)
                    optional.append(f'"{kw}"' if ' ' in kw else kw)

            query_parts = required
            if optional:
                query_parts.append('(' + ' OR '.join(optional) + ')')

            # Ajouter la période comme contexte (années de notre ère, plage d'au plus
            # trois siècles : au-delà, ou avant J.-C., les mots-clés suffisent)
            if 0 < start_year and end_year - start_year <= 10:
                decade = (start_year // 10) * 10
                query_parts.append(f'"{decade}s" OR "{start_year}" OR "{end_year}"')
            elif 0 < start_year and end_year - start_year <= 300:
                query_parts.append(f'"{start_year}".."{end_year}"')

            query = ' '.join(query_parts)

            # Paramètres de recherche
            # NOTE: on n'utilise PAS sort=date:r: car il ne fonctionne pas
            # pour le contenu historique (Google n'a pas les metadata de date fiables)
            params = {
                'key': self.api_key,
                'cx': self.cx,
                'q': query,
                'lr': 'lang_fr|lang_en',  # Français et anglais
                'num': min(max_results, 10),  # Google limite à 10 par requête
                'start': 1,
                'safe': 'off',  # Pas de filtre SafeSearch
                'gl': 'fr',  # Géolocalisation France pour pertinence
            }

            # Google Custom Search limite à 100 résultats max (10 pages de 10)
            pages_to_fetch = min((max_results // 10) + 1, 10)

            for page in range(pages_to_fetch):
                params['start'] = (page * 10) + 1

                response = await asyncio.to_thread(
                    self.session.get, self.base_url, params=params, timeout=15
                )
                response.raise_for_status()

                data = response.json()

                # Parser les résultats
                items = data.get('items', [])
                if not items:
                    break  # Plus de résultats

                for item in items:
                    article = self._convert_google_item_to_article(item, keywords, start_year, end_year)
                    if article:
                        all_articles.append(article)

                # Vérifier s'il y a plus de résultats
                if 'nextPage' not in data.get('queries', {}):
                    break

                # Respecter rate limiting
                await asyncio.sleep(self.request_delay)

            logger.info(f"[OK] Google Custom Search: {len(all_articles)} articles trouvés")
            return all_articles[:max_results]

        except requests.exceptions.RequestException as e:
            logger.error(f"[ERROR] Erreur requête Google Custom Search: {e}")
            self._increment_error_count()
            return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur Google Custom Search: {e}", exc_info=True)
            self._increment_error_count()
            return []

    def _convert_google_item_to_article(
        self,
        item: Dict[str, Any],
        keywords: List[str],
        start_year: int,
        end_year: int
    ) -> Dict[str, Any]:
        """Convertit un résultat Google Custom Search vers le format standardisé"""

        try:
            # Extraire les champs
            title = item.get('title', 'Sans titre')
            url = item.get('link', '')
            snippet = item.get('snippet', '')

            # Extraire la date des metadata
            pagemap = item.get('pagemap', {})
            metatags = pagemap.get('metatags', [{}])[0]

            # Chercher la date dans différents champs possibles
            date_str = (
                metatags.get('article:published_time') or
                metatags.get('datePublished') or
                metatags.get('date') or
                metatags.get('publishdate') or
                item.get('displayLink', '')  # Dernière tentative
            )

            # Parser l'année
            year = None
            if date_str:
                import re
                year_match = re.search(r'\d{4}', str(date_str))
                if year_match:
                    year = int(year_match.group())

            # Date de publication de la page : elle ne situe le sujet que pour une
            # période de l'ère du web ; une page récente sur 1315 reste pertinente
            if year and start_year >= 1995 and not (start_year <= year <= end_year):
                return None

            # Source / Publisher
            source = item.get('displayLink', 'Source inconnue')

            # Filtre domaines bloqués (films, livres, divertissement)
            try:
                from ..config import BLOCKED_DOMAINS
                if any(domain in url for domain in BLOCKED_DOMAINS):
                    return None
            except ImportError:
                pass

            # Mots-clés trouvés (avant calcul de pertinence)
            keywords_found = [kw for kw in keywords if kw.lower() in f"{title} {snippet}".lower()]

            # Calculer pertinence (basé sur les mots-clés réellement trouvés)
            relevance = self._calculate_relevance(title, snippet, keywords, keywords_found)

            # Déterminer la langue
            language = 'fr' if any(fr_word in snippet.lower() for fr_word in ['le', 'la', 'les', 'de', 'et']) else 'en'

            return {
                'id': f"google_{hash(url)}",
                'title': title,
                'url': url,
                'date': date_str or (f"{year}-01-01" if year else "Date inconnue"),
                'year': year or start_year,  # Défaut: début de période
                'newspaper': source,
                'description': snippet,
                'source': 'google_custom_search',
                'relevance_score': relevance,
                'keywords_found': keywords_found,
                'metadata': {
                    'archive_source': 'google.com',
                    'language': language,
                    'raw_date': date_str,
                    'pagemap': pagemap
                }
            }

        except Exception as e:
            logger.debug(f"Erreur conversion article Google: {e}")
            return None

    def _calculate_relevance(self, title: str, snippet: str, keywords: List[str], keywords_found: List[str] = None) -> float:
        """Calcule le score de pertinence avec seuil minimum de mots-clés"""
        text = f"{title} {snippet}".lower()

        if keywords_found is None:
            keywords_found = [kw for kw in keywords if kw.lower() in text]

        found_count = len(keywords_found)
        total_keywords = max(len(keywords), 1)

        # Si moins de 2 mots-clés trouvés → score très bas (sera rejeté par le seuil global)
        if found_count < 2:
            return min(found_count * 0.15, 0.25)

        # Score proportionnel au ratio de mots-clés trouvés
        base_score = min(found_count / total_keywords, 0.85)

        # Bonus si les mots-clés apparaissent dans le titre (plus significatif que le snippet)
        title_lower = title.lower()
        title_matches = sum(1 for kw in keywords_found if kw.lower() in title_lower)
        title_bonus = min(title_matches * 0.05, 0.15)

        # Bonus pour mots-clés géopolitiques/presse dans le texte
        press_indicators = [
            'politique', 'gouvernement', 'élection', 'président', 'ministre',
            'international', 'diplomatie', 'traité', 'accord', 'sommet',
            'guerre', 'conflit', 'crise', 'tension', 'sanction',
            'économie', 'commerce', 'exportation', 'importation', 'journal',
            'politics', 'government', 'election', 'president', 'minister',
            'diplomacy', 'treaty', 'agreement', 'summit', 'newspaper',
            'war', 'conflict', 'crisis', 'sanctions', 'economy', 'trade'
        ]
        press_matches = sum(1 for kw in press_indicators if kw in text)
        press_bonus = min(press_matches * 0.02, 0.08)

        return min(base_score + title_bonus + press_bonus, 1.0)

    def health_check(self) -> bool:
        """Vérifie si le service est opérationnel"""
        if not self.api_key or not self.cx:
            return False

        try:
            # Test simple de requête
            params = {
                'key': self.api_key,
                'cx': self.cx,
                'q': 'test',
                'num': 1
            }
            response = self.session.get(self.base_url, params=params, timeout=10)
            return response.status_code == 200
        except:
            return False

    def get_status(self) -> Dict[str, Any]:
        """Retourne le statut du client"""
        base_status = super().get_status()
        base_status['health'] = self.health_check()
        base_status['configured'] = bool(self.api_key and self.cx)
        base_status['api_url'] = self.base_url
        return base_status
