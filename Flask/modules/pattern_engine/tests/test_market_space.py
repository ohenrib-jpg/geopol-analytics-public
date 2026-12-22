"""
P1 phase 2 — espace de marché du moteur de motifs (décisions du 17/10/2026 : méthode des analogues, une situation par
séance, franc suisse archivé).

Fonctions nouvelles : ces tests visent un module qui n'existait pas ; le test de contrat de l'univers échouait sur
l'ancien code (EUR/CHF absent de l'archive). Les formules reprises des tâches en direct (corrélations, rotation
sectorielle, corrélation or / taux) sont confrontées à ces tâches réécrites avec pandas, comme elles le font, et non à
des valeurs que le module fabrique lui-même. L'archive en mémoire prouve la logique, pas les données du serveur :
la commande de contrôle des séries réelles est dans la PR.
"""

import math
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from Flask.modules.archive import prices
from Flask.modules.archive.store import MemoryArchiveStore, PgArchiveStore, Row
from Flask.modules.pattern_engine import market_features, market_space
from Flask.modules.pattern_engine.market_space import MarketData

SOURCE = 'prices:yfinance'


def sessions(start: date, n: int):
    days, d = [], start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def wave(n, base=100.0, amp=0.03, period=37.0, drift=0.0004, phase=0.0):
    return [base * (1 + drift) ** i * (1 + amp * math.sin(i / period * 2 * math.pi + phase)) for i in range(n)]


def data_from(series: dict) -> MarketData:
    return MarketData({s: list(zip(d, p)) for s, (d, p) in series.items()})


DAYS = sessions(date(2019, 1, 1), 700)


def full_market(days=DAYS):
    n = len(days)
    out = {}
    for k, symbol in enumerate(market_space.space_symbols()):
        base = {'^VIX': 18.0, '^VIX3M': 20.0, '^TNX': 2.5, '^IRX': 1.5, 'EURCHF=X': 1.1,
                'DX-Y.NYB': 95.0}.get(symbol, 100.0)
        out[symbol] = (days, wave(n, base=base, phase=k * 0.7, period=31 + k))
    return out


# ── archive ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_every_symbol_of_the_market_space_is_archived():
    # Échouait sur l'ancien code : le franc suisse contre l'euro n'était pas dans l'univers de l'archive
    assert set(market_space.space_symbols()) - set(prices.BY_SYMBOL) == set()
    assert 'EURCHF=X' in prices.BY_SYMBOL


def test_closes_prefer_the_adjusted_close_and_skip_provisional_sessions():
    store = MemoryArchiveStore()
    ts = [datetime(2026, 10, d, tzinfo=timezone.utc) for d in (12, 13, 14, 15)]
    store.upsert_many([
        Row(SOURCE, 'SPY', ts[0], 'day', {'close': 100.0, 'adj_close': 98.0}),
        Row(SOURCE, 'SPY', ts[1], 'day', {'close': 101.0, 'adj_close': None}),
        Row(SOURCE, 'SPY', ts[2], 'day', {'close': -1.0, 'adj_close': None}),         # cours non positif : écarté
        Row(SOURCE, 'SPY', ts[3], 'day', {'close': 103.0, 'adj_close': 103.0, 'partial': True}),
    ])
    assert store.closes(SOURCE, 'SPY') == [(date(2026, 10, 12), 98.0), (date(2026, 10, 13), 101.0)]
    assert store.closes(SOURCE, 'SPY', until=ts[0]) == [(date(2026, 10, 12), 98.0)]


