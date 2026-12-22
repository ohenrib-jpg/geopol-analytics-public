#!/usr/bin/env python
"""
Test script for Maritime Traffic Overlay
"""

import sys
import os

# Add the Flask directory to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from geopol_data.overlays.maritime_traffic_overlay import create_maritime_traffic_overlay_layer

def test_maritime_overlay():
    """Test the maritime traffic overlay"""
    print("=" * 70)
    print("TEST MARITIME TRAFFIC OVERLAY")
    print("=" * 70)

    # Create the overlay layer
    print("\n1. Creating maritime traffic overlay layer...")
    overlay_layer = create_maritime_traffic_overlay_layer()
    print(f"   [OK] Layer created: {overlay_layer['type']}")
    print(f"   [OK] Category: {overlay_layer['category']}")
    print(f"   [OK] Order: {overlay_layer['order']}")

    # Get the overlay instance
    overlay = overlay_layer['layer']
    print(f"\n2. Overlay instance: {overlay.name}")
    print(f"   [OK] Description: {overlay.description}")
    print(f"   [OK] Z-index: {overlay.z_index}")

    # Get layer config
    print("\n3. Layer configuration:")
    config = overlay.get_layer_config()
    print(f"   [OK] Name: {config['name']}")
    print(f"   [OK] Type: {config['type']}")
    print(f"   [OK] Opacity: {config['opacity']}")
    print(f"   [OK] Style: {config['style']}")

    # Get GeoJSON data (default bbox)
    print("\n4. Fetching GeoJSON data (default bbox)...")
    geojson_data = overlay.get_geojson_data()
    print(f"   [OK] Type: {geojson_data['type']}")
    print(f"   [OK] Features count: {len(geojson_data['features'])}")
    print(f"   [OK] Timestamp: {geojson_data['timestamp']}")

    # Get GeoJSON data with custom bbox
    print("\n5. Fetching GeoJSON data (custom bbox - Mediterranean)...")
    geojson_data2 = overlay.get_geojson_data(bbox="30,46,-6,36")
    print(f"   [OK] Type: {geojson_data2['type']}")
    print(f"   [OK] Features count: {len(geojson_data2['features'])}")

    # Display sample feature
    if geojson_data2['features']:
        print("\n6. Sample feature:")
        sample = geojson_data2['features'][0]
        print(f"   [OK] Type: {sample['type']}")
        print(f"   [OK] Geometry: {sample['geometry']}")
        print(f"   [OK] Properties: {sample['properties']}")

    # Get legend HTML
    print("\n7. Legend HTML:")
    legend = overlay.get_legend_html()
    print(f"   [OK] Legend generated: {len(legend)} characters")

    # Get popup HTML
    print("\n8. Popup HTML (sample):")
    popup = overlay.get_popup_html(geojson_data2['features'][0]['properties'])
    print(f"   [OK] Popup generated: {len(popup)} characters")

    print("\n" + "=" * 70)
    print("ALL TESTS PASSED [OK]")
    print("=" * 70)

    return True

if __name__ == '__main__':
    try:
        test_maritime_overlay()
        sys.exit(0)
    except Exception as e:
        print(f"\n[FAILED] TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
