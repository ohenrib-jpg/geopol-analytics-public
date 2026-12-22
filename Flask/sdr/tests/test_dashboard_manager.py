"""
Tests unitaires pour DashboardManager

Ce module teste les fonctionnalités du gestionnaire de dashboard SDR
"""

import unittest
import sqlite3
import tempfile
import os
from pathlib import Path
from unittest.mock import MagicMock
from datetime import datetime, timedelta

# Ajouter le chemin du projet
project_root = Path(__file__).parent.parent.parent.parent.parent
if str(project_root) not in os.sys.path:
    os.sys.path.insert(0, str(project_root))

from Flask.sdr.services.dashboard_manager import DashboardManager, DashboardSummary


class TestDashboardManager(unittest.TestCase):
    """Tests pour DashboardManager"""

    def setUp(self):
        """Configuration des tests"""
        # Créer une base de données temporaire
        self.db_file = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.db_file.close()

        # Créer un mock pour db_manager
        self.mock_db_manager = MagicMock()
        self.mock_db_manager.get_connection.return_value = sqlite3.connect(self.db_file.name)

        # Créer un mock pour sdr_analyzer
        self.mock_analyzer = MagicMock()
        self.mock_analyzer.get_activity_summary.return_value = {
            'total_frequencies': 10,
            'active_frequencies': 7,
            'activity_rate': 0.7
        }

        # Initialiser le dashboard manager
        self.dashboard_manager = DashboardManager(self.mock_db_manager, self.mock_analyzer)

        # Initialiser la base de données avec des données de test
        self._setup_test_data()

    def tearDown(self):
        """Nettoyage après les tests"""
        # Fermer la connexion et supprimer la base de données temporaire
        if hasattr(self, 'db_file') and os.path.exists(self.db_file.name):
            os.unlink(self.db_file.name)

    def _setup_test_data(self):
        """Initialise la base de données avec des données de test"""
        conn = self.mock_db_manager.get_connection()
        cursor = conn.cursor()

        # Créer les tables
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS websdr_servers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                location TEXT,
                country TEXT,
                latitude REAL,
                longitude REAL,
                freq_range TEXT,
                status TEXT DEFAULT 'unknown',
                last_check TIMESTAMP,
                response_time REAL,
                availability REAL DEFAULT 1.0,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Insérer des serveurs de test
        servers = [
            ('University of Twente WebSDR', 'http://websdr.ewi.utwente.nl:8901/', 'Netherlands', 'online', 0.8),
            ('Goonhilly WebSDR', 'http://websdr.goonhilly.org:8901/', 'UK', 'online', 1.2),
            ('Hack Green WebSDR', 'http://hackgreensdr.org:8901/', 'UK', 'offline', None),
            ('PA3FWM WebSDR', 'http://websdr.pa3fwm.nl:8901/', 'Netherlands', 'timeout', None),
            ('R4UAB WebSDR', 'http://websdr.r4uab.ru/', 'Russia', 'online', 2.5),
            ('Test Server', 'http://test.example.com/', 'Germany', 'error', None)
        ]

        now = datetime.utcnow()
        for name, url, country, status, response_time in servers:
            cursor.execute('''
                INSERT INTO websdr_servers
                (name, url, location, country, latitude, longitude, status, last_check, response_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (name, url, f'{name} Location', country, 0.0, 0.0, status, now.isoformat(), response_time))

        conn.commit()
        conn.close()

    def test_initialization(self):
        """Test l'initialisation du DashboardManager"""
        self.assertIsNotNone(self.dashboard_manager)
        self.assertEqual(self.dashboard_manager.db_manager, self.mock_db_manager)
        self.assertEqual(self.dashboard_manager.sdr_analyzer, self.mock_analyzer)
        self.assertGreater(len(self.dashboard_manager.geopolitical_zones), 0)

    def test_get_dashboard_summary(self):
        """Test la récupération du résumé du dashboard"""
        summary = self.dashboard_manager.get_dashboard_summary()

        self.assertIsInstance(summary, DashboardSummary)
        self.assertIsNotNone(summary.global_metrics)
        self.assertIsNotNone(summary.zone_metrics)
        self.assertIsNotNone(summary.recent_anomalies)
        self.assertIsNotNone(summary.timeline)

    def test_get_global_metrics(self):
        """Test la récupération des métriques globales"""
        global_metrics = self.dashboard_manager._get_global_metrics()

        self.assertIn('websdr', global_metrics)
        self.assertIn('spectrum', global_metrics)
        self.assertIn('overall_availability', global_metrics)

        # Vérifier les métriques WebSDR
        websdr = global_metrics['websdr']
        self.assertEqual(websdr['total_servers'], 6)
        self.assertEqual(websdr['online'], 3)
        self.assertEqual(websdr['availability_rate'], 0.5)

        # Vérifier les métriques spectrum
        spectrum = global_metrics['spectrum']
        self.assertEqual(spectrum['total_frequencies'], 10)
        self.assertEqual(spectrum['active_frequencies'], 7)

    def test_get_websdr_metrics(self):
        """Test la récupération des métriques WebSDR"""
        metrics = self.dashboard_manager._get_websdr_metrics()

        self.assertEqual(metrics['total_servers'], 6)
        self.assertEqual(metrics['online'], 3)
        self.assertEqual(metrics['offline'], 1)
        self.assertEqual(metrics['timeout'], 1)
        self.assertEqual(metrics['error'], 1)
        self.assertAlmostEqual(metrics['availability_rate'], 0.5, places=2)

    def test_get_spectrum_metrics(self):
        """Test la récupération des métriques spectrales"""
        metrics = self.dashboard_manager._get_spectrum_metrics()

        self.assertEqual(metrics['total_frequencies'], 10)
        self.assertEqual(metrics['active_frequencies'], 7)
        self.assertEqual(metrics['activity_rate'], 0.7)

    def test_get_zone_metrics(self):
        """Test la récupération des métriques par zone"""
        zone_metrics = self.dashboard_manager._get_zone_metrics()

        self.assertIn('Europe', zone_metrics)
        self.assertIn('Asia', zone_metrics)

        # Vérifier les métriques pour l'Europe
        europe = zone_metrics['Europe']
        self.assertEqual(europe['total_servers'], 4)  # 2 UK + 2 Netherlands
        self.assertEqual(europe['online'], 2)

    def test_get_timeline_data(self):
        """Test la génération des données de timeline"""
        timeline = self.dashboard_manager.get_timeline_data(hours=1, interval_minutes=30)

        self.assertGreater(len(timeline), 0)
        self.assertIn('timestamp', timeline[0])
        self.assertIn('active_stations', timeline[0])
        self.assertIn('availability_rate', timeline[0])

    def test_get_recent_anomalies(self):
        """Test la récupération des anomalies récentes"""
        anomalies = self.dashboard_manager._get_recent_anomalies(limit=10)

        self.assertGreater(len(anomalies), 0)
        self.assertIn('server_name', anomalies[0])
        self.assertIn('status', anomalies[0])
        self.assertIn('severity', anomalies[0])

        # Vérifier que les anomalies critiques sont détectées
        critical_anomalies = [a for a in anomalies if a['severity'] == 'critical']
        self.assertGreater(len(critical_anomalies), 0)

    def test_determine_anomaly_severity(self):
        """Test la détermination de la sévérité des anomalies"""
        critical = self.dashboard_manager._determine_anomaly_severity('error', None)
        high = self.dashboard_manager._determine_anomaly_severity('timeout', 6.0)
        medium = self.dashboard_manager._determine_anomaly_severity('offline', None)
        low = self.dashboard_manager._determine_anomaly_severity('timeout', 0.5)

        self.assertEqual(critical, 'critical')
        self.assertEqual(high, 'high')
        self.assertEqual(medium, 'medium')
        self.assertEqual(low, 'low')

    def test_get_zone_distribution(self):
        """Test la distribution par zone"""
        distribution = self.dashboard_manager.get_zone_distribution()

        self.assertIn('labels', distribution)
        self.assertIn('values', distribution)
        self.assertEqual(len(distribution['labels']), len(distribution['values']))

        # Vérifier que l'Europe est incluse
        self.assertIn('Europe', distribution['labels'])

    def test_get_status_distribution(self):
        """Test la distribution des statuts"""
        distribution = self.dashboard_manager.get_status_distribution()

        self.assertIn('labels', distribution)
        self.assertIn('values', distribution)
        self.assertIn('colors', distribution)

        # Vérifier que les statuts sont présents
        self.assertIn('online', distribution['labels'])
        self.assertIn('offline', distribution['labels'])

    def test_get_availability_trend(self):
        """Test la tendance de disponibilité"""
        trend = self.dashboard_manager.get_availability_trend(hours=24)

        self.assertIsInstance(trend, list)
        if len(trend) > 0:
            self.assertIn('timestamp', trend[0])
            self.assertIn('availability_rate', trend[0])

    def test_get_anomaly_timeline(self):
        """Test la timeline des anomalies"""
        timeline = self.dashboard_manager.get_anomaly_timeline(hours=24)

        self.assertIsInstance(timeline, list)
        if len(timeline) > 0:
            self.assertIn('timestamp', timeline[0])
            self.assertIn('total_count', timeline[0])
            self.assertIn('critical_count', timeline[0])

    def test_get_server_health_map(self):
        """Test la carte de santé des serveurs"""
        health_map = self.dashboard_manager.get_server_health_map()

        self.assertGreater(len(health_map), 0)
        self.assertIn('name', health_map[0])
        self.assertIn('lat', health_map[0])
        self.assertIn('lon', health_map[0])
        self.assertIn('status', health_map[0])
        self.assertIn('activity_level', health_map[0])

    def test_get_detailed_server_report(self):
        """Test le rapport détaillé d'un serveur"""
        # Utiliser un serveur existant
        report = self.dashboard_manager.get_detailed_server_report('http://websdr.ewi.utwente.nl:8901/')

        self.assertIsNotNone(report)
        self.assertEqual(report['name'], 'University of Twente WebSDR')
        self.assertEqual(report['country'], 'Netherlands')
        self.assertIn('health_score', report)

    def test_calculate_health_score(self):
        """Test le calcul du score de santé"""
        online_score = self.dashboard_manager._calculate_health_score('online', 0.5)
        offline_score = self.dashboard_manager._calculate_health_score('offline', None)
        error_score = self.dashboard_manager._calculate_health_score('error', None)

        self.assertGreater(online_score, 80)
        self.assertEqual(offline_score, 30)
        self.assertEqual(error_score, 10)


if __name__ == '__main__':
    unittest.main()