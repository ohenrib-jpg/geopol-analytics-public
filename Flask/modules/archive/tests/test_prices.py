"""
Enregistreur de prix quotidiens (`Flask/modules/archive/prices.py`).

Sans réseau : le fournisseur est un faux qui rend des barres `{date, open, high, low, close, adj_close, volume}`, forme produite par
`bars_from_frame` à partir d'un DataFrame construit comme `yfinance` 0.2.40 le construit (`history.py` : index = séances à minuit
dans le fuseau de la place, nommé « Date » ; colonnes Open, High, Low, Close, Adj Close, Volume avec `auto_adjust=False`). Les tests
qui ont besoin de pandas sont ignorés sans lui. Les valeurs attendues sont écrites à la main, pas recalculées par le code testé.
"""

import ast
import importlib
import os
import re
import sys
import types
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from Flask.modules.archive import prices
from Flask.modules.archive.store import MemoryArchiveStore, Row

ROOT = Path(__file__).resolve().parents[4]
NOW = datetime(2026, 10, 8, 1, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def bar(day, close=100.0, **kw):
    """Une barre du fournisseur. `day` : texte ou objet date, laissé tel quel ; `close` peut être invalide (tests de refus)."""
    number = isinstance(close, (int, float)) and not isinstance(close, bool) and close == close
    out = {'date': day, 'open': close - 1 if number else None, 'high': close + 2 if number else None,
           'low': close - 2 if number else None, 'close': close, 'adj_close': close, 'volume': 1000}
    out.update(kw)
    return out


def history(end, days, base=100.0):
    """`days` séances quotidiennes se terminant à `end` (week-ends compris : peu importe pour les tests)."""
    return [bar((end - timedelta(days=days - 1 - i)).isoformat(), base + i) for i in range(days)]


class FakeProvider:
    def __init__(self, data=None, fail=(), empty=()):
        self.data, self.fail, self.empty, self.calls = data or {}, set(fail), set(empty), []

    def __call__(self, symbol, start):
        self.calls.append((symbol, start))
        if symbol in self.fail:
            raise RuntimeError('429 Too Many Requests')
        if symbol in self.empty:
            return []
        bars = self.data.get(symbol) or history(date(2026, 10, 7), 40)
        return [b for b in bars if start is None or prices.parse_bar(b)[0] >= start]


def small(*symbols):
    return tuple(prices.Asset(s, s, 'index') for s in symbols)


# --- l'univers déclaré couvre tout ce que la plateforme lit déjà -----------------------------------------------------------

def class_dict_keys(path, class_name, attributes):
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name) and item.targets[0].id in attributes:
                    found[item.targets[0].id] = {k.value for k in item.value.keys if isinstance(k, ast.Constant)}
    return found


def test_the_universe_has_no_duplicate_and_every_symbol_has_a_name_and_a_known_family():
    symbols = [a.symbol for a in prices.UNIVERSE]
    assert len(symbols) == len(set(symbols)) and len(symbols) > 90
    assert all(a.name.strip() and a.family in {'index', 'volatility', 'rates', 'fx', 'crypto', 'commodity', 'etf', 'equity'}
               for a in prices.UNIVERSE)
    assert prices.BY_SYMBOL['^GSPC'].family == 'index' and prices.BY_SYMBOL['^VIX'].family == 'volatility'
    assert all(re.fullmatch(r'[\^A-Z0-9.=\-]+', s) for s in symbols)                     # écriture d'un symbole Yahoo


def test_the_universe_covers_the_catalogues_of_the_yfinance_connector():
    found = class_dict_keys('Flask/modules/economic/connectors/yfinance.py', 'YFinanceConnector',
                            {'TRACKED_INDICES', 'STRATEGIC_COMMODITIES', 'STRATEGIC_STOCKS'})
    assert set(found) == {'TRACKED_INDICES', 'STRATEGIC_COMMODITIES', 'STRATEGIC_STOCKS'} and sum(map(len, found.values())) >= 50
    missing = {s for keys in found.values() for s in keys} - set(prices.BY_SYMBOL)
    assert missing == set()


def test_the_universe_covers_the_tradebot_assets_and_the_breadth_indices():
    config = (ROOT / 'Flask/modules/tradebot/config.py').read_text(encoding='utf-8')
    tradebot = {s for s in re.findall(r"'yfinance_(?:index|commodity|any)_([^']+)'", config) if '{' not in s}
    assert len(tradebot) >= 30 and tradebot - set(prices.BY_SYMBOL) == set()
    tree = ast.parse((ROOT / 'Flask/tasks/scheduled_tasks.py').read_text(encoding='utf-8'))
    breadth = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'precompute_breadth':
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and isinstance(sub.targets[0], ast.Name) and sub.targets[0].id == 'TICKERS':
                    breadth = {k.value for k in sub.value.keys}
    assert breadth and {'^GSPC', 'RSP'} <= breadth and breadth - set(prices.BY_SYMBOL) == set()


