"""
Routes pour le module Alerts/Archiviste
"""

from flask import Blueprint, jsonify, request, render_template
from Flask.context import AppContext
import logging

logger = logging.getLogger(__name__)

def create_alerts_page_blueprint(ctx: AppContext) -> Blueprint:
    """Page « Alertes » : ouvre MES ALERTES (alertes de compte). L'ancien tableau de bord du moteur géopolitique est retiré."""
    bp = Blueprint('alerts_page', __name__, url_prefix='/alerts')

    @bp.route('/')
    def alerts_dashboard():
        return render_template('alerts_account.html')

    return bp


def create_archiviste_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour l'Archiviste"""
    bp = Blueprint('archiviste', __name__, url_prefix='/archiviste')

    @bp.route('/')
    def archiviste_index():
        """Redirige vers l'Archiviste V4"""
        from flask import redirect
        return redirect('/archiviste-v4/')

    @bp.route('/api/articles')
    def get_articles():
        """Récupère les articles archivés"""
        try:
            # Utiliser le db_manager depuis le contexte
            if not ctx.db_manager:
                return jsonify({'error': 'Database non disponible'}), 500

            # Exemple de requête (à adapter selon la structure réelle)
            articles = []  # ctx.db_manager.get_articles()

            return jsonify({
                'success': True,
                'count': len(articles),
                'articles': articles
            })
        except Exception as e:
            logger.error(f"Erreur récupération articles: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/api/search')
    def search_articles():
        """Recherche dans les articles archivés"""
        query = request.args.get('q', '')

        if not query:
            return jsonify({'error': 'Paramètre q requis'}), 400

        try:
            # Recherche dans la base (à implémenter)
            results = []  # ctx.db_manager.search_articles(query)

            return jsonify({
                'success': True,
                'query': query,
                'count': len(results),
                'results': results
            })
        except Exception as e:
            logger.error(f"Erreur recherche: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp
