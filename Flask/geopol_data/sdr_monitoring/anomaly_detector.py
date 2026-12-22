"""
Module de détection d'anomalies pour les données SDR
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class AnomalyDetectionConfig:
    """Configuration de détection d'anomalies"""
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
    """Niveaux d'anomalies"""
    LOW = 'LOW'
    MEDIUM = 'MEDIUM'
    HIGH = 'HIGH'
    CRITICAL = 'CRITICAL'


@dataclass
class Anomaly:
    """Représente une anomalie détectée"""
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
    """Détecteur d'anomalies pour les données SDR"""

    def __init__(self, config: Optional[AnomalyDetectionConfig] = None):
        self.config = config or AnomalyDetectionConfig()
        logger.info("[SDR_MONITORING] AnomalyDetector initialisé")

    def detect_anomalies(self, zone_id: str, zone_name: str,
                        current_metrics: Dict[str, float],
                        historical_data: List[Dict[str, float]]) -> List[Anomaly]:
        """Détecte les anomalies dans les données SDR"""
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
        """Résumé des anomalies détectées"""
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
