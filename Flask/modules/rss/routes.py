"""
Routes RSS supplementaires - Sources et Tests
Migre depuis Flask/routes.py vers Flask/modules/rss/
"""

import logging
from flask import Blueprint, jsonify, request, current_app
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_rss_routes_blueprint(ctx):
    """
    Cree le blueprint pour les routes RSS supplementaires

    Args:
        ctx: AppContext avec db_manager et rss_manager

    Returns:
        Blueprint configure
    """
    bp = Blueprint('rss_routes', __name__, url_prefix='/api')

    db_manager = ctx.db_manager
    rss_manager = getattr(ctx, 'rss_manager', None)

    @bp.route('/sources', methods=['GET'])
    def get_sources():
        """
        Recupere toutes les sources RSS uniques
        GET /api/sources
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT DISTINCT feed_url
                FROM articles
                WHERE feed_url IS NOT NULL
                ORDER BY feed_url
            """)

            sources = [row[0] for row in cursor.fetchall()]
            conn.close()

            return jsonify({'sources': sources})

        except Exception as e:
            logger.error(f"Erreur recuperation sources: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/test-feed', methods=['GET'])
    def test_feed():
        """
        Teste un flux RSS et retourne les informations
        GET /api/test-feed?url=<feed_url>
        """
        try:
            feed_url = request.args.get('url')
            if not feed_url:
                return jsonify({'error': 'URL manquante'}), 400

            if not rss_manager:
                return jsonify({
                    'success': False,
                    'error': 'RSS Manager non disponible'
                }), 500

            articles = rss_manager.parse_feed(feed_url)

            return jsonify({
                'success': True,
                'feed_url': feed_url,
                'articles_found': len(articles),
                'articles': articles[:3]  # Premiers 3 articles pour preview
            })

        except Exception as e:
            url = request.args.get('url', 'URL inconnue')
            logger.error(f"Erreur test flux {url}: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/update-feeds', methods=['POST'])
    @superadmin_required
    def legacy_update_feeds():
        """
        Route legacy pour mise a jour des feeds
        POST /api/update-feeds
        Body optionnel: {"feeds": ["url1", "url2", ...]}
        Si aucun body, charge automatiquement tous les flux actifs depuis la DB.
        """
        try:
            data = request.get_json(silent=True) or {}
            feed_urls = data.get('feeds', [])

            # Auto-charger depuis la DB si aucun flux fourni
            if not feed_urls:
                try:
                    db_feeds = db_manager.get_rss_feeds(enabled_only=True)
                    feed_urls = [f['url'] for f in db_feeds if f.get('url')]
                    logger.info(f"[RSS] Auto-chargement de {len(feed_urls)} flux depuis la DB")
                except Exception as e:
                    logger.warning(f"[RSS] Impossible de charger les flux DB: {e}")

            if not feed_urls:
                return jsonify({'error': 'Aucun flux configuré', 'success': False}), 400

            if not rss_manager:
                return jsonify({
                    'success': False,
                    'error': 'RSS Manager non disponible'
                }), 500

            # Appeler la méthode update_feeds du rss_manager
            results = rss_manager.update_feeds(feed_urls)
            results['success'] = True

            return jsonify(results)

        except Exception as e:
            logger.error(f"Erreur update-feeds: {e}")
            return jsonify({'error': str(e)}), 500

    logger.info("[OK] Blueprint rss_routes cree avec 3 routes")
    return bp
