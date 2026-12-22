"""
Routes API pour les marches financiers
"""
from flask import Blueprint, jsonify, request
import logging
from datetime import datetime, timezone
import math

logger = logging.getLogger(__name__)

# Creation du blueprint pour l'API markets
api_bp = Blueprint('economic_api_markets', __name__)

# Variable globale pour stocker le service
market_service = None
# Reference au commodity_service (injectee par init_services)
commodity_service = None


def _safe(v, default=0):
    """Convertit en nombre JSON-safe : remplace None/NaN/Inf par default."""
    if v is None or v == '':
        return default
    try:
        n = float(v)
        if math.isnan(n) or math.isinf(n):
            return default
        return n
    except (TypeError, ValueError):
        return default


def _sanitize_index(idx):
    """Nettoie un index pour garantir du JSON valide (pas de NaN)."""
    return {
        'symbol': idx.get('symbol', ''),
        'name': idx.get('name', idx.get('symbol', '')),
        'value': _safe(idx.get('value') or idx.get('current_price'), 0),
        'current_price': _safe(idx.get('value') or idx.get('current_price'), 0),
        'change': _safe(idx.get('change') or idx.get('change_abs'), 0),
        'change_pct': _safe(idx.get('change_percent') or idx.get('change_pct'), 0),
        'change_percent': _safe(idx.get('change_percent') or idx.get('change_pct'), 0),
        'region': idx.get('region', ''),
        'country': idx.get('country', ''),
        'currency': idx.get('currency', 'USD'),
        'unit': idx.get('unit', ''),
        'trend': idx.get('trend', 'neutral'),
    }


def init_service(service):
    """Initialise le service Market"""
    global market_service
    market_service = service

def init_services(ms, cs=None):
    """Initialise les services Market + Commodity (partage du dashboard)"""
    global market_service, commodity_service
    market_service = ms
    commodity_service = cs


@api_bp.route('/dashboard')
def get_market_dashboard():
    """
    Dashboard agregation : indices + commodities + etat connecteurs.
    GET /economic/api/markets/dashboard
    """
    force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

    # --- Etat des connecteurs ---
    connector_status = {
        'yfinance': {'available': True, 'circuit_state': 'closed', 'status': 'ok'},
        'akshare': {'available': True, 'circuit_state': 'closed', 'status': 'ok'},
    }
    try:
        from Flask.economic.services.connector_health import get_health_monitor
        health = get_health_monitor().get_all_status()
        for name, s in health.items():
            connector_status[name] = {
                'available': s.get('available', False),
                'circuit_state': s.get('circuit_state', 'unknown'),
                'status': 'ok' if s.get('available') else ('degraded' if s.get('circuit_state') == 'half_open' else 'down')
            }
    except Exception as e:
        logger.debug(f"[DASHBOARD] Connecteur health indisponible: {e}")

    # --- Drapeaux + regions ---
    FLAG_MAP = {
        'USA': 'us', 'UK': 'gb', 'Allemagne': 'de', 'France': 'fr',
        'Japon': 'jp', 'Chine': 'cn', 'Hong Kong': 'hk', 'Coree': 'kr',
        'Inde': 'in', 'Bresil': 'br', 'Canada': 'ca', 'Australie': 'au',
        'Italie': 'it', 'Espagne': 'es', 'Pays-Bas': 'nl', 'Suisse': 'ch',
    }
    REGION_MAP = {
        'USA': 'americas', 'Canada': 'americas', 'Bresil': 'americas',
        'UK': 'europe', 'Allemagne': 'europe', 'France': 'europe',
        'Italie': 'europe', 'Espagne': 'europe', 'Pays-Bas': 'europe', 'Suisse': 'europe',
        'Japon': 'asia', 'Chine': 'asia', 'Hong Kong': 'asia', 'Coree': 'asia',
        'Inde': 'asia', 'Australie': 'asia',
    }

    # --- Indices ---
    indices_result = []
    if market_service:
        try:
            raw_indices = market_service.get_all_indices_with_asia(
                force_refresh=force_refresh, cache_only=not force_refresh
            )
            for idx in raw_indices:
                country = idx.get('country') or idx.get('region', '')
                indices_result.append({
                    'symbol': idx.get('symbol', ''),
                    'name': idx.get('name', idx.get('symbol', '')),
                    'country': country,
                    'region': REGION_MAP.get(country, idx.get('region', 'other')),
                    'flag': FLAG_MAP.get(country, ''),
                    'current_price': _safe(idx.get('value') or idx.get('current_price'), 0),
                    'change': _safe(idx.get('change') or idx.get('change_abs'), 0),
                    'change_pct': _safe(idx.get('change_percent') or idx.get('change_pct'), 0),
                    'high': _safe(idx.get('high'), None),
                    'low': _safe(idx.get('low'), None),
                    'volume': _safe(idx.get('volume'), None),
                    'currency': idx.get('currency', 'points'),
                    'unit': idx.get('unit', 'points'),
                    'trend': idx.get('trend', 'neutral'),
                })
        except Exception as e:
            logger.warning(f"[DASHBOARD] Erreur indices (tentative fallback): {e}")
            try:
                raw_indices = market_service.get_all_indices_with_asia()
                for idx in raw_indices:
                    country = idx.get('country') or idx.get('region', '')
                    indices_result.append({
                        'symbol': idx.get('symbol', ''),
                        'name': idx.get('name', idx.get('symbol', '')),
                        'country': country,
                        'region': REGION_MAP.get(country, idx.get('region', 'other')),
                        'flag': FLAG_MAP.get(country, ''),
                        'current_price': _safe(idx.get('value') or idx.get('current_price'), 0),
                        'change_pct': _safe(idx.get('change_percent') or idx.get('change_pct'), 0),
                        'currency': idx.get('currency', 'points'),
                        'unit': idx.get('unit', 'points'),
                    })
            except Exception as e2:
                logger.error(f"[DASHBOARD] Erreur indices fallback: {e2}")

    # --- Commodities ---
    commodities_result = []
    svc = commodity_service
    if not svc:
        try:
            import Flask.economic.routes.api_commodities as api_comm
            svc = getattr(api_comm, 'commodity_service', None)
        except Exception:
            pass
    if svc:
        try:
            raw_commodities = svc.get_all_commodities(
                force_refresh=force_refresh, cache_only=False
            )
            for c in raw_commodities:
                commodities_result.append({
                    'symbol': c.get('symbol', ''),
                    'name': c.get('name', ''),
                    'current_price': _safe(c.get('value') or c.get('current_price'), 0),
                    'change_pct': _safe(c.get('change_percent') or c.get('change_pct'), 0),
                    'currency': c.get('currency', 'USD'),
                    'unit': c.get('unit', ''),
                    'trend': c.get('trend', 'neutral'),
                })
        except Exception as e:
            logger.warning(f"[DASHBOARD] Erreur commodities (tentative fallback): {e}")
            try:
                raw_commodities = svc.get_all_commodities()
                for c in raw_commodities:
                    commodities_result.append({
                        'symbol': c.get('symbol', ''),
                        'name': c.get('name', ''),
                        'current_price': _safe(c.get('value') or c.get('current_price'), 0),
                        'change_pct': _safe(c.get('change_percent') or c.get('change_pct'), 0),
                        'currency': c.get('currency', 'USD'),
                    })
            except Exception as e2:
                logger.error(f"[DASHBOARD] Erreur commodities fallback: {e2}")

    return jsonify({
        'success': True,
        'indices': indices_result,
        'commodities': commodities_result,
        'currencies': [],
        'connector_status': connector_status,
        'last_update': datetime.now(timezone.utc).isoformat(),
        'meta': {
            'indices_count': len(indices_result),
            'commodities_count': len(commodities_result),
        }
    })


