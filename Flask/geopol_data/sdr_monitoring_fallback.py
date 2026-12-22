# Flask/geopol_data/sdr_monitoring_fallback.py
"""
Module de fallback pour sdr_monitoring
Fournit des implémentations par défaut lorsque le module sdr_monitoring est manquant
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import numpy as np

logger = logging.getLogger(__name__)

# ============================================================================
# CLASSES DE FALLBACK POUR SDR_MONITORING
# ============================================================================

@dataclass
class AnomalyDetectionConfig:
    """Configuration de détection d'anomalies (fallback)"""
    sensitivity: float = 0.8
    threshold: float = 2.0
    window_size: int = 10

    def to_dict(self) -> Dict[str, Any]:
        return {
            'sensitivity': self.sensitivity,
            'threshold': self.threshold,
            'window_size': self.window_size
        }

class AnomalyLevel:
    """Niveaux d'anomalies (fallback)"""
    LOW = 'LOW'
    MEDIUM = 'MEDIUM'
    HIGH = 'HIGH'
    CRITICAL = 'CRITICAL'

@dataclass
class Anomaly:
    """Représente une anomalie détectée (fallback)"""
    zone_id: str
    zone_name: str
    metric_name: str
    current_value: float
    expected_value: float
    deviation: float
    level: str
    timestamp: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            'zone_id': self.zone_id,
            'zone_name': self.zone_name,
            'metric_name': self.metric_name,
            'current_value': self.current_value,
            'expected_value': self.expected_value,
            'deviation': self.deviation,
            'level': self.level,
            'timestamp': self.timestamp
        }

class AnomalyDetector:
    """Détecteur d'anomalies (fallback)"""

    def __init__(self, config: Optional[AnomalyDetectionConfig] = None):
        self.config = config or AnomalyDetectionConfig()
        logger.warning("[FALLBACK] AnomalyDetector utilisant l'implémentation par défaut")

    def detect_anomalies(self, zone_id: str, zone_name: str,
                        current_metrics: Dict[str, float],
                        historical_data: List[Dict[str, float]]) -> List[Anomaly]:
        """Détecte les anomalies (fallback)"""
        anomalies = []

        # Si pas de données historiques, pas d'anomalies
        if not historical_data:
            return anomalies

        # Calculer les valeurs moyennes historiques
        historical_avg = {}
        for metric in current_metrics.keys():
            values = [d.get(metric, 0) for d in historical_data if d.get(metric) is not None]
            if values:
                historical_avg[metric] = sum(values) / len(values)
            else:
                historical_avg[metric] = 0

        # Comparer avec les valeurs actuelles
        for metric, current_value in current_metrics.items():
            expected_value = historical_avg.get(metric, 0)
            deviation = abs(current_value - expected_value)

            # Déterminer le niveau d'anomalie
            if deviation > self.config.threshold * 2:
                level = AnomalyLevel.CRITICAL
            elif deviation > self.config.threshold:
                level = AnomalyLevel.HIGH
            elif deviation > self.config.threshold * 0.5:
                level = AnomalyLevel.MEDIUM
            else:
                continue  # Pas d'anomalie

            anomalies.append(Anomaly(
                zone_id=zone_id,
                zone_name=zone_name,
                metric_name=metric,
                current_value=current_value,
                expected_value=expected_value,
                deviation=deviation,
                level=level,
                timestamp=datetime.utcnow().isoformat()
            ))

        return anomalies

    def get_anomaly_summary(self, anomalies: List[Anomaly]) -> Dict[str, Any]:
        """Résumé des anomalies (fallback)"""
        critical = sum(1 for a in anomalies if a.level == AnomalyLevel.CRITICAL)
        high = sum(1 for a in anomalies if a.level == AnomalyLevel.HIGH)
        medium = sum(1 for a in anomalies if a.level == AnomalyLevel.MEDIUM)

        return {
            'total': len(anomalies),
            'critical': critical,
            'high': high,
            'medium': medium,
            'zones_affected': len(set(a.zone_id for a in anomalies))
        }

class OpenWebRXConfig:
    """Configuration OpenWebRX (fallback)"""
    def __init__(self):
        self.base_url = "http://localhost:8073"
        self.timeout = 10

