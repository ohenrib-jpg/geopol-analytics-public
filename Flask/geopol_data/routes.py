# Flask/geopol_data/routes.py - VERSION CORRIGÉE

"""
Routes pour le module Geopol-Data
API REST pour accéder aux données géopolitiques par pays
"""

from flask import Blueprint, jsonify, request, render_template
from typing import Any, Dict
import logging
import time
from datetime import datetime, timedelta
from functools import wraps
from tenacity import retry, stop_after_attempt, wait_exponential
from .overlays.air_traffic_overlay import create_air_traffic_overlay_layer
from .overlays.maritime_traffic_overlay import create_maritime_traffic_overlay_layer 

logger = logging.getLogger(__name__)

# Circuit Breaker State
class CircuitState:
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, timeout: int = 60):
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.state = CircuitState.CLOSED
        self.failures = 0
        self.last_failure = 0

    def call(self, func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if self.state == CircuitState.OPEN:
                if time.time() - self.last_failure > self.timeout:
                    self.state = CircuitState.HALF_OPEN
                else:
                    raise Exception("Circuit breaker is open")

            try:
                result = func(*args, **kwargs)
                if self.state == CircuitState.HALF_OPEN:
                    self.state = CircuitState.CLOSED
                    self.failures = 0
                return result
            except Exception as e:
                self.failures += 1
                self.last_failure = time.time()
                if self.failures >= self.failure_threshold:
                    self.state = CircuitState.OPEN
                raise
        return wrapper

# Retry Decorator
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10)
)
def retryable_request(url, **kwargs):
    response = requests.get(url, **kwargs)
    response.raise_for_status()
    return response

# Error Classification
class GeopolDataError(Exception):
    def __init__(self, message, error_code=None, status_code=500):
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code

class ServiceUnavailableError(GeopolDataError):
    def __init__(self, message="Service unavailable"):
        super().__init__(message, error_code="SERVICE_UNAVAILABLE", status_code=503)

class BadRequestError(GeopolDataError):
    def __init__(self, message="Bad request"):
        super().__init__(message, error_code="BAD_REQUEST", status_code=400)

class NotFoundError(GeopolDataError):
    def __init__(self, message="Not found"):
        super().__init__(message, error_code="NOT_FOUND", status_code=404)

class InternalServerError(GeopolDataError):
    def __init__(self, message="Internal server error"):
        super().__init__(message, error_code="INTERNAL_ERROR", status_code=500)

# Circuit Breakers for external services
circuit_breaker = CircuitBreaker()

def error_handler(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except GeopolDataError as e:
            logger.error(f"[ERROR] {e.error_code}: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': e.error_code,
                'message': e.message
            }), e.status_code
        except Exception as e:
            logger.error(f"[ERROR] Unexpected error: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': 'INTERNAL_ERROR',
                'message': 'An unexpected error occurred'
            }), 500
    return wrapper

@bp.route('/country/<country_code>')
@error_handler
def get_country_data(country_code: str):
    """Récupère les données d'un pays par son code ISO"""
    if not country_code or len(country_code) != 2:
        raise BadRequestError("Invalid country code format")

    logger.info(f"API Request - Country data for {country_code.upper()}")
    
    snapshot = data_service.get_country_snapshot(country_code.upper())
    
    if snapshot:
        return jsonify({
            'success': True,
            'snapshot': snapshot.to_dict(include_raw=False)
        }), 200
    else:
        raise NotFoundError(f"No data available for {country_code.upper()}")

@bp.route('/countries')
@error_handler
def get_multiple_countries():
    """Récupère les données de plusieurs pays"""
    codes_param = request.args.get('codes', '')
    if not codes_param:
        raise BadRequestError("Parameter 'codes' is required (e.g., ?codes=FR,US,DE)")
    
    country_codes = [code.strip().upper() for code in codes_param.split(',')]
    snapshots = data_service.get_multiple_snapshots(country_codes)
    
    result = {
        code: snapshot.to_dict(include_raw=False)
        for code, snapshot in snapshots.items()
    }
    
    return jsonify({
        'success': True,
        'data': result,
        'requested': len(country_codes),
        'found': len(result)
    }), 200

@bp.route('/status')
@error_handler
def get_service_status():
    """Récupère le statut du service Geopol-Data"""
    status = data_service.get_service_status()
    return jsonify(status), 200

@bp.route('/health')
@error_handler
def health_check():
    """Vérification de santé du module"""
    return jsonify({
        'status': 'ok',
        'module': 'geopol_data',
        'data_service': 'initialized',
        'timestamp': datetime.utcnow().isoformat()
    }), 200

