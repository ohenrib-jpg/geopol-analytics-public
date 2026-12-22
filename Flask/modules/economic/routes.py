"""
Routes principales du module Économique.
"""
from flask import Blueprint, render_template
from Flask.context import AppContext
import logging

logger = logging.getLogger(__name__)

def create_economic_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint principal pour le module économique."""
    economic_bp = Blueprint('economic_pages', __name__, url_prefix='/economic') # Renamed from pages_bp and set url_prefix

    @economic_bp.route('/')
    def dashboard():
        """Dashboard principal du module economique"""
        try:
            return render_template('economic/dashboard.html',
                                 page_title='Indicateurs Economiques')
        except Exception as e:
            logger.error(f"[PAGES] Erreur dashboard: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/france')
    def france():
        """Page indicateurs France"""
        try:
            return render_template('economic/france.html',
                                 page_title='Indicateurs France')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page France: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/international')
    def international():
        """Page indicateurs internationaux"""
        try:
            return render_template('economic/international.html',
                                 page_title='Indicateurs Internationaux')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page international: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/markets')
    def markets():
        """Page marches financiers"""
        try:
            return render_template('economic/markets.html',
                                 page_title='Marches Financiers')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page markets: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/commodities')
    def commodities():
        """Page commodites strategiques"""
        try:
            return render_template('economic/commodities.html',
                                 page_title='Commodites Strategiques')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page commodities: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/crypto')
    def crypto():
        """Page cryptomonnaies"""
        try:
            return render_template('economic/crypto.html',
                                 page_title='Cryptomonnaies')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page crypto: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/watchlist')
    def watchlist():
        """Page surveillance personnalisee"""
        try:
            return render_template('economic/watchlist.html',
                                 page_title='Surveillance Personnalisee')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page watchlist: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/alerts')
    def alerts():
        """Page configuration alertes"""
        try:
            return render_template('economic/alerts.html',
                                 page_title='Configuration Alertes')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page alerts: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/trade-alerts')
    def trade_alerts():
        """Dashboard dédié aux alertes commerciales (Phase 3.1)"""
        try:
            return render_template('economic/trade-alerts.html',
                                 page_title='Alertes Commerciales',
                                 active_page='trade-alerts')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page trade-alerts: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/cache')
    def cache_monitor():
        """Dashboard de monitoring du cache (Phase 3.3.3)"""
        try:
            return render_template('economic/cache.html',
                                 page_title='Monitoring Cache',
                                 active_page='cache')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page cache: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/strategic-metals')
    def strategic_metals_visualization():
        """Page de visualisation avancée des métaux stratégiques"""
        try:
            return render_template('economic/strategic_metals_viz.html')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page strategic-metals: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/strategic-metals/<metal_id>')
    def metal_detail(metal_id):
        """Fiche d'un métal : jamais construite (le gabarit economic/metal_detail.html n'existe pas ; audit fonctionnel du
        17/12/2026, F1). La page le dit et renvoie vers la vue d'ensemble, au lieu d'une erreur 500."""
        return render_template('page_unavailable.html',
                               message="La fiche détaillée d'un métal n'existe pas. La vue d'ensemble des métaux "
                                       "stratégiques présente chacun d'eux.",
                               back_url='/economic/strategic-metals',
                               back_label='Métaux stratégiques'), 404

    @economic_bp.route('/country/<code>')
    def country_detail(code):
        """Fiche pays — agrégation macro IMF/BIS/Eurostat/FRED"""
        try:
            return render_template('economic/country.html', country_code=code.upper())
        except Exception as e:
            logger.error(f"[PAGES] Erreur fiche pays {code}: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/structural')
    def structural():
        """Tendances structurelles — dette, emploi, immobilier, flux"""
        try:
            return render_template('economic/structural.html')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page structural: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/quant')
    def quant_lab():
        """Quant Lab — carry trade, correlations, signaux avances"""
        try:
            return render_template('economic/quant_lab.html')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page quant_lab: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/tickers')
    def tickers_explorer():
        """Explorateur de tickers - recherche et suivi"""
        try:
            return render_template('economic/tickers.html',
                                 page_title='Explorateur Tickers')
        except Exception as e:
            logger.error(f"[PAGES] Erreur page tickers: {e}")
            return f"Erreur: {e}", 500

    @economic_bp.route('/markets/chart/<path:symbol>')
    def market_chart(symbol):
        """Page graphique chandelier interactif pour un symbole donné."""
        try:
            return render_template('economic/market_chart.html', symbol=symbol)
        except Exception as e:
            logger.error(f"[PAGES] Erreur chart {symbol}: {e}")
            return f"Erreur: {e}", 500

    return economic_bp