class OpenWebRXConnector:
    """Connecteur OpenWebRX (fallback)"""

    def __init__(self):
        self.config = OpenWebRXConfig()
        self.monitored_frequencies = self._get_default_frequencies()
        logger.warning("[FALLBACK] OpenWebRXConnector utilisant l'implémentation par défaut")

    def _get_default_frequencies(self) -> Dict[str, Dict[str, Any]]:
        """Fréquences par défaut (fallback)"""
        return {
            'nato_primary': {
                'freq_khz': 5332.0,
                'mode': 'USB',
                'description': 'NATO Primary Frequency',
                'category': 'military',
                'country': 'US'
            },
            'nato_secondary': {
                'freq_khz': 8992.0,
                'mode': 'USB',
                'description': 'NATO Secondary Frequency',
                'category': 'military',
                'country': 'US'
            }
        }

    def set_monitored_frequencies(self, frequencies: Dict[str, Dict[str, Any]]):
        """Configure les fréquences (fallback)"""
        self.monitored_frequencies = frequencies
        logger.info(f"[FALLBACK] {len(frequencies)} fréquences configurées")

    def scan_all_frequencies(self) -> Dict[str, Any]:
        """Scan des frequences (fallback) — aucune donnee disponible"""
        logger.warning("[FALLBACK] OpenWebRX non disponible — scan retourne vide")
        return {
            'success': False,
            'frequencies': {},
            'successful_scans': 0,
            'unavailable': True,
            'timestamp': datetime.utcnow().isoformat()
        }

    def get_health_metrics(self) -> Dict[str, Any]:
        """Santé du connecteur (fallback)"""
        return {
            'status': 'simulation',
            'online': False,
            'message': 'Mode simulation - pas de données réelles',
            'timestamp': datetime.utcnow().isoformat()
        }

class ReceiverBookConfig:
    """Configuration ReceiverBook (fallback)"""
    def __init__(self):
        self.api_url = "https://receiverbook.com/api"
        self.timeout = 15

class ReceiverBookConnector:
    """Connecteur ReceiverBook (fallback)"""

    def __init__(self):
        self.config = ReceiverBookConfig()
        logger.warning("[FALLBACK] ReceiverBookConnector utilisant l'implémentation par défaut")

    def calculate_zone_health(self, zone_id: str) -> Dict[str, Any]:
        """Calcul de sante de zone (fallback) — aucune donnee disponible"""
        logger.warning(f"[FALLBACK] ReceiverBook non disponible — sante zone {zone_id} indisponible")
        return {
            'zone_id': zone_id,
            'health_score': None,
            'online_stations': None,
            'offline_stations': None,
            'unavailable': True,
            'timestamp': datetime.utcnow().isoformat()
        }

    def get_global_health(self) -> Dict[str, Any]:
        """Santé globale (fallback)"""
        return {
            'status': 'simulation',
            'total_stations': 10,
            'online_stations': 8,
            'offline_stations': 2,
            'health_score': 75.0,
            'timestamp': datetime.utcnow().isoformat()
        }

# ============================================================================
# FONCTIONS D'IMPORT CONDITIONNEL
# ============================================================================

def try_import_sdr_monitoring():
    """Essaie d'importer le vrai module sdr_monitoring"""
    try:
        from .sdr_monitoring.anomaly_detector import (
            AnomalyDetector as RealAnomalyDetector,
            AnomalyDetectionConfig as RealAnomalyDetectionConfig,
            AnomalyLevel as RealAnomalyLevel,
            Anomaly as RealAnomaly
        )
        from .sdr_monitoring.openwebrx_connector import (
            OpenWebRXConnector as RealOpenWebRXConnector,
            OpenWebRXConfig as RealOpenWebRXConfig
        )
        from .sdr_monitoring.receiverbook_connector import (
            ReceiverBookConnector as RealReceiverBookConnector,
            ReceiverBookConfig as RealReceiverBookConfig
        )

        logger.info("[OK] Module sdr_monitoring chargé avec succès")
        return {
            'AnomalyDetector': RealAnomalyDetector,
            'AnomalyDetectionConfig': RealAnomalyDetectionConfig,
            'AnomalyLevel': RealAnomalyLevel,
            'Anomaly': RealAnomaly,
            'OpenWebRXConnector': RealOpenWebRXConnector,
            'OpenWebRXConfig': RealOpenWebRXConfig,
            'ReceiverBookConnector': RealReceiverBookConnector,
            'ReceiverBookConfig': RealReceiverBookConfig
        }
    except ImportError as e:
        logger.warning(f"[FALLBACK] Module sdr_monitoring introuvable: {e}")
        logger.info("[FALLBACK] Utilisation des implémentations locales")
        return None

# Charger le vrai module si disponible, sinon utiliser les fallbacks
_sdr_modules = try_import_sdr_monitoring()

if _sdr_modules:
    # Utiliser les vrais modules
    AnomalyDetector = _sdr_modules['AnomalyDetector']
    AnomalyDetectionConfig = _sdr_modules['AnomalyDetectionConfig']
    AnomalyLevel = _sdr_modules['AnomalyLevel']
    Anomaly = _sdr_modules['Anomaly']
    OpenWebRXConnector = _sdr_modules['OpenWebRXConnector']
    OpenWebRXConfig = _sdr_modules['OpenWebRXConfig']
    ReceiverBookConnector = _sdr_modules['ReceiverBookConnector']
    ReceiverBookConfig = _sdr_modules['ReceiverBookConfig']
else:
    # Utiliser les fallbacks (déjà définis ci-dessus)
    pass

# Exporter les classes pour compatibilité
__all__ = [
    'AnomalyDetector',
    'AnomalyDetectionConfig',
    'AnomalyLevel',
    'Anomaly',
    'OpenWebRXConnector',
    'OpenWebRXConfig',
    'ReceiverBookConnector',
    'ReceiverBookConfig'
]