"""
Signal Detector - Détection avancée de signaux SDR

Ce service est responsable de :
- Détection de pics avec plusieurs algorithmes
- Classification des signaux (CW, FM, AM, etc.)
- Détection d'anomalies et d'activité
- Analyse statistique du spectre

Utilisation de scipy.signal pour des algorithmes robustes
"""

import logging
import numpy as np
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """Types de signaux détectables"""
    CW = "CW"  # Continuous Wave (radio amateur)
    AM = "AM"  # Amplitude Modulation
    FM = "FM"  # Fréquence Modulation
    SSB = "SSB"  # Sideband
    BROADCAST = "Broadcast"
    DIGITAL = "Digital"
    NOISE = "Noise"
    UNKNOWN = "Unknown"


@dataclass
class DetectedSignal:
    """Signal détecté"""
    frequency_hz: float
    amplitude: float
    bandwidth_hz: float
    signal_type: SignalType
    confidence: float  # 0.0 à 1.0
    timestamp: str
    metadata: Dict[str, Any]


@dataclass
class SpectrumAnalysis:
    """Analyse complète d'un spectre"""
    frequency_hz: np.ndarray
    amplitude: np.ndarray
    noise_floor: float
    dynamic_range: float
    total_power: float
    detected_signals: List[DetectedSignal]
    anomalies: List[Dict[str, Any]]
    statistics: Dict[str, float]