def test_the_universe_covers_the_stock_proxies_of_every_strategic_material():
    proxies = set()
    for module, variable in (('Flask.fluxStrategiques.materials.critical_minerals', 'CRITICAL_MINERALS_CATALOG'),
                             ('Flask.fluxStrategiques.materials.rare_earths', 'RARE_EARTHS_CATALOG'),
                             ('Flask.fluxStrategiques.materials.semiconductors', 'SEMICONDUCTORS_CATALOG')):
        try:
            catalog = getattr(importlib.import_module(module), variable)
        except ImportError:
            pytest.skip(f'{module} non importable ici')
        for info in catalog.values():
            proxies.update(info.get('yfinance_proxies') or [])
    assert len(proxies) >= 20 and proxies - set(prices.BY_SYMBOL) == set()


def test_the_universe_keeps_the_market_context_the_signals_will_need():
    for symbol in ('^VIX', '^VIX3M', '^TNX', '^FVX', '^IRX', 'DX-Y.NYB', 'HYG', 'LQD', 'TLT', 'SPY', 'RSP', '^GSPC', '^IXIC'):
        assert symbol in prices.BY_SYMBOL


def test_the_universe_holds_the_long_series_of_the_multibloc_event_study():
    # Protocole (archive/protocols/multibloc_political_crises.md, addendum 103) : Inde, Turquie, Taïwan par leurs indices
    # longs ; Kazakhstan par deux certificats nommés, rangés parmi les actions et jamais présentés comme un indice
    for symbol in ('^BSESN', 'XU100.IS', '^TWII'):
        assert prices.BY_SYMBOL[symbol].family == 'index'
    for symbol in ('HSBK.IL', 'KAP.IL'):
        asset = prices.BY_SYMBOL[symbol]
        assert asset.family == 'equity' and 'indice' not in asset.name.lower() and 'Londres' in asset.name


def test_the_universe_holds_the_system_and_group_factors_of_the_organisational_model():
    from Flask.modules.tradebot import organisation
    assert set(organisation.SYSTEM_SYMBOLS) <= set(prices.BY_SYMBOL)
    assert set(organisation.SECTOR_ETF.values()) <= set(prices.BY_SYMBOL)
    assert set(organisation.GROUP_SYMBOLS) <= set(prices.BY_SYMBOL)


# --- univers dynamique : registre du Trade-Bot et chaînes de valeur ------------------------------------------------------------

def test_dynamic_assets_add_the_registry_and_the_value_chains_without_duplicating_the_declared_universe():
    tracked = {
        'CAT': {'label': 'Caterpillar Inc.', 'tickers': ['CAT'], 'class': 'stock'},
        'BTC': {'label': 'Bitcoin', 'tickers': ['BTC-USD'], 'class': 'crypto'},          # déjà déclaré
        'KO': {'label': 'Coca-Cola', 'tickers': ['ko'], 'class': 'stock'},                 # écrit en minuscules, non déclaré
        'ADM': {'label': 'Archer-Daniels-Midland', 'tickers': ['adm'], 'class': 'stock'},  # minuscules ET déjà déclaré (onglets sectoriels)
        'XX': {'label': 'Symbole invalide', 'tickers': ['BAD SYMBOL'], 'class': 'stock'},
        'EMPTY': {'label': 'Sans ticker', 'tickers': []},
    }
    out = prices.dynamic_assets(tracked=tracked, chain_symbols=['RMS.PA', 'CAT', 'GC=F', 'EURPLN=X'])
    assert [a.symbol for a in out] == ['CAT', 'EURPLN=X', 'KO', 'RMS.PA']        # ADM est déclaré : pas de doublon
    by = {a.symbol: a for a in out}
    assert by['CAT'].family == 'equity' and by['CAT'].name == 'Caterpillar Inc.'
    assert by['EURPLN=X'].family == 'fx' and by['RMS.PA'].family == 'equity'


def test_dynamic_assets_survive_unreadable_sources(monkeypatch):
    import Flask.modules.tradebot.config as config
    monkeypatch.setattr(config, 'get_tracked_assets', lambda: 1 / 0)
    assert prices.dynamic_assets(chain_symbols=()) == ()


def test_family_of_follows_the_tradebot_class_then_the_yahoo_spelling():
    assert prices.family_of('NVDA', 'strategic_stock') == 'equity'
    assert prices.family_of('URA', 'etf_strategic') == 'etf'
    assert prices.family_of('ZW=F') == 'commodity' and prices.family_of('USDTRY=X') == 'fx'
    assert prices.family_of('SOL-USD') == 'crypto' and prices.family_of('^BVSP') == 'index' and prices.family_of('MC.PA') == 'equity'


