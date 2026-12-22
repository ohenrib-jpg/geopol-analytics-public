"""
Tests unitaires pour SimpleSpectrumAnalyzer

Ce module teste les fonctionnalités de l'analyseur spectral
"""

import unittest
import sqlite3
import tempfile
import os
import numpy as np
from pathlib import Path
from unittest.mock import MagicMock
from datetime import datetime

# Ajouter le chemin du projet
project_root = Path(__file__).parent.parent.parent.parent.parent
if str(project_root) not in os.sys.path:
    os.sys.path.insert(0, str(project_root))

from Flask.sdr.services.spectrum_analyzer import SimpleSpectrumAnalyzer


class TestSimpleSpectrumAnalyzer(unittest.TestCase):
    """Tests pour SimpleSpectrumAnalyzer"""

    def setUp(self):
        """Configuration des tests"""
        # Créer une base de données temporaire
        self.db_file = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.db_file.close()

        # Créer un mock pour db_manager
        self.mock_db_manager = MagicMock()
        self.mock_db_manager.get_connection.return_value = sqlite3.connect(self.db_file.name)

        # Initialiser l'analyseur
        self.analyzer = SimpleSpectrumAnalyzer(self.mock_db_manager)

    def tearDown(self):
        """Nettoyage après les tests"""
        # Fermer la connexion et supprimer la base de données temporaire
        if hasattr(self, 'db_file') and os.path.exists(self.db_file.name):
            os.unlink(self.db_file.name)

    def test_initialization(self):
        """Test l'initialisation de l'analyseur spectral"""
        self.assertIsNotNone(self.analyzer)
        self.assertEqual(self.analyzer.db_manager, self.mock_db_manager)
        self.assertEqual(self.analyzer.fft_window_size, 1024)
        self.assertEqual(self.analyzer.sample_rate, 48000)
        self.assertGreater(len(self.analyzer.monitored_bands), 0)

    def test_database_initialization(self):
        """Test l'initialisation de la base de données"""
        # Appeler la méthode d'initialisation
        self.analyzer._init_db()

        # Vérifier que les tables ont été créées
        conn = self.mock_db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sdr_spectrum_analysis'")
        analysis_table_exists = cursor.fetchone() is not None

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sdr_configured_frequencies'")
        frequencies_table_exists = cursor.fetchone() is not None

        conn.close()

        self.assertTrue(analysis_table_exists, "La table sdr_spectrum_analysis devrait être créée")
        self.assertTrue(frequencies_table_exists, "La table sdr_configured_frequencies devrait être créée")

    def test_frequency_initialization(self):
        """Test l'initialisation des fréquences"""
        # Initialiser les fréquences
        self.analyzer._initialize_frequencies()

        # Vérifier que les fréquences ont été insérées
        conn = self.mock_db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT COUNT(*) FROM sdr_configured_frequencies')
        count = cursor.fetchone()[0]

        conn.close()

        self.assertEqual(count, len(self.analyzer.monitored_bands))

    def test_get_frequency_list(self):
        """Test la récupération de la liste des fréquences"""
        # Initialiser les fréquences d'abord
        self.analyzer._initialize_frequencies()

        # Récupérer la liste
        frequencies = self.analyzer.get_frequency_list()

        self.assertGreater(len(frequencies), 0)
        self.assertEqual(len(frequencies), len(self.analyzer.monitored_bands))

        # Vérifier la structure des données
        first_freq = frequencies[0]
        self.assertIn('id', first_freq)
        self.assertIn('khz', first_freq)
        self.assertIn('name', first_freq)
        self.assertIn('category', first_freq)

    def test_analyze_frequency(self):
        """Test l'analyse d'une fréquence"""
        # Initialiser la base de données
        self.analyzer._init_db()
        self.analyzer._initialize_frequencies()

        # Analyser une fréquence
        result = self.analyzer.analyze_frequency(7.15)  # Fréquence amateur 40m

        # Vérifier la structure du résultat
        self.assertIn('frequency_khz', result)
        self.assertIn('signal_count', result)
        self.assertIn('avg_power_db', result)
        self.assertIn('max_power_db', result)
        self.assertIn('activity_level', result)
        self.assertIn('timestamp', result)

        # Vérifier que les valeurs sont raisonnables
        self.assertGreaterEqual(result['signal_count'], 0)
        self.assertIsInstance(result['avg_power_db'], float)

    def test_generate_simulated_data(self):
        """Test la génération de données simulées"""
        # Générer des données pour différentes fréquences
        hf_data = self.analyzer._generate_simulated_data(7.15)  # HF
        vhf_data = self.analyzer._generate_simulated_data(145.5)  # VHF
        uhf_data = self.analyzer._generate_simulated_data(435.1)  # UHF

        # Vérifier que les données sont générées
        self.assertEqual(len(hf_data), self.analyzer.fft_window_size)
        self.assertEqual(len(vhf_data), self.analyzer.fft_window_size)
        self.assertEqual(len(uhf_data), self.analyzer.fft_window_size)

        # Vérifier que les données sont différentes (amplitudes différentes)
        hf_amplitude = np.max(np.abs(hf_data))
        vhf_amplitude = np.max(np.abs(vhf_data))
        uhf_amplitude = np.max(np.abs(uhf_data))

        self.assertGreater(hf_amplitude, vhf_amplitude)
        self.assertGreater(vhf_amplitude, uhf_amplitude)

    def test_count_signals(self):
        """Test le comptage des signaux"""
        # Créer des données de test
        t = np.linspace(0, 1, self.analyzer.fft_window_size)

        # Signal avec plusieurs pics
        signal = 5 * np.sin(2 * np.pi * 10 * t) + 3 * np.sin(2 * np.pi * 20 * t) + 1 * np.sin(2 * np.pi * 30 * t)
        signal += 0.5 * np.random.randn(len(t))

        # Calculer la FFT
        fft_magnitude = np.abs(np.fft.fft(signal))

        # Compter les signaux
        signal_count = self.analyzer._count_signals(fft_magnitude)

        self.assertGreaterEqual(signal_count, 2)  # Devrait détecter au moins 2 signaux

    def test_determine_activity_level(self):
        """Test la détermination du niveau d'activité"""
        # Test différents niveaux
        none_level = self.analyzer._determine_activity_level(0, -30)
        low_level = self.analyzer._determine_activity_level(1, -25)
        medium_level = self.analyzer._determine_activity_level(3, -15)
        high_level = self.analyzer._determine_activity_level(8, -5)
        very_high_level = self.analyzer._determine_activity_level(15, 0)

        self.assertEqual(none_level, 'none')
        self.assertEqual(low_level, 'low')
        self.assertEqual(medium_level, 'medium')
        self.assertEqual(high_level, 'high')
        self.assertEqual(very_high_level, 'very_high')

    def test_get_recent_analysis(self):
        """Test la récupération des analyses récentes"""
        # Initialiser et analyser une fréquence
        self.analyzer._init_db()
        self.analyzer._initialize_frequencies()
        self.analyzer.analyze_frequency(7.15)

        # Récupérer les analyses récentes
        recent = self.analyzer.get_recent_analysis(7.15, limit=5)

        self.assertGreaterEqual(len(recent), 1)
        self.assertIn('timestamp', recent[0])
        self.assertIn('signal_count', recent[0])

    def test_get_activity_summary(self):
        """Test le résumé de l'activité"""
        # Initialiser et analyser plusieurs fréquences
        self.analyzer._init_db()
        self.analyzer._initialize_frequencies()

        for freq in [7.15, 14.2, 145.5]:
            self.analyzer.analyze_frequency(freq)

        # Récupérer le résumé
        summary = self.analyzer.get_activity_summary()

        self.assertIn('total_frequencies', summary)
        self.assertIn('active_frequencies', summary)
        self.assertIn('activity_rate', summary)
        self.assertGreater(summary['total_frequencies'], 0)

    def test_scan_all_frequencies(self):
        """Test l'analyse de toutes les fréquences"""
        # Initialiser
        self.analyzer._init_db()
        self.analyzer._initialize_frequencies()

        # Analyser toutes les fréquences
        results = self.analyzer.scan_all_frequencies()

        # Vérifier que toutes les fréquences ont été analysées
        self.assertEqual(len(results), len(self.analyzer.monitored_bands))

        # Vérifier la structure des résultats
        for freq_khz, result in results.items():
            self.assertIn('signal_count', result)
            self.assertIn('activity_level', result)


if __name__ == '__main__':
    unittest.main()