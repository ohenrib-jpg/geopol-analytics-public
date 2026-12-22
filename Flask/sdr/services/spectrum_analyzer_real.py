"""
Spectrum Analyzer Real - Analyse spectrale en temps réel avec FFT réelle

Ce service est une version améliorée de SpectrumAnalyzer qui utilise :
- WebSDRClient pour récupérer les données depuis des serveurs publics
- FFTRealProcessor pour le calcul FFT réel avec scipy
- SignalDetector pour la détection avancée de signaux

Remplace la simulation par une vraie analyse spectrale.
"""

import logging
import asyncio
import numpy as np
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional, Union
from dataclasses import dataclass

# Import des nouveaux services
try:
    from .websdr_client import WebSDRClient, WebSDRSimpleScanner
    from .fft_processor import FFTRealProcessor, create_fft_processor
    from .signal_detector import SignalDetector, create_signal_detector, SignalType
    NEW_SERVICES_AVAILABLE = True
except ImportError:
    NEW_SERVICES_AVAILABLE = False
    logger = logging.getLogger(__name__)
    logger.warning("[SpectrumReal] Nouveaux services non disponibles, fallback mode simulation")

logger = logging.getLogger(__name__)


@dataclass
class RealSpectrumResult:
    """Résultat d'analyse spectrale réelle"""
    frequency_hz: np.ndarray
    amplitude: np.ndarray
    fft_bins: np.ndarray
    detected_signals: List[Dict[str, Any]]
    noise_floor: float
    dynamic_range: float
    activity_level: str
    server_info: Dict[str, Any]
    timestamp: str


