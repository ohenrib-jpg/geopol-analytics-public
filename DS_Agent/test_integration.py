"""
Test d'intégration du flag --indicators.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.basicConfig(level=logging.WARNING)

def test_parse_args():
    """Test du parsing des arguments avec le flag --indicators."""
    # Simule l'importation de la fonction parse_args depuis agent
    # Comme agent n'est pas un module, on exécute directement le code
    # On va plutôt importer le module en tant que script
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent", "agent.py")
    agent_module = importlib.util.module_from_spec(spec)

    # Exécute le module mais on évite d'exécuter main()
    # On extrait juste la fonction parse_args
    exec(open("agent.py", "r", encoding="utf-8").read(), agent_module.__dict__)

    # Test
    parsed = agent_module.parse_args(['--indicators', 'test prompt'])
    assert parsed['flags']['indicators'] == True
    assert parsed['prompt'] == 'test prompt'
    print("[OK] Parse_args fonctionne avec --indicators")

def test_build_indicators_context():
    """Test de la fonction build_indicators_context (sans serveur Flask)."""
    # Import direct de la fonction depuis le fichier
    # On lit le fichier et on exécute la fonction définie
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent", "agent.py")
    agent_module = importlib.util.module_from_spec(spec)
    exec(open("agent.py", "r", encoding="utf-8").read(), agent_module.__dict__)

    # Appel de la fonction
    result = agent_module.build_indicators_context()
    # Doit retourner une chaîne (peut être vide si serveur down)
    assert isinstance(result, str)
    print(f"[OK] build_indicators_context retourne une chaîne (longueur {len(result)})")

def test_indicators_client_integration():
    """Test que le client peut être importé et initialisé."""
    from indicators_client import IndicatorsClient
    client = IndicatorsClient()
    snapshot = client.get_all()
    # Doit retourner un dict avec les clés attendues
    expected_keys = ['economic', 'geopolitical', 'social', 'flux', 'thematic', 'timestamp', 'timestamp_iso']
    for key in expected_keys:
        assert key in snapshot
    print("[OK] IndicatorsClient.get_all() retourne les clés attendues")

if __name__ == '__main__':
    try:
        test_parse_args()
    except Exception as e:
        print(f"[FAIL] test_parse_args: {e}")

    try:
        test_build_indicators_context()
    except Exception as e:
        print(f"[FAIL] test_build_indicators_context: {e}")

    try:
        test_indicators_client_integration()
    except Exception as e:
        print(f"[FAIL] test_indicators_client_integration: {e}")

    print("\nTests d'intégration terminés.")