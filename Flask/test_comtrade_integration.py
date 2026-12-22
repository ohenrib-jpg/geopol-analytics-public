#!/usr/bin/env python3
"""
Test d'intégration COMTRADE dans le module FluxStrategiques
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fluxStrategiques.data_collector import FluxStrategiquesDataCollector

class MockComtradeClient:
    def __init__(self, has_data=True):
        self.has_data = has_data
        self.called = False

    def get_trade_by_cn(self, cn_code, region, year):
        self.called = True
        if self.has_data:
            return {
                'success': True,
                'imports': 1000.0,
                'exports': 500.0,
                'trade_balance': -500.0,
                'import_sources': {'CN': 800.0, 'US': 200.0},
                'dependency_ratio': 66.67,
                'data_source': {'type': 'real_api', 'api': 'UN Comtrade'}
            }
        else:
            return {'success': False}

class MockEurostatClient:
    def __init__(self, has_data=True):
        self.has_data = has_data
        self.called = False

    def get_trade_by_cn(self, cn_code, region, year):
        self.called = True
        if self.has_data:
            return {
                'success': True,
                'imports': 800.0,
                'exports': 300.0,
                'trade_balance': -500.0,
                'import_sources': {'RU': 400.0, 'CN': 400.0},
                'dependency_ratio': 72.73
            }
        else:
            return {'success': False}

def test_comtrade_priority():
    """Test que COMTRADE est utilisé en priorité sur Eurostat"""
    print("Test 1: COMTRADE prioritaire avec données disponibles")
    comtrade = MockComtradeClient(has_data=True)
    eurostat = MockEurostatClient(has_data=True)
    collector = FluxStrategiquesDataCollector(comtrade_client=comtrade, eurostat_client=eurostat)

    result = collector.get_trade_data("280530", "EU27", 2023, prefer_comtrade=True)
    assert comtrade.called, "COMTRADE client should have been called"
    assert not eurostat.called, "Eurostat client should NOT have been called"
    assert result is not None
    assert result['data_source'] == 'comtrade'
    print("   ✓ COMTRADE utilisé, Eurostat ignoré")

    print("Test 2: Fallback Eurostat si COMTRADE échoue")
    comtrade2 = MockComtradeClient(has_data=False)
    eurostat2 = MockEurostatClient(has_data=True)
    collector2 = FluxStrategiquesDataCollector(comtrade_client=comtrade2, eurostat_client=eurostat2)

    result2 = collector2.get_trade_data("280530", "EU27", 2023, prefer_comtrade=True)
    assert comtrade2.called, "COMTRADE client should have been called"
    assert eurostat2.called, "Eurostat client should have been called (fallback)"
    assert result2 is not None
    assert result2['data_source'] == 'eurostat'
    print("   ✓ Fallback Eurostat fonctionnel")

    print("Test 3: Désactivation COMTRADE (prefer_comtrade=False)")
    comtrade3 = MockComtradeClient(has_data=True)
    eurostat3 = MockEurostatClient(has_data=True)
    collector3 = FluxStrategiquesDataCollector(comtrade_client=comtrade3, eurostat_client=eurostat3)

    result3 = collector3.get_trade_data("280530", "EU27", 2023, prefer_comtrade=False)
    assert not comtrade3.called, "COMTRADE client should NOT have been called when prefer_comtrade=False"
    assert eurostat3.called, "Eurostat client should have been called"
    assert result3 is not None
    assert result3['data_source'] == 'eurostat'
    print("   ✓ COMTRADE désactivé, Eurostat utilisé")

    print("Test 4: Aucun client disponible")
    collector4 = FluxStrategiquesDataCollector(comtrade_client=None, eurostat_client=None)
    result4 = collector4.get_trade_data("280530", "EU27", 2023)
    assert result4 is None
    print("   ✓ Aucune donnée sans clients")

    print("\nTous les tests passés avec succès!")

if __name__ == "__main__":
    try:
        test_comtrade_priority()
    except Exception as e:
        print(f"Échec des tests: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)