"""
Routes des pages web pour le module démographique
"""
from flask import Blueprint, render_template, current_app
import logging

logger = logging.getLogger(__name__)

# Blueprint pour les pages web
pages_bp = Blueprint('demographic_pages', __name__)

@pages_bp.route('/')
def demographic_dashboard():
    """Page principale du module démographique"""
    try:
        return render_template('demographic_dashboard.html')
    except Exception as e:
        logger.error(f"Erreur chargement template: {e}")
        return f'''
        <!DOCTYPE html>
        <html>
        <head>
            <title>Module Démographique - GEOPOL</title>
            <style>
                body {{ font-family: Arial, sans-serif; padding: 20px; background: #f5f5f5; }}
                .container {{ max-width: 800px; margin: 50px auto; text-align: center; }}
                .card {{ background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
                h1 {{ color: #3b82f6; }}
                .api-link {{ display: block; margin: 10px 0; padding: 10px; background: #3b82f6; color: white; text-decoration: none; border-radius: 5px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="card">
                    <h1>[DATA] Module Démographique</h1>
                    <p>Tableau de bord des données démographiques et socio-économiques</p>
                    <a href="/demographic/api/data/test" class="api-link">Test API</a>
                    <a href="/demographic/api/data/stats" class="api-link">Statistiques</a>
                    <a href="/demographic/api/data/countries" class="api-link">Pays disponibles</a>
                    <a href="/demographic/api/data/indicators" class="api-link">Indicateurs disponibles</a>
                </div>
            </div>
        </body>
        </html>
        ''', 200

@pages_bp.route('/analysis')
def analysis_dashboard():
    """Page d'analyse démographique"""
    try:
        return render_template('demographic_analysis.html')
    except Exception as e:
        logger.error(f"Erreur chargement template analysis: {e}")
        return '''
        <!DOCTYPE html>
        <html>
        <head>
            <title>Analyse Démographique - GEOPOL</title>
            <style>
                body { font-family: Arial, sans-serif; padding: 20px; }
                .container { max-width: 1000px; margin: 0 auto; }
                h1 { color: #2563eb; }
                .section { background: white; padding: 20px; margin: 20px 0; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Analyse Démographique</h1>
                <div class="section">
                    <h2>Comparaison d'indicateurs</h2>
                    <p>Comparez les indicateurs entre différents pays et périodes.</p>
                    <a href="/demographic/api/analysis/comparison">API de comparaison</a>
                </div>
                <div class="section">
                    <h2>Analyse des tendances</h2>
                    <p>Analysez les tendances démographiques sur plusieurs années.</p>
                    <a href="/demographic/api/analysis/trends">API des tendances</a>
                </div>
            </div>
        </body>
        </html>
        '''

@pages_bp.route('/sources')
def sources_dashboard():
    """Page des sources de données"""
    try:
        return render_template('demographic_sources.html')
    except Exception as e:
        logger.error(f"Erreur chargement template sources: {e}")
        return '''
        <!DOCTYPE html>
        <html>
        <head>
            <title>Sources de Données - GEOPOL</title>
            <style>
                body { font-family: Arial, sans-serif; padding: 20px; }
                .container { max-width: 1000px; margin: 0 auto; }
                h1 { color: #2563eb; }
                .source-card { background: white; padding: 20px; margin: 15px 0; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }
                .source-card h3 { color: #1d4ed8; margin-top: 0; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Sources de Données Démographiques</h1>

                <div class="source-card">
                    <h3>🇪🇺 Eurostat</h3>
                    <p>Données démographiques et économiques européennes</p>
                    <a href="/demographic/api/sources/eurostat">API Eurostat</a>
                </div>

                <div class="source-card">
                    <h3>🌍 Banque Mondiale</h3>
                    <p>Indicateurs mondiaux de développement</p>
                    <a href="/demographic/api/sources/worldbank">API World Bank</a>
                </div>

                <div class="source-card">
                    <h3>🏦 BCE (Banque Centrale Européenne)</h3>
                    <p>Données économiques et financières</p>
                    <a href="/demographic/api/sources/ecb">API BCE</a>
                </div>

                <div class="source-card">
                    <h3>📊 OECD</h3>
                    <p>Indicateurs socio-économiques</p>
                    <a href="/demographic/api/sources/oecd">API OECD</a>
                </div>
            </div>
        </body>
        </html>
        '''
