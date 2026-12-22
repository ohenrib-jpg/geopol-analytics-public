"""
GEOPOL Academy - Centre d'Entrainement Strategique
Module educatif : tutoriels, cours, campagnes progressives
"""
import logging
from flask import Blueprint

logger = logging.getLogger(__name__)

academy_bp = Blueprint('academy', __name__, template_folder='../../../templates')


def init_academy(app):
    """Enregistre le blueprint Academy sur l'application Flask."""
    from Flask.modules.academy.routes import register_routes
    register_routes(academy_bp)
    app.register_blueprint(academy_bp, url_prefix='/academy')
    logger.info("[OK] Module Academy initialise (/academy)")
