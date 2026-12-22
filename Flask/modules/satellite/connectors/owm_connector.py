"""
OpenWeatherMap Connector — Données météo stations via OWM free tier.

API : https://api.openweathermap.org/data/2.5/weather
Quota free : 60 req/min, 1M/mois (sans CB)
Auth : API key gratuite

Données enrichies vs Open-Meteo :
- feels_like (température ressentie)
- wind gust (rafales)
- visibility (0-10 km)
- rain/snow 1h
- ground_level pressure
- weather description + icon
"""

import logging
import time
import os

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://api.openweathermap.org/data/2.5/weather"

# Mapping OWM → même schema que weather_routes._CURRENT_FIELD_MAP
# pour compatibilité transparente avec le frontend existant


def _temperature_color(t):
    if t <= 0: return '#0000ff'
    if t <= 10: return '#00bfff'
    if t <= 20: return '#00ff00'
    if t <= 30: return '#ffff00'
    if t <= 35: return '#ffa500'
    return '#ff0000'


def _wind_color(s):
    if s < 10: return '#90EE90'
    if s < 20: return '#FFFF00'
    if s < 40: return '#FFA500'
    if s < 60: return '#FF4500'
    return '#FF0000'


def _pressure_color(p):
    if p < 990: return '#8B00FF'
    if p < 1000: return '#4169E1'
    if p < 1010: return '#00BFFF'
    if p < 1020: return '#00FF00'
    if p < 1030: return '#FFD700'
    return '#FF4500'


def _humidity_color(h):
    if h < 20: return '#FF4500'
    if h < 40: return '#FFA500'
    if h < 60: return '#FFD700'
    if h < 80: return '#00BFFF'
    return '#4169E1'


def _cloud_color(c):
    if c < 10: return '#FFD700'
    if c < 30: return '#87CEEB'
    if c < 60: return '#B0C4DE'
    if c < 85: return '#778899'
    return '#4A4A4A'


def _precipitation_color(p):
    if p <= 0: return '#90EE90'
    if p <= 1: return '#87CEEB'
    if p <= 5: return '#4169E1'
    if p <= 15: return '#FF8C00'
    return '#FF0000'


def _visibility_color(v_km):
    if v_km >= 10: return '#00ff00'
    if v_km >= 5: return '#87CEEB'
    if v_km >= 2: return '#FFD700'
    if v_km >= 0.5: return '#FFA500'
    return '#FF0000'


