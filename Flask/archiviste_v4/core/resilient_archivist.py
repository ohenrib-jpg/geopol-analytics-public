# Flask/archiviste_v4/core/resilient_archivist.py
"""
Orchestrateur multi-sources résilient pour Archiviste v4.0 - VERSION CORRIGÉE
"""

import asyncio
import hashlib
import logging
import threading
from typing import List, Dict, Any, Optional
from datetime import datetime
import time

from .database import ArchivisteDatabaseV4
from .research_engine import ResilientResearchEngine
from .archiviste_metrics import get_archiviste_metrics
from ..clients.base_client import BaseArchiveClient
from ..config import (SOURCES_CONFIG, HISTORICAL_PERIODS, SOURCE_TIERS, BLOCKED_DOMAINS,
                      MIN_KEYWORDS_FOUND, SOURCE_TIMEOUT)
from ..periods import clamp_to_coverage, resolve_period

logger = logging.getLogger(__name__)

# Importer l'utilitaire de traduction
try:
    from ..core.translation_utils import translate_keywords, get_keywords_for_source
    TRANSLATION_AVAILABLE = True
except ImportError:
    TRANSLATION_AVAILABLE = False
    logger.warning("[WARN] Module de traduction non disponible")

# P9 — Déduplication par similarité titre
from difflib import SequenceMatcher


def _run_client_search(client, rng, keywords, max_results):
    """Recherche d'un client dans sa propre boucle (appelée dans un fil dédié)."""
    return asyncio.run(client.search_by_period_theme(
        start_year=rng[0], end_year=rng[1], keywords=keywords, max_results=max_results))


def _settle(future, result, error):
    if not future.done():
        if error is not None:
            future.set_exception(error)
        else:
            future.set_result(result)


def _in_daemon_thread(fn, *args):
    """Exécute fn dans un fil démon et rend un futur de la boucle courante.

    Contrairement à asyncio.to_thread, la fermeture de la boucle n'attend pas ce fil :
    une source qui a dépassé son délai ne retient plus la fin de la recherche."""
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def target():
        try:
            result, error = fn(*args), None
        except BaseException as e:  # remonté tel quel dans la boucle
            result, error = None, e
        try:
            loop.call_soon_threadsafe(_settle, future, result, error)
        except RuntimeError:  # boucle déjà fermée : résultat tardif abandonné
            pass

    threading.Thread(target=target, daemon=True, name='archiviste-source').start()
    return future

