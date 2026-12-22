#!/usr/bin/env python3
"""
Test des endpoints API Omega.
"""
import requests
import json

BASE = 'http://localhost:5000'

def test_endpoint(path):
    url = BASE + path
    try:
        r = requests.get(url, timeout=5)
        print(f"GET {path}: {r.status_code}")
        if r.status_code == 200:
            try:
                data = r.json()
                print(f"  Response: {json.dumps(data, indent=2)[:200]}...")
            except:
                print(f"  Response (text): {r.text[:200]}")
        else:
            print(f"  Error: {r.text[:200]}")
    except Exception as e:
        print(f"GET {path}: Exception {e}")

if __name__ == '__main__':
    test_endpoint('/api/omega/current')
    test_endpoint('/api/omega/thresholds')
    test_endpoint('/api/omega/metrics')
    test_endpoint('/api/omega/stats')
    test_endpoint('/api/omega/history')