"""
Routes Indicators - API statistiques et indicateurs
Migré depuis Flask/routes.py
"""

from flask import Blueprint, jsonify, request
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)

# Seuil de confiance en deçà duquel un article n'est pas rattaché à un thème
THEME_MIN_CONFIDENCE = 0.15


def _iso_day(value):
    """Jour au format 'YYYY-MM-DD'.

    PostgreSQL renvoie des datetime.date, que jsonify sérialise en RFC 822
    ("Fri, 04 Sep 2026 00:00:00 GMT") : le front ne savait pas les relire.
    SQLite renvoie déjà une chaîne.
    """
    if value is None:
        return None
    if hasattr(value, 'isoformat'):
        return value.isoformat()[:10]
    return str(value)[:10]


def _iso_ts(value):
    """Horodatage ISO 8601 (ou None)."""
    if value is None:
        return None
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def _window_bounds(days):
    """(début, borne haute) d'une fenêtre glissante de `days` jours.

    La borne haute exclut les articles datés dans le futur (flux RSS mal
    horodatés) qui créaient un point « fantôme » en fin de courbe.
    """
    now = datetime.now()
    start = (now - timedelta(days=days)).strftime('%Y-%m-%d')
    upper = (now + timedelta(days=1)).strftime('%Y-%m-%d')
    return start, upper


