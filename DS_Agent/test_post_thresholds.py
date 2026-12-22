#!/usr/bin/env python3
"""
Test POST /api/omega/thresholds
"""
import requests
import json

BASE = 'http://localhost:5000'

def test_post_thresholds():
    url = BASE + '/api/omega/thresholds'
    payload = {'vix': 6.0, 'conflict_events': 7}
    try:
        r = requests.post(url, json=payload, timeout=5)
        print(f"POST /api/omega/thresholds: {r.status_code}")
        if r.status_code == 200:
            print(f"  Response: {r.json()}")
        else:
            print(f"  Error: {r.text[:200]}")
    except Exception as e:
        print(f"POST /api/omega/thresholds: Exception {e}")

if __name__ == '__main__':
    test_post_thresholds()