def test_run_and_publish_archives_the_dynamic_assets_with_the_declared_universe(monkeypatch):
    monkeypatch.setattr(prices, 'UNIVERSE', small('A'))
    monkeypatch.setattr(prices, 'dynamic_assets', lambda: small('CAT'))
    provider = FakeProvider()
    report = prices.run_and_publish(store=MemoryArchiveStore(), fetch=provider, allow=lambda: True, sink=lambda *a: None,
                                    now=NOW, sleep=lambda s: None)
    assert {s for s, _ in provider.calls} == {'A', 'CAT'} and report['counts']['ok'] == 2


# --- lecture d'une barre -----------------------------------------------------------------------------------------------------

def test_parse_bar_reads_a_complete_bar():
    day, values = prices.parse_bar({'date': '2026-10-07', 'open': '10.5', 'high': 12, 'low': 9.25, 'close': 11.0, 'adj_close': 10.9,
                                    'volume': 1234567.0})
    assert day == date(2026, 10, 7)
    assert values == {'open': 10.5, 'high': 12.0, 'low': 9.25, 'close': 11.0, 'adj_close': 10.9, 'volume': 1234567}
    assert isinstance(values['volume'], int)


def test_parse_bar_accepts_dates_in_the_forms_the_adapters_give():
    assert prices.parse_bar(bar(date(2026, 10, 7)))[0] == date(2026, 10, 7)
    assert prices.parse_bar(bar('2026-10-07T00:00:00-04:00'))[0] == date(2026, 10, 7)
    assert prices.parse_bar(bar(datetime(2026, 10, 7, 0, 0)))[0] == date(2026, 10, 7)


def test_a_negative_close_is_valid_data_not_an_error():
    day, values = prices.parse_bar(bar('2020-04-20', -37.63, low=-40.32, adj_close=-37.63))
    assert (day, values['close'], values['low']) == (date(2020, 4, 20), -37.63, -40.32)


@pytest.mark.parametrize('broken', [
    bar('2026-10-07', None), bar('2026-10-07', float('nan')), bar('2026-10-07', float('inf')), bar('2026-10-07', 'abc'),
    bar('2026-10-07', True), bar('pas une date'), bar(None), bar('1850-01-01'), bar('2099-01-01'), {'date': '2026-10-07'}])
def test_unusable_bars_are_refused(broken):
    assert prices.parse_bar(broken) is None


def test_missing_secondary_fields_become_none_not_zero():
    _, values = prices.parse_bar({'date': '2026-10-07', 'close': 5.0, 'volume': float('nan'), 'adj_close': None, 'open': 'x'})
    assert values == {'open': None, 'high': None, 'low': None, 'close': 5.0, 'adj_close': None, 'volume': None}


def test_rows_mark_today_and_later_as_partial_and_count_what_they_reject():
    bars = [bar(TODAY - timedelta(days=2)), bar(TODAY - timedelta(days=1)), bar(TODAY), bar(TODAY + timedelta(days=1)),
            bar('garbage'), bar(TODAY - timedelta(days=3), None)]
    rows, rejected = prices.rows_from_bars('^GSPC', bars, TODAY)
    assert rejected == 2 and len(rows) == 4
    assert [bool(r.value.get('partial')) for r in sorted(rows, key=lambda r: r.ts)] == [False, False, True, True]
    first = min(rows, key=lambda r: r.ts)
    assert first == Row('prices:yfinance', '^GSPC', utc(2026, 10, 6), 'day', first.value)
    assert 'partial' not in first.value and first.value['close'] == 100.0


# --- ordre de travail --------------------------------------------------------------------------------------------------------

def test_plan_puts_unarchived_assets_first_then_the_most_behind():
    latest = {'B': utc(2026, 10, 7), 'C': utc(2026, 9, 1), 'D': utc(2026, 10, 1)}
    work = prices.plan(small('A', 'B', 'C', 'D', 'E'), latest)
    assert [(a.symbol, start) for a, start in work] == [
        ('A', None), ('E', None), ('C', date(2026, 8, 25)), ('D', date(2026, 9, 24)), ('B', date(2026, 9, 30))]


def test_plan_full_resync_refetches_everything_but_keeps_the_unarchived_first():
    work = prices.plan(small('A', 'B', 'C'), {'B': utc(2026, 10, 7), 'C': utc(2026, 9, 1)}, full=True)
    assert [(a.symbol, start) for a, start in work] == [('A', None), ('C', None), ('B', None)]


# --- passage -----------------------------------------------------------------------------------------------------------------

