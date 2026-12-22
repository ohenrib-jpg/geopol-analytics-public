"""
Routes pour les pages de visualisation des métaux stratégiques
Module Indicateurs Économiques - Aspect spéculatif/prix
"""
import logging
from flask import Blueprint, render_template

logger = logging.getLogger(__name__)

# Blueprint pour les pages de visualisation
strategic_metals_pages_bp = Blueprint('strategic_metals_pages', __name__)


@strategic_metals_pages_bp.route('/strategic-metals')
def strategic_metals_visualization():
    """
    Page de visualisation avancée des métaux stratégiques
    - Diagramme de Sankey (flux métaux → applications)
    - Carte choroplèthe (production mondiale)
    - Timeline interactive (évolution prix + événements)
    - Radar chart (criticité multi-critères)
    """
    try:
        return render_template('economic/strategic_metals_viz.html')
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur affichage page: {e}", exc_info=True)
        return f"Erreur chargement page: {e}", 500


@strategic_metals_pages_bp.route('/strategic-metals/<metal_id>')
def metal_detail(metal_id):
    """
    Page de détail d'un métal spécifique
    Visualisations ciblées sur un métal
    """
    try:
        return render_template('economic/metal_detail.html', metal_id=metal_id)
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur affichage détail {metal_id}: {e}", exc_info=True)
        return f"Erreur chargement page: {e}", 500
