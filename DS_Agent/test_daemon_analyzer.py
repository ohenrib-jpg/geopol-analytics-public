"""
Tests d'intégration pour daemon_analyzer.py — DS_Agent Phase 4

Teste:
- Initialisation du daemon avec config
- Exécution d'un cycle complet (run_cycle) avec mocks
- Orchestration des composants (Omega, RAG, Indicators, Cross, Emergent, Dispatch)
- Gestion des erreurs et fallbacks
- Génération de rapports
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
import tempfile
import shutil
import logging
from unittest.mock import MagicMock, patch, mock_open

# Patcher les imports avant d'importer DaemonAnalyzer pour éviter l'instanciation des vrais composants
mock_omega_mod = MagicMock()
mock_omega_mod.OmegaBridge = MagicMock()
mock_omega_mod.OmegaBridge.return_value = MagicMock()

mock_indicators_mod = MagicMock()
mock_indicators_mod.IndicatorsClient = MagicMock()
mock_indicators_mod.IndicatorsClient.return_value = MagicMock()

mock_rag_mod = MagicMock()
mock_rag_mod.search_rag_domains = MagicMock(return_value={'available': True, 'chunks': []})

mock_cross_mod = MagicMock()
mock_cross_mod.CrossAnalyzer = MagicMock()
mock_cross_mod.CrossAnalyzer.return_value = MagicMock(analyze=MagicMock(return_value=[]))

mock_emergent_mod = MagicMock()
mock_emergent_mod.EmergentDetector = MagicMock()
mock_emergent_mod.EmergentDetector.return_value = MagicMock(detect=MagicMock(return_value=[]))

mock_alert_mod = MagicMock()
mock_alert_mod.AlertDispatcher = MagicMock()
mock_alert_mod.AlertDispatcher.return_value = MagicMock(dispatch_many=MagicMock(return_value=0))

mock_reporter_mod = MagicMock()
mock_reporter_mod.OmegaReporter = MagicMock()
mock_reporter_mod.OmegaReporter.return_value = MagicMock()

sys.modules['omega_bridge'] = mock_omega_mod
sys.modules['indicators_client'] = mock_indicators_mod
sys.modules['rag_bridge'] = mock_rag_mod
sys.modules['cross_analyzer'] = mock_cross_mod
sys.modules['emergent_detector'] = mock_emergent_mod
sys.modules['alert_dispatcher'] = mock_alert_mod
sys.modules['omega_reporter'] = mock_reporter_mod

from daemon_analyzer import DaemonAnalyzer

# Forcer les flags à False pour éviter l'initialisation des vrais composants
import daemon_analyzer as daemon_mod
daemon_mod.OMEGA_AVAILABLE = False
daemon_mod.INDICATORS_AVAILABLE = False
daemon_mod.RAG_AVAILABLE = False
daemon_mod.CROSS_AVAILABLE = False
daemon_mod.EMERGENT_AVAILABLE = False
daemon_mod.ALERT_DISPATCHER_AVAILABLE = False
daemon_mod.REPORTER_AVAILABLE = False

logging.basicConfig(level=logging.WARNING)

# ============== MOCK DATA ==============

MOCK_OMEGA_DATA = {
    'sdr_online': 28,
    'sdr_prev': 24,
    'hot_topics': ['Ukraine', 'Lithium'],
    'direction': 'UP',
    'critical_count': 1,
    'high_count': 3
}

MOCK_INDICATORS_SNAPSHOT = {
    'economic': {
        'success': True,
        'indices': [{'name': 'VIX', 'value': 15.2}],
        'commodities': [{'name': 'Lithium', 'change_percent': 25}]
    },
    'geopolitical': {
        'success': True,
        'thermal_anomalies': {
            'total': 8420,
            'change_24h': 35,
            'zones': ['Zone C', 'Zone D']
        },
        'thermal_24h_series': [100, 105, 108, 115, 130, 160, 210]
    },
    'social': {'success': True},
    'flux': {'success': True},
    'thematic': {'success': True},
    'timestamp_iso': '2026-03-19T12:00:00Z'
}

MOCK_RAG_ARTICLES = [
    {'text': 'Article 1 about Ukraine conflict', 'domain': 'rss'},
    {'text': 'Article 2 about Lithium prices', 'domain': 'economic'}
]

MOCK_CROSS_INSIGHTS = [
    {
        'type': 'correlation',
        'description': 'Lithium price rise correlates with increased coverage',
        'confidence': 0.7
    }
]

MOCK_EMERGENT_ALERTS = [
    {
        'level': 'WARNING',
        'category': 'combination',
        'title': 'Test alert',
        'description': 'Test description',
        'sources': ['omega', 'indicators'],
        'evidence': {'test': True},
        'timestamp': 1234567890.0,
        'metadata': {'risk_score': 0.8}
    }
]

# ============== TESTS ==============

def test_daemon_initialization():
    """Test de l'initialisation du daemon avec config par défaut."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)

        assert daemon.config is not None
        assert 'interval_seconds' in daemon.config
        assert daemon.config['interval_seconds'] == 600
        assert daemon.running is False
        assert daemon.cycle_count == 0
        print("[OK] DaemonAnalyzer initialisé avec config par défaut")
    finally:
        shutil.rmtree(tmpdir)

