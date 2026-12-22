#!/usr/bin/env python
"""
Verify maritime traffic overlay integration
"""

import sys
sys.path.insert(0, 'Flask')
from geopol_data.overlay_manager import OverlayManager

# Create a mock data service
class MockDataService:
    pass

print("=" * 70)
print("VERIFYING MARITIME TRAFFIC OVERLAY INTEGRATION")
print("=" * 70)

manager = OverlayManager(MockDataService())

# Check 1: Config exists
print("\n1. Checking overlay_configs...")
configs = manager.overlay_configs
if 'maritime_traffic' in configs:
    print("   [OK] maritime_traffic found in overlay_configs")
    print(f"   [OK] Name: {configs['maritime_traffic']['name']}")
    print(f"   [OK] Category: {configs['maritime_traffic']['category']}")
    print(f"   [OK] Order: {configs['maritime_traffic']['order']}")
    print(f"   [OK] Z-index: {configs['maritime_traffic']['z_index']}")
else:
    print("   [FAILED] maritime_traffic NOT found in overlay_configs")
    sys.exit(1)

# Check 2: Load overlay
print("\n2. Loading maritime_traffic overlay...")
result = manager.load_overlay('maritime_traffic')
if result:
    print("   [OK] Successfully loaded maritime_traffic overlay")
else:
    print("   [FAILED] Failed to load maritime_traffic overlay")
    sys.exit(1)

# Check 3: Check active overlays
print("\n3. Checking active overlays...")
if 'maritime_traffic' in manager.active_overlays:
    print("   [OK] maritime_traffic is in active overlays")
else:
    print("   [FAILED] maritime_traffic is NOT in active overlays")
    sys.exit(1)

# Check 4: Get all overlays
print("\n4. Checking get_all_overlays()...")
all_overlays = manager.get_all_overlays()
if 'maritime_traffic' in all_overlays:
    print("   [OK] maritime_traffic found in get_all_overlays()")
    overlay_info = all_overlays['maritime_traffic']
    print(f"   [OK] ID: {overlay_info['id']}")
    print(f"   [OK] Name: {overlay_info['name']}")
    print(f"   [OK] Category: {overlay_info['category']}")
    print(f"   [OK] Has data: {overlay_info['has_data']}")
else:
    print("   [FAILED] maritime_traffic NOT found in get_all_overlays()")
    sys.exit(1)

# Check 5: Get overlay data
print("\n5. Getting overlay data...")
overlay_data = manager.get_overlay('maritime_traffic')
if overlay_data:
    print("   [OK] Successfully retrieved overlay data")
    print(f"   [OK] ID: {overlay_data['id']}")
    print(f"   [OK] Active: {overlay_data['active']}")
    print(f"   [OK] Data available: {overlay_data['data_available']}")
else:
    print("   [FAILED] Failed to retrieve overlay data")
    sys.exit(1)

# Check 6: Get control panel config
print("\n6. Checking control panel configuration...")
panel_config = manager.get_control_panel_config()
categories = panel_config['categories']
mobility_category = None
for cat in categories:
    if cat['id'] == 'mobility':
        mobility_category = cat
        break

if mobility_category:
    print("   [OK] Mobility category found in control panel")
    print(f"   [OK] Overlays in mobility: {len(mobility_category['overlays'])}")

    # Find maritime traffic in mobility overlays
    maritime_found = False
    for overlay in mobility_category['overlays']:
        if overlay['id'] == 'maritime_traffic':
            maritime_found = True
            print(f"   [OK] maritime_traffic found in mobility category")
            print(f"   [OK] Order in category: {overlay['order']}")
            break

    if not maritime_found:
        print("   [FAILED] maritime_traffic NOT found in mobility category")
        sys.exit(1)
else:
    print("   [FAILED] Mobility category NOT found in control panel")
    sys.exit(1)

# Check 7: Test data availability
print("\n7. Testing data availability...")
data_available = manager._check_data_availability('maritime_traffic')
if data_available:
    print("   [OK] Data availability check passed")
else:
    print("   [FAILED] Data availability check failed")
    sys.exit(1)

print("\n" + "=" * 70)
print("ALL INTEGRATION CHECKS PASSED [OK]")
print("=" * 70)
print("\nThe maritime traffic overlay is successfully integrated!")
print("It will appear in the sidebar control panel under the 'Mobility' category.")