@bp.route('/sdr-receivers')
@error_handler
def get_sdr_receivers():
    """
    Récupère la liste des récepteurs SDR actifs dans le monde
    Pour surveillance de la santé du réseau SDR global
    """
    from datetime import datetime

    # Paramètres
    force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

    # Utiliser le scraper si disponible, sinon fallback
    if sdr_scraper:
        logger.info("📡 Récupération des récepteurs SDR via scraper...")
        receivers = sdr_scraper.get_stations_as_dict(force_refresh=force_refresh)
        cache_info = sdr_scraper.get_cache_info()
        mode = 'scraper'
    else:
        logger.warning("[WARN] SDR scraper non initialisé, utilisation de données de fallback")
        # Import du scraper pour utiliser les données de fallback
        from .connectors.sdr_scraper import SDRScrapers
        temp_scraper = SDRScrapers()
        receivers = temp_scraper.get_stations_as_dict()
        cache_info = temp_scraper.get_cache_info()
        mode = 'fallback'

    return jsonify({
        'success': True,
        'receivers': receivers,
        'total': len(receivers),
        'mode': mode,
        'cache_info': cache_info,
        'timestamp': datetime.utcnow().isoformat() + 'Z'
    }), 200

@bp.route('/air-traffic/geojson') # New route for air traffic
@error_handler
def get_air_traffic_geojson():
    """
    Récupère le GeoJSON du trafic aérien mondial.
    """
    try:
        air_traffic_layer_data = create_air_traffic_overlay_layer()
        geojson = air_traffic_layer_data['data_source']() # Call the lambda to get data
        return jsonify(geojson), 200
    except Exception as e:
        logger.error(f"[ERROR] Erreur API /air-traffic/geojson: {e}", exc_info=True)
        return jsonify({
            'type': 'FeatureCollection',
            'features': [],
            'error': str(e)
        }), 500

@bp.route('/maritime-traffic/geojson')  # New route for maritime traffic
@error_handler
def get_maritime_traffic_geojson():
    """
    Récupère le GeoJSON du trafic maritime mondial.

    Parameters:
        bbox (optional): Bounding box au format min_lat,max_lat,min_lon,max_lon
        snapshot_id (optional): ID d'un snapshot à charger
    """
    # Get optional parameters
    bbox = request.args.get('bbox', None)
    snapshot_id = request.args.get('snapshot_id', None, type=int)

    maritime_traffic_layer_data = create_maritime_traffic_overlay_layer()

    # Si un snapshot_id est fourni, charger depuis le snapshot
    if snapshot_id:
        geojson = maritime_traffic_layer_data['data_source'](bbox, snapshot_id)
    else:
        geojson = maritime_traffic_layer_data['data_source'](bbox)  # Call the lambda to get data

    return jsonify(geojson), 200

@bp.route('/maritime-snapshots', methods=['GET'])
@error_handler
def list_maritime_snapshots():
    """
    Liste tous les snapshots de trafic maritime
    """
    from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

    manager = get_maritime_snapshot_manager()
    snapshots = manager.list_snapshots()

    return jsonify({
        'success': True,
        'count': len(snapshots),
        'snapshots': snapshots
    }), 200

@bp.route('/maritime-snapshots/<int:snapshot_id>', methods=['GET'])
@error_handler
def get_maritime_snapshot(snapshot_id: int):
    """
    Récupère un snapshot spécifique
    """
    from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

    manager = get_maritime_snapshot_manager()
    snapshot = manager.get_snapshot(snapshot_id)

    if not snapshot:
        raise NotFoundError(f'Snapshot {snapshot_id} not found')

    return jsonify({
        'success': True,
        'snapshot': snapshot
    }), 200