def test_the_postgres_reader_extracts_only_the_close_fields():
    seen = {}

    class Cur:
        def execute(self, sql, params):
            seen['sql'], seen['params'] = sql, params

        def fetchall(self):
            paris = timezone(timedelta(hours=2))
            return [(datetime(2026, 10, 12, 2, tzinfo=paris), 98.0, 100.0, None),     # minuit UTC lu en heure de Paris
                    (datetime(2026, 10, 13, 2, tzinfo=paris), None, 101.0, True)]

    class Conn:
        def cursor(self):
            return Cur()

        def close(self):
            pass

        def commit(self):
            pass

    store = PgArchiveStore(connect=lambda: Conn())
    store.ensure = lambda: None
    assert store.closes(SOURCE, 'SPY') == [(date(2026, 10, 12), 98.0)]
    assert "value->'adj_close'" in seen['sql'] and 'SELECT ts, value FROM' not in seen['sql']


# ── dimensions ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_situation_never_reads_a_close_after_its_day():
    market = full_market()
    day = DAYS[400]
    before = data_from(market).situation(day)
    shocked = {s: (d, [p * (10.0 if i > 400 else 1.0) for i, p in enumerate(ps)]) for s, (d, ps) in market.items()}
    after = data_from(shocked).situation(day)
    assert before['values'] == after['values'] and before['coverage'] == after['coverage']
    assert before['coverage'] == 1.0


def test_the_trend_gaps_are_the_live_trend_gaps():
    market = full_market()
    data, day = data_from(market), DAYS[500]
    days, ps = market['GC=F']
    live = market_features.trend_gap([(d, p) for d, p in zip(days, ps) if d <= day])
    assert data.situation(day)['values']['gold_trend_gap'] == pytest.approx(live, abs=1e-3)


def test_a_missing_or_stale_series_is_absent_with_its_reason():
    market = full_market()
    del market['BDRY']
    days, ps = market['^VIX']
    market['^VIX'] = (days[:450], ps[:450])                     # plus de clôture du VIX depuis des semaines
    situation = data_from(market).situation(DAYS[460])
    assert situation['values']['bdry_5d'] is None and situation['provenance']['bdry_5d']['status'] == 'absent'
    assert situation['values']['vix_level'] is None and situation['provenance']['vix_level']['status'] == 'stale'
    assert situation['provenance']['vix_level']['as_of'] == days[449].isoformat()
    assert situation['coverage'] < 1.0


def test_a_yield_quoted_out_of_the_percent_scale_is_not_read_as_a_rate():
    market = full_market()
    days, ps = market['^TNX']
    market['^TNX'] = (days, [p * 10 for p in ps])                # 25,0 au lieu de 2,5
    situation = data_from(market).situation(DAYS[600])
    for name in ('y10_level', 'y10_change_1y', 'curve_10y_3m'):
        assert situation['values'][name] is None and situation['provenance'][name]['status'] == 'implausible'


def test_the_sector_rotation_follows_the_live_formula():
    market = full_market()
    day = DAYS[300]
    frame = pd.DataFrame({s: pd.Series(market[s][1], index=market[s][0]) for s in ('XLK', 'XLP', 'XLV')})
    close = frame[frame.index <= day]
    ret = close.iloc[-1] / close.iloc[-6] - 1
    spread = (ret['XLP'] + ret['XLV']) / 2 - ret['XLK']
    expected = round(max(0, min(100, 50 + spread * 1000)), 1)
    assert data_from(market).situation(day)['values']['sector_rotation'] == pytest.approx(expected)


def test_the_spy_tlt_correlation_uses_common_sessions_like_the_live_task():
    market = full_market()
    days, ps = market['TLT']
    holes = {d for i, d in enumerate(days) if i % 9 == 0}         # séances sans TLT : rien n'est inventé
    market['TLT'] = ([d for d in days if d not in holes], [p for d, p in zip(days, ps) if d not in holes])
    day = DAYS[350]
    spy = pd.Series(market['SPY'][1], index=market['SPY'][0])
    tlt = pd.Series(market['TLT'][1], index=market['TLT'][0])
    pair = pd.concat([spy.rename('a'), tlt.rename('b')], axis=1).dropna()
    rets = pair[pair.index <= day].pct_change().dropna().tail(21)
    expected = round(float(np.corrcoef(rets['a'].values, rets['b'].values)[0, 1]), 3)
    assert data_from(market).situation(day)['values']['spy_tlt_corr'] == pytest.approx(expected, abs=1e-3)