class OWMConnector:
    """Connecteur OpenWeatherMap pour les stations météo."""

    def __init__(self, api_key=None):
        self.api_key = api_key or os.environ.get('OWM_API_KEY', '')
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/2.0',
            'Accept': 'application/json',
        })
        if not self.api_key:
            logger.warning("[OWM] Pas de clé API — set OWM_API_KEY dans .env")

    def _fetch_one(self, lat, lon):
        """Fetch météo pour un point."""
        params = {
            'lat': f'{lat:.4f}',
            'lon': f'{lon:.4f}',
            'appid': self.api_key,
            'units': 'metric',
            'lang': 'fr',
        }
        resp = self.session.get(BASE_URL, params=params, timeout=10)
        if resp.status_code == 401:
            logger.error("[OWM] Clé API invalide (401)")
            return None
        if resp.status_code == 429:
            logger.warning("[OWM] Rate-limited (429)")
            return None
        resp.raise_for_status()
        return resp.json()

    def get_stations(self, capitals):
        """
        Récupère la météo pour une liste de capitales.

        Args:
            capitals: list de (country_code, lat, lon, name)

        Returns:
            list de stations au format compatible weather_routes
        """
        if not self.api_key:
            return []

        from datetime import datetime
        timestamp = datetime.utcnow().isoformat()
        stations = []
        errors = 0

        for i, (country_code, lat, lon, name) in enumerate(capitals):
            if i > 0:
                time.sleep(0.3)  # throttle 0.3s → 48 stations en ~14s

            try:
                data = self._fetch_one(lat, lon)
                if not data:
                    errors += 1
                    stations.append(self._empty_station(country_code, lat, lon, name, timestamp))
                    if errors >= 5:
                        logger.warning(f"[OWM] {errors} erreurs consécutives — abandon")
                        break
                    continue

                errors = 0
                station = self._parse_station(data, country_code, lat, lon, name, timestamp)
                stations.append(station)

            except Exception as e:
                logger.warning(f"[OWM] Station {country_code}/{name}: {e}")
                stations.append(self._empty_station(country_code, lat, lon, name, timestamp))
                errors += 1

        ok_count = sum(1 for s in stations if s.get('metrics'))
        logger.info(f"[OWM] {ok_count}/{len(capitals)} stations OK ({errors} erreurs)")
        return stations

    @staticmethod
    def _empty_station(country_code, lat, lon, name, timestamp):
        return {
            'country_code': country_code,
            'name': name,
            'lat': lat,
            'lon': lon,
            'metrics': {},
            'timestamp': timestamp,
        }

    @staticmethod
    def _parse_station(data, country_code, lat, lon, name, timestamp):
        """Parse la réponse OWM dans le format stations existant."""
        main = data.get('main', {})
        wind = data.get('wind', {})
        clouds = data.get('clouds', {})
        rain = data.get('rain', {})
        weather = data.get('weather', [{}])[0] if data.get('weather') else {}
        visibility_m = data.get('visibility')

        metrics = {}

        # Température
        temp = main.get('temp')
        if temp is not None:
            metrics['temperature'] = {
                'value': round(temp, 1),
                'unit': 'C',
                'color': _temperature_color(temp),
            }

        # Température ressentie
        feels = main.get('feels_like')
        if feels is not None:
            metrics['feels_like'] = {
                'value': round(feels, 1),
                'unit': 'C',
                'color': _temperature_color(feels),
            }

        # Vent (OWM renvoie m/s, on convertit en km/h pour cohérence)
        speed_ms = wind.get('speed')
        if speed_ms is not None:
            speed_kmh = round(speed_ms * 3.6, 1)
            metrics['wind'] = {
                'value': speed_kmh,
                'unit': 'km/h',
                'color': _wind_color(speed_kmh),
                'direction': wind.get('deg'),
            }

        # Rafales
        gust_ms = wind.get('gust')
        if gust_ms is not None:
            gust_kmh = round(gust_ms * 3.6, 1)
            metrics['wind_gust'] = {
                'value': gust_kmh,
                'unit': 'km/h',
                'color': _wind_color(gust_kmh),
            }

        # Pression
        pressure = main.get('pressure') or main.get('sea_level')
        if pressure is not None:
            metrics['pressure'] = {
                'value': round(pressure, 1),
                'unit': 'hPa',
                'color': _pressure_color(pressure),
            }

        # Humidité
        humidity = main.get('humidity')
        if humidity is not None:
            metrics['humidity'] = {
                'value': round(humidity),
                'unit': '%',
                'color': _humidity_color(humidity),
            }

        # Nuages
        cloud_pct = clouds.get('all')
        if cloud_pct is not None:
            metrics['cloud_cover'] = {
                'value': round(cloud_pct),
                'unit': '%',
                'color': _cloud_color(cloud_pct),
            }

        # Précipitations (pluie 1h)
        rain_1h = rain.get('1h', 0)
        metrics['precipitation'] = {
            'value': round(rain_1h, 1),
            'unit': 'mm',
            'color': _precipitation_color(rain_1h),
        }

        # Visibilité (OWM renvoie en mètres, convertir en km)
        if visibility_m is not None:
            vis_km = round(visibility_m / 1000, 1)
            metrics['visibility'] = {
                'value': vis_km,
                'unit': 'km',
                'color': _visibility_color(vis_km),
            }

        # Description météo (pour tooltip)
        if weather.get('description'):
            metrics['_weather_desc'] = weather['description']
            metrics['_weather_icon'] = weather.get('icon', '')

        return {
            'country_code': country_code,
            'name': name,
            'lat': lat,
            'lon': lon,
            'metrics': metrics,
            'timestamp': timestamp,
            'source': 'owm',
        }
