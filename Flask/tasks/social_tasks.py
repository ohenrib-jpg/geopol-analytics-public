"""
Tâches Celery — Veille Sociale (NLP sentiment, collecte posts)
Déporte le traitement RoBERTa hors de gunicorn.
"""

import logging
from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)


def _get_app():
    """Crée/récupère l'app Flask — utilise le cache partagé."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()


def _get_social_aggregator():
    """Récupère le social_aggregator depuis le contexte Flask."""
    app = _get_app()
    agg = app.config.get('social_aggregator')
    if not agg:
        raise RuntimeError("social_aggregator non disponible dans app.config")
    return agg


def _get_sentiment_analyzer():
    """Récupère le SentimentAnalyzer depuis app.config (initialisé par init_analyzers).
    Utilisé par les tâches sentiment sur slow-worker qui n'a pas social_aggregator.
    Lazy-load fallback si init_analyzers a échoué au démarrage."""
    app = _get_app()
    sa = app.config.get('sentiment_analyzer')
    if not sa:
        logger.warning("[SENTIMENT] sentiment_analyzer absent de app.config — tentative lazy-load")
        try:
            from Flask.sentiment_analyzer import SentimentAnalyzer
            sa = SentimentAnalyzer()
            app.config['sentiment_analyzer'] = sa
            logger.info("[SENTIMENT] SentimentAnalyzer lazy-loaded avec succès")
        except Exception as e:
            raise RuntimeError(f"sentiment_analyzer non disponible et lazy-load échoué: {e}")
    return sa


def _analyze_posts_sentiment(posts, sentiment_analyzer):
    """Analyse le sentiment d'une liste de posts via SentimentAnalyzer (RoBERTa).
    Logique identique à SocialAggregator.analyze_social_sentiment() sans dépendance."""
    results = []
    for post in posts:
        try:
            title = post.get('title', '') or ''
            content = post.get('content', '') or ''
            title_stripped = title.rstrip('\u2026').rstrip('.')
            if content.startswith(title_stripped) and len(title_stripped) >= 10:
                text = content
            else:
                text = f"{title} {content}".strip()
            result = sentiment_analyzer.analyze_sentiment(text)
            post['sentiment_score'] = result.get('score', 0.0)
            post['sentiment_type'] = result.get('type', 'neutral')
            post['sentiment_confidence'] = result.get('confidence', 0.0)
        except Exception as e:
            logger.warning(f"[SENTIMENT] Erreur post {post.get('id')}: {e}")
            post['sentiment_score'] = 0.0
            post['sentiment_type'] = 'neutral'
            post['sentiment_confidence'] = 0.0
        results.append(post)
    return results


@celery_app.task(name='geopol.social.analyze_sentiment_batch', bind=True, max_retries=1)
def analyze_sentiment_batch(self, batch_size=50, days=30, all_time=False):
    """
    Ré-analyse en batch les posts dont le sentiment est 'neutral' avec score=0.0.
    - all_time=True  : traite TOUS les posts sans filtre de date (pour rattrapage historique)
    - all_time=False : filtre sur les `days` derniers jours
    Utilisé pour rattraper l'historique et par la route /api/social/reanalyze-sentiment.
    """
    try:
        app = _get_app()
        with app.app_context():
            from datetime import datetime, timedelta

            sa = _get_sentiment_analyzer()
            db_mgr = app.config.get('db_manager')
            conn = db_mgr.get_connection()
            cursor = conn.cursor()

            if all_time:
                cursor.execute("""
                    SELECT id, title, content, source_type
                    FROM social_posts
                    WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                      AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                    ORDER BY pub_date DESC
                    LIMIT %s
                """, (min(batch_size, 200),))
            else:
                cutoff = (datetime.now() - timedelta(days=days)).isoformat()
                cursor.execute("""
                    SELECT id, title, content, source_type
                    FROM social_posts
                    WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                      AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                      AND pub_date > %s
                    ORDER BY pub_date DESC
                    LIMIT %s
                """, (cutoff, min(batch_size, 200)))

            rows = cursor.fetchall()
            if not rows:
                conn.close()
                return {'analyzed': 0, 'message': 'Aucun post à ré-analyser'}

            posts = [{'id': r['id'], 'title': r['title'] or '', 'content': r['content'] or '',
                      'source_type': r['source_type']} for r in rows]

            analyzed = _analyze_posts_sentiment(posts, sa)

            updated = 0
            for p in analyzed:
                confidence = p.get('sentiment_confidence', 0.0)
                if not confidence:
                    confidence = 0.15  # floor pour marquer comme analyse
                cursor.execute("""
                    UPDATE social_posts
                    SET sentiment_score = %s, sentiment_type = %s, sentiment_confidence = %s
                    WHERE id = %s
                """, (p['sentiment_score'], p['sentiment_type'],
                      confidence, p['id']))
                updated += 1

            conn.commit()
            conn.close()

            logger.info(f"[CELERY] Sentiment batch: {updated}/{len(rows)} posts mis à jour")
            return {'analyzed': len(rows), 'updated': updated}

    except Exception as e:
        logger.error(f"[CELERY] Erreur analyze_sentiment_batch: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60)


@celery_app.task(name='geopol.social.reanalyze_neutral_loop', bind=True, max_retries=0,
                 time_limit=900, soft_time_limit=840)
def reanalyze_neutral_loop(self, batch_size=400, processed_total=0, updated_total=0, max_total=5000):
    """
    Tâche auto-chaînée : traite les posts neutral/0.0 en boucle par batches.
    Se re-queue tant qu'il reste des posts à traiter (countdown=10s entre batches).
    Arrêt automatique quand plus rien à traiter ou max_total atteint.
    max_total=3000 par défaut → garde-fou pour ne pas monopoliser le worker.
    """
    try:
        app = _get_app()
        with app.app_context():
            sa = _get_sentiment_analyzer()
            db_mgr = app.config.get('db_manager')
            conn = db_mgr.get_connection()
            cursor = conn.cursor()

            # Garde-fou : arrêter si on a déjà traité max_total posts dans ce cycle
            if max_total and processed_total >= max_total:
                conn.close()
                logger.info(f"[LOOP] Garde-fou atteint ({max_total} posts) — {processed_total} traités, {updated_total} mis à jour")
                return {
                    'done': True,
                    'processed_total': processed_total,
                    'updated_total': updated_total,
                    'message': f'Garde-fou {max_total} posts atteint, reste traité au prochain cycle'
                }

            # Compter le total restant pour le log
            cursor.execute("""
                SELECT COUNT(*) as cnt FROM social_posts
                WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
            """)
            remaining = cursor.fetchone()['cnt']

            if remaining == 0:
                conn.close()
                logger.info(f"[LOOP] Ré-analyse terminée — total: {processed_total} traités, {updated_total} mis à jour")
                return {
                    'done': True,
                    'processed_total': processed_total,
                    'updated_total': updated_total,
                    'message': 'Tous les posts neutral ont été ré-analysés'
                }

            # Récupérer un batch
            cursor.execute("""
                SELECT id, title, content, source_type
                FROM social_posts
                WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                ORDER BY pub_date DESC
                LIMIT %s
                FOR UPDATE SKIP LOCKED
            """, (batch_size,))

            rows = cursor.fetchall()
            posts = [{'id': r['id'], 'title': r['title'] or '', 'content': r['content'] or '',
                      'source_type': r['source_type']} for r in rows]

            try:
                analyzed = _analyze_posts_sentiment(posts, sa)
            except Exception as e:
                conn.close()
                logger.error(f"[LOOP] Erreur analyse sentiment: {e}", exc_info=True)
                return {'done': False, 'error': str(e), 'processed_total': processed_total}

            updated = 0
            for p in analyzed:
                confidence = p.get('sentiment_confidence', 0.0)
                if not confidence:
                    confidence = 0.15  # floor pour marquer comme analyse
                cursor.execute("""
                    UPDATE social_posts
                    SET sentiment_score = %s, sentiment_type = %s, sentiment_confidence = %s
                    WHERE id = %s
                """, (p['sentiment_score'], p['sentiment_type'],
                      confidence, p['id']))
                updated += 1

            conn.commit()
            conn.close()

            batch_len = len(rows)
            new_total = processed_total + batch_len
            new_updated = updated_total + updated

            # Liberer la memoire RoBERTa intermediaire
            del analyzed, posts, rows
            import gc
            gc.collect()
            logger.info(f"[LOOP] Batch {batch_len} posts ({updated} mis à jour) — reste ~{remaining - batch_len} — total: {new_total}")

            # Re-queue si encore des posts à traiter (et garde-fou non atteint)
            if remaining > batch_len and (not max_total or new_total < max_total):
                reanalyze_neutral_loop.apply_async(
                    kwargs={
                        'batch_size': batch_size,
                        'processed_total': new_total,
                        'updated_total': new_updated,
                        'max_total': max_total
                    },
                    countdown=60,  # 60s entre batches — laisser le slow-worker respirer (6G budget)
                    queue='slow'   # CRITICAL: self-chain must stay on slow-worker (RoBERTa)
                )
                return {
                    'done': False,
                    'batch_processed': batch_len,
                    'batch_updated': updated,
                    'processed_total': new_total,
                    'remaining': remaining - batch_len
                }

            logger.info(f"[LOOP] Ré-analyse terminée — {new_total} traités, {new_updated} mis à jour")
            return {
                'done': True,
                'processed_total': new_total,
                'updated_total': new_updated,
                'message': 'Tous les posts neutral ont été ré-analysés'
            }

    except Exception as e:
        logger.error(f"[CELERY] Erreur reanalyze_neutral_loop: {e}", exc_info=True)
        return {'done': False, 'error': str(e), 'processed_total': processed_total}


@celery_app.task(name='geopol.social.reanalyze_articles_sentiment', bind=True, max_retries=0,
                 time_limit=900, soft_time_limit=840)
def reanalyze_articles_sentiment(self, batch_size=200, processed_total=0, updated_total=0, max_total=3000):
    """
    Ré-analyse le sentiment des articles RSS stockés avec neutral/0.0 (model=deferred).
    Même pattern auto-chaîné que reanalyze_neutral_loop mais pour la table articles.
    Exécuté sur slow-worker (RoBERTa).
    """
    try:
        app = _get_app()
        with app.app_context():
            sa = _get_sentiment_analyzer()
            db_mgr = app.config.get('db_manager')
            conn = db_mgr.get_connection()
            cursor = conn.cursor()

            if max_total and processed_total >= max_total:
                conn.close()
                logger.info("[ARTICLES:LOOP] Garde-fou %d atteint — %d traités, %d mis à jour",
                            max_total, processed_total, updated_total)
                return {'done': True, 'processed_total': processed_total, 'updated_total': updated_total}

            cursor.execute("""
                SELECT COUNT(*) as cnt FROM articles
                WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                  AND pub_date > NOW() - INTERVAL '14 days'
            """)
            remaining = cursor.fetchone()['cnt']

            if remaining == 0:
                conn.close()
                logger.info("[ARTICLES:LOOP] Terminé — %d traités, %d mis à jour", processed_total, updated_total)
                return {'done': True, 'processed_total': processed_total, 'updated_total': updated_total}

            cursor.execute("""
                SELECT id, title, content
                FROM articles
                WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                  AND pub_date > NOW() - INTERVAL '14 days'
                ORDER BY pub_date DESC
                LIMIT %s
                FOR UPDATE SKIP LOCKED
            """, (batch_size,))

            rows = cursor.fetchall()
            if not rows:
                conn.close()
                return {'done': True, 'processed_total': processed_total, 'updated_total': updated_total}

            updated = 0
            for row in rows:
                try:
                    text = f"{row['title'] or ''} {row['content'] or ''}"
                    result = sa.analyze_sentiment_with_score(text)
                    score = result.get('score', 0.0)
                    stype = result.get('type', 'neutral')
                    confidence = result.get('confidence', 0.0) or 0.15
                    cursor.execute("""
                        UPDATE articles
                        SET sentiment_score = %s, sentiment_type = %s, detailed_sentiment = %s,
                            sentiment_confidence = %s, roberta_score = %s, analysis_model = %s
                        WHERE id = %s
                    """, (score, stype, stype, confidence, score, result.get('model', 'roberta'), row['id']))
                    updated += 1
                except Exception as e:
                    logger.debug("[ARTICLES:LOOP] Erreur article %s: %s", row['id'], e)

            conn.commit()
            conn.close()

            batch_len = len(rows)
            new_total = processed_total + batch_len
            new_updated = updated_total + updated

            import gc
            gc.collect()
            logger.info("[ARTICLES:LOOP] Batch %d articles (%d mis à jour) — reste ~%d — total: %d",
                        batch_len, updated, remaining - batch_len, new_total)

            if remaining > batch_len and (not max_total or new_total < max_total):
                reanalyze_articles_sentiment.apply_async(
                    kwargs={
                        'batch_size': batch_size,
                        'processed_total': new_total,
                        'updated_total': new_updated,
                        'max_total': max_total,
                    },
                    countdown=10,
                    queue='slow'
                )

            return {'done': remaining <= batch_len, 'processed_total': new_total, 'updated_total': new_updated}

    except Exception as e:
        logger.error("[CELERY] Erreur reanalyze_articles_sentiment: %s", e, exc_info=True)
        return {'done': False, 'error': str(e), 'processed_total': processed_total}


@celery_app.task(name='geopol.social.fetch_and_analyze', bind=True, max_retries=1,
                 time_limit=900, soft_time_limit=840)
def fetch_and_analyze(self):
    """
    Phase 1 : Collecte les posts sociaux récents et les sauvegarde (tous en neutral), **source par source** dès
              qu'elle a répondu (audit OSoME, C17) : un dépassement de la limite de temps, ou une source qui ne répond
              pas, ne fait plus perdre ce qui est déjà collecté.
    Phase 2 : Chaîne reanalyze_neutral_loop pour analyser le sentiment de TOUS
              les posts neutral en batches auto-régulés (background, faible mémoire).
    """
    counts = {'fetched': 0, 'saved': 0}
    try:
        from datetime import datetime, timedelta

        app = _get_app()
        with app.app_context():
            agg = _get_social_aggregator()

            cutoff_date = datetime.now() - timedelta(days=1)

            from Flask import osome_pipeline
            db_manager = app.config.get('db_manager')

            def _save_source(name, source_posts):
                # Sentiment traité ensuite par la boucle de ré-analyse : tous les posts entrent en neutral
                neutral = [{**p, 'sentiment_score': 0.0, 'sentiment_type': 'neutral', 'sentiment_confidence': 0.0}
                           for p in source_posts]
                counts['fetched'] += len(source_posts)
                counts['saved'] += agg.save_social_posts(neutral)

            interrupted = None
            error = None
            try:
                agg.fetch_recent_posts(cutoff_date, on_source_done=_save_source)
            except Exception as e:                    # inclut SoftTimeLimitExceeded (Exception) : ce qui est déjà enregistré reste
                if type(e).__name__ not in ('SoftTimeLimitExceeded', 'TimeLimitExceeded') and not counts['saved']:
                    raise                             # rien d'enregistré : échec franc (nouvelle tentative plus bas)
                interrupted = type(e).__name__
                error = str(e)
                logger.warning("[CELERY] Social fetch interrompu (%s) : %d récupérés, %d enregistrés avant l'arrêt",
                               interrupted, counts['fetched'], counts['saved'])

            report = getattr(agg, 'last_fetch_report', None) or {}
            timed_out = list(report.get('timed_out') or [])

            if not counts['fetched']:
                logger.info("[CELERY] Social fetch: aucun post récupéré")
                osome_pipeline.record_fetch(db_manager, 0, 0)
                return {'fetched': 0, 'saved': 0, 'partial': bool(interrupted or timed_out), 'timed_out': timed_out}

            # Marquer le run dans Redis APRÈS la sauvegarde réussie
            from Flask.utils.redis_cache import redis_set
            redis_set('social:fetch:last_run', datetime.utcnow().isoformat(), 86400)
            osome_pipeline.record_fetch(db_manager, counts['fetched'], counts['saved'])

            logger.info("[CELERY] Social fetch: %d récupérés, %d sauvegardés%s — chaînage analyse sentiment",
                        counts['fetched'], counts['saved'],
                        (' (collecte partielle : %s)' % (interrupted or 'sources trop lentes : ' + ', '.join(timed_out))) if (interrupted or timed_out) else '')

            # Chaîner le loop de ré-analyse sentiment (batches de 400, max 10000 posts/cycle)
            # → slow-worker (RoBERTa ML, 6G budget)
            reanalyze_neutral_loop.apply_async(
                kwargs={'batch_size': 400, 'processed_total': 0, 'updated_total': 0, 'max_total': 5000},
                countdown=30,  # 30s pour laisser les INSERT se propager
                queue='slow'
            )

            result = {'fetched': counts['fetched'], 'saved': counts['saved']}
            if interrupted or timed_out:
                result.update({'partial': True, 'timed_out': timed_out, 'interrupted': interrupted, 'error': error})
            return result

    except Exception as e:
        logger.error(f"[CELERY] Erreur fetch_and_analyze: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.social.compute_facteur_z', bind=True, max_retries=2,
                 time_limit=900, soft_time_limit=840)
def compute_facteur_z(self):
    """
    Calcule le Facteur Z (divergence RSS vs social) sur les dernières 24h.
    Planifié 4x/jour (0h15, 6h15, 12h15, 18h15 UTC).
    L'historique des snapshots permet les moyennes glissantes 3/7/14j.
    Tier-2 : persistance disque en cas de perte Redis.
    """
    import json
    import os
    from datetime import datetime

    DISK_CACHE = '/var/www/geopol/instance/facteur_z_cache.json'

    def _save_disk_cache(data):
        try:
            with open(DISK_CACHE, 'w') as f:
                json.dump(data, f)
        except Exception as exc:
            logger.warning(f"[FZ] Échec cache disque: {exc}")

    def _load_disk_cache():
        try:
            if os.path.exists(DISK_CACHE):
                with open(DISK_CACHE) as f:
                    return json.load(f)
        except Exception:
            pass
        return None

    try:
        app = _get_app()
        with app.app_context():
            from Flask.social_comparator_v3 import SocialComparatorV3
            db_manager = app.config.get('db_manager')
            if db_manager is None:
                logger.error("[SOCIAL:CELERY] db_manager absent dans config — facteur_z impossible")
                return {'success': False, 'error': 'db_manager absent'}

            comparator = SocialComparatorV3(db_manager)
            result = comparator.compare_rss_vs_social(days=1)

            if result.get('success'):
                summary = result.get('summary', {})
                fz = summary.get('factor_z') or result.get('factor_z') or result.get('facteur_z')
                interpretation = summary.get('interpretation', '')
                tension = summary.get('tension_level', 'low')

                payload = {
                    'factor_z': fz,
                    'interpretation': interpretation,
                    'tension_level': tension,
                    'confidence': summary.get('confidence', 'medium'),
                    'events_count': summary.get('events_count', 0),
                    'computed_at': datetime.utcnow().isoformat(),
                }

                # Tier-1 : Redis (TTL 24h)
                from Flask.utils.redis_cache import redis_set, persist_indicator
                redis_set('social:facteur_z:latest', payload, 86400)

                # Tier-2 : disque (survit aux restarts Redis/workers)
                _save_disk_cache(payload)

                # Tier-3 : PostgreSQL (archive permanente pour OMEGA)
                try:
                    persist_indicator('facteur_z', {
                        'score': fz, 'tension': tension,
                        'confidence': payload.get('confidence'),
                        'events_count': payload.get('events_count', 0),
                    }, redis_key='ts:facteur_z', ttl=86400)
                except Exception:
                    pass

                logger.info(f"[CELERY] Facteur Z calculé — score={fz}, tension={tension}")
                return {'success': True, 'factor_z': fz, 'tension': tension}
            else:
                error_msg = result.get('error', 'unknown')
                logger.warning(f"[CELERY] Facteur Z échec : {error_msg}")
                # Retry dans 10min au lieu d'échouer silencieusement
                if self.request.retries < self.max_retries:
                    raise self.retry(countdown=600, exc=RuntimeError(error_msg))
                # Dernier recours : charger cache disque tier-2
                cached = _load_disk_cache()
                if cached:
                    from Flask.utils.redis_cache import redis_set
                    redis_set('social:facteur_z:latest', cached, 86400)
                    logger.info("[CELERY] Facteur Z — fallback cache disque restauré dans Redis")
                return {'success': False, 'error': error_msg, 'fallback': cached is not None}

    except Exception as e:
        logger.error(f"[CELERY] Erreur compute_facteur_z: {e}", exc_info=True)
        # Retry dans 10min
        raise self.retry(exc=e, countdown=600)
