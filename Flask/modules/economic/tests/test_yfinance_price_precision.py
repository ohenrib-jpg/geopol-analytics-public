"""
Précision des cours (audit du Trade-Bot du 21/10/2026) : le connecteur arrondissait tout cours à deux décimales.
Dans l'export des décisions, EUR/USD ne prend que 1,12 ou 1,13 et EUR/GBP 0,84 ou 0,85 ; une position fantôme EUR/USD
s'ouvre et se ferme à 1,12 (variation nulle), avec un stop calculé sur un cours faux de jusqu'à 0,9 %.
"""

import re
from pathlib import Path

from Flask.modules.economic.connectors import yfinance as yfc

SOURCE = Path(yfc.__file__).read_text(encoding='utf-8')


def test_currency_and_small_prices_keep_their_moves():
    assert yfc.price_round(1.12345) == 1.1235          # EUR/USD : un pip garde son sens
    assert yfc.price_round(0.845123) == 0.845123       # EUR/GBP
    assert yfc.price_round(3.2187) == 3.2187           # gaz naturel
    assert yfc.price_round(0.07123456) == 0.071235     # sous l'unité
    assert yfc.price_round(25298.614) == 25298.61      # indices et actions : deux décimales suffisent
    assert yfc.price_round(-1.23456) == -1.2346


def test_no_price_is_rounded_to_two_decimals_anymore():
    assert not re.search(r"'current_price': round\(current_price, 2\)", SOURCE)
    assert not re.search(r"round\(float\(row\['(Open|High|Low|Close)'\]\), 2\)", SOURCE)
