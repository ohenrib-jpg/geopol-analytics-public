"""
Routes API pour les sources de données spécifiques
"""
from flask import Blueprint, jsonify, request
import logging

logger = logging.getLogger(__name__)

# Blueprint pour les sources de données
api_bp = Blueprint('demographic_sources_api', __name__)

# Services à injecter
_eurostat_service = None
_worldbank_service = None
_ecb_service = None
_oecd_service = None

def init_services(eurostat_service, worldbank_service, ecb_service, oecd_service):
    """Initialise les services pour les routes"""
    global _eurostat_service, _worldbank_service, _ecb_service, _oecd_service
    _eurostat_service = eurostat_service
    _worldbank_service = worldbank_service
    _ecb_service = ecb_service
    _oecd_service = oecd_service

# ============================================================
# EUROSTAT ROUTES
# ============================================================

@api_bp.route('/eurostat/<dataset>')
def collect_eurostat(dataset):
    """Collecte de données Eurostat"""
    try:
        if not _eurostat_service:
            return jsonify({'success': False, 'error': 'Service Eurostat non initialisé'}), 500

        logger.info(f"Collecte Eurostat: {dataset}")

        # Récupérer les filtres depuis les paramètres
        filters = request.args.to_dict() if request.args else None
        data = _eurostat_service.fetch_eurostat_data(dataset, filters)

        # Stocker en base
        stored = _eurostat_service.store_indicators(data) if data else 0

        return jsonify({
            'success': True,
            'source': 'eurostat',
            'dataset': dataset,
            'fetched': len(data),
            'stored': stored,
            'filters': filters
        })
    except Exception as e:
        logger.error(f"Erreur collecte Eurostat {dataset}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/eurostat/datasets')
def list_eurostat_datasets():
    """Liste des datasets Eurostat disponibles"""
    try:
        if not _eurostat_service:
            return jsonify({'success': False, 'error': 'Service Eurostat non initialisé'}), 500

        datasets = _eurostat_service.get_available_datasets()
        return jsonify({
            'success': True,
            'source': 'eurostat',
            'datasets': datasets,
            'count': len(datasets)
        })
    except Exception as e:
        logger.error(f"Erreur liste datasets Eurostat: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ============================================================
# WORLD BANK ROUTES
# ============================================================

@api_bp.route('/worldbank/<indicator>')
def collect_worldbank(indicator):
    """Collecte de données World Bank"""
    try:
        if not _worldbank_service:
            return jsonify({'success': False, 'error': 'Service World Bank non initialisé'}), 500

        logger.info(f"Collecte World Bank: {indicator}")

        # Récupérer les pays depuis les paramètres
        countries_param = request.args.get('countries', 'all')
        countries = countries_param.split(';') if countries_param != 'all' else None

        # Appeler le service
        data = _worldbank_service.fetch_worldbank_data(indicator, countries)

        # Stocker en base
        stored = _worldbank_service.store_indicators(data) if data else 0

        return jsonify({
            'success': True,
            'source': 'worldbank',
            'indicator': indicator,
            'fetched': len(data),
            'stored': stored,
            'countries': countries or 'all'
        })
    except Exception as e:
        logger.error(f"Erreur collecte World Bank {indicator}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/worldbank/indicators')
def list_worldbank_indicators():
    """Liste des indicateurs World Bank disponibles"""
    try:
        if not _worldbank_service:
            return jsonify({'success': False, 'error': 'Service World Bank non initialisé'}), 500

        indicators = _worldbank_service.get_available_indicators()
        return jsonify({
            'success': True,
            'source': 'worldbank',
            'indicators': indicators,
            'count': len(indicators)
        })
    except Exception as e:
        logger.error(f"Erreur liste indicateurs World Bank: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ============================================================
# ECB ROUTES
# ============================================================

@api_bp.route('/ecb/<flow_ref>')
def collect_ecb(flow_ref):
    """Collecte de données BCE"""
    try:
        if not _ecb_service:
            return jsonify({'success': False, 'error': 'Service ECB non initialisé'}), 500

        logger.info(f"Collecte BCE: {flow_ref}")

        # Récupérer la clé optionnelle
        key = request.args.get('key', None)

        # Appeler le service
        data = _ecb_service.fetch_ecb_data(flow_ref, key)

        # Stocker en base
        stored = _ecb_service.store_indicators(data) if data else 0

        return jsonify({
            'success': True,
            'source': 'ecb',
            'flow': flow_ref,
            'key': key,
            'fetched': len(data),
            'stored': stored
        })
    except Exception as e:
        logger.error(f"Erreur collecte BCE {flow_ref}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/ecb/flows')
def list_ecb_flows():
    """Liste des flux ECB disponibles"""
    try:
        if not _ecb_service:
            return jsonify({'success': False, 'error': 'Service ECB non initialisé'}), 500

        flows = _ecb_service.get_available_flows()
        return jsonify({
            'success': True,
            'source': 'ecb',
            'flows': flows,
            'count': len(flows)
        })
    except Exception as e:
        logger.error(f"Erreur liste flux ECB: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ============================================================
# OECD ROUTES
# ============================================================

@api_bp.route('/oecd/<country>')
def collect_oecd(country):
    """Collecte de données OECD"""
    try:
        if not _oecd_service:
            return jsonify({'success': False, 'error': 'Service OECD non initialisé'}), 500

        logger.info(f"Collecte OECD: {country}")

        # Appeler le service
        data = _oecd_service.fetch_oecd_data(country)

        # Stocker en base
        stored = _oecd_service.store_indicators(data) if data else 0

        return jsonify({
            'success': True,
            'source': 'oecd',
            'country': country,
            'fetched': len(data),
            'stored': stored
        })
    except Exception as e:
        logger.error(f"Erreur collecte OECD {country}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/oecd/countries')
def list_oecd_countries():
    """Liste des pays OECD disponibles"""
    try:
        if not _oecd_service:
            return jsonify({'success': False, 'error': 'Service OECD non initialisé'}), 500

        countries = _oecd_service.get_available_countries()
        return jsonify({
            'success': True,
            'source': 'oecd',
            'countries': countries,
            'count': len(countries)
        })
    except Exception as e:
        logger.error(f"Erreur liste pays OECD: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500