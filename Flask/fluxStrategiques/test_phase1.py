#!/usr/bin/env python3
"""
Test Phase 1 - Optimisations parallélisation et cache
Vérifie que les modifications sont syntaxiquement correctes et que les imports fonctionnent.
"""

import sys
import os

# Ajouter le répertoire parent au path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    # Test 1: Import du module app_integration
    print("Test 1: Import app_integration...")
    from app_integration import (
        API_TIMEOUTS,
        PARALLEL_CONFIG,
        MATERIAL_CACHE_TTL_CONFIG,
        _get_cached_material,
        _set_cached_material,
        _analyze_single_material,
        _analyze_materials_parallel
    )
    print("✓ Imports réussis")

    # Test 2: Vérification des configurations
    print("\nTest 2: Vérification des configurations...")
    assert isinstance(API_TIMEOUTS, dict), "API_TIMEOUTS doit être un dict"
    assert isinstance(PARALLEL_CONFIG, dict), "PARALLEL_CONFIG doit être un dict"
    assert isinstance(MATERIAL_CACHE_TTL_CONFIG, dict), "MATERIAL_CACHE_TTL_CONFIG doit être un dict"

    print(f"  API_TIMEOUTS: {len(API_TIMEOUTS)} timeouts configurés")
    print(f"  PARALLEL_CONFIG: max_workers={PARALLEL_CONFIG.get('max_workers')}")
    print(f"  MATERIAL_CACHE_TTL_CONFIG: {len(MATERIAL_CACHE_TTL_CONFIG)} TTL configurés")
    print("✓ Configurations valides")

    # Test 3: Vérification des fonctions
    print("\nTest 3: Vérification des fonctions...")
    import inspect

    functions_to_check = [
        (_get_cached_material, ["material_code", "region"]),
        (_set_cached_material, ["material_code", "region", "data"]),
        (_analyze_single_material, ["material_code", "region", "aggregator"]),
        (_analyze_materials_parallel, ["material_codes", "region", "aggregator"]),
    ]

    for func, expected_params in functions_to_check:
        sig = inspect.signature(func)
        params = list(sig.parameters.keys())
        assert params == expected_params, f"{func.__name__}: params {params} != attendus {expected_params}"
        print(f"  ✓ {func.__name__}: {len(params)} paramètres OK")

    print("✓ Toutes les fonctions sont présentes avec les bons paramètres")

    # Test 4: Vérification des valeurs de configuration
    print("\nTest 4: Vérification des valeurs de configuration...")

    # Timeouts doivent être positifs
    for api_name, timeout in API_TIMEOUTS.items():
        assert timeout > 0, f"Timeout {api_name} doit être > 0"

    # Configuration parallélisation
    assert PARALLEL_CONFIG["max_workers"] > 0, "max_workers doit être > 0"
    assert PARALLEL_CONFIG["batch_size"] > 0, "batch_size doit être > 0"
    assert PARALLEL_CONFIG["material_timeout"] > 0, "material_timeout doit être > 0"

    # TTLs doivent être positifs
    for data_type, ttl in MATERIAL_CACHE_TTL_CONFIG.items():
        assert ttl > 0, f"TTL {data_type} doit être > 0"

    print("✓ Toutes les valeurs de configuration sont valides")

    print("\n" + "="*50)
    print("✅ TOUS LES TESTS PASSÉS")
    print("="*50)
    print("\nRésumé Phase 1:")
    print(f"- {len(API_TIMEOUTS)} APIs avec timeouts configurés")
    print(f"- Parallélisation: {PARALLEL_CONFIG['max_workers']} workers, batch de {PARALLEL_CONFIG['batch_size']}")
    print(f"- Cache: {len(MATERIAL_CACHE_TTL_CONFIG)} TTL différentiels")
    print(f"- {len(functions_to_check)} nouvelles fonctions implémentées")

except Exception as e:
    print(f"\n❌ ERREUR: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)