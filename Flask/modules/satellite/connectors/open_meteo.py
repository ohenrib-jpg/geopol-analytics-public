"""
OpenMeteo Connector - Connexion à l'API OpenMeteo

Ce connecteur fournit l'accès aux données météorologiques de OpenMeteo API.
Fonctionnalités :
- Récupération des prévisions météorologiques
- Données historiques
- Alertes météo
- Intégration avec le système de cache unifié
"""

import logging
import requests
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class OpenMeteoConnector(ConnectorBase):
    """
    Connecteur pour l'API OpenMeteo

    Documentation: https://open-meteo.com/en/docs
    """

    CONNECTOR_NAME = 'open_meteo'
    BASE_URL = "https://api.open-meteo.com/v1"
    REQUIRED_CONFIG = []  # API publique, pas de clé requise
    TIMEOUT_DEFAULT = 30

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Initialise le connecteur OpenMeteo

        Args:
            config: Configuration optionnelle
        """
        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        # Session HTTP réutilisable
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/2.0',
            'Accept': 'application/json'
        })

        logger.info("OpenMeteoConnector initialisé avec ConnectorBase")

    def _get_cache_key(self, method: str, *args) -> str:
        """Génère une clé de cache unique"""
        key_parts = ['meteo', method] + [str(arg) for arg in args]
        return '_'.join(key_parts)

    def get_forecast(
        self,
        latitude: float,
        longitude: float,
        hourly: str = "temperature_2m,relativehumidity_2m,windspeed_10m",
        daily: str = "temperature_2m_max,temperature_2m_min,precipitation_sum",
        timezone: str = "auto",
        forecast_days: int = 7
    ) -> Dict[str, Any]:
        """
        Récupère les prévisions météorologiques

        Args:
            latitude: Latitude
            longitude: Longitude
            hourly: Variables horaires
            daily: Variables quotidiennes
            timezone: Fuseau horaire
            forecast_days: Nombre de jours de prévision

        Returns:
            Dict: Données météorologiques
        """
        # Générer la clé de cache
        cache_key = self._get_cache_key('forecast', latitude, longitude, hourly, daily, timezone, forecast_days)

        # Vérifier le cache
        cached_data = self._get_cached(cache_key)
        if cached_data:
            self.logger.debug(f"[CACHE] OpenMeteo Forecast: {cache_key}")
            return cached_data

        try:
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "hourly": hourly,
                "daily": daily,
                "timezone": timezone,
                "forecast_days": forecast_days
            }

            self.logger.info(f"[DATA] OpenMeteo Forecast: {latitude}, {longitude}")

            response = self.session.get(f"{self.BASE_URL}/forecast", params=params, timeout=self.TIMEOUT_DEFAULT)
            response.raise_for_status()

            data = response.json()

            # Mettre en cache pour 1 heure (prévisions changent moins fréquemment)
            self._set_cache(cache_key, data, ttl=3600)  # 1 heure

            return data

        except Exception as e:
            return self._handle_error(e, "get_forecast")

    def get_current_weather(
        self,
        latitude: float,
        longitude: float
    ) -> Dict[str, Any]:
        """
        Récupère les conditions météorologiques actuelles

        Args:
            latitude: Latitude
            longitude: Longitude

        Returns:
            Dict: Données météo actuelles
        """
        # Générer la clé de cache
        cache_key = self._get_cache_key('current', latitude, longitude)

        # Vérifier le cache
        cached_data = self._get_cached(cache_key)
        if cached_data:
            self.logger.debug(f"[CACHE] OpenMeteo Current: {cache_key}")
            return cached_data

        try:
            # IMPORTANT: Ne pas utiliser current_weather=true avec current=
            # L'API OpenMeteo ne retourne le bloc 'current' QUE si current_weather est absent/false
            # Le bloc 'current' contient TOUS les champs, y compris humidité, pression, etc.
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "current": ",".join([
                    "temperature_2m",
                    "relative_humidity_2m",
                    "pressure_msl",
                    "surface_pressure",
                    "cloud_cover",
                    "precipitation",
                    "wind_speed_10m",
                    "wind_gusts_10m",
                    "weather_code",
                    "is_day",
                ])
            }

            self.logger.info(f"[DATA] OpenMeteo Current: {latitude}, {longitude}")

            response = self.session.get(f"{self.BASE_URL}/forecast", params=params, timeout=self.TIMEOUT_DEFAULT)
            if response.status_code == 429:
                self.logger.warning(f"[WEATHER] 429 rate-limit for ({latitude},{longitude}) — skip")
                return {}
            response.raise_for_status()

            data = response.json()

            # Mettre en cache pour 15 minutes (données actuelles)
            self._set_cache(cache_key, data, ttl=900)  # 15 minutes

            return data

        except Exception as e:
            return self._handle_error(e, "get_current_weather")

    def get_historical_data(
        self,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str,
        hourly: str = "temperature_2m,relativehumidity_2m,windspeed_10m",
        daily: str = "temperature_2m_max,temperature_2m_min,precipitation_sum",
        timezone: str = "auto"
    ) -> Dict[str, Any]:
        """
        Récupère les données météorologiques historiques

        Args:
            latitude: Latitude
            longitude: Longitude
            start_date: Date de début (YYYY-MM-DD)
            end_date: Date de fin (YYYY-MM-DD)
            hourly: Variables horaires
            daily: Variables quotidiennes
            timezone: Fuseau horaire

        Returns:
            Dict: Données météorologiques historiques
        """
        # Générer la clé de cache
        cache_key = self._get_cache_key('historical', latitude, longitude, start_date, end_date, hourly, daily, timezone)

        # Vérifier le cache
        cached_data = self._get_cached(cache_key)
        if cached_data:
            self.logger.debug(f"[CACHE] OpenMeteo Historical: {cache_key}")
            return cached_data

        try:
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "start_date": start_date,
                "end_date": end_date,
                "hourly": hourly,
                "daily": daily,
                "timezone": timezone
            }

            self.logger.info(f"[DATA] OpenMeteo Historical: {latitude}, {longitude}, {start_date} to {end_date}")

            # Utiliser l'API archive
            archive_url = "https://archive-api.open-meteo.com/v1/archive"
            response = self.session.get(archive_url, params=params, timeout=self.TIMEOUT_DEFAULT)
            response.raise_for_status()

            data = response.json()

            # Mettre en cache pour 24 heures (données historiques ne changent pas)
            self._set_cache(cache_key, data, ttl=86400)  # 24 heures

            return data

        except Exception as e:
            return self._handle_error(e, "get_historical_data")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API OpenMeteo"""
        try:
            self.logger.info("Test connexion OpenMeteo...")

            # Test avec une requête simple
            test_params = {
                "latitude": 48.8566,  # Paris
                "longitude": 2.3522,
                "current_weather": "true"
            }

            response = self.session.get(f"{self.BASE_URL}/forecast", params=test_params, timeout=10)

            if response.status_code == 200:
                self.logger.info("[OK] Connexion OpenMeteo OK")
                return True
            else:
                error_msg = f"Connexion OpenMeteo échouée: {response.status_code}"
                self.logger.error(f"[ERROR] {error_msg}")
                return False

        except Exception as e:
            return self._handle_error(e, "test_connection")

    def get_wind_grid(self, resolution_deg: int = 10) -> list:
        """
        Récupère une grille vent mondiale (U/V) depuis Open-Meteo,
        formatée pour leaflet-velocity (GRIB-like JSON).

        Résolution 5° = 72×36 = 2 592 points.
        Open-Meteo accepte max ~100 coordonnées par appel batch.

        Returns:
            list: 2 objets JSON [{header+data U}, {header+data V}]
        """
        import math

        nx = 360 // resolution_deg  # 72
        ny = (170 // resolution_deg) + 1  # 35 (85 → -85, exclut pôles)

        # Construire la grille de coordonnées
        # Latitudes : 85 → -85 (Open-Meteo rejette ±90)
        lats = [85 - i * resolution_deg for i in range(ny)]
        # Longitudes : -180 → 175 (Open-Meteo exige -180..180)
        lons = [-180 + j * resolution_deg for j in range(nx)]

        all_coords = [(lat, lon) for lat in lats for lon in lons]
        # Open-Meteo accepte ~600 coords/appel (URL < 8000 chars)
        # 200 coords = ~13 appels (au lieu de 26 avec 100) → moitié moins de 429
        batch_size = 200

        # Résultats : indexés par (lat, lon)
        wind_data = {}

        import time as _time

        total_batches = (len(all_coords) + batch_size - 1) // batch_size
        for i in range(0, len(all_coords), batch_size):
            batch_num = i // batch_size
            if i > 0:
                _time.sleep(0.8)  # throttle doux entre batches
            batch = all_coords[i:i + batch_size]
            lat_str = ','.join(f"{c[0]:.1f}" for c in batch)
            lon_str = ','.join(f"{c[1]:.1f}" for c in batch)

            try:
                params = {
                    'latitude': lat_str,
                    'longitude': lon_str,
                    'current': 'wind_speed_10m,wind_direction_10m',
                }
                resp = self.session.get(
                    f"{self.BASE_URL}/forecast",
                    params=params,
                    timeout=30,
                )
                if resp.status_code == 429:
                    self.logger.warning(f"[WIND] 429 batch {batch_num}/{total_batches} — abandon (prochain cycle Beat)")
                    break  # stop all batches, wait for next Beat cycle
                resp.raise_for_status()
                data = resp.json()

                # Batch API retourne une liste dans chaque champ
                results = data if isinstance(data, list) else [data]
                for idx, item in enumerate(results):
                    if idx >= len(batch):
                        break
                    current = item.get('current', {})
                    speed = current.get('wind_speed_10m')
                    direction = current.get('wind_direction_10m')
                    if speed is not None and direction is not None:
                        lat, lon = batch[idx]
                        dir_rad = math.radians(direction)
                        u = -speed * math.sin(dir_rad)
                        v = -speed * math.cos(dir_rad)
                        wind_data[(lat, lon)] = (u, v)

            except Exception as e:
                self.logger.warning(f"[WIND] Batch {batch_num}/{total_batches}: {e}")
                break

        # Construire les tableaux U et V dans l'ordre GRIB (lat 90→-90, lon 0→355)
        u_data = []
        v_data = []
        for lat in lats:
            for lon in lons:
                uv = wind_data.get((lat, lon), (0.0, 0.0))
                u_data.append(round(uv[0], 2))
                v_data.append(round(uv[1], 2))

        header_base = {
            'discipline': 0,
            'disciplineName': 'Meteorological products',
            'gribEdition': 2,
            'gribLength': 0,
            'center': 0,
            'centerName': 'Open-Meteo via GEOPOL',
            'refTime': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
            'significanceOfRT': 'Analysis',
            'parameterUnit': 'm.s-1',
            'forecastTime': 0,
            'surface1Type': 103,
            'surface1Value': 10.0,
            'numberPoints': nx * ny,
            'shape': 0,
            'gridDefinitionTemplate': 0,
            'gridDefinitionDescription': 'Latitude_Longitude',
            'gridUnits': 'degrees',
            'resolution': 48,
            'winds': 'true',
            'scanMode': 0,
            'nx': nx,
            'ny': ny,
            'lo1': -180,
            'lo2': 180 - resolution_deg,
            'la1': 85,
            'la2': -85,
            'dx': resolution_deg,
            'dy': resolution_deg,
        }

        velocity_data = [
            {
                'header': {
                    **header_base,
                    'parameterCategory': 2,
                    'parameterNumber': 2,
                    'parameterNumberName': 'U-component_of_wind',
                },
                'data': u_data,
            },
            {
                'header': {
                    **header_base,
                    'parameterCategory': 2,
                    'parameterNumber': 3,
                    'parameterNumberName': 'V-component_of_wind',
                },
                'data': v_data,
            },
        ]

        self.logger.info(
            f"[WIND] Grille {nx}x{ny} = {len(all_coords)} points, "
            f"{len(wind_data)} avec données ({len(wind_data)*100//len(all_coords)}%%)"
        )
        return velocity_data

    def get_cloud_cover_grid(self, resolution_deg: int = 10, past_hours: int = 6) -> dict:
        """
        Récupère une grille mondiale de couverture nuageuse (0-100%) depuis Open-Meteo,
        avec les N dernières heures pour animation.

        Résolution 10° = 36×14 ≈ 504 points → ~3 requêtes batch.
        Résultat compact pour Redis (~12 KB).

        Returns:
            dict: {grid: {lat_min, lat_max, lat_step, lon_min, lon_max, lon_step, rows, cols},
                   times: [iso_str, ...], data: [[cc_t0, cc_t1, ...], ...]}
        """
        import time as _time

        nx = 360 // resolution_deg
        lat_min, lat_max = -60, 70
        ny = ((lat_max - lat_min) // resolution_deg) + 1

        lats = [lat_max - i * resolution_deg for i in range(ny)]
        lons = [-180 + j * resolution_deg for j in range(nx)]

        all_coords = [(lat, lon) for lat in lats for lon in lons]
        batch_size = 200

        # Résultats indexés par (lat, lon) → liste de cloud_cover par heure
        cloud_data = {}
        times = None

        total_batches = (len(all_coords) + batch_size - 1) // batch_size
        for i in range(0, len(all_coords), batch_size):
            batch_num = i // batch_size
            if i > 0:
                _time.sleep(0.8)
            batch = all_coords[i:i + batch_size]
            lat_str = ','.join(f"{c[0]:.1f}" for c in batch)
            lon_str = ','.join(f"{c[1]:.1f}" for c in batch)

            try:
                params = {
                    'latitude': lat_str,
                    'longitude': lon_str,
                    'hourly': 'cloud_cover',
                    'past_hours': past_hours,
                    'forecast_hours': 1,
                    'timezone': 'UTC',
                }
                resp = self.session.get(
                    f"{self.BASE_URL}/forecast",
                    params=params,
                    timeout=30,
                )
                if resp.status_code == 429:
                    self.logger.warning(f"[CLOUDS] 429 batch {batch_num}/{total_batches} — abandon (prochain cycle Beat)")
                    break
                resp.raise_for_status()
                data = resp.json()

                results = data if isinstance(data, list) else [data]
                for idx, item in enumerate(results):
                    if idx >= len(batch):
                        break
                    hourly = item.get('hourly', {})
                    cc = hourly.get('cloud_cover', [])
                    if times is None and hourly.get('time'):
                        times = hourly['time']
                    if cc:
                        lat, lon = batch[idx]
                        cloud_data[(lat, lon)] = [round(v) if v is not None else 0 for v in cc]

            except Exception as e:
                self.logger.warning(f"[CLOUDS] Batch {batch_num}/{total_batches}: {e}")
                break

        # Construire le résultat compact
        ordered_data = []
        for lat in lats:
            for lon in lons:
                ordered_data.append(cloud_data.get((lat, lon), [0] * (past_hours + 1)))

        self.logger.info(
            f"[CLOUDS] Grille {nx}x{ny} = {len(all_coords)} points, "
            f"{len(cloud_data)} avec données, {len(times or [])} frames"
        )

        return {
            'grid': {
                'lat_min': lat_min, 'lat_max': lat_max, 'lat_step': resolution_deg,
                'lon_min': -180, 'lon_max': 180 - resolution_deg, 'lon_step': resolution_deg,
                'rows': ny, 'cols': nx,
            },
            'times': times or [],
            'data': ordered_data,
        }

    def health_check(self) -> Dict[str, Any]:
        """
        Vérifie la disponibilité de l'API OpenMeteo

        Returns:
            Dict: Statut de santé
        """
        try:
            # Vérifier la connexion
            connection_ok = self.test_connection()

            return {
                "status": "healthy" if connection_ok else "unhealthy",
                "service": "OpenMeteo",
                "connection": "ok" if connection_ok else "failed",
                "endpoint": self.BASE_URL,
                "timestamp": datetime.utcnow().isoformat(),
                "details": {
                    "timeout": self.TIMEOUT_DEFAULT,
                    "base_url": self.BASE_URL
                }
            }
        except Exception as e:
            return self._handle_error(e, "health_check")


# ============================================================================
# EXEMPLE D'UTILISATION
# ============================================================================

if __name__ == '__main__':
    import json

    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Créer le connecteur
    connector = OpenMeteoConnector()

    # Tester la connexion
    if connector.test_connection():
        print("✅ Connexion OpenMeteo OK")

        # Récupérer les prévisions pour Paris
        forecast = connector.get_forecast(latitude=48.8566, longitude=2.3522)

        if forecast:
            print(f"🌤 Prévisions pour Paris:")
            print(f"   Température max: {forecast.get('daily', {}).get('temperature_2m_max', [])[0] if forecast.get('daily') else 'N/A'}°C")

        # Tester health check
        health = connector.health_check()
        print(f"💓 Santé: {health['status']}")
    else:
        print("❌ Connexion OpenMeteo échouée")