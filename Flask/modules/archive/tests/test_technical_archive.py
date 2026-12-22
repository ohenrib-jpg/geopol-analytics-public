"""
Analyse technique calculée sur l'archive des prix (constat et décision de l'auteur du 31/10/2026) : aucun des 107 actifs du
Trade-Bot n'avait d'analyse technique. Le registre cherchait GOLD au lieu de GC=F, la tâche ne couvrait que 35 symboles
fixes, la clé expirait la nuit, et une tendance non mesurée valait « latérale ».

L'archive et le registre sont des doublures : ils prouvent la logique, pas les analyses réelles. Contrôle sur le serveur :
    .venv/bin/python -c "from dotenv import load_dotenv; load_dotenv(); from Flask.utils.redis_cache import redis_get; \
t = redis_get('ta:summary'); print(t['count'], len(t['missing']), t['capped'])"
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.archive import technical as T
from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.economic.technical_analysis import TechnicalAnalyzer
from Flask.modules.tradebot import config as C
from Flask.modules.tradebot import engine_v2

NOW = datetime(2026, 10, 31, 2, 0, tzinfo=timezone.utc)
TRACKED = {'GOLD': {'label': 'Or', 'tickers': ['GC=F']},
           'SHANGHAI': {'label': 'Shanghai', 'tickers': ['sh000001']},
           'GOOGL': {'label': 'Alphabet', 'tickers': ['GOOGL']}}


def test_each_asset_finds_its_analysis_under_its_declared_ticker(monkeypatch):
    monkeypatch.setattr(C, 'get_tracked_assets', lambda: dict(TRACKED))
    assert C.get_ta_summary_symbols() == {'GOLD': 'GC=F', 'SHANGHAI': '000001.SS', 'GOOGL': 'GOOGL'}   # avant : GOLD


def _store(symbol, closes, partial_last=False, start=NOW - timedelta(days=200)):
    store = MemoryArchiveStore()
    rows = []
    for i, c in enumerate(closes):
        value = {'open': c, 'high': c * 1.01, 'low': c * 0.99, 'close': c, 'volume': 1000.0}
        if partial_last and i == len(closes) - 1:
            value['partial'] = True
        rows.append(Row(T.SOURCE, symbol, start + timedelta(days=i), 'day', value))
    store.upsert_many(rows)
    return store


def test_the_universe_is_the_registry_then_the_historical_base_without_duplicates():
    symbols = T.universe(TRACKED, [('GC=F', 'Gold'), ('^GSPC', 'S&P 500'), ('sh000001', 'Shanghai Composite')])
    assert symbols == [('GC=F', 'Or'), ('000001.SS', 'Shanghai'), ('GOOGL', 'Alphabet'), ('^GSPC', 'S&P 500')]


def test_the_summary_reads_closed_sessions_and_says_why_an_asset_has_none():
    closes = [100 + (i % 7) for i in range(40)]
    store = _store('GOOGL', closes, partial_last=True)
    summary = T.build_summary(store, [('GOOGL', 'Alphabet'), ('NEW', 'Nouveau')], TechnicalAnalyzer(), now=NOW)
    entry = summary['assets']['GOOGL']
    assert entry['sessions'] == 39 and entry['price'] == closes[-2]                  # séance provisoire écartée
    assert entry['as_of'] == (NOW - timedelta(days=200) + timedelta(days=38)).date().isoformat()
    assert entry['trend_status'] in ('measured', 'silent')
    assert summary['missing'] == {'NEW': "0 séance(s) close(s) dans l'archive"}
    capped = T.build_summary(store, [('GOOGL', 'Alphabet'), ('NEW', 'Nouveau')], TechnicalAnalyzer(), now=NOW,
                             max_assets=1)
    assert capped['capped'] == 1 and 'NEW' not in capped['missing']                  # le plafond est dit


@pytest.mark.parametrize('trendlines, sessions, expected', [
    ({'direction': 'sideways', 'uptrend': {'valid': False}, 'downtrend': {'valid': False}}, 12, (None, 'not_measurable')),
    ({'direction': 'sideways', 'uptrend': {'valid': False}, 'downtrend': {'valid': False}}, 60, (None, 'silent')),
    ({'direction': 'sideways', 'uptrend': {'valid': True}, 'downtrend': {'valid': True}}, 60, ('sideways', 'measured')),
    ({'direction': 'up', 'uptrend': {'valid': True}, 'downtrend': {'valid': False}}, 60, ('up', 'measured')),
])
def test_an_unmeasured_trend_is_absent_and_a_silence_is_published_as_such(trendlines, sessions, expected):
    assert T.trend_of(trendlines, sessions) == expected


def test_a_sideways_trend_counts_for_zero_only_when_measured():
    candles = {'bullish_count': 0, 'bearish_count': 0}
    assert engine_v2.technical_reading({'trend_direction': 'sideways', 'trend_status': 'silent',
                                        'candlestick': candles}) is None             # avant : 0.0
    assert engine_v2.technical_reading({'trend_direction': 'sideways', 'trend_status': 'measured',
                                        'candlestick': candles}) == 0.0
    assert engine_v2.technical_reading({'trend_direction': None, 'trend_status': 'not_measurable',
                                        'candlestick': {'bullish_count': 2, 'bearish_count': 0}}) == 0.3


def test_the_v1_engine_reads_only_the_asset_own_fresh_analysis(monkeypatch):
    import Flask.modules.tradebot.signal_aggregator as SA
    monkeypatch.setattr(SA, 'get_ta_summary_symbols', lambda: {'GOLD': 'GC=F', 'DAX': '^GDAXI'})
    today = datetime.now(timezone.utc).date()
    summary = {'score': 80, 'assets': {'GC=F': {'score': 35, 'as_of': today.isoformat()},
                                        '^GDAXI': {'score': 60, 'as_of': (today - timedelta(days=12)).isoformat()}}}
    assert SA.SignalAggregator._score_technical(None, summary, 'GOLD') == 35.0
    assert SA.SignalAggregator._score_technical(None, summary, 'SP500') is None       # avant : 80, le score global
    assert SA.SignalAggregator._score_technical(None, summary, 'DAX') is None         # périmée (12 jours)


def test_a_stale_or_undated_analysis_is_not_read():
    assert T.is_fresh({'as_of': '2026-10-30'}, now=NOW)
    assert not T.is_fresh({'as_of': '2026-10-20'}, now=NOW)
    assert not T.is_fresh({'score': 50}, now=NOW)


def test_the_catalog_expects_the_summary_at_the_task_cadence():
    from Flask.lib import data_catalog as catalog
    assert catalog.source('ta:summary').max_age_s >= 6 * 3600                   # avant : 1 h, pour une tâche de 6 h
