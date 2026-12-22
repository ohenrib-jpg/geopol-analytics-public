"""
Investo-Meter : alertes en lecture de cache, avec la date du calcul (audit alertes, 7 octobre 2026).

Avant : `get_alerts_full` recalculait TOUTES les alertes dans la requête quand le cache était vide (route publique, sans
limite de débit), contredisant `/api/alerts` « cache-only » ; et aucune date de calcul n'existait : une source périmée
paraissait fraîche, un cache vide ressemblait à « aucune alerte ».
"""

import json
import pathlib

from Flask.modules.investo_meter.tests.test_service import make_service, put

REPO = pathlib.Path(__file__).resolve().parents[4]
ALERT = {'id': 'a1', 'country': 'FR', 'sector': 'energy', 'severity': 'high', 'title': 'x'}


def test_the_alert_center_never_recomputes_in_the_request(monkeypatch):
    svc = make_service()
    called = []
    monkeypatch.setattr(svc, '_fetch_alerts', lambda: called.append(1) or [ALERT])
    out = svc.get_alerts_full()
    assert called == []                                            # avant : _fetch_alerts() dans la requête publique
    assert out['alerts'] == [] and out['warming'] is True and out['computed_at'] is None
    assert svc._redis.data.get('investo:alerts') is None           # et rien n'est écrit en cache par la requête


def test_a_filled_cache_is_served_with_its_computation_date():
    svc = make_service()
    put(svc, 'investo:alerts', [ALERT])
    put(svc, 'investo:alerts:meta', {'computed_at': '2026-10-07T10:20:00Z', 'count': 1})
    out = svc.get_alerts_full()
    assert [a['id'] for a in out['alerts']] == ['a1'] and out['warming'] is False
    assert out['computed_at'] == '2026-10-07T10:20:00Z'


def test_a_cache_filled_before_the_meta_existed_is_served_without_date():
    svc = make_service()
    put(svc, 'investo:alerts', [ALERT])
    out = svc.get_alerts_full()
    assert out['warming'] is False and out['computed_at'] is None   # pas de date inventée


def test_the_hourly_task_writes_the_date_next_to_the_alerts():
    src = (REPO / 'Flask' / 'tasks' / 'investo_tasks.py').read_text(encoding='utf-8')
    assert "svc._redis_write('investo:alerts', alerts, ttl=10800)" in src
    assert "'investo:alerts:meta'" in src and "'computed_at'" in src and "'count': len(alerts)" in src


def test_the_public_route_and_the_page_carry_the_date():
    routes = (REPO / 'Flask' / 'modules' / 'investo_meter' / 'routes.py').read_text(encoding='utf-8')
    assert "'computed_at': (service._redis_read('investo:alerts:meta') or {}).get('computed_at')" in routes
    js = (REPO / 'static' / 'js' / 'investo_meter.js').read_text(encoding='utf-8')
    assert 'INV_ALERTS_META={computed_at:(raw.alerts&&raw.alerts.computed_at)||null' in js
    view = js[js.index('function renderAlertsView'):js.index('var listBody=')]
    assert 'inv.alerts_warming' in view and 'inv.alerts_computed' in view
