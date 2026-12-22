"""
Routes Articles - API de gestion des articles
Migré depuis Flask/routes.py
"""

from flask import Blueprint, jsonify, request, Response
from datetime import datetime, timedelta
from io import StringIO
import csv
import logging
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_articles_blueprint(ctx):
    """
    Crée le blueprint pour l'API articles

    Args:
        ctx: AppContext avec db_manager

    Returns:
        Blueprint configuré avec les routes articles
    """
    bp = Blueprint('articles', __name__)
    db_manager = ctx.db_manager

    # ========================================================================
    # GET /api/articles - Récupérer articles avec filtres
    # ========================================================================
    @bp.route('/articles')
    def get_articles():
        """
        Récupère les articles avec filtres optionnels

        Query Parameters:
            - theme: ID du thème (optionnel)
            - sentiment: Type de sentiment (optionnel)
            - limit: Nombre max d'articles (défaut: 50)
            - offset: Offset pagination (défaut: 0)

        Returns:
            200: Liste des articles avec métadonnées
            500: Erreur serveur
        """
        try:
            theme = request.args.get('theme')
            sentiment = request.args.get('sentiment')
            limit = int(request.args.get('limit', 50))
            offset = int(request.args.get('offset', 0))

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            query = """
                SELECT a.id, a.title, a.content, a.link, a.pub_date,
                       a.sentiment_type, a.sentiment_score, a.feed_url,
                       a.detailed_sentiment, a.roberta_score
                FROM articles a
            """
            params = []

            if theme:
                query += """
                    JOIN theme_analyses ta ON a.id = ta.article_id
                    JOIN themes t ON ta.theme_id = t.id
                    WHERE t.id = ? AND ta.confidence >= 0.15
                """
                params.append(theme)
            else:
                query += " WHERE 1=1"

            # Écarte les articles datés dans le futur (flux mal horodatés) : triés par date
            # décroissante, ils occupaient la première place des « derniers articles »
            query += " AND a.pub_date <= ?"
            params.append((datetime.now() + timedelta(hours=6)).strftime('%Y-%m-%d %H:%M:%S'))

            if sentiment and sentiment != 'all':
                if sentiment in ['positive', 'negative', 'neutral_positive', 'neutral_negative']:
                    query += " AND a.detailed_sentiment = ?"
                else:
                    query += " AND a.sentiment_type = ?"
                params.append(sentiment)

            query += " ORDER BY a.pub_date DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(query, params)
            articles = []

            for row in cursor.fetchall():
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2][:200] + '...' if row[2] and len(row[2]) > 200 else row[2],
                    'link': row[3],
                    'pub_date': row[4],
                    'sentiment': row[5],
                    'sentiment_score': row[6],
                    'feed_url': row[7],
                    'detailed_sentiment': row[8],
                    'roberta_score': row[9]
                })

            conn.close()
            return jsonify({'articles': articles})

        except Exception as e:
            logger.error(f"Erreur récupération articles: {e}")
            return jsonify({'error': str(e)}), 500

    # ========================================================================
    # GET /api/articles/filter - Filtrer articles multicritères
    # ========================================================================
    @bp.route('/articles/filter')
    def filter_articles():
        """
        Filtre les articles selon plusieurs critères

        Query Parameters:
            - theme: ID thème (optionnel)
            - sentiment: Type sentiment (optionnel)
            - source: URL source RSS (optionnel)
            - date_from: Date début (YYYY-MM-DD, optionnel)
            - date_to: Date fin (YYYY-MM-DD, optionnel)
            - search: Recherche texte (optionnel)
            - limit: Nombre max résultats (défaut: 100)

        Returns:
            200: Liste des articles filtrés
            500: Erreur serveur
        """
        try:
            theme = request.args.get('theme')
            sentiment = request.args.get('sentiment')
            source = request.args.get('source')
            date_from = request.args.get('date_from')
            date_to = request.args.get('date_to')
            search = request.args.get('search', '')
            limit = int(request.args.get('limit', 100))

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            query = """
                SELECT DISTINCT a.id, a.title, a.content, a.link, a.pub_date,
                       a.sentiment_type, a.sentiment_score, a.feed_url,
                       a.detailed_sentiment, a.roberta_score
                FROM articles a
            """

            joins = []
            conditions = []
            params = []

            if theme and theme != 'all':
                joins.append("""
                    LEFT JOIN theme_analyses ta ON a.id = ta.article_id
                """)
                conditions.append("ta.theme_id = ? AND ta.confidence >= 0.15")
                params.append(theme)

            if sentiment and sentiment != 'all':
                if sentiment in ['positive', 'negative', 'neutral_positive', 'neutral_negative']:
                    conditions.append("a.detailed_sentiment = ?")
                else:
                    conditions.append("a.sentiment_type = ?")
                params.append(sentiment)

            if source and source != 'all':
                conditions.append("a.feed_url = ?")
                params.append(source)

            if date_from:
                conditions.append("DATE(a.pub_date) >= ?")
                params.append(date_from)

            if date_to:
                conditions.append("DATE(a.pub_date) <= ?")
                params.append(date_to)

            if search:
                # Tokeniser en mots pour une recherche flexible : AND des tokens,
                # insensible à la casse (LOWER). Corrige la recherche "phrase
                # exacte" qui échouait pour les noms d'entreprises multi-mots
                # (ex: "China Northern Rare Earth" vs "Northern Rare Earth").
                tokens = [w.strip('.,;:()[]"\'') for w in search.split()]
                tokens = [w for w in tokens if len(w) >= 2]
                if not tokens:
                    tokens = [search.strip()]
                for token in tokens:
                    conditions.append(
                        "(LOWER(a.title) LIKE LOWER(?) OR LOWER(a.content) LIKE LOWER(?))"
                    )
                    pattern = f"%{token}%"
                    params.extend([pattern, pattern])

            query += " ".join(joins)

            if conditions:
                query += " WHERE " + " AND ".join(conditions)

            query += " ORDER BY a.pub_date DESC LIMIT ?"
            params.append(limit)

            cursor.execute(query, params)

            articles = []
            for row in cursor.fetchall():
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'link': row[3],
                    'pub_date': row[4],
                    'sentiment': row[5],
                    'sentiment_score': row[6],
                    'feed_url': row[7],
                    'detailed_sentiment': row[8],
                    'roberta_score': row[9]
                })

            conn.close()
            return jsonify({'articles': articles})

        except Exception as e:
            logger.error(f"Erreur filtrage articles: {e}")
            return jsonify({'error': str(e)}), 500

    # ========================================================================
    # GET /api/articles/export - Exporter articles en CSV
    # ========================================================================
    @bp.route('/articles/export')
    def export_articles():
        """
        Exporte les articles filtrés en format CSV

        Query Parameters: (mêmes que /filter)
            - theme, sentiment, source, date_from, date_to, search

        Returns:
            200: Fichier CSV
            500: Erreur serveur
        """
        try:
            theme = request.args.get('theme')
            sentiment = request.args.get('sentiment')
            source = request.args.get('source')
            date_from = request.args.get('date_from')
            date_to = request.args.get('date_to')
            search = request.args.get('search', '')

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            query = """
                SELECT DISTINCT a.id, a.title, a.content, a.link, a.pub_date,
                       a.sentiment_type, a.sentiment_score, a.feed_url,
                       a.detailed_sentiment, a.roberta_score
                FROM articles a
            """

            joins = []
            conditions = []
            params = []

            if theme and theme != 'all':
                joins.append("LEFT JOIN theme_analyses ta ON a.id = ta.article_id")
                conditions.append("ta.theme_id = ? AND ta.confidence >= 0.15")
                params.append(theme)

            if sentiment and sentiment != 'all':
                if sentiment in ['positive', 'negative', 'neutral_positive', 'neutral_negative']:
                    conditions.append("a.detailed_sentiment = ?")
                else:
                    conditions.append("a.sentiment_type = ?")
                params.append(sentiment)

            if source and source != 'all':
                conditions.append("a.feed_url = ?")
                params.append(source)

            if date_from:
                conditions.append("DATE(a.pub_date) >= ?")
                params.append(date_from)

            if date_to:
                conditions.append("DATE(a.pub_date) <= ?")
                params.append(date_to)

            if search:
                # Tokeniser en mots pour une recherche flexible : AND des tokens,
                # insensible à la casse (LOWER). Corrige la recherche "phrase
                # exacte" qui échouait pour les noms d'entreprises multi-mots
                # (ex: "China Northern Rare Earth" vs "Northern Rare Earth").
                tokens = [w.strip('.,;:()[]"\'') for w in search.split()]
                tokens = [w for w in tokens if len(w) >= 2]
                if not tokens:
                    tokens = [search.strip()]
                for token in tokens:
                    conditions.append(
                        "(LOWER(a.title) LIKE LOWER(?) OR LOWER(a.content) LIKE LOWER(?))"
                    )
                    pattern = f"%{token}%"
                    params.extend([pattern, pattern])

            query += " ".join(joins)

            if conditions:
                query += " WHERE " + " AND ".join(conditions)

            query += " ORDER BY a.pub_date DESC LIMIT 1000"

            cursor.execute(query, params)

            output = StringIO()
            writer = csv.writer(output)

            writer.writerow(['ID', 'Titre', 'Contenu', 'Lien', 'Date', 'Sentiment', 'Score', 'Source', 'Sentiment Détaillé', 'Score RoBERTa'])

            for row in cursor.fetchall():
                writer.writerow(row)

            conn.close()

            output.seek(0)
            return Response(
                output.getvalue(),
                mimetype='text/csv',
                headers={
                    'Content-Disposition': 'attachment; filename=articles_export.csv'
                }
            )

        except Exception as e:
            logger.error(f"Erreur export articles: {e}")
            return jsonify({'error': str(e)}), 500

    # ========================================================================
    # POST /api/articles/cache/clear — Vider le cache articles
    # ========================================================================
    @bp.route('/articles/cache/clear', methods=['POST'])
    @superadmin_required
    def clear_articles_cache():
        """Vide le cache des articles (web_cache + mémoire)"""
        try:
            cleared = 0
            cache_manager = getattr(ctx, 'cache_manager', None)
            if cache_manager and hasattr(cache_manager, 'clear'):
                cache_manager.clear()
                cleared += 1
            # Supprimer les entrées web_cache liées aux articles
            try:
                conn = db_manager.get_connection()
                cursor = conn.cursor()
                cursor.execute("DELETE FROM web_cache WHERE url LIKE '%/api/articles%'")
                cleared += cursor.rowcount
                conn.commit()
                conn.close()
            except Exception:
                pass
            return jsonify({'success': True, 'message': f'Cache articles vidé ({cleared} entrées)'}), 200
        except Exception as e:
            logger.error(f"Erreur clear_articles_cache: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    logger.info("[OK] Blueprint articles créé avec 4 routes API")
    return bp
