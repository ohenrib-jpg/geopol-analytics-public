# Flask/archiviste_v4/routes/frontend_routes.py
"""
Routes frontend pour Archiviste v4 - Correction des problèmes de routage
"""

from flask import Blueprint, render_template, jsonify, redirect, url_for
import logging

logger = logging.getLogger(__name__)

def create_frontend_routes(service):
    """
    Crée les routes frontend pour Archiviste v4
    """
    bp = Blueprint('archiviste_v4_frontend', __name__)

    # Route de comparaison avancée
    @bp.route('/compare')
    def compare():
        """Interface de comparaison avancée"""
        try:
            return render_template('archiviste_compare.html')
        except Exception as e:
            logger.error(f"Template archiviste_compare.html non trouvé: {e}")
            return jsonify({
                'status': 'Interface de comparaison en développement',
                'message': 'Utilisez les API endpoints directement',
                'endpoints': {
                    'compare': '/archiviste-v4/api/compare',
                    'analysis': '/archiviste-v4/api/resilient-analysis'
                }
            })

    # Route racine - redirection vers l'interface
    @bp.route('/')
    def index():
        """Page d'accueil principale"""
        try:
            return render_template('archiviste_v4.html')
        except Exception as e:
            logger.error(f"Template archiviste_v4.html non trouvé: {e}")
            return jsonify({
                'status': 'Interface en développement',
                'message': 'Utilisez les API endpoints directement',
                'endpoints': {
                    'documentation': '/archiviste-v4/api/docs',
                    'analyse': '/archiviste-v4/api/resilient-analysis',
                    'périodes': '/archiviste-v4/api/periods',
                    'thèmes': '/archiviste-v4/api/themes',
                    'compare': '/archiviste-v4/compare'
                }
            })

    # Route alternative sans slash (pour éviter 404)
    @bp.route('', methods=['GET'])
    def index_no_slash():
        """Redirection vers la route avec slash"""
        return redirect(url_for('archiviste_v4_frontend.index'))

    # Route de santé frontend
    @bp.route('/health')
    def frontend_health():
        """Health check pour le frontend"""
        return jsonify({
            'status': 'ok',
            'service': 'archiviste_v4_frontend',
            'routes': {
                'index': '/archiviste-v4/',
                'api_docs': '/archiviste-v4/api/docs',
                'health': '/archiviste-v4/health'
            }
        })

    logger.info("[OK] Routes frontend Archiviste v4 créées")
    return bp
