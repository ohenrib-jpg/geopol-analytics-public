"""
Indices d'actions lus par les positions de l'ETF qui les réplique (voie 2, décision de l'auteur du 08/11/2026, addendum
97). Avant : un indice n'avait ni secteur ni matériau (addendum 83, décision 3 : tant que ses pondérations ne sont pas
sourcées).

Les fichiers sont les vrais fichiers d'iShares (IVV, ISF, EXS1, 3115) et de SPDR (DIA) du 05/11/2026 (fixtures/) ; le
graphe d'OMEGA et la table de correspondance réduite sont des doublures : elles prouvent la logique, pas les directions
réelles (contrôle sur le serveur : redis-cli --raw GET funds:holdings:SP500 ; champ sector_ignorance des directions).
"""

from pathlib import Path

import pytest

from Flask.fluxStrategiques.materials import chain_sectors_gics as G
from Flask.fluxStrategiques.materials.dependency_chains import DEPENDENCY_CHAINS
from Flask.lib import fund_holdings as F
from Flask.lib import omega_directions as D

FX = Path(__file__).parent / 'fixtures'


def _read(name, parser=F.parse_ishares):
    return parser((FX / name).read_bytes())
# Dépôt public : les fichiers d'émetteurs ne sont pas redistribuables et ne sont pas fournis (voir NOTICE.md)
import pytest as _pytest
if not (__import__('pathlib').Path(__file__).parent / 'fixtures' / 'ishares_ivv_holdings_2026-11-05.csv').exists():
    _pytest.skip("fichiers d'émetteurs (iShares, SPDR) non redistribuables, absents du dépôt public", allow_module_level=True)



IVV = _read('ishares_ivv_holdings_2026-11-05.csv')
ISF = _read('ishares_isf_holdings_2026-11-05.csv')
EXS1 = _read('ishares_exs1_holdings_2026-11-05.csv')
HK = _read('ishares_3115_holdings_2026-11-05.csv')


def _holding(payload, ticker):
    return next(h for h in payload['holdings'] if h['ticker'] == ticker)


def test_the_issuer_files_are_read_as_published():
    assert IVV['as_of'] == ISF['as_of'] == EXS1['as_of'] == HK['as_of'] == '2026-11-05'
    assert [len(p['holdings']) for p in (IVV, ISF, EXS1, HK)] == [503, 96, 40, 95]
    assert _holding(IVV, 'AAPL') == {'ticker': 'AAPL', 'yf': 'AAPL', 'name': 'APPLE',
                                     'sector': 'Information Technology', 'weight': 7.92}
    assert _holding(EXS1, 'SAP')['sector'] == 'Information Technology' and _holding(EXS1, 'SAP')['weight'] == 12.01
    assert _holding(EXS1, 'AIR')['yf'] == 'AIR.PA'                   # Airbus, place de Berlin dans le fichier du DAX
    assert _holding(ISF, 'RR.')['yf'] == 'RR.L' and _holding(HK, '9988')['yf'] == '9988.HK'
    assert not any(h['ticker'] == 'SKYD WS' for h in IVV['holdings'])  # un bon de souscription n'est pas une action


def test_the_spdr_files_take_their_sectors_from_the_dated_gics_reference_or_have_none():
    # iShares répond HTTP 403 au serveur (08/11/2026, 02:02) : le S&P 500 et le Dow viennent de SPDR, sans secteur
    ref = F.gics_reference()
    assert ref['as_of'] == '2026-11-05' and len(ref['sectors']) == 503
    for name, n in (('spdr_spy_holdings_2026-11-05.xlsx', 503), ('spdr_dia_holdings_2026-11-05.xlsx', 30)):
        spdr = _read(name, F.parse_spdr)
        assert spdr['as_of'] == '2026-11-05' and len(spdr['holdings']) == n
        assert all(h['sector'] is None for h in spdr['holdings'])         # le fichier de SPDR n'a pas de secteur
        F.fill_sectors(spdr, ref)
        assert all(h['sector'] for h in spdr['holdings']) and spdr['sectors_as_of'] == '2026-11-05'
    bare = F.fill_sectors(_read('spdr_dia_holdings_2026-11-05.xlsx', F.parse_spdr), None)
    assert all(h['sector'] is None for h in bare['holdings'])          # sans référence : rien n'est deviné
    unknown = F.fill_sectors({'holdings': [{'yf': 'NEWCO', 'sector': None}]}, ref)
    assert unknown['holdings'][0]['sector'] is None                    # entrée dans l'indice après la référence


