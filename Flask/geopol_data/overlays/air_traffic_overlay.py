# Flask/geopol_data/overlays/air_traffic_overlay.py
import logging
from typing import Dict, Any, List
from dataclasses import dataclass, field
import requests
from datetime import datetime

logger = logging.getLogger(__name__)

@dataclass
class AirTrafficOverlay:
    """Couche de visualisation du trafic aérien pour Leaflet"""

    name: str = "Trafic Aérien"
    description: str = "Visualisation en temps réel du trafic aérien mondial"
    visible: bool = False  # Default to not visible
    opacity: float = 0.8
    z_index: int = 912 # Z-index standardisé pour correspondre au CSS

    def get_geojson_data(self, bbox: tuple = None) -> Dict[str, Any]:
        """
        Récupère les données de trafic aérien depuis l'API OpenSky Network
        et les convertit en format GeoJSON.

        Args:
            bbox: Tuple (lamin, lamax, lomin, lomax) ou None pour mondial (échantillon)
        """
        try:
            api_url = "https://opensky-network.org/api/states/all"
            if bbox and len(bbox) == 4:
                lamin, lamax, lomin, lomax = bbox
                api_url += f"?lamin={lamin}&lamax={lamax}&lomin={lomin}&lomax={lomax}"

            response = requests.get(api_url, timeout=10)
            response.raise_for_status() # Raise an HTTPError for bad responses (4xx or 5xx)
            data = response.json()

            features = []
            if data and 'states' in data:
                for s in data['states']:
                    # s is a list:
                    # [icao24, callsign, origin_country, time_position, last_contact,
                    #  longitude, latitude, baro_altitude, on_ground, velocity,
                    #  true_track, vertical_rate, sensors, geo_altitude, squawk,
                    #  spi, position_source]
                    icao24 = s[0]
                    callsign = s[1].strip() if s[1] else 'N/A'
                    origin_country = s[2].strip() if s[2] else 'Unknown'
                    longitude = s[5]
                    latitude = s[6]
                    velocity = s[9] # m/s
                    true_track = s[10] # degrees (0 is north, 90 is east)
                    altitude = s[7] if s[7] is not None else s[13] # baro_altitude or geo_altitude

                    if longitude is not None and latitude is not None:
                        features.append({
                            'type': 'Feature',
                            'geometry': {
                                'type': 'Point',
                                'coordinates': [longitude, latitude]
                            },
                            'properties': {
                                'icao24': icao24,
                                'callsign': callsign,
                                'origin_country': origin_country,
                                'velocity': f"{velocity:.2f} m/s" if velocity is not None else 'N/A',
                                'altitude': f"{altitude:.0f} m" if altitude is not None else 'N/A',
                                'true_track': f"{true_track:.2f}°" if true_track is not None else 'N/A',
                                'description': f"Callsign: {callsign}<br>Country: {origin_country}<br>Altitude: {altitude} m<br>Velocity: {velocity} m/s"
                            }
                        })
            
            logger.info(f"Fetched {len(features)} air traffic states.")
            return {
                'type': 'FeatureCollection',
                'features': features,
                'timestamp': datetime.utcnow().isoformat()
            }

        except requests.exceptions.RequestException as e:
            logger.error(f"[ERROR] Erreur lors de la récupération des données OpenSky: {e}")
            return self._get_empty_geojson()
        except Exception as e:
            logger.error(f"[ERROR] Erreur inattendue dans AirTrafficOverlay: {e}")
            return self._get_empty_geojson()

    def _get_empty_geojson(self) -> Dict[str, Any]:
        """Retourne un GeoJSON vide"""
        return {
            'type': 'FeatureCollection',
            'features': []
        }

    def get_layer_config(self) -> Dict[str, Any]:
        """Configuration de la couche pour Leaflet"""
        return {
            'name': self.name,
            'description': self.description,
            'type': 'point', # Or 'geojson' if we want to customize point rendering via JS
            'visible': self.visible,
            'opacity': self.opacity,
            'zIndex': self.z_index,
            'style': { # Default style for points
                'radius': 6,
                'fillColor': '#FFA500', # Orange
                'color': '#000',
                'weight': 1,
                'opacity': 1,
                'fillOpacity': 0.7
            },
            'interactive': True,
            'popup': True,
            'tooltip': True,
            'legend': self.get_legend_html()
        }
    
    def get_legend_html(self) -> str:
        """Génère le HTML de la légende pour le trafic aérien"""
        return '''
        <div class="air-traffic-legend">
            <h4>✈️ Trafic Aérien</h4>
            <div class="legend-item">
                <span class="legend-color" style="background-color: #FFA500;"></span>
                <span class="legend-label">Avion en vol</span>
            </div>
            <div class="legend-info">
                <small>Données en quasi temps réel</small>
            </div>
        </div>
        '''

    def get_popup_html(self, feature_properties: Dict[str, Any]) -> str:
        """Génère le HTML du popup pour un avion"""
        props = feature_properties or {}
        
        return f'''
        <div class="air-traffic-popup">
            <h5>✈️ Vol {props.get('callsign', 'N/A')}</h5>
            <table>
                <tr>
                    <td><strong>Indicatif:</strong></td>
                    <td>{props.get('icao24', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Pays d'origine:</strong></td>
                    <td>{props.get('origin_country', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Altitude:</strong></td>
                    <td>{props.get('altitude', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Vitesse:</strong></td>
                    <td>{props.get('velocity', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Cap:</strong></td>
                    <td>{props.get('true_track', 'N/A')}</td>
                </tr>
            </table>
        </div>
        '''


# Export pour le système principal
def create_air_traffic_overlay_layer() -> Dict[str, Any]:
    """Crée une couche de trafic aérien pour le système de cartes"""
    overlay = AirTrafficOverlay()
    
    return {
        'layer': overlay,
        'config': overlay.get_layer_config(),
        'data_source': lambda: overlay.get_geojson_data(),
        'type': 'air_traffic',
        'category': 'indicators',
        'order': 6 # A bit higher than SDR
    }