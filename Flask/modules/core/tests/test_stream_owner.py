"""
Un seul propriétaire pour le WebSocket AIS, qui renouvelle son verrou et publie lui-même (audit, addendum 61).

Relevé du 01/11/2026 sur le serveur : `ais:health` disait « degraded, connected false, 0 message » et
`ais:passage_stats` était vide (les neuf passages sans couverture, donc sans delta), alors que le journal du worker
montrait des milliers de positions reçues par un autre processus. Le verrou (12 min) n'était renouvelé que si la tâche
retombait sur le processus propriétaire ; il expirait, et le processus suivant publiait l'état d'un connecteur neuf.

Redis et le connecteur sont des doublures : elles prouvent la logique, pas le flux réel. Contrôle sur le serveur, dix
minutes après le déploiement :
    redis-cli GET ais:health ; redis-cli GET ais:ws_owner
"""

import threading

from Flask.lib import stream_owner as S


class FakeRedis:
    def __init__(self):
        self.kv, self.ttl = {}, {}

    def get(self, key):
        return self.kv.get(key)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.kv:
            return False
        self.kv[key], self.ttl[key] = value, ex
        return True

    def expire(self, key, ttl):
        self.ttl[key] = ttl


def test_the_owner_keeps_its_lock_and_others_do_not_take_it():
    rc = FakeRedis()
    assert S.claim(rc, 'ais:ws_owner', 'ais-ws-1', 180)
    assert not S.claim(rc, 'ais:ws_owner', 'ais-ws-2', 180)
    rc.ttl['ais:ws_owner'] = 5
    assert S.claim(rc, 'ais:ws_owner', 'ais-ws-1', 180) and rc.ttl['ais:ws_owner'] == 180


def test_the_owner_renews_and_publishes_from_its_own_thread():
    rc, published, stop = FakeRedis(), [], threading.Event()

    def publish():
        published.append(rc.ttl.get('ais:ws_owner'))
        if len(published) == 3:
            stop.set()
    S.heartbeat(lambda: rc, 'ais:ws_owner', 'ais-ws-1', 180, 0, publish, lambda: None, stop)
    assert published == [180, 180, 180]                                        # sans que la tâche ne revienne


def test_an_owner_that_lost_its_lock_stops_its_connector():
    rc, lost = FakeRedis(), []
    rc.set('ais:ws_owner', 'ais-ws-2')
    S.heartbeat(lambda: rc, 'ais:ws_owner', 'ais-ws-1', 180, 0, lambda: None, lambda: lost.append(1),
                threading.Event())
    assert lost == [1]


class FakeConnector:
    def __init__(self, positions):
        self.positions = positions

    def health(self):
        return {'status': 'healthy' if self.positions else 'warming_up', 'total_positions': self.positions}

    def get_geojson(self):
        return {'vessel_count': 3}

    def get_passage_stats(self):
        return {'vessels': [{'passage': 'Suez'}], 'last_seen': {'Suez': 'x'}}

    def get_port_counts(self):
        return {}

    def drain_new_types(self):                 # registre des types (addendum 70) : rien de nouveau
        return {}

    def known_types_count(self):
        return 0


def test_a_connector_that_has_received_nothing_publishes_only_its_health(monkeypatch):
    import Flask.tasks.scheduled_tasks as T
    written = {}
    monkeypatch.setattr(T, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, value))
    assert T.ais_publish(FakeConnector(0))['published'] is False
    assert set(written) == {'ais:health'}                                       # avant : passages vides publiés
    assert T.ais_publish(FakeConnector(500))['published'] is True
    assert written['ais:passage_stats']['last_seen'] == {'Suez': 'x'}


def test_a_process_that_is_not_the_owner_closes_its_connector(monkeypatch):
    import Flask.tasks.scheduled_tasks as T
    rc = FakeRedis()
    rc.set('ais:ws_owner', 'ais-ws-autre')
    stopped = []

    class Old:
        _ws_thread = None

        def stop(self):
            stopped.append(1)
    monkeypatch.setenv('AISSTREAM_API_KEY', 'cle')
    monkeypatch.setattr(T, 'redis_conn', lambda: rc)
    monkeypatch.setattr(T, '_ais_connector', Old())
    assert T.ais_snapshot.run()['skipped'] is True
    assert stopped == [1] and T._ais_connector is None                        # avant : connecteur laissé ouvert


def test_lightning_follows_the_same_single_owner(monkeypatch):
    import Flask.tasks.scheduled_tasks as T
    rc = FakeRedis()
    rc.set('lightning:ws_owner', 'blitz-ws-autre')
    stopped = []

    class Old:
        _ws_thread = None

        def stop(self):
            stopped.append(1)
    monkeypatch.setattr(T, 'redis_conn', lambda: rc)
    monkeypatch.setattr(T, '_lightning_connector', Old())
    assert T.lightning_snapshot.run()['skipped'] is True
    assert stopped == [1] and T._lightning_connector is None                  # avant : connecteur laissé ouvert
