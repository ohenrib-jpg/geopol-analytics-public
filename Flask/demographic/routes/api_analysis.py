"""
Routes API pour les analyses démographiques
"""
from flask import Blueprint, jsonify, request
import logging

logger = logging.getLogger(__name__)

# Blueprint pour les analyses
api_bp = Blueprint('demographic_analysis_api', __name__)

# Service à injecter
_demographic_service = None

def init_service(service):
    """Initialise le service pour les routes"""
    global _demographic_service
    _demographic_service = service

@api_bp.route('/comparison')
def get_indicator_comparison():
    """Compare un indicateur entre plusieurs pays"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        # Récupérer les paramètres
        indicator_id = request.args.get('indicator')
        countries_param = request.args.get('countries', '')
        start_year = request.args.get('start_year', None, type=int)

        if not indicator_id:
            return jsonify({'success': False, 'error': 'Paramètre indicator requis'}), 400

        if countries_param:
            countries = countries_param.split(',')
        else:
            # Par défaut, les 5 pays les plus peuplés d'Europe
            countries = ['FR', 'DE', 'ES', 'IT', 'NL']

        # Utiliser le service pour récupérer les données
        comparison_data = _demographic_service.get_indicator_comparison(
            indicator_id, countries, start_year
        )

        # Ajouter les métadonnées
        response_data = {
            'success': True,
            'indicator_id': comparison_data['indicator_id'],
            'indicator_name': comparison_data['indicator_name'],
            'comparison': comparison_data['comparison'],
            'countries': countries,
            'start_year': start_year
        }
        return jsonify(response_data)
    except Exception as e:
        logger.error(f"Erreur comparaison indicateur {indicator_id}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/trends')
def get_trends():
    """Analyse des tendances démographiques"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        # Récupérer les paramètres
        country_code = request.args.get('country', 'FR')
        indicator_id = request.args.get('indicator')
        years = request.args.get('years', 10, type=int)

        if not indicator_id:
            return jsonify({'success': False, 'error': 'Paramètre indicator requis'}), 400

        # Récupérer les données pour l'analyse des tendances
        data = _demographic_service.get_indicator_trends(country_code, indicator_id, years)

        return jsonify({
            'success': True,
            'country': country_code,
            'indicator': indicator_id,
            'years': years,
            'trends': data
        })
    except Exception as e:
        logger.error(f"Erreur analyse tendances {indicator_id} pour {country_code}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/stats')
def get_analysis_stats():
    """Statistiques d'analyse démographiques"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        # Obtenir des statistiques globales
        stats = _demographic_service.get_analysis_statistics()

        return jsonify({
            'success': True,
            'statistics': stats
        })
    except Exception as e:
        logger.error(f"Erreur statistiques d'analyse: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/correlations')
def get_correlations():
    """Analyse des corrélations entre indicateurs"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        # Récupérer les paramètres
        country_code = request.args.get('country', 'FR')
        indicators_param = request.args.get('indicators')

        if not indicators_param:
            return jsonify({'success': False, 'error': 'Paramètre indicators requis'}), 400

        indicators = indicators_param.split(',')

        # Obtenir les corrélations
        correlations = _demographic_service.get_indicator_correlations(country_code, indicators)

        return jsonify({
            'success': True,
            'country': country_code,
            'indicators': indicators,
            'correlations': correlations
        })
    except Exception as e:
        logger.error(f"Erreur analyse corrélations pour {country_code}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500