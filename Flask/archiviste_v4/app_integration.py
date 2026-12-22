# Flask/archiviste_v4/app_integration.py
"""
Service principal et factory pour Archiviste v4
Point d'entrée pour l'intégration avec Flask
"""

import logging
import sys
import threading
from typing import Dict, Any, List, Optional
from flask import Blueprint
import asyncio

# Correction critique pour Windows
if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from .core.database import ResilientArchiveDatabase
from .core.research_engine import ResilientResearchEngine as ResearchEngine
from .core.resilient_archivist import MultiSourceResilientArchivist
from .config import ARCHIVISTE_CONFIG, PERIODS
from .periods import resolve_period
from .core.cache_manager import AdaptiveCache
from .analysis import RoBERTaArchivisteAnalyzer

# Import des nouvelles routes frontend
from .routes.frontend_routes import create_frontend_routes
from .routes.api_routes import create_archiviste_routes


logger = logging.getLogger(__name__)


class ArchivisteV4Service:
    """Service principal pour Archiviste v4 avec mémoire résiliente"""

    def __init__(self, db_manager, sentiment_analyzer=None, rag_indexer=None):
        self.db_manager = db_manager
        self.sentiment_analyzer = sentiment_analyzer
        self.rag_indexer = rag_indexer

        # Initialiser la base de données résiliente
        self.resilient_db = ResilientArchiveDatabase(db_manager)

        # Initialiser le moteur de recherche avec apprentissage
        self.research_engine = ResearchEngine(self.resilient_db)

        # Initialiser l'archiviste résilient (gère ses propres sources)
        self.archivist = MultiSourceResilientArchivist(
            self.resilient_db,
            self.research_engine,
            sentiment_analyzer
        )

        # Wrapper sentiment pour l'analyse temporelle
        self.roberta = RoBERTaArchivisteAnalyzer(sentiment_analyzer)

        # Initialiser le cache intelligent
        self.cache = AdaptiveCache(
            max_size=ARCHIVISTE_CONFIG.get('cache_max_size', 1000),
            default_ttl=ARCHIVISTE_CONFIG.get('cache_ttl', 3600)
        )

        logger.info("[OK] ArchivisteV4Service initialisé")

    async def analyze_period_resilient_async(
        self,
        period_key: str,
        theme_id: int,
        theme_name: str,
        keywords: List[str],
        max_results: int = 50,
        force_fresh: bool = False,
        on_source=None,
    ) -> Dict[str, Any]:
        """
        Analyse résiliente d'une période historique avec un thème (version async)
        force_fresh=True : bypass cache, enrichissement complet.
        on_source(nom, articles, info) : appelé à chaque réponse de source.
        """
        try:
            logger.info(f"[TARGET] Analyse résiliente (async): {theme_name} ({period_key}) fresh={force_fresh}")

            # Vérifier que la période existe (clé vide : toutes époques)
            if resolve_period(period_key) is None:
                return {
                    'success': False,
                    'error': f'Période inconnue: {period_key}',
                    'available_periods': list(PERIODS.keys())
                }

            # Vérifier le cache d'abord (sauf mode fresh). Le retour était placé hors du
            # test : sans résultat en cache, la fonction rendait None avant d'interroger
            # la moindre source (« Format de réponse invalide » dans l'interface).
            if not force_fresh:
                cache_key = self.cache._generate_key(theme_id, period_key, keywords)
                cached_result = self.cache.get(theme_id, period_key, keywords)

                if cached_result:
                    logger.info(f"[CACHE] Résultat trouvé dans le cache: {cache_key}")
                    cached_result['cache_hit'] = True
                    cached_result['source'] = 'cache'
                    return cached_result

            # Appeler l'analyse résiliente - méthode async
            result = await self.archivist.resilient_period_analysis(
                period_key=period_key,
                theme_id=theme_id,
                keywords=keywords,
                max_results=max_results,
                on_source=on_source,
            )

            # Validation stricte du format de réponse
            if not isinstance(result, dict):
                logger.error(f"[FATAL] Format de réponse invalide ({type(result)}): {result}")
                return {
                    'success': False,
                    'error': 'Format de réponse corrompu',
                    'type': str(type(result)),
                    'expected': 'dict'
                }

            # Vérifier la structure minimale requise
            required_fields = ['success', 'period', 'theme']
            missing = [f for f in required_fields if f not in result]
            if missing:
                logger.error(f"[STRUCTURE] Champs manquants: {missing}")
                result['success'] = False
                result['error'] = f"Champs requis manquants: {', '.join(missing)}"

            # Enrichissement FAISS — injecter les docs historiques similaires
            if self.rag_indexer and result.get('success'):
                try:
                    rag_query = f"{theme_name} {' '.join(keywords[:3])} {period_key}"
                    rag_docs = self.rag_indexer.search(rag_query, domains=['archive'], k=5)
                    if rag_docs:
                        result['rag_enrichment'] = [
                            {
                                'title': d.get('title', ''),
                                'text': (d.get('text') or '')[:300],
                                'source': d.get('source', 'archive'),
                                'date': d.get('date', ''),
                                'relevance_score': round(d.get('relevance_score', 0), 3)
                            }
                            for d in rag_docs
                        ]
                        logger.info(f"[RAG] {len(rag_docs)} docs FAISS archive injectés")
                except Exception as rag_err:
                    logger.warning(f"[RAG] Enrichissement FAISS échoué (non-bloquant): {rag_err}")

            # Mise en cache sécurisée
            if result.get('success'):
                self.cache.set(theme_id, period_key, keywords, result)

            # Reindexation archive en arrière-plan (non-bloquant)
            if self.rag_indexer and result.get('success') and result.get('strategic_selection'):
                def _bg_reindex():
                    try:
                        n = self.rag_indexer.index_domain_incremental('archive')
                        if n > 0:
                            logger.info(f"[RAG] Reindexation archive: +{n} chunks")
                    except Exception as e:
                        logger.warning(f"[RAG] Reindexation archive échouée: {e}")
                threading.Thread(target=_bg_reindex, daemon=True, name='archiviste-rag-reindex').start()

            return result

        except Exception as e:
            logger.error(f"[ERROR] Erreur analyse résiliente (async): {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def analyze_period_resilient(
        self,
        period_key: str,
        theme_id: int,
        theme_name: str,
        keywords: List[str],
        max_results: int = 50,
        force_fresh: bool = False
    ) -> Dict[str, Any]:
        """
        Analyse résiliente d'une période historique avec un thème.
        force_fresh=True : bypass le cache, lance un enrichissement complet.
        """
        try:
            # Vérifier que la période existe (clé vide : toutes époques)
            if resolve_period(period_key) is None:
                return {
                    'success': False,
                    'error': f'Période inconnue: {period_key}',
                    'available_periods': list(PERIODS.keys())
                }

            # Mode résilient : vérifier le cache d'abord
            if not force_fresh:
                cache_key = self.cache._generate_key(theme_id, period_key, keywords)
                cached_result = self.cache.get(theme_id, period_key, keywords)

                if cached_result:
                    logger.info(f"[CACHE] Résultat trouvé dans le cache: {cache_key}")
                    cached_result['cache_hit'] = True
                    cached_result['source'] = 'cache'
                    return cached_result
            else:
                logger.info(f"[FRESH] Mode nouvelle recherche — bypass cache")

            # Appeler directement la méthode async avec gestion robuste de l'event loop
            from .async_utils import run_async_in_thread
            import asyncio as _asyncio

            # Timeout plus long en mode fresh (enrichissement externe)
            timeout = 120 if force_fresh else 90

            async def coro():
                return await _asyncio.wait_for(
                    self.analyze_period_resilient_async(
                        period_key=period_key,
                        theme_id=theme_id,
                        theme_name=theme_name,
                        keywords=keywords,
                        max_results=max_results,
                        force_fresh=force_fresh
                    ),
                    timeout=timeout
                )

            # Exécuter avec le décorateur (qui gère les threads)
            result = run_async_in_thread(coro)()

            # Validation finale du format
            if not isinstance(result, dict):
                logger.error(f"[CRITICAL] Format de réponse invalide: {type(result)}")
                return {
                    'success': False,
                    'error': 'Format de réponse invalide',
                    'type': str(type(result))
                }

            # Mise en cache sécurisée
            if result.get('success'):
                self.cache.set(theme_id, period_key, keywords, result)

            return result

        except asyncio.TimeoutError:
            logger.warning("[TIMEOUT] Analyse résiliente dépassée (90s)")
            return {
                'success': False,
                'error': 'Délai dépassé (90s). Les sources externes sont lentes ou indisponibles.',
                'timeout': True
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur analyse résiliente (sync): {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_cache_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques du cache"""
        try:
            stats = self.cache.get_stats()
            return {
                'success': True,
                'cache_stats': stats
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur stats cache: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def clear_cache(self) -> Dict[str, Any]:
        """Vide complètement le cache"""
        try:
            self.cache.clear()
            return {
                'success': True,
                'message': 'Cache vidé avec succès'
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur vidage cache: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def cleanup_cache(self) -> Dict[str, Any]:
        """Nettoie les entrées expirées du cache"""
        try:
            self.cache.cleanup_expired()
            return {
                'success': True,
                'message': 'Cache nettoyé avec succès'
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur nettoyage cache: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_enrichment_suggestions(
        self,
        theme_id: int,
        period_key: str
    ) -> Dict[str, Any]:
        """Récupère les suggestions d'enrichissement pour un thème/période"""
        try:
            suggestions = self.research_engine.get_enrichment_suggestions(theme_id, period_key)
            return {
                'success': True,
                'suggestions': suggestions
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur suggestions: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_memory_stats(self) -> Dict[str, Any]:
        """Récupère les statistiques de mémoire"""
        try:
            stats = self.resilient_db.get_memory_stats()
            return {
                'success': True,
                'stats': stats
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur stats: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def get_available_periods(self) -> Dict[str, Any]:
        """Retourne les périodes disponibles"""
        return {
            'success': True,
            'periods': PERIODS
        }

    def get_sources_status(self) -> Dict[str, Any]:
        """État mesuré des sources : chargées au démarrage (clés présentes), puis, d'après
        les dernières recherches mémorisées, dernier appel (statut, délai, résultats) et
        part des réponses utiles. « Active » signifie désormais : a répondu au dernier
        appel (auparavant, toute source chargée était déclarée active)."""
        from .config import SOURCES_CONFIG
        try:
            measured = self.resilient_db.source_health()
        except Exception:
            measured = {}
        sources_status = {}
        for name in self.archivist.sources:
            hist = measured.get(name) or {}
            last = self.archivist.source_health.get(name) or hist.get('last')
            responded = bool(last) and last.get('status') in ('ok', 'empty')
            coverage = SOURCES_CONFIG.get(name, {}).get('coverage', (None, None))
            sources_status[name] = {
                'name': name,
                'loaded': True,
                'active': responded,
                'tested': bool(last),
                'last_call': last,
                'calls': hist.get('calls', 0),
                'useful_rate': (round(hist['useful'] / hist['calls'], 2) if hist.get('calls') else None),
                'coverage': list(coverage),
                'reliability': self.archivist.source_reliability.get(name, 0.5),
            }
        return {
            'success': True,
            'sources': sources_status,
            'total_sources': len(sources_status),
            'active_sources': sum(1 for s in sources_status.values() if s['active']),
            'tested_sources': sum(1 for s in sources_status.values() if s['tested']),
        }


def create_archiviste_v4_blueprint(db_manager, sentiment_analyzer=None, rag_indexer=None) -> Blueprint:
    """
    Factory pour créer le blueprint Archiviste v4 - VERSION CORRIGÉE
    """
    # Créer le service
    service = ArchivisteV4Service(db_manager, sentiment_analyzer, rag_indexer)

    # Créer les routes API
    api_bp = create_archiviste_routes(service)
    
    # Créer les routes frontend
    frontend_bp = create_frontend_routes(service)
    
    # Créer un blueprint principal qui combine les deux
    main_bp = Blueprint('archiviste_v4', __name__)

    # Enregistrer les blueprints enfants
    main_bp.register_blueprint(api_bp, url_prefix='/api')
    main_bp.register_blueprint(frontend_bp, url_prefix='')
    
    # Exposer le service pour les consommateurs (React routes, Trade-Bot, etc.)
    main_bp._archiviste_service = service

    @main_bp.record_once
    def _store_service(state):
        state.app.config['archiviste_v4_service'] = service

    logger.info("[OK] Blueprint Archiviste v4 créé avec routes frontend et API")
    print("[ARCHIVISTE V4] Blueprint créé avec succès")

    return main_bp