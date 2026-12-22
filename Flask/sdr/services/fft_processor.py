"""
FFT Real Processor - Traitement de la FFT en temps réel

Ce service est responsable de :
- Calcul de la FFT réelle avec scipy.fft
- Windowing et prétraitement du signal
- Détection de pics avec scipy.signal
- Analyse spectrale avancée

Utilisation de scipy pour une FFT réelle non-simulée
"""

import logging
import numpy as np
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class FFTResult:
    """Résultat complet d'une analyse FFT"""
    frequency_hz: np.ndarray
    amplitude: np.ndarray
    phase: np.ndarray
    magnitude: np.ndarray
    psd: np.ndarray  # Density Spectral de Puissance
    peaks: np.ndarray
    peak_frequencies: np.ndarray
    peak_amplitudes: np.ndarray
    sampling_rate: float
    timestamp: str
    metadata: Dict[str, Any]


class FFTRealProcessor:
    """
    Processeur FFT réel avec scipy.fft
    Remplace la simulation par une vraie analyse spectrale
    """

    # Fenêtres de windowing pour réduire l'effet de bord
    WINDOW_FUNCTIONS = {
        'hann': np.hanning,
        'hamming': np.hamming,
        'blackman': np.blackman,
        'bartlett': np.bartlett,
        'flattop': lambda n: np.ones(n)  # Fenêtre plate
    }

    def __init__(self, sampling_rate: float = 48000, fft_size: int = 1024):
        """
        Initialise le processeur FFT

        Args:
            sampling_rate: Fréquence d'échantillonnage (Hz)
            fft_size: Taille de la FFT (doit être une puissance de 2)
        """
        self.sampling_rate = sampling_rate
        self.fft_size = fft_size
        self.window_function = 'hann'
        self.overlap = 0.5  # 50% de chevauchement

        # Vérifier que fft_size est une puissance de 2
        if not (fft_size & (fft_size - 1) == 0) and fft_size != 0:
            logger.warning(f"[FFTProcessor] fft_size {fft_size} n'est pas une puissance de 2")

        logger.info(f"[FFTProcessor] Initialisé (SR={sampling_rate}Hz, N={fft_size})")

    def compute_fft(self, signal: np.ndarray, window: str = None) -> FFTResult:
        """
        Calcule la FFT réelle d'un signal

        Args:
            signal: Signal d'entrée (numpy array)
            window: Type de fenêtre (hann, hamming, blackman, etc.)

        Retourne:
            FFTResult contenant toutes les données analysées
        """
        try:
            import scipy.fft
            import scipy.signal

            if window is None:
                window = self.window_function

            # 1. Prétraitement du signal
            signal = self._preprocess_signal(signal)

            # 2. Appliquer la fenêtre de windowing
            windowed = self._apply_window(signal, window)

            # 3. Calculer la FFT
            fft_result = scipy.fft.fft(windowed, n=self.fft_size)
            freqs = scipy.fft.fftfreq(self.fft_size, 1/self.sampling_rate)

            # 4. Calculer les amplitudes et phases
            magnitude = np.abs(fft_result)
            amplitude = np.abs(fft_result) * 2 / self.fft_size  # Normalisation
            phase = np.angle(fft_result)

            # 5. Calculer la PSD (Power Spectral Density)
            psd = (magnitude ** 2) / self.sampling_rate

            # 6. Garder seulement la moitié positive (0 à Nyquist)
            half_idx = self.fft_size // 2
            freqs = freqs[:half_idx]
            amplitude = amplitude[:half_idx]
            magnitude = magnitude[:half_idx]
            phase = phase[:half_idx]
            psd = psd[:half_idx]

            # 7. Détection de pics réelle avec scipy.signal
            peaks, peak_data = self._detect_peaks_real(amplitude, freqs)

            # 8. Créer le résultat
            result = FFTResult(
                frequency_hz=freqs,
                amplitude=amplitude,
                phase=phase,
                magnitude=magnitude,
                psd=psd,
                peaks=peaks,
                peak_frequencies=peak_data['frequencies'],
                peak_amplitudes=peak_data['amplitudes'],
                sampling_rate=self.sampling_rate,
                timestamp=datetime.utcnow().isoformat(),
                metadata={
                    'window': window,
                    'fft_size': self.fft_size,
                    'signal_length': len(signal),
                    'windowed_length': len(windowed)
                }
            )

            logger.debug(f"[FFTProcessor] FFT calculée: {len(peaks)} pics détectés")

            return result

        except ImportError as e:
            logger.error(f"[FFTProcessor] Dépendance scipy manquante: {e}")
            raise
        except Exception as e:
            logger.error(f"[FFTProcessor] Erreur calcul FFT: {e}")
            raise

    def compute_multiple_windows(self, signal: np.ndarray, windows: List[str] = None) -> List[FFTResult]:
        """
        Calcule la FFT avec plusieurs fenêtres pour comparaison

        Args:
            signal: Signal d'entrée
            windows: Liste des types de fenêtres (par défaut toutes)

        Retourne:
            Liste des résultats FFT pour chaque fenêtre
        """
        if windows is None:
            windows = list(self.WINDOW_FUNCTIONS.keys())

        results = []
        for window in windows:
            try:
                result = self.compute_fft(signal, window=window)
                results.append(result)
            except Exception as e:
                logger.warning(f"[FFTProcessor] Erreur avec fenêtre {window}: {e}")

        return results

    def _preprocess_signal(self, signal: np.ndarray) -> np.ndarray:
        """
        Prétraite le signal avant FFT
        """
        # 1. Nettoyer les NaN et infinies valeurs
        signal = np.nan_to_num(signal, nan=0.0, posinf=0.0, neginf=0.0)

        # 2. Normalisation (optionnelle, dépend des données)
        # signal = signal - np.mean(signal)  # Retirer la composante DC

        # 3. S'assurer que la longueur est correcte
        if len(signal) > self.fft_size:
            # Tronquer au début ou à la fin (début pour garder les données récentes)
            signal = signal[-self.fft_size:]
        elif len(signal) < self.fft_size:
            # Padding avec des zéros
            signal = np.pad(signal, (self.fft_size - len(signal), 0), mode='constant')

        return signal

    def _apply_window(self, signal: np.ndarray, window_type: str) -> np.ndarray:
        """
        Applique une fenêtre de windowing au signal
        """
        try:
            if window_type not in self.WINDOW_FUNCTIONS:
                window_type = 'hann'

            window_func = self.WINDOW_FUNCTIONS[window_type]
            window = window_func(self.fft_size)

            return signal * window

        except Exception as e:
            logger.warning(f"[FFTProcessor] Erreur application fenêtre {window_type}: {e}")
            return signal

    def _detect_peaks_real(self, amplitude: np.ndarray, frequencies: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Détecte les pics dans le spectre avec scipy.signal

        Retourne:
            Tuple (indices_pics, données_pics)
        """
        try:
            import scipy.signal

            # Méthode 1: Détection basique avec seuil adaptatif
            # Seuil = médiane + écart-type * facteur
            median = np.median(amplitude)
            std_dev = np.std(amplitude)
            threshold = median + (3 * std_dev)

            # Méthode 2: Utiliser scipy.signal.find_peaks
            peaks, properties = scipy.signal.find_peaks(
                amplitude,
                height=threshold,
                distance=10,  # Minimum 10 points entre pics
                prominence=1.5  # Minimum de prominence
            )

            # Extraire les données des pics
            peak_frequencies = frequencies[peaks]
            peak_amplitudes = amplitude[peaks]

            return peaks, {
                'frequencies': peak_frequencies,
                'amplitudes': peak_amplitudes,
                'count': len(peaks),
                'threshold': threshold,
                'properties': properties
            }

        except Exception as e:
            logger.warning(f"[FFTProcessor] Erreur détection pics: {e}")
            # Fallback: détection simple manuelle
            return self._detect_peaks_simple(amplitude, frequencies)

    def _detect_peaks_simple(self, amplitude: np.ndarray, frequencies: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Détection de pics simple sans scipy.signal (fallback)
        """
        # Calculer le seuil basé sur la médiane
        median = np.median(amplitude)
        std_dev = np.std(amplitude)
        threshold = median + (2 * std_dev)

        # Détecter les pics locaux
        peaks = []
        for i in range(1, len(amplitude) - 1):
            if (amplitude[i] > amplitude[i-1] and
                amplitude[i] > amplitude[i+1] and
                amplitude[i] > threshold):
                peaks.append(i)

        peaks = np.array(peaks)

        return peaks, {
            'frequencies': frequencies[peaks] if len(peaks) > 0 else np.array([]),
            'amplitudes': amplitude[peaks] if len(peaks) > 0 else np.array([]),
            'count': len(peaks),
            'threshold': threshold,
            'properties': {}
        }

    def analyze_frequency_band(self, signal: np.ndarray, freq_min: float, freq_max: float) -> Dict[str, Any]:
        """
        Analyse une bande de fréquence spécifique

        Args:
            signal: Signal d'entrée
            freq_min: Fréquence minimale (Hz)
            freq_max: Fréquence maximale (Hz)

        Retourne:
            Dictionnaire avec les résultats d'analyse
        """
        result = self.compute_fft(signal)

        # Filtrer les fréquences dans la bande
        mask = (result.frequency_hz >= freq_min) & (result.frequency_hz <= freq_max)

        band_freqs = result.frequency_hz[mask]
        band_amps = result.amplitude[mask]

        if len(band_freqs) == 0:
            return {
                'empty': True,
                'message': 'No data in frequency band'
            }

        return {
            'band': (freq_min, freq_max),
            'frequencies': band_freqs,
            'amplitudes': band_amps,
            'avg_amplitude': np.mean(band_amps),
            'max_amplitude': np.max(band_amps),
            'min_amplitude': np.min(band_amps),
            'total_power': np.sum(band_amps ** 2),
            'noise_floor': np.median(band_amps),
            'empty': False
        }

    def detect_modulation_type(self, peak_frequencies: np.ndarray, peak_amplitudes: np.ndarray) -> str:
        """
        Détecte le type de modulation basé sur les pics

        Retourne:
            Type de modulation détecté
        """
        if len(peak_frequencies) == 0:
            return "silence"

        # Calculer la distribution des amplitudes
        sorted_idx = np.argsort(peak_amplitudes)[::-1]
        top_freqs = peak_frequencies[sorted_idx[:3]]
        top_amps = peak_amplitudes[sorted_idx[:3]]

        # Analyse de la bande
        band_width = np.max(top_freqs) - np.min(top_freqs)

        if band_width < 100:  # < 100 Hz
            return "CW (Continuous Wave)"
        elif band_width < 5000:  # < 5 kHz
            return "Narrowband (AM/FM)"
        elif band_width < 50000:  # < 50 kHz
            return "Wideband (FM/SSB)"
        else:
            return "Broadband"

    def compute_spectrogram(self, signal: np.ndarray, hop_length: int = None, n_fft: int = None) -> np.ndarray:
        """
        Calcule un spectrogramme (si scipy disponible)

        Args:
            signal: Signal d'entrée
            hop_length: Taille du saut entre trames
            n_fft: Taille de la FFT

        Retourne:
            Matrice du spectrogramme
        """
        try:
            import scipy.signal

            if hop_length is None:
                hop_length = self.fft_size // 4
            if n_fft is None:
                n_fft = self.fft_size

            # Utiliser spectrogram de scipy
            frequencies, times, Sxx = scipy.signal.spectrogram(
                signal,
                fs=self.sampling_rate,
                nperseg=n_fft,
                noverlap=n_fft - hop_length,
                window='hann'
            )

            return {
                'frequencies': frequencies,
                'times': times,
                'spectrogram': Sxx,
                'metadata': {
                    'n_fft': n_fft,
                    'hop_length': hop_length,
                    'sampling_rate': self.sampling_rate
                }
            }

        except Exception as e:
            logger.warning(f"[FFTProcessor] Erreur calcul spectrogramme: {e}")
            return None

    def compare_with_reference(self, signal: np.ndarray, reference_signal: np.ndarray) -> Dict[str, Any]:
        """
        Compare un signal avec une référence

        Args:
            signal: Signal à comparer
            reference_signal: Signal de référence

        Retourne:
            Dictionnaire avec les métriques de comparaison
        """
        result = self.compute_fft(signal)
        ref_result = self.compute_fft(reference_signal)

        # Calculer la corrélation
        correlation = np.corrcoef(result.magnitude, ref_result.magnitude)[0, 1]

        # Calculer la distance euclidienne
        distance = np.linalg.norm(result.magnitude - ref_result.magnitude)

        # Calculer le nombre de pics communs
        common_peaks = len(set(result.peak_frequencies) & set(ref_result.peak_frequencies))

        return {
            'correlation': float(correlation),
            'euclidean_distance': float(distance),
            'common_peaks': common_peaks,
            'total_peaks_signal': len(result.peak_frequencies),
            'total_peaks_reference': len(ref_result.peak_frequencies),
            'similarity': 1.0 / (1.0 + distance)  # Score de similarité
        }


# ============================================================================
# FACTORY FUNCTION ET UTILITAIRES
# ============================================================================

def create_fft_processor(sampling_rate: float = 48000, fft_size: int = 1024) -> FFTRealProcessor:
    """
    Crée une instance de FFTRealProcessor

    Args:
        sampling_rate: Fréquence d'échantillonnage
        fft_size: Taille de la FFT

    Retourne:
        Instance FFTRealProcessor
    """
    return FFTRealProcessor(sampling_rate=sampling_rate, fft_size=fft_size)


def generate_test_signal(frequency: float = 1000.0, duration: float = 1.0,
                         sampling_rate: float = 48000, with_noise: bool = True) -> np.ndarray:
    """
    Génère un signal de test pour démonstration

    Args:
        frequency: Fréquence du signal (Hz)
        duration: Durée en secondes
        sampling_rate: Fréquence d'échantillonnage
        with_noise: Ajouter du bruit

    Retourne:
        Signal généré (numpy array)
    """
    t = np.linspace(0, duration, int(sampling_rate * duration))
    signal = np.sin(2 * np.pi * frequency * t)

    if with_noise:
        # Ajouter du bruit gaussien
        noise = np.random.normal(0, 0.1, len(signal))
        signal = signal + noise

    return signal


# ============================================================================
# DÉMONSTRATION
# ============================================================================

async def demo_fft_processor():
    """
    Démonstration de l'utilisation du FFTRealProcessor
    """
    print("=== Démonstration FFT Real Processor ===\n")

    # 1. Générer un signal de test
    print("1. Génération d'un signal de test (1000 Hz + bruit)...")
    signal = generate_test_signal(frequency=1000.0, duration=1.0, with_noise=True)

    # 2. Créer le processeur FFT
    print("2. Création du processeur FFT...")
    processor = create_fft_processor(sampling_rate=48000, fft_size=1024)

    # 3. Calculer la FFT
    print("3. Calcul de la FFT réelle...")
    result = processor.compute_fft(signal, window='hann')

    print(f"  - Taille du spectre: {len(result.frequency_hz)} points")
    print(f"  - Pics détectés: {len(result.peaks)}")
    print(f"  - Fréquence max: {result.frequency_hz[np.argmax(result.amplitude)]:.1f} Hz")
    print(f"  - Amplitude max: {np.max(result.amplitude):.3f}")

    # 4. Afficher les pics détectés
    if len(result.peaks) > 0:
        print("\n4. Pics détectés:")
        for i, (freq, amp) in enumerate(zip(result.peak_frequencies, result.peak_amplitudes)):
            print(f"  - Pic {i+1}: {freq:.1f} Hz (amp: {amp:.3f})")

    # 5. Analyse de bande
    print("\n5. Analyse de bande (900-1100 Hz)...")
    band_analysis = processor.analyze_frequency_band(signal, 900, 1100)

    if not band_analysis['empty']:
        print(f"  - Puissance totale: {band_analysis['total_power']:.3f}")
        print(f"  - Amplitude moyenne: {band_analysis['avg_amplitude']:.3f}")
        print(f"  - Niveau de bruit: {band_analysis['noise_floor']:.3f}")

    # 6. Détection de modulation
    print("\n6. Détection de modulation...")
    modulation = processor.detect_modulation_type(result.peak_frequencies, result.peak_amplitudes)
    print(f"  - Type détecté: {modulation}")

    # 7. Tester avec plusieurs fenêtres
    print("\n7. Comparaison avec plusieurs fenêtres...")
    windows = ['hann', 'hamming', 'blackman']
    results_multi = processor.compute_multiple_windows(signal, windows)

    for i, (result, window) in enumerate(zip(results_multi, windows)):
        print(f"  - Fenêtre {window}: {len(result.peaks)} pics")

    print("\n=== Fin de la démonstration ===")


if __name__ == "__main__":
    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Exécuter la démo
    import asyncio
    asyncio.run(demo_fft_processor())