@bp.route('/maritime-snapshots', methods=['POST'])
@error_handler
def create_maritime_snapshot():
    """
    Crée un nouveau snapshot de trafic maritime
    """
    data = request.get_json()
    if not data:
        raise BadRequestError("JSON data required")

    # Valider les données GeoJSON
    geojson_data = data.get('geojson')
    if not geojson_data or geojson_data.get('type') != 'FeatureCollection':
        raise BadRequestError("Valid GeoJSON required")

    name = data.get('name', f"Snapshot - {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
    description = data.get('description', None)
    bbox = data.get('bbox', None)
    source = data.get('source', 'user_upload')

    manager = get_maritime_snapshot_manager()
    result = manager.create_snapshot(geojson_data, name, description, bbox, source)

    if result['success']:
        return jsonify({
            'success': True,
            'snapshot_id': result['snapshot_id'],
            'message': 'Snapshot created successfully'
        }), 201
    else:
        raise InternalServerError(result.get('error', 'Unknown error'))

@bp.route('/maritime-snapshots/<int:snapshot_id>', methods=['DELETE'])
@error_handler
def delete_maritime_snapshot(snapshot_id: int):
    """
    Supprime un snapshot
    """
    from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

    manager = get_maritime_snapshot_manager()
    success = manager.delete_snapshot(snapshot_id)

    if success:
        return jsonify({
            'success': True,
            'message': f'Snapshot {snapshot_id} deleted'
        }), 200
    else:
        raise NotFoundError(f'Snapshot {snapshot_id} not found')

@bp.route('/maritime-snapshots/stats', methods=['GET'])
@error_handler
def get_maritime_snapshots_stats():
    """
    Récupère des statistiques sur les snapshots
    """
    from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

    manager = get_maritime_snapshot_manager()
    stats = manager.get_snapshot_stats()

    return jsonify({
        'success': True,
        'stats': stats
    }), 200

@bp.route('/conflicts/geojson')
@error_handler
def get_conflicts_geojson():
    """Récupère le GeoJSON des conflits géopolitiques récents (ACLED + UCDP)"""
    # Paramètres de requête
    days = request.args.get('days', 7, type=int)
    limit = request.args.get('limit', 200, type=int)

    # Importer le générateur (import différé pour éviter dépendances circulaires)
    try:
        from .geopolitical_geojson import generate_conflict_geojson
        geojson = generate_conflict_geojson(days=days, limit=limit)
        return jsonify(geojson), 200
    except ImportError as e:
        logger.error(f"[ERROR] Import générateur GeoJSON conflits: {e}")
        return jsonify({
            'type': 'FeatureCollection',
            'features': [],
            'error': 'Module GeoJSON conflits non disponible'
        }), 503

@bp.route('/geopolitical-entities')
@error_handler
def get_geopolitical_entities():
    """
    Retourne un GeoJSON des zones d'influence geopolitiques
    (BRICS, OTAN, UE, Ligue Arabe, etc.)
    """
    import json
    import os

    try:
        # Definitions des alliances et leurs pays membres (codes ISO)
        ALLIANCES = {
            'OTAN': {
                'name': 'OTAN (NATO)',
                'color': '#3b82f6',
                'members': ['US', 'CA', 'GB', 'FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE',
                           'PT', 'NO', 'DK', 'TR', 'GR', 'CZ', 'HU', 'RO', 'BG', 'SK',
                           'SI', 'HR', 'AL', 'ME', 'MK', 'LT', 'LV', 'EE', 'IS', 'LU', 'FI', 'SE']
            },
            'BRICS': {
                'name': 'BRICS+',
                'color': '#ef4444',
                'members': ['BR', 'RU', 'IN', 'CN', 'ZA', 'EG', 'ET', 'IR', 'SA', 'AE']
            },
            'UE': {
                'name': 'Union Europeenne',
                'color': '#eab308',
                'members': ['FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE', 'PT', 'GR', 'CZ',
                           'HU', 'RO', 'BG', 'SK', 'SI', 'HR', 'AT', 'IE', 'DK', 'FI',
                           'SE', 'LT', 'LV', 'EE', 'LU', 'MT', 'CY']
            },
            'LIGUE_ARABE': {
                'name': 'Ligue Arabe',
                'color': '#22c55e',
                'members': ['SA', 'AE', 'EG', 'IQ', 'JO', 'KW', 'LB', 'LY', 'MA', 'OM',
                           'QA', 'SD', 'SY', 'TN', 'YE', 'BH', 'DZ', 'DJ', 'MR', 'PS', 'SO', 'KM']
            },
            'UA': {
                'name': 'Union Africaine',
                'color': '#a855f7',
                'members': ['DZ', 'AO', 'BJ', 'BW', 'BF', 'BI', 'CM', 'CV', 'CF', 'TD',
                           'KM', 'CG', 'CD', 'DJ', 'EG', 'GQ', 'ER', 'SZ', 'ET', 'GA',
                           'GM', 'GH', 'GN', 'GW', 'CI', 'KE', 'LS', 'LR', 'LY', 'MG',
                           'MW', 'ML', 'MR', 'MU', 'MA', 'MZ', 'NA', 'NE', 'NG', 'RW',
                           'ST', 'SN', 'SC', 'SL', 'SO', 'ZA', 'SS', 'SD', 'TZ', 'TG',
                           'TN', 'UG', 'ZM', 'ZW']
            },
            'ASEAN': {
                'name': 'ASEAN',
                'color': '#06b6d4',
                'members': ['BN', 'KH', 'ID', 'LA', 'MY', 'MM', 'PH', 'SG', 'TH', 'VN']
            },
            'OCS': {
                'name': 'Organisation de Shanghai',
                'color': '#f97316',
                'members': ['CN', 'RU', 'IN', 'PK', 'KZ', 'KG', 'TJ', 'UZ', 'IR']
            }
        }

        # Charger le GeoJSON des pays
        geojson_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'static', 'data', 'countries_simplified.geojson'
        )

        # Fallback au chemin alternatif
        if not os.path.exists(geojson_path):
            geojson_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                'static', 'data', 'countries_simplified.geojson'
            )

        if not os.path.exists(geojson_path):
            logger.warning(f"[WARN] Fichier GeoJSON non trouve: {geojson_path}")
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': 'Fichier GeoJSON des pays non disponible'
            }), 503

        with open(geojson_path, 'r', encoding='utf-8') as f:
            countries_geojson = json.load(f)

        # Creer un mapping pays -> alliances
        country_alliances = {}
        for alliance_id, alliance_data in ALLIANCES.items():
            for country_code in alliance_data['members']:
                if country_code not in country_alliances:
                    country_alliances[country_code] = []
                country_alliances[country_code].append({
                    'id': alliance_id,
                    'name': alliance_data['name'],
                    'color': alliance_data['color']
                })

        # Enrichir les features avec les infos d'alliance
        enriched_features = []
        for feature in countries_geojson.get('features', []):
            props = feature.get('properties', {})
            country_code = props.get('ISO_A2') or props.get('iso_a2') or props.get('ADM0_A3', '')[:2]

            if country_code in country_alliances:
                alliances = country_alliances[country_code]
                # Utiliser la couleur de la premiere alliance
                primary_alliance = alliances[0]

                enriched_feature = {
                    'type': 'Feature',
                    'geometry': feature['geometry'],
                    'properties': {
                        'name': props.get('NAME') or props.get('name') or props.get('ADMIN', 'Unknown'),
                        'iso_code': country_code,
                        'alliances': alliances,
                        'primary_alliance': primary_alliance['name'],
                        'color': primary_alliance['color'],
                        'health_status': 'stable',  # Pour compatibilite avec le code existant
                        'alliance_count': len(alliances)
                    }
                }
                enriched_features.append(enriched_feature)

        result = {
            'type': 'FeatureCollection',
            'features': enriched_features,
            'metadata': {
                'total_countries': len(enriched_features),
                'alliances': list(ALLIANCES.keys()),
                'generated_at': datetime.utcnow().isoformat()
            }
        }

        logger.info(f"[OK] GeoJSON entites geopolitiques: {len(enriched_features)} pays")
        return jsonify(result), 200

    except Exception as e:
        logger.error(f"[ERROR] Erreur API /geopolitical-entities: {e}", exc_info=True)
        return jsonify({
            'type': 'FeatureCollection',
            'features': [],
            'error': str(e)
        }), 500

