"""
Module Cartographie - Routes

Ce module définit les routes spécifiques au module cartographie.
Les routes sont conçues pour être indépendantes et testables en isolation.
"""

from flask import Blueprint, jsonify, request, render_template
import logging
from datetime import datetime


def create_cartographie_blueprint(ctx):
    """Crée et configure le blueprint pour le module cartographie.

    Args:
        ctx (AppContext): Contexte de l'application

    Returns:
        Blueprint: Blueprint Flask configuré avec les routes cartographie
    """
    bp = Blueprint('cartographie', __name__, url_prefix='/cartographie')

    # Logger
    logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else logging.getLogger(__name__)

    @bp.route('/')
    def cartographie_page():
        """Page principale de cartographie géopolitique."""
        try:
            logger.info("Accès à la page cartographie")
            return render_template('geopol_data_map.html')
        except Exception as e:
            logger.error(f"Erreur affichage page cartographie: {e}")
            return jsonify({'error': 'Erreur lors du chargement de la page cartographie'}), 500

    @bp.route('/health')
    def cartographie_health():
        """Point de contrôle de santé du module cartographie.

        Returns:
            Response: JSON contenant l'état de santé
        """
        try:
            # Récupérer le service cartographie
            cartographie_service = ctx.get_component('cartographie_service')

            if cartographie_service:
                status = cartographie_service.get_status()
                return jsonify({
                    'status': 'healthy',
                    'module': 'cartographie',
                    'details': status,
                    'timestamp': datetime.now().isoformat()
                })
            else:
                return jsonify({
                    'status': 'degraded',
                    'module': 'cartographie',
                    'message': 'CartographieService non initialisé',
                    'timestamp': datetime.now().isoformat()
                }), 503

        except Exception as e:
            logger.error(f"Erreur dans health_check cartographie: {e}")
            return jsonify({
                'status': 'unhealthy',
                'module': 'cartographie',
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }), 500

    @bp.route('/api/health')
    def api_health():
        """Health check API du module cartographie (compatibilité)."""
        return cartographie_health()

    @bp.route('/api/patterns-enriched')
    def api_patterns_enriched():
        """Endpoint pour les patterns enrichis (attendu par le frontend).

        Args:
            days: Nombre de jours de recherche (default: 7)
            min_countries: Nombre minimum de pays par pattern (default: 2)

        Returns:
            Response: JSON avec les patterns ou erreur 503
        """
        try:
            # Récupérer les paramètres
            days = request.args.get('days', 7, type=int)
            min_countries = request.args.get('min_countries', 2, type=int)

            # Valider les paramètres
            if days < 1 or days > 30:
                return jsonify({'error': 'Le paramètre days doit être entre 1 et 30'}), 400
            if min_countries < 2 or min_countries > 10:
                return jsonify({'error': 'Le paramètre min_countries doit être entre 2 et 10'}), 400

            # Récupérer le service cartographie
            cartographie_service = ctx.get_component('cartographie_service')

            if cartographie_service:
                patterns = cartographie_service.get_patterns(days, min_countries)
                if patterns is not None:
                    return jsonify({
                        'success': True,
                        'patterns': patterns,
                        'count': len(patterns),
                        'parameters': {
                            'days': days,
                            'min_countries': min_countries
                        },
                        'timestamp': datetime.now().isoformat()
                    })

            logger.warning("Patterns indisponibles (GeoNarrativeAnalyzer non disponible)")
            return jsonify({
                'success': False,
                'error': 'Service d\'analyse géopolitique indisponible',
                'patterns': [],
                'count': 0,
                'timestamp': datetime.now().isoformat()
            }), 503

        except Exception as e:
            logger.error(f"Erreur dans api_patterns_enriched: {e}")
            return jsonify({
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }), 500

    @bp.route('/api/layers')
    def api_layers():
        """Liste des couches cartographiques disponibles.

        Returns:
            Response: JSON avec la liste des couches
        """
        try:
            # Récupérer le service cartographie
            cartographie_service = ctx.get_component('cartographie_service')

            if cartographie_service:
                layers = cartographie_service.get_available_layers()
            else:
                logger.warning("CartographieService non disponible — retour couches par défaut")
                layers = {
                    'geopolitical_entities': {
                        'name': 'Entités Géopolitiques',
                        'description': 'Zones géopolitiques et frontières',
                        'type': 'vector',
                        'enabled': True,
                        'opacity': 0.7
                    },
                    'weather': {
                        'name': 'Conditions Météo',
                        'description': 'Données météorologiques en temps réel',
                        'type': 'raster',
                        'enabled': False,
                        'opacity': 0.6
                    },
                    'earthquakes': {
                        'name': 'Séismes',
                        'description': 'Activité sismique mondiale',
                        'type': 'point',
                        'enabled': False,
                        'opacity': 0.8
                    }
                }

            return jsonify({
                'success': True,
                'layers': layers,
                'count': len(layers),
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"Erreur dans api_layers: {e}")
            return jsonify({
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }), 500

    @bp.route('/api/coordinates')
    def api_coordinates():
        """Retourne les coordonnées des pays — délègue au module geo_coding centralisé."""
        try:
            from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS
            return jsonify({
                'success': True,
                'coordinates': COUNTRY_COORDS,
                'count': len(COUNTRY_COORDS),
                'source': 'geo_coding',
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"Erreur dans api_coordinates: {e}")
            return jsonify({
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }), 500

    return bp