def test_the_first_pass_backfills_every_asset_in_full_then_the_next_one_only_resumes():
    store, provider = MemoryArchiveStore(), FakeProvider()
    universe = small('^GSPC', '^VIX', 'GC=F')
    first = prices.run(store, provider, universe=universe, now=NOW, sleep=lambda s: None)
    assert [c[1] for c in provider.calls] == [None, None, None] and first['ok'] and first['counts']['ok'] == 3
    assert first['inserted'] == 3 * 40 and first['bars'] == 120 and first['assets']['^VIX']['backfill'] is True
    assert first['assets']['^VIX']['first'] == '2026-08-29' and first['assets']['^VIX']['last'] == '2026-10-07'
    provider.calls.clear()
    second = prices.run(store, provider, universe=universe, now=NOW, sleep=lambda s: None)
    assert {c[1] for c in provider.calls} == {date(2026, 9, 30)}                            # dernière séance 7 oct moins 7 jours
    assert (second['inserted'], second['updated'], second['unchanged'], second['ok']) == (0, 0, 3 * 8, True)
    assert second['assets']['^VIX']['backfill'] is False


def test_a_revised_adjusted_close_updates_the_row_and_a_partial_session_is_completed_the_next_day():
    store = MemoryArchiveStore()
    today_bar = bar(TODAY, 105.0)
    data = {'X': history(TODAY - timedelta(days=1), 10) + [today_bar]}
    prices.run(store, FakeProvider(data), universe=small('X'), now=NOW, sleep=lambda s: None)
    stored = {r['ts'].date(): r['value'] for r in store.rows(prices.SOURCE, 'X')}
    assert stored[TODAY]['partial'] is True and 'partial' not in stored[TODAY - timedelta(days=1)]
    tomorrow = NOW + timedelta(days=1)                                                       # le lendemain : séance close, clôture ajustée révisée
    data = {'X': history(TODAY - timedelta(days=1), 10) + [bar(TODAY, 106.0, adj_close=105.5)]}
    data['X'][-3]['adj_close'] = 98.5                                                        # dividende : le passé est ajusté aussi
    second = prices.run(store, FakeProvider(data), universe=small('X'), now=tomorrow, sleep=lambda s: None)
    assert second['updated'] == 2 and second['inserted'] == 0
    stored = {r['ts'].date(): r['value'] for r in store.rows(prices.SOURCE, 'X')}
    assert stored[TODAY]['close'] == 106.0 and 'partial' not in stored[TODAY] and stored[TODAY]['adj_close'] == 105.5


def test_full_resync_rewrites_the_whole_past_when_the_provider_adjusted_it():
    store = MemoryArchiveStore()
    old = history(date(2026, 10, 7), 40)
    prices.run(store, FakeProvider({'X': old}), universe=small('X'), now=NOW, sleep=lambda s: None)
    revised = [dict(b, adj_close=b['adj_close'] * 0.98) for b in old]                          # un dividende ajuste tout l'historique
    daily = prices.run(store, FakeProvider({'X': revised}), universe=small('X'), now=NOW, sleep=lambda s: None)
    assert daily['updated'] == 8                                                              # reprise courte : seulement les 8 derniers jours
    provider = FakeProvider({'X': revised})
    weekly = prices.run(store, provider, universe=small('X'), now=NOW, full=True, sleep=lambda s: None)
    assert provider.calls == [('X', None)] and weekly['full'] is True
    assert weekly['updated'] == 32 and weekly['unchanged'] == 8                                # le reste du passé est réécrit


def test_a_failing_asset_does_not_stop_the_others_and_is_reported():
    store = MemoryArchiveStore()
    report = prices.run(store, FakeProvider(fail={'B'}, empty={'D'}), universe=small('A', 'B', 'C', 'D'), now=NOW,
                        sleep=lambda s: None)
    assert report['counts'] == {'ok': 2, 'no_data': 1, 'error': 1, 'skipped': 0}
    assert report['ok'] is False and report['assets']['B']['status'] == 'error' and report['assets']['D']['status'] == 'no_data'
    assert report['errors'] == ['B : RuntimeError: 429 Too Many Requests'] and report['error'] == report['errors'][0]
    assert {r for r in store.latest_by_key(prices.SOURCE)} == {'A', 'C'}


def test_a_store_failure_on_one_asset_is_isolated():
    class Flaky(MemoryArchiveStore):
        def upsert_many(self, rows):
            if rows and rows[0].key == 'B':
                raise RuntimeError('connexion perdue')
            return super().upsert_many(rows)

    store = Flaky()
    report = prices.run(store, FakeProvider(), universe=small('A', 'B', 'C'), now=NOW, sleep=lambda s: None)
    assert report['counts']['ok'] == 2 and report['counts']['error'] == 1 and 'B : RuntimeError' in report['errors'][0]
    assert set(store.latest_by_key(prices.SOURCE)) == {'A', 'C'}