def create_indicators_blueprint(ctx):
    """
    Crée le blueprint pour l'API statistiques

    Args:
        ctx: AppContext avec db_manager

    Returns:
        Blueprint configuré avec les routes statistiques
    """
    bp = Blueprint('indicators', __name__)
    db_manager = ctx.db_manager

    # ========================================================================
    # GET /api/stats - Statistiques globales
    # ========================================================================
    @bp.route('/stats')
    def get_stats():
        """
        Récupère les statistiques globales avec les 4 catégories de sentiment

        Statistiques retournées:
        - Total articles
        - Distribution sentiment (positive, neutral_positive, neutral_negative, negative)
        - Utilisation modèles (RoBERTa vs Traditional)
        - Stats par thème

        Returns:
            200: Statistiques complètes
            500: Erreur serveur avec données fallback
        """
        try:
            # theme_days (optionnel) : restreint les compteurs par thème à une
            # fenêtre glissante (le tableau du dashboard suit la période choisie)
            try:
                theme_days = int(request.args.get('theme_days', 0))
            except (TypeError, ValueError):
                theme_days = 0
            theme_days = max(0, min(theme_days, 365))

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # 1. Compter les articles par catégorie détaillée
            cursor.execute("""
                SELECT
                    COUNT(CASE WHEN detailed_sentiment = 'positive' THEN 1 END) as positive,
                    COUNT(CASE WHEN detailed_sentiment = 'neutral_positive' THEN 1 END) as neutral_positive,
                    COUNT(CASE WHEN detailed_sentiment = 'neutral_negative' THEN 1 END) as neutral_negative,
                    COUNT(CASE WHEN detailed_sentiment = 'negative' THEN 1 END) as negative,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'positive' THEN 1 END) as legacy_positive,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'negative' THEN 1 END) as legacy_negative,
                    COUNT(CASE WHEN detailed_sentiment IS NULL AND sentiment_type = 'neutral' THEN 1 END) as legacy_neutral,
                    COUNT(*) as total
                FROM articles
            """)

            row = cursor.fetchone()

            # 2. Combiner données RoBERTa (nouvelles) et données legacy (anciennes)
            positive_count = (row[0] or 0) + (row[4] or 0)
            neutral_positive_count = (row[1] or 0) + (row[6] or 0) // 2
            neutral_negative_count = (row[2] or 0) + (row[6] or 0) - ((row[6] or 0) // 2)
            negative_count = (row[3] or 0) + (row[5] or 0)

            total_articles = row[7] or 0

            # 3. Distribution des sentiments (4 catégories)
            sentiment_distribution = {
                'positive': positive_count,
                'neutral_positive': neutral_positive_count,
                'neutral_negative': neutral_negative_count,
                'negative': negative_count,
                'positive_percent': round((positive_count / total_articles * 100), 1) if total_articles > 0 else 0,
                'neutral_positive_percent': round((neutral_positive_count / total_articles * 100), 1) if total_articles > 0 else 0,
                'neutral_negative_percent': round((neutral_negative_count / total_articles * 100), 1) if total_articles > 0 else 0,
                'negative_percent': round((negative_count / total_articles * 100), 1) if total_articles > 0 else 0
            }

            # 4. Statistiques RoBERTa vs Traditional
            cursor.execute("""
                SELECT
                    COUNT(CASE WHEN analysis_model = 'roberta_enhanced' THEN 1 END) as roberta_articles,
                    COUNT(CASE WHEN analysis_model = 'traditional_enhanced' THEN 1 END) as traditional_articles,
                    COUNT(CASE WHEN analysis_model IS NULL THEN 1 END) as no_model_articles,
                    AVG(CASE WHEN roberta_score IS NOT NULL THEN roberta_score END) as avg_roberta_score
                FROM articles
            """)

            model_stats_row = cursor.fetchone()

            # 5. Compter les sources RSS actives
            rss_active = 0
            try:
                cursor.execute("SELECT COUNT(*) FROM rss_feeds WHERE enabled")
                rss_row = cursor.fetchone()
                rss_active = rss_row[0] if rss_row else 0
            except Exception as e_rss:
                logger.warning(f"[STATS] Impossible de compter rss_feeds: {e_rss}")

            # 6. Stats des thèmes avec ventilation sentiment
            window_sql = ""
            theme_params = []
            if theme_days:
                start, upper = _window_bounds(theme_days)
                window_sql = " AND a.pub_date >= ? AND a.pub_date < ?"
                theme_params = [start, upper]

            cursor.execute(f"""
                SELECT
                    t.id, t.name, t.color,
                    COUNT(DISTINCT a.id) as article_count,
                    COUNT(CASE WHEN a.detailed_sentiment = 'positive' THEN 1 END) as positive,
                    COUNT(CASE WHEN a.detailed_sentiment = 'neutral_positive' THEN 1 END) as neutral_positive,
                    COUNT(CASE WHEN a.detailed_sentiment = 'neutral_negative' THEN 1 END) as neutral_negative,
                    COUNT(CASE WHEN a.detailed_sentiment = 'negative' THEN 1 END) as negative,
                    AVG(CASE WHEN a.roberta_score IS NOT NULL THEN a.roberta_score END) as avg_score
                FROM themes t
                LEFT JOIN theme_analyses ta ON t.id = ta.theme_id AND ta.confidence >= {THEME_MIN_CONFIDENCE}
                LEFT JOIN articles a ON ta.article_id = a.id{window_sql}
                GROUP BY t.id, t.name, t.color
                ORDER BY article_count DESC
            """, theme_params)

            theme_stats = {}
            for theme_row in cursor.fetchall():
                theme_id, name, color, count, pos, npos, nneg, neg, avg_sc = theme_row
                theme_stats[theme_id] = {
                    'name': name,
                    'color': color,
                    'article_count': count,
                    'sentiment': {
                        'positive': pos or 0,
                        'neutral_positive': npos or 0,
                        'neutral_negative': nneg or 0,
                        'negative': neg or 0
                    },
                    'avg_roberta_score': round(avg_sc, 4) if avg_sc is not None else None
                }

            # 7. Fraîcheur de la classification thématique : permet au front de
            # signaler un étiquetage en panne plutôt que d'afficher des graphes vides
            last_tagged = None
            try:
                cursor.execute(f"""
                    SELECT MAX(a.pub_date)
                    FROM theme_analyses ta
                    JOIN articles a ON a.id = ta.article_id
                    WHERE ta.confidence >= {THEME_MIN_CONFIDENCE}
                """)
                lt_row = cursor.fetchone()
                last_tagged = _iso_ts(lt_row[0]) if lt_row else None
            except Exception as e_lt:
                logger.warning(f"[STATS] Fraîcheur thèmes indisponible: {e_lt}")

            conn.close()

            return jsonify({
                'success': True,
                'total_articles': total_articles,
                'rss_sources_active': rss_active,
                'theme_days': theme_days or None,
                'theme_last_tagged': last_tagged,
                'sentiment_distribution': sentiment_distribution,
                'model_usage': {
                    'roberta': model_stats_row[0] if model_stats_row and model_stats_row[0] is not None else 0,
                    'traditional': model_stats_row[1] if model_stats_row and model_stats_row[1] is not None else 0,
                    'legacy': model_stats_row[2] if model_stats_row and model_stats_row[2] is not None else 0,
                    'avg_roberta_score': round(model_stats_row[3], 4) if model_stats_row and model_stats_row[3] is not None else 0
                },
                'theme_stats': theme_stats,
                'categories_explanation': {
                    'positive': 'Sentiment clairement positif (> 0.3)',
                    'neutral_positive': 'Légèrement positif (0.05 à 0.3)',
                    'neutral_negative': 'Légèrement négatif (-0.3 à -0.05)',
                    'negative': 'Sentiment clairement négatif (< -0.3)'
                }
            })

        except Exception as e:
            logger.error(f"Erreur récupération stats: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e),
                'fallback_data': {
                    'total_articles': 0,
                    'sentiment_distribution': {
                        'positive': 0,
                        'neutral_positive': 0,
                        'neutral_negative': 0,
                        'negative': 0
                    }
                }
            }), 500

    # ========================================================================
    # Helpers timeline (global + par thème partagent le même format)
    # ========================================================================
    def _parse_days(default=30):
        """Fenêtre en jours demandée par le client, bornée à 1..365."""
        try:
            days = int(request.args.get('days', default))
        except (TypeError, ValueError):
            days = default
        return max(1, min(days, 365))

    def _timeline_row(row):
        """Ligne SQL (date, pos, neg, neu+, neu-, leg_pos, leg_neg, leg_neu, total) → dict."""
        date, positive, negative, neutral_positive, neutral_negative, \
            legacy_positive, legacy_negative, legacy_neutral, total = row
        return {
            'date': _iso_day(date),
            'positive': (positive or 0) + (legacy_positive or 0),
            'negative': (negative or 0) + (legacy_negative or 0),
            'neutral': (neutral_positive or 0) + (neutral_negative or 0) + (legacy_neutral or 0),
            'neutral_positive': neutral_positive or 0,
            'neutral_negative': neutral_negative or 0,
            'total': total or 0
        }

    def _sentiment_columns(distinct):
        """Colonnes d'agrégation sentiment, communes aux deux requêtes timeline.

        distinct=True (requête avec jointure thèmes) : un article rattaché à
        plusieurs thèmes sélectionnés n'est compté qu'une fois. Sans jointure le
        DISTINCT est inutile et coûteux sur ~300 000 lignes.
        """
        d = 'DISTINCT ' if distinct else ''
        def col(cond, alias):
            return f"COUNT({d}CASE WHEN {cond} THEN a.id END) as {alias}"
        return ",\n        ".join([
            col("a.detailed_sentiment = 'positive'", 'positive'),
            col("a.detailed_sentiment = 'negative'", 'negative'),
            col("a.detailed_sentiment = 'neutral_positive'", 'neutral_positive'),
            col("a.detailed_sentiment = 'neutral_negative'", 'neutral_negative'),
            col("a.detailed_sentiment IS NULL AND a.sentiment_type = 'positive'", 'legacy_positive'),
            col("a.detailed_sentiment IS NULL AND a.sentiment_type = 'negative'", 'legacy_negative'),
            col("a.detailed_sentiment IS NULL AND a.sentiment_type = 'neutral'", 'legacy_neutral'),
            f"COUNT({d}a.id) as total",
        ])

    # ========================================================================
    # GET /api/stats/timeline - Évolution temporelle
    # ========================================================================
    @bp.route('/stats/timeline')
    def get_timeline_stats():
        """
        Récupère les données d'évolution temporelle.
        Accepte ?days=N (défaut 30, max 365) pour adapter la fenêtre.

        Returns:
            200: { "timeline": [...] } avec évolution sentiment par jour
                 (liste vide si aucun article : aucune donnée n'est inventée)
            500: Erreur serveur avec timeline vide
        """
        try:
            days = _parse_days()
            start, upper = _window_bounds(days)

            conn = db_manager.get_connection()
            cursor = conn.cursor()
            # Pas de LIMIT : la fenêtre couvre days+1 jours calendaires (jour de
            # départ partiel + aujourd'hui), un « LIMIT days » en ordre croissant
            # supprimait systématiquement le jour courant.
            cursor.execute(f"""
                SELECT DATE(a.pub_date) as date, {_sentiment_columns(False)}
                FROM articles a
                WHERE a.pub_date >= ? AND a.pub_date < ?
                GROUP BY DATE(a.pub_date)
                ORDER BY date ASC
            """, (start, upper))

            timeline_data = [_timeline_row(row) for row in cursor.fetchall()]
            conn.close()

            return jsonify({
                'success': True,
                'timeline': timeline_data,
                'period': f'{len(timeline_data)} derniers jours',
                'total_points': len(timeline_data)
            })

        except Exception as e:
            logger.error(f"Erreur récupération timeline: {e}")
            return jsonify({
                'success': False,
                'error': str(e),
                'timeline': []
            }), 500

    # ========================================================================
    # GET /api/stats/timeline/themes - Timeline filtrée par thèmes
    # ========================================================================
    @bp.route('/stats/timeline/themes')
    def get_timeline_by_themes():
        """
        Récupère les données d'évolution temporelle filtrées par thèmes sélectionnés.

        Query params:
            themes: liste d'IDs séparés par virgules (absent → timeline globale)
            days:   fenêtre en jours (défaut 30, max 365)

        La réponse porte `last_tagged` (date du dernier article classé dans ces
        thèmes) : si elle est ancienne, la classification thématique est en
        retard et le front peut l'indiquer au lieu d'afficher un graphe muet.
        """
        themes_param = request.args.get('themes', '').strip()
        theme_ids = [t.strip() for t in themes_param.split(',') if t.strip()]
        if not theme_ids:
            return get_timeline_stats()

        try:
            days = _parse_days()
            start, upper = _window_bounds(days)

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            placeholders = ','.join(['?' for _ in theme_ids])
            cursor.execute(f"""
                SELECT DATE(a.pub_date) as date, {_sentiment_columns(True)}
                FROM articles a
                JOIN theme_analyses ta ON a.id = ta.article_id AND ta.confidence >= {THEME_MIN_CONFIDENCE}
                WHERE ta.theme_id IN ({placeholders})
                AND a.pub_date >= ? AND a.pub_date < ?
                GROUP BY DATE(a.pub_date)
                ORDER BY date ASC
            """, theme_ids + [start, upper])

            timeline_data = [_timeline_row(row) for row in cursor.fetchall()]

            cursor.execute(f"""
                SELECT MAX(a.pub_date)
                FROM theme_analyses ta
                JOIN articles a ON a.id = ta.article_id
                WHERE ta.theme_id IN ({placeholders}) AND ta.confidence >= {THEME_MIN_CONFIDENCE}
            """, theme_ids)
            lt_row = cursor.fetchone()
            last_tagged = _iso_ts(lt_row[0]) if lt_row else None

            conn.close()

            return jsonify({
                'success': True,
                'timeline': timeline_data,
                'filtered_themes': theme_ids,
                'last_tagged': last_tagged,
                'period': f'{len(timeline_data)} derniers jours',
                'total_points': len(timeline_data)
            })

        except Exception as e:
            logger.error(f"Erreur récupération timeline par thèmes: {e}")
            return jsonify({
                'success': False,
                'error': str(e),
                'timeline': []
            }), 500

    logger.info("[OK] Blueprint indicators créé avec 3 routes API")
    return bp
