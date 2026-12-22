"""
Signal d'OMEGA par pays (`Flask/lib/omega_country_signal.py`, addendum 103, P12) : graphes construits pour le test (les
doublures prouvent la logique, pas le graphe réel). Sur le serveur, après quelques passages d'OMEGA :
`redis-cli --raw GET omega:country_signal:history | python3 -c "import json,sys; print(json.loads(sys.stdin.read())[-1])"`.
Module nouveau : aucun ancien comportement à faire échouer.
"""

from datetime import datetime, timezone

from Flask.lib import omega_country_signal as cs
from Flask.modules.archive.sources import REDIS_SERIES

NAMES = {'IN': 'Inde', 'IR': 'Iran', 'KZ': 'Kazakhstan'}


class Store:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def put(self, key, value, ttl):
        self.data[key] = value


def graph(*events):
    return {'nodes': [{'id': i, 'type': 'event', 'location': loc, 'value': w} for i, loc, w in events]
            + [{'id': 'm1', 'type': 'material', 'location': 'Inde', 'value': 1.0}]}


def test_events_are_counted_once_a_day_by_established_country_with_their_largest_weight():
    store, morning = Store(), datetime(2026, 11, 11, 8, tzinfo=timezone.utc)
    cs.record(graph(('e1', 'Inde', 0.4), ('e2', 'Iran', 0.6), ('e3', 'Golfe Persique', 0.9)), store.get, store.put,
              morning, NAMES)
    point = cs.record(graph(('e1', 'Inde', 0.7), ('e4', 'Inde', None), ('e3', 'Golfe Persique', 0.9)), store.get,
                      store.put, morning.replace(hour=20), NAMES)
    assert point['countries']['IN'] == {'events': 2, 'weight': 0.7, 'unweighted': 1}     # e1 une fois, poids le plus grand
    assert point['countries']['IR'] == {'events': 1, 'weight': 0.6, 'unweighted': 0}
    assert point['unlocated'] == 1                                   # le golfe Persique n'est aucun pays (règle 8)
    assert len(store.data[cs.HISTORY_KEY]) == 1                      # le point du jour est réécrit, pas doublé


def test_a_new_day_starts_a_new_point_and_the_history_keeps_ninety_days():
    store = Store()
    store.data[cs.HISTORY_KEY] = [{'date': f'2026-08-{d:02d}', 'countries': {}} for d in range(1, 32)] + [
        {'date': f'2026-09-{d:02d}', 'countries': {}} for d in range(1, 31)] + [
        {'date': f'2026-10-{d:02d}', 'countries': {}} for d in range(1, 32)]
    point = cs.record(graph(('e9', 'Kazakhstan', 0.2)), store.get, store.put,
                      datetime(2026, 11, 1, 1, tzinfo=timezone.utc), NAMES)
    history = store.data[cs.HISTORY_KEY]
    assert len(history) == cs.HISTORY_POINTS and history[-1] == point and point['countries']['KZ']['events'] == 1
    assert store.data[cs.TODAY_KEY]['date'] == '2026-11-01'


def test_the_archive_reads_the_daily_history():
    assert any(s.key == cs.HISTORY_KEY for s in REDIS_SERIES)


def test_hong_kong_counts_in_the_chinese_whole_by_convention():
    # Décision de l'auteur du 11/11/2026 : échoue sur l'ancien omega_zones (Hong Kong n'y désignait aucun pays)
    store = Store()
    point = cs.record(graph(('h1', 'Hong Kong', 0.5)), store.get, store.put, datetime(2026, 11, 11, tzinfo=timezone.utc),
                      {'CN': 'Chine'})
    assert point['countries'] == {'CN': {'events': 1, 'weight': 0.5, 'unweighted': 0}} and point['unlocated'] == 0
