"""
Fonds de matériaux lus par leurs positions réelles (décision de l'auteur du 07/11/2026, addendum 95). Avant, REMX
recevait tous les matériaux du secteur « rare » à poids égal : néodyme, dysprosium, gallium, germanium, lithium,
terbium ; le lithium (environ 40 % du fonds) pesait comme le gallium (presque absent), le tungstène (environ 13 %)
n'était pas lu.

Le fichier de positions est le vrai fichier de VanEck du 05/11/2026 (fixtures/) ; le graphe d'OMEGA est une doublure :
il prouve la logique, pas les directions réelles (contrôle sur le serveur : redis-cli --raw GET funds:holdings:REMX).
"""

from pathlib import Path

import pytest

from Flask.lib import fund_holdings as F
from Flask.lib import omega_directions as D

if not (Path(__file__).parent / 'fixtures' / 'vaneck_remx_holdings_2026-11-05.xlsx').exists():
    pytest.skip("fichier d'émetteur (VanEck) non redistribuable, absent du dépôt public", allow_module_level=True)

FILE = (Path(__file__).parent / 'fixtures' / 'vaneck_remx_holdings_2026-11-05.xlsx').read_bytes()


def test_the_issuer_file_is_read_as_published():
    out = F.parse_vaneck(FILE)
    assert out['as_of'] == '2026-11-05' and len(out['holdings']) == 32
    assert out['holdings'][0] == {'ticker': 'ALB', 'name': 'Albemarle Corp', 'figi': 'BBG000BJ26K7', 'weight': 9.3}
    assert out['cash_and_other'] == pytest.approx(0.31)


def test_bloomberg_tickers_become_yfinance_tickers_or_stay_absent():
    assert F.yf_ticker('LYC AU') == 'LYC.AX' and F.yf_ticker('600111 C1') == '600111.SS'
    assert F.yf_ticker('603663 C1') == '603663.SS' and F.yf_ticker('1772 HK') == '1772.HK'
    assert F.yf_ticker('ERA FP') == 'ERA.PA' and F.yf_ticker('MP') == 'MP'
    assert F.yf_ticker('XYZ ZZ') is None                                     # place inconnue : jamais devinée


def test_the_basket_covers_what_the_actors_table_knows_and_says_the_rest():
    bk = F.basket(F.parse_vaneck(FILE))
    # 63,1 % avant la liste de l'auteur (addendum 96) : ses onze sociétés portent la couverture à 85,5 %
    assert bk['coverage'] == pytest.approx(0.8554, abs=0.0001)
    lithium = sum(w for m, role, _c, w in bk['positions'] if m == 'LITHIUM' and role in D._PRODUCER_ROLES)
    gallium = sum(w for m, _r, _c, w in bk['positions'] if m == 'GALLIUM')
    assert lithium == pytest.approx(0.3756) and gallium == pytest.approx(0.0761)    # China Northern seul
    assert {u['name'] for u in bk['uncovered']} >= {'Jinduicheng Molybdenum Co Ltd', 'Hubei Zhenhua Chemical Co Ltd'}
    assert F.basket(None) is None and F.basket({'holdings': []}) is None


def test_a_developer_without_production_stays_uncovered():
    # Thacker Pass, Arkansas, Lionheart, Manono : aucune production publiée au 07/11/2026
    names = {u['name'] for u in F.basket(F.parse_vaneck(FILE))['uncovered']}
    assert names >= {'Lithium Americas Corp', 'Standard Lithium Ltd', 'Vulcan Energy Resources Ltd', 'Avz Minerals Ltd'}


def test_a_company_with_two_mines_splits_its_weight_by_their_production():
    tungsten = {c: w for m, _r, c, w in F.basket(F.parse_vaneck(FILE))['positions'] if m == 'TUNGSTEN'}
    # EQ Resources, 2,51 % du fonds : Barruecopardo 34 088 mtu, Mt Carbine 17 145 mtu (trimestre clos le 30/09/2026)
    assert tungsten['ES'] == pytest.approx(0.0251 * 34088 / 51233)
    assert tungsten['AU'] == pytest.approx(0.0251 * 17145 / 51233)


def test_two_entries_of_one_company_for_one_material_are_never_counted_twice(monkeypatch):
    from Flask.fluxStrategiques.materials import actors_criticality as AC
    table = {'TUNGSTEN': [{'name': 'EQR', 'country': 'AU', 'role': 'producer', 'ticker_yf': 'EQR.AX'},
                          {'name': 'EQR', 'country': 'ES', 'role': 'producer', 'ticker_yf': 'EQR.AX'}],
             'LITHIUM': [{'name': 'X', 'country': 'AU', 'role': 'producer', 'ticker_yf': 'LTR.AX',
                          'sites': [{'country': 'AU', 'output': 10}, {'country': 'CA', 'output': None}]}]}
    monkeypatch.setattr(AC, 'ACTORS_CRITICALITY', table)
    bk = F.basket({'holdings': [{'ticker': 'EQR AU', 'name': 'EQR', 'weight': 2.51},
                                {'ticker': 'LTR AU', 'name': 'Liontown', 'weight': 2.85}]})
    assert bk['positions'] == [] and bk['coverage'] == 0                   # avant : 5,02 % de tungstène pour 2,51 %
    assert bk['ambiguous'] == [{'ticker': 'EQR.AX', 'material': 'TUNGSTEN'},
                               {'ticker': 'LTR.AX', 'material': 'LITHIUM'}]  # une production manque : pas de partage


def _graph():
    nodes = [{'id': 'evt_cn', 'type': 'event', 'label': 'Contrôles chinois à l\'exportation', 'delta': 0.9},
             {'id': 'producer_CN', 'type': 'country', 'label': 'Chine', 'delta': 0.9},
             {'id': 'flux_LITHIUM_EU27', 'type': 'logistics', 'label': 'LITHIUM (EU27)', 'delta': 0.9},
             {'id': 'flux_GALLIUM_EU27', 'type': 'logistics', 'label': 'GALLIUM (EU27)', 'delta': 0.9}]
    links = [{'source': 'evt_cn', 'target': 'flux_LITHIUM_EU27', 'type': 'event_logistics', 'weight': 0.8},
             {'source': 'evt_cn', 'target': 'producer_CN', 'type': 'event_country', 'weight': 0.8},
             {'source': 'producer_CN', 'target': 'flux_GALLIUM_EU27', 'type': 'supply', 'weight': 0.8}]
    return {'nodes': nodes, 'links': links}


REMX = {'REMX': {'class': 'etf_strategic', 'sector': 'rare', 'tickers': ['REMX']}}


def _explanation(holdings):
    out = D.compute_directions(_graph(), REMX, holdings=holdings)['assets']['REMX']
    return [e['path'] for e in out['intelligence']['explanation']]


def test_the_fund_reads_each_material_at_the_weight_of_its_holdings():
    paths = _explanation({'REMX': F.parse_vaneck(FILE)})
    lithium = [p for p in paths if 'producteurs LITHIUM' in p]
    assert lithium and '38% du fonds' in lithium[0]       # Albemarle, SQM, Pilbara, Ganfeng et la liste de l'auteur
    # Le gallium passe par la Chine : son seul producteur du fonds (China Northern) est dans le pays frappé
    assert not any('GALLIUM' in p for p in paths)


def test_without_its_holdings_the_fund_reads_no_material():
    # Avant : les matériaux du secteur « rare » à poids égal, dont le gallium
    assert not any('producteur' in p.lower() for p in _explanation(None))
