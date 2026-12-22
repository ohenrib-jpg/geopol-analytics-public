"""
Partage du quota Copernicus (Q13 de l'audit satellite, décision de l'auteur du 11/12/2026) : « priorité aux traitements
logiciels, reliquat pour les recherches UI, plus de restriction pour les utilisateurs non inscrits ».

- le balayage des ports compte ses requêtes (API Process) dans le mois, à part des tuiles ;
- chaque balayage note son coût ; la réserve du moteur pour le reste du mois est le plus fort des derniers coûts, fois
  les balayages restants du mois (06:30, 14:30 et 22:30, heure de Paris) ;
- les tuiles du panneau s'arrêtent au quota du mois moins les requêtes du moteur et sa réserve ; tant qu'aucun balayage
  n'est mesuré, la réserve est inconnue et le dit ;
- 60 tuiles par heure pour un visiteur non inscrit, 120 pour un compte.

Doublures : un faux Redis (compteurs) et une fausse API Process. Elles prouvent la règle, pas la consommation réelle ;
sur le serveur, l'état se lit sans rien compter :
    curl -s https://geopolanalytics.fr/satellite/api/advanced/quota | python3 -m json.tool
"""
import json
from datetime import datetime, timezone

import pytest

from Flask.modules.satellite.services import copernicus_tiles as ct
from Flask.modules.satellite.services.copernicus_tiles import TileQuota

NOW = datetime(2026, 12, 8, 21, 30, 15, tzinfo=timezone.utc)   # 22:30:15 à Paris : le balayage de 22:30 vient de partir
MONTH, DAY = 'sat:cdse:tiles:m:202612', 'sat:cdse:tiles:d:20261208'
ENGINE = 'sat:cdse:engine:m:202612'
SCANS = 'sat:cdse:engine:scans'


class FakeRedis:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def mget(self, keys):
        return [None if self.values.get(k) is None else str(self.values[k]) for k in keys]

    def get(self, key):
        v = self.values.get(key)
        return None if v is None else str(v)

    def set(self, key, value, ex=None):
        self.values[key] = value
        return True

    def pipeline(self):
        redis, ops = self, []

        class Pipe:
            def incr(self, key):
                ops.append(('incr', key))

            def decr(self, key):
                ops.append(('decr', key))

            def expire(self, key, ttl):
                ops.append(('expire', key))

            def execute(self):
                out = []
                for op, key in ops:
                    if op in ('incr', 'decr'):
                        redis.values[key] = int(redis.values.get(key, 0)) + (1 if op == 'incr' else -1)
                        out.append(redis.values[key])
                    else:
                        out.append(True)
                return out
        return Pipe()


def quota(redis, **kw):
    return TileQuota(redis_factory=lambda: redis, now=lambda: NOW, **kw)


def scans(*costs):
    return json.dumps([{'requests': c, 'at': '2026-12-08T13:30:00+00:00'} for c in costs])


# ── Visiteurs ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_anonymous_visitor_gets_60_tiles_an_hour_an_account_120():
    q = quota(FakeRedis())
    assert q.state('ip1.2.3.4')['visitor']['limit'] == 60
    assert q.state('u42')['visitor']['limit'] == 120


def test_an_anonymous_visitor_is_refused_at_60_with_the_reason():
    redis = FakeRedis({'sat:cdse:tiles:v:ip1.2.3.4:2026120821': 60})
    refusal = quota(redis).reserve('ip1.2.3.4')
    assert refusal['part'] == 'visitor' and '60 tuiles Copernicus par heure' in refusal['reason']
    assert quota(redis).reserve('u42') is None                 # un compte passe


# ── Le moteur d'abord ───────────────────────────────────────────────────────────────────────────────────────────

def test_the_scans_left_in_the_month_follow_the_paris_schedule():
    # après le balayage de 22:30 (Paris) du 08/12 : du 09 au 31 décembre, 23 jours de trois balayages
    assert ct.engine_scans_left(NOW) == 69
    # le 31/12 à 20:00 UTC (21:00 à Paris) : reste celui de 22:30 à Paris (21:30 UTC), encore en décembre en UTC
    assert ct.engine_scans_left(datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc)) == 1


def test_tiles_stop_at_the_quota_minus_the_engine_requests_and_its_reserve():
    redis = FakeRedis({MONTH: 5000, DAY: 100, ENGINE: 1000, SCANS: scans(40, 38, 12)})
    s = quota(redis).state('u42')
    reserve = 40 * 69                       # le plus fort des derniers coûts, fois les balayages restants
    assert s['engine'] == {'used': 1000, 'scan_cost': 40, 'scans_left': 69, 'reserve': reserve,
                           'requests_per_month': 10_000}
    assert s['month'] == {'used': 5000, 'limit': 10_000 - 1000 - reserve, 'remaining': 10_000 - 1000 - reserve - 5000}
    # part du jour : reste des tuiles avant aujourd'hui, sur les 24 jours restants
    assert s['day']['limit'] == (10_000 - 1000 - reserve - 4900) // 24


