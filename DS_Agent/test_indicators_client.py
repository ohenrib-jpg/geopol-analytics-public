"""
Test du client indicateurs temps réel.
"""

import json
import logging
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from indicators_client import IndicatorsClient, test_connection

def test_import():
    """Test d'importation du module."""
    print("[OK] Module indicators_client importé")

def test_client_initialization():
    """Test d'initialisation du client."""
    client = IndicatorsClient()
    assert client.base_url == 'http://localhost:5000'
    assert client.timeout == 3.0
    assert client.cache_ttl == 60
    print("[OK] Client initialisé correctement")

def test_cache_mechanism():
    """Test du cache mémoire."""
    client = IndicatorsClient()
    client._set_cached('test_key', {'foo': 'bar'})
    cached = client._get_cached('test_key')
    assert cached == {'foo': 'bar'}
    print("[OK] Cache mécanisme fonctionnel")

def test_format_summary_empty():
    """Test formatage avec snapshot vide."""
    client = IndicatorsClient()
    snapshot = {
        'economic': {'success': False},
        'geopolitical': {'success': False},
        'social': {'success': False},
        'flux': {'success': False},
        'thematic': {'success': False},
    }
    summary = client.format_summary(snapshot)
    assert 'ÉCONOMIE: (données indisponibles)' in summary
    print("[OK] Formatage snapshot vide")

def test_save_snapshot():
    """Test sauvegarde snapshot (utilise un répertoire temporaire)."""
    import tempfile
    import shutil

    client = IndicatorsClient()
    snapshot = {
        'economic': {'success': True, 'indices': [{'name': 'VIX', 'value': 15.2}]},
        'timestamp_iso': '2026-03-19T12:00:00Z'
    }

    tmpdir = tempfile.mkdtemp()
    try:
        saved = client.save_snapshot(snapshot, directory=tmpdir)
        assert saved is not None
        assert os.path.exists(saved)
        # Vérifie que le fichier contient du JSON valide
        with open(saved, 'r', encoding='utf-8') as f:
            data = json.load(f)
            assert data['economic']['success'] is True
        print(f"[OK] Snapshot sauvegardé: {saved}")
    finally:
        shutil.rmtree(tmpdir)

def test_connection_mock():
    """Test de connexion (mock)."""
    # Simule un échec de connexion (serveur down)
    # Ce test passe si aucune exception n'est levée
    connected = test_connection()
    print(f"  Connexion testée (résultat: {connected}) - pas d'exception")

def run_all_tests():
    """Exécute tous les tests."""
    tests = [
        test_import,
        test_client_initialization,
        test_cache_mechanism,
        test_format_summary_empty,
        test_save_snapshot,
        test_connection_mock,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            print(f"[FAIL] {test.__name__}: {e}")

    print(f"\nTotal: {passed} tests passés, {failed} échecs")
    return failed == 0

if __name__ == '__main__':
    logging.basicConfig(level=logging.WARNING)  # réduit le bruit des logs
    success = run_all_tests()
    sys.exit(0 if success else 1)