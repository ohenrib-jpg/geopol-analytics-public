"""
Panneau « Relations et décisions » : événements DATÉS lus dans `relation_events` (décisions de l'ONU, bascules bilatérales,
changements d'avis aux voyageurs). Les événements sont construits avec les fonctions de PRODUCTION (`resolution_events`,
`vote_events`, `to_events`, `events_from_snapshots`), pas écrits à la main : leur forme est celle que la base contient.
"""

from datetime import date, timedelta

import pytest

flask = pytest.importorskip('flask')

from Flask.modules.relations import advisory_events, bilateral_shift as bs                          # noqa: E402
from Flask.modules.relations.model import RelationEvent                                              # noqa: E402
from Flask.modules.relations.store import MemoryStore                                                # noqa: E402
from Flask.modules.relations.un_events import resolution_events, vote_events                         # noqa: E402
from Flask.modules.weak_signals import routes, view                                                  # noqa: E402

TODAY = date.today()


def day(back):
    return TODAY - timedelta(days=back)


class _TestDay(date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture(autouse=True)
def _the_route_reads_the_same_day_as_the_module(monkeypatch):
    """TODAY est lu à l'import, la route lit `date.today()` à chaque appel : un test qui franchit minuit UTC (la CI du
    25/10 → 26/10 l'a fait) comparait deux jours différents. La route lit désormais le jour du module."""
    monkeypatch.setattr(routes, 'date', _TestDay)


def resolution(number, back, targets=('HT',), **flags):
    flags = flags or {'mandate': True, 'renewal': True}
    return resolution_events({'number': number, 'year': 2026, 'date': day(back), 'targets': list(targets), 'flags': flags,
                              'subject_scores': {}, 'meeting': 9000 + number})


def vote(number, back, target='SD', *, in_favour=('GB', 'FR'), against=(), abstaining=(), vetoes=(), result=None, index=0):
    result = result or ('vetoed' if vetoes else 'rejected' if against and not in_favour else 'adopted')
    parsed = {'draft': f'S/2026/{number}', 'object': 'draft resolution', 'result': result, 'in_favour': list(in_favour),
              'against': list(against), 'abstaining': list(abstaining), 'vetoes': list(vetoes), 'sponsors': ['GB'], 'resolution': None}
    return vote_events({'meeting': number, 'date': day(back), 'agenda': 'x', 'targets': [target], 'invited': []}, parsed, index)


def shift(pair=('IR', 'SA'), back=2, z=4.7, families=None):
    as_of = day(back)
    return bs.to_events(bs.Shift(pair=pair, metric='rupture', direction='tighten', as_of=as_of, onset=as_of - timedelta(days=2), z=z,
                                 value=12.0, baseline=0.0, sigma=0.5, window=7, events_in_window=12,
                                 families=families or {'measures': [{'id': 1}], 'advisories': [{'id': 2}]}))


def advisory(back=1):
    old, new = day(back + 1).isoformat(), day(back).isoformat()
    snap = lambda d, lvl: {'date': d, 'ok': ['CA', 'US'], 'c': {'US': {'CA': [lvl, 0]}}}        # noqa: E731
    return advisory_events.events_from_snapshots([snap(old, 1), snap(new, 2)])


def tariff(back=3):
    return [RelationEvent(source='federal_register', source_id='FR-1', layer='trade', kind='tariff', actor='US', event_date=day(back),
                          title='tarif', target='CN', stance='tighten', severity=3)]


def rows_of(*groups):
    store = MemoryStore()
    for events in groups:
        store.insert_many(events)
    return store.query(limit=1000)


# --- sélection et regroupement -----------------------------------------------------------------------------------------------

def test_a_text_aimed_at_several_countries_is_one_event_with_all_its_targets():
    items = view.dated_events_payload(rows_of(resolution(2830, 4, targets=('HT', 'SD', '*'), new_measures=True, arms_embargo=True)))
    assert len(items) == 1
    item = items[0]
    assert item['family'] == 'un_resolution' and item['source'] == 'un_sc_resolutions' and item['actor'] == 'UN'
    assert item['targets'] == ['*', 'HT', 'SD'] and item['date'] == day(4).isoformat()
    assert (item['layer'], item['kind'], item['stance'], item['severity']) == ('sanction', 'arms_embargo', 'tighten', 3)
    assert item['detail'] == {'resolution': 2830, 'year': 2026, 'measures': ['arms_embargo', 'new_measures']}
    assert item['key'] == 'un_sc_resolutions:S/RES/2830(2026)' and item['url'].startswith('https://undocs.org/')
    assert item['title'] == 'UN Security Council resolution 2830 (2026): sanctions measures imposed'
    assert 'adoptée le' in item['summary'] and 'Lecture automatique du texte' in item['summary']
    assert set(item) == {'key', 'date', 'family', 'source', 'layer', 'kind', 'stance', 'severity', 'actor', 'targets', 'title',
                         'summary', 'url', 'detail'}                                          # rien d'interne n'est exposé


def test_a_bilateral_shift_is_one_event_the_mirrored_direction_is_dropped():
    events = shift()
    assert len(events) == 2 and sum(1 for e in events if e.payload['mirror']) == 1               # le fait est enregistré deux fois
    items = view.dated_events_payload(rows_of(events))
    assert len(items) == 1
    item = items[0]
    assert item['family'] == 'bilateral_shift' and item['layer'] == 'diplomacy' and item['stance'] == 'tighten'
    assert item['actor'] == 'IR' and item['targets'] == ['SA'] and item['severity'] == 3
    assert item['detail'] == {'pair': ['IR', 'SA'], 'metric': 'rupture', 'window_days': 7, 'z': 4.7, 'families': ['advisories', 'measures']}


def test_a_travel_advisory_change_is_an_event_with_its_levels():
    items = view.dated_events_payload(rows_of(advisory()))
    assert len(items) == 1 and items[0]['family'] == 'advisory' and items[0]['layer'] == 'travel'
    assert items[0]['actor'] == 'CA' and items[0]['targets'] == ['US'] and items[0]['stance'] == 'tighten'
    assert items[0]['detail'] == {'issuer': 'CA', 'country': 'US', 'from': 1, 'to': 2, 'change': 'escalation', 'partial_to': False}


def test_only_dissenting_votes_are_events():
    """Unanimité (1) et simples abstentions (2) ne sont pas des événements ; une voix contre, une abstention d'un membre
    permanent, un rejet et un veto (3 et 4) en sont."""
    unanimous = vote(1, 9, in_favour=('GB', 'FR', 'US'))
    abstentions = vote(2, 8, abstaining=('BR',))
    against = vote(3, 7, against=('RU',))
    p5_abstention = vote(4, 6, abstaining=('CN',))
    veto = vote(5, 5, vetoes=('US',), against=('US',), result='vetoed')
    items = view.dated_events_payload(rows_of(unanimous, abstentions, against, p5_abstention, veto))
    assert [i['severity'] for i in items] == [4, 3, 3] and [i['key'].split(':', 1)[1] for i in items] == ['S/PV.5:0', 'S/PV.4:0', 'S/PV.3:0']
    assert items[0]['family'] == 'un_vote' and items[0]['detail']['vetoes'] == ['US'] and items[0]['detail']['result'] == 'vetoed'
    assert items[1]['detail']['p5_dissent'] == ['CN'] and items[1]['detail']['abstaining'] == ['CN']
    assert items[2]['detail']['against'] == ['RU'] and items[2]['detail']['in_favour'] == 2


def test_every_resolution_is_shown_whatever_its_intensity():
    plain = resolution(2800, 9, mandate=False, renewal=False)                 # intensité 1 : « résolution » sans mesure lue
    assert plain[0].severity == 1
    assert len(view.dated_events_payload(rows_of(plain))) == 1


def test_other_families_are_ignored_and_a_row_read_twice_is_one_event():
    rows = rows_of(tariff(), resolution(2830, 4), advisory())
    assert [i['family'] for i in view.dated_events_payload(rows)] == ['advisory', 'un_resolution']      # le tarif n'y est pas
    twice = view.dated_events_payload(rows + rows)
    assert len(twice) == 2 and next(i for i in twice if i['family'] == 'un_resolution')['targets'] == ['HT']


def test_the_key_of_an_event_is_the_source_and_the_identifier_not_the_identifier_alone():
    base = rows_of(resolution(2830, 4))[0]
    other = dict(base, source='travel_advisory', kind='advisory', layer='travel', actor='CA', target='US', id=base['id'] + 1,
                 payload={'issuer': 'CA', 'country': 'US', 'from': 1, 'to': 2, 'change': 'escalation'})   # même identifiant, autre source
    items = view.dated_events_payload([base, other])
    assert sorted(i['family'] for i in items) == ['advisory', 'un_resolution']


def test_an_empty_target_is_not_listed():
    row = dict(rows_of(resolution(2830, 4))[0], target='')
    assert view.dated_events_payload([row])[0]['targets'] == []


def test_events_come_newest_first_and_the_limit_keeps_the_newest():
    rows = rows_of(resolution(2801, 20), resolution(2803, 2), resolution(2802, 11), shift(back=6))
    items = view.dated_events_payload(rows)
    assert [i['date'] for i in items] == [day(2).isoformat(), day(6).isoformat(), day(11).isoformat(), day(20).isoformat()]
    assert [i['date'] for i in view.dated_events_payload(rows, limit=2)] == [day(2).isoformat(), day(6).isoformat()]
    assert view.dated_events_payload(rows, limit=0) == [] and view.dated_events_payload([]) == []


def test_two_events_of_the_same_day_keep_a_stable_order_by_arrival():
    first, second = resolution(2810, 3, targets=('IL',)), resolution(2811, 3, targets=('LB',))
    items = view.dated_events_payload(rows_of(first, second))
    assert [i['key'] for i in items] == ['un_sc_resolutions:S/RES/2811(2026)', 'un_sc_resolutions:S/RES/2810(2026)']      # le dernier arrivé d'abord


def test_events_of_the_same_day_from_the_two_selections_are_ordered_by_arrival_not_by_selection():
    """La route lit d'abord les décisions de l'ONU puis les bascules et avis : le même jour, le dernier arrivé en base passe devant."""
    store = MemoryStore()
    store.insert_many(resolution(2820, 3, targets=('IL',)))
    store.insert_many(shift(back=3))
    un_rows, other_rows = store.query(sources=['un_sc_resolutions']), store.query(kinds=['bilateral_shift'])
    items = view.dated_events_payload(un_rows + other_rows)
    assert [i['family'] for i in items] == ['bilateral_shift', 'un_resolution']


def test_a_payload_that_is_not_a_dictionary_does_not_break_the_panel():
    row = dict(rows_of(resolution(2830, 4))[0], payload='illisible')
    items = view.dated_events_payload([row])
    assert len(items) == 1 and items[0]['detail'] == {'resolution': None, 'year': None, 'measures': []}


def test_no_event_carries_a_level_or_a_z_score():
    """Des faits datés, pas des écarts : rien qui ressemble à un niveau « surveiller / actif / extrême » ni à un z."""
    items = view.dated_events_payload(rows_of(resolution(2830, 4), vote(3, 7, against=('RU',)), advisory()))
    for item in items:
        assert not ({'level', 'z', 'percentile', 'direction'} & set(item))


# --- route ------------------------------------------------------------------------------------------------------------------

class SpyStore(MemoryStore):
    def __init__(self):
        super().__init__()
        self.calls = []

    def query(self, limit=200, **kw):
        self.calls.append(dict(kw, limit=limit))
        return super().query(limit=limit, **kw)


@pytest.fixture
def client():
    app = flask.Flask(__name__)
    app.register_blueprint(routes.create_signals_blueprint())
    store = SpyStore()
    for group in (resolution(2830, 4, targets=('HT', 'SD')), resolution(2700, 200), vote(3, 7, against=('RU',)), vote(9, 3),
                  shift(back=2), advisory(), tariff()):
        store.insert_many(group)
    app.config['RELATIONS_STORE'] = store
    return app.test_client(), store, app


def test_the_route_returns_the_dated_events_of_the_window(client):
    c, _, _ = client
    body = c.get('/signals/api/dated-events').get_json()
    assert body['success'] is True and body['days'] == 60 and body['count'] == len(body['events']) == 4
    # du plus récent au plus ancien : avis (hier), bascule (2 j), résolution (4 j), vote (7 j) ; absents : vote unanime, tarif, résolution de 200 j
    assert [e['family'] for e in body['events']] == ['advisory', 'bilateral_shift', 'un_resolution', 'un_vote']
    assert body['events'][2]['targets'] == ['HT', 'SD']


def test_the_window_and_the_limit_are_parameters_with_safe_bounds(client):
    c, store, _ = client
    assert c.get('/signals/api/dated-events?days=365').get_json()['count'] == 5                  # la résolution de 200 jours entre
    assert c.get('/signals/api/dated-events?limit=2').get_json()['count'] == 2
    assert c.get('/signals/api/dated-events?days=abc&limit=zz').get_json()['days'] == 60
    assert c.get('/signals/api/dated-events?days=99999').get_json()['days'] == 365
    assert c.get('/signals/api/dated-events?days=-4').get_json()['days'] == 1
    assert c.get('/signals/api/dated-events?limit=9999').get_json()['count'] == 4


def test_the_route_reads_only_the_two_selections_from_the_event_store(client):
    c, store, _ = client
    c.get('/signals/api/dated-events?days=30')
    assert len(store.calls) == 2
    by_sources = next(k for k in store.calls if k.get('sources'))
    by_kinds = next(k for k in store.calls if k.get('kinds'))
    assert by_sources['sources'] == ['un_sc_resolutions', 'un_sc_votes'] and by_kinds['kinds'] == ['bilateral_shift', 'advisory']
    assert by_sources['since'] == by_kinds['since'] == day(30) and by_sources['limit'] == by_kinds['limit'] == routes.DATED_ROW_CAP


def test_a_store_failure_is_a_clean_500_without_details(client):
    c, store, _ = client

    def boom(**kw):
        raise RuntimeError('mot de passe de la base : secret')
    store.query = boom
    response = c.get('/signals/api/dated-events')
    assert response.status_code == 500 and response.get_json() == {'success': False, 'error': 'service indisponible'}
    assert 'secret' not in response.get_data(as_text=True)


def test_the_route_builds_its_store_on_first_use_and_keeps_it(monkeypatch):
    app = flask.Flask(__name__)
    app.register_blueprint(routes.create_signals_blueprint())
    made = []

    class Fake(MemoryStore):
        def __init__(self):
            super().__init__()
            made.append(self)
    monkeypatch.setattr('Flask.modules.relations.store.PgStore', Fake)
    c = app.test_client()
    assert c.get('/signals/api/dated-events').get_json()['count'] == 0
    c.get('/signals/api/dated-events')
    assert len(made) == 1 and app.config['RELATIONS_STORE'] is made[0]


def test_the_limit_and_the_row_cap_bound_a_very_busy_window():
    app = flask.Flask(__name__)
    app.register_blueprint(routes.create_signals_blueprint())
    store = MemoryStore()
    for i in range(300):
        store.insert_many(resolution(3000 + i, i % 300, targets=('HT',)))
    app.config['RELATIONS_STORE'] = store
    c = app.test_client()
    body = c.get('/signals/api/dated-events?days=365&limit=9999').get_json()
    assert body['count'] == view.DEFAULT_DATED_LIMIT * 2 == 240                                   # plafond de la route
    assert c.get('/signals/api/dated-events?days=365').get_json()['count'] == view.DEFAULT_DATED_LIMIT == 120
    newest = [e['date'] for e in body['events']]
    assert newest == sorted(newest, reverse=True) and newest[0] == day(0).isoformat()
