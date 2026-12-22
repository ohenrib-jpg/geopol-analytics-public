# -*- coding: utf-8 -*-
"""
Test Phase 2 - Verification des modules d'optimisation
"""

import sys
import os

# Ajouter le chemin parent pour les imports
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

def test_imports():
    """Teste que tous les modules s'importent correctement"""
    print("=" * 60)
    print("TEST PHASE 2 - MODULES D'OPTIMISATION")
    print("=" * 60)

    errors = []

    # Test import PrioritizedAPICaller
    print("\n[1/4] Test import PrioritizedAPICaller...")
    try:
        from fluxStrategiques.optimized import PrioritizedAPICaller, APITier
        caller = PrioritizedAPICaller()
        print(f"  OK - PrioritizedAPICaller initialise (max_workers={caller.max_workers})")
        print(f"  OK - APITier: {list(APITier)}")
    except Exception as e:
        errors.append(f"PrioritizedAPICaller: {e}")
        print(f"  ERREUR: {e}")

    # Test import SmartCache
    print("\n[2/4] Test import SmartCache...")
    try:
        from fluxStrategiques.optimized import SmartCache
        cache = SmartCache(max_size=100)
        cache.set("test_key", {"data": "test"}, api_name="gdelt")
        result = cache.get("test_key", api_name="gdelt")
        assert result == {"data": "test"}, "Cache get/set failed"
        print(f"  OK - SmartCache initialise (max_size={cache.max_size})")
        print(f"  OK - Cache get/set fonctionne")
        stats = cache.get_stats()
        print(f"  OK - Stats: hits={stats['stats']['hits']}, sets={stats['stats']['sets']}")
    except Exception as e:
        errors.append(f"SmartCache: {e}")
        print(f"  ERREUR: {e}")

    # Test import APIMetricsCollector
    print("\n[3/4] Test import APIMetricsCollector...")
    try:
        from fluxStrategiques.optimized.monitoring import APIMetricsCollector, get_metrics_collector
        collector = get_metrics_collector()
        collector.record_call("gdelt", response_time=0.5, success=True, tier=1)
        collector.record_call("world_bank", response_time=2.0, success=True, tier=3)
        collector.record_call("fred", response_time=0.0, success=False, error="Test error", tier=2)
        metrics = collector.get_dashboard_metrics()
        print(f"  OK - APIMetricsCollector initialise")
        print(f"  OK - Metriques: {metrics['global']['total_calls']} appels enregistres")
        print(f"  OK - Health: {metrics.get('health', {})}")
    except Exception as e:
        errors.append(f"APIMetricsCollector: {e}")
        print(f"  ERREUR: {e}")

    # Test TTL differentiels
    print("\n[4/4] Test TTL differentiels...")
    try:
        from fluxStrategiques.optimized.smart_cache import DEFAULT_TTL_CONFIG
        print(f"  OK - TTL GDELT: {DEFAULT_TTL_CONFIG['gdelt']}s (5 min)")
        print(f"  OK - TTL yFinance: {DEFAULT_TTL_CONFIG['yfinance']}s (15 min)")
        print(f"  OK - TTL FRED: {DEFAULT_TTL_CONFIG['fred']}s (1h)")
        print(f"  OK - TTL World Bank: {DEFAULT_TTL_CONFIG['world_bank']}s (24h)")
    except Exception as e:
        errors.append(f"TTL Config: {e}")
        print(f"  ERREUR: {e}")

    # Resume
    print("\n" + "=" * 60)
    if errors:
        print(f"RESULTAT: {len(errors)} ERREUR(S)")
        for err in errors:
            print(f"  - {err}")
        return False
    else:
        print("RESULTAT: TOUS LES TESTS OK")
        print("\nModules Phase 2 prets pour utilisation:")
        print("  - PrioritizedAPICaller: Appels API stratifies par priorite")
        print("  - SmartCache: Cache intelligent avec TTL differentiels")
        print("  - APIMetricsCollector: Monitoring des performances")
        return True


def test_cache_freshness():
    """Teste les fonctionnalites de fraicheur du cache"""
    print("\n" + "=" * 60)
    print("TEST FRAICHEUR CACHE")
    print("=" * 60)

    from fluxStrategiques.optimized import SmartCache
    import time

    cache = SmartCache(max_size=100)

    # Test avec donnees fraiches
    cache.set("fresh_data", {"value": 1}, api_name="gdelt", ttl=300)
    data, freshness = cache.get_with_freshness("fresh_data", "gdelt")

    print(f"\nDonnees fraiches:")
    print(f"  - Age: {freshness['age_seconds']:.1f}s")
    print(f"  - Label: {freshness['label']}")
    print(f"  - TTL restant: {freshness['remaining_seconds']:.0f}s")

    # Test rapport de fraicheur
    report = cache.get_freshness_report()
    print(f"\nRapport de fraicheur: {report}")

    return True


if __name__ == "__main__":
    success = test_imports()
    if success:
        test_cache_freshness()

    print("\n" + "=" * 60)
    print("FIN DES TESTS PHASE 2")
    print("=" * 60)