def test_load_config_existing():
    """Test du chargement d'un fichier de configuration existant."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        custom_config = {
            "interval_seconds": 30,
            "test_mode": True,
            "omega": {"enabled": False}
        }
        with open(config_path, 'w') as f:
            json.dump(custom_config, f)

        daemon = DaemonAnalyzer(config_path=config_path)
        assert daemon.config['interval_seconds'] == 30
        assert daemon.config['test_mode'] is True
        assert daemon.config['omega']['enabled'] is False
        print("[OK] Chargement config personnalisée OK")
    finally:
        shutil.rmtree(tmpdir)

def test_create_default_config():
    """Test de la création automatique de config par défaut."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        # Ne pas créer le fichier, laisser DaemonAnalyzer le faire
        daemon = DaemonAnalyzer(config_path=config_path)

        # Vérifier que le fichier a été créé
        assert os.path.exists(config_path), "Default config file should be created"

        # Vérifier le contenu
        with open(config_path, 'r') as f:
            loaded = json.load(f)
        assert 'interval_seconds' in loaded
        assert 'omega' in loaded
        assert 'indicators' in loaded
        assert 'rag' in loaded
        assert 'cross_analysis' in loaded
        assert 'emergent' in loaded
        assert 'alerts' in loaded
        print("[OK] Création config par défaut automatique")
    finally:
        shutil.rmtree(tmpdir)

def test_should_run_first_cycle():
    """Test de should_run() au premier cycle (last_cycle_time = 0)."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)
        assert daemon.should_run() is True
        print("[OK] should_run() retourne True au premier cycle")
    finally:
        shutil.rmtree(tmpdir)

def test_should_run_after_interval():
    """Test de should_run() après l'intervalle."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)
        daemon.last_cycle_time = 0  # Forcer ancien temps
        daemon.config['interval_seconds'] = 10
        assert daemon.should_run() is True
        print("[OK] should_run() retourne True après intervalle")
    finally:
        shutil.rmtree(tmpdir)

def test_should_run_before_interval():
    """Test de should_run() avant l'intervalle (retourne False)."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)
        daemon.last_cycle_time = time.time()
        daemon.config['interval_seconds'] = 600
        assert daemon.should_run() is False
        print("[OK] should_run() retourne False avant intervalle")
    finally:
        shutil.rmtree(tmpdir)

def test_run_cycle_full_success():
    """
    Test complet: run_cycle() avec tous les composants mocked.
    Simule un cycle réussi qui génère des alertes et les dispatch.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)

        # Forcer l'activation de tous les composants en mocks
        daemon.omega_bridge = MagicMock()
        daemon.omega_bridge.get_current.return_value = MOCK_OMEGA_DATA

        daemon.indicators_client = MagicMock()
        daemon.indicators_client.get_all.return_value = MOCK_INDICATORS_SNAPSHOT

        daemon.cross_analyzer = MagicMock()
        daemon.cross_analyzer.analyze.return_value = MOCK_CROSS_INSIGHTS

        daemon.emergent_detector = MagicMock()
        # Simuler des alertes retournées
        mock_alerts = [
            EmergentAlert(
                level='WARNING',
                category='combination',
                title='SDR + Thermal alert',
                description='Test',
                sources=['omega', 'indicators'],
                evidence={},
                metadata={'risk_score': 0.85}
            )
        ]
        daemon.emergent_detector.detect.return_value = mock_alerts

        daemon.alert_dispatcher = MagicMock()
        daemon.alert_dispatcher.dispatch_many.return_value = 1

        daemon.omega_reporter = MagicMock()

        # Exécuter le cycle
        success = daemon.run_cycle()

        assert success is True, "Cycle should succeed"
        assert daemon.cycle_count == 1
        assert daemon.stats['cycles_total'] == 1
        assert daemon.stats['cycles_success'] == 1
        assert daemon.stats['alerts_generated'] == 1

        # Vérifier les appels
        daemon.omega_bridge.get_current.assert_called_once()
        daemon.indicators_client.get_all.assert_called_once()
        daemon.cross_analyzer.analyze.assert_called_once()
        daemon.emergent_detector.detect.assert_called_once()
        daemon.alert_dispatcher.dispatch_many.assert_called_once_with(mock_alerts)

        print("[OK] Cycle complet réussi avec tous les composants")

    finally:
        shutil.rmtree(tmpdir)