def create_geopol_data_blueprint(db_manager, data_service, sdr_scraper=None):
    """
    Crée le blueprint Flask pour les routes Geopol-Data

    CORRECTION: Retourne TOUJOURS un Blueprint, jamais None

    Args:
        db_manager: Instance du DatabaseManager
        data_service: Instance du DataService
        sdr_scraper: Instance du SDRScraper (optionnel)

    Returns:
        Blueprint Flask (JAMAIS None)
    """
    
    # ============================================================
    # CRÉER LE BLUEPRINT
    # ============================================================
    
    bp = Blueprint('geopol_data_api', __name__, url_prefix='/api/geopol')
    
    logger.info("[TOOL] Création blueprint geopol_data_api...")
    
    # ============================================================
    # VALIDATION DES SERVICES
    # ============================================================
    
    if data_service is None:
        logger.error("[ERROR] DataService est None - Routes en mode dégradé")
        # MAIS ON RETOURNE QUAND MÊME LE BLUEPRINT
        
        @bp.route('/health')
        def health_degraded():
            return jsonify({
                'status': 'degraded',
                'error': 'DataService non initialisé'
            }), 503
        
        # [WARN] IMPORTANT: Retourner le blueprint même en mode dégradé
        logger.warning("[WARN] Blueprint créé en mode dégradé (DataService manquant)")
        return bp
    
    # ============================================================
    # ROUTES API STANDARD
    # ============================================================
    
    @bp.route('/country/<country_code>')
    def get_country_data(country_code: str):
        """Récupère les données d'un pays par son code ISO"""
        try:
            logger.info(f"API Request - Country data for {country_code.upper()}")
            
            snapshot = data_service.get_country_snapshot(country_code.upper())
            
            if snapshot:
                return jsonify({
                    'success': True,
                    'snapshot': snapshot.to_dict(include_raw=False)
                }), 200
            else:
                return jsonify({
                    'success': False,
                    'error': f'Aucune donnée disponible pour {country_code.upper()}'
                }), 404
                
        except Exception as e:
            logger.error(f"Erreur API /country/{country_code}: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/countries')
    def get_multiple_countries():
        """Récupère les données de plusieurs pays"""
        try:
            codes_param = request.args.get('codes', '')
            if not codes_param:
                return jsonify({
                    'success': False,
                    'error': 'Paramètre "codes" requis (ex: ?codes=FR,US,DE)'
                }), 400
            
            country_codes = [code.strip().upper() for code in codes_param.split(',')]
            snapshots = data_service.get_multiple_snapshots(country_codes)
            
            result = {
                code: snapshot.to_dict(include_raw=False)
                for code, snapshot in snapshots.items()
            }
            
            return jsonify({
                'success': True,
                'data': result,
                'requested': len(country_codes),
                'found': len(result)
            }), 200
            
        except Exception as e:
            logger.error(f"Erreur API /countries: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/status')
    def get_service_status():
        """Récupère le statut du service Geopol-Data"""
        try:
            status = data_service.get_service_status()
            return jsonify(status), 200
        except Exception as e:
            logger.error(f"Erreur API /status: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/health')
    def health_check():
        """Vérification de santé du module"""
        return jsonify({
            'status': 'ok',
            'module': 'geopol_data',
            'data_service': 'initialized',
            'timestamp': __import__('datetime').datetime.utcnow().isoformat()
        }), 200

    @bp.route('/sdr-receivers')
    def get_sdr_receivers():
        """
        Récupère la liste des récepteurs SDR actifs dans le monde
        Pour surveillance de la santé du réseau SDR global

        Query params:
            force_refresh (bool): Force le rafraîchissement du cache

        Format de retour:
        {
            "success": true,
            "receivers": [
                {
                    "id": "receiver_id",
                    "name": "Station Name",
                    "lat": 48.8566,
                    "lon": 2.3522,
                    "country": "FR",
                    "last_seen": "2025-12-17T10:30:00Z",
                    "status": "active",
                    "frequency_range": "0-30 MHz",
                    "url": "http://..."
                },
                ...
            ],
            "total": 150,
            "cache_info": {...},
            "timestamp": "2025-12-17T10:35:00Z"
        }
        """
        try:
            from datetime import datetime

            # Paramètres
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            # Utiliser le scraper si disponible, sinon fallback
            if sdr_scraper:
                logger.info("📡 Récupération des récepteurs SDR via scraper...")
                receivers = sdr_scraper.get_stations_as_dict(force_refresh=force_refresh)
                cache_info = sdr_scraper.get_cache_info()
                mode = 'scraper'
            else:
                logger.warning("[WARN] SDR scraper non initialisé, utilisation de données de fallback")
                # Import du scraper pour utiliser les données de fallback
                from .connectors.sdr_scraper import SDRScrapers
                temp_scraper = SDRScrapers()
                receivers = temp_scraper.get_stations_as_dict()
                cache_info = temp_scraper.get_cache_info()
                mode = 'fallback'

            return jsonify({
                'success': True,
                'receivers': receivers,
                'total': len(receivers),
                'mode': mode,
                'cache_info': cache_info,
                'timestamp': datetime.utcnow().isoformat() + 'Z'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur API /sdr-receivers: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e),
                'receivers': []
            }), 500

    # ============================================================
    # ROUTES TEMPLATES
    # ============================================================
    
    @bp.route('/map')
    def geopol_map_page():
        """Page HTML interactive de la carte géopolitique"""
        try:
            return render_template('geopol_data_map.html')
        except Exception as e:
            logger.error(f"Erreur chargement template: {e}")
            # Fallback HTML simple
            return '''
            <!DOCTYPE html>
            <html>
            <head>
                <title>Carte Géopolitique - GEOPOL</title>
                <style>
                    body { font-family: Arial, sans-serif; padding: 2rem; background: #1e293b; color: #e2e8f0; }
                    .container { max-width: 800px; margin: 0 auto; }
                    h1 { color: #f59e0b; }
                    .api-links { display: flex; gap: 1rem; margin: 2rem 0; }
                    .api-link { padding: 1rem; background: #3b82f6; color: white; text-decoration: none; border-radius: 5px; }
                    .api-link:hover { background: #2563eb; }
                </style>
            </head>
            <body>
                <div class="container">
                    <h1>[GLOBAL] Carte Géopolitique</h1>
                    <p>Le module de carte est en cours de chargement. Vous pouvez utiliser l'API en attendant :</p>
                    
                    <div class="api-links">
                        <a href="/api/geopol/country/FR" class="api-link">Données France</a>
                        <a href="/api/geopol/status" class="api-link">Statut du service</a>
                        <a href="/api/geopol/health" class="api-link">Santé du module</a>
                    </div>
                    
                    <h2>Endpoints disponibles :</h2>
                    <ul>
                        <li><code>GET /api/geopol/country/&lt;code&gt;</code> - Données d'un pays</li>
                        <li><code>GET /api/geopol/countries?codes=FR,US,DE</code> - Données multiples</li>
                        <li><code>GET /api/geopol/status</code> - Statut du service</li>
                        <li><code>GET /api/geopol/health</code> - Santé du module</li>
                    </ul>
                </div>
            </body>
            </html>
            ''', 200

    @bp.route('/osome-test')
    def osome_test_page():
        """Page de test API OSoME"""
        try:
            return render_template('osome_test.html')
        except Exception as e:
            logger.error(f"Erreur chargement test OSoME: {e}")
            return f'<html><body><h1>Erreur: {str(e)}</h1></body></html>', 500

    @bp.route('/osome-dashboard')
    def osome_dashboard_page():
        """Page HTML dashboard OSoME - Visualisations Relationnel & Influence"""
        try:
            return render_template('osome_dashboard.html')
        except Exception as e:
            logger.error(f"Erreur chargement dashboard OSoME: {e}")
            return f'''
            <!DOCTYPE html>
            <html>
            <head>
                <title>OSoME Dashboard - GEOPOL</title>
                <style>
                    body {{ font-family: Arial, sans-serif; padding: 2rem; background: #0f172a; color: #e2e8f0; }}
                    .container {{ max-width: 800px; margin: 0 auto; }}
                    h1 {{ color: #8b5cf6; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <h1>🕸 OSoME Dashboard</h1>
                    <p>Erreur de chargement du template : {str(e)}</p>
                    <p>Veuillez vérifier que le fichier osome_dashboard.html est présent dans le dossier templates/</p>
                </div>
            </body>
            </html>
            ''', 500

    # ============================================================
    # ROUTES UTILITAIRES
    # ============================================================
    
    @bp.route('/cache/stats')
    def get_cache_stats():
        """Récupère les statistiques du cache"""
        try:
            stats = data_service.get_cache_stats()
            return jsonify(stats), 200
        except Exception as e:
            logger.error(f"Erreur API /cache/stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500
    
    @bp.route('/cache/clear', methods=['POST'])
    def clear_cache():
        """Vide le cache du service"""
        try:
            data_service.clear_cache()
            return jsonify({
                'success': True,
                'message': 'Cache vidé avec succès'
            }), 200
        except Exception as e:
            logger.error(f"Erreur API /cache/clear: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================
    # ROUTES OVERLAYS
    # ============================================================

    @bp.route('/air-traffic/geojson') # New route for air traffic
    def get_air_traffic_geojson():
        """
        Récupère le GeoJSON du trafic aérien mondial.
        """
        try:
            air_traffic_layer_data = create_air_traffic_overlay_layer()
            geojson = air_traffic_layer_data['data_source']() # Call the lambda to get data
            return jsonify(geojson), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur API /air-traffic/geojson: {e}", exc_info=True)
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': str(e)
            }), 500

    @bp.route('/maritime-traffic/geojson')  # New route for maritime traffic
    def get_maritime_traffic_geojson():
        """
        Récupère le GeoJSON du trafic maritime mondial.

        Parameters:
            bbox (optional): Bounding box au format min_lat,max_lat,min_lon,max_lon
            snapshot_id (optional): ID d'un snapshot à charger
        """
        try:
            # Get optional parameters
            bbox = request.args.get('bbox', None)
            snapshot_id = request.args.get('snapshot_id', None, type=int)

            maritime_traffic_layer_data = create_maritime_traffic_overlay_layer()

            # Si un snapshot_id est fourni, charger depuis le snapshot
            if snapshot_id:
                geojson = maritime_traffic_layer_data['data_source'](bbox, snapshot_id)
            else:
                geojson = maritime_traffic_layer_data['data_source'](bbox)  # Call the lambda to get data

            return jsonify(geojson), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur API /maritime-traffic/geojson: {e}", exc_info=True)
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': str(e)
            }), 500

    # ============================================================
    # ROUTES MARITIME SNAPSHOTS
    # ============================================================

    @bp.route('/maritime-snapshots', methods=['GET'])
    def list_maritime_snapshots():
        """
        Liste tous les snapshots de trafic maritime
        """
        try:
            from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

            manager = get_maritime_snapshot_manager()
            snapshots = manager.list_snapshots()

            return jsonify({
                'success': True,
                'count': len(snapshots),
                'snapshots': snapshots
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur API /maritime-snapshots: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/maritime-snapshots/<int:snapshot_id>', methods=['GET'])
    def get_maritime_snapshot(snapshot_id: int):
        """
        Récupère un snapshot spécifique
        """
        try:
            from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

            manager = get_maritime_snapshot_manager()
            snapshot = manager.get_snapshot(snapshot_id)

            if not snapshot:
                return jsonify({
                    'success': False,
                    'error': f'Snapshot {snapshot_id} non trouvé'
                }), 404

            return jsonify({
                'success': True,
                'snapshot': snapshot
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur API /maritime-snapshots/{snapshot_id}: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/maritime-snapshots', methods=['POST'])
    def create_maritime_snapshot():
        """
        Crée un nouveau snapshot de trafic maritime
        """
        try:
            from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

            data = request.get_json()
            if not data:
                return jsonify({
                    'success': False,
                    'error': 'Données JSON requises'
                }), 400

            # Valider les données GeoJSON
            geojson_data = data.get('geojson')
            if not geojson_data or geojson_data.get('type') != 'FeatureCollection':
                return jsonify({
                    'success': False,
                    'error': 'GeoJSON valide requis'
                }), 400

            name = data.get('name', f"Snapshot - {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
            description = data.get('description', None)
            bbox = data.get('bbox', None)
            source = data.get('source', 'user_upload')

            manager = get_maritime_snapshot_manager()
            result = manager.create_snapshot(geojson_data, name, description, bbox, source)

            if result['success']:
                return jsonify({
                    'success': True,
                    'snapshot_id': result['snapshot_id'],
                    'message': 'Snapshot créé avec succès'
                }), 201
            else:
                return jsonify({
                    'success': False,
                    'error': result.get('error', 'Erreur inconnue')
                }), 500
        except Exception as e:
            logger.error(f"[ERROR] Erreur API POST /maritime-snapshots: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/maritime-snapshots/<int:snapshot_id>', methods=['DELETE'])
    def delete_maritime_snapshot(snapshot_id: int):
        """
        Supprime un snapshot
        """
        try:
            from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

            manager = get_maritime_snapshot_manager()
            success = manager.delete_snapshot(snapshot_id)

            if success:
                return jsonify({
                    'success': True,
                    'message': f'Snapshot {snapshot_id} supprimé'
                }), 200
            else:
                return jsonify({
                    'success': False,
                    'error': f'Snapshot {snapshot_id} non trouvé'
                }), 404
        except Exception as e:
            logger.error(f"[ERROR] Erreur API DELETE /maritime-snapshots/{snapshot_id}: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/maritime-snapshots/stats', methods=['GET'])
    def get_maritime_snapshots_stats():
        """
        Récupère des statistiques sur les snapshots
        """
        try:
            from .overlays.maritime_snapshot_manager import get_maritime_snapshot_manager

            manager = get_maritime_snapshot_manager()
            stats = manager.get_snapshot_stats()

            return jsonify({
                'success': True,
                'stats': stats
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur API /maritime-snapshots/stats: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/conflicts/geojson')
    def get_conflicts_geojson():
        """Récupère le GeoJSON des conflits géopolitiques récents (ACLED + UCDP)"""
        try:
            # Paramètres de requête
            days = request.args.get('days', 7, type=int)
            limit = request.args.get('limit', 200, type=int)

            # Importer le générateur (import différé pour éviter dépendances circulaires)
            try:
                from .geopolitical_geojson import generate_conflict_geojson
                geojson = generate_conflict_geojson(days=days, limit=limit)
                return jsonify(geojson), 200
            except ImportError as e:
                logger.error(f"[ERROR] Import générateur GeoJSON conflits: {e}")
                return jsonify({
                    'type': 'FeatureCollection',
                    'features': [],
                    'error': 'Module GeoJSON conflits non disponible'
                }), 503

        except Exception as e:
            logger.error(f"[ERROR] Erreur API /conflicts/geojson: {e}")
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': str(e)
            }), 500

    # ============================================================
    # ROUTE ENTITES GEOPOLITIQUES (Zones d'influence)
    # ============================================================

    @bp.route('/geopolitical-entities')
    def get_geopolitical_entities():
        """
        Retourne un GeoJSON des zones d'influence geopolitiques
        (BRICS, OTAN, UE, Ligue Arabe, etc.)
        """
        import json
        import os

        try:
            # Definitions des alliances et leurs pays membres (codes ISO)
            ALLIANCES = {
                'OTAN': {
                    'name': 'OTAN (NATO)',
                    'color': '#3b82f6',
                    'members': ['US', 'CA', 'GB', 'FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE',
                               'PT', 'NO', 'DK', 'TR', 'GR', 'CZ', 'HU', 'RO', 'BG', 'SK',
                               'SI', 'HR', 'AL', 'ME', 'MK', 'LT', 'LV', 'EE', 'IS', 'LU', 'FI', 'SE']
                },
                'BRICS': {
                    'name': 'BRICS+',
                    'color': '#ef4444',
                    'members': ['BR', 'RU', 'IN', 'CN', 'ZA', 'EG', 'ET', 'IR', 'SA', 'AE']
                },
                'UE': {
                    'name': 'Union Europeenne',
                    'color': '#eab308',
                    'members': ['FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE', 'PT', 'GR', 'CZ',
                               'HU', 'RO', 'BG', 'SK', 'SI', 'HR', 'AT', 'IE', 'DK', 'FI',
                               'SE', 'LT', 'LV', 'EE', 'LU', 'MT', 'CY']
                },
                'LIGUE_ARABE': {
                    'name': 'Ligue Arabe',
                    'color': '#22c55e',
                    'members': ['SA', 'AE', 'EG', 'IQ', 'JO', 'KW', 'LB', 'LY', 'MA', 'OM',
                               'QA', 'SD', 'SY', 'TN', 'YE', 'BH', 'DZ', 'DJ', 'MR', 'PS', 'SO', 'KM']
                },
                'UA': {
                    'name': 'Union Africaine',
                    'color': '#a855f7',
                    'members': ['DZ', 'AO', 'BJ', 'BW', 'BF', 'BI', 'CM', 'CV', 'CF', 'TD',
                               'KM', 'CG', 'CD', 'DJ', 'EG', 'GQ', 'ER', 'SZ', 'ET', 'GA',
                               'GM', 'GH', 'GN', 'GW', 'CI', 'KE', 'LS', 'LR', 'LY', 'MG',
                               'MW', 'ML', 'MR', 'MU', 'MA', 'MZ', 'NA', 'NE', 'NG', 'RW',
                               'ST', 'SN', 'SC', 'SL', 'SO', 'ZA', 'SS', 'SD', 'TZ', 'TG',
                               'TN', 'UG', 'ZM', 'ZW']
                },
                'ASEAN': {
                    'name': 'ASEAN',
                    'color': '#06b6d4',
                    'members': ['BN', 'KH', 'ID', 'LA', 'MY', 'MM', 'PH', 'SG', 'TH', 'VN']
                },
                'OCS': {
                    'name': 'Organisation de Shanghai',
                    'color': '#f97316',
                    'members': ['CN', 'RU', 'IN', 'PK', 'KZ', 'KG', 'TJ', 'UZ', 'IR']
                }
            }

            # Charger le GeoJSON des pays
            geojson_path = os.path.join(
                os.path.dirname(os.path.dirname(__file__)),
                'static', 'data', 'countries_simplified.geojson'
            )

            # Fallback au chemin alternatif
            if not os.path.exists(geojson_path):
                geojson_path = os.path.join(
                    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                    'static', 'data', 'countries_simplified.geojson'
                )

            if not os.path.exists(geojson_path):
                logger.warning(f"[WARN] Fichier GeoJSON non trouve: {geojson_path}")
                return jsonify({
                    'type': 'FeatureCollection',
                    'features': [],
                    'error': 'Fichier GeoJSON des pays non disponible'
                }), 503

            with open(geojson_path, 'r', encoding='utf-8') as f:
                countries_geojson = json.load(f)

            # Creer un mapping pays -> alliances
            country_alliances = {}
            for alliance_id, alliance_data in ALLIANCES.items():
                for country_code in alliance_data['members']:
                    if country_code not in country_alliances:
                        country_alliances[country_code] = []
                    country_alliances[country_code].append({
                        'id': alliance_id,
                        'name': alliance_data['name'],
                        'color': alliance_data['color']
                    })

            # Enrichir les features avec les infos d'alliance
            enriched_features = []
            for feature in countries_geojson.get('features', []):
                props = feature.get('properties', {})
                country_code = props.get('ISO_A2') or props.get('iso_a2') or props.get('ADM0_A3', '')[:2]

                if country_code in country_alliances:
                    alliances = country_alliances[country_code]
                    # Utiliser la couleur de la premiere alliance
                    primary_alliance = alliances[0]

                    enriched_feature = {
                        'type': 'Feature',
                        'geometry': feature['geometry'],
                        'properties': {
                            'name': props.get('NAME') or props.get('name') or props.get('ADMIN', 'Unknown'),
                            'iso_code': country_code,
                            'alliances': alliances,
                            'primary_alliance': primary_alliance['name'],
                            'color': primary_alliance['color'],
                            'health_status': 'stable',  # Pour compatibilite avec le code existant
                            'alliance_count': len(alliances)
                        }
                    }
                    enriched_features.append(enriched_feature)

            result = {
                'type': 'FeatureCollection',
                'features': enriched_features,
                'metadata': {
                    'total_countries': len(enriched_features),
                    'alliances': list(ALLIANCES.keys()),
                    'generated_at': __import__('datetime').datetime.utcnow().isoformat()
                }
            }

            logger.info(f"[OK] GeoJSON entites geopolitiques: {len(enriched_features)} pays")
            return jsonify(result), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur API /geopolitical-entities: {e}", exc_info=True)
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': str(e)
            }), 500

    # ============================================================
    # RETOUR DU BLUEPRINT (CRITIQUE)
    # ============================================================

    logger.info(f"[OK] Blueprint '{bp.name}' cree avec succes")

    # [WARN] LIGNE CRITIQUE: TOUJOURS retourner le blueprint
    return bp  # <- VERIFIER QUE CETTE LIGNE EST BIEN LA


# ============================================================
# FONCTION D'ENREGISTREMENT DES ROUTES MÉTÉO (OPTIONNEL)
# ============================================================

def register_weather_routes(bp, data_service):
    """
    Enregistre les routes météo sur le blueprint existant
    (Voir artifact weather_routes pour l'implémentation complète)
    """
    logger.info("🌦 Enregistrement routes météo...")
    
    try:
        from .connectors.open_meteo import OpenMeteoConnector
        from .overlays.weather_overlay import WeatherOverlay
        
        # Initialiser les services météo
        weather_connector = OpenMeteoConnector()
        weather_overlay = WeatherOverlay()
        
        # Route de test simple
        @bp.route('/weather/test')
        def test_weather():
            try:
                is_connected = weather_connector.test_connection()
                return jsonify({
                    'success': True,
                    'status': 'connected' if is_connected else 'disconnected'
                }), 200
            except Exception as e:
                return jsonify({
                    'success': False,
                    'error': str(e)
                }), 500
        
        logger.info("[OK] Routes météo enregistrées")
        
    except ImportError as e:
        logger.warning(f"[WARN] Module météo non disponible: {e}")
    except Exception as e:
        logger.error(f"[ERROR] Erreur enregistrement routes météo: {e}")


# ============================================================
# VALIDATION AU CHARGEMENT DU MODULE
# ============================================================

logger.info("[OK] Module routes.py chargé")