class SpectrumAnalyzerReal:
    """
    Analyseur spectral temps réel avec FFT réelle
    """

    def __init__(self, db_manager: Optional[Any] = None,
                 use_websocket: bool = True,
                 default_server: str = None):
        """
        Initialise l'analyseur spectral réel

        Args:
            db_manager: Gestionnaire de base de données
            use_websocket: Utiliser WebSocket pour les données temps réel
            default_server: Serveur OpenWebRX par défaut
        """
        self.db_manager = db_manager
        self.use_websocket = use_websocket
        self.default_server = default_server

        # Services
        self.websdr_client: Optional[WebSDRClient] = None
        self.fft_processor: Optional[FFTRealProcessor] = None
        self.signal_detector: Optional[SignalDetector] = None

        # Cache des données récentes
        self.recent_spectrums: List[RealSpectrumResult] = []
        self.max_cache_size = 50

        # Configuration
        self.sampling_rate = 48000
        self.fft_size = 1024
        self.scan_interval = 5.0  # secondes
        self.is_scanning = False

        # Initialisation
        if NEW_SERVICES_AVAILABLE:
            self._initialize_services()
        else:
            self._initialize_fallback()

        logger.info(f"[SpectrumReal] Analyseur spectral réel initialisé (WebSocket: {use_websocket})")

    def _initialize_services(self):
        """Initialise les nouveaux services"""
        try:
            # WebSDR Client
            if self.default_server:
                # Trouver la configuration du serveur
                from .websdr_client import WebSDRClient
                for server in WebSDRClient.PUBLIC_SERVERS:
                    if server['name'].lower() == self.default_server.lower():
                        self.websdr_client = WebSDRClient(server)
                        break
                if not self.websdr_client:
                    self.websdr_client = WebSDRClient()
            else:
                self.websdr_client = WebSDRClient()

            # FFT Processor
            self.fft_processor = create_fft_processor(
                sampling_rate=self.sampling_rate,
                fft_size=self.fft_size
            )

            # Signal Detector
            self.signal_detector = create_signal_detector(sampling_rate=self.sampling_rate)

            logger.info("[SpectrumReal] Services réels initialisés avec succès")

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur initialisation services: {e}")
            self._initialize_fallback()

    def _initialize_fallback(self):
        """Initialise le mode fallback (simulation)"""
        global NEW_SERVICES_AVAILABLE
        NEW_SERVICES_AVAILABLE = False

        logger.warning("[SpectrumReal] Activation du mode fallback (simulation)")

    def _get_db_connection(self):
        """Obtient une connexion optimisée à la base de données"""
        if self.db_manager:
            return self.db_manager.get_connection()

        # Fallback: connexion directe si pas de db_manager
        project_root = Path(__file__).parent.parent.parent.parent.parent
        db_path = project_root / 'sqlite' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self):
        """Initialise les tables nécessaires"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Table pour les analyses spectrales réelles
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_real_spectrum (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    frequency_hz REAL,
                    amplitude REAL,
                    fft_bins BLOB,
                    noise_floor REAL,
                    dynamic_range REAL,
                    activity_level TEXT,
                    server_name TEXT,
                    signal_count INTEGER
                )
            ''')

            # Table pour les signaux détectés
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_detected_signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    spectrum_id INTEGER,
                    frequency_hz REAL,
                    amplitude REAL,
                    bandwidth_hz REAL,
                    signal_type TEXT,
                    confidence REAL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (spectrum_id) REFERENCES sdr_real_spectrum(id)
                )
            ''')

            # Index
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_real_spectrum_time ON sdr_real_spectrum(timestamp)
            ''')

            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_detected_freq ON sdr_detected_signals(frequency_hz)
            ''')

            conn.commit()
            conn.close()

            logger.info("[SpectrumReal] Tables database initialisées")

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur initialisation DB: {e}")

    async def analyze_frequency_real(self, frequency_hz: float = None, duration: float = 1.0) -> Optional[RealSpectrumResult]:
        """
        Analyse une fréquence en temps réel avec FFT réelle

        Args:
            frequency_hz: Fréquence à surveiller (si None, scan complet)
            duration: Durée de l'échantillonnage

        Retourne:
            Résultat d'analyse ou None si erreur
        """
        if not NEW_SERVICES_AVAILABLE:
            # Fallback mode simulation
            return self._analyze_frequency_simulation(frequency_hz, duration)

        try:
            self._init_db()

            # 1. Récupérer les données depuis le serveur WebSDR
            if self.use_websocket and self.websdr_client:
                fft_data = await self.websdr_client.get_fft_from_server(
                    frequency_hz=frequency_hz,
                    duration=duration
                )

                if fft_data is None:
                    logger.warning("[SpectrumReal] Impossible de récupérer les données, utilisation générateur")
                    fft_bins = self._generate_realistic_fft(frequency_hz)
                else:
                    fft_bins = fft_data['fft_bins']
                    server_info = fft_data.get('server', 'Unknown')
            else:
                # Mode génération (fallback si pas de serveur)
                fft_bins = self._generate_realistic_fft(frequency_hz)
                server_info = "Simulation (no server)"

            # 2. Calculer la FFT réelle
            if self.fft_processor:
                fft_result = self.fft_processor.compute_fft(fft_bins, window='hann')
            else:
                raise ImportError("FFT processor non disponible")

            # 3. Détecter les signaux
            if self.signal_detector:
                spectrum_analysis = self.signal_detector.analyze_spectrum(
                    fft_result.amplitude,
                    fft_result.frequency_hz
                )

                # Convertir les signaux détectés en format dict
                detected_signals = []
                for signal in spectrum_analysis.detected_signals:
                    detected_signals.append({
                        'frequency_hz': signal.frequency_hz,
                        'amplitude': signal.amplitude,
                        'bandwidth_hz': signal.bandwidth_hz,
                        'signal_type': signal.signal_type.value,
                        'confidence': signal.confidence,
                        'timestamp': signal.timestamp
                    })

                # Déterminer le niveau d'activité
                metrics = self.signal_detector.monitor_activity(
                    fft_result.amplitude,
                    fft_result.frequency_hz
                )
                activity_level = metrics['activity_level']

                # Extraire le bruit et la plage dynamique
                noise_floor = spectrum_analysis.noise_floor
                dynamic_range = spectrum_analysis.dynamic_range

            else:
                # Fallback simple
                detected_signals = []
                noise_floor = float(np.median(fft_result.amplitude))
                dynamic_range = float(np.max(fft_result.amplitude) / noise_floor if noise_floor > 0 else 0)
                activity_level = self._determine_activity_level_simple(fft_result.amplitude)

            # 4. Créer le résultat
            result = RealSpectrumResult(
                frequency_hz=fft_result.frequency_hz,
                amplitude=fft_result.amplitude,
                fft_bins=fft_bins,
                detected_signals=detected_signals,
                noise_floor=noise_floor,
                dynamic_range=dynamic_range,
                activity_level=activity_level,
                server_info={
                    'name': server_info,
                    'url': self.websdr_client.server_config['http_url'] if self.websdr_client else 'Unknown',
                    'timestamp': datetime.utcnow().isoformat()
                },
                timestamp=datetime.utcnow().isoformat()
            )

            # 5. Sauvegarder dans le cache
            self._add_to_cache(result)

            # 6. Sauvegarder dans la base de données
            self._save_analysis_result(result)

            logger.info(f"[SpectrumReal] Analyse complétée: {len(detected_signals)} signaux détectés")

            return result

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur analyse réelle: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _generate_realistic_fft(self, frequency_hz: Optional[float] = None) -> np.ndarray:
        """
        Génère une FFT réaliste (simulation si aucun serveur disponible)
        """
        # Générer un spectre avec quelques pics
        n_points = self.fft_size // 2
        fft_bins = np.random.randn(n_points) * 0.5  # Bruit de base

        # Ajouter des pics réalistes
        if frequency_hz:
            # Ajouter un pic à la fréquence demandée
            freq_idx = min(int(frequency_hz * n_points / self.sampling_rate), n_points - 1)
            fft_bins[freq_idx-5:freq_idx+5] = 20.0
        else:
            # Ajouter plusieurs pics aléatoires
            for _ in range(5):
                idx = np.random.randint(10, n_points-10)
                fft_bins[idx-3:idx+3] = np.random.uniform(10, 30)

        # Ajouter du bruit gaussien
        fft_bins += np.random.normal(0, 1.0, len(fft_bins))

        return np.abs(fft_bins)

    def _determine_activity_level_simple(self, amplitude: np.ndarray) -> str:
        """
        Détermine le niveau d'activité (méthode simple sans detector)
        """
        # Calculer le nombre de pics au-dessus du bruit
        median = np.median(amplitude)
        std = np.std(amplitude)
        threshold = median + 2 * std

        peaks = np.where(amplitude > threshold)[0]
        count = len(peaks)

        if count == 0:
            return 'none'
        elif count <= 2:
            return 'low'
        elif count <= 5:
            return 'medium'
        elif count <= 10:
            return 'high'
        else:
            return 'very_high'

    def _add_to_cache(self, result: RealSpectrumResult):
        """Ajoute le résultat au cache"""
        self.recent_spectrums.append(result)
        if len(self.recent_spectrums) > self.max_cache_size:
            self.recent_spectrums.pop(0)

    def _save_analysis_result(self, result: RealSpectrumResult):
        """Sauvegarde le résultat dans la base de données"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Convertir les bins FFT en bytes pour stockage
            import pickle
            fft_bins_bytes = pickle.dumps(result.fft_bins)

            # Insérer l'analyse
            cursor.execute('''
                INSERT INTO sdr_real_spectrum
                (frequency_hz, amplitude, fft_bins, noise_floor, dynamic_range,
                 activity_level, server_name, signal_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                np.mean(result.frequency_hz),
                np.mean(result.amplitude),
                fft_bins_bytes,
                result.noise_floor,
                result.dynamic_range,
                result.activity_level,
                result.server_info.get('name', 'Unknown'),
                len(result.detected_signals)
            ))

            spectrum_id = cursor.lastrowid

            # Insérer les signaux détectés
            for signal in result.detected_signals:
                cursor.execute('''
                    INSERT INTO sdr_detected_signals
                    (spectrum_id, frequency_hz, amplitude, bandwidth_hz,
                     signal_type, confidence)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    spectrum_id,
                    signal['frequency_hz'],
                    signal['amplitude'],
                    signal['bandwidth_hz'],
                    signal['signal_type'],
                    signal['confidence']
                ))

            conn.commit()
            conn.close()

            logger.debug(f"[SpectrumReal] Résultat sauvegardé (ID: {spectrum_id})")

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur sauvegarde: {e}")

    def get_recent_analyses(self, limit: int = 10) -> List[RealSpectrumResult]:
        """
        Récupère les analyses récentes du cache

        Args:
            limit: Nombre maximum d'analyses

        Retourne:
            Liste des analyses récentes
        """
        return self.recent_spectrums[-limit:]

    async def scan_all_frequencies_real(self, frequencies: List[Dict[str, Any]] = None) -> Dict[float, RealSpectrumResult]:
        """
        Scanne plusieurs fréquences en temps réel

        Args:
            frequencies: Liste des fréquences à scanner (avec id, khz, name)
                Si None, utilise les fréquences configurées dans la base

        Retourne:
            Dictionnaire {frequency_hz: result}
        """
        if frequencies is None:
            frequencies = self.get_configured_frequencies()

        results = {}

        for freq_config in frequencies:
            freq_hz = freq_config['khz'] * 1000  # Convertir kHz -> Hz

            try:
                result = await self.analyze_frequency_real(freq_hz, duration=2.0)
                if result:
                    results[freq_hz] = result
                    logger.info(f"[SpectrumReal] Scan {freq_config['name']}: {len(result.detected_signals)} signaux")
                else:
                    logger.warning(f"[SpectrumReal] Scan {freq_config['name']} échoué")

                # Délai entre les scans pour ne pas surcharger le serveur
                await asyncio.sleep(1)

            except Exception as e:
                logger.error(f"[SpectrumReal] Erreur scan {freq_config['name']}: {e}")

        return results

    def get_configured_frequencies(self) -> List[Dict[str, Any]]:
        """
        Récupère les fréquences configurées depuis la base
        """
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, khz, name, category
                FROM sdr_configured_frequencies
                WHERE is_active = 1
                ORDER BY khz
            ''')

            rows = cursor.fetchall()
            conn.close()

            return [{
                'id': row[0],
                'khz': row[1],
                'name': row[2],
                'category': row[3]
            } for row in rows]

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur récupération fréquences: {e}")
            return []

    async def get_realtime_spectrum(self, frequency_hz: float = None) -> Optional[Dict[str, Any]]:
        """
        Récupère un spectre temps réel formaté pour l'UI

        Args:
            frequency_hz: Fréquence cible (optionnel)

        Retourne:
            Dictionnaire formaté pour l'API
        """
        result = await self.analyze_frequency_real(frequency_hz, duration=1.0)

        if not result:
            return None

        return {
            'frequency_hz': frequency_hz,
            'fft_bins': result.fft_bins.tolist()[:100],  # Limiter les données
            'amplitude': result.amplitude.tolist()[:100],
            'detected_signals': result.detected_signals,
            'noise_floor': result.noise_floor,
            'dynamic_range': result.dynamic_range,
            'activity_level': result.activity_level,
            'server_info': result.server_info,
            'timestamp': result.timestamp
        }

    async def test_server_availability(self) -> Dict[str, Any]:
        """
        Teste la disponibilité du serveur WebSDR

        Retourne:
            Dictionnaire avec les résultats du test
        """
        if not self.websdr_client:
            return {'available': False, 'error': 'WebSDR client not initialized'}

        # Test HTTP
        http_ok = await self.websdr_client.test_connection_http()

        # Si HTTP OK, essayer de récupérer une FFT
        fft_ok = False
        if http_ok:
            try:
                fft_data = await self.websdr_client.get_fft_from_server(duration=2.0)
                fft_ok = fft_data is not None
            except Exception as e:
                logger.warning(f"[SpectrumReal] Erreur test FFT: {e}")

        return {
            'available': http_ok,
            'http_test': http_ok,
            'fft_test': fft_ok,
            'server': self.websdr_client.server_config['name'],
            'url': self.websdr_client.server_config['http_url']
        }

    def _analyze_frequency_simulation(self, frequency_hz: float = None, duration: float = 1.0) -> Optional[RealSpectrumResult]:
        """
        Mode fallback: simulation (copie de l'ancienne implémentation)
        """
        try:
            # Générer des données simulées
            n_points = self.fft_size // 2
            fft_bins = self._generate_realistic_fft(frequency_hz)

            # Calculer la FFT avec numpy (mode simulation)
            fft_result = np.fft.fft(fft_bins, n=self.fft_size)
            magnitude = np.abs(fft_result)[:n_points]
            amplitude = 20 * np.log10(magnitude + 1e-10)

            # Détection simple de pics
            median = np.median(amplitude)
            std = np.std(amplitude)
            threshold = median + 2 * std

            peaks = np.where(amplitude > threshold)[0]
            peak_frequencies = [float(peaks[i] * self.sampling_rate / self.fft_size) for i in range(min(5, len(peaks)))]
            peak_amplitudes = [float(amplitude[p]) for p in peaks[:5]]

            detected_signals = []
            for freq, amp in zip(peak_frequencies, peak_amplitudes):
                detected_signals.append({
                    'frequency_hz': freq,
                    'amplitude': amp,
                    'bandwidth_hz': 1000.0,
                    'signal_type': 'UNKNOWN',
                    'confidence': 0.5,
                    'timestamp': datetime.utcnow().isoformat()
                })

            # Niveau d'activité simple
            activity_level = self._determine_activity_level_simple(amplitude)

            result = RealSpectrumResult(
                frequency_hz=np.linspace(0, self.sampling_rate/2, n_points),
                amplitude=amplitude,
                fft_bins=fft_bins,
                detected_signals=detected_signals,
                noise_floor=float(median),
                dynamic_range=float(np.max(amplitude) / median if median > 0 else 0),
                activity_level=activity_level,
                server_info={'name': 'Simulation Mode', 'url': 'N/A'},
                timestamp=datetime.utcnow().isoformat()
            )

            self._add_to_cache(result)

            return result

        except Exception as e:
            logger.error(f"[SpectrumReal] Erreur simulation: {e}")
            return None


# ============================================================================
# FACTORY FUNCTION
# ============================================================================

def create_spectrum_analyzer_real(
    db_manager: Optional[Any] = None,
    use_websocket: bool = True,
    default_server: str = None
) -> SpectrumAnalyzerReal:
    """
    Crée une instance de SpectrumAnalyzerReal

    Args:
        db_manager: Gestionnaire de base de données
        use_websocket: Utiliser WebSocket pour les données temps réel
        default_server: Serveur OpenWebRX par défaut

    Retourne:
        Instance SpectrumAnalyzerReal
    """
    return SpectrumAnalyzerReal(
        db_manager=db_manager,
        use_websocket=use_websocket,
        default_server=default_server
    )


# ============================================================================
# DÉMONSTRATION
# ============================================================================

async def demo_spectrum_analyzer_real():
    """
    Démonstration de l'utilisation de SpectrumAnalyzerReal
    """
    print("=== Démonstration Spectrum Analyzer Real ===\n")

    # 1. Créer l'analyseur
    print("1. Création de l'analyseur spectral réel...")
    analyzer = create_spectrum_analyzer_real(use_websocket=True)

    # 2. Tester la disponibilité du serveur
    print("2. Test disponibilité du serveur OpenWebRX...")
    test_result = await analyzer.test_server_availability()

    print(f"  - Serveur: {test_result.get('server', 'N/A')}")
    print(f"  - HTTP test: {'✅ OK' if test_result.get('http_test') else '❌ ÉCHEC'}")
    print(f"  - FFT test: {'✅ OK' if test_result.get('fft_test') else '❌ ÉCHEC'}")

    # 3. Analyser une fréquence
    print("\n3. Analyse spectrale d'une fréquence...")
    frequency_hz = 1000000  # 1 MHz

    result = await analyzer.analyze_frequency_real(frequency_hz, duration=2.0)

    if result:
        print(f"  ✅ Analyse complétée!")
        print(f"  - Serveur: {result.server_info['name']}")
        print(f"  - Signaux détectés: {len(result.detected_signals)}")
        print(f"  - Niveau d'activité: {result.activity_level}")
        print(f"  - Niveau de bruit: {result.noise_floor:.2f}")
        print(f"  - Plage dynamique: {result.dynamic_range:.2f} dB")

        if result.detected_signals:
            print("\n  Signaux détectés:")
            for i, signal in enumerate(result.detected_signals[:3]):
                print(f"    {i+1}. {signal['frequency_hz']:.0f} Hz - {signal['signal_type']} (confiance: {signal['confidence']:.2f})")
    else:
        print("  ❌ Échec de l'analyse")

    # 4. Obtenir le spectre temps réel formaté
    print("\n4. Formatage pour UI...")
    realtime = await analyzer.get_realtime_spectrum(frequency_hz)

    if realtime:
        print(f"  ✅ Spectre formaté prêt pour UI")
        print(f"  - Échantillons FFT: {len(realtime['fft_bins'])}")
        print(f"  - Signaux: {len(realtime['detected_signals'])}")
    else:
        print("  ❌ Impossible de formater le spectre")

    print("\n=== Fin de la démonstration ===")


if __name__ == "__main__":
    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Exécuter la démo
    asyncio.run(demo_spectrum_analyzer_real())