def test_the_gold_rate_correlation_follows_the_live_task():
    market = full_market()
    day = DAYS[420]
    gold = pd.Series(market['GC=F'][1], index=pd.to_datetime(market['GC=F'][0]))
    tnx = pd.Series(market['^TNX'][1], index=pd.to_datetime(market['^TNX'][0]))

    def window(s):
        return s[(s.index > pd.Timestamp(day - timedelta(days=92))) & (s.index <= pd.Timestamp(day))]

    g, t = window(gold).pct_change().dropna(), window(tnx).pct_change().dropna()
    common = g.index.intersection(t.index)
    expected = float(np.corrcoef(g.loc[common].values[-30:], t.loc[common].values[-30:])[0, 1])
    assert data_from(market).situation(day)['values']['gold_rate_corr'] == pytest.approx(expected, abs=1e-3)


def test_the_swiss_franc_rises_when_eurchf_falls():
    market = full_market()
    days, _ = market['EURCHF=X']
    market['EURCHF=X'] = (days, [1.10 - 0.001 * i for i in range(len(days))])
    assert data_from(market).situation(DAYS[100])['values']['chf_5d'] > 0


def test_the_slow_dimensions_separate_two_calm_days_with_different_rate_pressure():
    # Deux séances au VIX identique : l'une sous un taux stable, l'autre après une hausse de 2 points en un an
    market = full_market()
    days, _ = market['^VIX']
    market['^VIX'] = (days, [13.0] * len(days))
    days, _ = market['^TNX']
    market['^TNX'] = (days, [2.0] * 400 + [2.0 + 2.0 * k / 299 for k in range(300)])
    data = data_from(market)
    quiet, pressed = data.situation(DAYS[390]), data.situation(DAYS[699])
    assert quiet['values']['vix_level'] == pressed['values']['vix_level']
    assert quiet['values']['y10_change_1y'] == pytest.approx(0.0)
    assert pressed['values']['y10_change_1y'] == pytest.approx(2.0 * 250 / 299, abs=1e-3)   # séance 699 contre 449


# ── suites ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_outcomes_go_from_the_close_of_the_day_to_the_first_close_on_or_after_the_horizon():
    market = full_market()
    data = data_from(market)
    day = DAYS[200]
    out = data.outcomes(day)[30]
    days, ps = market['SPY']
    target = day + timedelta(days=30)
    j = next(i for i, d in enumerate(days) if d >= target)
    assert out['status'] == 'measured' and out['outcome_date'] == days[j].isoformat()
    assert out['spy'] == pytest.approx((ps[j] / ps[200] - 1) * 100, abs=1e-3)
    assert out['vix'] == pytest.approx(market['^VIX'][1][j] - market['^VIX'][1][200], abs=1e-3)


def test_an_outcome_beyond_the_archive_is_pending_not_zero():
    data = data_from(full_market())
    out = data.outcomes(DAYS[-5])
    assert out[90]['status'] == 'pending' and out[90]['spy'] is None
    assert out[7]['status'] in ('measured', 'pending')


def test_the_library_holds_one_situation_per_session_with_its_outcomes():
    data = data_from(full_market())
    library = market_space.build_library(data, start=DAYS[0])
    assert [s['day'] for s in library] == DAYS
    assert set(library[0]['outcomes']) == set(market_space.HORIZONS)
    assert library[0]['coverage'] < library[-1]['coverage']           # fenêtres de 200 et 250 séances remplies


def test_an_unreadable_series_is_reported_not_silent():
    class Broken(MemoryArchiveStore):
        def closes(self, source, key, until=None):
            if key == 'HYG':
                raise RuntimeError('connexion perdue')
            return []

    data = market_space.load(Broken())
    assert 'HYG' in data.errors and 'connexion perdue' in data.errors['HYG']
