"""
Une histoire de conflit ou de crise diplomatique n'atteint les marchés d'actions de son pays que s'il est en guerre
mesurée (décision de l'auteur du 12/11/2026, addendum 108).

Constat du 11/11/2026 sur le serveur : « Inculpation d'agents iraniens pour projet d'attentat » (`evt_9030`, typée
conflit, située aux États-Unis, 20 jours, poids rendu par un sursaut de presse) était le moteur dominant de 36 des 49
actifs orientés, S&P 500 et Nasdaq compris, à la force maximale. Ces tests échouent sur l'ancien code (direction « down »).
Les graphes sont des doublures : ils prouvent la logique, pas l'état du graphe du serveur (rejeu dans la PR).
"""

from Flask.lib import omega_directions as od

_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _story(nid, label, location, zone, etype='conflict_escalation', delta=0.6):
    return {'id': nid, 'type': 'event', 'label': label, 'location': location, 'value': 0.6, 'delta': delta,
            '_etype': etype, 'event_type': etype, 'zone': zone}


def _hotspot(cc, location, zone, war):
    return {'id': f'hotspot_{cc}', 'type': 'event', 'label': f'Point chaud : {location}', 'location': location,
            'value': 0.6, 'delta': 0.6, 'layer': 'fond', '_etype': 'conflict_escalation', 'zone': zone,
            'territory_war': war}


def _intel(nodes, assets):
    out = od.compute_directions({'nodes': nodes, 'links': []}, assets, regime=_REGIME, refuge={})
    return {a: v['intelligence'] for a, v in out['assets'].items()}


INDICTMENT = _story('evt_9030', "Inculpation d'agents iraniens pour projet d'attentat", 'États-Unis', 'US')
SP500 = {'SP500': {'class': 'equity_index', 'country_expo': ['US']}}


def test_a_conflict_story_in_a_country_not_at_war_no_longer_moves_its_equities():
    world = [INDICTMENT, _hotspot('UA', 'Ukraine', 'UKRAINE_WAR', True)]
    assert _intel(world, SP500)['SP500']['direction'] is None              # avant : « down »


def test_without_a_measured_intensity_war_is_not_established():
    assert _intel([INDICTMENT], SP500)['SP500']['direction'] is None        # aucun point chaud : war None


def test_a_conflict_story_in_a_country_at_war_still_moves_its_equities():
    world = [_story('evt_1', 'Frappes sur Kyiv', 'Ukraine', 'UKRAINE_WAR'), _hotspot('UA', 'Ukraine', 'UKRAINE_WAR', True)]
    assert _intel(world, {'UX': {'class': 'equity_index', 'country_expo': ['UA']}})['UX']['direction'] == 'down'


def test_a_diplomatic_crisis_follows_the_same_rule():
    crisis = _story('evt_2', 'Rappel des ambassadeurs', 'Japon', 'JP', etype='diplomatic_crisis')
    world = [crisis, _hotspot('UA', 'Ukraine', 'UKRAINE_WAR', True)]
    assert _intel(world, {'NIKKEI': {'class': 'equity_index', 'country_expo': ['JP']}})['NIKKEI']['direction'] is None


def test_political_crises_are_left_to_the_event_study():
    crisis = _story('evt_3', 'Crise gouvernementale', 'États-Unis', 'US', etype='political_crisis')
    world = [crisis, _hotspot('UA', 'Ukraine', 'UKRAINE_WAR', True)]
    assert _intel(world, SP500)['SP500']['direction'] == 'down'            # États-Unis : hors de P8 (addendum 103)
