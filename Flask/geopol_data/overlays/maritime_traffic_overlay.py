# Flask/geopol_data/overlays/maritime_traffic_overlay.py
import logging
from typing import Dict, Any, List
from dataclasses import dataclass
import requests
from datetime import datetime

logger = logging.getLogger(__name__)

@dataclass
class MaritimeTrafficOverlay:
    """Couche de visualisation du trafic maritime pour Leaflet"""

    name: str = "Trafic Maritime"
    description: str = "Visualisation du trafic maritime mondial (données AIS)"
    visible: bool = False  # Default to not visible
    opacity: float = 0.8
    z_index: int = 910  # Z-index standardisé

    def get_geojson_data(self, bbox: str = None, snapshot_id: int = None) -> Dict[str, Any]:
        """
        Récupère les données de trafic maritime depuis une source ou un snapshot
        et les convertit en format GeoJSON.

        Args:
            bbox: Bounding box au format 'min_lat,max_lat,min_lon,max_lon'
            snapshot_id: ID d'un snapshot à charger (optionnel)

        Returns:
            Dict avec les données GeoJSON
        """
        try:
            # Si un snapshot_id est fourni, charger depuis le snapshot
            if snapshot_id is not None:
                return self._load_from_snapshot(snapshot_id)

            # Sinon, utiliser les données simulées ou une API
            # Utilisation de l'API gratuite de MarineTraffic ou d'une autre source
            # Pour cet exemple, nous utiliserons une API publique ou un dataset ouvert
            # Note: Les APIs gratuites ont souvent des limitations

            # Option 1: Utiliser un endpoint public (exemple avec données simulées)
            # Pour une implémentation réelle, vous pourriez utiliser:
            # - MarineTraffic API (nécessite une clé gratuite)
            # - AIS Hub
            # - OpenAIS

            # Trafic maritime reel via AIS WebSocket (Celery/Redis)
            # Ce overlay legacy n'a pas de source API propre
            # Les donnees AIS reelles sont servies par le stream-worker
            logger.info("[MARITIME] Overlay legacy: pas de source API, retour vide (AIS via Celery)")
            return self._get_empty_geojson()

        except Exception as e:
            logger.error(f"[ERROR] Erreur dans MaritimeTrafficOverlay: {e}")
            return self._get_empty_geojson()

    # _generate_sample_maritime_data SUPPRIME (Phase 3 verite donnees)
    # Les donnees AIS reelles sont servies par stream-worker via Redis

    def _load_from_snapshot(self, snapshot_id: int) -> Dict[str, Any]:
        """
        Charge les données depuis un snapshot sauvegardé

        Args:
            snapshot_id: ID du snapshot

        Returns:
            Dict avec les données GeoJSON
        """
        try:
            from .maritime_snapshot_manager import get_maritime_snapshot_manager

            manager = get_maritime_snapshot_manager()
            snapshot = manager.get_snapshot(snapshot_id)

            if not snapshot:
                logger.warning(f"Snapshot {snapshot_id} non trouvé")
                return self._get_empty_geojson()

            geojson_data = snapshot['geojson']

            # Ajouter des métadonnées sur le snapshot
            geojson_data['snapshot_info'] = {
                'id': snapshot['id'],
                'name': snapshot['name'],
                'created_at': snapshot['created_at'],
                'source': f"snapshot:{snapshot['source']}"
            }

            logger.info(f"Loaded snapshot {snapshot_id}: {snapshot['name']} with {len(geojson_data['features'])} features")
            return geojson_data

        except Exception as e:
            logger.error(f"Erreur lors du chargement du snapshot {snapshot_id}: {e}")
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
            'type': 'point',
            'visible': self.visible,
            'opacity': self.opacity,
            'zIndex': self.z_index,
            'style': {
                'radius': 8,
                'fillColor': '#1E90FF',  # Blue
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
        """Génère le HTML de la légende pour le trafic maritime"""
        return '''
        <div class="maritime-traffic-legend">
            <h4>🚢 Trafic Maritime</h4>
            <div class="legend-item">
                <span class="legend-color" style="background-color: #1E90FF;"></span>
                <span class="legend-label">Navire en mouvement</span>
            </div>
            <div class="legend-info">
                <small>Données AIS (système d'identification automatique)</small>
            </div>
        </div>
        '''

    def get_popup_html(self, feature_properties: Dict[str, Any]) -> str:
        """Génère le HTML du popup pour un navire"""
        props = feature_properties or {}

        return f'''
        <div class="maritime-traffic-popup">
            <h5>🚢 {props.get('name', 'N/A')}</h5>
            <table>
                <tr>
                    <td><strong>MMSI:</strong></td>
                    <td>{props.get('mmsi', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Type:</strong></td>
                    <td>{props.get('ship_type', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Pavillon:</strong></td>
                    <td>{props.get('flag', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Vitesse:</strong></td>
                    <td>{props.get('speed', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Cap:</strong></td>
                    <td>{props.get('course', 'N/A')}</td>
                </tr>
                <tr>
                    <td><strong>Destination:</strong></td>
                    <td>{props.get('destination', 'N/A')}</td>
                </tr>
            </table>
        </div>
        '''


def create_maritime_traffic_overlay_layer() -> Dict[str, Any]:
    """Crée une couche de trafic maritime pour le système de cartes"""
    overlay = MaritimeTrafficOverlay()

    return {
        'layer': overlay,
        'config': overlay.get_layer_config(),
        'data_source': lambda bbox=None: overlay.get_geojson_data(bbox),
        'type': 'maritime_traffic',
        'category': 'mobility',
        'order': 7  # Après le trafic aérien
    }
