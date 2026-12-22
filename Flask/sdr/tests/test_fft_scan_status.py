"""
SDR : « aucune alerte » ne doit pas cacher un scan en panne (audit alertes, 7 octobre 2026).

Le scan FFT tourne toutes les 10 minutes et son résultat (Redis `sdr:fft:anomalies`) expire au bout de 700 s. Quand le scan
cale, la liste devient vide et la page disait « ✓ Aucune alerte active », indiscernable d'une situation calme.
"""

import json
import pathlib
from datetime import datetime, timedelta

from Flask.sdr.services.dashboard_manager import DashboardManager

REPO = pathlib.Path(__file__).resolve().parents[3]
NOW = datetime(2026, 10, 7, 12, 0, 0)


def _payload(minutes_ago, scanned=40):
    return json.dumps({'timestamp': (NOW - timedelta(minutes=minutes_ago)).isoformat(), 'scanned': scanned, 'anomalies': []})


def test_a_recent_scan_is_not_stale():
    s = DashboardManager.fft_scan_status_from_payload(_payload(4), NOW)
    assert s['stale'] is False and s['scanned'] == 40 and s['last_scan'].startswith('2026-10-07T11:56')


def test_a_scan_older_than_two_cycles_is_stale():
    assert DashboardManager.fft_scan_status_from_payload(_payload(19), NOW)['stale'] is False
    assert DashboardManager.fft_scan_status_from_payload(_payload(21), NOW)['stale'] is True
    assert DashboardManager.FFT_SCAN_STALE_MINUTES == 20                   # 2 passages de 10 minutes


def test_an_expired_key_or_garbage_means_no_recent_scan():
    for raw in (None, '', 'pas du json', json.dumps({'anomalies': []}), json.dumps({'timestamp': 'hier'}), json.dumps([1])):
        s = DashboardManager.fft_scan_status_from_payload(raw, NOW)
        assert s == {'last_scan': None, 'scanned': None, 'stale': True}, raw


def test_an_unreachable_redis_is_reported_as_stale_not_as_calm(monkeypatch):
    import redis
    monkeypatch.setattr(redis, 'from_url', lambda *a, **k: (_ for _ in ()).throw(OSError('redis hors service')))
    assert DashboardManager.get_fft_scan_status(object())['stale'] is True


def test_the_route_returns_the_scan_state_and_the_page_uses_it():
    route = (REPO / 'Flask' / 'sdr' / 'routes_sdr_dashboard.py').read_text(encoding='utf-8')
    assert "'scan': dashboard_manager.get_fft_scan_status()" in route
    page = (REPO / 'templates' / 'sdr_dashboard.html').read_text(encoding='utf-8')
    block = page[page.index('function renderAlerts(alerts, scan)'):page.index('const levelColors')]
    assert block.index('!scan || scan.stale') < block.index('Aucune alerte active')            # le doute d'abord
    assert 'état inconnu' in block and 'renderAlerts([], null)' in page
