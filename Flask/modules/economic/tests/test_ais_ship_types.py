"""
Types des navires AIS : registre durable et garde sur la part des types connus (audit, addendum 70).

Relevé du 02/11/2026 (22:45, heure de Paris), une demi-heure après un redémarrage du connecteur : 4 957 messages de
données statiques pour 7 844 positions et 1 739 navires actifs, mais 103 navires sur 156 sans type dans les zones de
comptage (Malacca : 61 inconnus pour 1 marchand). Les données statiques sont rares pour chaque navire, et le connecteur
oubliait tous les types à chaque redémarrage. Le volume marchand (addendum 68) était donc sous-compté, et le remplissage
progressif des types aurait fait croire à une hausse du trafic.

Connecteur et Redis sont des doublures : ils prouvent la logique, pas la couverture réelle (commande de l'addendum 70).
"""

from datetime import datetime, timedelta

import pytest

from Flask.modules.economic import ais_transit
from Flask.modules.geopolitical.connectors.aisstream import AISStreamConnector

NOW = datetime(2026, 11, 3, 12, 0, 0)


class _Redis:
    def __init__(self):
        self.h = {}

    def pipeline(self):
        return self

    def hset(self, key, mapping):
        self.h.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})

    def expire(self, key, ttl):
        pass

    def execute(self):
        pass

    def hgetall(self, key):
        return dict(self.h.get(key, {}))


def _position(c, mmsi, lat=1.5, lon=101.0, sog=12.0):            # Malacca
    c._handle_position(str(mmsi), {'latitude': lat, 'longitude': lon, 'ShipName': f'N{mmsi}'},
                       {'Sog': sog, 'Cog': 300.0, 'NavigationalStatus': 0, 'TrueHeading': 511})


def test_a_type_received_once_survives_a_restart_of_the_connector():
    pytest.importorskip('celery')
    from Flask.tasks.scheduled_tasks import ais_load_types, ais_save_types
    rc = _Redis()
    before = AISStreamConnector(api_key='x')
    before._handle_static('1', {}, {'Name': 'EVER GIVEN', 'Type': 70})
    _position(before, 1)
    assert ais_save_types(before, rc) == 1
    after = AISStreamConnector(api_key='x')                      # redémarrage : aucune donnée statique reçue
    assert ais_load_types(after, rc) == 1
    _position(after, 1)
    snap = ais_transit.summarize(after.get_passage_stats(), datetime.utcnow())
    assert snap['passages']['Malacca'] == 1                      # avant : 0, navire « unknown »


def test_a_static_message_without_type_does_not_erase_a_known_type():
    c = AISStreamConnector(api_key='x')
    c._handle_static('2', {}, {'Name': 'TANKER', 'Type': 84})
    _position(c, 2)
    c._handle_static('2', {}, {'Name': 'TANKER', 'Type': 0})     # « non disponible »
    assert c._vessels['2']['ship_type'] == 84                    # avant : 0


def _stats(categories):
    vessels = [{'passage': 'Gibraltar', 'mmsi': i, 'cog': 90, 'sog': 10, 'underway': True, 'category': cat,
                'destination': ''} for i, cat in enumerate(categories, 1)]
    return {'vessels': vessels, 'last_seen': {'Gibraltar': NOW.isoformat()}, 'passages': ['Gibraltar']}


def _history(count, share, n=8):
    return [{'schema': ais_transit.TRANSIT_SCHEMA, 'timestamp': (NOW - timedelta(days=2, hours=i)).isoformat(),
             'passages': {'Gibraltar': count}, 'typed_share': {'Gibraltar': share}} for i in range(n)]


def test_no_variation_while_too_few_types_are_known():
    snap = ais_transit.summarize(_stats(['cargo'] + ['unknown'] * 3), NOW)
    assert snap['typed_share']['Gibraltar'] == 0.25
    deltas, gaps = ais_transit.compute_deltas(snap, _history(10, 1.0), NOW)
    assert deltas['Gibraltar'] is None and gaps == ['Gibraltar']        # avant : −90 %


def test_the_baseline_ignores_readings_whose_types_were_too_little_known():
    snap = ais_transit.summarize(_stats(['cargo'] * 9 + ['unknown']), NOW)
    deltas, _ = ais_transit.compute_deltas(snap, _history(2, 0.3), NOW)
    assert deltas == {}                                          # avant : +350 % contre une référence sous-comptée
    deltas, _ = ais_transit.compute_deltas(snap, _history(9, 0.95), NOW)
    assert deltas['Gibraltar'] == 0.0