def test_an_exhausted_quota_stops_cleanly_and_the_next_pass_starts_with_the_assets_that_have_no_history():
    store, provider = MemoryArchiveStore(), FakeProvider()
    tokens = iter([True, True, False, False, False])
    universe = small('A', 'B', 'C', 'D', 'E')
    first = prices.run(store, provider, allow=lambda: next(tokens), universe=universe, now=NOW, sleep=lambda s: None)
    assert first['stopped'] == 'quota' and first['ok'] is False and first['error'] == 'arrêt : quota'
    assert first['counts'] == {'ok': 2, 'no_data': 0, 'error': 0, 'skipped': 3}
    assert [c[0] for c in provider.calls] == ['A', 'B'] and first['assets']['C']['status'] == 'skipped'
    provider.calls.clear()
    second = prices.run(store, provider, universe=universe, now=NOW, sleep=lambda s: None)
    assert [c[0] for c in provider.calls[:3]] == ['C', 'D', 'E'] and [c[1] for c in provider.calls[:3]] == [None, None, None]
    assert second['ok'] and second['counts']['ok'] == 5


def test_once_the_quota_refuses_the_pass_stops_even_if_the_bucket_refills_meanwhile():
    answers, provider = iter([True, False, True, True, True]), FakeProvider()
    asked = []

    def allow():
        asked.append(1)
        return next(answers)
    report = prices.run(MemoryArchiveStore(), provider, allow=allow, universe=small('A', 'B', 'C', 'D'), now=NOW, sleep=lambda s: None)
    assert [c[0] for c in provider.calls] == ['A'] and len(asked) == 2                 # le jeton n'est plus demandé après le refus
    assert report['stopped'] == 'quota' and report['counts'] == {'ok': 1, 'no_data': 0, 'error': 0, 'skipped': 3}


def test_the_quota_token_is_consumed_once_per_asset_actually_queried():
    asked = []
    prices.run(MemoryArchiveStore(), FakeProvider(), allow=lambda: asked.append(1) or True, universe=small('A', 'B', 'C'), now=NOW,
               sleep=lambda s: None)
    assert len(asked) == 3


def test_the_time_budget_stops_the_pass_and_leaves_the_rest_for_later():
    provider = FakeProvider()
    report = prices.run(MemoryArchiveStore(), provider, universe=small('A', 'B'), now=NOW, max_seconds=-1, sleep=lambda s: None)
    assert report['stopped'] == 'delai' and provider.calls == [] and report['counts']['skipped'] == 2


def test_the_provider_is_given_a_pause_between_calls_but_not_before_the_first():
    pauses = []
    prices.run(MemoryArchiveStore(), FakeProvider(), universe=small('A', 'B', 'C'), now=NOW, sleep=pauses.append)
    assert pauses == [prices.PAUSE_S, prices.PAUSE_S]


def test_an_unreadable_archive_ends_the_pass_without_calling_the_provider():
    class Broken(MemoryArchiveStore):
        def latest_by_key(self, source):
            raise RuntimeError('base indisponible')

    provider = FakeProvider()
    report = prices.run(Broken(), provider, universe=small('A'), now=NOW, sleep=lambda s: None)
    assert report['ok'] is False and 'base indisponible' in report['error'] and provider.calls == []


def test_bars_that_are_all_unusable_count_as_no_data_with_their_rejections():
    report = prices.run(MemoryArchiveStore(), lambda s, st: [bar('garbage'), bar('2026-10-01', None)], universe=small('A'), now=NOW,
                        sleep=lambda s: None)
    assert report['assets']['A']['status'] == 'no_data' and report['assets']['A']['rejected'] == 2


def test_run_and_publish_writes_the_status_with_its_lifetime():
    published = {}
    store = MemoryArchiveStore()
    report = prices.run_and_publish(store=store, fetch=FakeProvider(), allow=lambda: True,
                                    sink=lambda key, value, ttl: published.update(key=key, value=value, ttl=ttl), now=NOW,
                                    universe=small('A'), sleep=lambda s: None)
    assert published['key'] == 'prices:status' and published['ttl'] == 3 * 86400 and published['value'] is report
    assert prices.run_and_publish(store=store, fetch=FakeProvider(), allow=lambda: True, sink=lambda *a: 1 / 0, now=NOW,
                                  universe=small('A'), sleep=lambda s: None)['ok']                # un échec de publication ne casse rien


# --- adaptateur du fournisseur -----------------------------------------------------------------------------------------------

