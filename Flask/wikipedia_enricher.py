"""
Wikipedia Enricher - Enrichissement intelligent des entités avec cache DB persistant

Enrichit les entités géopolitiques extraites par le RAG avec des données Wikipedia.
Stockage persistant en DB pour résilience et analyses long terme.

Version: 1.0.0 (RAG Phase 2)
Author: GEOPOL Analytics
"""

import logging
import sqlite3
import requests
import time
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
import json

logger = logging.getLogger(__name__)


class WikipediaEnricher:
    """
    Enrichit les entités avec Wikipedia et stocke tout en DB
    """

    WIKIPEDIA_API_URL = "https://fr.wikipedia.org/api/rest_v1/page/summary/"
    CACHE_VALIDITY_DAYS = 30  # Validité du cache: 30 jours

    def __init__(self, db_path: str):
        """
        Args:
            db_path: Chemin vers la base de données SQLite
        """
        self.db_path = db_path
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (Educational Purpose)'
        })

        logger.info("[WIKI] WikipediaEnricher initialise avec stockage DB")

    def enrich_entities(self, entities: Dict[str, List[str]], max_per_type: int = 3) -> Dict[str, Any]:
        """
        Enrichit les entités avec Wikipedia

        Args:
            entities: Dict avec {type: [entités]}
            max_per_type: Nombre max d'entités à enrichir par type

        Returns:
            Dict avec enrichissements
        """
        enrichments = {}
        total_fetched = 0
        total_cached = 0
        start_time = time.time()

        for entity_type, entity_list in entities.items():
            if not entity_list:
                continue

            enrichments[entity_type] = []

            # Enrichir les top entités
            for entity_text in entity_list[:max_per_type]:
                try:
                    enrichment, from_cache = self._enrich_entity(entity_text, entity_type)

                    if enrichment:
                        enrichments[entity_type].append(enrichment)

                        if from_cache:
                            total_cached += 1
                        else:
                            total_fetched += 1

                except Exception as e:
                    logger.warning(f"[WIKI] Erreur enrichissement {entity_text}: {e}")
                    continue

        duration_ms = int((time.time() - start_time) * 1000)

        # Sauvegarder les stats
        self._update_stats(total_fetched, total_cached, len(enrichments))

        logger.info(f"[WIKI] Enrichissement termine: {total_fetched} fetches, {total_cached} cache hits ({duration_ms}ms)")

        return {
            'enrichments': enrichments,
            'stats': {
                'total_enriched': total_fetched + total_cached,
                'wikipedia_fetches': total_fetched,
                'cache_hits': total_cached,
                'duration_ms': duration_ms
            }
        }

    def _enrich_entity(self, entity_text: str, entity_type: str, language: str = 'fr') -> tuple:
        """
        Enrichit une entité avec Wikipedia

        Returns:
            (enrichment_dict, from_cache)
        """
        # Vérifier le cache DB
        cached = self._get_from_cache(entity_text, entity_type, language)

        if cached:
            logger.debug(f"[WIKI] Cache hit: {entity_text}")
            return cached, True

        # Fetch depuis Wikipedia API
        logger.debug(f"[WIKI] Fetching: {entity_text}")
        enrichment = self._fetch_from_wikipedia(entity_text, language)

        if enrichment:
            # Stocker en DB
            self._save_to_cache(entity_text, entity_type, enrichment, language)
            return enrichment, False

        return None, False

    def _get_from_cache(self, entity_text: str, entity_type: str, language: str) -> Optional[Dict]:
        """Récupère depuis le cache DB"""

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            # Vérifier cache valide
            cutoff = (datetime.now() - timedelta(days=self.CACHE_VALIDITY_DAYS)).isoformat()

            cursor.execute("""
                SELECT wikipedia_url, summary, extract, categories, fetch_date
                FROM wikipedia_enrichments
                WHERE entity_text = ?
                  AND entity_type = ?
                  AND language = ?
                  AND is_valid = 1
                  AND last_updated >= ?
            """, (entity_text, entity_type, language, cutoff))

            row = cursor.fetchone()
            conn.close()

            if row:
                # Incrémenter compteur de fetch
                self._increment_fetch_count(entity_text, entity_type, language)

                return {
                    'entity': entity_text,
                    'type': entity_type,
                    'wikipedia_url': row[0],
                    'summary': row[1],
                    'extract': row[2],
                    'categories': json.loads(row[3]) if row[3] else [],
                    'cached_date': row[4],
                    'from_cache': True
                }

            return None

        except Exception as e:
            logger.warning(f"[WIKI] Erreur lecture cache: {e}")
            return None

    def _fetch_from_wikipedia(self, entity_text: str, language: str = 'fr') -> Optional[Dict]:
        """Fetch depuis Wikipedia API REST"""

        try:
            # Nettoyer le nom pour l'URL
            entity_clean = entity_text.strip().replace(' ', '_')

            # API REST v1
            url = f"https://{language}.wikipedia.org/api/rest_v1/page/summary/{entity_clean}"

            start = time.time()
            response = self.session.get(url, timeout=5)
            fetch_duration_ms = int((time.time() - start) * 1000)

            if response.status_code == 200:
                data = response.json()

                return {
                    'entity': entity_text,
                    'wikipedia_url': data.get('content_urls', {}).get('desktop', {}).get('page', ''),
                    'summary': data.get('extract', ''),
                    'extract': data.get('extract_html', ''),
                    'categories': [],  # API REST v1 ne fournit pas les catégories
                    'fetch_duration_ms': fetch_duration_ms,
                    'from_cache': False
                }

            elif response.status_code == 404:
                logger.debug(f"[WIKI] Page non trouvee: {entity_text}")
                return None

            else:
                logger.warning(f"[WIKI] HTTP {response.status_code} pour {entity_text}")
                return None

        except requests.Timeout:
            logger.warning(f"[WIKI] Timeout pour {entity_text}")
            return None

        except Exception as e:
            logger.warning(f"[WIKI] Erreur fetch {entity_text}: {e}")
            return None

    def _save_to_cache(self, entity_text: str, entity_type: str, enrichment: Dict, language: str):
        """Sauvegarde l'enrichissement en DB"""

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute("""
                INSERT OR REPLACE INTO wikipedia_enrichments
                (entity_text, entity_type, language, wikipedia_url, summary, extract, categories,
                 fetch_date, last_updated, fetch_count, fetch_duration_ms, is_valid)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 1)
            """, (
                entity_text,
                entity_type,
                language,
                enrichment.get('wikipedia_url', ''),
                enrichment.get('summary', ''),
                enrichment.get('extract', ''),
                json.dumps(enrichment.get('categories', [])),
                datetime.now().isoformat(),
                datetime.now().isoformat(),
                enrichment.get('fetch_duration_ms', 0)
            ))

            conn.commit()
            conn.close()

            logger.debug(f"[WIKI] Saved to cache: {entity_text}")

        except Exception as e:
            logger.warning(f"[WIKI] Erreur sauvegarde cache: {e}")

    def _increment_fetch_count(self, entity_text: str, entity_type: str, language: str):
        """Incrémente le compteur de réutilisation du cache"""

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute("""
                UPDATE wikipedia_enrichments
                SET fetch_count = fetch_count + 1
                WHERE entity_text = ? AND entity_type = ? AND language = ?
            """, (entity_text, entity_type, language))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.warning(f"[WIKI] Erreur increment fetch_count: {e}")

    def _update_stats(self, wikipedia_fetches: int, cache_hits: int, total_entities: int):
        """Met à jour les statistiques quotidiennes"""

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO enrichment_stats (date, wikipedia_fetches, cache_hits, total_entities_detected)
                VALUES (date('now'), ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    wikipedia_fetches = wikipedia_fetches + ?,
                    cache_hits = cache_hits + ?,
                    total_entities_detected = total_entities_detected + ?
            """, (wikipedia_fetches, cache_hits, total_entities, wikipedia_fetches, cache_hits, total_entities))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.warning(f"[WIKI] Erreur update stats: {e}")

    def get_stats(self, days: int = 7) -> Dict:
        """Récupère les statistiques d'enrichissement"""

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            # Stats générales
            cursor.execute("""
                SELECT COUNT(*), SUM(fetch_count)
                FROM wikipedia_enrichments
                WHERE is_valid = 1
            """)
            total_cached, total_reuses = cursor.fetchone()

            # Stats récentes
            cursor.execute("""
                SELECT SUM(wikipedia_fetches), SUM(cache_hits), SUM(total_entities_detected)
                FROM enrichment_stats
                WHERE date >= date('now', ? || ' days')
            """, (f'-{days}',))

            stats_row = cursor.fetchone()
            conn.close()

            return {
                'cache': {
                    'total_entities_cached': total_cached or 0,
                    'total_cache_reuses': total_reuses or 0
                },
                'recent': {
                    'days': days,
                    'wikipedia_fetches': stats_row[0] or 0,
                    'cache_hits': stats_row[1] or 0,
                    'entities_detected': stats_row[2] or 0
                }
            }

        except Exception as e:
            logger.error(f"[WIKI] Erreur get stats: {e}")
            return {}


# Test unitaire
if __name__ == '__main__':
    import os

    logging.basicConfig(level=logging.INFO)

    db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'rss_analyzer.db')

    enricher = WikipediaEnricher(db_path)

    # Test avec quelques entités
    test_entities = {
        'countries': ['France', 'Russie', 'Chine'],
        'organizations': ['Union européenne', 'OTAN', 'ONU'],
        'persons': ['Emmanuel Macron', 'Vladimir Poutine']
    }

    print("=" * 80)
    print("TEST WIKIPEDIA ENRICHER")
    print("=" * 80)

    result = enricher.enrich_entities(test_entities, max_per_type=2)

    print(f"\n[STATS] Enrichissement termine:")
    print(f"  - Total enrichi: {result['stats']['total_enriched']}")
    print(f"  - Wikipedia fetches: {result['stats']['wikipedia_fetches']}")
    print(f"  - Cache hits: {result['stats']['cache_hits']}")
    print(f"  - Duration: {result['stats']['duration_ms']}ms")

    print(f"\n[ENRICHMENTS] Enrichissements:")
    for entity_type, enrichments in result['enrichments'].items():
        print(f"\n  {entity_type.upper()}:")
        for e in enrichments:
            print(f"    - {e['entity']}")
            print(f"      URL: {e['wikipedia_url']}")
            print(f"      Résumé: {e['summary'][:100]}...")
            print(f"      Source: {'Cache DB' if e.get('from_cache') else 'Wikipedia API'}")

    # Stats globales
    stats = enricher.get_stats(days=7)
    print(f"\n[CACHE] Statistiques cache:")
    print(f"  - Entites en cache: {stats['cache']['total_entities_cached']}")
    print(f"  - Reutilisations: {stats['cache']['total_cache_reuses']}")

    print("\n" + "=" * 80)
    print("[OK] Test termine")
    print("=" * 80)