class SignalDetector:
    """
    Détecteur de signaux avancé avec plusieurs algorithmes
    """

    # Seuils de détection pour différents types de signaux
    DETECTION_THRESHOLDS = {
        SignalType.CW: {'min_bandwidth': 50, 'max_bandwidth': 500, 'min_snr': 20},
        SignalType.AM: {'min_bandwidth': 500, 'max_bandwidth': 10000, 'min_snr': 15},
        SignalType.FM: {'min_bandwidth': 10000, 'max_bandwidth': 50000, 'min_snr': 20},
        SignalType.SSB: {'min_bandwidth': 2000, 'max_bandwidth': 4000, 'min_snr': 15},
        SignalType.BROADCAST: {'min_bandwidth': 5000, 'max_bandwidth': 100000, 'min_snr': 30},
        SignalType.DIGITAL: {'min_bandwidth': 100, 'max_bandwidth': 20000, 'min_snr': 25},
    }

    def __init__(self, sampling_rate: float = 48000):
        """
        Initialise le détecteur de signaux

        Args:
            sampling_rate: Fréquence d'échantillonnage (Hz)
        """
        self.sampling_rate = sampling_rate

        # Paramètres de détection
        self.min_peak_distance = 10  # points minimum entre pics
        self.peak_prominence = 1.5   # prominence minimum pour find_peaks
        self.noise_floor_factor = 3.0  # facteur pour calcul du seuil de bruit

        logger.info(f"[SignalDetector] Initialisé (SR={sampling_rate}Hz)")

    def analyze_spectrum(self, amplitude: np.ndarray, frequency_hz: np.ndarray) -> SpectrumAnalysis:
        """
        Analyse complète d'un spectre

        Args:
            amplitude: Amplitude du spectre
            frequency_hz: Fréquences correspondantes

        Retourne:
            Analyse complète du spectre
        """
        try:
            import scipy.signal

            # 1. Calculer le niveau de bruit
            noise_floor = self._compute_noise_floor(amplitude)

            # 2. Détecter les pics
            peaks, peak_properties = self._detect_peaks(amplitude, frequency_hz)

            # 3. Classifier les signaux
            signals = self._classify_signals(peaks, amplitude, frequency_hz, noise_floor)

            # 4. Calculer les statistiques
            stats = self._compute_statistics(amplitude, frequency_hz, peaks)

            # 5. Détecter les anomalies
            anomalies = self._detect_anomalies(amplitude, frequency_hz, noise_floor)

            # 6. Calculer le dynamic range
            dynamic_range = self._compute_dynamic_range(amplitude)

            return SpectrumAnalysis(
                frequency_hz=frequency_hz,
                amplitude=amplitude,
                noise_floor=noise_floor,
                dynamic_range=dynamic_range,
                total_power=np.sum(amplitude ** 2),
                detected_signals=signals,
                anomalies=anomalies,
                statistics=stats
            )

        except Exception as e:
            logger.error(f"[SignalDetector] Erreur analyse spectre: {e}")
            raise

    def _compute_noise_floor(self, amplitude: np.ndarray) -> float:
        """
        Calcule le niveau de bruit (noise floor)
        Méthode robuste: médiane robuste
        """
        try:
            # Utiliser la médiane comme estimation robuste du bruit
            # Le bruit est généralement présent partout dans le spectre
            noise_floor = np.median(amplitude)

            # Alternative: utiliser le 25ème percentile (plus robuste aux signaux forts)
            # noise_floor = np.percentile(amplitude, 25)

            return float(noise_floor)

        except Exception as e:
            logger.warning(f"[SignalDetector] Erreur calcul noise floor: {e}")
            return float(np.mean(amplitude))

    def _detect_peaks(self, amplitude: np.ndarray, frequency_hz: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Détecte les pics avec plusieurs algorithmes

        Retourne:
            Tuple (indices_pics, propriétés)
        """
        try:
            import scipy.signal

            # Méthode 1: find_peaks avec seuil adaptatif
            median = np.median(amplitude)
            std_dev = np.std(amplitude)
            threshold = median + (self.noise_floor_factor * std_dev)

            peaks, properties = scipy.signal.find_peaks(
                amplitude,
                height=threshold,
                distance=self.min_peak_distance,
                prominence=self.peak_prominence * std_dev
            )

            # Méthode 2: find_peaks_cwt (wavelet) - plus robuste pour signaux faibles
            if len(peaks) == 0:
                widths = np.arange(1, 20)
                peaks_cwt = scipy.signal.find_peaks_cwt(amplitude, widths, min_snr=3)
                if len(peaks_cwt) > 0:
                    logger.debug("[SignalDetector] Utilisation détection wavelet")
                    peaks = peaks_cwt
                    properties = {}

            logger.debug(f"[SignalDetector] {len(peaks)} pics détectés")

            return peaks, properties

        except Exception as e:
            logger.warning(f"[SignalDetector] Erreur détection pics: {e}")
            return np.array([]), {}

    def _classify_signals(self, peaks: np.ndarray, amplitude: np.ndarray,
                          frequency_hz: np.ndarray, noise_floor: float) -> List[DetectedSignal]:
        """
        Classe les signaux détectés
        """
        signals = []

        if len(peaks) == 0:
            return signals

        for peak_idx in peaks:
            freq = frequency_hz[peak_idx]
            amp = amplitude[peak_idx]

            # Calculer le SNR
            snr = amp - noise_floor if amp > noise_floor else 0

            # Estimer la largeur de bande (simple)
            bandwidth = self._estimate_bandwidth(peak_idx, amplitude)

            # Déterminer le type de signal
            signal_type = self._determine_signal_type(freq, bandwidth, snr, amp)

            # Calculer la confiance
            confidence = self._compute_confidence(bandwidth, snr, amp, signal_type)

            # Créer l'objet signal
            detected_signal = DetectedSignal(
                frequency_hz=float(freq),
                amplitude=float(amp),
                bandwidth_hz=float(bandwidth),
                signal_type=signal_type,
                confidence=float(confidence),
                timestamp=datetime.utcnow().isoformat(),
                metadata={
                    'peak_index': int(peak_idx),
                    'snr': float(snr),
                    'relative_amplitude': float(amp - noise_floor)
                }
            )

            signals.append(detected_signal)

            logger.debug(f"[SignalDetector] Signal détecté: {freq:.1f} Hz, {signal_type.value}, confiance: {confidence:.2f}")

        return signals

    def _estimate_bandwidth(self, peak_idx: int, amplitude: np.ndarray) -> float:
        """
        Estime la largeur de bande d'un signal
        Méthode simple: trouver où le signal retombe à -3dB
        """
        try:
            peak_value = amplitude[peak_idx]
            threshold_3db = peak_value / np.sqrt(2)  # -3dB

            # Chercher vers la gauche
            left_idx = peak_idx
            while left_idx > 0 and amplitude[left_idx] > threshold_3db:
                left_idx -= 1

            # Chercher vers la droite
            right_idx = peak_idx
            while right_idx < len(amplitude) - 1 and amplitude[right_idx] > threshold_3db:
                right_idx += 1

            # Convertir en Hz (si on connaît la résolution fréquentielle)
            # Pour l'instant, retourne la largeur en points
            bandwidth_points = right_idx - left_idx

            # Convertir en Hz (approximation)
            # Résolution fréquentielle = sampling_rate / N
            bandwidth_hz = bandwidth_points * (self.sampling_rate / len(amplitude))

            return float(bandwidth_hz)

        except Exception as e:
            logger.debug(f"[SignalDetector] Erreur estimation bande: {e}")
            return 1000.0  # Valeur par défaut

    def _determine_signal_type(self, frequency: float, bandwidth: float,
                               snr: float, amplitude: float) -> SignalType:
        """
        Détermine le type de signal basé sur les caractéristiques
        """
        # Vérifier les seuils de détection
        for signal_type, thresholds in self.DETECTION_THRESHOLDS.items():
            if (thresholds['min_bandwidth'] <= bandwidth <= thresholds['max_bandwidth'] and
                snr >= thresholds['min_snr']):
                return signal_type

        # Classification par fréquence (heuristique)
        if frequency < 30e6:  # HF
            if bandwidth < 500:
                return SignalType.CW
            elif bandwidth < 10000:
                return SignalType.SSB
            else:
                return SignalType.BROADCAST
        elif frequency < 300e6:  # VHF
            if bandwidth < 15000:
                return SignalType.AM
            else:
                return SignalType.FM
        else:  # UHF et au-delà
            if bandwidth < 1000:
                return SignalType.DIGITAL
            else:
                return SignalType.FM

        return SignalType.UNKNOWN

    def _compute_confidence(self, bandwidth: float, snr: float,
                           amplitude: float, signal_type: SignalType) -> float:
        """
        Calcule un score de confiance pour la détection
        """
        # Facteurs de confiance
        factors = []

        # SNR (plus c'est élevé, mieux c'est)
        snr_norm = min(snr / 50, 1.0)  # Normaliser à [0, 1]
        factors.append(snr_norm * 0.4)

        # Bandwidth (un signal bien défini a une bande étroite)
        bandwidth_norm = min(max(0, 1 - (bandwidth / 20000)), 1.0)
        factors.append(bandwidth_norm * 0.3)

        # Amplitude (signal fort = plus confiance)
        amp_norm = min(amplitude / 100, 1.0)
        factors.append(amp_norm * 0.2)

        # Type de signal connu (meilleure confiance)
        if signal_type != SignalType.UNKNOWN:
            factors.append(0.1)
        else:
            factors.append(0.0)

        return float(np.sum(factors))

    def _compute_statistics(self, amplitude: np.ndarray, frequency_hz: np.ndarray, peaks: np.ndarray) -> Dict[str, float]:
        """
        Calcule les statistiques du spectre
        """
        if len(peaks) == 0:
            return {
                'avg_amplitude': float(np.mean(amplitude)),
                'std_amplitude': float(np.std(amplitude)),
                'peak_count': 0,
                'peak_density': 0.0
            }

        return {
            'avg_amplitude': float(np.mean(amplitude)),
            'std_amplitude': float(np.std(amplitude)),
            'peak_count': len(peaks),
            'peak_density': len(peaks) / len(amplitude),
            'avg_peak_amplitude': float(np.mean(amplitude[peaks])),
            'peak_frequency_span': float(np.max(frequency_hz[peaks]) - np.min(frequency_hz[peaks]))
        }

    def _detect_anomalies(self, amplitude: np.ndarray, frequency_hz: np.ndarray, noise_floor: float) -> List[Dict[str, Any]]:
        """
        Détecte les anomalies dans le spectre
        """
        anomalies = []

        # 1. Signaux trop forts (possible interférence)
        strong_signals = np.where(amplitude > noise_floor * 10)[0]
        for idx in strong_signals[:5]:  # Limiter à 5 anomalies
            anomalies.append({
                'type': 'strong_signal',
                'frequency': float(frequency_hz[idx]),
                'amplitude': float(amplitude[idx]),
                'severity': 'high'
            })

        # 2. Pics isolés (possible interférence impulsionnelle)
        if len(amplitude) > 100:
            # Calculer la variance locale
            local_var = np.var(amplitude[:100])
            if local_var > np.var(amplitude) * 3:
                anomalies.append({
                    'type': 'high_variance',
                    'frequency': float(frequency_hz[0]),
                    'variance': float(local_var),
                    'severity': 'medium'
                })

        return anomalies

    def _compute_dynamic_range(self, amplitude: np.ndarray) -> float:
        """
        Calcule la plage dynamique du spectre
        """
        try:
            max_amp = np.max(amplitude)
            min_amp = np.min(amplitude)

            if min_amp <= 0:
                min_amp = 1e-10

            dynamic_range = 20 * np.log10(max_amp / min_amp)
            return float(dynamic_range)

        except Exception as e:
            logger.debug(f"[SignalDetector] Erreur calcul plage dynamique: {e}")
            return 0.0

    def monitor_activity(self, amplitude: np.ndarray, frequency_hz: np.ndarray,
                        reference_amplitude: np.ndarray = None) -> Dict[str, Any]:
        """
        Surveille l'activité spectrale sur plusieurs périodes

        Args:
            amplitude: Spectre actuel
            frequency_hz: Fréquences
            reference_amplitude: Spectre de référence (pour comparaison)

        Retourne:
            Dictionnaire avec les métriques d'activité
        """
        # Analyse actuelle
        current_analysis = self.analyze_spectrum(amplitude, frequency_hz)

        metrics = {
            'activity_level': 'low',
            'signal_count': len(current_analysis.detected_signals),
            'avg_snr': float(np.mean([s.metadata.get('snr', 0) for s in current_analysis.detected_signals])) if current_analysis.detected_signals else 0,
            'noise_floor': current_analysis.noise_floor,
            'dynamic_range': current_analysis.dynamic_range,
            'anomaly_count': len(current_analysis.anomalies),
            'timestamp': datetime.utcnow().isoformat()
        }

        # Déterminer le niveau d'activité
        if metrics['signal_count'] == 0:
            metrics['activity_level'] = 'none'
        elif metrics['signal_count'] <= 2:
            metrics['activity_level'] = 'low'
        elif metrics['signal_count'] <= 5:
            metrics['activity_level'] = 'medium'
        elif metrics['signal_count'] <= 10:
            metrics['activity_level'] = 'high'
        else:
            metrics['activity_level'] = 'very_high'

        # Comparaison avec référence si disponible
        if reference_amplitude is not None:
            try:
                # Calculer la corrélation
                correlation = np.corrcoef(amplitude, reference_amplitude)[0, 1]
                metrics['correlation_with_reference'] = float(correlation)

                # Calculer la différence
                diff = np.mean(np.abs(amplitude - reference_amplitude))
                metrics['change_magnitude'] = float(diff)

                # Déterminer si changement significatif
                if correlation < 0.7 or diff > current_analysis.noise_floor * 2:
                    metrics['significant_change'] = True
                else:
                    metrics['significant_change'] = False

            except Exception as e:
                logger.debug(f"[SignalDetector] Erreur comparaison référence: {e}")

        return metrics


# ============================================================================
# FACTORY FUNCTION
# ============================================================================

def create_signal_detector(sampling_rate: float = 48000) -> SignalDetector:
    """
    Crée une instance de SignalDetector

    Args:
        sampling_rate: Fréquence d'échantillonnage

    Retourne:
        Instance SignalDetector
    """
    return SignalDetector(sampling_rate=sampling_rate)


# ============================================================================
# DÉMONSTRATION
# ============================================================================

async def demo_signal_detector():
    """
    Démonstration de l'utilisation du SignalDetector
    """
    print("=== Démonstration Signal Detector ===\n")

    # 1. Générer un spectre de test avec plusieurs signaux
    print("1. Génération d'un spectre de test...")
    sampling_rate = 48000
    n_points = 1024
    frequency_hz = np.linspace(0, sampling_rate/2, n_points // 2)

    # Créer un spectre avec plusieurs pics
    amplitude = np.zeros_like(frequency_hz)

    # Ajouter 3 signaux avec différentes caractéristiques
    # Signal 1: 1000 Hz, fort (CW)
    idx_1000 = np.argmin(np.abs(frequency_hz - 1000))
    amplitude[idx_1000-10:idx_1000+10] = 50.0

    # Signal 2: 5000 Hz, moyen (AM)
    idx_5000 = np.argmin(np.abs(frequency_hz - 5000))
    amplitude[idx_5000-20:idx_5000+20] = 30.0

    # Signal 3: 15000 Hz, faible (FM)
    idx_15000 = np.argmin(np.abs(frequency_hz - 15000))
    amplitude[idx_15000-5:idx_15000+5] = 15.0

    # Ajouter du bruit
    amplitude += np.random.normal(0, 1.0, len(amplitude))

    # 2. Créer le détecteur
    print("2. Création du détecteur de signaux...")
    detector = create_signal_detector(sampling_rate=sampling_rate)

    # 3. Analyser le spectre
    print("3. Analyse du spectre...")
    analysis = detector.analyze_spectrum(amplitude, frequency_hz)

    print(f"  - Niveau de bruit: {analysis.noise_floor:.2f}")
    print(f"  - Plage dynamique: {analysis.dynamic_range:.2f} dB")
    print(f"  - Puissance totale: {analysis.total_power:.2f}")
    print(f"  - Signaux détectés: {len(analysis.detected_signals)}")

    # 4. Afficher les signaux détectés
    print("\n4. Signaux détectés:")
    for i, signal in enumerate(analysis.detected_signals):
        print(f"  - Signal {i+1}:")
        print(f"    Fréquence: {signal.frequency_hz:.1f} Hz")
        print(f"    Amplitude: {signal.amplitude:.2f}")
        print(f"    Bande: {signal.bandwidth_hz:.1f} Hz")
        print(f"    Type: {signal.signal_type.value}")
        print(f"    Confiance: {signal.confidence:.2f}")

    # 5. Afficher les anomalies
    print("\n5. Anomalies détectées:")
    for anomaly in analysis.anomalies:
        print(f"  - {anomaly['type']} à {anomaly['frequency']:.1f} Hz")

    # 6. Surveillance d'activité
    print("\n6. Surveillance d'activité...")
    metrics = detector.monitor_activity(amplitude, frequency_hz)

    print(f"  - Niveau d'activité: {metrics['activity_level']}")
    print(f"  - Nombre de signaux: {metrics['signal_count']}")
    print(f"  - SNR moyen: {metrics['avg_snr']:.2f} dB")

    print("\n=== Fin de la démonstration ===")


if __name__ == "__main__":
    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Exécuter la démo
    import asyncio
    asyncio.run(demo_signal_detector())