@api_bp.route('/markets/indices')
def get_all_indices():
    """
    API: Recupere tous les indices internationaux
    GET /economic/api/markets/indices
    """
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not market_service:
            return jsonify({
                'success': False,
                'error': 'Service Market non initialise'
            }), 500

        raw = market_service.get_all_indices_with_asia(
            force_refresh=force_refresh, cache_only=not force_refresh
        )
        data = [_sanitize_index(i) for i in raw]

        return jsonify({
            'success': True,
            'data': data,
            'count': len(data)
        })

    except Exception as e:
        logger.error(f"[API] Erreur indices: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@api_bp.route('/markets/indices/<region>')
def get_indices_by_region(region):
    """API: Recupere les indices d'une region"""
    try:
        if not market_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        indices = market_service.get_indices_by_region(region)

        return jsonify({
            'success': True,
            'region': region,
            'data': indices,
            'count': len(indices)
        })

    except Exception as e:
        logger.error(f"[API] Erreur indices region {region}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_bp.route('/markets/summary')
def get_market_summary():
    """API: Recupere un resume des marches mondiaux"""
    try:
        if not market_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        summary = market_service.get_market_summary()

        return jsonify({'success': True, 'data': summary})

    except Exception as e:
        logger.error(f"[API] Erreur summary: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_bp.route('/markets/asian')
def get_asian_indices():
    """API: Recupere les indices asiatiques"""
    try:
        if not market_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        indices = market_service.get_asian_indices()

        return jsonify({
            'success': True,
            'source': 'akshare',
            'data': indices,
            'count': len(indices)
        })

    except Exception as e:
        logger.error(f"[API] Erreur indices asiatiques: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_bp.route('/markets/china')
def get_china_market():
    """API: Recupere le resume du marche chinois"""
    try:
        if not market_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        summary = market_service.get_china_market_summary()

        return jsonify({'success': True, 'data': summary})

    except Exception as e:
        logger.error(f"[API] Erreur marche chinois: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@api_bp.route('/markets/all-with-asia')
def get_all_indices_with_asia():
    """API: Recupere tous les indices + asiatiques"""
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        if not market_service:
            return jsonify({'success': False, 'error': 'Service non initialise'}), 500

        raw = market_service.get_all_indices_with_asia(
            force_refresh=force_refresh, cache_only=not force_refresh
        )
        data = [_sanitize_index(i) for i in raw]

        by_region = {}
        for idx in data:
            region = idx.get('region', 'Other')
            if region not in by_region:
                by_region[region] = []
            by_region[region].append(idx)

        return jsonify({
            'success': True,
            'data': data,
            'by_region': by_region,
            'count': len(data)
        })

    except Exception as e:
        logger.error(f"[API] Erreur indices complets: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500
