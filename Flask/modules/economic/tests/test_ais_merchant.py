"""
Passages AIS : navires marchands seuls pour le volume, veille militaire à part (décisions de l'auteur du 02/11/2026 ;
audit, addendum 68).

- « Les transports marchands sont capitaux, pas les transports de plaisance » : le volume ne compte que les cargos et
  les pétroliers ; ni passagers (les bacs du Bosphore), ni pêche, ni plaisance, ni navires sans type connu (« soit de
  petits navires de plaisance, soit des navires côtiers militaires »).
- Veille militaire : « détecter en temps court les déplacements de grandes flottes, qui n'avancent pas transpondeurs
  éteints » ; pas les opérations clandestines.
- Défaut trouvé en chemin : les types AIS 31 à 35 étaient tous « remorquage », le type 35 (militaire) compris.

Connecteur et relevés sont des doublures : ils prouvent la logique, pas les comptages réels. Contrôle sur le serveur :
`lsi:transit:volumes` (`passages`, `excluded`, `military`), commande de l'addendum 68.
"""

from datetime import datetime, timedelta

from Flask.modules.economic import ais_transit
from Flask.modules.geopolitical.connectors.aisstream import AISStreamConnector, _ship_category

NOW = datetime(2026, 11, 3, 12, 0, 0)


def _ship(c, mmsi, lat, lon, ship_type, sog=10.0, nav_status=0):
    c._handle_static(str(mmsi), {}, {'Name': f'N{mmsi}', 'Type': ship_type})
    c._handle_position(str(mmsi), {'latitude': lat, 'longitude': lon, 'ShipName': f'N{mmsi}'},
                       {'Sog': sog, 'Cog': 20.0, 'NavigationalStatus': nav_status, 'TrueHeading': 511})


def test_only_merchant_ships_make_the_transit_volume():
    c = AISStreamConnector(api_key='x')
    for mmsi, ship_type in ((1, 70), (2, 84), (3, 60), (4, 30), (5, 37), (6, 0), (7, 52)):
        _ship(c, mmsi, 41.10, 29.05, ship_type)           # Bosphore : cargo, pétrolier, bac, pêche, plaisance, ?, tug
    snap = ais_transit.summarize(c.get_passage_stats(), datetime.utcnow())
    assert snap['passages']['Bosphore'] == 2                # avant : 7
    assert snap['excluded']['Bosphore'] == {'passenger': 1, 'fishing': 1, 'sail/pleasure': 1, 'unknown': 1,
                                            'special': 1}
    assert set(snap['cargo_mix']['Bosphore']) == {'cargo', 'tanker'}


def test_military_ais_type_is_no_longer_towing():
    assert _ship_category(35)[0] == 'military'               # avant : « towing »
    assert _ship_category(32)[0] == 'towing' and _ship_category(37)[0] == 'sail/pleasure'


def test_military_watch_covers_the_wider_zone_and_says_when_it_sees_nothing():
    c = AISStreamConnector(api_key='x')
    _ship(c, 10, 26.50, 56.50, 70)                           # cargo dans le détroit d'Ormuz
    _ship(c, 11, 25.20, 56.80, 35, sog=14)                   # bâtiment militaire au large, hors zone de comptage
    _ship(c, 12, 25.30, 56.90, 35, sog=0, nav_status=1)      # au mouillage
    snap = ais_transit.summarize(c.get_passage_stats(), datetime.utcnow())
    assert snap['military']['Ormuz'] == {'present': 2, 'underway': 1, 'vessels': ['N11', 'N12']}
    assert snap['passages']['Ormuz'] == 1                    # les militaires n'entrent pas dans le volume
    assert snap['military']['Suez'] is None                  # aucune position reçue : ni 0, ni « pas de flotte »


def test_the_former_counting_definition_gives_no_baseline():
    hist = [{'schema': 2, 'timestamp': (NOW - timedelta(days=2, hours=h)).isoformat(), 'passages': {'Gibraltar': 40}}
            for h in range(10)]
    kept = ais_transit.prune_history(hist, NOW)
    snapshot = {'passages': {'Gibraltar': 12}, 'no_coverage': []}
    deltas, _ = ais_transit.compute_deltas(snapshot, kept, NOW)
    assert deltas == {}                                      # avant : −70 % (tous navires contre marchands seuls)


def test_the_oracle_restarts_the_transit_component_with_the_new_count():
    from Flask.oracle import components as C
    comp = next(c for c in C.COMPONENTS if c.name == 'transit')
    book = {'transit': {'mean': 0.0, 'var': 25.0, 'n': 300}}
    value = {'schema': 3, 'deltas': {'Gibraltar': -40.0}}
    s = C.score(comp, comp.extract(value), book, basis=comp.basis(value))
    assert s['status'] == 'warming' and book['transit']['basis'] == 3


def test_weak_signals_cut_the_transit_series_at_the_change_of_definition():
    from Flask.modules.weak_signals import recorders
    assert {m for m, _, _ in recorders._transit({'schema': 3, 'passages': {'Gibraltar': 12}})} == \
        {'log.ais_transit_merchant'}
    assert {m for m, _, _ in recorders._transit({'schema': 2, 'passages': {'Gibraltar': 40}})} == {'log.ais_transit'}