def test_a_tile_is_refused_when_only_the_engine_reserve_is_left():
    redis = FakeRedis({MONTH: 10_000 - 1000 - 40 * 69, ENGINE: 1000, SCANS: scans(40)})
    refusal = quota(redis).reserve(None)                       # superadmin compris
    assert refusal['part'] == 'month' and 'balayage des ports' in refusal['reason']


def test_without_a_measured_scan_the_reserve_is_unknown_and_said():
    redis = FakeRedis({MONTH: 100, ENGINE: 30})
    s = quota(redis).state('u42')
    assert s['engine']['reserve'] is None and s['engine']['scan_cost'] is None
    assert s['engine']['reason']
    assert s['month']['limit'] == 10_000 - 30                  # les requêtes du moteur déjà faites sont retirées


def test_a_tile_cap_set_on_the_server_still_applies():
    s = quota(FakeRedis({SCANS: scans(10)}), tiles_cap=4000).state('u42')
    assert s['month']['limit'] == 4000


# ── Comptage des requêtes du moteur ──────────────────────────────────────────────────────────────────────────────

def test_each_process_request_of_the_engine_is_counted_in_the_month(monkeypatch):
    from Flask.modules.satellite import port_engine
    redis = FakeRedis()
    monkeypatch.setattr(ct, '_redis_conn', lambda: redis)
    monkeypatch.setattr(ct, '_utcnow', lambda: NOW)

    class Resp:
        status_code, text, headers = 500, 'erreur', {}
    monkeypatch.setattr(port_engine.requests, 'post', lambda *a, **k: Resp())
    payload = {'output': {'responses': [{'identifier': 'default'}]}}
    for _ in range(2):
        with pytest.raises(RuntimeError):
            port_engine.process('jeton-factice', payload)
    assert redis.values[ENGINE] == 2                           # une requête envoyée compte, même en échec


def test_counting_never_blocks_the_engine(monkeypatch):
    def broken():
        raise ConnectionError('redis injoignable')
    monkeypatch.setattr(ct, '_redis_conn', broken)
    ct.count_engine_request()                                  # aucune exception
    monkeypatch.setattr(ct, '_redis_conn', lambda: None)
    ct.count_engine_request()


def test_a_scan_records_its_cost_and_the_last_nine_are_kept(monkeypatch):
    redis = FakeRedis({SCANS: scans(*range(1, 10))})
    monkeypatch.setattr(ct, '_redis_conn', lambda: redis)
    monkeypatch.setattr(ct, '_utcnow', lambda: NOW)
    ct.record_scan_cost(55)
    kept = json.loads(redis.values[SCANS])
    assert [k['requests'] for k in kept] == [55, 1, 2, 3, 4, 5, 6, 7, 8]


def test_the_port_scan_task_records_what_it_requested(monkeypatch):
    from Flask.modules.satellite import port_engine
    redis = FakeRedis()
    monkeypatch.setattr(ct, '_redis_conn', lambda: redis)
    monkeypatch.setattr(ct, '_utcnow', lambda: NOW)
    calls = []

    def measure(port, token, rget, rset):
        ct.count_engine_request()
        ct.count_engine_request()                              # deux requêtes par port
        calls.append(port['code'])
        return {'occupancy': None, 'method': None, 'error': 'no_acquisition', 'engine': 'process_api'}
    monkeypatch.setattr(port_engine, 'measure_port', measure)
    from Flask.tasks import scheduled_tasks
    monkeypatch.setattr(scheduled_tasks, 'redis_conn', lambda: None)
    monkeypatch.setattr(scheduled_tasks, 'redis_get',
                        lambda key: {'token': 'jeton-factice'} if key == 'sat:cdse:token' else None)
    monkeypatch.setattr(scheduled_tasks, 'redis_set', lambda key, value, ttl=None: None)
    monkeypatch.setattr('time.sleep', lambda s: None)
    scheduled_tasks.scan_port_occupancy()
    assert calls, 'le balayage doit avoir mesuré des ports'
    assert json.loads(redis.values[SCANS])[0]['requests'] == 2 * len(calls)


def test_the_schedule_used_for_the_reserve_is_the_beat_schedule():
    from Flask.celery_app import celery_app
    sched = celery_app.conf.beat_schedule['scan-port-occupancy']['schedule']
    hours = sorted(sched.hour) if hasattr(sched, 'hour') else sorted(int(h) for h in str(sched['hour']).split(','))
    minutes = sorted(sched.minute) if hasattr(sched, 'minute') else [int(sched['minute'])]
    assert sorted(ct.ENGINE_SCANS_PARIS) == [(h, m) for h in hours for m in minutes]
