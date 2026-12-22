"""
Routes Sociales - Agrégation et Analyse
Gestion des flux sociaux et analyse de sentiment
"""

from flask import Blueprint, jsonify, request, current_app
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List
import json
import threading
import time
import uuid

from ...context import AppContext
from Flask.utils.access import login_quota, superadmin_required

logger = logging.getLogger(__name__)


def create_social_blueprint(ctx: AppContext) -> Blueprint:
    """
    Crée le blueprint Social

    Args:
        ctx: AppContext contenant les dépendances

    Returns:
        Blueprint configuré pour les routes sociales
    """
    social_bp = Blueprint('social', __name__, url_prefix='/api/social')

    # Récupérer les services depuis le contexte (getattr pour robustesse)
    social_aggregator = getattr(ctx, 'social_aggregator', None)
    db_manager = ctx.db_manager

    # Jobs de collecte asynchrones (partagés via closure)
    _collection_jobs: Dict[str, Any] = {}

    if not social_aggregator:
        logger.error("[SOCIAL] SocialAggregator manquant pour créer le blueprint")
        return None

    # ============================================================
    # ROUTES FRONT-END (appelées par social-aggregator.js)
    # ============================================================

    @social_bp.route('/fetch-posts', methods=['POST'])
    @login_quota('job')
    def fetch_social_posts_compat():
        """
        Démarre une collecte asynchrone (thread background).
        Retourne 202 immédiatement avec un job_id.
        Le client poll /collection-status/<job_id> jusqu'à completion.
        """
        MAX_ROBERTA_POSTS = 50  # Au-delà → sentiment neutre par défaut (réduit pour éviter timeout)

        data = request.get_json() or {}
        days = int(data.get('days', 1))
        job_id = uuid.uuid4().hex[:10]

        _collection_jobs[job_id] = {
            'status': 'running',
            'phase': 'fetching',
            'posts_fetched': 0,
            'posts_analyzed': 0,
            'posts_saved': 0,
            'posts_count': 0,
            'started_at': datetime.now().isoformat(),
            'error': None,
            'sample_posts': []
        }

        def run_collection():
            _start = time.time()
            MAX_JOB_DURATION = 180  # 3 min max pour tout le job (fetch+analyze+save)
            try:
                cutoff_date = datetime.now() - timedelta(days=days)
                logger.info(f"📡 [JOB {job_id}] Collecte depuis {days} jour(s)")

                # Phase 1 — fetch
                _collection_jobs[job_id]['phase'] = 'fetching'
                posts = social_aggregator.fetch_recent_posts(cutoff_date)
                _collection_jobs[job_id]['posts_fetched'] = len(posts)
                elapsed_fetch = time.time() - _start
                logger.info(f"[JOB {job_id}] {len(posts)} posts récupérés en {elapsed_fetch:.0f}s")

                if time.time() - _start > MAX_JOB_DURATION:
                    raise TimeoutError(f"Job dépassé {MAX_JOB_DURATION}s après fetch")

                # Phase 2 — tri + analyse RoBERTa (top N seulement)
                _collection_jobs[job_id]['phase'] = 'analyzing'
                posts_sorted = sorted(posts, key=lambda p: (
                    p.get('engagement', {}).get('likes', 0)
                    + p.get('engagement', {}).get('reposts', 0)
                    + p.get('engagement', {}).get('upvotes', 0)
                    + p.get('engagement', {}).get('comments', 0)
                ), reverse=True)

                to_analyze = posts_sorted[:MAX_ROBERTA_POSTS]
                to_skip    = posts_sorted[MAX_ROBERTA_POSTS:]

                analyzed = social_aggregator.analyze_social_sentiment(to_analyze)
                _collection_jobs[job_id]['posts_analyzed'] = len(analyzed)
                logger.info(f"[JOB {job_id}] RoBERTa: {len(analyzed)}/{len(posts)} posts")

                skipped = [{
                    **p,
                    'sentiment_score': 0.0,
                    'sentiment_type': 'neutral',
                    'sentiment_confidence': 0.0
                } for p in to_skip]

                # Phase 3 — sauvegarde
                _collection_jobs[job_id]['phase'] = 'saving'
                all_posts = analyzed + skipped
                saved_count = social_aggregator.save_social_posts(all_posts)
                logger.info(f"[JOB {job_id}] {saved_count} posts sauvegardés")

                elapsed = time.time() - _start
                logger.info(f"[JOB {job_id}] Terminé en {elapsed:.0f}s — {saved_count} posts")
                _collection_jobs[job_id].update({
                    'status': 'done',
                    'phase': 'done',
                    'posts_saved': saved_count,
                    'posts_count': len(all_posts),
                    'sample_posts': all_posts[:50]
                })

            except Exception as e:
                elapsed = time.time() - _start
                logger.error(f"[ERROR] Job {job_id} après {elapsed:.0f}s: {e}")
                _collection_jobs[job_id].update({
                    'status': 'error',
                    'phase': 'error',
                    'error': f"{e} (après {elapsed:.0f}s)"
                })

        thread = threading.Thread(target=run_collection, daemon=True)
        thread.start()

        return jsonify({
            'success': True,
            'job_id': job_id,
            'status': 'started',
            'message': 'Collecte démarrée en arrière-plan'
        }), 202

    @social_bp.route('/collection-status/<job_id>', methods=['GET'])
    def get_collection_status(job_id):
        """
        Statut d'un job de collecte asynchrone.
        """
        job = _collection_jobs.get(job_id)
        if not job:
            return jsonify({'success': False, 'error': 'Job introuvable'}), 404
        return jsonify({'success': True, **job}), 200

    @social_bp.route('/top-themes', methods=['GET'])
    def get_top_emotion_themes():
        """
        Récupère les 5 thèmes émotionnels les plus discussés
        Appelé par SocialAggregatorManager.loadTopThemes()
        """
        try:
            days = int(request.args.get('days', 1))
            top_themes = social_aggregator.get_top_emotion_themes(days)

            return jsonify({
                'success': True,
                'themes': top_themes,
                'period_days': days
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_top_emotion_themes: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/statistics', methods=['GET'])
    def get_social_statistics():
        """
        Statistiques des posts sociaux sur N jours
        Appelé par SocialAggregatorManager.loadStatistics()
        Retourne total_posts, sentiment_distribution, etc.
        """
        try:
            days = int(request.args.get('days', 7))
            stats = social_aggregator.get_social_statistics(days)

            return jsonify({
                'success': True,
                'statistics': stats
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_social_statistics: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/compare', methods=['POST'])
    def compare_rss_vs_social():
        """
        Retourne la moyenne glissante Facteur Z sur la fenêtre demandée (days=1/3/7/14).
        Snapshots pré-calculés 2×/jour par Beat — cette route lit/moyenne, jamais de recalcul.
        """
        try:
            data = request.get_json() or {}
            days = min(int(data.get('days', 1)), 30)

            conn = db_manager.get_connection()
            cur = conn.cursor()

            cutoff = (datetime.now() - timedelta(days=days)).isoformat()
            cur.execute("""
                SELECT AVG(factor_z_value), COUNT(*),
                       MIN(factor_z_value), MAX(factor_z_value)
                FROM social_comparison_v3
                WHERE timestamp >= %s
            """, (cutoff,))
            avg_row = cur.fetchone()

            cur.execute("""
                SELECT timestamp, factor_z_value, factor_z_interpretation,
                       tension_level, confidence
                FROM social_comparison_v3
                ORDER BY id DESC LIMIT 1
            """)
            last_row = cur.fetchone()
            conn.close()

            # Dispatch Celery si aucun snapshot récent (<12h)
            task_dispatched = False
            if not last_row:
                needs_refresh = True
            else:
                last_ts = last_row[0]
                if hasattr(last_ts, 'timestamp'):
                    age_hours = (datetime.now() - last_ts).total_seconds() / 3600
                else:
                    age_hours = 999
                needs_refresh = age_hours > 12

            if needs_refresh:
                try:
                    from Flask.celery_app import celery_app
                    celery_app.send_task(
                        'geopol.social.compute_facteur_z',
                        queue='data', expires=3600,
                    )
                    task_dispatched = True
                except Exception as e_celery:
                    logger.warning(f"[SOCIAL] Dispatch Celery échoué: {e_celery}")

            snapshot_count = avg_row[1] if avg_row else 0

            if snapshot_count > 0:
                avg_fz = round(float(avg_row[0]), 4) if avg_row[0] is not None else 0
                summary = {
                    'factor_z': avg_fz,
                    'snapshots_in_window': snapshot_count,
                    'window_days': days,
                    'min_fz': round(float(avg_row[2]), 4) if avg_row[2] is not None else 0,
                    'max_fz': round(float(avg_row[3]), 4) if avg_row[3] is not None else 0,
                }
                if last_row:
                    summary['latest_fz'] = float(last_row[1]) if last_row[1] is not None else 0
                    summary['interpretation'] = last_row[2] or ''
                    summary['tension_level'] = last_row[3] or ''
                    summary['confidence'] = last_row[4] or 'medium'
                    summary['computed_at'] = last_row[0].isoformat() if hasattr(last_row[0], 'isoformat') else str(last_row[0])

                return jsonify({
                    'success': True,
                    'source': 'db_v3_avg',
                    'task_dispatched': task_dispatched,
                    'summary': summary,
                }), 200
            elif task_dispatched:
                return jsonify({
                    'success': True,
                    'source': 'pending',
                    'task_dispatched': True,
                    'summary': {'factor_z': None, 'interpretation': 'Calcul en cours...'},
                }), 200
            else:
                return jsonify({
                    'success': False,
                    'message': 'Aucun snapshot V3 disponible',
                }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur compare_rss_vs_social: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/comparison-history', methods=['GET'])
    def get_comparison_history():
        """
        Historique des snapshots Facteur Z depuis social_comparison_v3.
        Paramètres : ?limit=30 &days=7 (filtre par fenêtre glissante)
        """
        try:
            limit = min(int(request.args.get('limit', 30)), 100)
            days = request.args.get('days')

            history = []
            try:
                conn = db_manager.get_connection()
                cur = conn.cursor()

                if days:
                    cutoff = (datetime.now() - timedelta(days=int(days))).isoformat()
                    cur.execute("""
                        SELECT timestamp, events_count, segments_count,
                               factor_z_value, factor_z_interpretation, tension_level,
                               analysis_json
                        FROM social_comparison_v3
                        WHERE timestamp >= %s
                        ORDER BY id DESC
                        LIMIT %s
                    """, (cutoff, limit))
                else:
                    cur.execute("""
                        SELECT timestamp, events_count, segments_count,
                               factor_z_value, factor_z_interpretation, tension_level,
                               analysis_json
                        FROM social_comparison_v3
                        ORDER BY id DESC
                        LIMIT %s
                    """, (limit,))

                for row in cur.fetchall():
                    # Extraire les vrais compteurs depuis analysis_json
                    rss_count = 0
                    social_count = 0
                    try:
                        analysis = json.loads(row[6]) if row[6] else {}
                        rss_count = analysis.get('rss_summary', {}).get('count', 0)
                        social_count = analysis.get('social_summary', {}).get('count', 0)
                    except Exception:
                        pass
                    history.append({
                        'timestamp': row[0].isoformat() if hasattr(row[0], 'isoformat') else str(row[0]),
                        'events_count': row[1] or 0,
                        'segments_count': row[2] or 0,
                        'rss_count': rss_count,
                        'social_count': social_count,
                        'factor_z': float(row[3]) if row[3] is not None else 0.0,
                        'interpretation': row[4] or '',
                        'tension_level': row[5] or '',
                    })
                conn.close()
            except Exception as e3:
                logger.debug(f"[SOCIAL] V3 history error: {e3}")

            if not history:
                logger.info("[SOCIAL] comparison-history: aucune entrée V3")

            return jsonify({
                'success': True,
                'history': history
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_comparison_history: {e}")
            return jsonify({
                'success': True,
                'history': [],
                'note': str(e)
            }), 200

    # ============================================================
    # ROUTES EXISTANTES
    # ============================================================

    @social_bp.route('/sources', methods=['GET'])
    def get_social_sources():
        """
        Liste les sources sociales configurées

        Returns:
            {
                "success": true,
                "sources": [...]
            }
        """
        try:
            sources = social_aggregator.default_sources
            return jsonify({
                'success': True,
                'sources': sources,
                'count': len(sources)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_social_sources: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/fetch', methods=['POST'])
    @login_quota('job')
    def fetch_social_posts():
        """
        Récupère les posts sociaux depuis toutes les sources

        Body:
            days (int): Nombre de jours à récupérer (défaut: 1)

        Returns:
            {
                "success": true,
                "posts_fetched": 150,
                "posts_saved": 145,
                "sources": [...]
            }
        """
        try:
            data = request.get_json() or {}
            days = data.get('days', 1)

            cutoff_date = datetime.now() - timedelta(days=days)
            logger.info(f"📡 Récupération des posts sociaux depuis {days} jours")

            # Récupérer les posts
            posts = social_aggregator.fetch_recent_posts(cutoff_date)
            logger.info(f"[DATA] {len(posts)} posts récupérés")

            # Analyser le sentiment
            posts_with_sentiment = social_aggregator.analyze_social_sentiment(posts)

            # Sauvegarder dans la base de données
            saved_count = social_aggregator.save_social_posts(posts_with_sentiment)

            # Statistiques par source
            source_stats = {}
            for post in posts:
                source_type = post.get('source_type', 'unknown')
                source_stats[source_type] = source_stats.get(source_type, 0) + 1

            return jsonify({
                'success': True,
                'posts_fetched': len(posts),
                'posts_saved': saved_count,
                'sources': [{'type': k, 'count': v} for k, v in source_stats.items()],
                'period_days': days
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur fetch_social_posts: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/reanalyze-sentiment', methods=['POST'])
    @login_quota('job')
    def reanalyze_sentiment():
        """
        Ré-analyse le sentiment des posts stockés avec sentiment_type='neutral' et score=0.
        En mode Celery : lance la tâche en arrière-plan (non-bloquant).
        Sinon : traite directement par batch.
        """
        try:
            data = request.get_json() or {}
            batch_size = min(data.get('batch_size', 100), 200)
            days = data.get('days', 30)

            # Mode Celery — lancer en arrière-plan
            celery = current_app.config.get('CELERY')
            if celery:
                from Flask.tasks.social_tasks import analyze_sentiment_batch
                task = analyze_sentiment_batch.delay(batch_size=batch_size, days=days)
                return jsonify({
                    'success': True,
                    'mode': 'celery',
                    'task_id': task.id,
                    'message': f'Tâche lancée en arrière-plan (batch={batch_size})'
                }), 202

            # Fallback synchrone (sans Celery)
            cutoff_date = datetime.now() - timedelta(days=days)
            conn = social_aggregator.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, title, content FROM social_posts
                WHERE pub_date >= %s
                  AND (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
                ORDER BY pub_date DESC
                LIMIT %s
            """, (cutoff_date, batch_size))

            rows = cursor.fetchall()
            if not rows:
                conn.close()
                return jsonify({'success': True, 'message': 'Aucun post à ré-analyser', 'reanalyzed': 0}), 200

            posts_to_analyze = [{'id': r[0], 'title': r[1] or '', 'content': r[2] or ''} for r in rows]
            analyzed = social_aggregator.analyze_social_sentiment(posts_to_analyze)

            updated = 0
            for p in analyzed:
                if p.get('sentiment_type') != 'neutral' or p.get('sentiment_score', 0) != 0.0:
                    cursor.execute("""
                        UPDATE social_posts
                        SET sentiment_score = %s, sentiment_type = %s, sentiment_confidence = %s
                        WHERE id = %s
                    """, (p['sentiment_score'], p['sentiment_type'], p.get('sentiment_confidence', 0), p['id']))
                    updated += 1

            conn.commit()
            conn.close()

            logger.info(f"[REANALYZE] {len(rows)} posts traités, {updated} mis à jour")
            return jsonify({
                'success': True,
                'mode': 'sync',
                'total_processed': len(rows),
                'updated': updated,
                'remaining_neutral': max(0, len(rows) - updated)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Ré-analyse sentiment: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @social_bp.route('/reanalyze-all-neutral', methods=['POST'])
    @login_quota('job')
    def reanalyze_all_neutral():
        """
        Lance la ré-analyse complète de TOUS les posts neutral/0.0 via la tâche
        auto-chaînée reanalyze_neutral_loop (traite tout l'historique, pas de filtre date).
        Nécessite Celery.
        """
        try:
            data = request.get_json(force=True, silent=True) or {}
            batch_size = min(
                data.get('batch_size') or request.args.get('batch_size', 150, type=int),
                200
            )

            if not current_app.config.get('CELERY'):
                return jsonify({'success': False, 'error': 'Celery requis pour cette opération'}), 400

            # Compter d'abord le total à traiter
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) as cnt FROM social_posts
                WHERE (sentiment_type = 'neutral' OR sentiment_type IS NULL)
                  AND (sentiment_score = 0.0 OR sentiment_score IS NULL)
            """)
            total = cursor.fetchone()['cnt']
            conn.close()

            if total == 0:
                return jsonify({'success': True, 'message': 'Aucun post neutral à ré-analyser', 'total': 0}), 200

            from Flask.tasks.social_tasks import reanalyze_neutral_loop
            task = reanalyze_neutral_loop.delay(batch_size=batch_size)

            estimated_batches = (total // batch_size) + 1
            estimated_minutes = estimated_batches * 10 // 60 + 1

            logger.info(f"[REANALYZE-ALL] Lancement loop — {total} posts, batches de {batch_size}")
            return jsonify({
                'success': True,
                'task_id': task.id,
                'total_neutral': total,
                'batch_size': batch_size,
                'estimated_batches': estimated_batches,
                'message': f'Ré-analyse de {total} posts lancée (~{estimated_minutes} min)'
            }), 202

        except Exception as e:
            logger.error(f"[ERROR] reanalyze_all_neutral: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @social_bp.route('/posts', methods=['GET'])
    def get_social_posts():
        """
        Liste les posts sociaux récents

        Query params:
            limit (int): Nombre max de résultats (défaut: 50)
            days (int): Période en jours (défaut: 7)
            source_type (str): Filtrer par type de source

        Returns:
            {
                "success": true,
                "posts": [...]
            }
        """
        try:
            limit = request.args.get('limit', 50, type=int)
            days = request.args.get('days', 7, type=int)
            source_type = request.args.get('source_type', None)

            cutoff_date = datetime.now() - timedelta(days=days)

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            query = """
                SELECT id, title, content, link, pub_date, source, source_type, author,
                       sentiment_score, sentiment_type, sentiment_confidence, engagement
                FROM social_posts
                WHERE pub_date >= %s
            """
            params = [cutoff_date]

            if source_type:
                query += " AND source_type = %s"
                params.append(source_type)

            query += " ORDER BY pub_date DESC LIMIT %s"
            params.append(limit)

            cursor.execute(query, params)

            posts = []
            for row in cursor.fetchall():
                posts.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'link': row[3],
                    'pub_date': row[4],
                    'source': row[5],
                    'source_type': row[6],
                    'author': row[7],
                    'sentiment_score': row[8],
                    'sentiment_type': row[9],
                    'sentiment_confidence': row[10],
                    'engagement': json.loads(row[11]) if row[11] else {}
                })

            conn.close()

            return jsonify({
                'success': True,
                'posts': posts,
                'count': len(posts),
                'period_days': days
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_social_posts: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # NOTE: /stats et /health sont dans social/routes_metrics.py (osome_metrics blueprint)

    @social_bp.route('/emotions', methods=['GET'])
    def get_emotion_themes():
        """
        Thèmes émotionnels les plus discussés

        Query params:
            days (int): Période d'analyse (défaut: 1)

        Returns:
            {
                "success": true,
                "themes": [...]
            }
        """
        try:
            days = request.args.get('days', 1, type=int)
            themes = social_aggregator.get_top_emotion_themes(days=days)

            return jsonify({
                'success': True,
                'themes': themes,
                'period_days': days
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_emotion_themes: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/instances/status', methods=['GET'])
    def get_instance_status():
        """
        État des instances Nitter

        Returns:
            {
                "success": true,
                "instances": {...}
            }
        """
        try:
            status = social_aggregator.get_instance_status()

            return jsonify({
                'success': True,
                'instances': status
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_instance_status: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/instances/reset', methods=['POST'])
    @superadmin_required
    def reset_instance_blacklist():
        """
        Réinitialise la blacklist des instances

        Returns:
            {
                "success": true,
                "message": "Blacklist réinitialisée"
            }
        """
        try:
            social_aggregator.reset_blacklist()
            return jsonify({
                'success': True,
                'message': 'Blacklist des instances réinitialisée'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur reset_instance_blacklist: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/instances/add', methods=['POST'])
    def add_custom_instance():
        """
        Ajoute une instance Nitter personnalisée

        Body:
            {
                "instance_url": "https://custom.nitter.example"
            }

        Returns:
            {
                "success": true,
                "message": "Instance ajoutée"
            }
        """
        try:
            data = request.get_json() or {}
            instance_url = data.get('instance_url')

            if not instance_url:
                return jsonify({
                    'success': False,
                    'error': 'instance_url requis'
                }), 400

            social_aggregator.add_custom_instance(instance_url)
            return jsonify({
                'success': True,
                'message': f'Instance ajoutée: {instance_url}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur add_custom_instance: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @social_bp.route('/instances/remove', methods=['POST'])
    @superadmin_required
    def remove_instance():
        """
        Supprime une instance Nitter

        Body:
            {
                "instance_url": "https://nitter.example"
            }

        Returns:
            {
                "success": true,
                "message": "Instance supprimée"
            }
        """
        try:
            data = request.get_json() or {}
            instance_url = data.get('instance_url')

            if not instance_url:
                return jsonify({
                    'success': False,
                    'error': 'instance_url requis'
                }), 400

            social_aggregator.remove_instance(instance_url)
            return jsonify({
                'success': True,
                'message': f'Instance supprimée: {instance_url}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur remove_instance: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    return social_bp