class MultiSourceResilientArchivist:
    """
    Archiviste multi-sources avec mémoire résiliente
    """

    def __init__(
        self,
        database: ArchivisteDatabaseV4,
        research_engine: ResilientResearchEngine,
        sentiment_analyzer=None
    ):
        """
        Initialise l'orchestrateur
        """
        self.database = database
        self.research_engine = research_engine
        self.sentiment_analyzer = sentiment_analyzer

        # Clients de sources (seront initialisés dynamiquement)
        self.sources = {}
        self.source_reliability = {}

        # Performance metrics
        self.search_times = {}
        self.success_rates = {}
        self.last_search_times = {}
        # Dernier appel de chaque source (statut, délai, nombre de résultats) : l'état
        # réel affiché par l'interface (persisté aussi dans l'historique des recherches)
        self.source_health = {}

        # Métriques Archiviste v4
        self.metrics = get_archiviste_metrics()

        self._init_sources()

    def _init_sources(self):
        """Initialise les clients de sources d'archives"""

        for source_name, config in SOURCES_CONFIG.items():
            if not config['enabled']:
                logger.info(f"[SKIP] Source {source_name} désactivée")
                continue

            try:
                # Import dynamique des clients
                if source_name == 'google_custom_search':
                    from ..clients.google_custom_search import GoogleCustomSearchClient
                    from ..config import GOOGLE_CUSTOM_SEARCH_API_KEY, GOOGLE_CUSTOM_SEARCH_CX

                    # Validation des clés API - VÉRIFICATION DYNAMIQUE
                    import os
                    api_key = os.getenv('GOOGLE_CUSTOM_SEARCH_API_KEY')
                    cx = os.getenv('GOOGLE_CUSTOM_SEARCH_CX')
                    
                    if not api_key or not cx:
                        logger.warning(f'! Clés manquantes pour {source_name}. Source désactivée.')
                        continue

                    # Vérifier format de la clé (doit être API Key AIza..., pas OAuth GOCSPX-)
                    if not api_key.startswith('AIza'):
                        logger.error(
                            f"[ERROR] GOOGLE_CUSTOM_SEARCH_API_KEY invalide (préfixe '{api_key[:6]}...'). "
                            "Custom Search JSON API exige une API Key (AIza...), pas un OAuth Client Secret. "
                            "Source désactivée."
                        )
                        continue

                    self.sources[source_name] = GoogleCustomSearchClient(
                        api_key=api_key,
                        cx=cx
                    )

                elif source_name == 'chronicling_america':
                    from ..clients.chronicling_america import ChroniclingAmericaClient
                    self.sources[source_name] = ChroniclingAmericaClient()

                elif source_name == 'europeana_newspapers':
                    from ..clients.europeana_newspapers import EuropeanaNewspapersClient
                    self.sources[source_name] = EuropeanaNewspapersClient()

                elif source_name == 'wayback_machine':
                    from ..clients.wayback_machine import WaybackMachineClient
                    self.sources[source_name] = WaybackMachineClient()

                elif source_name == 'wikidata_events':
                    from ..clients.wikidata_events import WikidataEventsClient
                    self.sources[source_name] = WikidataEventsClient()

                elif source_name == 'dbpedia_events':
                    from ..clients.dbpedia_events import DBpediaEventsClient
                    self.sources[source_name] = DBpediaEventsClient()

                elif source_name == 'energy_history_owid':
                    from ..clients.energy_history_client import EnergyHistoryClient
                    self.sources[source_name] = EnergyHistoryClient()

                elif source_name == 'nber':
                    from ..clients.nber_client import NBERClient
                    self.sources[source_name] = NBERClient()

                elif source_name == 'imf_elibrary':
                    from ..clients.imf_elibrary_client import IMFeLibraryClient
                    self.sources[source_name] = IMFeLibraryClient()

                elif source_name == 'herodote':
                    from ..clients.herodote_client import HerodoteClient
                    self.sources[source_name] = HerodoteClient()

                elif source_name == 'persee':
                    from ..clients.persee_client import PerseeClient
                    self.sources[source_name] = PerseeClient()

                self.source_reliability[source_name] = config['reliability']
                logger.info(f"[OK] Source {source_name} activée (fiabilité: {config['reliability']*100}%)")

            except ImportError as e:
                logger.warning(f"[WARN] Impossible de charger {source_name}: {e}")
            except Exception as e:
                logger.error(f"[ERROR] Erreur init {source_name}: {e}")

    def has_active_sources(self) -> bool:
        """Vérifie si au moins une source est active"""
        return len(self.sources) > 0

    def get_active_sources(self) -> List[str]:
        """Retourne la liste des sources actives"""
        return list(self.sources.keys())

    async def resilient_period_analysis(
        self,
        period_key: str,
        theme_id: int,
        keywords: List[str],
        max_results: int = 50,
        on_source=None,
    ) -> Dict[str, Any]:
        """
        Analyse multi-sources d'une période (clé vide : toutes époques).

        on_source(nom, articles, info) est appelé à chaque réponse de source, pour
        afficher les archives à mesure qu'elles arrivent.
        """

        start_time = time.time()
        logger.info(f"[SEARCH] Analyse: thème={theme_id}, période={period_key or 'toutes'}, "
                    f"keywords={keywords[:3]}")

        # 1. Période (cycles de Turchin, anciennes décennies, ou toutes époques)
        period_info = resolve_period(period_key)
        if period_info is None:
            return {
                'success': False,
                'error': f'Période inconnue: {period_key}'
            }

        # 2. Mémoires similaires
        suggestions = self.research_engine.get_enrichment_suggestions(
            theme_id, period_key
        )

        # 3. Traduire les mots-clés FR → EN avec routage par source (P1)
        translated_keywords = None
        if TRANSLATION_AVAILABLE:
            translated_keywords = translate_keywords(keywords)
            logger.info(f"[GLOBAL] Mots-clés traduits: FR={translated_keywords['fr']}, EN={translated_keywords['en']}")

        # 4. Enrichir les keywords avec suggestions (on enrichit les deux listes)
        if translated_keywords:
            enriched_fr = self._enrich_keywords(translated_keywords['fr'], suggestions)
            enriched_en = self._enrich_keywords(translated_keywords['en'], suggestions)
            enriched_translated = {'fr': enriched_fr, 'en': enriched_en}
            enriched_keywords = enriched_fr  # référence FR pour sauvegarde BDD
        else:
            enriched_keywords = self._enrich_keywords(keywords, suggestions)
            enriched_translated = enriched_keywords

        # 5. Recherche parallèle dans les sources qui couvrent la période
        source_results, skipped = await self.search_sources(
            enriched_translated, keywords, period_info['start'], period_info['end'],
            max_results, on_source=on_source,
        )
        if not source_results:
            return {
                'success': False,
                'error': "Aucune source d'archives ne couvre cette période",
                'sources_skipped': skipped,
            }
        articles_by_source = {name: arts for name, (arts, _info) in source_results.items()}
        search_time = time.time() - start_time

        # Enregistrer les métriques de recherche
        for source_name, (articles, info) in source_results.items():
            self.metrics.record_request(
                source=source_name,
                period=period_key or 'all',
                theme='_'.join(keywords[:2]),
                success=bool(articles),
                response_time=info['elapsed'],
                articles_count=len(articles)
            )
            for article in articles:
                self.metrics.record_relevance_score(source_name, article.get('relevance_score', 0.5))

        # 6. Fusion (filtres et score par tier), puis sélection stratégique avec la mémoire
        merged_results = self._merge_source_results(
            articles_by_source, suggestions, period_info if period_key else None)
        strategic_selection, resilience_metadata = self.research_engine.resilient_search(
            theme_id, period_key, keywords, merged_results
        )

        total_time = time.time() - start_time
        logger.info(f"[PERFORMANCE] Analyse complète en {total_time:.2f}s")

        # 7. Sentiment (si disponible)
        sentiment_analysis = None
        if self.sentiment_analyzer and strategic_selection:
            try:
                sentiment_analysis = self.sentiment_analyzer.analyze_historical_batch(
                    strategic_selection
                )
            except Exception as e:
                logger.error(f"[ERROR] Erreur analyse sentiment: {e}")

        # 8. Sauvegarder les articles (réutilisés par la mémoire) et alimenter le RAG
        if strategic_selection:
            self.database.save_articles_batch(strategic_selection)
            persisted = self.database.persist_articles_to_document_content(
                strategic_selection, source_prefix='resilient_search'
            )
            if persisted > 0:
                logger.info(f"[RAG-FEED] {persisted} articles injectés dans document_content")

        # 9. Sauvegarder enrichissement thématique
        if suggestions:
            self.database.save_thematic_enrichment(
                theme_id,
                period_key,
                suggestions.get('suggested_patterns', []),
                enriched_keywords,
                suggestions.get('temporal_markers', []),
                resilience_metadata.get('confidence_score', 0.5)
            )

        return {
            'success': True,
            'period': {
                'key': period_key,
                'name': period_info['name'],
                'start': period_info['start'],
                'end': period_info['end'],
            },
            'theme': theme_id,
            'sources_used': list(source_results.keys()),
            'sources_status': {name: info for name, (_arts, info) in source_results.items()},
            'sources_skipped': skipped,
            'articles_analyzed': len(merged_results),
            'strategic_selection': strategic_selection,
            'sentiment_analysis': sentiment_analysis,
            'resilience_metadata': resilience_metadata,
            'enrichment_applied': suggestions is not None,
            'confidence_score': self._calculate_overall_confidence(
                articles_by_source, resilience_metadata
            ),
            'timestamp': datetime.now().isoformat(),
            'performance': {
                'total_time': total_time,
                'search_time': search_time,
                'sources_used': len(source_results),
                'articles_per_source': (len(merged_results) / len(source_results)
                                        if source_results else 0),
            },
        }

