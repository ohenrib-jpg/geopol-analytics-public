"""
Livre « secteurs » (protocole `protocols/sector_rotation_omega.md`, fixé le 02/12/2026, couverture par ACWI).

Module nouveau : ces tests prouvent la logique sur des doublures dont le résultat se calcule à la main (paniers, notes
de secteur, mises couvertes par le marché mondial, rotation, déclencheur, absence d'effet de levier). Ils ne disent rien
de la valeur des appréciations d'OMEGA, que seule la validation prospective (26 semaines) jugera.
"""

import pytest

from Flask.modules.tradebot import sector_book as SB

UP = lambda s: ['up', s, 1.0, 'fast', 'pays']         # noqa: E731
DOWN = lambda s: ['down', s, 1.0, 'fast', 'pays']     # noqa: E731
FLAT = [None, 0.0, None, None, None]                  # regardé, sans sens net


def _stock(sector, cls='stock'):
    return {'class': cls, 'sector': sector, 'layer': 'medium'}


def test_baskets_keep_three_settled_equities_or_more():
    tracked = {
        'LMT': _stock('defense'), 'NOC': _stock('defense'), 'RTX': _stock('defense'),
        'ITA': _stock('defense', 'etf_sector'),
        'NVDA': _stock('semi'), 'AMD': _stock('semi'),                         # deux valeurs : pas de panier
        'XOM': _stock('energy'), 'CVX': _stock('energy'), 'BP': _stock('energy'),
        'BRENT': _stock('energy', 'commodity_future'),                          # matière première : hors panier
        '^VIX': _stock('other', 'equity_index'), '^TNX': _stock('defense', 'equity_index'),   # indices
        'X1': _stock('other'), 'X2': _stock('other'), 'X3': _stock('other'),    # secteur non établi (règle 8)
        'ACWI': _stock('finance', 'etf_sector'),                                # la couverture n'est pas une valeur
    }
    assert SB.members(tracked) == {'defense': ['ITA', 'LMT', 'NOC', 'RTX'], 'energy': ['BP', 'CVX', 'XOM']}
    # Une valeur sans cours sort du panier ; l'énergie tombe à deux valeurs
    assert SB.members(tracked, has_prices=lambda a: a != 'BP') == {'defense': ['ITA', 'LMT', 'NOC', 'RTX']}


def test_the_note_of_a_sector_is_the_mean_of_its_noted_equities():
    groups = {'defense': ['LMT', 'NOC', 'RTX', 'GD'], 'semi': ['AMAT', 'ASML', 'INTC']}
    entries = {'LMT': UP(0.6), 'NOC': UP(0.2), 'RTX': FLAT}               # GD hors du graphe : absent de la moyenne
    notes = SB.sector_notes(entries, groups)
    assert notes['defense'] == pytest.approx((0.6 + 0.2 + 0.0) / 3)
    assert notes['semi'] is None                                          # aucune valeur notée : secteur absent


def test_a_rotation_stakes_each_sector_on_its_note_and_hedges_the_net_with_the_world_market():
    # Exemple du protocole : défense +0,4, semi-conducteurs −0,6, énergie −0,2, secteurs à 0 ; exposition brute 1,6
    notes = {'defense': 0.4, 'semi': -0.6, 'energy': -0.2, 'health': 0.0, 'finance': 0.0, 'rare': None}
    w = SB.weights(SB.rotation(notes))
    assert w == pytest.approx({'defense': 0.25, 'semi': -0.375, 'energy': -0.125, 'ACWI': 0.25})
    assert 'health' not in w and 'finance' not in w           # aucun pari sur un secteur où OMEGA ne voit rien
    assert sum(w.values()) == pytest.approx(0.0) and SB.gross(SB.rotation(notes)) == pytest.approx(1.0)


def test_no_position_when_omega_sees_nothing_and_a_world_hedge_when_it_sees_all_sectors_alike():
    assert SB.weights(SB.rotation({'defense': 0.0, 'semi': 0.0, 'rare': None})) == {}
    # Trois secteurs également menacés : vendus contre le monde (l'ancienne couverture par nos secteurs ne faisait rien)
    w = SB.weights(SB.rotation({'a': -0.3, 'b': -0.3, 'c': -0.3}))
    assert w == pytest.approx({'a': -0.3 / 1.8, 'b': -0.3 / 1.8, 'c': -0.3 / 1.8, 'ACWI': 0.5})


def test_the_trigger_needs_a_frank_move_of_a_quarter():
    state = SB.rotation({'defense': 0.4, 'semi': -0.6, 'finance': 0.3})
    notes = {'defense': 0.4, 'semi': -0.3, 'energy': 0.1}                 # finance a quitté le registre
    assert SB.triggered(state, notes) == ['finance', 'semi']               # énergie : 0,1 < 0,25
    assert SB.triggered(SB.rotation({'x': 0.05}), {'x': -0.05}) == []      # petit passage de signe : rien