def frame(rows, tz='America/New_York'):
    """DataFrame construit comme yfinance 0.2.40 (`history.py` : `pd.to_datetime(index.date).tz_localize(tz_exchange)`)."""
    pd = pytest.importorskip('pandas')
    index = pd.to_datetime([r[0] for r in rows]).tz_localize(tz, ambiguous=True, nonexistent='shift_forward')
    index.name = 'Date'
    return pd.DataFrame({'Open': [r[1] for r in rows], 'High': [r[2] for r in rows], 'Low': [r[3] for r in rows],
                         'Close': [r[4] for r in rows], 'Adj Close': [r[5] for r in rows], 'Volume': [r[6] for r in rows]},
                        index=index)


def test_bars_from_a_real_dataframe_keep_the_exchange_calendar_date_across_a_dst_change():
    df = frame([('2026-03-06', 100, 103, 99, 102, 101.5, 1000), ('2026-03-09', 102, 104, 101, 103, 102.5, 2000),     # changement d'heure US le 8 mars
                ('2026-10-30', 50, 51, 49, 50.5, 50.5, 0), ('2026-11-02', 51, 52, 50, 51.5, 51.5, 10)])
    bars = prices.bars_from_frame(df)
    assert [b['date'] for b in bars] == [date(2026, 3, 6), date(2026, 3, 9), date(2026, 10, 30), date(2026, 11, 2)]
    rows, rejected = prices.rows_from_bars('^GSPC', bars, date(2026, 12, 1))
    assert rejected == 0 and sorted(r.ts for r in rows)[1] == utc(2026, 3, 9)
    assert rows[0].value == {'open': 100.0, 'high': 103.0, 'low': 99.0, 'close': 102.0, 'adj_close': 101.5, 'volume': 1000}


def test_bars_from_a_dataframe_in_a_far_east_time_zone_are_not_shifted_to_the_previous_day():
    df = frame([('2026-10-07', 1, 2, 0.5, 1.5, 1.5, 10)], tz='Asia/Tokyo')
    assert prices.bars_from_frame(df)[0]['date'] == date(2026, 10, 7)               # minuit à Tokyo = 6 octobre 15 h UTC


def test_bars_from_a_dataframe_with_holes_and_numpy_numbers_survive_the_round_trip():
    df = frame([('2026-10-05', 10, 11, 9, 10.5, 10.5, 5), ('2026-10-06', float('nan'), float('nan'), float('nan'), float('nan'),
                                                          float('nan'), 0), ('2026-10-07', 10, 11, 9, 10.25, 10.25, 7)])
    rows, rejected = prices.rows_from_bars('X', prices.bars_from_frame(df), date(2026, 12, 1))
    assert rejected == 1 and [r.value['close'] for r in rows] == [10.5, 10.25]
    store = MemoryArchiveStore()
    assert store.upsert_many(rows)['inserted'] == 2                                     # types numpy sérialisables en JSON


def test_empty_or_missing_frames_give_no_bars():
    pd = pytest.importorskip('pandas')
    assert prices.bars_from_frame(None) == [] and prices.bars_from_frame(pd.DataFrame()) == []


def test_a_frame_without_the_adjusted_close_column_still_gives_bars():
    df = frame([('2026-10-07', 1, 2, 0.5, 1.5, 1.5, 10)]).drop(columns=['Adj Close'])
    rows, _ = prices.rows_from_bars('X', prices.bars_from_frame(df), date(2026, 12, 1))
    assert rows[0].value['adj_close'] is None and rows[0].value['close'] == 1.5


def test_yfinance_fetch_asks_for_the_whole_history_or_a_start_date_with_raw_prices(monkeypatch):
    calls = []

    class FakeTicker:
        def __init__(self, symbol):
            calls.append(('ticker', symbol))

        def history(self, **kwargs):
            calls.append(('history', kwargs))
            return None

    monkeypatch.setitem(sys.modules, 'yfinance', types.SimpleNamespace(Ticker=FakeTicker))
    assert prices.yfinance_fetch('^GSPC') == [] and prices.yfinance_fetch('^GSPC', date(2026, 9, 30), timeout=30) == []
    assert calls[0] == ('ticker', '^GSPC')
    assert calls[1] == ('history', {'period': 'max', 'interval': '1d', 'auto_adjust': False, 'actions': False, 'timeout': 60,
                                    'raise_errors': True})
    assert calls[3] == ('history', {'start': '2026-09-30', 'interval': '1d', 'auto_adjust': False, 'actions': False, 'timeout': 30,
                                    'raise_errors': True})


