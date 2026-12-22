# Flask/modules/geopolitical/connectors/earthquake_usgs.py
"""
Connecteur pour l'API USGS Earthquake
Récupération des données sismiques en temps réel
Documentation: https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php
"""

import requests
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from dataclasses import dataclass
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)

# ============================================================================
# MODÈLES DE DONNÉES (conservés pour compatibilité)
# ============================================================================

@dataclass
class Earthquake:
    """Données d'un séisme"""
    id: str
    magnitude: float
    place: str
    time: datetime
    latitude: float
    longitude: float
    depth: float  # Profondeur en km
    url: str
    tsunami: bool = False
    status: str = "automatic"
    type: str = "earthquake"

    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'magnitude': self.magnitude,
            'place': self.place,
            'time': self.time.isoformat() if self.time else None,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'depth': self.depth,
            'url': self.url,
            'tsunami': self.tsunami,
            'status': self.status,
            'type': self.type
        }

    def get_magnitude_category(self) -> str:
        """Retourne la catégorie de magnitude"""
        if self.magnitude < 3.0:
            return 'MINOR'  # Mineur
        elif self.magnitude < 5.0:
            return 'LIGHT'  # Léger
        elif self.magnitude < 6.0:
            return 'MODERATE'  # Modéré
        elif self.magnitude < 7.0:
            return 'STRONG'  # Fort
        elif self.magnitude < 8.0:
            return 'MAJOR'  # Majeur
        else:
            return 'GREAT'  # Catastrophique

    def get_depth_category(self) -> str:
        """Retourne la catégorie de profondeur"""
        if self.depth < 70:
            return 'SHALLOW'  # Peu profond (plus destructeur)
        elif self.depth < 300:
            return 'INTERMEDIATE'  # Intermédiaire
        else:
            return 'DEEP'  # Profond

# ============================================================================
# CLASSE PRINCIPALE : USGS EARTHQUAKE CONNECTOR
# ============================================================================

