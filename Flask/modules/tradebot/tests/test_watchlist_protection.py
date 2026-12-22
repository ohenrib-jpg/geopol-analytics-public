"""
Protection de la watchlist Trade-Bot : un ticker 'seed' (champ source du
registre) ou classe manuellement (classification_source) n'est jamais retire
automatiquement, y compris derriere un asset_id stable (NASDAQ -> ^IXIC).
"""

import pytest

from Flask.modules.economic.services.ticker_registry import META_PREFIX
from Flask.modules.tradebot import watchlist_manager as wm


class FakeRedis:
    """Hashes du registre ; valeurs en bytes comme un client sans decode_responses."""

    def __init__(self, hashes, as_bytes=True):
        enc = (lambda v: v.encode()) if as_bytes else (lambda v: v)
        self.h = {k: {f: enc(v) for f, v in d.items()} for k, d in hashes.items()}

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def hmget(self, key, fields):
        return [self.h.get(key, {}).get(f) for f in fields]


def meta(ticker, **fields):
    return {META_PREFIX + ticker: fields}


@pytest.mark.parametrize('as_bytes', [True, False])
def test_seed_source_is_protected(as_bytes):
    rc = FakeRedis(meta('GLD', source='seed', classification_source='yfinance_auto'), as_bytes)
    assert wm._is_protected(rc, 'GLD') is True


def test_manual_classification_is_protected():
    rc = FakeRedis(meta('XOM', source='tradebot', classification_source='manual'))
    assert wm._is_protected(rc, 'XOM') is True


def test_tradebot_auto_classified_is_not_protected():
    rc = FakeRedis(meta('NVDA', source='tradebot', classification_source='yfinance_auto'))
    assert wm._is_protected(rc, 'NVDA') is False


def test_unknown_ticker_is_not_protected():
    assert wm._is_protected(FakeRedis({}), 'ZZZZ') is False


def test_asset_id_is_resolved_to_registry_ticker():
    # le scan cle l'actif 'NASDAQ', le registre connait '^IXIC'
    rc = FakeRedis(meta('^IXIC', source='seed', classification_source='heuristic'))
    assert wm._registry_tickers('NASDAQ') == ['^IXIC', 'NASDAQ']
    assert wm._is_protected(rc, 'NASDAQ') is True
    rc = FakeRedis(meta('^IXIC', source='tradebot', classification_source='heuristic'))
    assert wm._is_protected(rc, 'NASDAQ') is False
