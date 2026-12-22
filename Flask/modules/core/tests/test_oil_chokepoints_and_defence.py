"""
OMEGA : le pétrole relié aux détroits ; la défense ne compte un conflit que par la demande (audit, addendum 82).

Relevé du 05/11/2026 (directions OMEGA) :
- l'escalade du Yémen (z = 29, 3 312 morts en septembre) atteignait le gallium, le terbium et le dysprosium par le
  corridor Chine → Europe, mais aucun chemin ne menait au brut : Brent et WTI sans aucune preuve signée. La chaîne
  Houthis / Bab-el-Mandeb → pétrole, attendue par l'auteur, s'arrêtait là ;
- la même escalade tirait la défense vers le bas par le coût du terbium (-0,794), plus fort que la demande (+0,5).

Graphe et index sont des doublures : elles prouvent la logique, pas les directions réelles.
"""

from datetime import datetime

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.modules.economic.logistics_stress_index import CHOKEPOINTS

NOW = datetime(2026, 11, 5, 22, 0)
OIL = {'BRENT': {'class': 'commodity_future', 'tickers': ['BZ=F']},
       'WTI': {'class': 'commodity_future', 'tickers': ['CL=F']}}
REGIME = {'signals': []}


def _yemen(z):
    index = {'computed_at': '2026-11-05T21:52:13Z', 'reference_month': '2026-10',
             'countries': {'YE': {'score': 79.2, 'lethal': 79.2, 'floor': 60.0, 'data_as_of': '2026-11-05T21:52:00',
                                  'escalation': {'z': z, 'month': '2026-09', 'z_previous': z}}}}
    nodes, _ = og.hotspot_nodes(index, {'YE': 'Yémen'}, now=NOW)
    return nodes


def _directions(nodes, assets, extra_links=()):
    wiring = getattr(og, 'oil_chokepoint_wiring', lambda n, c: ([], []))   # absent avant l'addendum 82
    o_nodes, o_links = wiring(nodes, CHOKEPOINTS)
    d_nodes, d_links = og.conflict_demand_wiring(nodes)
    graph = {'nodes': nodes + o_nodes + d_nodes, 'links': o_links + d_links + list(extra_links)}
    return od.compute_directions(graph, assets, regime=REGIME, refuge={})['assets']


def test_an_escalation_on_the_red_sea_reaches_crude_oil_through_suez():
    out = _directions(_yemen(29.37), OIL)
    for asset in ('BRENT', 'WTI'):
        intel = out[asset]['intelligence']
        assert intel['direction'] == 'up'                              # avant : aucune preuve (ignorance 1,0)
        assert intel['score'] == 0.43                                  # Suez 9 Mb/j sur Ormuz 21
        assert 'Pétrole brut' in intel['explanation'][0]['path']


def test_a_strait_story_moves_oil_at_full_weight_and_a_stable_war_not_at_all():
    hormuz = {'id': 'evt_1', 'type': 'event', 'label': "Attaques de navires dans le détroit d'Hormuz",
              'location': 'Hormuz', 'zone': 'GULF', 'value': 0.8, 'delta': 0.9, '_etype': 'conflict_escalation'}
    assert _directions([hormuz], OIL)['BRENT']['intelligence']['score'] == 0.9   # Ormuz : poids 1,0
    assert _directions(_yemen(0.4), OIL)['BRENT']['intelligence']['direction'] is None   # guerre stable


def test_unrest_by_a_strait_is_no_oil_risk():
    unrest = {'id': 'evt_eg', 'type': 'event', 'label': 'Manifestations au Caire', 'location': 'Égypte', 'zone': 'EG',
              'value': 0.7, 'delta': 0.9, '_etype': 'social_unrest'}
    assert og.oil_chokepoint_wiring([unrest], CHOKEPOINTS) == ([], [])


def test_defence_counts_a_conflict_by_its_demand_not_by_its_input_costs():
    nodes = _yemen(29.37)
    terbium = {'id': 'flux_terbium', 'label': 'TERBIUM (EU27)', 'type': 'logistics', 'value': None, 'delta': 0.0}
    # Chemin du relevé : point chaud → (corridor) → terbium → secteur défense (« feeds », -)
    links = [{'source': 'hotspot_YE', 'target': 'flux_terbium', 'weight': 1.0, 'type': 'corridor_supply'},
             {'source': 'flux_terbium', 'target': 'sector_defense', 'weight': 1.0, 'type': 'feeds'}]
    out = _directions(nodes + [terbium], {'GD': {'class': 'stock', 'sector': 'defense'}}, links)
    gd = out['GD']['intelligence']
    assert gd['direction'] == 'up'                                     # avant : aucun sens (-1,0 contre +0,5)
    assert all(c['contribution'] > 0 for c in gd['explanation'])
