#!/usr/bin/env python3
"""
Validation Phase 2 - Client Indicateurs Temps Réel

Vérifie que tous les composants de la Phase 2 sont présents et fonctionnels.
"""

import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def check_file_exists(path, description):
    # Convert to absolute path based on script location
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isabs(path):
        path = os.path.join(base_dir, path)
    if os.path.exists(path):
        print(f"[OK] {description}: {os.path.basename(path)}")
        return True
    else:
        print(f"[MISS] {description}: {os.path.basename(path)} absent")
        return False

def check_imports():
    try:
        from indicators_client import IndicatorsClient
        print("[OK] Import indicators_client reussi")
    except Exception as e:
        print(f"[FAIL] Import indicators_client: {e}")
        return False

    try:
        from agent import build_indicators_context
        print("[OK] Import build_indicators_context reussi")
    except Exception as e:
        print(f"[FAIL] Import build_indicators_context: {e}")
        return False

    return True

def check_client_methods():
    from indicators_client import IndicatorsClient
    client = IndicatorsClient()
    methods = ['get_economic', 'get_geopolitical', 'get_social', 'get_flux', 'get_thematic', 'get_all', 'format_summary', 'save_snapshot']
    for method in methods:
        if hasattr(client, method):
            print(f"[OK] Methode {method} presente")
        else:
            print(f"[FAIL] Methode {method} absente")
            return False
    return True

def check_config():
    from config import FLASK_API_BASE, INDICATORS_CACHE_TTL, INDICATORS_TIMEOUT, ENABLE_INDICATORS, ENABLE_INDICATORS_SNAPSHOT
    print(f"[OK] FLASK_API_BASE = {FLASK_API_BASE}")
    print(f"[OK] INDICATORS_CACHE_TTL = {INDICATORS_CACHE_TTL}")
    print(f"[OK] INDICATORS_TIMEOUT = {INDICATORS_TIMEOUT}")
    print(f"[OK] ENABLE_INDICATORS = {ENABLE_INDICATORS}")
    print(f"[OK] ENABLE_INDICATORS_SNAPSHOT = {ENABLE_INDICATORS_SNAPSHOT}")
    return True

def check_prompts():
    from prompts import INDICATORS_PROMPT
    if len(INDICATORS_PROMPT) > 50:
        print("[OK] INDICATORS_PROMPT defini")
        return True
    else:
        print("[FAIL] INDICATORS_PROMPT trop court")
        return False

def check_tactical_sources():
    path = os.path.join(os.path.dirname(__file__), 'tactical_sources.json')
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list) and len(data) > 0:
            print(f"[OK] tactical_sources.json present avec {len(data)} sources")
            return True
    print("[FAIL] tactical_sources.json invalide ou absent")
    return False

def main():
    print("=== Validation Phase 2 - DS_Agent Indicators Client ===\n")

    checks = [
        ("Fichiers requis", lambda: all([
            check_file_exists('indicators_client.py', "Client indicateurs"),
            check_file_exists('tactical_sources.json', "Sources tactiques"),
            check_file_exists('snapshots', "Repertoire snapshots"),
        ])),
        ("Imports", check_imports),
        ("Methods client", check_client_methods),
        ("Configuration", check_config),
        ("Prompts", check_prompts),
        ("Sources tactiques", check_tactical_sources),
    ]

    results = []
    for name, func in checks:
        print(f"\n--- {name} ---")
        try:
            result = func()
            results.append(result)
        except Exception as e:
            print(f"[ERROR] {e}")
            results.append(False)

    print("\n=== RESUME ===")
    passed = sum(results)
    total = len(results)
    print(f"Tests passes: {passed}/{total}")

    if all(results):
        print("\n[SUCCESS] Phase 2 validation complete - Tous les composants sont OK")
        return 0
    else:
        print("\n[WARNING] Phase 2 - Certains composants necessitent des corrections")
        return 1

if __name__ == '__main__':
    sys.exit(main())
