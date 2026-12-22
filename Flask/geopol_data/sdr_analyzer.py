# Flask/geopol_data/sdr_analyzer.py
"""
Analyseur SDR amélioré avec détection d'anomalies à faible latence.

Version: 3.0.0 - Mode production avec vraies données
"""

import numpy as np
import os
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import logging

# Utiliser le gestionnaire de dépendances pour les imports
from .dependency_manager import safe_import_sdr_modules

# Importer les modules sdr_monitoring
sdr_modules = safe_import_sdr_modules()

# Extraire les classes (ou utiliser les fallbacks si nécessaire)
AnomalyDetector = sdr_modules.get('AnomalyDetector')
AnomalyDetectionConfig = sdr_modules.get('AnomalyDetectionConfig')
AnomalyLevel = sdr_modules.get('AnomalyLevel')
OpenWebRXConnector = sdr_modules.get('OpenWebRXConnector')
OpenWebRXConfig = sdr_modules.get('OpenWebRXConfig')
ReceiverBookConnector = sdr_modules.get('ReceiverBookConnector')
ReceiverBookConfig = sdr_modules.get('ReceiverBookConfig')

# Vérifier que toutes les classes sont disponibles
if None in [AnomalyDetector, AnomalyDetectionConfig, AnomalyLevel,
            OpenWebRXConnector, OpenWebRXConfig,
            ReceiverBookConnector, ReceiverBookConfig]:
    logger.error("[ERROR] Certaines classes sdr_monitoring sont manquantes")
    raise ImportError("sdr_monitoring modules not fully available")

logger = logging.getLogger(__name__)