def test_the_provider_arguments_exist_in_the_pinned_yfinance_release():
    """Les arguments passés à `Ticker.history` figurent dans la signature de la version épinglée (requirements.txt)."""
    pytest.importorskip('yfinance')
    import inspect
    import yfinance
    pinned = re.search(r'^yfinance==([\d.]+)', (ROOT / 'requirements.txt').read_text(encoding='utf-8'), re.M).group(1)
    if yfinance.__version__ != pinned:
        pytest.skip(f'yfinance {yfinance.__version__} installé, {pinned} épinglé')
    from yfinance.scrapers.history import PriceHistory          # `Ticker.history(*args, **kwargs)` y délègue
    accepted = set(inspect.signature(PriceHistory.history).parameters)
    assert {'period', 'interval', 'start', 'auto_adjust', 'actions', 'timeout', 'raise_errors'} <= accepted


# --- vrai PostgreSQL ---------------------------------------------------------------------------------------------------------

PG_URL = os.environ.get('ARCHIVE_TEST_DATABASE_URL')


@pytest.fixture
def pg():
    if not PG_URL:
        pytest.skip('ARCHIVE_TEST_DATABASE_URL absent')
    import psycopg2
    from Flask.modules.archive.store import PgArchiveStore

    schema = 'archive_test_' + uuid.uuid4().hex[:8]
    admin = psycopg2.connect(PG_URL)
    admin.autocommit = True
    admin.cursor().execute(f'CREATE SCHEMA {schema}')

    def connect():
        conn = psycopg2.connect(PG_URL)
        conn.cursor().execute(f"SET search_path TO {schema}; SET TIME ZONE 'Europe/Paris'")
        conn.commit()
        return conn
    try:
        yield PgArchiveStore(connect=connect), connect
    finally:
        admin.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
        admin.close()


def test_pg_a_century_of_sessions_lands_in_one_legacy_partition_and_the_recent_years_in_their_own(pg):
    store, connect = pg
    data = {'^GSPC': [bar('1927-12-30', 17.66), bar('1928-01-03', 17.76), bar('1999-12-31', 1469.25), bar('2000-01-03', 1455.22),
                      bar('2025-12-31', 6845.5), bar('2026-01-02', 6858.47)]}
    report = prices.run(store, FakeProvider(data), universe=small('^GSPC'), now=NOW, sleep=lambda s: None)
    assert report['ok'] and report['inserted'] == 6
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT tableoid::regclass::text, count(*) FROM series_archive GROUP BY 1 ORDER BY 1")
        assert [(n.split('.')[-1], c) for n, c in cur.fetchall()] == [
            ('series_archive_pre2000', 3), ('series_archive_y2000', 1), ('series_archive_y2025', 1), ('series_archive_y2026', 1)]
        cur.execute("SET TIME ZONE 'UTC'")                                         # PostgreSQL affiche les bornes dans le fuseau de la session
        cur.execute("SELECT pg_get_expr(c.relpartbound, c.oid) FROM pg_class c WHERE c.relname = 'series_archive_pre2000'")
        assert cur.fetchone()[0] == "FOR VALUES FROM (MINVALUE) TO ('2000-01-01 00:00:00+00')"
    finally:
        conn.close()
    again = prices.run(store, FakeProvider(data), universe=small('^GSPC'), now=NOW, sleep=lambda s: None)
    assert (again['inserted'], again['updated']) == (0, 0)                                  # rejouable : le passé est réécrit à l'identique
    rows = store.rows(prices.SOURCE, '^GSPC', limit=100)
    assert [r['ts'].astimezone(timezone.utc).strftime('%Y-%m-%d') for r in rows][:2] == ['1927-12-30', '1928-01-03']
    assert rows[0]['value']['close'] == 17.66 and rows[0]['granularity'] == 'day'
    assert store.latest_by_key(prices.SOURCE) == {'^GSPC': utc(2026, 1, 2)}


def test_pg_latest_by_key_gives_one_instant_per_series_of_the_source_only(pg):
    store, _ = pg
    store.upsert_many([Row(prices.SOURCE, 'A', utc(2026, 10, 1), 'day', {'close': 1.0}), Row(prices.SOURCE, 'A', utc(2026, 10, 5), 'day',
                                                                                          {'close': 2.0}),
                       Row(prices.SOURCE, 'B', utc(2026, 9, 1), 'day', {'close': 3.0}), Row('redis', 'A', utc(2026, 10, 9), 'instant', {})])
    assert store.latest_by_key(prices.SOURCE) == {'A': utc(2026, 10, 5), 'B': utc(2026, 9, 1)}
    assert store.latest_by_key('inconnue') == {}


