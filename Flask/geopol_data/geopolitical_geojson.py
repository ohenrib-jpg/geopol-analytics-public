# Flask/geopol_data/geopolitical_geojson.py
"""
Générateur GeoJSON pour données de conflits géopolitiques (ACLED + UCDP).
Fournit une couche spécialisée distincte du SDR pour visualisation sur carte Leaflet.

Version: 1.0.0
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import json

logger = logging.getLogger(__name__)


class ConflictGeoJSONGenerator:
    """
    Générateur de GeoJSON pour les données de conflits géopolitiques.

    Utilise ConflictService (UCDP comme source principale) pour récupérer
    les événements récents et génère un FeatureCollection GeoJSON.
    """

    def __init__(self):
        """Initialise le générateur avec les services nécessaires."""
        self.conflict_service = None
        self._init_services()

    def _init_services(self):
        """Initialise les services de conflits avec gestion d'erreur."""
        try:
            from Flask.security_governance.conflict_service import ConflictService
            self.conflict_service = ConflictService()
            if self.conflict_service.is_available():
                logger.info("[OK] ConflictService initialisé pour GeoJSON")
            else:
                logger.warning("[WARN] ConflictService non disponible")
        except ImportError as e:
            logger.error(f"[ERROR] Import ConflictService échoué: {e}")
            self.conflict_service = None

    def is_available(self) -> bool:
        """Vérifie si le générateur peut produire des données."""
        return self.conflict_service is not None and self.conflict_service.is_available()

    def generate_conflict_geojson(self, days: int = 7, limit: int = 200) -> Dict[str, Any]:
        """
        Génère un GeoJSON FeatureCollection avec les événements de conflits récents.

        Args:
            days: Nombre de jours de données à inclure
            limit: Nombre maximum d'événements à inclure

        Returns:
            GeoJSON FeatureCollection avec points d'événements et hotspots
        """
        if not self.is_available():
            return self._get_empty_geojson("Service conflits non disponible")

        try:
            # Récupérer les événements récents
            events = self._get_recent_events(days, limit)

            # Récupérer les hotspots (zones de forte activité)
            hotspots = self._get_hotspots(days)

            # Générer les features GeoJSON
            features = []

            # 1. Ajouter les événements comme points
            for event in events:
                feature = self._event_to_feature(event)
                if feature:
                    features.append(feature)

            # 2. Ajouter les hotspots comme polygones (cercles)
            for hotspot in hotspots:
                feature = self._hotspot_to_feature(hotspot)
                if feature:
                    features.append(feature)

            # 3. Ajouter une couche de synthèse (statistiques par zone)
            summary_features = self._generate_summary_features(events, hotspots)
            features.extend(summary_features)

            return {
                'type': 'FeatureCollection',
                'features': features,
                'metadata': {
                    'total_events': len(events),
                    'total_hotspots': len(hotspots),
                    'period_days': days,
                    'generated_at': datetime.utcnow().isoformat(),
                    'source': 'UCDP',
                    'layer_type': 'conflicts'
                }
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur génération GeoJSON conflits: {e}")
            return self._get_empty_geojson(f"Erreur: {str(e)}")

    def _get_recent_events(self, days: int, limit: int) -> List[Dict[str, Any]]:
        """Récupère les événements récents via ConflictService."""
        try:
            events = self.conflict_service.get_recent_events(days=days, limit=limit)
            if isinstance(events, list):
                logger.info(f"[OK] {len(events)} événements récupérés")
                return events
            else:
                logger.warning(f"[WARN] Format événements inattendu: {type(events)}")
                return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération événements: {e}")
            return []

    def _get_hotspots(self, days: int) -> List[Dict[str, Any]]:
        """Récupère les zones de forte activité (hotspots)."""
        try:
            hotspots = self.conflict_service.get_hotspots(days=days, min_events=3)
            if isinstance(hotspots, list):
                logger.info(f"[OK] {len(hotspots)} hotspots détectés")
                return hotspots
            else:
                logger.warning(f"[WARN] Format hotspots inattendu: {type(hotspots)}")
                return []
        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération hotspots: {e}")
            return []

    def _event_to_feature(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convertit un événement de conflit en feature GeoJSON Point.

        Format événement attendu:
        {
            'latitude': float,
            'longitude': float,
            'event_type': str,
            'fatalities': int,
            'country': str,
            'date': str (ISO),
            'description': str,
            'source': str
        }
        """
        try:
            lat = event.get('latitude')
            lon = event.get('longitude')

            # Vérifier les coordonnées
            if lat is None or lon is None:
                # Essayer de géocoder par pays si pas de coordonnées
                country = event.get('country')
                if country:
                    # Fallback: centre du pays (simplifié)
                    lat, lon = self._get_country_center(country)
                else:
                    logger.debug(f"[SKIP] Événement sans coordonnées: {event.get('event_type')}")
                    return None

            # Déterminer la couleur selon le type d'événement
            event_type = event.get('event_type', 'unknown').lower()
            color = self._get_color_for_event_type(event_type)

            # Propriétés du feature
            properties = {
                'event_id': event.get('id', f"event_{hash(str(event))}"),
                'event_type': event.get('event_type', 'Unknown'),
                'fatalities': event.get('fatalities', 0),
                'country': event.get('country', 'Unknown'),
                'date': event.get('date', datetime.utcnow().isoformat()),
                'description': event.get('description', ''),
                'source': event.get('source', 'UCDP'),
                'marker_color': color,
                'marker_size': self._get_marker_size(event.get('fatalities', 0)),
                'popup_content': self._generate_popup_content(event)
            }

            # Géométrie Point
            geometry = {
                'type': 'Point',
                'coordinates': [lon, lat]
            }

            return {
                'type': 'Feature',
                'geometry': geometry,
                'properties': properties
            }

        except Exception as e:
            logger.error(f"[ERROR] Conversion événement en feature: {e}")
            return None

    def _hotspot_to_feature(self, hotspot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convertit un hotspot en feature GeoJSON Polygon (cercle).

        Format hotspot attendu:
        {
            'latitude': float,
            'longitude': float,
            'radius_km': float,
            'event_count': int,
            'total_fatalities': int,
            'countries': List[str],
            'primary_type': str
        }
        """
        try:
            lat = hotspot.get('latitude')
            lon = hotspot.get('longitude')
            radius_km = hotspot.get('radius_km', 50)

            if lat is None or lon is None:
                logger.debug(f"[SKIP] Hotspot sans coordonnées")
                return None

            # Générer un polygone circulaire (simplifié: carré pour l'instant)
            # TODO: Implémenter vrai cercle avec multiple points
            radius_deg = radius_km / 111.0  # Approximation 1 degré ≈ 111 km

            coordinates = [
                [lon - radius_deg, lat - radius_deg],
                [lon + radius_deg, lat - radius_deg],
                [lon + radius_deg, lat + radius_deg],
                [lon - radius_deg, lat + radius_deg],
                [lon - radius_deg, lat - radius_deg]
            ]

            # Propriétés du hotspot
            properties = {
                'hotspot_id': hotspot.get('id', f"hotspot_{hash(str(hotspot))}"),
                'event_count': hotspot.get('event_count', 0),
                'total_fatalities': hotspot.get('total_fatalities', 0),
                'countries': hotspot.get('countries', []),
                'primary_type': hotspot.get('primary_type', 'Unknown'),
                'radius_km': radius_km,
                'fill_color': '#ff6b00',
                'fill_opacity': 0.2,
                'stroke_color': '#ff0000',
                'stroke_weight': 2,
                'popup_content': self._generate_hotspot_popup(hotspot)
            }

            geometry = {
                'type': 'Polygon',
                'coordinates': [coordinates]
            }

            return {
                'type': 'Feature',
                'geometry': geometry,
                'properties': properties
            }

        except Exception as e:
            logger.error(f"[ERROR] Conversion hotspot en feature: {e}")
            return None

    def _generate_summary_features(self, events: List[Dict], hotspots: List[Dict]) -> List[Dict[str, Any]]:
        """Génère des features de synthèse (statistiques par zone géopolitique)."""
        features = []

        # Regrouper les événements par pays
        country_stats = {}
        for event in events:
            country = event.get('country', 'Unknown')
            if country not in country_stats:
                country_stats[country] = {
                    'event_count': 0,
                    'fatalities': 0,
                    'types': set()
                }
            country_stats[country]['event_count'] += 1
            country_stats[country]['fatalities'] += event.get('fatalities', 0)
            country_stats[country]['types'].add(event.get('event_type', 'Unknown'))

        # Créer un feature par pays avec statistiques
        for country, stats in country_stats.items():
            # Chercher les coordonnées du pays
            lat, lon = self._get_country_center(country)
            if lat is None or lon is None:
                continue

            properties = {
                'type': 'country_summary',
                'country': country,
                'event_count': stats['event_count'],
                'fatalities': stats['fatalities'],
                'event_types': list(stats['types'])[:5],
                'risk_level': self._calculate_risk_level(stats['event_count'], stats['fatalities']),
                'popup_content': f"<b>{country}</b><br>Événements: {stats['event_count']}<br>Victimes: {stats['fatalities']}"
            }

            geometry = {
                'type': 'Point',
                'coordinates': [lon, lat]
            }

            features.append({
                'type': 'Feature',
                'geometry': geometry,
                'properties': properties
            })

        return features

    def _get_country_center(self, country_code: str) -> tuple:
        """Retourne les coordonnées approximatives du centre d'un pays."""
        # Mapping simplifié pays -> [lat, lon]
        country_centers = {
            'SYR': [35.0, 38.0],  # Syrie
            'IRQ': [33.0, 44.0],  # Irak
            'AFG': [34.0, 65.0],  # Afghanistan
            'YEM': [15.0, 48.0],  # Yemen
            'UKR': [49.0, 32.0],  # Ukraine
            'RUS': [60.0, 100.0], # Russie
            'ISR': [31.5, 34.8],  # Israël
            'PSE': [31.9, 35.2],  # Palestine
            'MLI': [17.0, -4.0],  # Mali
            'NGA': [9.0, 8.0],    # Nigeria
            'SOM': [5.0, 46.0],   # Somalie
            'SDN': [15.0, 30.0],  # Soudan
            'ETH': [9.0, 40.0],   # Éthiopie
            'BFA': [12.0, -2.0],  # Burkina Faso
            'MMR': [21.0, 96.0],  # Myanmar
        }

        # Chercher par code ou nom partiel
        for code, coords in country_centers.items():
            if country_code.upper() == code or country_code.lower() in code.lower():
                return coords[0], coords[1]

        # Fallback: centre approximatif basé sur hash
        import hashlib
        hash_val = int(hashlib.md5(country_code.encode()).hexdigest()[:8], 16)
        lat = (hash_val % 180) - 90
        lon = ((hash_val // 180) % 360) - 180
        return lat, lon

    def _get_color_for_event_type(self, event_type: str) -> str:
        """Retourne une couleur HEX selon le type d'événement."""
        color_map = {
            'battles': '#ff0000',        # Rouge vif
            'violence against civilians': '#ff6b00', # Orange
            'explosions': '#ffd700',     # Jaune
            'protests': '#00bfff',       # Bleu clair
            'riots': '#8b0000',          # Rouge foncé
            'strategic developments': '#9400d3', # Violet
        }

        for key, color in color_map.items():
            if key in event_type.lower():
                return color

        return '#808080'  # Gris par défaut

    def _get_marker_size(self, fatalities: int) -> int:
        """Calcule la taille du marqueur selon le nombre de victimes."""
        if fatalities == 0:
            return 8
        elif fatalities <= 5:
            return 12
        elif fatalities <= 20:
            return 16
        elif fatalities <= 100:
            return 20
        else:
            return 24

    def _calculate_risk_level(self, event_count: int, fatalities: int) -> str:
        """Calcule le niveau de risque d'une zone."""
        score = event_count * 2 + fatalities * 0.1

        if score > 100:
            return 'CRITICAL'
        elif score > 50:
            return 'HIGH'
        elif score > 20:
            return 'MEDIUM'
        elif score > 5:
            return 'LOW'
        else:
            return 'MINIMAL'

    def _generate_popup_content(self, event: Dict[str, Any]) -> str:
        """Génère le contenu HTML pour un popup Leaflet."""
        event_type = event.get('event_type', 'Unknown')
        country = event.get('country', 'Unknown')
        fatalities = event.get('fatalities', 0)
        date = event.get('date', '')
        description = event.get('description', '')

        html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 300px;">
            <h4 style="margin: 0 0 8px 0; color: #333;">{event_type}</h4>
            <p style="margin: 4px 0;">
                <strong>Pays:</strong> {country}<br>
                <strong>Date:</strong> {date}<br>
                <strong>Victimes:</strong> {fatalities}<br>
            </p>
            {f'<p style="margin: 8px 0; font-style: italic;">{description}</p>' if description else ''}
            <p style="margin: 8px 0 0 0; font-size: 0.9em; color: #666;">
                Source: {event.get('source', 'UCDP')}
            </p>
        </div>
        """
        return html

    def _generate_hotspot_popup(self, hotspot: Dict[str, Any]) -> str:
        """Génère le contenu HTML pour un popup de hotspot."""
        event_count = hotspot.get('event_count', 0)
        fatalities = hotspot.get('total_fatalities', 0)
        countries = hotspot.get('countries', [])
        primary_type = hotspot.get('primary_type', 'Unknown')
        radius = hotspot.get('radius_km', 0)

        html = f"""
        <div style="font-family: Arial, sans-serif; max-width: 300px;">
            <h4 style="margin: 0 0 8px 0; color: #d35400;">🔥 Zone à forte activité</h4>
            <p style="margin: 4px 0;">
                <strong>Événements:</strong> {event_count}<br>
                <strong>Victimes totales:</strong> {fatalities}<br>
                <strong>Rayon:</strong> {radius} km<br>
                <strong>Type principal:</strong> {primary_type}<br>
                <strong>Pays:</strong> {', '.join(countries[:3])}{'...' if len(countries) > 3 else ''}
            </p>
            <p style="margin: 8px 0 0 0; font-size: 0.9em; color: #666;">
                Source: UCDP - Données des {hotspot.get('period_days', 7)} derniers jours
            </p>
        </div>
        """
        return html

    def _get_empty_geojson(self, message: str = "") -> Dict[str, Any]:
        """Retourne un GeoJSON vide avec message d'erreur."""
        return {
            'type': 'FeatureCollection',
            'features': [],
            'metadata': {
                'total_events': 0,
                'total_hotspots': 0,
                'generated_at': datetime.utcnow().isoformat(),
                'error': message if message else "Aucune donnée disponible",
                'layer_type': 'conflicts'
            }
        }


# Instance globale pour faciliter l'utilisation
_conflict_geojson_generator = None

def get_conflict_geojson_generator() -> ConflictGeoJSONGenerator:
    """Retourne l'instance globale du générateur GeoJSON conflits."""
    global _conflict_geojson_generator
    if _conflict_geojson_generator is None:
        _conflict_geojson_generator = ConflictGeoJSONGenerator()
    return _conflict_geojson_generator

def generate_conflict_geojson(days: int = 7, limit: int = 200) -> Dict[str, Any]:
    """
    Fonction utilitaire pour générer directement le GeoJSON conflits.

    Args:
        days: Nombre de jours de données
        limit: Nombre maximum d'événements

    Returns:
        GeoJSON FeatureCollection
    """
    generator = get_conflict_geojson_generator()
    return generator.generate_conflict_geojson(days=days, limit=limit)