class SDRAnalyzer:
    """
    Analyseur SDR avec détection d'anomalies intelligente.

    Fonctionnalités :
    - Analyse des métriques par zone géopolitique
    - Détection d'anomalies à faible latence
    - Calcul de statut de santé
    - Génération de GeoJSON pour visualisation
    """

    def __init__(
        self,
        db_manager,
        anomaly_config: Optional[AnomalyDetectionConfig] = None,
        real_mode: Optional[bool] = None
    ):
        """
        Initialise l'analyseur SDR.

        Args:
            db_manager: Gestionnaire de base de données
            anomaly_config: Configuration de détection d'anomalies (optionnel)
            real_mode: Mode production (True) ou simulation (False)
        """
        self.db_manager = db_manager

        # Mode réel ou simulation
        if real_mode is None:
            self.real_mode = os.getenv('GEOPOL_REAL_MODE', 'false').lower() == 'true'
        else:
            self.real_mode = real_mode

        # Initialiser le détecteur d'anomalies
        self.anomaly_detector = AnomalyDetector(anomaly_config)

        # Initialiser les connecteurs de données réelles
        self.openwebrx = OpenWebRXConnector()
        self.receiverbook = ReceiverBookConnector()

        logger.info(f"🔬 SDRAnalyzer mode: {'RÉEL' if self.real_mode else 'SIMULATION'}")

        # Définition des zones géopolitiques
        self.zones = {
            'NATO': {
                'name': 'OTAN',
                'center': [50.0, 10.0],  # [lat, lon]
                'coordinates': [
                    [35, -10], [35, 30], [70, 30], [70, -10]
                ],
                'countries': ['US', 'GB', 'FR', 'DE', 'IT', 'ES', 'CA', 'TR']
            },
            'BRICS': {
                'name': 'BRICS+',
                'center': [40.0, 80.0],
                'coordinates': [
                    [-35, -80], [-35, 150], [60, 150], [60, -80]
                ],
                'countries': ['BR', 'RU', 'IN', 'CN', 'ZA']
            },
            'MIDDLE_EAST': {
                'name': 'Moyen-Orient',
                'center': [30.0, 45.0],
                'coordinates': [
                    [12, 30], [12, 60], [40, 60], [40, 30]
                ],
                'countries': ['SA', 'IR', 'IQ', 'SY', 'YE', 'AE']
            },
            'ASIA_PACIFIC': {
                'name': 'Asie-Pacifique',
                'center': [20.0, 120.0],
                'coordinates': [
                    [-45, 70], [-45, 180], [60, 180], [60, 70]
                ],
                'countries': ['JP', 'KR', 'AU', 'NZ', 'TH', 'VN']
            }
        }

        logger.info("🔬 SDRAnalyzer initialisé avec détection d'anomalies")

    def process_scan_data(
        self,
        scan_data: List[Dict],
        detect_anomalies: bool = True
    ) -> Dict[str, Any]:
        """
        Traite les données de scan SDR avec détection d'anomalies.

        Args:
            scan_data: Données de scan SDR
            detect_anomalies: Activer la détection d'anomalies

        Returns:
            Métriques par zone avec anomalies détectées
        """
        metrics = {}
        all_anomalies = []

        for zone_id, zone in self.zones.items():
            # Calculer les métriques pour la zone
            zone_metrics = self._calculate_zone_metrics(zone_id, scan_data)

            # Détecter les anomalies si activé
            zone_anomalies = []
            if detect_anomalies:
                historical_data = self._get_historical_data(zone_id)

                if historical_data:
                    zone_anomalies = self.anomaly_detector.detect_anomalies(
                        zone_id=zone_id,
                        zone_name=zone['name'],
                        current_metrics=zone_metrics,
                        historical_data=historical_data
                    )
                    all_anomalies.extend(zone_anomalies)

            # Déterminer le statut global de la zone
            status = self._determine_zone_status(zone_metrics, zone_anomalies)

            # Compiler les métriques
            metrics[zone_id] = {
                'zone_id': zone_id,
                'name': zone['name'],
                'metrics': zone_metrics,
                'status': status,
                'anomalies': [a.to_dict() for a in zone_anomalies],
                'anomaly_count': len(zone_anomalies),
                'critical_anomalies': sum(1 for a in zone_anomalies if a.level == AnomalyLevel.CRITICAL),
                'timestamp': datetime.utcnow().isoformat()
            }

        return {
            'zones': metrics,
            'total_anomalies': len(all_anomalies),
            'anomaly_summary': self.anomaly_detector.get_anomaly_summary(all_anomalies),
            'timestamp': datetime.utcnow().isoformat()
        }

    def _calculate_zone_metrics(
        self,
        zone_id: str,
        scan_data: List[Dict]
    ) -> Dict[str, float]:
        """
        Calcule les métriques pour une zone géopolitique.

        En mode RÉEL: Utilise OpenWebRX et ReceiverBook
        En mode SIMULATION: Génère des données réalistes

        Args:
            zone_id: ID de la zone
            scan_data: Données de scan

        Returns:
            Métriques {metric_name: value}
        """
        if self.real_mode:
            return self._calculate_real_zone_metrics(zone_id)
        else:
            logger.warning(f"[SDRAnalyzer] Mode simulation desactive — aucune donnee pour {zone_id}")
            return {}

    def _calculate_real_zone_metrics(self, zone_id: str) -> Dict[str, float]:
        """
        Calcule les métriques réelles pour une zone.

        Utilise:
        - OpenWebRX pour les raies spectrales
        - ReceiverBook pour la santé du réseau
        """
        try:
            # 1. Récupérer la santé du réseau pour la zone
            zone_health = self.receiverbook.calculate_zone_health(zone_id)

            # 2. Scanner toutes les fréquences surveillées
            freq_scans = self.openwebrx.scan_all_frequencies()

            # 3. Calculer les métriques agrégées
            total_peaks = sum(
                scan['num_peaks']
                for scan in freq_scans['frequencies'].values()
            )

            avg_power = np.mean([
                scan['max_power_dbm']
                for scan in freq_scans['frequencies'].values()
                if scan.get('real_data', False)
            ]) if freq_scans['successful_scans'] > 0 else -100.0

            # Activité basée sur le nombre de pics détectés
            # Normaliser: 0 pics = 0, 100+ pics = 1.0
            total_activity = min(1.0, total_peaks / 100.0)

            # Santé de communication basée sur ReceiverBook
            communication_health = zone_health.get('health_score', 50.0)

            metrics = {
                'total_activity': float(total_activity),
                'num_active_stations': zone_health.get('online_stations', 0),
                'avg_signal_strength': float(min(100, max(0, avg_power + 100))),  # Convertir dBm en %
                'spectral_occupation': float(total_activity),
                'num_peaks': total_peaks,
                'communication_health': float(communication_health),
                'real_data': True
            }

            logger.debug(f"[OK] Métriques réelles zone {zone_id}: {total_peaks} pics")
            return metrics

        except Exception as e:
            logger.error(f"[ERROR] Erreur métriques réelles {zone_id}: {e}")
            return {}

    # _calculate_simulated_zone_metrics SUPPRIMEE (Phase 7 Verite des Donnees 2026-08-12)
    # Les metriques SDR ne sont retournees que si real_mode=True avec donnees reelles.

    def _get_historical_data(
        self,
        zone_id: str,
        hours: int = 24
    ) -> List[Dict[str, float]]:
        """
        Récupère les données historiques pour une zone.

        Args:
            zone_id: ID de la zone
            hours: Nombre d'heures d'historique

        Returns:
            Liste de métriques historiques
        """
        try:
            # Requête SQL pour récupérer les données historiques
            query = """
                SELECT
                    total_activity,
                    num_active_stations,
                    avg_signal_strength,
                    spectral_occupation,
                    num_peaks,
                    communication_health,
                    timestamp
                FROM sdr_health_metrics
                WHERE zone_id = ?
                  AND timestamp >= datetime('now', ? || ' hours')
                ORDER BY timestamp DESC
            """

            result = self.db_manager.execute_query(
                query,
                (zone_id, f'-{hours}')
            )

            if not result:
                logger.warning(f"Pas de données historiques pour {zone_id}")
                return []

            # Convertir en liste de dicts
            historical_data = []
            for row in result:
                historical_data.append({
                    'total_activity': row[0],
                    'num_active_stations': row[1],
                    'avg_signal_strength': row[2],
                    'spectral_occupation': row[3],
                    'num_peaks': row[4],
                    'communication_health': row[5],
                    'timestamp': row[6]
                })

            return historical_data

        except Exception as e:
            logger.error(f"Erreur récupération données historiques: {e}")
            return []

    def _determine_zone_status(
        self,
        metrics: Dict[str, float],
        anomalies: List
    ) -> str:
        """
        Détermine le statut global d'une zone.

        Args:
            metrics: Métriques de la zone
            anomalies: Anomalies détectées

        Returns:
            Statut (OPTIMAL, STABLE, WARNING, HIGH_RISK, CRITICAL)
        """
        # Si anomalies critiques, statut critique
        critical_anomalies = [a for a in anomalies if a.level == AnomalyLevel.CRITICAL]
        if critical_anomalies:
            return 'CRITICAL'

        # Si anomalies HIGH_RISK
        high_risk_anomalies = [a for a in anomalies if a.level == AnomalyLevel.HIGH_RISK]
        if high_risk_anomalies:
            return 'HIGH_RISK'

        # Si anomalies WARNING
        warning_anomalies = [a for a in anomalies if a.level == AnomalyLevel.WARNING]
        if warning_anomalies:
            return 'WARNING'

        # Sinon, basé sur les métriques
        activity = metrics.get('total_activity', 0)
        health = metrics.get('communication_health', 50)

        if activity > 0.7 and health > 80:
            return 'OPTIMAL'
        elif activity > 0.4 and health > 60:
            return 'STABLE'
        elif activity > 0.2 and health > 40:
            return 'WARNING'
        else:
            return 'HIGH_RISK'

    def get_geojson_overlay(self, include_anomalies: bool = True) -> Dict[str, Any]:
        """
        Génère un GeoJSON pour Leaflet avec statuts temps réel.

        Args:
            include_anomalies: Inclure les anomalies dans les propriétés

        Returns:
            GeoJSON FeatureCollection
        """
        # Traiter les données actuelles
        scan_data = []  # TODO: Récupérer vraies données
        processed = self.process_scan_data(scan_data, detect_anomalies=include_anomalies)

        features = []

        for zone_id, zone in self.zones.items():
            # Créer un polygon
            coordinates = [[lon, lat] for lat, lon in zone['coordinates']]

            # Récupérer le statut et les métriques
            zone_data = processed['zones'].get(zone_id, {})
            status = zone_data.get('status', 'UNKNOWN')

            # Couleurs par statut
            status_colors = {
                'CRITICAL': '#ff0000',
                'HIGH_RISK': '#ff6b00',
                'WARNING': '#ffd700',
                'STABLE': '#90ee90',
                'OPTIMAL': '#00ff00',
                'UNKNOWN': '#cccccc'
            }

            # Propriétés du feature
            properties = {
                'zone_id': zone_id,
                'name': zone['name'],
                'health_status': status,
                'color': status_colors.get(status, '#cccccc'),
                'center': zone['center'],
                'description': f'Zone de surveillance {zone["name"]}',
                'metrics': zone_data.get('metrics', {}),
                'anomaly_count': zone_data.get('anomaly_count', 0),
                'critical_anomalies': zone_data.get('critical_anomalies', 0)
            }

            if include_anomalies:
                properties['anomalies'] = zone_data.get('anomalies', [])

            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Polygon',
                    'coordinates': [coordinates]
                },
                'properties': properties
            })

        return {
            'type': 'FeatureCollection',
            'features': features,
            'total_anomalies': processed.get('total_anomalies', 0),
            'timestamp': datetime.utcnow().isoformat()
        }

    def get_zone_timeline(
        self,
        zone_id: str,
        hours: int = 24
    ) -> Dict[str, Any]:
        """
        Récupère la timeline d'une zone sur X heures.

        Args:
            zone_id: ID de la zone
            hours: Nombre d'heures

        Returns:
            Timeline avec métriques et anomalies
        """
        historical_data = self._get_historical_data(zone_id, hours)

        if not historical_data:
            return {
                'zone_id': zone_id,
                'data': [],
                'anomalies': [],
                'summary': {}
            }

        # Extraire les timestamps et métriques
        timeline = []
        for data in historical_data:
            timeline.append({
                'timestamp': data['timestamp'],
                'total_activity': data['total_activity'],
                'num_active_stations': data['num_active_stations'],
                'communication_health': data['communication_health']
            })

        return {
            'zone_id': zone_id,
            'zone_name': self.zones[zone_id]['name'],
            'data': timeline,
            'data_points': len(timeline),
            'timestamp': datetime.utcnow().isoformat()
        }

    # ========================================
    # CONFIGURATION DES FRÉQUENCES
    # ========================================

    def get_monitored_frequencies(self) -> Dict[str, Any]:
        """
        Récupère les fréquences actuellement surveillées.

        Returns:
            Dictionnaire des fréquences configurées
        """
        return {
            'frequencies': self.openwebrx.monitored_frequencies,
            'count': len(self.openwebrx.monitored_frequencies),
            'max_allowed': 8
        }

    def set_monitored_frequencies(
        self,
        frequencies: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Configure les fréquences à surveiller (maximum 8).

        Args:
            frequencies: Dictionnaire {freq_name: {freq_khz, mode, description, ...}}

        Returns:
            Résultat de la configuration
        """
        if len(frequencies) > 8:
            return {
                'success': False,
                'error': 'Maximum 8 fréquences autorisées',
                'provided': len(frequencies)
            }

        # Valider le format
        for freq_name, freq_config in frequencies.items():
            if 'freq_khz' not in freq_config:
                return {
                    'success': False,
                    'error': f'freq_khz manquant pour {freq_name}'
                }
            if 'mode' not in freq_config:
                freq_config['mode'] = 'USB'  # Par défaut

        # Appliquer la configuration
        self.openwebrx.set_monitored_frequencies(frequencies)

        logger.info(f"[OK] {len(frequencies)} fréquences configurées")

        return {
            'success': True,
            'frequencies_set': len(frequencies),
            'frequencies': list(frequencies.keys())
        }

    def add_frequency(
        self,
        freq_name: str,
        freq_khz: float,
        mode: str = 'USB',
        description: str = '',
        category: str = 'custom',
        country: str = ''
    ) -> Dict[str, Any]:
        """
        Ajoute une nouvelle fréquence à surveiller.

        Args:
            freq_name: Nom de la fréquence
            freq_khz: Fréquence en kHz
            mode: Mode (USB, AM, LSB, etc.)
            description: Description
            category: Catégorie (military, emergency, research, custom)
            country: Code pays

        Returns:
            Résultat de l'ajout
        """
        current = self.openwebrx.monitored_frequencies.copy()

        if len(current) >= 8:
            return {
                'success': False,
                'error': 'Maximum 8 fréquences atteint',
                'current_count': len(current)
            }

        if freq_name in current:
            return {
                'success': False,
                'error': f'La fréquence "{freq_name}" existe déjà'
            }

        # Ajouter la nouvelle fréquence
        current[freq_name] = {
            'freq_khz': freq_khz,
            'mode': mode,
            'description': description,
            'category': category,
            'country': country
        }

        # Appliquer
        self.openwebrx.set_monitored_frequencies(current)

        logger.info(f"[OK] Fréquence ajoutée: {freq_name} ({freq_khz} kHz)")

        return {
            'success': True,
            'freq_name': freq_name,
            'total_frequencies': len(current)
        }

    def remove_frequency(self, freq_name: str) -> Dict[str, Any]:
        """
        Retire une fréquence de la surveillance.

        Args:
            freq_name: Nom de la fréquence à retirer

        Returns:
            Résultat de la suppression
        """
        current = self.openwebrx.monitored_frequencies.copy()

        if freq_name not in current:
            return {
                'success': False,
                'error': f'Fréquence "{freq_name}" introuvable'
            }

        # Retirer
        del current[freq_name]

        # Appliquer
        self.openwebrx.set_monitored_frequencies(current)

        logger.info(f"[OK] Fréquence retirée: {freq_name}")

        return {
            'success': True,
            'freq_name': freq_name,
            'remaining_frequencies': len(current)
        }

    def reset_to_default_frequencies(self) -> Dict[str, Any]:
        """
        Réinitialise aux fréquences par défaut.

        Returns:
            Résultat de la réinitialisation
        """
        default_freqs = self.openwebrx._get_default_frequencies()
        self.openwebrx.set_monitored_frequencies(default_freqs)

        logger.info("[OK] Fréquences réinitialisées aux valeurs par défaut")

        return {
            'success': True,
            'frequencies_reset': len(default_freqs),
            'frequencies': list(default_freqs.keys())
        }

    # ========================================
    # MÉTHODES D'ANALYSE EN MODE PRODUCTION
    # ========================================

    def get_network_health_status(self) -> Dict[str, Any]:
        """
        Récupère le statut de santé global du réseau SDR.

        Returns:
            Statut de santé global
        """
        if not self.real_mode:
            return {
                'mode': 'simulation',
                'message': 'Activez GEOPOL_REAL_MODE=true pour les vraies données'
            }

        global_health = self.receiverbook.get_global_health()

        return {
            'mode': 'production',
            'network_health': global_health,
            'openwebrx_health': self.openwebrx.get_health_metrics(),
            'timestamp': datetime.utcnow().isoformat()
        }

    def get_frequency_scan_results(self) -> Dict[str, Any]:
        """
        Récupère les résultats du dernier scan de fréquences.

        Returns:
            Résultats de scan
        """
        if not self.real_mode:
            return {
                'mode': 'simulation',
                'message': 'Activez GEOPOL_REAL_MODE=true pour scanner les vraies fréquences'
            }

        return self.openwebrx.scan_all_frequencies()