def test_memory_store_latest_by_key_matches_the_postgres_contract():
    store = MemoryArchiveStore()
    store.upsert_many([Row(prices.SOURCE, 'A', utc(2026, 10, 1), 'day', {'close': 1.0}), Row(prices.SOURCE, 'A', utc(2026, 10, 5), 'day',
                                                                                          {'close': 2.0}),
                       Row(prices.SOURCE, 'B', utc(2026, 9, 1), 'day', {'close': 3.0}), Row('redis', 'A', utc(2026, 10, 9), 'instant', {})])
    assert store.latest_by_key(prices.SOURCE) == {'A': utc(2026, 10, 5), 'B': utc(2026, 9, 1)}
    assert store.latest_by_key('inconnue') == {}


# --- tâche Celery ------------------------------------------------------------------------------------------------------------

celery = pytest.importorskip('celery')


def test_the_prices_task_is_routed_and_scheduled_daily_with_a_full_resync_on_sundays():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes['geopol.archive.record_daily_prices'] == {'queue': 'slow'}     # plusieurs minutes : pas `data`
    daily = celery_app.conf.beat_schedule['archive-daily-prices']
    assert daily['task'] == 'geopol.archive.record_daily_prices' and daily['options']['queue'] == 'slow' and 'kwargs' not in daily
    assert (daily['schedule'].hour, daily['schedule'].minute) == ({0}, {50})
    weekly = celery_app.conf.beat_schedule['archive-daily-prices-full']
    assert weekly['task'] == 'geopol.archive.record_daily_prices' and weekly['kwargs'] == {'full': True}
    assert weekly['options']['queue'] == 'slow' and weekly['options']['expires'] == 14400 and daily['options']['expires'] == 14400
    assert (weekly['schedule'].hour, weekly['schedule'].minute, weekly['schedule'].day_of_week) == ({3}, {20}, {0})   # dimanche


def test_the_prices_task_reports_never_raises_and_does_not_present_a_failure_as_a_success(monkeypatch):
    from Flask.tasks import archive_tasks as t
    seen = []
    report = {'ok': True, 'error': None, 'inserted': 7, 'updated': 2, 'seconds': 3.0,
              'counts': {'ok': 90, 'no_data': 2, 'error': 0, 'skipped': 3}}

    def fake(full=False):
        seen.append(full)
        return report
    monkeypatch.setattr('Flask.modules.archive.prices.run_and_publish', fake)
    assert t.record_daily_prices.run() == {'success': True, 'error': None, 'inserted': 7, 'updated': 2}
    assert t.record_daily_prices.run(full=True)['success'] is True and seen == [False, True]
    monkeypatch.setattr('Flask.modules.archive.prices.run_and_publish', lambda full=False: dict(report, ok=False, error='arrêt : quota'))
    assert t.record_daily_prices.run() == {'success': False, 'error': 'arrêt : quota', 'inserted': 7, 'updated': 2}

    def boom(full=False):
        raise RuntimeError('base inaccessible')
    monkeypatch.setattr('Flask.modules.archive.prices.run_and_publish', boom)
    assert t.record_daily_prices.run() == {'success': False, 'error': 'base inaccessible'}


def test_the_quota_governor_gives_one_yfinance_token_per_call(monkeypatch):
    calls = []
    monkeypatch.setattr('Flask.modules.tradebot.quota_governor.may_call', lambda provider, critical=False: calls.append(provider) or True)
    assert prices._governor_allows() is True and calls == ['yfinance']


def test_the_time_limits_are_annotated_explicitly_and_match_the_task_decorators():
    """Le commentaire de `celery_app.py` impose des annotations explicites : le plafond global de 600 s pourrait écraser le décorateur."""
    from Flask.celery_app import celery_app
    from Flask.tasks import archive_tasks as t
    notes = celery_app.conf.task_annotations
    for task in (t.archive_volatile_series, t.record_daily_prices):
        assert notes[task.name] == {'time_limit': task.time_limit, 'soft_time_limit': task.soft_time_limit}
    assert notes['geopol.archive.record_daily_prices']['time_limit'] > 600 and notes['geopol.archive.archive_volatile_series']['time_limit'] > 600
    assert notes['geopol.archive.record_daily_prices']['soft_time_limit'] > prices.MAX_SECONDS            # le délai du passage tient dedans


def test_the_tasks_log_a_start_line_so_the_journal_tells_a_queued_task_from_a_skipped_one(monkeypatch, caplog):
    import logging
    from Flask.tasks import archive_tasks as t
    report = {'ok': True, 'error': None, 'inserted': 0, 'updated': 0, 'seconds': 0.1,
              'counts': {'ok': 0, 'no_data': 0, 'error': 0, 'skipped': 0}}
    monkeypatch.setattr('Flask.modules.archive.prices.run_and_publish', lambda full=False: report)
    with caplog.at_level(logging.INFO, logger='Flask.tasks.archive_tasks'):
        t.record_daily_prices.run(full=True)
    assert any(r.getMessage().startswith('[PRIX] démarrage') and 'complète' in r.getMessage() for r in caplog.records)
