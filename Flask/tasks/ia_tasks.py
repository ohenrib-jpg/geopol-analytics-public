"""
Tâche Celery — Génération de rapports IA (Phase 3)
Migre POST /api/ia/analyze de gunicorn (160s bloquant) vers queue `llm`.

Pattern : POST → task_id immédiat → frontend poll GET /api/ia/task/<id>
Queue : llm (concurrency=1 — séquentiel avec Oracle et DS_Agent)
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── App Flask cached par worker process (pattern identique à scheduled_tasks.py) ─
_cached_app = None


def _get_app():
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ── Helpers DB ────────────────────────────────────────────────────────────────

def _fetch_articles(app, limit: int = 300) -> list:
    """Récupère les articles depuis la DB — ? traduit automatiquement par PgCursor."""
    try:
        db_manager = app.config.get('db_manager')
        if not db_manager:
            logger.warning("[IA:TASK] db_manager introuvable — articles vides")
            return []

        conn = db_manager.get_connection()
        cursor = conn.cursor()

        # Lookup feed_url → nom lisible
        feed_names = {}
        try:
            cursor.execute("SELECT url, name FROM rss_feeds")
            feed_names = {r[0]: r[1] for r in cursor.fetchall()}
        except Exception:
            pass

        cursor.execute("""
            SELECT a.id, a.title, a.content, a.pub_date, a.sentiment_type,
                   a.detailed_sentiment, a.feed_url, a.roberta_score,
                   ta.theme_id AS theme
            FROM articles a
            LEFT JOIN LATERAL (
                SELECT theme_id FROM theme_analyses
                WHERE article_id = a.id
                ORDER BY confidence DESC
                LIMIT 1
            ) ta ON true
            WHERE a.pub_date <= NOW()
            ORDER BY a.pub_date DESC
            LIMIT %s
        """, (limit,))

        articles = []
        for row in cursor.fetchall():
            pub_date = row[3]
            if pub_date and hasattr(pub_date, 'strftime'):
                pub_date = pub_date.strftime('%Y-%m-%d %H:%M:%S')
            feed_url = row[6] or ''
            source = feed_names.get(feed_url, '')
            if not source and feed_url:
                # Extraire le domaine comme fallback
                try:
                    from urllib.parse import urlparse
                    source = urlparse(feed_url).netloc.replace('www.', '')
                except Exception:
                    source = feed_url[:60]
            articles.append({
                'id': row[0], 'title': row[1], 'content': row[2],
                'pub_date': pub_date, 'sentiment_type': row[4],
                'detailed_sentiment': row[5], 'feed_url': feed_url,
                'source': source or 'Source inconnue',
                'roberta_score': row[7], 'theme': row[8],
            })
        return articles
    except Exception as e:
        logger.warning("[IA:TASK] Erreur fetch articles: %s", e)
        return []


def _save_report(domain: str, html: str, meta: dict, lang: str = 'en') -> None:
    """Sauvegarde le rapport dans instance/reports/latest_{domain}[_{lang}].json.
    EN → latest_{domain}.json (base, rétrocompatible)
    FR → latest_{domain}_fr.json
    """
    try:
        reports_dir = Path(__file__).parent.parent.parent / 'instance' / 'reports'
        reports_dir.mkdir(parents=True, exist_ok=True)
        suffix = f'_{lang}' if lang != 'en' else ''
        report_file = reports_dir / f'latest_{domain}{suffix}.json'
        with open(str(report_file), 'w', encoding='utf-8') as f:
            json.dump({
                'html_content': html,
                'html': html,
                'domain': domain,
                'lang': lang,
                'generated_at': datetime.now().isoformat(),
                **meta,
            }, f, ensure_ascii=False)
        logger.info("[IA:TASK] Rapport %s [%s] sauvegardé → %s", domain, lang, report_file)
    except Exception as e:
        logger.warning("[IA:TASK] Sauvegarde rapport échouée: %s", e)



# ── Entrées partagées par les deux langues d'un même cycle ──────────────────────

INPUTS_TTL = 6000            # 100 min : la version française démarre 30 min après l'anglaise
INPUTS_MAX_AGE_MIN = 100
INPUTS_VERSION = 2           # à incrémenter quand la sélection du corpus change : les entrées rangées par l'ancienne logique sont ignorées
_KEEP = ('id', 'title', 'content', 'pub_date', 'source', 'link', 'url', 'detailed_sentiment', 'sentiment_type',
         'roberta_score', 'sentiment_score', 'analysis_model', 'sentiment_confidence', 'scored', 'axis', 'relevance',
         'dupes', 'also_in', 'ref', 'extract_chars', 'theme', 'feed_url', 'source_type')


def _slim_corpus(corpus: dict) -> dict:
    """Corpus allégé pour Redis : le texte est coupé à la longueur réellement envoyée au modèle, les champs de travail retirés."""
    arts = []
    for a in corpus.get('articles', []):
        item = {k: a.get(k) for k in _KEEP if k in a}
        n = a.get('extract_chars', 0)
        item['content'] = (a.get('content') or '')[:n + 1] if n else ''
        arts.append(item)
    return {'articles': arts, 'stats': corpus.get('stats', {}), 'adaptive': corpus.get('adaptive', {})}


def _minutes_since(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0
    except (TypeError, ValueError):
        return float('inf')


def _prepare_inputs(app, domain: str, provider: str, model: str, report_generator) -> dict:
    """Corpus thématique + instantané de marché du cycle. La première langue du cycle les construit et les range dans Redis ;
    la seconde les reprend : mêmes articles, mêmes chiffres dans les deux versions (audit rapports D4)."""
    key = f'ia:report_inputs:{domain}'
    try:
        from Flask.utils.redis_cache import redis_get, redis_set
    except Exception:                                                # Redis indisponible : chaque langue construit les siennes
        redis_get = redis_set = None
    if redis_get:
        try:
            cached = redis_get(key)
            if (isinstance(cached, dict) and cached.get('corpus') and cached.get('provider') == provider
                    and cached.get('version') == INPUTS_VERSION
                    and _minutes_since(cached.get('created')) < INPUTS_MAX_AGE_MIN):
                cached['shared'] = True
                logger.info("[IA:TASK] Entrées du cycle reprises (%s) : %d articles", domain, len(cached['corpus'].get('articles', [])))
                return cached
        except Exception as e:
            logger.debug("[IA:TASK] lecture des entrées partagées: %s", e)

    from Flask.services import report_corpus
    db_manager = app.config.get('db_manager')
    pool = report_corpus.fetch_pool(db_manager, hours=report_corpus.window_hours(domain))
    articles = pool['articles']
    if not articles:
        logger.warning("[IA:TASK] fenêtre de %d h vide pour %s : repli sur les 300 derniers articles (sans tri thématique fiable)",
                       report_corpus.window_hours(domain), domain)
        articles = _fetch_articles(app, limit=300)
    corpus = None
    if articles:
        corpus = report_generator._select_corpus(
            articles, domain, provider, model,
            {'themes': pool['themes'], 'feed_categories': pool['feed_categories'], 'truncated': pool.get('truncated', False)}, True)

    snapshot = None
    try:
        from Flask.services.data_snapshot import collect_market_snapshot
        snapshot = collect_market_snapshot()
        logger.info("[IA:TASK] Snapshot marché collecté: %d sections",
                    len([k for k in snapshot if k not in ('snapshot_at', 'error')]))
    except Exception as snap_err:
        logger.warning("[IA:TASK] Snapshot marché indisponible: %s", snap_err)

    inputs = {'created': datetime.now(timezone.utc).isoformat(), 'provider': provider, 'shared': False, 'version': INPUTS_VERSION,
              'corpus': _slim_corpus(corpus) if corpus else None, 'snapshot': snapshot,
              'pool_size': len(articles)}
    if redis_set and corpus:
        try:
            redis_set(key, inputs, ttl=INPUTS_TTL)
        except Exception as e:
            logger.debug("[IA:TASK] écriture des entrées partagées: %s", e)
    return inputs


# ── Tâche principale ─────────────────────────────────────────────────────────

def _dedup_lock(key: str, ttl: int = 600) -> bool:
    """Verrou Redis anti-doublon. Retourne True si le verrou est acquis."""
    try:
        import redis as _redis
        r = _redis.Redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'))
        return bool(r.set(key, '1', nx=True, ex=ttl))
    except Exception:
        return True  # si Redis down, on laisse passer


def _dedup_unlock(key: str):
    try:
        import redis as _redis
        r = _redis.Redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'))
        r.delete(key)
    except Exception:
        pass


@celery_app.task(
    name='tasks.ia.generate_report',
    bind=True,
    queue='llm',
    max_retries=0,
    time_limit=900,       # 15 min hard limit (create_app ~4 min + BGE-M3 + FAISS 113k + Gemini)
    soft_time_limit=840,  # 14 min → SoftTimeLimitExceeded → log propre
)
def generate_ia_report(self, query: str, domain: str, provider: str,
                       model: str, use_rag: bool, deep_analysis: bool,
                       charts: list, lang: str = 'en') -> dict:
    """
    Génère un rapport IA de manière asynchrone.

    Args:
        query        : Question / sujet d'analyse
        domain       : geopolitique | economique | securite | social | satellite | synthese
        provider     : openrouter | anthropic | deepseek | openai | local
        model        : Identifiant du modèle (ou '' pour le défaut)
        use_rag      : Utiliser RAG FAISS pour enrichir le contexte
        deep_analysis: Analyse approfondie (plus d'articles)
        charts       : Liste de types de graphiques demandés
        lang         : Langue de rédaction du rapport (en|fr)

    Returns:
        dict avec html_content, success, model, articles_used, rag_docs, provider
    """
    # ── Dedup : empêcher 2 rapports du même domaine+lang en parallèle ──
    lock_key = f'lock:ia_report:{domain}:{lang}'
    if not _dedup_lock(lock_key, ttl=600):
        logger.warning("[IA:TASK] Rapport %s [%s] déjà en cours — skip (dedup)", domain, lang)
        return {'success': False, 'error': f'Rapport {domain} [{lang}] déjà en cours (dedup)', 'skipped': True}

    logger.info(
        "[IA:TASK] Démarrage génération rapport — domain=%s lang=%s provider=%s model=%s",
        domain, lang, provider, model or 'auto',
    )

    app = _get_app()
    with app.app_context():
        report_generator = app.config.get('REPORT_GENERATOR')
        remote_llm_service = app.config.get('REMOTE_LLM_SERVICE')

        if not report_generator:
            logger.error("[IA:TASK] REPORT_GENERATOR non disponible dans app.config")
            _dedup_unlock(lock_key)
            return {
                'success': False,
                'error': 'report_generator non disponible',
                'html_content': '',
            }

        # Injecter remote_llm_service si absent
        if remote_llm_service and not getattr(report_generator, 'remote_llm_service', None):
            report_generator.remote_llm_service = remote_llm_service

        # Configurer le provider distant
        # Gemini en priorité (1500 RPD free) — OpenRouter en fallback (50 RPD free)
        ai_pref = 'remote'
        if ai_pref == 'remote' and remote_llm_service:
            try:
                effective_provider = provider
                if effective_provider in getattr(remote_llm_service, 'providers', {}):
                    # Le modèle demandé (`model`) est passé à chaque appel (generate_structured, budget du corpus) : il n'est plus
                    # inscrit dans la configuration du service, qui reste celle du worker pour les rapports suivants.
                    remote_llm_service.set_active_provider(effective_provider)
                    logger.info("[IA:TASK] Provider effectif: %s", effective_provider)
            except Exception as cfg_err:
                logger.warning("[IA:TASK] Config provider: %s", cfg_err)

        # Corpus thématique et instantané du cycle (partagés entre le rapport EN et le rapport FR)
        inputs = _prepare_inputs(app, domain, provider, model, report_generator)
        corpus = inputs.get('corpus')
        market_snapshot = inputs.get('snapshot')
        articles = (corpus or {}).get('articles', [])

        # Générer le rapport (lang injecté dans le prompt via report_generator)
        try:
            result = report_generator.generate_strategic_report(
                user_query=query,
                report_type=domain,
                articles=articles,
                ai_preference=ai_pref,
                provider=provider,
                model=model,
                selected_charts=charts or None,
                market_snapshot=market_snapshot,
                lang=lang,
                corpus=corpus,
            )
        except Exception as gen_err:
            logger.error("[IA:TASK] Erreur generate_strategic_report: %s", gen_err, exc_info=True)
            _dedup_unlock(lock_key)
            return {
                'success': False,
                'error': str(gen_err),
                'html_content': '',
                'domain': domain,
                'provider': provider,
            }

        html_content = result.get('report_html', '') or result.get('html_content', '')
        success_gen  = result.get('success', False)
        meta         = result.get('metadata', {})
        rag_docs     = (
            meta.get('rag_docs', 0)
            or result.get('rag_docs', 0)
            or sum((meta.get('rag_context') or {}).get('sources_distribution', {}).values())
        )
        model_used   = meta.get('model_used', model or provider)
        document     = meta.get('document') or {}

        # Archive permanente + Archiviste (seulement un vrai rapport : un mode dégradé sans texte n'a rien à archiver)
        archive_id = None
        if html_content and success_gen and document.get('sections'):
            try:
                from Flask.services import report_archive
                db_manager = app.config.get('db_manager')
                report_archive.replay_pending(db_manager)         # rapports restés sur disque faute de base lors d'un cycle précédent
                archive_id = report_archive.save_report(
                    db_manager, domain=domain, lang=lang, html=html_content, document=document, model=model_used,
                    provider=provider, articles_used=len(articles), rag_docs=rag_docs, snapshot=market_snapshot,
                    corpus_stats=meta.get('corpus'), query=query)
                report_archive.ingest_into_archiviste(domain, lang, document.get('generated_at'), document)
                if archive_id:
                    # PDF préparé maintenant (première consultation instantanée, pièce jointe de l'e-mail) ; sans WeasyPrint : ignoré
                    from Flask.services import report_pdf
                    from Flask.services.report_labels import report_type_label
                    report_pdf.ensure_pdf({'id': archive_id, 'html': html_content, 'lang': lang, 'domain': domain,
                                           'title': report_type_label(document.get('report_type') or domain, lang),
                                           'generated_at': document.get('generated_at')})
            except Exception as arch_err:
                logger.warning("[IA:TASK] Archivage du rapport échoué: %s", arch_err)

        # Sauvegarder le rapport (pour GET /api/ia/last-report/<domain>)
        # Sauvegarder même en mode dégradé (charts + données restent utiles)
        if html_content:
            _save_report(domain, html_content, {
                'model': model_used,
                'articles_used': len(articles),
                'articles_pool': inputs.get('pool_size', len(articles)),
                'rag_docs': rag_docs,
                'provider': provider,
                'degraded': not success_gen,
                'market_snapshot': market_snapshot,
                'corpus': meta.get('corpus'),
                'quality': (document.get('quality') or {}),
                'archive_id': archive_id,
                'shared_inputs': bool(inputs.get('shared')),
            }, lang=lang)

        logger.info(
            "[IA:TASK] Rapport %s [%s] terminé — success=%s model=%s articles=%d rag=%d archive=%s partagé=%s",
            domain, lang, success_gen, model_used, len(articles), rag_docs, archive_id, inputs.get('shared'),
        )

        _dedup_unlock(lock_key)
        return {
            'success':       True,
            'html_content':  html_content,
            'domain':        domain,
            'model':         model_used,
            'articles_used': len(articles),
            'rag_docs':      rag_docs,
            'provider':      provider,
            'llm_success':   success_gen,
            'archive_id':    archive_id,
        }
