"""
Veille militaire en Baltique (décision de l'auteur du 02/11/2026 ; audit, addendum 69) et mémoire du connecteur AIS.

- « On peut rajouter une souscription AIS Baltique » : deux zones resserrées sur les bases de la flotte russe
  (Kaliningrad, golfe de Finlande), où seuls les navires militaires sont relevés ; ni volume de transit, ni indice.
- Défaut trouvé en chemin : le connecteur n'oubliait jamais un navire (le dictionnaire grossissait sans fin).

Doublure du connecteur : elle prouve la logique, pas les relevés réels (commande de l'addendum 68).
"""

from datetime import datetime, timedelta

from Flask.modules.economic import ais_transit
from Flask.modules.geopolitical.connectors.aisstream import AISStreamConnector


def _ship(c, mmsi, lat, lon, ship_type, sog=12.0):
    c._handle_static(str(mmsi), {}, {'Name': f'N{mmsi}', 'Type': ship_type})
    c._handle_position(str(mmsi), {'latitude': lat, 'longitude': lon, 'ShipName': f'N{mmsi}'},
                       {'Sog': sog, 'Cog': 270.0, 'NavigationalStatus': 0, 'TrueHeading': 511})


def test_baltic_military_watch_without_any_transit_volume():
    from Flask.modules.geopolitical.connectors.aisstream import MILITARY_WATCH_ZONES, _ALL_BBOXES
    assert all(z['bbox'] in _ALL_BBOXES for z in MILITARY_WATCH_ZONES)      # zones souscrites
    c = AISStreamConnector(api_key='x')
    _ship(c, 1, 54.70, 19.90, 35)                       # bâtiment au large de Baltiysk
    _ship(c, 2, 59.95, 29.70, 35, sog=0)                # à Kronstadt
    _ship(c, 3, 59.90, 27.00, 80)                       # pétrolier du golfe de Finlande
    snap = ais_transit.summarize(c.get_passage_stats(), datetime.utcnow())
    assert snap['military']['Baltique : Kaliningrad'] == {'present': 1, 'underway': 1, 'vessels': ['N1']}
    assert snap['military']['Baltique : golfe de Finlande'] == {'present': 1, 'underway': 0, 'vessels': ['N2']}
    assert not any(p.startswith('Baltique') for p in snap['passages'])      # ni volume, ni variation


def test_the_connector_forgets_ships_silent_for_hours():
    c = AISStreamConnector(api_key='x')
    _ship(c, 7, 36.0, -5.6, 70)
    c._vessels['7']['last_update'] = (datetime.utcnow() - timedelta(hours=7)).isoformat()
    _ship(c, 8, 36.0, -5.6, 70)
    c.get_passage_stats()
    assert set(c._vessels) == {'8'}                     # avant : '7' gardé indéfiniment
