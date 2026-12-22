"""
O3 — agrégation des preuves d'OMEGA (décisions de l'auteur du 11/11/2026) : une preuve par théâtre et par sens, la plus
forte, sans plancher ; combinaison bornée en « ou bruité » ; composantes et moteur dominant publiés.

Constat : le 02/11/2026, le point chaud du Yémen et l'histoire « Guerre civile au Yémen » comptaient comme deux sources
d'un même théâtre sur les semi-conducteurs (−0,570 et −0,307) ; la force d'une appréciation était une somme sans borne.
Ces tests échouent sur l'ancien code (somme : 1,5 et 1,7 ; aucune composante publiée). Les graphes sont des doublures :
ils prouvent la logique, pas les données du serveur (commande de rejeu dans la PR).
"""

import pytest

from Flask.lib import omega_directions as od

_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}
_BRENT = {'BRENT': {'class': 'commodity', 'country_expo': ['IR', 'YE']}}


def _evt(nid, location, zone, delta, fond=False):
    node = {'id': nid, 'type': 'event', 'label': nid, 'location': location, 'value': 0.6, 'delta': delta,
            '_etype': 'conflict_escalation', 'zone': zone, 'territory_war': True}
    if fond:
        node['layer'] = 'fond'
    return node


def _brent(*nodes):
    out = od.compute_directions({'nodes': list(nodes), 'links': []}, _BRENT, regime=_REGIME, refuge={})
    return out['assets']['BRENT']['intelligence']


def test_a_hotspot_and_a_story_of_the_same_theatre_count_once():
    brent = _brent(_evt('hotspot_IR', 'Iran', 'GULF', 0.6, fond=True), _evt('evt_1', 'Iran', 'GULF', 0.9))
    assert brent['score'] == 0.9                                       # avant : 1,5 (0,6 + 0,9)
    assert [c['key'] for c in brent['components']] == ['theatre:GULF']


def test_two_theatres_combine_by_noisy_or_and_stay_bounded():
    brent = _brent(_evt('evt_1', 'Iran', 'GULF', 0.9), _evt('evt_2', 'Yémen', 'RED_SEA', 0.8))
    assert brent['score'] == pytest.approx(1 - 0.1 * 0.2)                # avant : 1,7
    assert brent['direction'] == 'up'


def test_the_direction_publishes_its_components_and_its_dominant_driver():
    brent = _brent(_evt('evt_1', 'Iran', 'GULF', 0.9), _evt('evt_2', 'Yémen', 'RED_SEA', 0.8))
    assert brent['components'] == [{'key': 'theatre:GULF', 'value': 0.9}, {'key': 'theatre:RED_SEA', 'value': 0.8}]
    assert brent['driver'] == 'theatre:GULF'


def test_opposite_evidence_nets_out_and_without_a_direction_there_is_no_driver():
    judged = od._judge([(0.9, 'a', 1), (-0.6, 'b', 1)], 1.5, ['theatre:GULF', 'source:mkt_x'])
    assert judged['score'] == pytest.approx(0.3)                         # signe du sens dominant
    assert judged['coherence'] == pytest.approx(0.2) and judged['direction'] is None
    assert judged['driver'] is None                                      # aucune direction : aucun moteur supposé


def test_the_driver_follows_the_retained_direction_not_the_largest_evidence():
    judged = od._judge([(-0.2, 'a', 1), (0.9, 'b', 1), (0.5, 'c', 1)], 1.6,
                       ['theatre:CN', 'theatre:GULF', 'theatre:RED_SEA'])
    assert judged['direction'] == 'up' and judged['driver'] == 'theatre:GULF'


def test_a_world_place_a_wide_region_or_an_unknown_place_establishes_no_theatre():
    nodes = {'g': {'type': 'event', 'location': 'Global', 'zone': 'GLOBAL'},
             'me': {'type': 'event', 'location': 'Moyen-Orient', 'zone': 'MIDDLE_EAST'},
             'eu': {'type': 'event', 'location': 'Europe', 'zone': 'EUROPE'},
             'x': {'type': 'event', 'location': 'Atlantique Nord', 'zone': None},
             'ir': {'type': 'event', 'location': 'Iran', 'zone': 'GULF'},
             'ye': {'type': 'event', 'location': 'Yémen'},                      # sans zone publiée : lue au lieu
             'mkt': {'type': 'market', 'location': 'Iran', 'zone': 'GULF'}}     # pas un événement : aucun lieu
    assert [od.theatre_of(nodes, n, {'YE': 'Yémen'}) for n in nodes] == [None, None, None, None, 'GULF', 'RED_SEA', None]


def test_evidence_without_an_established_theatre_is_never_merged():
    contributions = [(-0.5, 'Europe, grève', 1), (-0.4, 'Europe, crise énergétique', 1), (-0.7, 'Iran', 1),
                     (-0.3, 'Golfe', 1)]
    kept = od.strongest_per_key(contributions, [None, None, 'GULF', 'GULF'])
    assert kept == [0, 1, 2]                    # les deux preuves sans théâtre restent deux ; le Golfe n'en garde qu'une


def test_the_replay_reports_direction_changes_and_driver_groups():
    from Flask.lib.omega_o3_replay import compare
    before = {'assets': {'BRENT': {'direction': 'up', 'score': 1.5, 'intelligence': {'direction': 'up', 'score': 1.5}},
                         'NVDA': {'direction': 'down', 'score': -0.16,
                                  'intelligence': {'direction': 'down', 'score': -0.16}}}}
    after = {'assets': {'BRENT': {'direction': 'up', 'score': 0.9,
                                  'intelligence': {'direction': 'up', 'score': 0.9, 'driver': 'theatre:GULF'}},
                        'NVDA': {'direction': None, 'score': -0.12,
                                 'intelligence': {'direction': None, 'score': -0.12, 'driver': None}}}}
    r = compare(before, after, intelligence=True)
    assert (r['oriented_before'], r['oriented_after']) == (2, 1)
    assert dict(r['changes']) == {'down -> aucune': 1} and r['changed'][0]['asset'] == 'NVDA'
    assert r['drivers'] == [('theatre:GULF', 1)]
