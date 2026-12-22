"""
Routes thématiques basiques - Module Thematic
Contient le CRUD simple des thèmes (hérité de l'ancienne architecture)
"""

import logging
from flask import Blueprint, jsonify, request

from Flask.utils.access import superadmin_required
from typing import Dict, Any

logger = logging.getLogger(__name__)


def create_thematic_blueprint(ctx):
    """
    Crée le blueprint pour les routes thématiques basiques (CRUD simple)

    Ces routes correspondent à l'ancien Flask/routes.py et utilisent ThemeManager (simple)
    """
    bp = Blueprint('thematic_basic', __name__, url_prefix='/api')

    db_manager = ctx.db_manager
    theme_manager = getattr(ctx, 'theme_manager', None)  # ThemeManager simple
    theme_analyzer = getattr(ctx, 'theme_analyzer', None)

    if theme_manager is None:
        logger.error("[THEMATIC] theme_manager (simple) non initialisé !")

    # ============================================================
    # GET /api/themes - Liste tous les thèmes
    # ============================================================
    @bp.route('/themes', methods=['GET'])
    def get_themes():
        """Recupere tous les themes (liste simple)"""
        try:
            if theme_manager is None:
                return jsonify({'error': 'Service thématique non initialisé'}), 500

            themes = theme_manager.get_all_themes()

            # Fallback: si aucun thème, créer les thèmes par défaut
            if not themes:
                logger.warning("[THEMATIC] Aucun thème trouvé, création des defaults...")
                try:
                    # Importer la fonction depuis le même module
                    from . import _create_default_themes
                    _create_default_themes(db_manager)
                    if theme_analyzer:
                        theme_analyzer.clear_cache()
                    themes = theme_manager.get_all_themes()
                    logger.info(f"[THEMATIC] {len(themes)} thème(s) après création defaults")
                except Exception as e:
                    logger.error(f"[THEMATIC] Échec création defaults: {e}")
                    return jsonify({'error': 'Aucun thème configuré'}), 500

            return jsonify({'themes': themes})
        except Exception as e:
            logger.error(f"Erreur recuperation themes: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # POST /api/themes - Crée un nouveau thème
    # ============================================================
    @bp.route('/themes', methods=['POST'])
    @superadmin_required
    def create_theme():
        """Crée un nouveau thème"""
        try:
            if theme_manager is None:
                return jsonify({'error': 'Service thématique non initialisé'}), 500

            data = request.get_json()
            theme_id = data.get('id')
            name = data.get('name')
            keywords = data.get('keywords', [])
            color = data.get('color', '#6366f1')
            description = data.get('description', '')

            if not theme_id or not name:
                return jsonify({'error': 'ID et nom requis'}), 400

            success = theme_manager.create_theme(theme_id, name, keywords, color, description)

            if success:
                # Invalider le cache du ThemeAnalyzer
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': 'Thème créé avec succès'})
            else:
                return jsonify({'error': 'Erreur création thème (peut-être déjà existant)'}), 500

        except Exception as e:
            logger.error(f"Erreur création thème: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # PUT /api/themes/<theme_id> - Met à jour un thème
    # ============================================================
    @bp.route('/themes/<theme_id>', methods=['PUT'])
    @superadmin_required
    def update_theme(theme_id):
        """Met à jour un thème"""
        try:
            if theme_manager is None:
                return jsonify({'error': 'Service thématique non initialisé'}), 500

            data = request.get_json()
            success = theme_manager.update_theme(
                theme_id,
                name=data.get('name'),
                keywords=data.get('keywords'),
                color=data.get('color'),
                description=data.get('description')
            )

            if success:
                # Invalider le cache
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': 'Thème mis à jour avec succès'})
            else:
                return jsonify({'error': 'Thème non trouvé'}), 404

        except Exception as e:
            logger.error(f"Erreur mise à jour thème: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # DELETE /api/themes/<theme_id> - Supprime un thème
    # ============================================================
    @bp.route('/themes/<theme_id>', methods=['DELETE'])
    @superadmin_required
    def delete_theme(theme_id):
        """Supprime un thème"""
        try:
            if theme_manager is None:
                return jsonify({'error': 'Service thématique non initialisé'}), 500

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # Vérifier si le thème existe
            cursor.execute("SELECT id FROM themes WHERE id = ?", (theme_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'error': 'Thème non trouvé'}), 404

            # Supprimer les analyses liées (cascade)
            cursor.execute("DELETE FROM theme_analyses WHERE theme_id = ?", (theme_id,))
            # Supprimer le thème
            cursor.execute("DELETE FROM themes WHERE id = ?", (theme_id,))
            conn.commit()
            conn.close()

            # Invalider le cache
            if theme_analyzer:
                theme_analyzer.clear_cache()

            return jsonify({'message': 'Thème supprimé avec succès'})

        except Exception as e:
            logger.error(f"Erreur suppression thème: {e}", exc_info=True)
            try:
                conn.close()
            except:
                pass
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/themes/<theme_id>/articles - Articles d'un thème
    # ============================================================
    @bp.route('/themes/<theme_id>/articles', methods=['GET'])
    def get_theme_articles(theme_id):
        """Récupère les articles associés à un thème"""
        try:
            if theme_manager is None:
                return jsonify({'error': 'Service thématique non initialisé'}), 500

            # Vérifier si le thème existe
            theme = theme_manager.get_theme(theme_id)
            if not theme:
                return jsonify({'error': 'Thème non trouvé'}), 404

            # Utiliser ThemeAnalyzer pour récupérer les articles
            if theme_analyzer:
                articles = theme_analyzer.get_articles_by_theme(theme_id, limit=50)
            else:
                # Fallback: requête directe
                conn = db_manager.get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT a.id, a.title, a.content, a.link, a.pub_date,
                           a.sentiment_type, a.sentiment_score, a.detailed_sentiment,
                           a.roberta_score, ta.confidence
                    FROM articles a
                    JOIN theme_analyses ta ON a.id = ta.article_id
                    WHERE ta.theme_id = ? AND ta.confidence >= 0.15
                    ORDER BY a.pub_date DESC
                    LIMIT 50
                """, (theme_id,))
                articles = []
                for row in cursor.fetchall():
                    articles.append({
                        'id': row[0],
                        'title': row[1],
                        'content': row[2],
                        'link': row[3],
                        'pub_date': row[4],
                        'sentiment_type': row[5],
                        'sentiment_score': row[6],
                        'detailed_sentiment': row[7],
                        'roberta_score': row[8],
                        'confidence': row[9]
                    })
                conn.close()

            return jsonify({'articles': articles})
        except Exception as e:
            logger.error(f"Erreur articles thème {theme_id}: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/reanalyze-articles - Réanalyse tous les articles
    # ============================================================
    # Doublon de misc_routes (/api/reanalyze-articles, super-admin) : meme protection,
    # quelle que soit la version enregistree en premier
    @bp.route('/reanalyze-articles', methods=['POST'])
    @superadmin_required
    def reanalyze_articles():
        """Réanalyse tous les articles avec les thèmes actuels"""
        try:
            logger.info("[THEMATIC] Démarrage de la ré-analyse des articles...")
            if theme_analyzer:
                theme_analyzer.reanalyze_all_articles()
            else:
                return jsonify({'error': 'ThemeAnalyzer non disponible'}), 500

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("SELECT COUNT(*) FROM articles")
            total_articles = cursor.fetchone()[0]

            cursor.execute("""
                SELECT COUNT(DISTINCT article_id)
                FROM theme_analyses
                WHERE confidence >= 0.15
            """)
            analyzed_articles = cursor.fetchone()[0]

            cursor.execute("""
                SELECT theme_id, COUNT(DISTINCT article_id) as count
                FROM theme_analyses
                WHERE confidence >= 0.15
                GROUP BY theme_id
            """)

            theme_counts = {row[0]: row[1] for row in cursor.fetchall()}
            conn.close()

            logger.info(f"[THEMATIC] Ré-analyse terminée: {analyzed_articles}/{total_articles} articles")

            return jsonify({
                'success': True,
                'total_articles': total_articles,
                'analyzed_articles': analyzed_articles,
                'theme_counts': theme_counts
            })

        except Exception as e:
            logger.error(f"[ERROR] Ré-analyse échouée: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    logger.info("  ✓ Routes thématiques basiques enregistrées (CRUD)")
    return bp
