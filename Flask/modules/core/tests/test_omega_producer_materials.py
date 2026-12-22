"""
Producteurs alternatifs : un matériau par déclaration, jamais par le seul secteur (décision de l'auteur du 02/11/2026,
option (a) ; audit, addendum 65).

Relevé du 02/11/2026 (19:01 UTC) : Air Liquide (AI.PA, AIQUF), Linde (LIN) et BATT montaient comme « Producteur
alternatif DYSPROSIUM ». Le registre classe Air Liquide et Linde dans le secteur 'rare' (libellé yFinance « Specialty
Chemicals »), et la règle de secteur donnait à toute société de ce secteur tous les matériaux du secteur. L'auteur :
Air Liquide fait des gaz rares, pas de dysprosium. De même, la règle faisait d'Exxon un producteur d'uranium et de
Deere (secteur 'agri') un producteur de cacao.

Règle : seul un fonds dont les matériaux sont déclarés (REMX, LIT, URA, BATT) est producteur alternatif, de ces
matériaux-là. Une société ne l'est plus, en attendant une table sourcée des matériaux qu'elle produit (O4).

Graphe et actifs sont des doublures : ils prouvent la logique, pas les directions réelles (contrôle sur le serveur :
la commande des directions, addendum 62).
"""

from Flask.lib import omega_directions as D


def _graph():
    nodes = [{'id': 'evt_cn', 'type': 'event', 'label': 'Restrictions à l\'exportation', 'delta': 0.9},
             {'id': 'flux_DYSPROSIUM_EU27', 'type': 'logistics', 'label': 'DYSPROSIUM (EU27)', 'delta': 0.9},
             {'id': 'flux_LITHIUM_EU27', 'type': 'logistics', 'label': 'LITHIUM (EU27)', 'delta': 0.9},
             {'id': 'flux_OIL_EU27', 'type': 'logistics', 'label': 'OIL (EU27)', 'delta': 0.9}]
    links = [{'source': 'evt_cn', 'target': 'flux_DYSPROSIUM_EU27', 'type': 'event_logistics', 'weight': 0.8},
             {'source': 'evt_cn', 'target': 'flux_LITHIUM_EU27', 'type': 'event_logistics', 'weight': 0.8},
             {'source': 'evt_cn', 'target': 'flux_OIL_EU27', 'type': 'event_logistics', 'weight': 0.8}]
    return {'nodes': nodes, 'links': links}


ASSETS = {'AI.PA': {'class': 'strategic_stock', 'sector': 'rare', 'tickers': ['AI.PA']},
          'LIN': {'class': 'stock', 'sector': 'rare', 'tickers': ['LIN']},
          'XOM': {'class': 'strategic_stock', 'sector': 'energy', 'tickers': ['XOM']},
          'BATT': {'class': 'etf_strategic', 'sector': 'rare', 'tickers': ['BATT']},
          'REMX': {'class': 'etf_strategic', 'sector': 'rare', 'tickers': ['REMX']}}


def _paths(out, asset):
    return [e['path'] for e in out[asset]['intelligence']['explanation']]


def test_a_company_is_not_an_alternative_producer_by_its_sector_alone():
    out = D.compute_directions(_graph(), ASSETS)['assets']
    for asset in ('AI.PA', 'LIN', 'XOM'):
        assert not any('Producteur alternatif' in p for p in _paths(out, asset)), asset   # avant : DYSPROSIUM, OIL


def test_a_fund_is_an_alternative_producer_of_its_declared_materials_only():
    out = D.compute_directions(_graph(), ASSETS)['assets']
    batt = _paths(out, 'BATT')
    assert any('Producteur alternatif LITHIUM' in p for p in batt)
    assert not any('DYSPROSIUM' in p for p in batt)                                     # avant : DYSPROSIUM
    # REMX : panier de ses positions réelles (décision de l'auteur du 07/11/2026, addendum 95, test_fund_holdings.py) ;
    # sans ses positions, aucun matériau (avant : ceux du secteur « rare », à poids égal)
    assert not any('producteur' in p.lower() for p in _paths(out, 'REMX'))
