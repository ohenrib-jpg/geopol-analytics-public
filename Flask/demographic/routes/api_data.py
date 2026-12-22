"""
Routes API pour les données démographiques principales
"""
from flask import Blueprint, jsonify, request
import logging
import time

logger = logging.getLogger(__name__)

# Blueprint pour les données principales
api_bp = Blueprint('demographic_data_api', __name__)

# Service à injecter
_demographic_service = None

def init_service(service):
    """Initialise le service pour les routes"""
    global _demographic_service
    _demographic_service = service

@api_bp.route('/test')
def api_test():
    """Test endpoint"""
    return jsonify({
        'success': True,
        'module': 'demographic',
        'version': '2.0',
        'timestamp': time.time()
    })

@api_bp.route('/stats')
def get_stats():
    """Statistiques du module démographique"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        countries = _demographic_service.get_available_countries()
        indicators = _demographic_service.get_available_indicators()
        has_data = len(countries) > 0 or len(indicators) > 0

        return jsonify({
            'success': True,
            'stats': {
                'countries': len(countries),
                'indicators': len(indicators),
                'total_countries': len(countries),
                'total_indicators': len(indicators),
                'has_data': has_data,
                'status': 'operational' if has_data else 'empty',
                'message': 'Données disponibles' if has_data else 'Base de données vide - Collecte initiale nécessaire'
            }
        })
    except Exception as e:
        logger.error(f"Erreur récupération stats: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/countries')
def get_countries():
    """Liste des pays disponibles"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        countries = _demographic_service.get_available_countries()
        return jsonify({
            'success': True,
            'countries': countries,
            'count': len(countries)
        })
    except Exception as e:
        logger.error(f"Erreur récupération pays: {e}")
        return jsonify({
            'success': True,
            'countries': [],
            'count': 0,
            'message': 'Aucun pays disponible. Lancez une collecte de données.'
        })

@api_bp.route('/indicators')
def get_indicators():
    """Liste des indicateurs disponibles"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        indicators = _demographic_service.get_available_indicators()
        return jsonify({
            'success': True,
            'indicators': indicators,
            'count': len(indicators)
        })
    except Exception as e:
        logger.error(f"Erreur récupération indicateurs: {e}")
        return jsonify({
            'success': True,
            'indicators': [],
            'count': 0,
            'message': 'Aucun indicateur disponible. Lancez une collecte de données.'
        })

@api_bp.route('/country/<country_code>')
def get_country_data(country_code):
    """Récupère les données d'un pays"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        year = request.args.get('year', None, type=int)
        data = _demographic_service.get_country_data(country_code, year)

        # Si pas de données, retourner un ensemble minimal
        if not data:
            data = {
                'population': [],
                'economy': [],
                'social': [],
                'health': [],
                'education': []
            }

        return jsonify({
            'success': True,
            'country_code': country_code,
            'year': year or 'latest',
            'data': data,
            'indicators_count': sum(len(v) for v in data.values())
        })
    except Exception as e:
        logger.error(f"Erreur récupération données pays {country_code}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/collect', methods=['POST'])
def collect_data():
    """Collecte initiale de données démographiques"""
    try:
        if not _demographic_service:
            return jsonify({'success': False, 'error': 'Service non initialisé'}), 500

        data = request.get_json() if request.is_json else {}
        countries = data.get('countries', ['FR', 'DE', 'ES', 'IT', 'NL', 'BE', 'PT', 'PL'])

        logger.info(f"[MIGRATION] Collecte initiale pour: {countries}")

        collected_count = 0
        errors = []

        # Collecter les données de base depuis Eurostat
        basic_datasets = ['demo_pjan', 'nama_10_gdp', 'une_rt_a']  # Population, PIB, Chômage

        for dataset in basic_datasets:
            try:
                eurostat_data = _demographic_service.fetch_eurostat_data(
                    dataset,
                    {'geo': countries}
                )

                if eurostat_data:
                    stored = _demographic_service.store_indicators(eurostat_data)
                    collected_count += stored
                    logger.info(f"[OK] {dataset}: {stored} indicateurs stockés")
            except Exception as e:
                error_msg = f"{dataset}: {str(e)}"
                errors.append(error_msg)
                logger.error(f"[ERROR] Erreur collecte {dataset}: {e}")

        return jsonify({
            'success': True,
            'message': f'Collecte terminée: {collected_count} indicateurs collectés',
            'countries': countries,
            'collected': collected_count,
            'datasets': basic_datasets,
            'errors': errors if errors else None
        })
    except Exception as e:
        logger.error(f"[ERROR] Erreur collecte générale: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500