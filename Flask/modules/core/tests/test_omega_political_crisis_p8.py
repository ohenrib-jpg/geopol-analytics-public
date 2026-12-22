"""
Crise politique sur les actions de son pays : la règle P8 de l'étude multi-blocs (addendum 103), appliquée par décision
de l'auteur du 14/11/2026. Là où l'étude ne soutient pas la baisse (CN, DE, FR, GB, HK, JP, KR, TW), la preuve d'une
crise politique devient de l'ignorance (exposition sans sens) ; elle garde son sens en Turquie, en Inde, au Kazakhstan et
dans les pays hors de l'étude (États-Unis compris). Les tests de la France et du Japon échouent sur l'ancien code
(direction « down »). Les graphes sont des doublures : ils prouvent la logique, pas l'état du graphe du serveur.
"""

import pytest

from Flask.lib import omega_directions as od

_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _crisis(nid, location, zone):
    return {'id': nid, 'type': 'event', 'label': f'Crise gouvernementale ({location})', 'location': location,
            'value': 0.6, 'delta': 0.6, '_etype': 'political_crisis', 'event_type': 'political_crisis', 'zone': zone}


def _directions(nodes, assets):
    out = od.compute_directions({'nodes': nodes, 'links': []}, assets, regime=_REGIME, refuge={})
    return out['assets']


@pytest.mark.parametrize('location,cc', [('France', 'FR'), ('Japon', 'JP'), ('Allemagne', 'DE'), ('Taïwan', 'TW')])
def test_a_political_crisis_where_the_study_does_not_support_a_fall_is_ignorance(location, cc):
    out = _directions([_crisis('evt_1', location, cc)], {'IDX': {'class': 'equity_index', 'country_expo': [cc]}})['IDX']
    for side in (out['intelligence'], out):                                 # direction intelligence, puis complète
        assert side['direction'] is None                                    # avant : « down »
        assert side['ignorance'] == 1.0 and side['exposure'] > 0            # la preuve reste, comme incertitude


@pytest.mark.parametrize('location,cc', [('Turquie', 'TR'), ('Inde', 'IN'), ('Kazakhstan', 'KZ'), ('États-Unis', 'US')])
def test_a_political_crisis_keeps_its_sense_where_the_study_supports_it_or_did_not_measure(location, cc):
    out = _directions([_crisis('evt_1', location, cc)], {'IDX': {'class': 'equity_index', 'country_expo': [cc]}})['IDX']
    assert out['intelligence']['direction'] == 'down'


def test_the_decision_list_is_the_one_of_the_study():
    assert od.POLITICAL_CRISIS_IGNORANCE == {'CN', 'DE', 'FR', 'GB', 'HK', 'JP', 'KR', 'TW'}