# =========================================================================
# GESTION DES SOURCES
# =========================================================================

    def plan_sources(self, start: int, end: int):
        """Sources dont la couverture recoupe la période, avec la partie commune ;
        et les autres, avec la raison."""
        planned, skipped = [], []
        for name, client in self.sources.items():
            coverage = SOURCES_CONFIG.get(name, {}).get('coverage', (None, None))
            rng = clamp_to_coverage(start, end, coverage)
            if rng is None:
                low, high = coverage
                skipped.append({'source': name,
                                'reason': f"couvre {low if low is not None else '…'}"
                                          f"–{high if high is not None else 'aujourd’hui'}"})
            else:
                planned.append((name, client, rng))
        return planned, skipped

    async def search_sources(self, keywords, raw_keywords: List[str], start: int, end: int,
                             max_results: int, on_source=None):
        """Interroge en parallèle les sources qui couvrent la période.

        Chaque source tourne dans son propre fil (certains clients font des appels
        réseau bloquants : partageant une boucle, ils immobilisaient les autres) et a
        son propre délai. Retourne ({nom: (articles, info)}, sources écartées)."""
        planned, skipped = self.plan_sources(start, end)

        async def run(name, client, rng):
            if TRANSLATION_AVAILABLE and isinstance(keywords, dict):
                source_keywords = get_keywords_for_source(keywords, name)
            else:
                source_keywords = keywords if isinstance(keywords, list) else raw_keywords
            timeout = SOURCES_CONFIG.get(name, {}).get('timeout', SOURCE_TIMEOUT)
            t0 = time.time()
            error = None
            try:
                articles = await asyncio.wait_for(
                    _in_daemon_thread(_run_client_search, client, rng, source_keywords, max_results),
                    timeout=timeout)
                articles = articles or []
                status = 'ok' if articles else 'empty'
            except asyncio.TimeoutError:
                articles, status, error = [], 'timeout', f'délai de {timeout} s dépassé'
            except Exception as e:
                articles, status, error = [], 'error', str(e)[:200]
            info = {'status': status, 'count': len(articles), 'elapsed': round(time.time() - t0, 2),
                    'error': error, 'range': list(rng), 'at': datetime.now().isoformat()}
            self.source_health[name] = info
            logger.info(f"[SOURCE] {name}: {status}, {len(articles)} résultats en {info['elapsed']}s")
            if on_source:
                try:
                    on_source(name, articles, info)
                except Exception as e:
                    logger.warning(f"[SOURCE] Diffusion {name}: {e}")
            return name, articles, info

        done = await asyncio.gather(*(run(n, c, r) for n, c, r in planned))
        return {name: (arts, info) for name, arts, info in done}, skipped

    def get_performance_metrics(self) -> Dict[str, Any]:
        """Retourne les métriques de performance"""
        return {
            'search_times': self.search_times,
            'success_rates': self.success_rates,
            'last_search_times': self.last_search_times
        }

    def _merge_source_results(
        self,
        source_results: Dict[str, List[Dict]],
        suggestions: Optional[Dict],
        period_info: Optional[Dict] = None
    ) -> List[Dict]:
        """Fusionne les résultats de plusieurs sources avec scoring par tier et gate keywords"""

        from ..config import RELEVANCE_THRESHOLD

        all_articles = []
        blocked_count = 0
        keyword_gate_rejected = 0

        # Compter les articles Tier 1+2 bruts pour décider d'activer Tier 3
        TIER3_SOURCES = {'wikidata_events', 'dbpedia_events'}
        tier12_count = sum(
            len(arts) for src, arts in source_results.items()
            if src not in TIER3_SOURCES
        )
        use_tier3 = tier12_count < 8  # Tier 3 en fallback uniquement si < 8 résultats primaires
        if not use_tier3:
            tier3_skipped = sum(len(arts) for src, arts in source_results.items()
                                if src in TIER3_SOURCES)
            if tier3_skipped:
                logger.info(f"[TIER3] {tier3_skipped} articles Wikidata/DBpedia ignorés "
                            f"({tier12_count} résultats Tier1+2 suffisants)")

        # Bornes de la période pour le hard-filter
        period_start = period_info['start'] if period_info else None
        period_end = period_info['end'] if period_info else None
        year_rejected = 0

        for source_name, articles in source_results.items():
            # Ignorer Tier 3 si Tier 1+2 suffisants
            if source_name in TIER3_SOURCES and not use_tier3:
                continue
            if not articles:
                continue

            reliability = self.source_reliability.get(source_name, 0.5)
            tier_info = SOURCE_TIERS.get(source_name, {'tier': 2, 'score': 0.65})
            tier_score = tier_info['score']

            # L'année d'un résultat n'est celle de la période que pour la presse du
            # temps, les événements datés et les séries : un article savant de 1990
            # sur la crise capétienne reste pertinent pour 1315-1365
            year_is_subject = SOURCES_CONFIG.get(source_name, {}).get('year_is_subject', True)

            for article in articles:
                # --- Filtre 0 : tolérance ±3 ans sur la période ---
                if period_start is not None and period_end is not None and year_is_subject:
                    art_year = article.get('year')
                    if art_year is None:
                        # Article sans date : accepté seulement pour les périodes anciennes (< 1950)
                        # Pour les périodes récentes, rejeter les articles sans date
                        if period_start >= 1950:
                            year_rejected += 1
                            continue
                    elif art_year < period_start - 3 or art_year > period_end + 3:
                        year_rejected += 1
                        continue

                # --- Filtre 1 : domaines bloqués (films, livres, divertissement) ---
                url = article.get('url', '')
                if any(domain in url for domain in BLOCKED_DOMAINS):
                    blocked_count += 1
                    continue

                # --- Filtre 2 : gate keywords — Tier 1/2 passent toujours (trouvés par la recherche) ---
                keywords_found = article.get('keywords_found', [])
                if len(keywords_found) < MIN_KEYWORDS_FOUND:
                    # Tier 1/2 : l'article a été trouvé via une recherche pertinente → le garder
                    # mais avec un score de pertinence réduit
                    if tier_info['tier'] <= 2:
                        article['relevance_score'] = max(article.get('relevance_score', 0.3) * 0.7, 0.2)
                    else:
                        # Tier 3 (bases encyclopédiques) : le gate reste strict
                        keyword_gate_rejected += 1
                        continue

                article['source'] = source_name
                # Identifiant stable : la sélection et la mémoire dédoublonnent par id,
                # un résultat sans id en était écarté
                if not article.get('id'):
                    basis = article.get('url') or f"{source_name}:{article.get('title', '')}"
                    article['id'] = f"{source_name}:{hashlib.md5(basis.encode('utf-8')).hexdigest()[:16]}"
                article['source_reliability'] = reliability
                article['source_tier'] = tier_info['tier']
                article['source_tier_score'] = tier_score

                # Bonus si pertinent pour les suggestions
                if suggestions:
                    article['suggestion_match'] = self._calculate_suggestion_match(
                        article, suggestions
                    )
                else:
                    article['suggestion_match'] = 0.0

                # Calculer period_match (bonus si date dans la période demandée) ; neutre
                # pour une date de publication
                article['period_match'] = (self._calculate_period_match(article, period_info)
                                           if year_is_subject else 0.5)

                all_articles.append(article)

        if year_rejected:
            logger.info(f"[FILTER] {year_rejected} articles rejetés (hors période ±3 ans)")
        if blocked_count:
            logger.info(f"[FILTER] {blocked_count} articles rejetés (domaine bloqué)")
        if keyword_gate_rejected:
            logger.info(f"[FILTER] {keyword_gate_rejected} articles rejetés (< {MIN_KEYWORDS_FOUND} mots-clés trouvés)")

        # Dédupliquer par URL
        unique_articles = self._deduplicate_articles(all_articles)

        # Dédupliquer par similarité de titre
        unique_articles = self._deduplicate_by_title(unique_articles)

        # Scoring par tier : keyword_score*0.45 + source_tier*0.25 + reliability*0.15 + period*0.15
        def compute_score(a):
            return (
                a.get('relevance_score', 0) * 0.45 +
                a.get('source_tier_score', 0.65) * 0.25 +
                a.get('source_reliability', 0.5) * 0.15 +
                a.get('period_match', 0) * 0.15
            )

        sorted_articles = sorted(unique_articles, key=compute_score, reverse=True)

        # Filtrer sous le seuil de pertinence
        filtered = [a for a in sorted_articles if compute_score(a) >= RELEVANCE_THRESHOLD]

        if len(filtered) < len(sorted_articles):
            logger.info(f"[FILTER] {len(sorted_articles) - len(filtered)} articles filtrés (score < {RELEVANCE_THRESHOLD})")

        logger.info(f"[MERGE] {len(all_articles)} bruts → {len(unique_articles)} uniques → {len(filtered)} retenus")
        return filtered

    def _deduplicate_articles(self, articles: List[Dict]) -> List[Dict]:
        """Déduplique les articles par URL"""

        seen_urls = set()
        unique = []

        for article in articles:
            url = article.get('url')
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique.append(article)

        return unique

    def _deduplicate_by_title(self, articles: List[Dict]) -> List[Dict]:
        """P9 — Déduplique les articles par similarité de titre (ratio > 0.85).
        Optimisé : pre-filtre par intersection de mots avant SequenceMatcher (évite O(n²)).
        """
        if len(articles) <= 1:
            return articles

        STOPWORDS = {'the', 'a', 'an', 'of', 'in', 'on', 'at', 'to', 'is', 'was',
                     'le', 'la', 'les', 'de', 'du', 'des', 'un', 'une', 'et', 'en'}

        def title_words(t: str) -> frozenset:
            return frozenset(w for w in t.split() if len(w) > 2 and w not in STOPWORDS)

        unique = []
        unique_words: list = []  # frozenset parallèle à unique

        for article in articles:
            title = (article.get('title') or '').lower().strip()
            if not title:
                unique.append(article)
                unique_words.append(frozenset())
                continue

            words = title_words(title)
            is_duplicate = False

            for idx, (existing, ex_words) in enumerate(zip(unique, unique_words)):
                if not ex_words or not words:
                    continue
                # Pre-filtre rapide : intersection / union (Jaccard)
                union_size = len(words | ex_words)
                if union_size == 0:
                    continue
                jaccard = len(words & ex_words) / union_size
                if jaccard < 0.3:
                    continue  # Pas assez de mots communs → certainement pas duplicata

                # SequenceMatcher seulement si Jaccard suggestif
                existing_title = (existing.get('title') or '').lower().strip()
                if SequenceMatcher(None, title, existing_title).ratio() > 0.85:
                    is_duplicate = True
                    # Garder l'article avec le meilleur score
                    if article.get('relevance_score', 0) > existing.get('relevance_score', 0):
                        unique[idx] = article
                        unique_words[idx] = words
                    break

            if not is_duplicate:
                unique.append(article)
                unique_words.append(words)

        if len(unique) < len(articles):
            logger.info(f"[DEDUP] {len(articles) - len(unique)} doublons titre supprimés")

        return unique

    def _calculate_period_match(self, article: Dict, period_info: Optional[Dict]) -> float:
        """P4 — Calcule un bonus si la date de l'article tombe dans la période demandée"""

        if not period_info:
            return 0.5  # Neutre si pas de période

        article_year = article.get('year')
        if not article_year:
            return 0.0

        start = period_info.get('start', 0)
        end = period_info.get('end', 9999)

        if start <= article_year <= end:
            return 1.0  # Dans la période
        else:
            # Pénalité proportionnelle à la distance
            distance = min(abs(article_year - start), abs(article_year - end))
            return max(0.0, 1.0 - (distance * 0.1))

    # =========================================================================
    # ENRICHISSEMENT
    # =========================================================================

    def _enrich_keywords(
        self,
        original_keywords: List[str],
        suggestions: Optional[Dict]
    ) -> List[str]:
        """Enrichit les mots-clés avec les suggestions de mémoire"""

        if not suggestions:
            return original_keywords

        enriched = set(original_keywords)

        # Ajouter mots-clés suggérés
        if suggestions.get('suggested_keywords'):
            enriched.update(suggestions['suggested_keywords'][:5])

        # Ajouter patterns pertinents
        if suggestions.get('suggested_patterns'):
            for pattern in suggestions['suggested_patterns'][:3]:
                # Extraire mots-clés des patterns
                words = pattern.lower().split()
                enriched.update(words[:2])

        return list(enriched)[:15]  # Limiter à 15 mots-clés

    def _calculate_suggestion_match(
        self,
        article: Dict,
        suggestions: Dict
    ) -> float:
        """Calcule la correspondance avec les suggestions"""

        if not suggestions:
            return 0.0

        score = 0.0

        # Vérifier mots-clés suggérés
        suggested_keywords = suggestions.get('suggested_keywords', [])
        article_text = f"{article.get('title', '')} {article.get('description', '')}".lower()

        keyword_matches = sum(1 for kw in suggested_keywords if kw.lower() in article_text)
        score += min(keyword_matches * 0.1, 0.3)

        # Vérifier marqueurs temporels
        temporal_markers = suggestions.get('temporal_markers', [])
        if any(marker in article_text for marker in temporal_markers):
            score += 0.2

        # Vérifier patterns
        patterns = suggestions.get('suggested_patterns', [])
        if any(pattern.lower() in article_text for pattern in patterns):
            score += 0.2

        return min(score, 1.0)

    def _calculate_overall_confidence(
        self,
        source_results: Dict[str, List[Dict]],
        resilience_metadata: Dict
    ) -> float:
        """Calcule un score de confiance global"""

        # Facteurs de confiance
        sources_active = len([r for r in source_results.values() if r])
        total_sources = max(len(self.sources), 1)

        source_coverage = sources_active / total_sources
        resilience_confidence = resilience_metadata.get('confidence_score', 0.5)

        # Pondération
        overall = (
            source_coverage * 0.4 +
            resilience_confidence * 0.6
        )

        return min(overall, 1.0)

    # =========================================================================
    # UTILITAIRES
    # =========================================================================

    def get_available_periods(self) -> Dict[str, Dict]:
        """Retourne les périodes historiques disponibles"""
        return HISTORICAL_PERIODS

    def get_service_status(self) -> Dict[str, Any]:
        """Retourne le statut du service"""

        return {
            'status': 'active' if self.has_active_sources() else 'degraded',
            'sources': {
                name: {
                    'loaded': True,
                    'reliability': self.source_reliability.get(name, 0.5),
                    'last_call': self.source_health.get(name),
                }
                for name in self.sources.keys()
            },
            'total_sources': len(self.sources),
            'sentiment_analyzer': self.sentiment_analyzer is not None,
            'database': 'connected'
        }