class USGSEarthquakeConnector(ConnectorBase):
    """
    Connecteur pour l'API USGS Earthquake
    Gère les requêtes de données sismiques en temps réel
    """

    CONNECTOR_NAME = 'usgs_earthquake'
    BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    REQUIRED_CONFIG = []  # API publique, pas de clé requise
    TIMEOUT_DEFAULT = 15

    # URL feeds pré-filtrés (plus rapides)
    FEEDS = {
        'significant_month': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson',
        'all_hour': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_hour.geojson',
        'all_day': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson',
        'all_week': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_week.geojson',
        '2.5_day': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson',
        '4.5_week': 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson',
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        # Session HTTP réutilisable
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/2.0',
            'Accept': 'application/json'
        })

    def _get_cache_key(self, method: str, *args) -> str:
        """Génère une clé de cache unique"""
        key_parts = ['usgs', method] + [str(arg) for arg in args]
        return '_'.join(key_parts)

    def fetch_earthquakes(self,
                         min_magnitude: Optional[float] = None,
                         max_magnitude: Optional[float] = None,
                         start_time: Optional[datetime] = None,
                         end_time: Optional[datetime] = None,
                         latitude: Optional[float] = None,
                         longitude: Optional[float] = None,
                         max_radius_km: Optional[float] = None,
                         order_by: str = 'time',
                         limit: int = 100) -> Optional[List[Earthquake]]:
        """
        Récupère les séismes avec des critères de filtrage avancés

        Args:
            min_magnitude: Magnitude minimale (ex: 4.5)
            max_magnitude: Magnitude maximale
            start_time: Date de début
            end_time: Date de fin
            latitude: Latitude du centre de recherche
            longitude: Longitude du centre de recherche
            max_radius_km: Rayon maximal en km
            order_by: 'time' ou 'magnitude'
            limit: Nombre maximal de résultats

        Returns:
            Liste d'objets Earthquake ou None
        """
        # Générer la clé de cache
        cache_key = self._get_cache_key('fetch', min_magnitude, max_magnitude, start_time, end_time,
                                       latitude, longitude, max_radius_km, order_by, limit)

        # Vérifier le cache
        cached_data = self._get_cached(cache_key)
        if cached_data:
            self.logger.debug(f"[CACHE] USGS Earthquake: {cache_key}")
            return cached_data

        try:
            # Construire les paramètres de requête
            params = {
                'format': 'geojson',
                'orderby': order_by,
                'limit': limit
            }

            if min_magnitude is not None:
                params['minmagnitude'] = min_magnitude
            if max_magnitude is not None:
                params['maxmagnitude'] = max_magnitude
            if start_time is not None:
                params['starttime'] = start_time.isoformat()
            if end_time is not None:
                params['endtime'] = end_time.isoformat()
            if latitude is not None and longitude is not None and max_radius_km is not None:
                params['latitude'] = latitude
                params['longitude'] = longitude
                params['maxradiuskm'] = max_radius_km

            self.logger.info(f"[DATA] USGS Earthquake: {params}")

            # Effectuer la requête
            response = self.session.get(self.BASE_URL, params=params, timeout=self.TIMEOUT_DEFAULT)
            response.raise_for_status()

            data = response.json()
            earthquakes = self._parse_geojson_response(data)

            # Mettre en cache pour 5 minutes (données sismiques changent rapidement)
            self._set_cache(cache_key, earthquakes, ttl=300)  # 5 minutes

            return earthquakes

        except Exception as e:
            return self._handle_error(e, "fetch_earthquakes")

    def fetch_earthquakes_by_feed(self, feed_name: str) -> Optional[List[Earthquake]]:
        """
        Récupère les séismes à partir d'un feed pré-filtré

        Args:
            feed_name: Nom du feed (ex: 'all_hour', '4.5_week')

        Returns:
            Liste d'objets Earthquake ou None
        """
        if feed_name not in self.FEEDS:
            error_msg = f"Feed inconnu: {feed_name}"
            self.logger.error(f"[ERROR] {error_msg}")
            return self._handle_error(Exception(error_msg), "fetch_earthquakes_by_feed")

        # Générer la clé de cache
        cache_key = self._get_cache_key('feed', feed_name)

        # Vérifier le cache
        cached_data = self._get_cached(cache_key)
        if cached_data:
            self.logger.debug(f"[CACHE] USGS Feed {feed_name}: {cache_key}")
            return cached_data

        try:
            url = self.FEEDS[feed_name]
            self.logger.info(f"[DATA] USGS Feed: {feed_name}")

            response = self.session.get(url, timeout=self.TIMEOUT_DEFAULT)
            response.raise_for_status()

            data = response.json()
            earthquakes = self._parse_geojson_response(data)

            # Mettre en cache pour 5 minutes
            self._set_cache(cache_key, earthquakes, ttl=300)  # 5 minutes

            return earthquakes

        except Exception as e:
            return self._handle_error(e, f"fetch_earthquakes_by_feed({feed_name})")

    def _parse_geojson_response(self, data: Dict[str, Any]) -> List[Earthquake]:
        """Parse la réponse GeoJSON de l'API USGS"""
        try:
            if 'features' not in data:
                return []

            earthquakes = []
            for feature in data['features']:
                properties = feature.get('properties', {})
                geometry = feature.get('geometry', {})
                coordinates = geometry.get('coordinates', [])

                # Extraire les données
                eq_id = properties.get('id', 'unknown')
                magnitude = properties.get('mag', 0.0)
                place = properties.get('place', 'unknown')
                eq_time = datetime.fromtimestamp(properties.get('time', 0) / 1000)
                depth = properties.get('depth', 0.0)
                url = properties.get('url', '#')
                tsunami = properties.get('tsunami', 0) == 1

                # Coordonnées: [longitude, latitude, depth]
                longitude = coordinates[0] if len(coordinates) > 0 else 0.0
                latitude = coordinates[1] if len(coordinates) > 1 else 0.0

                # Créer l'objet Earthquake
                earthquake = Earthquake(
                    id=eq_id,
                    magnitude=magnitude,
                    place=place,
                    time=eq_time,
                    latitude=latitude,
                    longitude=longitude,
                    depth=depth,
                    url=url,
                    tsunami=tsunami
                )

                earthquakes.append(earthquake)

            self.logger.info(f"[OK] USGS: {len(earthquakes)} séismes trouvés")
            return earthquakes

        except Exception as e:
            self.logger.error(f"[ERROR] Parsing USGS: {e}")
            return self._handle_error(e, "_parse_geojson_response")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API USGS"""
        try:
            self.logger.info("Test connexion USGS...")

            # Récupérer les séismes de la dernière heure
            earthquakes = self.fetch_earthquakes_by_feed('all_hour')

            if earthquakes is not None:
                self.logger.info(f"[OK] Connexion USGS OK ({len(earthquakes)} séismes dernière heure)")
                return True
            else:
                error_msg = "Réponse USGS invalide"
                self.logger.error(f"[ERROR] {error_msg}")
                return False

        except Exception as e:
            return self._handle_error(e, "test_connection")

    def health_check(self) -> Dict[str, Any]:
        """Vérification de santé du connecteur USGS"""
        try:
            # Vérifier la connexion
            connection_ok = self.test_connection()

            # Statistiques basiques
            return {
                'status': 'healthy' if connection_ok else 'unhealthy',
                'service': 'USGS Earthquake',
                'connection': 'ok' if connection_ok else 'failed',
                'timestamp': datetime.now().isoformat(),
                'details': {
                    'base_url': self.BASE_URL,
                    'available_feeds': list(self.FEEDS.keys()),
                    'timeout': self.TIMEOUT_DEFAULT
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
    connector = USGSEarthquakeConnector()

    # Tester la connexion
    if connector.test_connection():
        print("✅ Connexion USGS OK")

        # Récupérer les séismes significatifs du mois
        earthquakes = connector.fetch_earthquakes_by_feed('significant_month')

        if earthquakes:
            print(f"🌍 {len(earthquakes)} séismes significatifs ce mois:")
            for eq in earthquakes[:5]:  # Affiche les 5 premiers
                print(f"  • M{eq.magnitude} - {eq.place} ({eq.time})")

        # Tester health check
        health = connector.health_check()
        print(f"💓 Santé: {health['status']}")
    else:
        print("❌ Connexion USGS échouée")