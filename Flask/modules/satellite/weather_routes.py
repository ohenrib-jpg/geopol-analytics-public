"""
Weather Routes - Routes API /api/weather pour les couches météo sur la carte

Fournit les endpoints attendus par weather_layers.js et weather_control_panel.js :
- GET /api/weather/layers/config   -> configuration des couches (visible, opacity, etc.)
- GET /api/weather/layers?types=   -> donnees meteo en points geo par type de couche
- GET /api/weather/layer/<id>      -> donnees GeoJSON pour une couche specifique
- GET /api/weather/health          -> sante du service

Utilise MeteoIntegration (OpenMeteo, sans cle API requise).
Couches disponibles : temperature, wind, pressure, humidity, cloud_cover, precipitation, air_quality
"""

import logging
import urllib.request
import json as _json
import time
from flask import Blueprint, jsonify, request
from datetime import datetime

logger = logging.getLogger(__name__)

# Cache simple pour les données météo (TTL 3 min)
_weather_cache = {}
_WEATHER_CACHE_TTL = 180  # secondes


def _get_cached(key):
    """Récupère une valeur du cache si elle est encore valide."""
    entry = _weather_cache.get(key)
    if entry and (time.time() - entry['ts']) < _WEATHER_CACHE_TTL:
        return entry['data']
    return None


def _set_cached(key, data):
    """Stocke une valeur dans le cache avec timestamp."""
    _weather_cache[key] = {'data': data, 'ts': time.time()}


# Stations meteo mondiales — equilibrees par continent (~8 par region)
WEATHER_CAPITALS = [
    # Europe (8)
    ('FR', 48.8566,   2.3522,  'Paris'),
    ('GB', 51.5074,  -0.1278,  'Londres'),
    ('DE', 52.5200,   13.4050, 'Berlin'),
    ('ES', 40.4168,  -3.7038,  'Madrid'),
    ('IT', 41.9028,   12.4964, 'Rome'),
    ('PL', 52.2297,   21.0122, 'Varsovie'),
    ('NO', 59.9139,   10.7522, 'Oslo'),
    ('GR', 37.9838,   23.7275, 'Athenes'),
    # Amerique du Nord (5)
    ('US', 38.9072,  -77.0369, 'Washington'),
    ('CA', 45.4215,  -75.6919, 'Ottawa'),
    ('MX', 19.4326,  -99.1332, 'Mexico'),
    ('US-W', 34.0522, -118.2437,'Los Angeles'),
    ('US-C', 41.8781, -87.6298, 'Chicago'),
    # Amerique du Sud (5)
    ('BR', -15.7942, -47.8822, 'Brasilia'),
    ('AR', -34.6037, -58.3816, 'Buenos Aires'),
    ('CO',   4.7110, -74.0721, 'Bogota'),
    ('CL', -33.4489, -70.6693, 'Santiago'),
    ('PE', -12.0464, -77.0428, 'Lima'),
    # Afrique (8)
    ('ZA', -25.7479,  28.2293, 'Pretoria'),
    ('NG',  9.0579,    7.4951, 'Abuja'),
    ('EG', 30.0444,   31.2357, 'Le Caire'),
    ('KE', -1.2921,   36.8219, 'Nairobi'),
    ('ET',  9.0250,   38.7469, 'Addis-Abeba'),
    ('MA', 33.9716,  -6.8498,  'Rabat'),
    ('SN', 14.7167,  -17.4677, 'Dakar'),
    ('CD', -4.4419,   15.2663, 'Kinshasa'),
    # Moyen-Orient (5)
    ('TR', 39.9334,   32.8597, 'Ankara'),
    ('SA', 24.7136,   46.6753, 'Riyad'),
    ('AE', 25.2048,   55.2708, 'Dubai'),
    ('IR', 35.6892,   51.3890, 'Teheran'),
    ('IL', 31.7683,   35.2137, 'Jerusalem'),
    # Asie (8)
    ('CN', 39.9042,  116.4074, 'Pekin'),
    ('JP', 35.6762,  139.6503, 'Tokyo'),
    ('IN', 28.6139,   77.2090, 'New Delhi'),
    ('RU', 55.7558,   37.6173, 'Moscou'),
    ('KR', 37.5665,  126.9780, 'Seoul'),
    ('TH', 13.7563,  100.5018, 'Bangkok'),
    ('ID', -6.2088,  106.8456, 'Jakarta'),
    ('PK', 33.6844,   73.0479, 'Islamabad'),
    # Oceanie (3)
    ('AU', -35.2809, 149.1300, 'Canberra'),
    ('NZ', -41.2866, 174.7756, 'Wellington'),
    ('FJ', -18.1416, 178.4419, 'Suva'),
]

