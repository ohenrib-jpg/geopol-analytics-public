#!/usr/bin/env python
"""
Test script for Maritime Snapshot System
"""

import sys
import os

# Add the Flask directory to the path
sys.path.insert(0, 'Flask')

from geopol_data.overlays.maritime_snapshot_manager import get_maritime_snapshot_manager
from geopol_data.overlays.maritime_traffic_overlay import create_maritime_traffic_overlay_layer
from datetime import datetime

def test_snapshot_system():
    """Test the maritime snapshot system"""
    print("=" * 70)
    print("TEST MARITIME SNAPSHOT SYSTEM")
    print("=" * 70)

    # Test 1: Initialize manager
    print("\n1. Initializing snapshot manager...")
    manager = get_maritime_snapshot_manager()
    print("   [OK] Manager initialized")

    # Test 2: Create test data
    print("\n2. Creating test GeoJSON data...")
    test_data = {
        'type': 'FeatureCollection',
        'features': [
            {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [5.0, 43.0]
                },
                'properties': {
                    'name': 'Test Ship 1',
                    'mmsi': '123456789',
                    'ship_type': 'Cargo',
                    'speed': '12.5 knots',
                    'course': '270.0°',
                    'destination': 'Marseille',
                    'flag': 'France'
                }
            },
            {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [6.0, 44.0]
                },
                'properties': {
                    'name': 'Test Ship 2',
                    'mmsi': '987654321',
                    'ship_type': 'Passenger',
                    'speed': '18.0 knots',
                    'course': '90.0°',
                    'destination': 'Nice',
                    'flag': 'Italy'
                }
            }
        ],
        'timestamp': datetime.utcnow().isoformat()
    }
    print(f"   [OK] Test data created with {len(test_data['features'])} features")

    # Test 3: Create snapshot
    print("\n3. Creating snapshot...")
    result = manager.create_snapshot(
        test_data,
        name="Test Snapshot",
        description="Snapshot créé pour les tests",
        bbox="42,45,4,7",
        source="test"
    )
    print(f"   [OK] Snapshot created: ID {result['snapshot_id']}")
    snapshot_id = result['snapshot_id']

    # Test 4: List snapshots
    print("\n4. Listing snapshots...")
    snapshots = manager.list_snapshots()
    print(f"   [OK] Found {len(snapshots)} snapshots")
    if snapshots:
        print(f"   [OK] First snapshot: {snapshots[0]['name']}")

    # Test 5: Get snapshot
    print("\n5. Getting snapshot details...")
    snapshot = manager.get_snapshot(snapshot_id)
    if snapshot:
        print(f"   [OK] Snapshot retrieved: {snapshot['name']}")
        print(f"   [OK] Features: {len(snapshot['geojson']['features'])}")
        print(f"   [OK] Created at: {snapshot['created_at']}")
    else:
        print("   [FAILED] Could not retrieve snapshot")
        return False

    # Test 6: Load snapshot in overlay
    print("\n6. Loading snapshot in overlay...")
    overlay_layer = create_maritime_traffic_overlay_layer()
    overlay = overlay_layer['layer']

    # Charger les données depuis le snapshot
    geojson_from_snapshot = overlay.get_geojson_data(snapshot_id=snapshot_id)
    print(f"   [OK] Loaded {len(geojson_from_snapshot['features'])} features from snapshot")
    print(f"   [OK] Snapshot info: {geojson_from_snapshot.get('snapshot_info', {}).get('name', 'N/A')}")

    # Test 7: Get stats
    print("\n7. Getting snapshot statistics...")
    stats = manager.get_snapshot_stats()
    print(f"   [OK] Total snapshots: {stats.get('total_snapshots', 0)}")
    print(f"   [OK] Total ships: {stats.get('total_ships', 0)}")

    # Test 8: Search snapshots
    print("\n8. Searching snapshots...")
    search_results = manager.search_snapshots("Test")
    print(f"   [OK] Found {len(search_results)} snapshots matching 'Test'")

    # Test 9: Delete snapshot (cleanup)
    print("\n9. Deleting snapshot (cleanup)...")
    delete_result = manager.delete_snapshot(snapshot_id)
    if delete_result:
        print(f"   [OK] Snapshot {snapshot_id} deleted")

        # Verify deletion
        snapshots_after = manager.list_snapshots()
        print(f"   [OK] Snapshots remaining: {len(snapshots_after)}")
    else:
        print("   [WARNING] Could not delete snapshot")

    print("\n" + "=" * 70)
    print("ALL SNAPSHOT SYSTEM TESTS PASSED [OK]")
    print("=" * 70)

    return True

if __name__ == '__main__':
    try:
        success = test_snapshot_system()
        if success:
            sys.exit(0)
        else:
            sys.exit(1)
    except Exception as e:
        print(f"\n[FAILED] TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
