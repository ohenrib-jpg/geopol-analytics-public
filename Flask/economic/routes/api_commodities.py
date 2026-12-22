"""
Routes API pour les commodites strategiques
"""
from flask import Blueprint, jsonify, request
import logging

logger = logging.getLogger(__name__)

# Creation du blueprint pour l'API commodites
api_bp = Blueprint('economic_api_commodities', __name__)

# Variable globale pour stocker le service
commodity_service = None

def init_service(service):
    """Initialise le service Commodity"""
    global commodity_service
    commodity_service = service

@api_bp.route('/commodities')
def get_all_commodities():
    """
    API: Recupere toutes les commodites strategiques
    GET /economic/api/commodities
    """
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not commodity_service:
            return jsonify({
                'success': False,
                'error': 'Service Commodity non initialise'
            }), 500

        commodities = commodity_service.get_all_commodities(force_refresh=force_refresh, cache_only=not force_refresh)

        return jsonify({
            'success': True,
            'data': commodities,
            'count': len(commodities),
            'categories': {
                'metaux_precieux': len([c for c in commodities if c.get('category') == 'metaux_precieux']),
                'energie': len([c for c in commodities if c.get('category') == 'energie']),
                'metaux_industriels': len([c for c in commodities if c.get('category') == 'metaux_industriels']),
                'etf_strategique': len([c for c in commodities if c.get('category') == 'etf_strategique'])
            }
        })

    except Exception as e:
        logger.error(f"[API] Erreur commodites: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@api_bp.route('/commodities/precious-metals')
def get_precious_metals():
    """
    API: Recupere les metaux precieux
    GET /economic/api/commodities/precious-metals
    """
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not commodity_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        metals = commodity_service.get_precious_metals(force_refresh=force_refresh)

        return jsonify({
            'success': True,
            'data': metals,
            'count': len(metals)
        })

    except Exception as e:
        logger.error(f"[API] Erreur metaux precieux: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/commodities/energy')
def get_energy_commodities():
    """
    API: Recupere les commodites energetiques
    GET /economic/api/commodities/energy
    """
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not commodity_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        energy = commodity_service.get_energy_commodities(force_refresh=force_refresh)

        return jsonify({
            'success': True,
            'data': energy,
            'count': len(energy)
        })

    except Exception as e:
        logger.error(f"[API] Erreur energie: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/commodities/agricultural')
def get_agricultural_commodities():
    """
    API: Recupere les commodites agricoles (Alpha Vantage uniquement)
    GET /economic/api/commodities/agricultural
    """
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not commodity_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        agricultural = commodity_service.get_agricultural_commodities(force_refresh=force_refresh)

        return jsonify({
            'success': True,
            'data': agricultural,
            'count': len(agricultural),
            'note': 'Donnees Alpha Vantage - Mise a jour mensuelle'
        })

    except Exception as e:
        logger.error(f"[API] Erreur agricole: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api_bp.route('/commodities/futures')
def get_chinese_futures():
    """
    API: Recupere les futures chinois via AkShare
    GET /economic/api/commodities/futures
    """
    try:
        if not commodity_service:
            return jsonify({'success': False, 'data': [], 'count': 0, 'note': 'Service non initialise'})

        # Essayer d'acceder au akshare_connector
        akshare = None
        for attr in ['akshare', '_akshare', 'akshare_connector']:
            akshare = getattr(commodity_service, attr, None) or getattr(commodity_service, f'_{attr}', None)
            if akshare:
                break
        if not akshare:
            # Fallback via market_service
            try:
                from Flask.economic.services.market_service import MarketService
                # market_service est une variable globale dans api_markets
                import Flask.economic.routes.api_markets as api_m
                ms = getattr(api_m, 'market_service', None)
                if ms:
                    akshare = ms.akshare
            except Exception:
                pass

        if not akshare:
            return jsonify({'success': False, 'data': [], 'count': 0, 'note': 'AkShare non disponible'})

        # get_chinese_futures_summary peut ne pas exister selon la version d'AkShareConnector
        method = getattr(akshare, 'get_chinese_futures_summary', None) or getattr(akshare, 'get_futures_data', None)
        if not method:
            return jsonify({'success': False, 'data': [], 'count': 0, 'note': 'Methode futures non disponible'})

        import inspect
        sig = inspect.signature(method)
        if 'force_refresh' in sig.parameters:
            futures_data = method(force_refresh=True)
        else:
            futures_data = method()

        return jsonify({
            'success': True,
            'data': futures_data,
            'count': len(futures_data) if isinstance(futures_data, list) else 0
        })

    except Exception as e:
        logger.error(f"[API] Erreur futures chinois: {e}")
        return jsonify({'success': False, 'data': [], 'error': str(e), 'count': 0})
