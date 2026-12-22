"""
Service Spectrum Analyzer - Analyse spectrale et FFT

Ce service est responsable de :
- Analyse spectrale des signaux SDR
- Calcul FFT (Fast Fourier Transform)
- Détection d'activité par fréquence
- Classification des signaux

Version modulaire adaptée pour le nouveau système SDR
"""

import logging
import numpy as np
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

logger = logging.getLogger(__name__)


class SimpleSpectrumAnalyzer:
    """Analyseur spectral simple pour les données SDR"""

    def __init__(self, db_manager: Optional[Any] = None):
        """
        Initialise l'analyseur spectral

        Args:
            db_manager: Gestionnaire de base de données (optionnel)
        """
        self.db_manager = db_manager
        self.fft_window_size = 1024
        self.sample_rate = 48000  # Hz
        self.frequency_ranges = {
            'HF': (3, 30),      # 3-30 MHz
            'VHF': (30, 300),   # 30-300 MHz
            'UHF': (300, 3000)  # 300-3000 MHz
        }

        # Configuration des bandes de fréquence à surveiller
        self.monitored_bands = [
            {'name': 'Broadcast AM', 'range': (530, 1700), 'category': 'broadcast'},
            {'name': 'Aviation', 'range': (118, 137), 'category': 'aviation'},
            {'name': 'Marine', 'range': (156, 162), 'category': 'marine'},
            {'name': 'Amateur 20m', 'range': (14.0, 14.35), 'category': 'amateur'},
            {'name': 'Amateur 40m', 'range': (7.0, 7.3), 'category': 'amateur'},
            {'name': 'Shortwave Broadcast', 'range': (5.9, 26.1), 'category': 'broadcast'}
        ]

        logger.info("[SPECTRUM] SimpleSpectrumAnalyzer initialisé")

    def _get_db_connection(self):
        """Obtient une connexion optimisée à la base de données SDR"""
        project_root = Path(__file__).parent.parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self):
        """Initialise les tables nécessaires pour l'analyse spectrale"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Table pour les résultats d'analyse spectrale
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_spectrum_analysis (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frequency_khz REAL NOT NULL,
                    analysis_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    signal_count INTEGER,
                    avg_power_db REAL,
                    max_power_db REAL,
                    activity_level TEXT,
                    band_category TEXT,
                    notes TEXT
                )
            ''')

            # Table pour les fréquences configurées
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_configured_frequencies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    khz REAL NOT NULL UNIQUE,
                    name TEXT,
                    category TEXT,
                    min_freq REAL,
                    max_freq REAL,
                    description TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Table pour les serveurs configurés
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_configured_servers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    location TEXT,
                    latitude REAL,
                    longitude REAL,
                    status TEXT DEFAULT 'unknown',
                    last_check TIMESTAMP,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Index pour les performances
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_spectrum_freq ON sdr_spectrum_analysis(frequency_khz)
            ''')

            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_spectrum_time ON sdr_spectrum_analysis(analysis_time)
            ''')

            conn.commit()
            conn.close()

            logger.info("[SPECTRUM] Tables d'analyse spectrale initialisées")

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur initialisation DB: {e}")

    def _initialize_frequencies(self):
        """Initialise les fréquences à surveiller dans la base de données"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Ajouter les bandes surveillées
            for band in self.monitored_bands:
                # Calculer la fréquence centrale
                center_freq = (band['range'][0] + band['range'][1]) / 2

                cursor.execute('''
                    INSERT OR IGNORE INTO sdr_configured_frequencies
                    (khz, name, category, min_freq, max_freq, description, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                ''', (
                    center_freq,
                    band['name'],
                    band['category'],
                    band['range'][0],
                    band['range'][1],
                    f"Bande {band['name']} - {band['range'][0]}-{band['range'][1]} MHz"
                ))

            conn.commit()
            conn.close()

            logger.info(f"[SPECTRUM] {len(self.monitored_bands)} fréquences initialisées")

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur initialisation fréquences: {e}")

    def get_frequency_list(self) -> List[Dict[str, Any]]:
        """Récupère la liste des fréquences configurées"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, khz, name, category, min_freq, max_freq, description, is_active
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
                'category': row[3],
                'min_freq': row[4],
                'max_freq': row[5],
                'description': row[6],
                'is_active': bool(row[7])
            } for row in rows]

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur récupération fréquences: {e}")
            return []

    def analyze_frequency(self, frequency_khz: float, sample_data: Optional[np.ndarray] = None) -> Dict[str, Any]:
        """Analyse une fréquence spécifique"""
        self._init_db()
        self._initialize_frequencies()

        # Générer des données simulées si aucune donnée n'est fournie
        if sample_data is None:
            sample_data = self._generate_simulated_data(frequency_khz)

        try:
            # Calculer la FFT
            fft_result = np.fft.fft(sample_data, n=self.fft_window_size)
            fft_magnitude = np.abs(fft_result)
            fft_db = 20 * np.log10(fft_magnitude + 1e-10)  # Éviter log(0)

            # Calculer les statistiques
            signal_count = self._count_signals(fft_magnitude)
            avg_power = np.mean(fft_db)
            max_power = np.max(fft_db)

            # Déterminer le niveau d'activité
            activity_level = self._determine_activity_level(signal_count, avg_power)

            # Sauvegarder dans la base de données
            self._save_analysis_result(frequency_khz, signal_count, avg_power, max_power, activity_level)

            return {
                'frequency_khz': frequency_khz,
                'signal_count': signal_count,
                'avg_power_db': float(avg_power),
                'max_power_db': float(max_power),
                'activity_level': activity_level,
                'timestamp': datetime.utcnow().isoformat(),
                'fft_data': fft_db.tolist()[:100]  # Échantillon pour éviter les données trop volumineuses
            }

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur analyse fréquence {frequency_khz}: {e}")
            return {
                'frequency_khz': frequency_khz,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def _generate_simulated_data(self, frequency_khz: float) -> np.ndarray:
        """Génère des données simulées pour une fréquence donnée"""
        # Simuler différents niveaux d'activité selon la fréquence
        if frequency_khz < 1000:  # HF - plus d'activité
            amplitude = 5.0
            noise_level = 0.5
            signal_count = 10
        elif frequency_khz < 3000:  # VHF - activité modérée
            amplitude = 3.0
            noise_level = 0.3
            signal_count = 5
        else:  # UHF - moins d'activité
            amplitude = 1.0
            noise_level = 0.1
            signal_count = 2

        # Générer un signal avec du bruit
        t = np.linspace(0, 1, self.fft_window_size)
        signal = np.zeros_like(t)

        # Ajouter plusieurs signaux sinusoïdaux
        for i in range(signal_count):
            freq = frequency_khz + (i * 0.1)  # Décalage pour simuler plusieurs signaux
            signal += amplitude * np.sin(2 * np.pi * freq * t)

        # Ajouter du bruit
        signal += noise_level * np.random.randn(len(t))

        return signal

    def _count_signals(self, fft_magnitude: np.ndarray) -> int:
        """Compte le nombre de signaux significatifs dans le spectre"""
        # Calculer le seuil basé sur le bruit
        noise_floor = np.median(fft_magnitude)
        threshold = noise_floor * 3  # 3x le niveau de bruit

        # Compter les pics au-dessus du seuil
        peaks, _ = self._find_peaks(fft_magnitude, threshold)
        return len(peaks)

    def _find_peaks(self, data: np.ndarray, threshold: float) -> Tuple[np.ndarray, np.ndarray]:
        """Trouve les pics dans les données (implémentation simple)"""
        peaks = []
        peak_values = []

        for i in range(1, len(data) - 1):
            if data[i] > threshold and data[i] > data[i-1] and data[i] > data[i+1]:
                peaks.append(i)
                peak_values.append(data[i])

        return np.array(peaks), np.array(peak_values)

    def _determine_activity_level(self, signal_count: int, avg_power: float) -> str:
        """Détermine le niveau d'activité"""
        if signal_count == 0:
            return 'none'
        elif signal_count <= 2 and avg_power < -20:
            return 'low'
        elif signal_count <= 5 and avg_power < -10:
            return 'medium'
        elif signal_count <= 10:
            return 'high'
        else:
            return 'very_high'

    def _save_analysis_result(
        self, frequency_khz: float, signal_count: int,
        avg_power: float, max_power: float, activity_level: str
    ):
        """Sauvegarde les résultats d'analyse dans la base de données"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                INSERT INTO sdr_spectrum_analysis
                (frequency_khz, signal_count, avg_power_db, max_power_db, activity_level)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                frequency_khz,
                signal_count,
                avg_power,
                max_power,
                activity_level
            ))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur sauvegarde analyse: {e}")

    def get_recent_analysis(self, frequency_khz: float, limit: int = 10) -> List[Dict[str, Any]]:
        """Récupère les analyses récentes pour une fréquence"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT analysis_time, signal_count, avg_power_db, activity_level
                FROM sdr_spectrum_analysis
                WHERE frequency_khz = ?
                ORDER BY analysis_time DESC
                LIMIT ?
            ''', (frequency_khz, limit))

            rows = cursor.fetchall()
            conn.close()

            return [{
                'timestamp': row[0],
                'signal_count': row[1],
                'avg_power_db': row[2],
                'activity_level': row[3]
            } for row in rows]

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur récupération analyse récente: {e}")
            return []

    def get_activity_summary(self) -> Dict[str, Any]:
        """Retourne un résumé de l'activité sur toutes les fréquences"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Récupérer les dernières analyses pour chaque fréquence
            cursor.execute('''
                WITH latest_analysis AS (
                    SELECT
                        frequency_khz,
                        signal_count,
                        avg_power_db,
                        activity_level,
                        analysis_time,
                        ROW_NUMBER() OVER (PARTITION BY frequency_khz ORDER BY analysis_time DESC) as rn
                    FROM sdr_spectrum_analysis
                )
                SELECT
                    frequency_khz,
                    signal_count,
                    avg_power_db,
                    activity_level,
                    analysis_time
                FROM latest_analysis
                WHERE rn = 1
            ''')

            rows = cursor.fetchall()
            conn.close()

            # Calculer les statistiques
            total_frequencies = len(rows)
            active_frequencies = sum(1 for row in rows if row[3] != 'none')
            high_activity = sum(1 for row in rows if row[3] in ['high', 'very_high'])

            avg_signal_count = np.mean([row[1] for row in rows]) if rows else 0
            avg_power = np.mean([row[2] for row in rows]) if rows else 0

            return {
                'total_frequencies': total_frequencies,
                'active_frequencies': active_frequencies,
                'high_activity_frequencies': high_activity,
                'avg_signal_count': float(avg_signal_count),
                'avg_power_db': float(avg_power),
                'activity_rate': active_frequencies / total_frequencies if total_frequencies > 0 else 0,
                'last_update': max([row[4] for row in rows]) if rows else None
            }

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur résumé activité: {e}")
            return {
                'error': str(e)
            }

    def get_activity_by_category(self) -> Dict[str, Any]:
        """Retourne l'activité par catégorie de fréquence"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    f.category,
                    COUNT(a.frequency_khz) as analysis_count,
                    AVG(a.signal_count) as avg_signal_count,
                    AVG(a.avg_power_db) as avg_power_db
                FROM sdr_spectrum_analysis a
                JOIN sdr_configured_frequencies f ON a.frequency_khz = f.khz
                GROUP BY f.category
            ''')

            rows = cursor.fetchall()
            conn.close()

            result = {}
            for row in rows:
                result[row[0]] = {
                    'analysis_count': row[1],
                    'avg_signal_count': float(row[2]),
                    'avg_power_db': float(row[3])
                }

            return result

        except Exception as e:
            logger.error(f"[SPECTRUM] Erreur activité par catégorie: {e}")
            return {}

    def scan_all_frequencies(self) -> Dict[float, Dict[str, Any]]:
        """Analyse toutes les fréquences configurées"""
        self._init_db()
        self._initialize_frequencies()

        frequencies = self.get_frequency_list()
        results = {}

        for freq in frequencies:
            freq_khz = freq['khz']
            result = self.analyze_frequency(freq_khz)
            results[freq_khz] = result

        logger.info(f"[SPECTRUM] Analyse complète de {len(results)} fréquences terminée")
        return results