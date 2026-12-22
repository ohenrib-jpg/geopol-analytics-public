"""
Routes Batch - Analyse par lots des articles
Migre depuis Flask/routes.py vers Flask/modules/articles/
"""

import json
import logging
from flask import Blueprint, jsonify, request
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)


def create_batch_blueprint(ctx):
    """
    Cree le blueprint pour les routes d'analyse batch

    Args:
        ctx: AppContext avec db_manager, batch_analyzer, corroboration_engine, bayesian_analyzer

    Returns:
        Blueprint configure
    """
    bp = Blueprint('batch_routes', __name__, url_prefix='/api')

    db_manager = ctx.db_manager
    batch_analyzer = getattr(ctx, 'batch_sentiment_analyzer', None)
    corroboration_engine = getattr(ctx, 'corroboration_engine', None)
    bayesian_analyzer = getattr(ctx, 'bayesian_analyzer', None)

    # =========================================================================
    # ROUTES BATCH - Analyse par lots
    # =========================================================================

    @bp.route('/batch/analyze-coherent', methods=['POST'])
    @login_quota('job')
    def batch_analyze_coherent():
        """
        Analyse batch avec garantie de coherence
        POST /api/batch/analyze-coherent
        Body: {"days": 7, "force_reanalysis": false}
        """
        try:
            if not batch_analyzer:
                return jsonify({
                    'success': False,
                    'error': 'Batch analyzer non disponible'
                }), 500

            data = request.get_json() or {}
            days = data.get('days', 7)
            force_reanalysis = data.get('force_reanalysis', False)

            logger.info(f"[LAUNCH] Demarrage analyse batch coherente ({days} jours)")

            results = batch_analyzer.analyze_recent_articles(
                db_manager,
                days=days
            )

            return jsonify({
                'success': True,
                'results': results,
                'message': f'Analyse terminee : {results.get("analyzed", 0)} articles traites'
            })

        except Exception as e:
            logger.error(f"Erreur analyse batch: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/batch/cluster-report', methods=['GET'])
    def get_cluster_report():
        """
        Recupere un rapport sur les clusters detectes
        GET /api/batch/cluster-report
        """
        try:
            if not batch_analyzer:
                return jsonify({
                    'success': False,
                    'error': 'Batch analyzer non disponible'
                }), 500

            report = batch_analyzer.get_cluster_report(db_manager)

            return jsonify({
                'success': True,
                'report': report
            })

        except Exception as e:
            logger.error(f"Erreur generation rapport: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/batch/analyze-specific', methods=['POST'])
    @login_quota('job')
    def batch_analyze_specific_articles():
        """
        Analyse un lot specifique d'articles
        POST /api/batch/analyze-specific
        Body: {"article_ids": [1, 2, 3, 4, 5]}
        """
        try:
            if not batch_analyzer:
                return jsonify({
                    'success': False,
                    'error': 'Batch analyzer non disponible'
                }), 500

            data = request.get_json()
            article_ids = data.get('article_ids', [])

            if not article_ids:
                return jsonify({
                    'success': False,
                    'error': 'Liste article_ids requise'
                }), 400

            # Recuperer les articles
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            placeholders = ','.join('?' * len(article_ids))
            cursor.execute(f"""
                SELECT id, title, content, pub_date, feed_url,
                       sentiment_score, sentiment_type, detailed_sentiment, roberta_score
                FROM articles
                WHERE id IN ({placeholders})
            """, article_ids)

            articles = []
            for row in cursor.fetchall():
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'pub_date': row[3],
                    'feed_url': row[4],
                    'sentiment_score': row[5],
                    'sentiment_type': row[6],
                    'detailed_sentiment': row[7],
                    'roberta_score': row[8]
                })

            conn.close()

            if not articles:
                return jsonify({
                    'success': False,
                    'error': 'Aucun article trouve'
                }), 404

            # Analyser
            results = batch_analyzer.analyze_batch_with_coherence(
                articles,
                db_manager
            )

            return jsonify({
                'success': True,
                'results': results,
                'articles_analyzed': len(articles)
            })

        except Exception as e:
            logger.error(f"Erreur analyse specifique: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/batch/compare-before-after/<int:article_id>', methods=['GET'])
    def compare_sentiment_changes(article_id):
        """
        Compare le sentiment avant/apres harmonisation
        GET /api/batch/compare-before-after/<article_id>
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT sentiment_score, sentiment_type, detailed_sentiment,
                       harmonized, cluster_size, analysis_metadata,
                       bayesian_confidence, roberta_score
                FROM articles
                WHERE id = ?
            """, (article_id,))

            row = cursor.fetchone()
            conn.close()

            if not row:
                return jsonify({
                    'success': False,
                    'error': 'Article non trouve'
                }), 404

            metadata = {}
            if row[5]:
                try:
                    metadata = json.loads(row[5])
                except:
                    metadata = {}

            return jsonify({
                'success': True,
                'article_id': article_id,
                'current': {
                    'score': row[0],
                    'type': row[1],
                    'detailed_sentiment': row[2],
                    'harmonized': bool(row[3]),
                    'cluster_size': row[4],
                    'bayesian_confidence': row[6],
                    'roberta_score': row[7]
                },
                'original': {
                    'score': metadata.get('initial_score'),
                    'deviation_reduced': metadata.get('deviation_reduced', 0),
                    'model': metadata.get('model', 'unknown')
                },
                'metadata': metadata
            })

        except Exception as e:
            logger.error(f"Erreur comparaison: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/batch/statistics', methods=['GET'])
    def get_batch_statistics():
        """
        Statistiques globales sur l'analyse batch
        GET /api/batch/statistics
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # Total d'articles analyses
            cursor.execute("SELECT COUNT(*) FROM articles")
            total_articles = cursor.fetchone()[0]

            # Articles harmonises
            cursor.execute("SELECT COUNT(*) FROM articles WHERE harmonized = 1")
            harmonized = cursor.fetchone()[0]

            # Distribution des sentiments (4 categories)
            cursor.execute("""
                SELECT
                    COUNT(CASE WHEN detailed_sentiment = 'positive' THEN 1 END) as positive,
                    COUNT(CASE WHEN detailed_sentiment = 'neutral_positive' THEN 1 END) as neutral_positive,
                    COUNT(CASE WHEN detailed_sentiment = 'neutral_negative' THEN 1 END) as neutral_negative,
                    COUNT(CASE WHEN detailed_sentiment = 'negative' THEN 1 END) as negative,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'positive' THEN 1 END) as legacy_positive,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'negative' THEN 1 END) as legacy_negative,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'neutral' THEN 1 END) as legacy_neutral
                FROM articles
            """)

            row = cursor.fetchone()
            sentiment_distribution = {
                'positive': (row[0] or 0) + (row[4] or 0),
                'neutral_positive': (row[1] or 0) + ((row[6] or 0) // 2),
                'neutral_negative': (row[2] or 0) + ((row[6] or 0) - ((row[6] or 0) // 2)),
                'negative': (row[3] or 0) + (row[5] or 0)
            }

            # Confiance moyenne
            cursor.execute("""
                SELECT AVG(bayesian_confidence)
                FROM articles
                WHERE bayesian_confidence IS NOT NULL
            """)
            avg_confidence = cursor.fetchone()[0] or 0

            # Articles par taille de cluster
            cursor.execute("""
                SELECT
                    SUM(CASE WHEN cluster_size = 1 THEN 1 ELSE 0 END) as isolated,
                    SUM(CASE WHEN cluster_size BETWEEN 2 AND 5 THEN 1 ELSE 0 END) as small_clusters,
                    SUM(CASE WHEN cluster_size > 5 THEN 1 ELSE 0 END) as large_clusters
                FROM articles
            """)
            cluster_row = cursor.fetchone()

            conn.close()

            return jsonify({
                'success': True,
                'total_articles': total_articles,
                'harmonized': harmonized,
                'harmonization_rate': round(harmonized / total_articles * 100, 1) if total_articles > 0 else 0,
                'sentiment_distribution': sentiment_distribution,
                'average_confidence': round(avg_confidence, 3),
                'cluster_stats': {
                    'isolated': cluster_row[0] or 0,
                    'small_clusters': cluster_row[1] or 0,
                    'large_clusters': cluster_row[2] or 0
                }
            })

        except Exception as e:
            logger.error(f"Erreur stats batch: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # =========================================================================
    # ROUTES CORROBORATION
    # =========================================================================

    @bp.route('/corroboration/batch-process', methods=['POST'])
    @login_quota('job')
    def batch_process_corroboration():
        """
        Traite la corroboration par lots
        POST /api/corroboration/batch-process
        Body: {"days": 7}
        """
        try:
            if not corroboration_engine:
                return jsonify({
                    'success': False,
                    'error': 'Corroboration engine non disponible'
                }), 500

            data = request.get_json() or {}
            days = data.get('days', 7)

            logger.info(f"[SEARCH] Demarrage traitement corroboration ({days} jours)")

            # Recuperer les articles recents
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, title, content, pub_date, feed_url,
                       sentiment_type, sentiment_score, detailed_sentiment
                FROM articles
                WHERE pub_date >= datetime('now', '-' || ? || ' days')
                ORDER BY pub_date DESC
            """, (days,))

            articles = []
            for row in cursor.fetchall():
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'pub_date': row[3],
                    'feed_url': row[4],
                    'sentiment_type': row[5],
                    'sentiment_score': row[6],
                    'detailed_sentiment': row[7]
                })

            conn.close()

            if not articles:
                return jsonify({
                    'success': True,
                    'stats': {
                        'processed': 0,
                        'corroborations_found': 0,
                        'errors': 0
                    },
                    'message': 'Aucun article a traiter'
                })

            # Traitement batch
            stats = corroboration_engine.batch_process_articles(
                articles,
                articles,
                db_manager
            )

            logger.info(f"[OK] Corroboration terminee : {stats['processed']} articles")

            return jsonify({
                'success': True,
                'stats': stats
            })

        except Exception as e:
            logger.error(f"Erreur corroboration batch: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/corroboration/stats/<int:article_id>', methods=['GET'])
    def get_corroboration_stats(article_id):
        """
        Recupere les statistiques de corroboration d'un article
        GET /api/corroboration/stats/<article_id>
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # Nombre de corroborations
            cursor.execute("""
                SELECT COUNT(*), AVG(similarity_score)
                FROM article_corroborations
                WHERE article_id = ?
            """, (article_id,))

            row = cursor.fetchone()
            corroboration_count = row[0] or 0
            avg_similarity = row[1] or 0

            # Articles similaires
            cursor.execute("""
                SELECT ac.similar_article_id, ac.similarity_score,
                       a.title, a.sentiment_type, a.pub_date
                FROM article_corroborations ac
                JOIN articles a ON ac.similar_article_id = a.id
                WHERE ac.article_id = ?
                ORDER BY ac.similarity_score DESC
                LIMIT 10
            """, (article_id,))

            similar_articles = []
            for row in cursor.fetchall():
                similar_articles.append({
                    'id': row[0],
                    'similarity': row[1],
                    'title': row[2],
                    'sentiment': row[3],
                    'pub_date': row[4]
                })

            conn.close()

            return jsonify({
                'success': True,
                'corroboration_count': corroboration_count,
                'average_similarity': round(avg_similarity, 3),
                'similar_articles': similar_articles
            })

        except Exception as e:
            logger.error(f"Erreur stats corroboration: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # =========================================================================
    # ROUTES BAYESIENNES
    # =========================================================================

    @bp.route('/bayesian/batch-analyze', methods=['POST'])
    @login_quota('job')
    def batch_analyze_bayesian():
        """
        Analyse bayesienne par lots
        POST /api/bayesian/batch-analyze
        Body: {"days": 7}
        """
        try:
            if not bayesian_analyzer:
                return jsonify({
                    'success': False,
                    'error': 'Bayesian analyzer non disponible'
                }), 500

            data = request.get_json() or {}
            days = data.get('days', 7)

            logger.info(f"[BAYESIAN] Demarrage analyse bayesienne ({days} jours)")

            # Recuperer les articles recents
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, title, content, pub_date, sentiment_type,
                       sentiment_score, detailed_sentiment, roberta_score
                FROM articles
                WHERE pub_date >= datetime('now', '-' || ? || ' days')
                ORDER BY pub_date DESC
            """, (days,))

            articles = []
            for row in cursor.fetchall():
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'pub_date': row[3],
                    'sentiment_type': row[4],
                    'sentiment_score': row[5],
                    'detailed_sentiment': row[6],
                    'roberta_score': row[7]
                })

            conn.close()

            if not articles:
                return jsonify({
                    'success': True,
                    'results': {
                        'analyzed': 0,
                        'updated': 0,
                        'errors': []
                    },
                    'message': 'Aucun article a analyser'
                })

            # Traitement bayesien
            results = bayesian_analyzer.batch_analyze_articles(
                articles,
                db_manager
            )

            logger.info(f"[OK] Analyse bayesienne terminee : {results['analyzed']} articles")

            return jsonify({
                'success': True,
                'results': results
            })

        except Exception as e:
            logger.error(f"Erreur analyse bayesienne: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/advanced/full-analysis/<int:article_id>', methods=['POST'])
    @login_quota('query')
    def full_analysis_single_article(article_id):
        """
        Analyse complete d'un article (corroboration + bayesien)
        POST /api/advanced/full-analysis/<article_id>
        """
        try:
            logger.info(f"[ANALYSIS] Analyse complete article {article_id}")

            # Recuperer l'article
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, title, content, pub_date, feed_url,
                       sentiment_type, sentiment_score, detailed_sentiment
                FROM articles
                WHERE id = ?
            """, (article_id,))

            row = cursor.fetchone()
            if not row:
                conn.close()
                return jsonify({
                    'success': False,
                    'error': 'Article non trouve'
                }), 404

            article = {
                'id': row[0],
                'title': row[1],
                'content': row[2],
                'pub_date': row[3],
                'feed_url': row[4],
                'sentiment_type': row[5],
                'sentiment_score': row[6],
                'detailed_sentiment': row[7]
            }

            # Recuperer les articles recents pour la corroboration
            cursor.execute("""
                SELECT id, title, content, pub_date, feed_url,
                       sentiment_type, sentiment_score
                FROM articles
                WHERE pub_date >= datetime('now', '-7 days')
                AND id != ?
                ORDER BY pub_date DESC
                LIMIT 200
            """, (article_id,))

            candidates = []
            for row in cursor.fetchall():
                candidates.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'pub_date': row[3],
                    'feed_url': row[4],
                    'sentiment_type': row[5],
                    'sentiment_score': row[6]
                })

            conn.close()

            results = {
                'article_id': article_id,
                'title': article['title'],
                'corroboration': None,
                'bayesian': None
            }

            # Corroboration
            if corroboration_engine and candidates:
                try:
                    corr_result = corroboration_engine.find_corroborating_articles(
                        article,
                        candidates
                    )
                    results['corroboration'] = {
                        'found': len(corr_result.get('similar_articles', [])),
                        'articles': corr_result.get('similar_articles', [])[:5]
                    }
                except Exception as e:
                    results['corroboration'] = {'error': str(e)}

            # Analyse bayesienne
            if bayesian_analyzer:
                try:
                    bayes_result = bayesian_analyzer.analyze_article(article)
                    results['bayesian'] = bayes_result
                except Exception as e:
                    results['bayesian'] = {'error': str(e)}

            return jsonify({
                'success': True,
                'results': results
            })

        except Exception as e:
            logger.error(f"Erreur analyse complete: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    logger.info("[OK] Blueprint batch_routes cree avec 9 routes")
    return bp