def test_the_committed_gics_reference_is_the_one_the_ishares_file_gives():
    built = F.build_gics_reference((FX / 'ishares_ivv_holdings_2026-11-05.csv').read_bytes())
    assert built['sectors'] == F.gics_reference()['sectors'] and built['as_of'] == F.gics_reference()['as_of']


def test_spy_with_the_reference_reads_the_sp500_as_ivv_does():
    spy = F.fill_sectors(_read('spdr_spy_holdings_2026-11-05.xlsx', F.parse_spdr), F.gics_reference())
    assert F.basket(spy)['coverage'] == pytest.approx(F.basket(IVV)['coverage'], abs=0.002)


def test_solar_cells_follow_the_label_of_their_makers():
    # First Solar est classée « Information Technology » par le fichier d'IVV : relier l'énergie solaire au secteur
    # GICS « Energy » ferait peser l'indium ou le tellure sur Exxon et Chevron
    assert _holding(IVV, 'FSLR')['sector'] == 'Information Technology'
    assert 'Energy' not in G.CHAIN_SECTOR_GICS['Energie solaire'] and G.IT in G.CHAIN_SECTOR_GICS['Energie solaire']
    assert set(G.CHAIN_SECTOR_GICS['Nucleaire']) == {G.ENE, G.UTI}


def test_every_chain_sector_is_mapped_or_left_absent_on_purpose():
    used = {s for v in DEPENDENCY_CHAINS.values() for ch in v['chains'] for s in ch.get('sectors') or []}
    absent = {'Finance', 'Peche', 'Photographie', 'Stades', 'Stockage'}
    assert used - set(G.CHAIN_SECTOR_GICS) == absent
    assert set(G.CHAIN_SECTOR_GICS) <= used                            # aucune entrée pour un secteur inconnu


def test_the_sector_width_is_an_upper_bound_never_a_sign():
    bk = F.basket(ISF)
    banks = sum(h['weight'] for h in ISF['holdings'] if h['sector'] in ('Financials', 'Real Estate')) / 100
    # Aucune chaîne ne relie un matériau aux banques ni à l'immobilier : leur poids n'entre dans aucune largeur
    assert max(bk['sector_width'].values()) <= 1 - banks
    # Une société de la table des acteurs a un sens pour son matériau : elle sort de la largeur de ce matériau
    glencore = _holding(ISF, 'GLEN')['weight'] / 100
    materials = sum(h['weight'] for h in ISF['holdings'] if h['sector'] == 'Materials') / 100
    assert ('COBALT', 'producer') in {(m, r) for m, r, _c, _w in bk['positions']}
    assert bk['sector_width']['COBALT'] == pytest.approx(
        sum(h['weight'] for h in ISF['holdings'] if h['sector'] in G.material_gics('COBALT')) / 100 - glencore)
    assert materials > glencore
    assert F.basket(F.parse_vaneck((FX / 'vaneck_remx_holdings_2026-11-05.xlsx').read_bytes()))['sector_width'] == {}


def _graph():
    nodes = [{'id': 'evt_cn', 'type': 'event', 'label': 'Contrôles chinois à l\'exportation', 'delta': 0.9},
             {'id': 'flux_LITHIUM_EU27', 'type': 'logistics', 'label': 'LITHIUM (EU27)', 'delta': 0.9}]
    links = [{'source': 'evt_cn', 'target': 'flux_LITHIUM_EU27', 'type': 'event_logistics', 'weight': 0.8}]
    return {'nodes': nodes, 'links': links}


SP500 = {'SP500': {'class': 'equity_index', 'tickers': ['^GSPC']}}


def _sp500(holdings):
    return D.compute_directions(_graph(), SP500, holdings=holdings)['assets']['SP500']


def test_an_index_reads_its_companies_with_a_sign_and_its_sectors_as_ignorance():
    out = _sp500({'SP500': IVV})
    paths = [e['path'] for e in out['intelligence']['explanation']]
    # Tesla : utilisateur final du lithium dans la table des acteurs ; son poids dans l'indice porte le sens
    tesla = _holding(IVV, 'TSLA')['weight'] / 100
    assert any(p.startswith(f"Indice, coût LITHIUM ({tesla:.0%} de l'indice)") for p in paths)
    assert out['sector_ignorance']['LITHIUM'] == F.basket(IVV)['sector_width']['LITHIUM'] > tesla
    # La largeur entre dans l'exposition sans sens : l'ignorance domine, le sens reste celui des seules sociétés
    assert out['ignorance'] > 0.9 and out['score'] < 0


def test_without_its_holdings_an_index_reads_no_material():
    # Avant la voie 2, et toujours sans fichier du jour : ni sens ni largeur (addendum 83)
    out = _sp500(None)
    assert out['exposure'] == 0 and 'sector_ignorance' not in out
