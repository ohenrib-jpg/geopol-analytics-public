"""
Hang Seng lu en observation (décision de l'auteur du 08/11/2026, addendum 101) : la fiche mensuelle de Hang Seng
Indexes donne les 50 premières valeurs, leur poids et leur secteur HSICS (fin de mois) ; le reste de l'indice (environ
10 %) n'y figure pas. Publiée (couverture, largeur, écart d'une fiche à la suivante), hors des directions d'OMEGA, tant
que l'écart n'a pas été mesuré. Avant : fichier d'iShares 3115, refusé au serveur (HTTP 403).

Vraie fiche du 30/09/2026 (fixtures/) ; contrôle sur le serveur : redis-cli --raw GET funds:holdings:HSI.
"""

from pathlib import Path

import pytest

from Flask.fluxStrategiques.materials import chain_sectors_gics as G
from Flask.lib import fund_holdings as F

if not (Path(__file__).parent / 'fixtures' / 'hsi_factsheet_2026-09-30.pdf').exists():
    pytest.skip("fiche de Hang Seng Indexes non redistribuable, absente du dépôt public", allow_module_level=True)

FICHE = F.parse_hsi_factsheet((Path(__file__).parent / 'fixtures' / 'hsi_factsheet_2026-09-30.pdf').read_bytes())


def _h(code):
    return next(h for h in FICHE['holdings'] if h['ticker'] == code)


def test_the_monthly_factsheet_is_read_as_published():
    assert FICHE['as_of'] == '2026-09-30' and len(FICHE['holdings']) == 50
    assert _h('0005') == {'ticker': '0005', 'yf': '0005.HK', 'isin': 'GB0005405286', 'name': 'HSBC HOLDINGS',
                          'sector_provider': 'Financials', 'sector': 'Financials', 'weight': 8.11}
    assert FICHE['unlisted_weight'] == pytest.approx(10.02)          # 45 valeurs hors de la fiche : jamais réparties


def test_the_provider_label_is_kept_and_conglomerates_have_no_sector():
    assert _h('0700')['sector'] == G.IT                               # Tencent : « Information Technology » (HSICS)
    assert _h('0941')['sector'] == G.COM and _h('2269')['sector'] == G.HC
    assert _h('0016')['sector'] == 'Real Estate'                      # SHK Properties
    assert _h('0001')['sector'] is None and _h('0267')['sector'] is None   # CK Hutchison, CITIC


def test_byd_carries_its_weight_and_the_rest_only_a_width():
    bk = F.basket(FICHE)
    assert bk['positions'] == [('LITHIUM', 'end_user', 'CN', pytest.approx(0.0169))]
    blank = sum(h['weight'] for h in FICHE['holdings'] if h['sector'] in (None, 'Financials', 'Real Estate')) / 100
    assert max(bk['sector_width'].values()) <= 0.9 - blank + 1e-9     # banques, foncières, conglomérats : jamais


def test_the_drift_between_two_factsheets_is_measured():
    before = {'as_of': '2026-08-31', 'holdings': [{'ticker': 'A', 'weight': 8.0}, {'ticker': 'B', 'weight': 2.0}]}
    after = {'as_of': '2026-09-30', 'holdings': [{'ticker': 'A', 'weight': 7.0}, {'ticker': 'C', 'weight': 3.0}]}
    assert F.turnover(before, after) == pytest.approx((1.0 + 2.0 + 3.0) / 2)
    assert F.turnover(None, after) is None and F.turnover(after, after) is None   # même fiche : rien à mesurer


def test_the_hang_seng_stays_out_of_the_directions():
    assert F.FUNDS['HSI']['observation'] and 'HSI' not in F.DIRECTION_FUNDS
    assert {'REMX', 'SP500', 'DOW'} <= set(F.DIRECTION_FUNDS)