def test_a_trigger_rebalances_only_its_sector_and_the_hedge_at_the_last_scale():
    state = SB.rotation({'defense': 0.4, 'semi': -0.6, 'energy': -0.2})   # échelle 1 / 1,6
    new, hits, full = SB.apply_triggers(state, {'defense': 0.4, 'semi': -0.3, 'energy': -0.2})
    assert hits == ['semi'] and not full
    assert SB.weights(new) == pytest.approx({'defense': 0.25, 'semi': -0.1875, 'energy': -0.125, 'ACWI': 0.0625})


def test_a_trigger_never_creates_leverage():
    # Échelle fixée sur une note faible (exposition brute 0,1 : échelle 10) ; la note des semi-conducteurs bondit à
    # −0,6.
    # À l'échelle ancienne, l'exposition brute vaudrait 12 fois le capital : rotation complète à la place
    state = SB.rotation({'defense': 0.05, 'semi': 0.0})
    assert state['scale'] == pytest.approx(10.0)
    new, hits, full = SB.apply_triggers(state, {'defense': 0.05, 'semi': -0.6})
    assert hits == ['semi'] and full
    assert SB.weights(new) == pytest.approx({'defense': 0.05 / 1.2, 'semi': -0.6 / 1.2, 'ACWI': 0.55 / 1.2})
    assert SB.gross(new) == pytest.approx(1.0)


def test_a_sudden_move_after_a_silent_rotation_opens_a_full_rotation():
    state = SB.rotation({'defense': 0.0, 'semi': 0.0})                    # rotation sans position : échelle 0
    out = SB.step(state, {'defense': 0.5, 'semi': 0.0}, sessions_since_rotation=2)
    assert out['kind'] == 'rotation' and out['sectors'] == ['defense']
    assert SB.weights(out['state']) == pytest.approx({'defense': 0.5, 'ACWI': -0.5})


def test_the_weekly_rotation_and_the_quiet_days():
    state = SB.rotation({'defense': 0.4, 'semi': -0.6})
    assert SB.step(None, {'defense': 0.1}, None)['kind'] == 'rotation'
    assert SB.step(state, {'defense': 0.1, 'semi': -0.6}, 5)['kind'] == 'rotation'
    quiet = SB.step(state, {'defense': 0.3, 'semi': -0.6}, 4)
    assert quiet['kind'] is None and quiet['state'] == state


def test_sector_weights_are_split_equally_among_available_equities():
    groups = {'defense': ['ITA', 'LMT', 'NOC', 'RTX'], 'semi': ['AMAT', 'ASML', 'INTC']}
    w = SB.asset_weights({'defense': 0.25, 'semi': -0.375, 'ACWI': 0.125}, groups, available=lambda a: a != 'NOC')
    assert w == pytest.approx({'ITA': 0.25 / 3, 'LMT': 0.25 / 3, 'RTX': 0.25 / 3,
                               'AMAT': -0.125, 'ASML': -0.125, 'INTC': -0.125, 'ACWI': 0.125})
    # Un secteur sans valeur disponible ne se négocie pas ; son poids n'est reporté sur aucun autre
    assert SB.asset_weights({'semi': -0.5, 'ACWI': 0.5}, groups, available=lambda a: False) == {'ACWI': 0.5}


def test_a_basket_is_split_by_inverse_volatility_and_falls_back_to_equal_parts_without_a_measure():
    # Correction de S1 du 03/12/2026 : une valeur deux fois plus volatile pèse deux fois moins (σ 0,01 / 0,02 / 0,04 :
    # parts 4/7, 2/7, 1/7). Si une seule valeur n'a pas de volatilité mesurée, tout le panier revient au poids égal.
    groups = {'agri': ['A', 'B', 'C'], 'semi': ['S1', 'S2', 'S3']}
    sigma = {'A': 0.01, 'B': 0.02, 'C': 0.04, 'S1': 0.02, 'S2': None, 'S3': 0.02}
    w = SB.asset_weights({'agri': 0.7, 'semi': -0.3, 'ACWI': -0.4}, groups, volatility=sigma.get)
    assert w == pytest.approx({'A': 0.4, 'B': 0.2, 'C': 0.1, 'S1': -0.1, 'S2': -0.1, 'S3': -0.1, 'ACWI': -0.4})
    assert SB.basket_rules({'agri': 0.7, 'semi': -0.3, 'ACWI': -0.4}, groups, volatility=sigma.get) == \
        {'agri': 'inverse_volatility', 'semi': 'equal'}