def test_run_cycle_omega_failure_fallback():
    """
    Test: Si Omega échoue (retourne {}), le daemon continue avec RAG fallback sur topics priority.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)

        # Omega échoue (retourne {})
        daemon.omega_bridge = MagicMock()
        daemon.omega_bridge.get_current.return_value = {}

        daemon.indicators_client = MagicMock()
        daemon.indicators_client.get_all.return_value = MOCK_INDICATORS_SNAPSHOT

        daemon.rag_bridge = MagicMock()
        daemon.rag_bridge.search_rag_domains.return_value = {
            'available': True,
            'chunks': MOCK_RAG_ARTICLES
        }

        # Désactiver cross, emergent, alerts
        daemon.cross_analyzer = None
        daemon.emergent_detector = None
        daemon.alert_dispatcher = None
        daemon.omega_reporter = None

        success = daemon.run_cycle()
        assert success is True, "Cycle should succeed even with Omega failure"

        # Vérifier que RAG a utilisé les topics_priority (car pas de hot_topics)
        daemon.rag_bridge.search_rag_domains.assert_called_once()
        call_args = daemon.rag_bridge.search_rag_domains.call_args[0][0]
        # Query devrait être basé sur topics_priority (Ukraine, Lithium, etc.)
        assert 'Ukraine' in call_args or 'Lithium' in call_args

        print("[OK] Cycle réussit avec Omega en échec et fallback RAG")
    finally:
        shutil.rmtree(tmpdir)

def test_run_cycle_with_component_error():
    """
    Test: Si Indicators échoue (exception), le daemon doit continuer et logger l'erreur.
    Le cycle doit quand même réussir (succès partiel) car l'erreur est attrapée.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)

        daemon.omega_bridge = MagicMock()
        daemon.omega_bridge.get_current.return_value = MOCK_OMEGA_DATA

        # Indicators lève une exception
        daemon.indicators_client = MagicMock()
        daemon.indicators_client.get_all.side_effect = Exception("Connection error")

        # Désactiver les autres composants pour simplifier
        daemon.rag_bridge = None
        daemon.cross_analyzer = None
        daemon.emergent_detector = None
        daemon.alert_dispatcher = None
        daemon.omega_reporter = None

        success = daemon.run_cycle()
        # Cycle devrait réussir malgré l'erreur Indicators (graceful degradation dans le try/except)
        assert success is True, "Cycle should succeed even with component error"
        # L'erreur est attrapée dans le try/except de run_cycle, donc pas d'erreur_stats incrémentée (car l'erreur est locale)
        print("[OK] Cycle réussit avec erreur composant Indicators (graceful degradation)")
    finally:
        shutil.rmtree(tmpdir)

def test_stats_accumulation():
    """Test que les stats sont accumulées sur plusieurs cycles."""
    tmpdir = tempfile.mkdtemp()
    try:
        config_path = os.path.join(tmpdir, 'daemon_config.json')
        daemon = DaemonAnalyzer(config_path=config_path)

        daemon.omega_bridge = MagicMock()
        daemon.omega_bridge.get_current.return_value = MOCK_OMEGA_DATA

        # Désactiver les autres pour éviter des appels inutiles
        daemon.indicators_client = None
        daemon.rag_bridge = None
        daemon.cross_analyzer = None
        daemon.emergent_detector = None
        daemon.alert_dispatcher = None
        daemon.omega_reporter = None

        # Premier cycle
        daemon.run_cycle()
        assert daemon.cycle_count == 1
        assert daemon.stats['cycles_total'] == 1
        assert daemon.stats['cycles_success'] == 1

        # Deuxième cycle
        daemon.run_cycle()
        assert daemon.cycle_count == 2
        assert daemon.stats['cycles_total'] == 2
        assert daemon.stats['cycles_success'] == 2

        print("[OK] Stats accumulées sur multiples cycles")
    finally:
        shutil.rmtree(tmpdir)

# ============== IMPORTS SYSTEM ==============

import time  # pour test_should_run_before_interval

# Importer EmergentAlert pour les mocks
from emergent_detector import EmergentAlert

# ============== RUN ALL TESTS ==============

def run_all_tests():
    """Exécute tous les tests d'intégration du daemon."""
    tests = [
        test_daemon_initialization,
        test_load_config_existing,
        test_create_default_config,
        test_should_run_first_cycle,
        test_should_run_after_interval,
        test_should_run_before_interval,
        test_run_cycle_full_success,
        test_run_cycle_omega_failure_fallback,
        test_run_cycle_with_component_error,
        test_stats_accumulation,
    ]

    passed = 0
    failed = 0

    print("\n=== TESTS INTÉGRATION DAEMON_ANALYZER ===\n")
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            failed += 1
            print(f"[FAIL] {test.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"[ERROR] {test.__name__}: {e}")

    print(f"\n=== Résumé: {passed} passés, {failed} échecs ===\n")
    return failed == 0

if __name__ == '__main__':
    success = run_all_tests()
    sys.exit(0 if success else 1)
