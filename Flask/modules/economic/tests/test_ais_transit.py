"""
Transit AIS aux passages stratégiques : comptage sur tous les navires (et non sur
les 500 plus rapides destinés à la carte), distinction « pas de données » /
« pas de trafic », lecture des variations par la théorie des jeux.
"""

from datetime import datetime, timedelta

from Flask.modules.economic import ais_transit
from Flask.modules.geopolitical.connectors.aisstream import AISStreamConnector

NOW = datetime(2026, 9, 30, 12, 0, 0)


def _feed(connector, mmsi, lat, lon, sog, nav_status=0, cog=20.0):
    connector._handle_position(str(mmsi), {'latitude': lat, 'longitude': lon, 'ShipName': str(mmsi)},
                               {'Sog': sog, 'Cog': cog, 'NavigationalStatus': nav_status, 'TrueHeading': 511})


def test_slow_strait_and_moored_ships_counted_beyond_display_cap():
    c = AISStreamConnector(api_key='x')
    # 600 navires rapides dans la Manche : ils remplissent à eux seuls le plafond d'affichage
    for i in range(600):
        _feed(c, 100000 + i, 51.0, 1.5, sog=15)
    # 20 navires lents dans le Bosphore, 30 amarrés à Jebel Ali
    for i in range(20):
        _feed(c, 200000 + i, 41.10, 29.05, sog=6)
    for i in range(30):
        _feed(c, 300000 + i, 25.00, 55.05, sog=0, nav_status=5)

    assert len(c.get_vessels()) == AISStreamConnector.MAX_VESSELS
    assert not any(v['lat'] > 41 and v['lon'] > 29 for v in c.get_vessels())  # l'ancien piège

    stats = c.get_passage_stats()
    bosphore = [v for v in stats['vessels'] if v['passage'] == 'Bosphore']
    assert len(bosphore) == 20 and all(v['underway'] for v in bosphore)
    assert c.get_port_counts()['AEJEA']['moored'] == 30


def test_ports_inside_old_strait_boxes_no_longer_count_as_transit():
    c = AISStreamConnector(api_key='x')
    _feed(c, 1, 25.00, 55.05, sog=12)   # au large de Jebel Ali : hors zone de comptage d'Ormuz
    _feed(c, 2, 26.50, 56.50, sog=12)   # dans le détroit d'Ormuz
    _feed(c, 3, 40.76, 29.60, sog=10)   # golfe d'Izmit : hors Bosphore
    passages = [v['passage'] for v in c.get_passage_stats()['vessels']]
    assert passages == ['Ormuz']


def _stats(vessels, seen=None):
    last_seen = seen if seen is not None else {v['passage']: NOW.isoformat() for v in vessels}
    return {'vessels': vessels, 'last_seen': last_seen, 'passages': list(ais_transit.PASSAGE_DIRECTIONS)}


def _vessel(passage, mmsi, underway=True, cog=20):
    return {'passage': passage, 'mmsi': mmsi, 'cog': cog, 'sog': 8 if underway else 0,
            'underway': underway, 'category': 'cargo', 'destination': ''}


def _history(counts, days=2, n=8):
    # Schéma 4 : chaque relevé porte la part des navires de type connu (ici, tous)
    return [{'schema': ais_transit.TRANSIT_SCHEMA,
             'timestamp': (NOW - timedelta(days=days, hours=i)).isoformat(),
             'passages': dict(counts), 'typed_share': {p: 1.0 for p in counts}} for i in range(n)]


def test_no_coverage_is_a_gap_not_minus_100():
    snap = ais_transit.summarize(_stats([_vessel('Suez', 1)]), NOW)
    assert 'Bosphore' in snap['no_coverage'] and 'Bosphore' not in snap['passages']
    deltas, gaps = ais_transit.compute_deltas(snap, _history({'Bosphore': 12, 'Suez': 1}), NOW)
    assert deltas['Bosphore'] is None and gaps == ['Bosphore']
    assert deltas['Suez'] == 0.0


def test_covered_strait_without_moving_ships_is_a_real_stop():
    # Bosphore fermé (brouillard) : navires au mouillage reçus, aucun en route
    vessels = [_vessel('Bosphore', i, underway=False) for i in range(1, 6)]
    snap = ais_transit.summarize(_stats(vessels), NOW)
    assert snap['passages']['Bosphore'] == 0 and snap['stopped']['Bosphore'] == 5
    deltas, gaps = ais_transit.compute_deltas(snap, _history({'Bosphore': 10}), NOW)
    assert deltas['Bosphore'] == -100.0 and gaps == []


def test_stale_coverage_is_a_gap():
    stale = {'Bosphore': (NOW - timedelta(hours=2)).isoformat()}
    snap = ais_transit.summarize(_stats([_vessel('Bosphore', 1, underway=False)], seen=stale), NOW)
    assert 'Bosphore' in snap['no_coverage']


def test_baseline_needs_enough_older_samples_and_current_schema():
    snap = ais_transit.summarize(_stats([_vessel('Suez', i) for i in range(1, 4)]), NOW)
    assert ais_transit.compute_deltas(snap, _history({'Suez': 6}, n=3), NOW)[0] == {}
    recent = _history({'Suez': 6}, days=0)  # moins de 24 h : pas une référence
    assert ais_transit.compute_deltas(snap, recent, NOW)[0] == {}
    old_schema = [dict(h, schema=1) for h in _history({'Suez': 6})]
    assert ais_transit.prune_history(old_schema, NOW) == []
    assert ais_transit.compute_deltas(snap, _history({'Suez': 6}), NOW)[0] == {'Suez': -50.0}


def test_directional_split_uses_heading():
    vessels = [_vessel('Bosphore', 1, cog=20), _vessel('Bosphore', 2, cog=200), _vessel('Bosphore', 3, cog=10)]
    d = ais_transit.summarize(_stats(vessels), NOW)['directional']['Bosphore']
    assert (d['a']['count'], d['b']['count']) == (2, 1)
    assert d['a']['label'] == 'Mer Noire'


def test_game_theory_reads_deltas_by_french_name():
    from Flask.modules.game_theory.data_bridge import transit_delta
    transit = {'deltas': {'Ormuz': -12.5, 'Bosphore': None}}
    assert transit_delta(transit, 'Hormuz') == -12.5
    assert transit_delta(transit, 'Ormuz') == -12.5
    assert transit_delta(transit, 'Bosphorus') is None
    assert transit_delta({}, 'Suez') is None


def test_inertia_ignores_passages_without_data():
    from Flask.modules.economic.lsi_inertia import LSIInertiaModel
    projections = LSIInertiaModel().compute_all_corridors({'Bosphore': None, 'Suez': -60.0})
    assert [p['passage'] for p in projections] == ['Suez']