# Configuration statique des couches
LAYER_CONFIG = {
    'temperature': {
        'id': 'temperature',
        'name': 'Temperature',
        'description': 'Temperature actuelle (C)',
        'visible': False,
        'opacity': 0.6,
        'unit': 'C',
    },
    'wind': {
        'id': 'wind',
        'name': 'Vent',
        'description': 'Vitesse du vent (km/h)',
        'visible': False,
        'opacity': 0.6,
        'unit': 'km/h',
    },
    'pressure': {
        'id': 'pressure',
        'name': 'Pression atmospherique',
        'description': 'Pression au niveau de la mer (hPa)',
        'visible': False,
        'opacity': 0.6,
        'unit': 'hPa',
    },
    'humidity': {
        'id': 'humidity',
        'name': 'Humidite',
        'description': 'Humidite relative (%)',
        'visible': False,
        'opacity': 0.6,
        'unit': '%',
    },
    'cloud_cover': {
        'id': 'cloud_cover',
        'name': 'Couverture nuageuse',
        'description': 'Couverture nuageuse totale (%)',
        'visible': False,
        'opacity': 0.6,
        'unit': '%',
    },
    'precipitation': {
        'id': 'precipitation',
        'name': 'Precipitations',
        'description': 'Precipitations actuelles (mm)',
        'visible': False,
        'opacity': 0.6,
        'unit': 'mm',
    },
    'air_quality': {
        'id': 'air_quality',
        'name': "Qualite de l'air",
        'description': 'Indice Qualite Air Europeen (AQI, 0-100+)',
        'visible': False,
        'opacity': 0.7,
        'unit': 'AQI',
    },
}

# Seuils couleur pour l'indice AQI europeen
_AQI_THRESHOLDS = [
    (20,  '#00e400', 'Excellent'),
    (40,  '#50f050', 'Bon'),
    (60,  '#ffff00', 'Modere'),
    (80,  '#ff7e00', 'Mauvais'),
    (100, '#ff0000', 'Tres mauvais'),
]


def _aqi_color(aqi: float) -> str:
    for threshold, color, _ in _AQI_THRESHOLDS:
        if aqi <= threshold:
            return color
    return '#8f3f97'  # Extremement mauvais


