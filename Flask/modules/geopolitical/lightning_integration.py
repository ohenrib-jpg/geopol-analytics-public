"""
Intégration Blitzortung Lightning pour la carte géopolitique

Gère la configuration de couche, la génération GeoJSON et les statistiques.
Pattern identique à EarthquakeIntegration.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from datetime import datetime

from .connectors.blitzortung import BlitzortungConnector, LightningStrike

logger = logging.getLogger(__name__)


# ============================================================================
# CONFIGURATION DES COUCHES
# ============================================================================

@dataclass
class LightningLayer:
    """Configuration de la couche foudre/EM"""
    id: str
    name: str
    description: str
    max_age_minutes: float       # Âge maximum des frappes à afficher
    min_signal: int              # Signal minimum à afficher (mcg)
    refresh_interval: int        # Intervalle de rafraîchissement carte (secondes)
    color_by_age: bool           # Colorer par âge (True) ou par signal (False)
    visible: bool = False
    opacity: float = 0.7

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# Échelle de couleurs par âge (pour la carte)
AGE_COLORS = {
    'recent':  '#ff2020',   # Rouge — < 30 min
    'medium':  '#ff8c00',   # Orange — 30-120 min
    'old':     '#808080',   # Gris — > 120 min
}

# Échelle de couleurs par signal
SIGNAL_COLORS = {
    'strong':   '#ff0000',  # Rouge — > 500 mcg
    'moderate': '#ffa500',  # Orange — 100-500 mcg
    'weak':     '#ffff00',  # Jaune — < 100 mcg
}

# Tailles par signal
SIGNAL_SIZES = {
    'strong':   8,
    'moderate': 5,
    'weak':     3,
}

# Configuration par défaut
DEFAULT_LIGHTNING_LAYER = LightningLayer(
    id='lightning',
    name='Foudre (EM)',
    description='Détection électromagnétique temps réel (Blitzortung)',
    max_age_minutes=180.0,     # 3 heures
    min_signal=0,
    refresh_interval=120,      # 2 minutes
    color_by_age=True,
    visible=False,
    opacity=0.7
)


# ============================================================================
# CLASSE PRINCIPALE : LightningIntegration
# ============================================================================

class LightningIntegration:
    """
    Gère l'intégration des données Blitzortung dans la carte géopolitique.
    Même pattern que EarthquakeIntegration.

    Mode lazy=True : le thread WebSocket ne démarre que lors du premier
    appel à fetch_strikes()/generate_geojson(), évitant un thread par worker gunicorn.
    """

    def __init__(self, lazy: bool = False):
        self._lazy = lazy
        self._connector = None
        self.layer = DEFAULT_LIGHTNING_LAYER

        if not lazy:
            self._connector = BlitzortungConnector()

        logger.info(f"[OK] LightningIntegration initialisée ({'lazy' if lazy else 'immediate'})")

    @property
    def connector(self):
        """Lazy init du connecteur WebSocket — démarre au premier accès."""
        if self._connector is None:
            logger.info("[LightningIntegration] Démarrage lazy du connecteur Blitzortung...")
            try:
                self._connector = BlitzortungConnector()
            except Exception as e:
                logger.error(f"[LightningIntegration] Impossible de démarrer Blitzortung: {e}")
                raise
        return self._connector

    # ========================================================================
    # GESTION DE LA COUCHE
    # ========================================================================

    def get_layer_config(self) -> Dict[str, Any]:
        """Retourne la configuration de la couche"""
        return self.layer.to_dict()

    def update_layer_config(
        self,
        max_age_minutes: Optional[float] = None,
        min_signal: Optional[int] = None,
        refresh_interval: Optional[int] = None,
        color_by_age: Optional[bool] = None
    ) -> bool:
        """Met à jour la configuration de la couche. Retourne True si changé."""
        changed = False

        if max_age_minutes is not None and max_age_minutes != self.layer.max_age_minutes:
            self.layer.max_age_minutes = max(5.0, min(1440.0, max_age_minutes))
            changed = True
            logger.info(f"Âge max foudre: {self.layer.max_age_minutes} min")

        if min_signal is not None and min_signal != self.layer.min_signal:
            self.layer.min_signal = max(0, min(10000, min_signal))
            changed = True
            logger.info(f"Signal min foudre: {self.layer.min_signal} mcg")

        if refresh_interval is not None and refresh_interval != self.layer.refresh_interval:
            self.layer.refresh_interval = max(30, min(600, refresh_interval))
            changed = True
            logger.info(f"Rafraîchissement foudre: {self.layer.refresh_interval}s")

        if color_by_age is not None and color_by_age != self.layer.color_by_age:
            self.layer.color_by_age = color_by_age
            changed = True

        return changed

    def toggle_layer(self, visible: Optional[bool] = None) -> bool:
        """Active/désactive la couche"""
        if visible is None:
            self.layer.visible = not self.layer.visible
        else:
            self.layer.visible = visible

        logger.info(f"Couche foudre: {'activée' if self.layer.visible else 'désactivée'}")
        return True

    def set_layer_opacity(self, opacity: float) -> bool:
        """Modifie l'opacité de la couche"""
        self.layer.opacity = max(0.0, min(1.0, opacity))
        logger.info(f"Opacité foudre: {self.layer.opacity}")
        return True

    # ========================================================================
    # RÉCUPÉRATION DES DONNÉES
    # ========================================================================

    def fetch_strikes(self) -> List[LightningStrike]:
        """
        Récupère les frappes selon la configuration actuelle.

        Returns:
            Liste d'objets LightningStrike
        """
        try:
            strikes = self.connector.fetch_strikes(
                min_signal=self.layer.min_signal if self.layer.min_signal > 0 else None,
                max_age_minutes=self.layer.max_age_minutes
            )

            logger.info(f"[OK] {len(strikes)} frappes EM récupérées")
            return strikes

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération foudre: {e}")
            return []

    # ========================================================================
    # GÉNÉRATION GEOJSON
    # ========================================================================

    def generate_geojson(
        self,
        strikes: Optional[List[LightningStrike]] = None
    ) -> Dict[str, Any]:
        """
        Génère un GeoJSON pour la couche foudre.

        Args:
            strikes: Liste de LightningStrike (si None, récupère les données)

        Returns:
            GeoJSON compatible Leaflet
        """
        if strikes is None:
            strikes = self.fetch_strikes()

        features = []

        for strike in strikes:
            try:
                # Couleur et taille
                if self.layer.color_by_age:
                    color = AGE_COLORS.get(strike.get_age_category(), '#808080')
                else:
                    color = SIGNAL_COLORS.get(strike.get_signal_category(), '#808080')

                size = SIGNAL_SIZES.get(strike.get_signal_category(), 4)

                feature = {
                    'type': 'Feature',
                    'id': strike.id,
                    'properties': {
                        'latitude': strike.latitude,
                        'longitude': strike.longitude,
                        'time': strike.time.isoformat() if strike.time else None,
                        'time_formatted': strike.time.strftime('%Y-%m-%d %H:%M:%S UTC') if strike.time else None,
                        'polarity': strike.polarity,
                        'polarity_label': 'positif' if strike.polarity > 0 else ('négatif' if strike.polarity < 0 else 'indéterminé'),
                        'signal_strength': strike.signal_strength,
                        'signal_category': strike.get_signal_category(),
                        'region': strike.region,
                        'station_count': strike.station_count,
                        'deviation': strike.deviation,
                        'age_minutes': round(strike.get_age_minutes(), 1),
                        'age_category': strike.get_age_category(),
                        'color': color,
                        'size': size,
                        'layer_type': 'lightning',
                        'source': 'Blitzortung'
                    },
                    'geometry': {
                        'type': 'Point',
                        'coordinates': [strike.longitude, strike.latitude]
                    }
                }

                features.append(feature)

            except Exception as e:
                logger.error(f"Erreur feature GeoJSON foudre: {e}")
                continue

        geojson = {
            'type': 'FeatureCollection',
            'features': features,
            'metadata': {
                'generated_at': datetime.utcnow().isoformat(),
                'total_strikes': len(features),
                'max_age_minutes': self.layer.max_age_minutes,
                'min_signal': self.layer.min_signal,
                'source': 'Blitzortung',
                'layer_type': 'lightning_em',
                'description': 'Événements électromagnétiques détectés par capteurs Blitzortung'
            }
        }

        logger.info(f"GeoJSON foudre généré: {len(features)} frappes")
        return geojson

    # ========================================================================
    # STATISTIQUES
    # ========================================================================

    def get_statistics(self) -> Dict[str, Any]:
        """Statistiques agrégées"""
        try:
            stats = self.connector.get_statistics()
            stats.update({
                'max_age_minutes': self.layer.max_age_minutes,
                'min_signal': self.layer.min_signal,
                'color_mode': 'age' if self.layer.color_by_age else 'signal'
            })
            return stats
        except Exception as e:
            logger.error(f"Erreur statistiques foudre: {e}")
            return {'total': 0, 'error': str(e)}

    # ========================================================================
    # UTILITAIRES
    # ========================================================================

    def get_health_status(self) -> Dict[str, Any]:
        """Vérifie la santé du service Blitzortung"""
        try:
            health = self.connector.health_check()
            return {
                'service': 'Blitzortung Lightning (EM)',
                'status': health.get('status', 'unknown'),
                'connector': health.get('connector', 'blitzortung_lightning'),
                'thread_running': health.get('thread_running', False),
                'buffer_size': health.get('buffer_size', 0),
                'last_strike_age_minutes': health.get('last_strike_age_minutes'),
                'total_received': health.get('total_received', 0),
                'max_age_minutes': self.layer.max_age_minutes,
                'visible': self.layer.visible,
                'timestamp': datetime.utcnow().isoformat()
            }
        except Exception as e:
            return {
                'service': 'Blitzortung Lightning (EM)',
                'status': 'error',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def clear_cache(self):
        """Vide le buffer de frappes"""
        self.connector.clear_buffer()
        logger.info("Buffer foudre vidé")


# ============================================================================
# SINGLETON
# ============================================================================

_lightning_integration_instance = None

def get_lightning_integration() -> LightningIntegration:
    """Retourne l'instance singleton de LightningIntegration"""
    global _lightning_integration_instance

    if _lightning_integration_instance is None:
        _lightning_integration_instance = LightningIntegration()

    return _lightning_integration_instance
