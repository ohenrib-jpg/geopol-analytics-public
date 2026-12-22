"""
WatchlistService.to_yfinance_symbol : les indices chinois saisis au format AKShare
(sh000852, sz399006) doivent être convertis pour yFinance, sinon la ligne de la
watchlist n'a jamais de cours et le panneau « Marchés » du dashboard reste vide.
"""

import pytest

from Flask.economic.services.watchlist_service import WatchlistService


@pytest.mark.parametrize('symbol,expected', [
    ('sh000852', '000852.SS'),
    ('SH000688', '000688.SS'),
    ('sz399006', '399006.SZ'),
    ('hsi', '^HSI'),
    ('^GSPC', '^GSPC'),
    ('000001.SS', '000001.SS'),
    ('AAPL', 'AAPL'),
    ('shanghai', 'shanghai'),          # pas un code à six chiffres : inchangé
    ('sh00085', 'sh00085'),
    ('', ''),
])
def test_to_yfinance_symbol(symbol, expected):
    assert WatchlistService.to_yfinance_symbol(symbol) == expected


def test_to_yfinance_symbol_handles_none():
    assert WatchlistService.to_yfinance_symbol(None) is None