def _fetch_aqi(lat: float, lon: float):
    """Appelle l'API OpenMeteo Air Quality et retourne l'AQI europeen actuel."""
    try:
        url = (
            f"https://air-quality-api.open-meteo.com/v1/air-quality"
            f"?latitude={lat:.4f}&longitude={lon:.4f}"
            f"&current=european_aqi"
        )
        req = urllib.request.Request(url, headers={'User-Agent': 'GeoPolAQI/1.0'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = _json.loads(resp.read().decode('utf-8'))
            return data.get('current', {}).get('european_aqi')
    except Exception as e:
        logger.debug(f"[AQI] Fetch failed for ({lat}, {lon}): {e}")
        return None


def _temperature_color(temp: float) -> str:
    if temp < 0:   return '#0000ff'
    if temp < 10:  return '#00bfff'
    if temp < 20:  return '#00ff00'
    if temp < 30:  return '#ffff00'
    if temp < 35:  return '#ffa500'
    return '#ff0000'


def _wind_color(speed: float) -> str:
    if speed < 10:  return '#90EE90'
    if speed < 20:  return '#FFFF00'
    if speed < 40:  return '#FFA500'
    if speed < 60:  return '#FF4500'
    return '#FF0000'


def _pressure_color(hpa: float) -> str:
    """Couleur selon la pression atmospherique (hPa)."""
    if hpa < 990:   return '#8B00FF'   # Tres basse (depression profonde)
    if hpa < 1000:  return '#4169E1'   # Basse (depression)
    if hpa < 1010:  return '#00BFFF'   # Legerement basse
    if hpa < 1020:  return '#00FF00'   # Normale
    if hpa < 1030:  return '#FFD700'   # Haute (anticyclone)
    return '#FF4500'                    # Tres haute (anticyclone puissant)


def _humidity_color(pct: float) -> str:
    """Couleur selon l'humidite relative (%)."""
    if pct < 20:   return '#FF4500'    # Tres sec
    if pct < 40:   return '#FFA500'    # Sec
    if pct < 60:   return '#FFD700'    # Confortable
    if pct < 80:   return '#00BFFF'    # Humide
    return '#4169E1'                    # Tres humide


def _cloud_color(pct: float) -> str:
    """Couleur selon la couverture nuageuse (%)."""
    if pct < 10:   return '#FFD700'    # Ciel degage
    if pct < 30:   return '#87CEEB'    # Peu nuageux
    if pct < 60:   return '#B0C4DE'    # Partiellement couvert
    if pct < 85:   return '#778899'    # Tres nuageux
    return '#4A4A4A'                    # Couvert


def _precipitation_color(mm: float) -> str:
    """Couleur selon les precipitations (mm)."""
    if mm <= 0:    return '#90EE90'     # Sec
    if mm < 1:     return '#87CEEB'     # Faible
    if mm < 5:     return '#4169E1'     # Modere
    if mm < 15:    return '#FF8C00'     # Fort
    return '#FF0000'                    # Tres fort


# Mapping layer_id -> (cle dans data['current'], fonction couleur, unite)
_CURRENT_FIELD_MAP = {
    'temperature':   ('temperature_2m',       _temperature_color,   'C'),
    'wind':          ('wind_speed_10m',        _wind_color,          'km/h'),
    'pressure':      ('pressure_msl',          _pressure_color,      'hPa'),
    'humidity':      ('relative_humidity_2m',  _humidity_color,      '%'),
    'cloud_cover':   ('cloud_cover',           _cloud_color,         '%'),
    'precipitation': ('precipitation',         _precipitation_color, 'mm'),
}


def _extract_value(data: dict, layer_id: str):
    """Extrait valeur, couleur et unite depuis la reponse OpenMeteo pour une couche donnee.

    Utilise d'abord data['current'] (API moderne), puis fallback sur
    data['current_weather'] (API legacy) pour temperature et vent.

    Returns:
        (value, color, unit) ou (None, '#888888', '') si non disponible
    """
    if layer_id not in _CURRENT_FIELD_MAP:
        return None, '#888888', ''

    field_key, color_fn, unit = _CURRENT_FIELD_MAP[layer_id]

    # Essayer d'abord le bloc 'current' (API moderne)
    current = (data or {}).get('current', {})
    value = current.get(field_key)

    # Fallback sur 'current_weather' (API legacy) pour temp et vent
    if value is None:
        cw = (data or {}).get('current_weather', {})
        if layer_id == 'temperature':
            value = cw.get('temperature')
        elif layer_id == 'wind':
            value = cw.get('windspeed')

    if value is None:
        return None, '#888888', ''

    return value, color_fn(value), unit


def create_weather_blueprint(meteo_integration) -> Blueprint:
    """
    Cree le blueprint /api/weather utilise par geopol_map.js.

    Args:
        meteo_integration: Instance de MeteoIntegration (modules/satellite)
    """
    bp = Blueprint('weather_api', __name__, url_prefix='/api/weather')

    # ------------------------------------------------------------------
    # GET /api/weather/layers/config
    # ------------------------------------------------------------------
    @bp.route('/layers/config')
    def get_layers_config():
        return jsonify({
            'success': True,
            'layers': LAYER_CONFIG,
        })

    # ------------------------------------------------------------------
    # GET /api/weather/layers?types=temperature,wind,...
    # ------------------------------------------------------------------
    @bp.route('/layers')
    def get_layers():
        types_param = request.args.get('types', 'temperature')
        requested_types = [t.strip() for t in types_param.split(',') if t.strip()]

        result_layers = {t: {'points': [], 'config': LAYER_CONFIG.get(t, {})}
                         for t in requested_types if t in LAYER_CONFIG}

        # Separer les types qui utilisent meteo_integration de ceux qui utilisent l'API AQI
        forecast_types = [t for t in result_layers if t != 'air_quality']
        wants_aqi = 'air_quality' in result_layers

        for country_code, lat, lon, name in WEATHER_CAPITALS:
            # Appel unique a meteo_integration pour toutes les couches forecast
            if forecast_types:
                try:
                    cache_key = f"weather_{country_code}"
                    now = time.time()
                    cached = _weather_cache.get(cache_key)
                    if cached and (now - cached['ts']) < _WEATHER_CACHE_TTL:
                        data = cached['data']
                    else:
                        data = meteo_integration.get_current_weather(lat, lon)
                        _weather_cache[cache_key] = {'data': data, 'ts': now}
                    for lt in forecast_types:
                        value, color, unit = _extract_value(data, lt)
                        if value is not None:
                            result_layers[lt]['points'].append({
                                'lat':   lat,
                                'lng':   lon,
                                'value': round(value, 1) if isinstance(value, float) else value,
                                'color': color,
                                'label': f"{name}: {value:.1f} {unit}" if isinstance(value, float) else f"{name}: {value} {unit}",
                            })
                except Exception as e:
                    logger.warning(f"[WEATHER] Donnees manquantes pour {country_code}: {e}")

            # Appel separe a l'API Air Quality
            if wants_aqi:
                try:
                    aqi = _fetch_aqi(lat, lon)
                    if aqi is not None:
                        result_layers['air_quality']['points'].append({
                            'lat':   lat,
                            'lng':   lon,
                            'value': aqi,
                            'color': _aqi_color(aqi),
                            'label': f"{name}: AQI {aqi:.0f}",
                        })
                except Exception as e:
                    logger.warning(f"[WEATHER] AQI manquant pour {country_code}: {e}")

        return jsonify({
            'success': True,
            'countries_count': len(WEATHER_CAPITALS),
            'layers': result_layers,
            'timestamp': datetime.utcnow().isoformat(),
        })

    # ------------------------------------------------------------------
    # GET /api/weather/layer/<layer_id>
    # Retourne: GeoJSON FeatureCollection
    # ------------------------------------------------------------------
    @bp.route('/layer/<layer_id>')
    def get_layer(layer_id):
        if layer_id not in LAYER_CONFIG:
            return jsonify({'success': False, 'error': f'Couche inconnue: {layer_id}'}), 404

        features = []

        for country_code, lat, lon, name in WEATHER_CAPITALS:
            try:
                if layer_id == 'air_quality':
                    value = _fetch_aqi(lat, lon)
                    color = _aqi_color(value) if value is not None else '#888888'
                    unit = 'AQI'
                else:
                    data = meteo_integration.get_current_weather(lat, lon)
                    value, color, unit = _extract_value(data, layer_id)

                if value is None:
                    continue

                features.append({
                    'type': 'Feature',
                    'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                    'properties': {
                        'country': country_code,
                        'country_code': country_code,
                        'name': name,
                        'value': round(value, 1) if isinstance(value, float) else value,
                        'unit': unit,
                        'color': color,
                        'layer': layer_id,
                        'timestamp': datetime.utcnow().isoformat(),
                    },
                })

            except Exception as e:
                logger.warning(f"[WEATHER] Layer {layer_id} - erreur {country_code}: {e}")

        return jsonify({
            'success': True,
            'layer_id': layer_id,
            'layer_config': LAYER_CONFIG.get(layer_id, {}),
            'geojson': {
                'type': 'FeatureCollection',
                'features': features,
            },
            'count': len(features),
            'timestamp': datetime.utcnow().isoformat(),
        })

    # ------------------------------------------------------------------
    # GET /api/weather/health
    # ------------------------------------------------------------------
    @bp.route('/health')
    def weather_health():
        try:
            h = meteo_integration.health_check()
            return jsonify({
                'success': True,
                'service': 'OpenMeteo',
                'status': h.get('status', 'unknown'),
                'details': h,
            })
        except Exception as e:
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    # ------------------------------------------------------------------
    # GET /api/weather/stations
    # Retourne TOUTES les métriques pour TOUTES les capitales en un seul appel
    # ------------------------------------------------------------------
    @bp.route('/stations')
    def get_weather_stations():
        """Endpoint optimisé — Redis-first (Celery), fallback in-memory, puis live."""
        # 1. Redis (Celery pré-calcule toutes les 15 min) + tier-2 SQLite fallback
        from Flask.utils.redis_cache import redis_get as _rc_get
        _cached_stations = _rc_get('map:weather:stations')
        if _cached_stations:
            return jsonify(_cached_stations)

        # 2. Cache in-memory (3 min)
        cache_key = 'weather_stations_all'
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        # 3. Live (gunicorn fallback — ne devrait arriver qu'au tout premier appel)
        stations = []
        timestamp = datetime.utcnow().isoformat()

        for country_code, lat, lon, name in WEATHER_CAPITALS:
            station = {
                'country_code': country_code,
                'name': name,
                'lat': lat,
                'lon': lon,
                'metrics': {},
                'timestamp': timestamp,
            }

            try:
                data = meteo_integration.get_current_weather(lat, lon)
                current = (data or {}).get('current', {})

                for layer_id, (field_key, color_fn, unit) in _CURRENT_FIELD_MAP.items():
                    value = current.get(field_key)
                    if value is not None:
                        station['metrics'][layer_id] = {
                            'value': round(value, 1) if isinstance(value, float) else value,
                            'unit': unit,
                            'color': color_fn(value),
                        }

            except Exception as e:
                logger.warning(f"[WEATHER] Station {country_code}: {e}")
                station['error'] = f'erreur interne ({e.__class__.__name__})'

            stations.append(station)

        result = {
            'success': True,
            'stations': stations,
            'count': len(stations),
            'timestamp': timestamp,
        }
        _set_cached(cache_key, result)
        return jsonify(result)

    # ------------------------------------------------------------------
    # GET /api/weather/wind-grid
    # Retourne la grille vent U/V pour leaflet-velocity (cache Redis only)
    # ------------------------------------------------------------------
    @bp.route('/wind-grid')
    def get_wind_grid():
        """Grille vent U/V — Redis only (Celery toutes les 30 min) + tier-2 fallback."""
        from Flask.utils.redis_cache import redis_get as _rc_get
        _cached_wind = _rc_get('map:wind:grid')
        if _cached_wind:
            return jsonify(_cached_wind)

        return jsonify({
            'success': False,
            'error': 'Wind grid not yet cached — Celery task pending',
            'data': [],
        }), 202

    # ------------------------------------------------------------------
    # GET /api/weather/cloud-grid
    # Retourne la grille couverture nuageuse pour animation (cache Redis only)
    # ------------------------------------------------------------------
    @bp.route('/cloud-grid')
    def get_cloud_grid():
        """Grille cloud_cover mondiale — Redis only (Celery toutes les 1h) + tier-2 fallback."""
        from Flask.utils.redis_cache import redis_get as _rc_get
        _cached_clouds = _rc_get('map:clouds:grid')
        if _cached_clouds:
            return jsonify(_cached_clouds)

        return jsonify({
            'success': False,
            'error': 'Cloud grid not yet cached — Celery task pending',
        }), 202

    return bp
