"""
Dispatcher de LLM pour la génération de rapports
Permet de choisir entre IA locale (GGUF/llama.cpp) et IA distante (API)
"""

import logging
import re
import threading
from datetime import datetime, timezone
from typing import Dict, List

try:
    from Flask.services import report_citations, report_document, report_text
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services import report_citations, report_document, report_text

logger = logging.getLogger(__name__)


def _fmt_date(val) -> str:
    """Convertit un datetime PostgreSQL ou une string SQLite en YYYY-MM-DD."""
    if val is None:
        return ''
    if hasattr(val, 'strftime'):
        return val.strftime('%Y-%m-%d')
    return str(val)[:10]


class ReportGenerator:
    """
    Aiguilleur principal qui dirige les requêtes de génération de rapport
    vers le bon moteur d'IA (local ou distant) en utilisant le même RAG
    """

    def __init__(self, local_llm_service=None, remote_llm_service=None, rag_pipeline=None,
                 api_keys_manager=None, rag_indexer=None):
        """
        Initialise le dispatcher avec les services nécessaires

        Args:
            local_llm_service: Service pour IA locale (ex: LlamaClient)
            remote_llm_service: Service pour IA distante (ex: RemoteLLMService)
            rag_pipeline: Pipeline RAG pour extraire le contexte (TF-IDF v1, fallback)
            api_keys_manager: Gestionnaire de clés API pour récupérer la config IA
            rag_indexer: Indexer RAG v2 (FAISS + BGE-M3) pour recherche sémantique
        """
        self.local_llm_service = local_llm_service
        self.remote_llm_service = remote_llm_service
        self.rag_pipeline = rag_pipeline
        self.api_keys_manager = api_keys_manager
        self.rag_indexer = rag_indexer

        logger.info(f"[DISPATCHER] ReportGenerator initialisé (FAISS={'OK' if rag_indexer else 'non'})")

    def generate_strategic_report(self, user_query: str, report_type: str,
                                 articles: List[Dict], ai_preference: str = 'local',
                                 provider: str = None, model: str = None,
                                 include_sources: bool = False,
                                 selected_charts: List[str] = None,
                                 market_snapshot: Dict = None,
                                 lang: str = 'en',
                                 pool_info: Dict = None,
                                 filter_domain: bool = True,
                                 corpus: Dict = None) -> Dict:
        """
        Génère un rapport en utilisant le contexte RAG et le moteur d'IA choisi

        Args:
            user_query: La requête utilisateur pour l'analyse
            report_type: Type de rapport (geopolitique, economique, etc.)
            articles: Liste des articles à analyser
            ai_preference: 'local' (IA locale) ou 'remote' (IA distante)
            provider: Provider IA spécifique pour le mode distant (openrouter, openai, anthropic, deepseek)
            model: Modèle spécifique à utiliser
            include_sources: Si True, ajoute une annexe des sources citées
            pool_info: {'themes': {id: nom}, 'feed_categories': {url: catégorie}} (report_corpus.fetch_pool)
            filter_domain: False = l'utilisateur a choisi lui-même ses articles (dates, thèmes) : pas de filtre thématique
            corpus: corpus déjà sélectionné (report_corpus.select_corpus) : la version française et la version anglaise d'un même
                    cycle partagent ainsi les mêmes articles et les mêmes chiffres de marché

        Returns:
            Dict avec les résultats de la génération
        """
        logger.info(f"[DISPATCHER] Génération rapport {report_type} avec IA {ai_preference}")

        try:
            # Étape 0 (IA distante) : corpus du rapport = articles pertinents pour le domaine, dédoublonnés, dans le budget
            # de contexte du modèle (audit rapports : avant, 300 articles tous thèmes confondus dont 60 lus)
            if ai_preference == 'remote' and self.remote_llm_service is not None and (corpus or articles):
                if corpus is None:
                    corpus = self._select_corpus(articles, report_type, provider, model, pool_info, filter_domain)
                articles = corpus['articles']

            # Étape 1: Extraire le contexte du RAG (pour les deux modes)
            rag_context = self._get_rag_context(user_query, articles, ai_preference, report_type)

            # Étape 2: Aiguiller vers le bon service
            if ai_preference == 'local':
                if self.local_llm_service is None:
                    raise ValueError("Service IA locale non disponible")
                return self._generate_with_local(user_query, report_type, articles, rag_context,
                                                  selected_charts=selected_charts)

            elif ai_preference == 'remote':
                if self.remote_llm_service is None:
                    raise ValueError("Service IA distante non disponible")
                return self._generate_with_remote(user_query, report_type, articles, rag_context,
                                                  provider, model, include_sources, selected_charts,
                                                  market_snapshot=market_snapshot, lang=lang, corpus=corpus)

            else:
                raise ValueError(f"Préférence d'IA invalide: {ai_preference}. Choisissez 'local' ou 'remote'")

        except Exception as e:
            logger.error(f"[ERROR] Erreur lors de la génération du rapport: {e}")
            return {
                'success': False,
                'error': str(e),
                'report_html': self._generate_fallback_report(report_type, articles),
                'metadata': {
                    'type': report_type,
                    'ai_preference': ai_preference,
                    'rag_context': rag_context if 'rag_context' in locals() else None,
                    'rag_docs': sum((rag_context.get('sources_distribution', {}) if 'rag_context' in locals() and rag_context else {}).values()),
                    'rag_sources': (rag_context.get('sources_distribution', {}) if 'rag_context' in locals() and rag_context else {}),
                }
            }

    def _select_corpus(self, articles: List[Dict], report_type: str, provider: str, model: str,
                       pool_info: Dict = None, filter_domain: bool = True) -> Dict:
        """Corpus du rapport (voir report_corpus). Si le filtre thématique ne laisse rien (thèmes absents, mots-clés
        inadaptés), on retombe sur les articles les plus récents SANS filtre et le rapport le dit (stats['filter_fallback'])."""
        try:
            from Flask.services import report_corpus
        except ImportError:                                           # exécution depuis le dossier Flask/
            from services import report_corpus
        adaptive = {}
        if hasattr(self.remote_llm_service, 'get_adaptive_params'):
            adaptive = self.remote_llm_service.get_adaptive_params(provider, model) or {}
        info = pool_info or {}
        kwargs = dict(themes=info.get('themes'), feed_categories=info.get('feed_categories'),
                      context_length=adaptive.get('context_length', 131072),
                      max_extract=adaptive.get('max_content_extract', 800), now=datetime.now(),
                      pool_truncated=bool(info.get('truncated')))
        if filter_domain:
            corpus = report_corpus.select_corpus(articles, report_type, **kwargs)
        else:
            corpus = report_corpus.select_corpus(articles, report_type, filter_domain=False, window=10 ** 6, **kwargs)
        if not corpus['articles'] and articles:
            logger.warning("[REPORT-CORPUS] aucun article pertinent pour %s sur %d : repli sans filtre thématique",
                           report_type, len(articles))
            corpus = report_corpus.select_corpus(articles, report_type, filter_domain=False, window=10 ** 6, **kwargs)
            corpus['stats']['filter_fallback'] = True
        st = corpus['stats']
        logger.info("[REPORT-CORPUS] %s : pool=%d hors_fenêtre=%d hors_sujet=%d doublons=%d pertinents=%d → %d articles "
                    "(non transmis : source %d, plafond %d, budget %d ; extrait %d car., budget %d)",
                    report_type, st['pool'], st['out_of_window'], st['off_topic'] + st['excluded_topics'], st['duplicates'],
                    st['relevant'], st['selected'], st['dropped_share'], st['dropped_cap'], st['dropped_budget'],
                    st.get('extract_chars', 0), st.get('budget_chars', 0))
        corpus['adaptive'] = adaptive
        return corpus

    def _get_rag_context(self, query: str, articles: List[Dict],
                         ai_preference: str = 'local', report_type: str = 'geopolitique') -> Dict:
        """
        Extrait le contexte pertinent depuis le RAG.

        Stratégie :
        1. Si rag_indexer (FAISS v2) disponible → recherche sémantique BGE-M3
        2. Sinon fallback sur rag_pipeline (TF-IDF v1)
        3. Sinon contexte vide

        top_k adapté au LLM cible :
        - local (Qwen3.5-2B 4096 tokens) → top_k=5
        - remote (32k-128k tokens)  → top_k=20
        """
        empty_context = {
            'main_articles': articles,
            'entities': {'countries': [], 'organizations': [], 'persons': []},
            'timeline': [],
            'keywords': [],
            'context_summary': '',
            'documents': [],
            'wikipedia_enrichments': {},
            'sources_distribution': {}
        }

        top_k = 5 if ai_preference == 'local' else 20

        # ── Tentative FAISS v2 (rag_indexer) ──────────────────────────
        FAISS_TIMEOUT = 120  # secondes max pour FAISS search (protect contre hang)
        if self.rag_indexer:
            try:
                embedder_ok = getattr(self.rag_indexer, 'embedder', None) and self.rag_indexer.embedder.is_available()
                indexes_count = len(getattr(self.rag_indexer, 'indexes', {}))
                total_docs = sum(idx.index.ntotal for idx in self.rag_indexer.indexes.values() if hasattr(idx, 'index') and idx.index) if indexes_count else 0
                logger.info(f"[RAG-v2] Recherche FAISS pour: '{query}' (top_k={top_k}, embedder={'OK' if embedder_ok else 'INDISPONIBLE'}, indexes={indexes_count}, docs={total_docs})")
                if not embedder_ok:
                    logger.warning("[RAG-v2] Embedder BGE-M3 non disponible — skip FAISS.")
                    raise RuntimeError("Embedder indisponible")

                # FAISS search avec timeout pour eviter de bloquer le worker
                _faiss_result = [None]
                _faiss_err = [None]

                def _do_faiss():
                    try:
                        _faiss_result[0] = self.rag_indexer.search(query, k=top_k)
                    except Exception as e:
                        _faiss_err[0] = e

                t = threading.Thread(target=_do_faiss, daemon=True)
                t.start()
                t.join(timeout=FAISS_TIMEOUT)
                if t.is_alive():
                    logger.warning(f"[RAG-v2] FAISS search timeout ({FAISS_TIMEOUT}s) — skip RAG")
                    raise RuntimeError(f"FAISS timeout {FAISS_TIMEOUT}s")
                if _faiss_err[0]:
                    raise _faiss_err[0]
                results = _faiss_result[0]

                # Enrichissement économique : requête complémentaire sur le domaine economic
                if report_type in ('economique', 'economique-strategique') and ai_preference == 'remote':
                    try:
                        econ_query = f"indicateurs économiques marchés PIB inflation commerce matières premières {query}"
                        econ_results = self.rag_indexer.search(econ_query, k=15)
                        if econ_results:
                            # Dédupliquer par contenu
                            existing_contents = {doc.get('content', '')[:200] for doc in results}
                            for doc in econ_results:
                                if doc.get('content', '')[:200] not in existing_contents:
                                    results.append(doc)
                                    existing_contents.add(doc.get('content', '')[:200])
                            logger.info(f"[RAG-v2] Enrichissement économique: +{len(econ_results)} docs FAISS")
                    except Exception as e:
                        logger.warning(f"[RAG-v2] Enrichissement économique échoué: {e}")

                # results est une liste de dicts avec 'content', 'metadata', 'score'
                if not results:
                    logger.warning("[RAG-v2] Aucun résultat FAISS, fallback pipeline")
                else:
                    # Extraire entités, timeline, keywords depuis les métadonnées FAISS
                    countries = set()
                    organizations = set()
                    persons = set()
                    keywords = set()
                    timeline = []
                    sources_dist = {}

                    context_parts = []
                    documents = []
                    for doc in results:
                        meta = doc.get('metadata', {})
                        content = doc.get('content', '')

                        # Entités depuis metadata
                        for c in meta.get('countries', []):
                            countries.add(c)
                        for o in meta.get('organizations', []):
                            organizations.add(o)
                        for p in meta.get('persons', []):
                            persons.add(p)

                        # Keywords depuis metadata ou extraction basique
                        for kw in meta.get('keywords', []):
                            keywords.add(kw)

                        # Timeline
                        date_str = meta.get('date') or meta.get('pub_date', '')
                        title = meta.get('title') or self._doc_title(content, meta)
                        if date_str:
                            timeline.append({
                                'date_display': str(date_str)[:10],
                                'title': title
                            })

                        # Sources
                        src = meta.get('source') or meta.get('domain', 'faiss')
                        sources_dist[src] = sources_dist.get(src, 0) + 1

                        # Contexte textuel : chaque document est numéroté [R1], [R2]… (citable) et listé pour l'annexe
                        if content:
                            documents.append({'title': title, 'source': src, 'date': str(date_str)[:10],
                                              'url': meta.get('url') or meta.get('link') or ''})
                            context_parts.append(f"[R{len(documents)}] {title} — {src} {str(date_str)[:10]}\n{content}")

                    context_summary = '\n\n'.join(context_parts)

                    context = {
                        'main_articles': articles,
                        'entities': {
                            'countries': list(countries)[:8],
                            'organizations': list(organizations)[:6],
                            'persons': list(persons)[:6]
                        },
                        'timeline': timeline[:10],
                        'keywords': list(keywords)[:12],
                        'context_summary': context_summary,
                        'documents': documents,
                        'wikipedia_enrichments': {},
                        'sources_distribution': sources_dist
                    }

                    logger.info(f"[OK] Contexte FAISS v2: {len(results)} docs, "
                                f"{len(context_summary)} chars, "
                                f"{len(countries)} pays, {len(keywords)} keywords")
                    return context

            except Exception as e:
                logger.warning(f"[WARN] Erreur FAISS v2: {e}, fallback pipeline TF-IDF")

        # ── Fallback TF-IDF v1 (rag_pipeline) ────────────────────────
        if self.rag_pipeline:
            try:
                logger.info(f"[RAG-v1] Recherche TF-IDF pour: '{query}' (top_k={min(top_k, 10)})")
                ranked_docs, context_text = self.rag_pipeline.search(
                    query=query,
                    top_k=min(top_k, 10),
                    sources=['cache', 'faiss', 'database', 'demographic', 'rss']
                )

                context = {
                    'main_articles': articles,
                    'entities': {
                        'countries': self._extract_entities(ranked_docs, 'countries'),
                        'organizations': self._extract_entities(ranked_docs, 'organizations'),
                        'persons': self._extract_entities(ranked_docs, 'persons')
                    },
                    'timeline': self._extract_timeline(ranked_docs),
                    'keywords': self._extract_keywords(ranked_docs),
                    'context_summary': context_text,
                    'wikipedia_enrichments': {},
                    'sources_distribution': self._extract_sources(ranked_docs)
                }

                logger.info(f"[OK] Contexte TF-IDF v1: {len(ranked_docs)} documents")
                return context

            except Exception as e:
                logger.warning(f"[WARN] Erreur TF-IDF v1: {e}")

        # ── Aucun RAG disponible ──────────────────────────────────────
        logger.warning("[DISPATCHER] Aucun RAG disponible, contexte vide")
        return empty_context

    def _get_remote_llm_config(self) -> Dict:
        """
        Récupère la configuration de l'IA distante depuis l'APIKeysManager
        """
        if not self.api_keys_manager:
            logger.warning("[DISPATCHER] APIKeysManager non disponible")
            return {}

        try:
            openrouter_config = self.api_keys_manager.get_api_key('openrouter')
            if openrouter_config:
                return {
                    'provider': 'openrouter',
                    'model': openrouter_config.get('model', 'anthropic/claude-3-sonnet'),
                    'temperature': openrouter_config.get('temperature', 0.7),
                    'max_tokens': openrouter_config.get('max_tokens', 16000)
                }
        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération config IA distante: {e}")

        return {}

    def _extract_entities(self, documents, entity_type: str) -> List[str]:
        """Extrait les entités (pays, organisations, personnes) des documents"""
        entities = set()
        for doc in documents:
            if hasattr(doc, 'metadata') and doc.metadata:
                if entity_type in doc.metadata:
                    entities.update(doc.metadata.get(entity_type, []))
        return list(entities)[:5]

    @staticmethod
    def _doc_title(content: str, meta: Dict) -> str:
        """Intitulé d'un document de la base documentaire quand ses métadonnées n'en portent pas : début du texte (annexe lisible,
        au lieu d'une ligne « Document » sans rien dire de la source)."""
        head = ' '.join(str(content or '').split())[:140]
        if head:
            cut = max(head.rfind('. ', 0, 110), head.rfind(' — ', 0, 110), head.rfind('; ', 0, 110))
            head = head[:cut] if cut >= 20 else (head[:100].rsplit(' ', 1)[0] + '…' if len(head) > 100 else head)
            return head.rstrip(' .;—')
        return str(meta.get('type') or meta.get('doc_type') or 'Knowledge-base document')

    def _extract_timeline(self, documents) -> List[Dict]:
        """Extrait une timeline des événements"""
        timeline = []
        for doc in documents:
            if hasattr(doc, 'timestamp'):
                timeline.append({
                    'date_display': doc.timestamp.strftime('%Y-%m-%d') if doc.timestamp else 'N/A',
                    'title': doc.title if hasattr(doc, 'title') else 'Document'
                })
        return timeline[:5]

    def _extract_keywords(self, documents) -> List[str]:
        """Extrait les mots-clés des documents"""
        keywords = set()
        for doc in documents:
            if hasattr(doc, 'content'):
                # Simple extraction basée sur les mots importants
                words = doc.content.split()
                keywords.update([w for w in words if len(w) > 3])
        return list(keywords)[:8]

    def _extract_sources(self, documents) -> Dict:
        """Extrait la distribution des sources"""
        sources = {}
        for doc in documents:
            source = getattr(doc, 'source', 'unknown')
            sources[source] = sources.get(source, 0) + 1
        return sources

    def _generate_with_local(self, user_query: str, report_type: str,
                            articles: List[Dict], rag_context: Dict,
                            selected_charts: List[str] = None) -> Dict:
        """
        Génère un rapport avec l'IA locale (llama.cpp)

        Réutilise la logique existante de llama_client.py
        """
        logger.info("[LOCAL] Utilisation de l'IA locale")

        # Préparer le contexte comme dans llama_client.py
        context = {
            'theme_name': report_type.capitalize(),
            'sentiment_positive': sum(1 for a in articles if a.get('sentiment') == 'positive'),
            'sentiment_negative': sum(1 for a in articles if a.get('sentiment') == 'negative'),
            'sentiment_neutral': sum(1 for a in articles if a.get('sentiment') == 'neutral'),
            'total_articles': len(articles),
            'themes': rag_context.get('keywords', []),
            'period': 'Non spécifiée',
            'selected_charts': selected_charts or [],
            'user_query': user_query
        }

        # Appeler la méthode existante de LlamaClient
        try:
            result = self.local_llm_service.generate_analysis(report_type, articles, context)
            success = result.get('success', False)
            raw_text = result.get('analysis', '') or ''
            gen_time = result.get('generation_time_ms', 0)
            model_name = result.get('model_used', 'llama.cpp')

            # Assemblage commun avec l'IA distante (report_document) : langue française, pas de numérotation de sources
            # (le modèle local ne reçoit pas le corpus numéroté : tout renvoi [n] est retiré plutôt que de pointer au hasard)
            figures = self._build_figures(selected_charts, report_type, articles, None, 'fr')
            document = report_document.render_report(
                raw_text=raw_text, report_type=report_type, lang='fr',
                corpus={'articles': [], 'stats': {'selected': len(articles), 'pool': len(articles)}},
                rag_docs=[], snapshot=None, figures=figures, success=success and bool(raw_text),
                error=result.get('error', ''), model=model_name, generated_at=datetime.now(timezone.utc))
            self._publish_causal(document['chains'], report_type)

            return {
                'success': success,
                'report_html': document['html'],
                'metadata': {
                    'type': report_type,
                    'ai_preference': 'local',
                    'model_used': model_name,
                    'generation_time_ms': gen_time,
                    'tokens_generated': result.get('tokens_generated', 0),
                    'rag_enabled': True,
                    'rag_sources': rag_context.get('sources_distribution', {}),
                    'rag_docs': sum(rag_context.get('sources_distribution', {}).values()),
                    'causal_chains_count': len(document['chains']),
                    'document': {k: document[k] for k in ('markdown', 'sections', 'citations', 'chains', 'quality',
                                                          'sentiment', 'takeaways', 'stats', 'generated_at', 'lang', 'report_type')},
                }
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur IA locale: {e}")
            raise

    def _generate_with_remote(self, user_query: str, report_type: str,
                             articles: List[Dict], rag_context: Dict,
                             provider: str = None, model: str = None,
                             include_sources: bool = False,
                             selected_charts: List[str] = None,
                             market_snapshot: Dict = None,
                             lang: str = 'en',
                             corpus: Dict = None) -> Dict:
        """
        Génère un rapport avec l'IA distante (API) puis l'assemble (report_document) :
        texte nettoyé, chaînes causales, citations renumérotées, figures placées dans le texte, annexe des sources citées.
        """
        logger.info(f"[REMOTE] Utilisation de l'IA distante (provider={provider}, model={model})")

        adaptive = (corpus or {}).get('adaptive') or None
        if adaptive is None and hasattr(self.remote_llm_service, 'get_adaptive_params'):
            adaptive = self.remote_llm_service.get_adaptive_params(provider, model)
        if adaptive:
            logger.info(f"[REMOTE] Params adaptatifs: ctx={adaptive.get('context_length')}, "
                        f"articles={len(articles)}, max_output={adaptive.get('max_output_tokens')}")

        rag_summary_len = len(rag_context.get('context_summary', ''))
        logger.info(f"[REMOTE] RAG context: summary={rag_summary_len} chars, countries={rag_context.get('entities', {}).get('countries', [])}, "
                    f"documents={len(rag_context.get('documents', []))}")

        resources: Dict = {}                      # ce qui a réellement été écrit dans le prompt (notice méthodologique du rapport)
        augmented_prompt = self._build_augmented_prompt(
            user_query, report_type, articles, rag_context,
            ai_preference='remote', include_sources=include_sources,
            adaptive_params=adaptive, market_snapshot=market_snapshot, lang=lang, corpus=corpus,
            resources_out=resources,
        )

        # max_tokens de sortie adaptatif — minimum 16000 pour des rapports complets
        max_output = 16000
        if adaptive:
            max_output = max(adaptive.get('max_output_tokens', 16000), 16000)

        system_prompt, user_prompt = self._split_augmented_prompt(augmented_prompt)
        resources['prompt_chars'] = len(system_prompt) + len(user_prompt)

        def call_model(extra_user: str = '') -> Dict:
            return self.remote_llm_service.generate_structured(
                system_prompt=system_prompt, user_prompt=user_prompt + extra_user, report_type=report_type,
                provider_id=provider, model=model, max_tokens=max_output)

        result = call_model()
        raw_content = result.get('content', '') or ''
        success = bool(result.get('success', False))

        # Figures (une par identifiant, placées dans le texte par report_document)
        figures = self._build_figures(selected_charts, report_type, articles, market_snapshot, lang)
        rag_docs = rag_context.get('documents', []) or []

        def assemble(text: str, ok: bool, err: str, mdl: str, fallback_from: str = ''):
            satellite = self._satellite_blocks(text, report_type, lang) if ok and text else {}
            return report_document.render_report(
                raw_text=text, report_type=report_type, lang=lang, corpus=corpus or self._plain_corpus(articles),
                rag_docs=rag_docs, snapshot=market_snapshot, figures=figures, satellite=satellite,
                success=ok and bool(text), error=err, model=mdl, generated_at=datetime.now(timezone.utc),
                evidence=rag_context.get('context_summary', '') or '', resources=resources, fallback_from=fallback_from)

        document = assemble(raw_content, success, result.get('error', ''), result.get('model', 'N/A'),
                            result.get('fallback_from', '') or '')

        # Porte de qualité : un rapport amputé (sections manquantes) est régénéré UNE fois, jamais présenté comme complet
        issues = report_document.quality_issues(document['quality'], lang)
        retried = False
        if success and issues['critical']:
            logger.warning("[REPORT-QA] rapport %s [%s] incomplet (%s) : nouvelle tentative", report_type, lang, issues['critical'])
            retry = call_model("\n\nYour previous answer was INCOMPLETE. Produce the COMPLETE report now: the Key takeaways block "
                               "and ALL requested sections, each fully developed, ending with the last section.")
            retried = True
            if retry.get('success') and retry.get('content'):
                retry_doc = assemble(retry['content'], True, '', retry.get('model', 'N/A'), retry.get('fallback_from', '') or '')
                retry_issues = report_document.quality_issues(retry_doc['quality'], lang)
                if len(retry_issues['critical']) <= len(issues['critical']):
                    result, raw_content, document, issues = retry, retry['content'], retry_doc, retry_issues
        document['quality']['retried'] = retried
        document['quality']['issues'] = issues
        document['quality']['llm'] = {'provider': result.get('provider', 'remote'), 'model': result.get('model', 'N/A'),
                                      'fallback_from': result.get('fallback_from', ''), 'calls': 2 if retried else 1,
                                      'prompt_chars': len(system_prompt) + len(user_prompt)}
        cc = document['quality'].get('citation_check') or {}
        if cc and 'error' not in cc:
            logger.info("[REPORT-QA] %s [%s] citations : %s", report_type, lang, report_citations.summary_line(cc))
        logger.info("[REPORT-LLM] %s [%s] fournisseur=%s modèle=%s repli_depuis=%s appels=%d prompt≈%d jetons",
                    report_type, lang, document['quality']['llm']['provider'], document['quality']['llm']['model'],
                    document['quality']['llm']['fallback_from'] or '—', document['quality']['llm']['calls'],
                    document['quality']['llm']['prompt_chars'] // 3)

        causal_chains = document['chains']
        self._publish_causal(causal_chains, report_type)

        model_name = result.get('model', 'N/A')
        return {
            'success': success,
            'report_html': document['html'],
            'metadata': {
                'type': report_type,
                'ai_preference': 'remote',
                'model_used': model_name,
                'provider': result.get('provider', 'remote'),
                'generation_time_ms': result.get('generation_time_ms', 0),
                'tokens_generated': result.get('tokens_generated', 0),
                'context_length': adaptive.get('context_length') if adaptive else None,
                'rag_enabled': True,
                'rag_sources': rag_context.get('sources_distribution', {}),
                'rag_docs': sum(rag_context.get('sources_distribution', {}).values()),
                'causal_chains_count': len(causal_chains),
                'articles_selected': len(articles),
                'corpus': (corpus or {}).get('stats'),
                'document': {k: document[k] for k in ('markdown', 'sections', 'citations', 'chains', 'quality',
                                                      'sentiment', 'takeaways', 'stats', 'generated_at', 'lang', 'report_type')},
            }
        }

    # ── Aides de génération ──────────────────────────────────────────────────

    @staticmethod
    def _plain_corpus(articles: List[Dict]) -> Dict:
        """Corpus minimal quand l'appelant n'en a pas fourni : numérotation dans l'ordre reçu, aucune sélection."""
        arts = [dict(a, ref=i) for i, a in enumerate(articles, 1)]
        return {'articles': arts, 'stats': {'selected': len(arts), 'pool': len(arts), 'filtered': False}}

    def _build_figures(self, selected_charts, report_type, articles, market_snapshot, lang) -> Dict[str, str]:
        """{identifiant: HTML} des figures demandées ; à défaut, deux figures de sentiment pour les rapports non économiques."""
        ids = list(selected_charts or [])
        if not ids and report_type != 'economique':
            ids = ['sentiment_timeline', 'sentiment_distribution']
        if not ids:
            return {}
        try:
            try:
                from Flask.services.chart_generator import create_chart_generator
            except ImportError:
                from services.chart_generator import create_chart_generator
            return dict(create_chart_generator().generate_chart_blocks(ids, articles, snapshot=market_snapshot, lang=lang))
        except Exception as e:
            logger.warning(f"[CHARTS] Erreur génération des figures: {e}")
            return {}

    def _satellite_blocks(self, text: str, report_type: str, lang: str, max_snapshots: int = 3) -> Dict[str, str]:
        """{lieu: figure} pour les lieux stratégiques cités dans le texte (un lieu une seule fois, mots entiers)."""
        if report_type not in ('geopolitique', 'securite', 'geopolitique-securite', 'synthese', 'economique-strategique'):
            return {}
        try:
            try:
                from Flask.services.chart_generator import detect_strategic_locations, generate_satellite_block
            except ImportError:
                from services.chart_generator import detect_strategic_locations, generate_satellite_block
            blocks = {}
            for key, _count in detect_strategic_locations(text, max_snapshots):
                block = generate_satellite_block(key, lang=lang)
                if block:
                    blocks[key] = block
            return blocks
        except Exception as e:
            logger.debug("[SAT-SNAP] Observations satellite ignorées: %s", e)
            return {}

    def _publish_causal(self, chains: List[Dict], report_type: str) -> None:
        """Flux OMEGA / Tradebot : chaînes causales notées du rapport (TTL 6 h : deux cycles Beat)."""
        feed = report_text.causal_feed(chains, report_type, datetime.now(timezone.utc).isoformat())
        if not feed['causal_chains']:
            return
        try:
            from Flask.utils.redis_cache import redis_set
            redis_set('omega:report_causal_chains', feed, ttl=21600)
            capped = sum(1 for c in feed['causal_chains'] if 'capped_by' in c)
            logger.info(f"[PHASE4] {len(feed['causal_chains'])} chaînes causales → Redis omega:report_causal_chains "
                        f"({capped} plafonnée(s) par la corroboration)")
        except Exception as e:
            logger.warning(f"[PHASE4] Impossible de stocker les chaînes causales dans Redis: {e}")

    def _split_augmented_prompt(self, augmented: str) -> tuple:
        """Sépare le prompt augmenté en system_prompt et user_prompt (le second commence par « Produce a … »)."""
        idx = augmented.find("\n\nProduce a ")
        if idx > 0:
            return augmented[:idx].strip(), augmented[idx:].strip()
        return ("You are a senior analyst within a strategic intelligence unit.", augmented)

    def _build_augmented_prompt(self, user_query: str, report_type: str,
                               articles: List[Dict], rag_context: Dict,
                               ai_preference: str = 'local',
                               include_sources: bool = False,
                               adaptive_params: Dict = None,
                               market_snapshot: Dict = None,
                               lang: str = 'en',
                               corpus: Dict = None,
                               resources_out: Dict = None) -> str:
        """
        Construit un prompt augmenté avec le contexte RAG.
        `resources_out` (dict fourni par l'appelant) reçoit ce qui a réellement été écrit dans le prompt : la notice méthodologique
        du rapport (report_resources) ne décrit que cela.
        La structure varie selon le report_type pour des rapports ciblés.
        Les volumes sont adaptés dynamiquement au context_length du modèle via adaptive_params.
        """
        is_remote = (ai_preference == 'remote')

        # Volumes adaptatifs : utiliser les params du modèle si disponibles
        if adaptive_params and is_remote:
            max_content_extract = adaptive_params.get('max_content_extract', 600)
            max_rag_context = adaptive_params.get('max_rag_context', 8000)
        elif is_remote:
            max_content_extract = 600
            max_rag_context = 8000
        else:
            max_content_extract = 300
            max_rag_context = 2000

        # ── Corpus : articles pertinents, numérotés [n], tous fournis au modèle (voir report_corpus) ──
        try:
            from Flask.services import report_corpus
        except ImportError:
            from services import report_corpus
        if corpus is None:
            # Appel sans sélection préalable (tests, ancien chemin) : aucun filtre thématique, aucune fenêtre
            corpus = report_corpus.select_corpus(
                articles, report_type, filter_domain=False, window=10 ** 6, now=datetime.now(),
                context_length=(adaptive_params or {}).get('context_length', 32768),
                max_extract=max_content_extract)
        articles = corpus['articles']
        total = len(articles)

        # ── Statistiques de sentiment (les articles non analysés ne sont PAS comptés neutres) ──
        sc = report_corpus.sentiment_counts(articles)
        stats_section = (
            f"SENTIMENT STATISTICS ({total} articles): "
            f"Positive {sc['positive']} | Neutral-positive {sc['neutral_positive']} | Neutral {sc['neutral']} | "
            f"Neutral-negative {sc['neutral_negative']} | Negative {sc['negative']} | Not yet analysed {sc['unscored']} "
            "(articles not yet analysed carry no sentiment: do not read them as neutral).\n\n"
        )

        # ── Articles détaillés ──────────────────────────────────────────────
        articles_section = report_corpus.render_for_prompt(corpus, lang) + "\n"

        # ── Contexte RAG ──────────────────────────────────────────────────────
        rag_section = ""
        if rag_context.get('context_summary'):
            rag_section = (
                "KNOWLEDGE-BASE CONTEXT (structured data, indicators, history; documents citable as [R1], [R2]...):\n"
                f"{rag_context['context_summary'][:max_rag_context]}\n\n"
            )

        # ── Intelligence Engine — événements stratégiques + cross-domaine ────
        intelligence_section = ""
        try:
            from Flask.lib.intelligence_engine import get_strategic_context, get_omega_cross_domain_context
            strategic_ctx = get_strategic_context(report_type, max_events=8)
            omega_cross = get_omega_cross_domain_context(report_type)
            intelligence_section = strategic_ctx + omega_cross
        except Exception as e:
            logger.debug('[REPORT] Intelligence Engine indisponible: %s', e)

        # ── Précédents causaux (Pattern Engine) ─────────────────────────────
        pattern_section = ""
        try:
            from Flask.utils.redis_cache import redis_get as _rg_pat
            conc = _rg_pat('pattern:concordance:latest')
            if conc and conc.get('injection_ready') and conc.get('matches'):
                parts = ["PRÉCÉDENTS CAUSAUX VALIDÉS (Pattern Engine — chaînes historiques) :\n"]
                # Seuls les modèles déclarés prêts un par un (P1) : le premier peut l'être sans les suivants
                for m in [m for m in conc['matches'][:3] if m.get('injection_ready')]:
                    ptype = m.get('pattern_type', '?')
                    score = m.get('concordance_score', 0)
                    chains = m.get('chain_count', 0)
                    avg_out = m.get('avg_outcome', {})
                    parts.append(
                        f"• {ptype} (concordance {score:.0%}, {chains} chaînes, "
                        f"horizon ~{avg_out.get('horizon', '?')}j) "
                        f"→ S&P {avg_out.get('spy_change', '?')}%, "
                        f"VIX {avg_out.get('vix_change', '?')}, "
                        f"Or {avg_out.get('gold_change', '?')}%"
                    )
                parts.append(
                    "\nIntègre ces précédents historiques dans la section Scénarios : "
                    "ils constituent une base empirique pour les projections.\n\n"
                )
                pattern_section = "\n".join(parts)
        except Exception as e:
            logger.debug('[REPORT] Pattern Engine section: %s', e)

        # ── Enrichissement économique spécifique ─────────────────────────────
        econ_data_section = ""
        if report_type in ('economique', 'economique-strategique') and is_remote:
            econ_data_section = (
                "DONNÉES ÉCONOMIQUES STRUCTURÉES (à exploiter impérativement dans l'analyse et les scénarios) :\n"
                "Utilise les indicateurs ci-dessous comme base factuelle pour tes projections. "
                "Intègre les tendances chiffrées (PIB, inflation, taux, cours matières premières, indices boursiers) "
                "dans chaque section du rapport. Les scénarios DOIVENT s'appuyer sur des données quantitatives, "
                "pas uniquement sur des analyses qualitatives journalistiques.\n"
                "Si des données de marché, indices boursiers, cours de matières premières, taux directeurs, "
                "ou indicateurs macro sont présents dans le contexte RAG ci-dessus, cite-les explicitement "
                "avec leurs valeurs et tendances.\n\n"
            )

        # ── Entités identifiées ───────────────────────────────────────────────
        entities = rag_context.get('entities', {})
        entities_section = ""
        if any(entities.values()):
            parts = []
            if entities.get('countries'):
                parts.append(f"Pays : {', '.join(entities['countries'][:6])}")
            if entities.get('organizations'):
                parts.append(f"Organisations : {', '.join(entities['organizations'][:4])}")
            if entities.get('persons'):
                parts.append(f"Personnalités : {', '.join(entities['persons'][:4])}")
            entities_section = "ACTEURS CLÉS : " + " | ".join(parts) + "\n\n"

        # ── Bloc méthodologique prospectif (commun à tous les types) ────────
        # Échelle de probabilité QUALITATIVE et définie (décision du 8 octobre 2026) : plus de « High (65 %) » inventés.
        # Format des scénarios imposé : report_layout.decorate_scenarios en fait des cartes et un tableau de synthèse.
        if lang == 'fr':
            scen_format = (
                "### Scénario A — <nom court>\n"
                "**Probabilité :** <probable | plausible | peu probable> — <une phrase de justification avec renvois [n]>\n"
                "**Horizon :** <1-3 mois | 3-12 mois>\n"
                "**Hypothèse directrice :** <quel déclencheur observé mène à ce scénario>\n"
                "**Indicateurs avancés :** <2 à 3 signaux concrets qui confirmeraient ou infirmeraient le scénario>\n"
                "**Impact stratégique :** <conséquences pour les acteurs concernés>\n")
            scale = ("probable = signaux convergents dans plusieurs sources indépendantes du corpus ; "
                     "plausible = signaux présents mais partiels, contestés ou d'une seule source ; "
                     "peu probable = possible, mais peu ou pas de signaux dans le corpus")
        else:
            scen_format = (
                "### Scenario A — <short name>\n"
                "**Likelihood:** <likely | plausible | unlikely> — <one sentence of justification with [n] references>\n"
                "**Horizon:** <1-3 months | 3-12 months>\n"
                "**Driving hypothesis:** <which observed trigger leads to this scenario>\n"
                "**Leading indicators:** <2-3 concrete signals that would confirm or invalidate the scenario>\n"
                "**Strategic impact:** <consequences for the actors concerned>\n")
            scale = ("likely = converging signals across several independent sources of the corpus; "
                     "plausible = signals present but partial, contested or from a single source; "
                     "unlikely = possible, but few or no signals in the corpus")
        prospective_method = (
            "\nPROSPECTIVE METHODOLOGY — apply this framework to the scenarios section.\n"
            f"Likelihood scale (use ONLY these three levels, never percentages): {scale}.\n"
            "Present EACH scenario exactly in this format (one blank line between scenarios):\n"
            f"{scen_format}"
            "Propose at least 3 scenarios (de-escalation/optimistic, baseline, escalation/pessimistic) for each major dynamic identified.\n"
        )
        takeaways_title = 'Points clés' if lang == 'fr' else 'Key takeaways'
        takeaways_instruction = (
            f'Begin the report with a block titled exactly "## {takeaways_title}" containing 4 to 5 bullet points: one sentence each, '
            "stating a concrete fact or figure from the material, with its [n] reference. Then write the numbered sections.\n")
        table_header = '| Date | Événement | Pourquoi c\'est important |' if lang == 'fr' else '| Date | Event | Why it matters |'
        table_instruction = (
            f"In the final watch-points section, present key dates as a Markdown table with the header {table_header} "
            "(one row per date), followed by the indicators to monitor.\n")

        # ── Structure selon le type de rapport ────────────────────────────────
        structures = {
            'geopolitique': """## 1. EXECUTIVE SUMMARY
[2-3 paragraphs drawing out major conclusions AND detected inflections from previous trends. Highlight what is CHANGING, not just what is.]

## 2. STRUCTURAL DYNAMICS AND TRENDS
[For each trend (3-4): describe the trajectory observed in the corpus, identify driving forces, and assess whether the trend is accelerating, stabilizing or reversing. Cite source articles.]

## 3. TENSION ZONES — TRAJECTORY ANALYSIS
[For each tension zone: current situation, escalation or de-escalation dynamics, aggravating and moderating factors. Do not just describe: analyze the direction.]

## 4. BALANCE OF POWER AND REPOSITIONING
[Strategies of major actors, realignment signals, analysis of intentions vs capabilities. Identify potential tipping points.]

## 5. EVOLUTION SCENARIOS (main prospective section)
[Apply the prospective methodology above. For each major dynamic identified in sections 2-4, propose 3 scenarios (optimistic, baseline, pessimistic) with probability, time horizon, leading indicators and impact. This is the most important section — it should represent at least 30% of total content.]

## 6. WEAK SIGNALS AND EARLY WARNINGS
[Discrete elements from the corpus that could foreshadow disruptions: minor but symptomatic events, unusual statements, atypical movements. Explain why each signal deserves attention.]

## 7. MONITORING RECOMMENDATIONS
[Priority watch points, indicators to monitor, upcoming critical deadlines.]""",

            'economique': """## 1. ECONOMIC SUMMARY
[Overview highlighting inflections and disruptions, not just the current state. Distinguish cyclical trends from structural movements.]

## 2. INDICATORS AND TRAJECTORIES
[For each key indicator (GDP, inflation, employment, trade, commodities, markets): observed trend, acceleration or deceleration, and comparison with previous expectations. State whether data confirms or contradicts the consensus.]

## 3. SYSTEMIC RISK ANALYSIS
[Identify vulnerabilities and contagion mechanisms. For each risk: probability of materialization, transmission channels, and potential magnitude.]

## 4. COMPARATIVE REGIONAL DYNAMICS
[By zone (Asia, Europe, Americas, Africa/Middle East): growth trajectory, divergences/convergences, spillover effects between zones.]

## 5. MACROECONOMIC SCENARIOS
[Apply the prospective methodology. Minimum 3 scenarios (soft landing, stagnation, shock) with probability, time horizon, leading indicators and sectoral impacts. This is the most important section — at least 30% of content.]

## 6. WEAK SIGNALS AND EMERGING OPPORTUNITIES
[Reversal precursor signals, sectoral niches, unusual capital movements.]

## 7. WATCH POINTS AND KEY DATES
[Key dates (central bank meetings, statistical releases, political deadlines), indicators to monitor.]""",

            'securite': """## 1. SECURITY SITUATION — THREAT LEVEL ASSESSMENT
[State of active threats with dynamic assessment: expanding, contracting, or mutating threats. Do not just list: qualify the trajectory.]

## 2. ONGOING CONFLICTS — TRAJECTORY ANALYSIS
[For each conflict: escalation/de-escalation dynamics, potential triggers, identified red lines, diplomatic opportunity windows.]

## 3. NON-STATE ACTORS AND NETWORKS — CAPABILITY EVOLUTION
[Evolution of capabilities and intentions of armed groups, transnational networks. Identify strategic mutations and new connections.]

## 4. HYBRID AND CYBER THREATS
[Analysis of digital threats, disinformation campaigns, interference. Assess the evolution of sophistication level and probable targets.]

## 5. CRISIS SCENARIOS
[Apply the prospective methodology. For each tension hotspot: 3 scenarios (de-escalation, freeze, escalation) with probability, time horizon, potential triggers and impact. This is the most important section — at least 30% of content.]

## 6. EARLY WARNING INDICATORS
[Weak signals, atypical movements, historical crisis precursors. Recommended alert thresholds.]

## 7. OPERATIONAL RECOMMENDATIONS
[Preventive actions, zones to avoid, recommended alert protocols.]""",

            'synthese': """## 1. STRATEGIC DASHBOARD
[Executive summary crossing three dimensions (geopolitical, economic, security). Highlight interactions and feedback loops between domains.]

## 2. STRUCTURING EVENTS OF THE PERIOD
[Key facts ranked by strategic impact. For each: why it is structuring (not just notable), and what chain consequences it may produce.]

## 3. CROSS-CUTTING DYNAMICS AND FEEDBACK LOOPS
[Causal connections between domains: how a security crisis impacts the economy, how an economic shock modifies the balance of power, etc.]

## 4. INTEGRATED GLOBAL EVOLUTION SCENARIOS
[Apply the prospective methodology crossing dimensions. Propose 3-4 coherent global scenarios (e.g.: "cooperative multipolarity", "conflictual fragmentation", "unstable stagnation") with probability, time horizon, indicators and impacts. This is the most important section — at least 30% of content.]

## 5. WEAK SIGNALS AND EMERGING TRENDS
[Discrete but potentially disruptive elements. Explain the mechanism by which each signal could become a major trend.]

## 6. STRATEGIC AGENDA AND PRIORITY MONITORING
[Key deadlines, diplomatic meetings, economic publications, milestones to watch. For each: potential impact and associated scenarios.]""",

            'economique-strategique': """## 1. EXECUTIVE SUMMARY — MARKETS & STRATEGY
[Overview integrating financial markets, commodity flows, and strategic dependencies. Highlight causal connections between market movements and geostrategic events.]

## 2. FINANCIAL INDICATORS & TRAJECTORIES
[For each key indicator (stock indices, VIX, DXY, key interest rates, inflation, GDP): observed trend, direction, and what it signals strategically. Integrate available quantitative data.]

## 3. COMMODITIES & CRITICAL DEPENDENCIES
[Strategic commodity prices (oil, gas, gold, critical metals). Identify bottlenecks, production concentrations (HHI), active export restrictions and their impact on supply chains.]

## 4. REGIONAL DYNAMICS & TRADE FLOWS
[By zone (Asia, Europe, Americas, Africa/Middle East): economic trajectory, disrupted or recomposing trade flows, impact of sanctions and ongoing agreements.]

## 5. ECONOMIC & STRATEGIC EVOLUTION SCENARIOS
[Apply the prospective methodology. Cross economic signals with active strategic events (provided in Intelligence Engine context). Minimum 3 scenarios with probability, time horizon, leading indicators and cross-market/geostrategy impacts. This is the most important section — at least 30% of content.]

## 6. WEAK SIGNALS & ADVANCED ALERTS
[Reversal precursor signals: unusual capital movements, supply chain stress signals, trade flow mutations.]

## 7. WATCH POINTS & KEY DATES
[Key dates (central bank meetings, statistical releases, political deadlines affecting markets), indicators to monitor, alert thresholds.]""",

            'geopolitique-securite': """## 1. EXECUTIVE SUMMARY — GEOSTRATEGIC & SECURITY SITUATION
[Overview crossing the geopolitical dimension (conflicts, alliances, tensions) and security dimension (cyber threats, terrorism, transnational crime). Identify escalation/de-escalation dynamics AND emerging new threats.]

## 2. TENSION ZONES — TRAJECTORY ANALYSIS
[For each active tension zone: current situation, escalation or de-escalation dynamics, aggravating and moderating factors. Quantify when possible (number of events, casualties, troop movements). Integrate persistent strategic events from Intelligence Engine context.]

## 3. CYBER & HYBRID THREATS
[Critical CVEs, APT activity, influence campaigns, information warfare. Assess threat trajectory: expansion, mutation, or contraction. Identify links between cyber threats and geopolitical tensions.]

## 4. BALANCE OF POWER & REPOSITIONING
[Strategies of major actors (states, organizations, non-state actors). Realignment signals, ongoing diplomacy, sanctions and countermeasures. Analysis of intentions vs capabilities. Identify potential tipping points.]

## 5. GEOSTRATEGIC EVOLUTION SCENARIOS
[Apply the prospective methodology. For each major dynamic identified, propose 3 scenarios (optimistic, baseline, pessimistic) integrating cross-domain causal chains. Leverage connections provided by the Intelligence Engine. This is the most important section — at least 30% of content.]

## 6. WEAK SIGNALS & EARLY WARNINGS
[Minor but symptomatic events, unusual statements, atypical movements. Explain the mechanism by which each signal could become a major trend or concrete threat.]

## 7. MONITORING RECOMMENDATIONS & SECURITY POSTURE
[Priority watch points, indicators to monitor, critical deadlines, geographic zones to prioritize for surveillance.]"""
        }

        structure = structures.get(report_type, structures['geopolitique'])
        # Titres en casse de phrase (« Executive summary »), pas en capitales : lisibles dans le document
        structure = re.sub(r'^(## \d+\. )(.+)$', lambda m: m.group(1) + m.group(2).capitalize(), structure, flags=re.M)

        n_rag = len(rag_context.get('documents', []) or [])
        rag_cite = (f" Knowledge-base documents of the CONTEXT block are citable as [R1]..[R{n_rag}]." if n_rag else '')

        # ── Citations, chiffres, probabilités : règles de rigueur (audit rapports B3, B5) ──
        citation_rules = (
            "- CITATIONS: cite sources with the article numbers in brackets, e.g. [4] or [4, 9], using ONLY numbers that exist in the "
            f"corpus (1 to {total}).{rag_cite} Every factual assertion carries at least one reference. "
            "Do NOT write a bibliography, a 'Sources' or 'References' section: the system builds the source list from the numbers you cite.\n"
            "- DATA CLASS: knowledge-base documents whose text opens with a class in brackets — [mesurée …], [estimée …], "
            "[extrait automatiquement, non relu …], [texte officiel …], [annonce officielle …] — keep that class when you use the "
            "figure: an estimate is written as an estimate with its bounds, an automatically extracted item is said to be "
            "unreviewed, a measured value keeps its source and date.\n"
            "- MARKET DATA: figures taken from the MARKET DATA block are cited as [Data] (e.g. 'Brent at $102.78 [Data]'); never put [Data] "
            "inside the same bracket as an article number — write [Data] [12].\n"
            "- SOURCE TYPES: some articles carry a tag after the source name — [state media], [partisan outlet], [opinion], [social media], "
            "[aggregator] — and others [news agency], [institution], [think tank], [specialist press]; untagged = ordinary press. Statements "
            "from tagged fragile sources (state media, partisan, opinion, social media, aggregator) are attributed to their source "
            "('according to TASS…') and are never presented as established facts unless an independent source corroborates them; "
            "facts rest on agencies, institutions, specialist and ordinary press.\n"
            "- USE THE WHOLE CORPUS: the articles were pre-selected for their relevance to this report and are grouped by thematic axis. "
            "Cover every axis, cross-check several sources on key points ([3, 8, 15]), point out divergences between sources, "
            "and do not rely only on the first articles of the list.\n"
            "- NUMBERS: every figure (price, percentage, date, count) must come from the MARKET DATA, the corpus or the CONTEXT. "
            "Never recall figures from memory; if a figure is not supplied, say it is not available in the sources. "
            "Never attribute data to an institution (IMF, World Bank, ECB, OECD, BIS...) unless it appears in the supplied material.\n"
            "- LIKELIHOOD: use ONLY the qualitative scale defined below; never write percentages for scenarios "
            "unless the figure is given by the Pattern Engine context.\n"
        )

        # ── Estimation taille contexte pour instruction de longueur ──────
        length_instruction = ""
        if adaptive_params and is_remote:
            max_out = adaptive_params.get('max_output_tokens', 16000)
            if max_out >= 16000:
                length_instruction = (
                    "- LENGTH: You have an extended response space. Develop each section in depth. "
                    "Scenarios should be particularly detailed (3-5 paragraphs each).\n"
                )
            elif max_out >= 8000:
                length_instruction = (
                    "- LENGTH: You have a comfortable response space. Develop each section well.\n"
                )
            elif max_out < 4000:
                length_instruction = (
                    "- LENGTH: Response space is LIMITED (~3000 words max). Be concise but COMPLETE. "
                    "Reduce each section to 1-2 short paragraphs. "
                    "You MUST complete ALL sections including the conclusion. "
                    "Prioritize scenario depth even if descriptive sections are shorter.\n"
                )

        # ── Chaînes causales (flux OMEGA) : format unique, reconnu par report_text.extract_causal ──
        causal_instruction = (
            "- CAUSAL CHAINS: when you identify a cause-and-effect relationship, add the marker "
            "[CAUSAL: cause -> consequence (confidence: high; type: causal)] right after the paragraph that states it, and put the "
            "[n] references that support it IN that paragraph (the system counts the distinct sources behind each relation). "
            "Write cause and consequence in the report language; keep the keywords 'confidence' (high, medium or low: YOUR own estimate) "
            "and 'type' (causal = a mechanism described in the sources; precursor = one phenomenon observed before the other, no "
            "established mechanism; association = concurrent movements, no causal claim). Do not label an association as causal.\n"
            "  Example: [CAUSAL: VIX surge -> capital flight to gold (confidence: high; type: causal)]\n"
            "  Place 3 to 8 markers where the relationship is most evident. They feed a downstream causal analysis engine.\n"
            "- No ASCII art: never draw diagrams with box-drawing characters or arrows between boxes; use prose or the marker above.\n"
        )

        domain_label = {
            'economique-strategique': 'economic and strategic', 'geopolitique-securite': 'geopolitical and security',
            'economique': 'economic', 'geopolitique': 'geopolitical', 'securite': 'security', 'synthese': 'strategic synthesis',
        }.get(report_type, report_type)
        system_prompt = (
            f"You are a senior {domain_label} analyst within a strategic intelligence unit.\n"
            "Your mission is NOT to summarize articles — it is to produce a PROSPECTIVE ANALYSIS grounded in the supplied material.\n"
            "Your reports must:\n"
            "1. INTERPRET the facts from the corpus to identify dynamics and trajectories.\n"
            "2. EVALUATE evolution scenarios with likelihood, time horizon and leading indicators.\n"
            "3. ANTICIPATE chain consequences and tipping points.\n\n"
            "Rules:\n"
            "- Use the provided corpus as a factual base, but your role is INFERENCE, not description.\n"
            "- Never just say 'X happened'. Say 'X happened, which indicates Y, and could lead to Z if W'.\n"
            "- Every prospective assertion must be linked to an observable signal in the corpus.\n"
            "- The Scenarios section is the most important part of the report (>=30% of volume). Do not rush it.\n"
            f"{citation_rules}"
            f"{length_instruction}"
            f"{causal_instruction}"
            "- NEVER mention the AI model name, provider, or technology used for generation.\n"
            "- CRITICAL: You MUST complete the report with ALL requested sections INCLUDING the final Monitoring/Watch Points section. "
            "If the report risks being too long, SHORTEN each section (use fewer paragraphs, fewer bullet points) but NEVER skip or truncate a section. "
            "Budget your response: aim for ~400 words per section for 7 sections (~2800 words total). "
            "The report must NEVER end abruptly mid-sentence or mid-section.\n"
            "- NEVER reproduce internal context labels or marker names in your output. "
            "Forbidden labels include: SENTIMENT STATISTICS, ARTICLE CORPUS, ENRICHED CONTEXT, KEY ACTORS, RAG, "
            "STRUCTURED ECONOMIC DATA, CAUSAL PRECEDENTS, QUANT LAB, MARKET DATA, GAME THEORY, MASLOW PYRAMID, "
            "ACTEURS CLÉS, PRÉCÉDENTS CAUSAUX, DONNÉES ÉCONOMIQUES STRUCTURÉES, DONNÉES MARCHÉ, "
            "snapshot_indices, snapshot_commodities, fear_greed_gauge, facteur_z_table, quant_lab_summary, "
            "energy_stress_gauge, sentiment_timeline. "
            "These are internal metadata — use their content as analytical input but NEVER echo "
            "the labels themselves, neither in brackets, parentheses, headers, nor as section titles.\n"
            "- Charts and data tables are inserted automatically next to the relevant section: do not mention chart names or insert markers.\n"
            "- Style: analytical, precise, with qualified judgments (likelihood, confidence level).\n"
            f"- Language: professional {'French' if lang == 'fr' else 'English'}. "
            f"{'Write the ENTIRE report in French (titles, analysis, scenarios, conclusions).' if lang == 'fr' else ''}"
        )

        # Section snapshot marché (données live au moment de la génération)
        market_section = ''
        snapshot_used: List[str] = []
        if market_snapshot and not market_snapshot.get('error'):
            try:
                from Flask.services.data_snapshot import format_snapshot_for_prompt
                market_section = format_snapshot_for_prompt(market_snapshot, used=snapshot_used) + '\n\n'
            except Exception as e:
                logger.debug("[PROMPT] Snapshot format error: %s", e)
        if resources_out is not None:
            resources_out.update({
                'snapshot_used': snapshot_used,
                'sentiment_stats': bool(stats_section),
                'rag_docs': n_rag, 'rag_summary': bool(rag_section),
                'intelligence': bool(intelligence_section.strip()), 'pattern': bool(pattern_section),
            })

        user_prompt = (
            f"Produce a {domain_label} prospective analysis report based on the material below.\n"
            f"The primary objective is to EVALUATE EVOLUTION SCENARIOS, not to summarize articles.\n\n"
            f"QUERY: {user_query}\n\n"
            f"{market_section}"
            f"{stats_section}"
            f"{entities_section}"
            f"{rag_section}"
            f"{intelligence_section}"
            f"{pattern_section}"
            f"{econ_data_section}"
            f"{articles_section}\n\n"
            f"{prospective_method}\n"
            f"REQUIRED STRUCTURE:\n{takeaways_instruction}{structure}\n\n"
            f"{table_instruction}"
            f"IMPORTANT: The Scenarios section must contain at least 3 detailed scenarios in the format above. "
            f"Start DIRECTLY with the {takeaways_title} block."
        )

        return f"{system_prompt}\n\n{user_prompt}"

    def _generate_fallback_report(self, report_type: str, articles: List[Dict]) -> str:
        """
        Génère un rapport de fallback minimal
        """
        return f"""
## {report_type.upper()} REPORT — DEGRADED MODE

**[NOTE]** This report was generated in degraded mode because the analysis service is temporarily unavailable.

### GLOBAL METRICS

**Articles processed:** {len(articles)}
**Type:** {report_type}

### ANALYZED ARTICLES

{chr(10).join([f'- {a.get("title", "Untitled")} [{a.get("source", "Source")}]' for a in articles[:3]])}

---
*Report automatically generated by GEOPOL Analytics — Fallback system*
"""

    def configure(self, **kwargs):
        """
        Configure le dispatcher

        Args:
            local_llm_service: Service IA locale
            remote_llm_service: Service IA distante
            rag_pipeline: Pipeline RAG
        """
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        logger.info(f"[CONFIG] Dispatcher configuré: {kwargs}")


# Fonction factory pour créer l'instance
def create_report_generator(local_llm_service=None, remote_llm_service=None,
                           rag_pipeline=None, api_keys_manager=None,
                           rag_indexer=None) -> ReportGenerator:
    """
    Crée une instance du ReportGenerator
    """
    return ReportGenerator(
        local_llm_service=local_llm_service,
        remote_llm_service=remote_llm_service,
        rag_pipeline=rag_pipeline,
        api_keys_manager=api_keys_manager,
        rag_indexer=rag_indexer
    )
