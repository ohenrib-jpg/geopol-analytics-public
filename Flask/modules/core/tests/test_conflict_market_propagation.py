"""
Le poids conflit → marchés de la matrice de propagation, appliqué selon l'étude par canaux (addendum 111, décisions de
l'auteur du 15/11/2026, lecture « ensemble ») : seul un conflit le reçoit ; un canal non soutenu (volatilité,
hydrocarbures, valeurs refuges, actions mondiales, nœuds proches assimilés) ne reçoit plus de résonance d'un conflit ; le
dollar est inchangé (hors usage) ; un canal non mesuré garde le poids. Les tests de `conflict_market_propagation` et du
score échouent sur l'ancien code (fonction absente ; un lien marqué absent faisait encore résonner, ou plantait). Les
graphes sont des doublures : ils prouvent la logique, pas l'état du graphe du serveur.
"""

import pytest

from Flask.lib import omega_graph as og
from Flask.lib import omega_resonance_scorer as rs

PROPS = {'weight': 0.75, 'latency_h': 2, 'half_life_d': 5}
CONFLICT = {'id': 'evt_1', 'type': 'event', '_etype': 'conflict_escalation'}


@pytest.mark.parametrize('target', ['mkt_vix', 'res_vix', 'fin_fear_greed', 'mkt_brent', 'mkt_wti', 'mkt_natgas',
                                    'res_oil_brent', 'mkt_gold', 'mkt_silver', 'res_gold_price', 'mkt_sp500',
                                    'mkt_euro_stoxx'])
def test_a_conflict_no_longer_resonates_on_a_channel_the_study_does_not_support(target):
    assert og.conflict_market_propagation(CONFLICT, {'id': target}, PROPS) == (None, 'non_soutenu')


def test_the_dollar_is_out_of_use_and_an_unmeasured_channel_keeps_the_weight():
    assert og.conflict_market_propagation(CONFLICT, {'id': 'mkt_usd_index'}, PROPS) == (PROPS, 'hors_usage')
    assert og.conflict_market_propagation(CONFLICT, {'id': 'mkt_10y_yield'}, PROPS) == (PROPS, 'non_mesure')


@pytest.mark.parametrize('etype', ['election', 'social_unrest', 'sanctions_pressure', 'political_crisis',
                                   'diplomatic_crisis', 'market_shock', 'energy_crisis', None])
def test_only_a_conflict_receives_the_weight_of_a_conflict(etype):
    src = {'id': 'evt_2', 'type': 'event', '_etype': etype}
    assert og.conflict_market_propagation(src, {'id': 'mkt_10y_yield'}, PROPS) == (None, 'hors_conflit')


def _graph(conflict_pw):
    """Un conflit et une série de presse convergent sur le VIX : deux domaines, donc une résonance, si le lien du
    conflit propage."""
    nodes = [{'id': 'evt_1', 'type': 'event', 'domain': 'geopolitique', 'value': 0.8},
             {'id': 'media_1', 'type': 'media', 'domain': 'media', 'value': 0.8},
             {'id': 'mkt_vix', 'type': 'market', 'domain': 'financial', 'value': 0.5}]
    links = [{'source': 'evt_1', 'target': 'mkt_vix', 'weight': 0.9, 'type': 'causal',
              'propagation_weight': conflict_pw, 'latency_h': 0, 'half_life_d': 5},
             {'source': 'media_1', 'target': 'mkt_vix', 'weight': 0.9, 'type': 'causal'}]
    return {'nodes': nodes, 'links': links}


def test_a_link_marked_absent_makes_no_resonance(monkeypatch):
    monkeypatch.setattr(rs, '_get_node_history', lambda: {})
    supported = rs.compute_resonance_score(_graph(0.75))
    absent = rs.compute_resonance_score(_graph(None))
    assert any(c['node_id'] == 'mkt_vix' for c in supported.top_convergences)
    assert not any(c['node_id'] == 'mkt_vix' for c in absent.top_convergences)      # avant : plantait ou résonnait
