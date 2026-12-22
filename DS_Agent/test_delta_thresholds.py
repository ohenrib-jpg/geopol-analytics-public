#!/usr/bin/env python3
"""
Test delta thresholds endpoints
"""
import requests

BASE = 'http://localhost:5000'

def test_endpoint(path):
    url = BASE + path
    try:
        r = requests.get(url, timeout=5)
        print(f"GET {path}: {r.status_code}")
        if r.status_code == 200:
            print(f"  Response: {r.json()}")
        else:
            print(f"  Error: {r.text[:200]}")
    except Exception as e:
        print(f"GET {path}: Exception {e}")

def test_post_endpoint(path, data):
    url = BASE + path
    try:
        r = requests.post(url, json=data, timeout=5)
        print(f"POST {path}: {r.status_code}")
        if r.status_code == 200:
            print(f"  Response: {r.json()}")
        else:
            print(f"  Error: {r.text[:200]}")
    except Exception as e:
        print(f"POST {path}: Exception {e}")

if __name__ == '__main__':
    test_endpoint('/api/delta/thresholds')
    test_post_endpoint('/api/delta/thresholds', {'vix': 5.0})
    test_endpoint('/api/delta/current')
    test_endpoint('/api/delta/metrics')