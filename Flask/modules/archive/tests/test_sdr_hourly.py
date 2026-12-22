"""
Archive des agrégats horaires du SDR (`sdr_fft_activity` -> `sdr_fft_hourly`).

La table et les lignes viennent des VRAIS producteurs : `FFTActivityService._init_db` (DDL et migrations), `_save_fft_result` (voie
du service, station « none » quand rien n'a été capté) et `sdr_tasks._save_fft_result_to_db` (voie du scan Celery, une ligne par
station). Seuls les horodatages sont fixés après coup (le producteur écrit CURRENT_TIMESTAMP). Les valeurs attendues sont
recalculées ici avec `statistics`, indépendamment du SQL.
"""

import os
import sqlite3
import statistics
import uuid
from contextlib import closing
from datetime import datetime, timezone

import pytest

from pathlib import Path

from Flask.modules.archive import runner, sources as src
from Flask.modules.archive.store import MemoryArchiveStore

ROOT = Path(__file__).resolve().parents[4]
NOW = datetime(2026, 10, 8, 15, 0, tzinfo=timezone.utc)
FREQS = (2182.0, 8414.5)
STATIONS = ('Kiwi Gibraltar', 'Kiwi Singapour')


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


@pytest.fixture
def sdr(tmp_path, monkeypatch):
    """Une base SDR réelle (DDL du producteur) dans l'instance de test + les deux écrivains réels branchés dessus."""
    from Flask.sdr.services import fft_activity_service as service
    from Flask.tasks import sdr_tasks

    path = tmp_path / 'sdr.db'
    monkeypatch.setenv('GEOPOL_INSTANCE_DIR', str(tmp_path))
    monkeypatch.setattr(service.FFTActivityService, '_get_db_connection', lambda self: sqlite3.connect(path))
    monkeypatch.setattr(sdr_tasks, '_get_conn', lambda: sqlite3.connect(path))
    svc = service.FFTActivityService()

    class Handle:
        db = path

        def scan(self, when, freq, station, **fields):
            """Une ligne comme le scan Celery la produit, puis l'horodatage est fixé."""
            data = {'signal_count': 0, 'avg_power_db': -95.0, 'max_power_db': -80.0, 'activity_level': 'low', 'snr_db': 6.0,
                    'noise_floor_db': -101.0}
            data.update(fields)
            sdr_tasks._save_fft_result_to_db(freq, data, station)
            self._stamp(when)

        def unavailable(self, when, freq):
            """Une ligne comme le service la produit quand aucune station n'a répondu."""
            svc._save_fft_result(freq, {'signal_count': 0, 'avg_power_db': None, 'max_power_db': None, 'activity_level': 'none',
                                        'data_state': 'unavailable', 'source': 'none'})
            self._stamp(when)

        def stale(self, when, freq, station, **fields):
            """Une ligne « périmée » comme le service la produit : la dernière donnée réelle connue, rejouée telle quelle."""
            data = {'signal_count': 99, 'avg_power_db': -40.0, 'max_power_db': -20.0, 'activity_level': 'high',
                    'data_state': 'stale', 'source': station}
            data.update(fields)
            svc._save_fft_result(freq, data)
            self._stamp(when)

        def _stamp(self, when):
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('UPDATE sdr_fft_activity SET scan_time = ? WHERE id = (SELECT MAX(id) FROM sdr_fft_activity)',
                             (when.strftime('%Y-%m-%d %H:%M:%S'),))
                conn.commit()

        def rows(self, since=None):
            with closing(sqlite3.connect(path)) as conn:
                return list(src.sdr_fft_hourly_rows(conn, since))

    return Handle()


def by_key(rows):
    return {(r.key, r.ts): r for r in rows}


def test_the_real_producer_table_has_every_column_the_aggregate_reads(sdr):
    with closing(sqlite3.connect(sdr.db)) as conn:
        columns = {r[1] for r in conn.execute('PRAGMA table_info(sdr_fft_activity)')}
    assert {'frequency_khz', 'scan_time', 'signal_count', 'avg_power_db', 'max_power_db', 'activity_level', 'is_anomaly', 'source',
            'data_state', 'snr_db', 'noise_floor_db'} <= columns


def test_an_hour_is_aggregated_per_station_and_frequency_with_independent_oracles(sdr):
    powers = {(s, f): [-96.5 + i * 1.3 + (5 if s == STATIONS[1] else 0) + (f / 8000) for i in range(6)]
              for s in STATIONS for f in FREQS}
    signals = [0, 2, 1, 0, 4, 3]
    for i in range(6):                                                       # une heure complète : 6 passages de 10 minutes
        when = utc(2026, 10, 8, 10, i * 10 + 2)
        for s in STATIONS:
            for f in FREQS:
                p = powers[(s, f)][i]
                sdr.scan(when, f, s, signal_count=signals[i], avg_power_db=p, max_power_db=p + 9, snr_db=4 + i, noise_floor_db=-100 - i,
                         activity_level='high' if signals[i] >= 3 else ('none' if signals[i] == 0 else 'low'))
    rows = by_key(sdr.rows())
    assert len(rows) == 4
    for s in STATIONS:
        for f in FREQS:
            row = rows[(f'sdr_fft_hourly:{s}:{f:g}', utc(2026, 10, 8, 10))]
            assert row.source == 'sqlite:sdr_fft_hourly' and row.granularity == 'hour'
            p = powers[(s, f)]
            expected = {'n': 6, 'n_real': 6, 'signals': sum(signals), 'signals_max': 4,
                        'power_mean_db': round(statistics.fmean(p), 3), 'power_min_db': round(min(p), 3),
                        'power_max_db': round(max(p) + 9, 3), 'snr_mean_db': round(statistics.fmean(range(4, 10)), 3),
                        'noise_floor_mean_db': round(statistics.fmean(-100 - i for i in range(6)), 3), 'n_active': 4, 'n_anomaly': 0}
            assert row.value == pytest.approx(expected, abs=1e-9)


def test_hours_do_not_leak_into_each_other_and_the_rows_come_out_in_time_order(sdr):
    for hour, minute in ((9, 59), (10, 0), (10, 59), (11, 0), (13, 30)):
        sdr.scan(utc(2026, 10, 8, hour, minute), 2182.0, STATIONS[0], signal_count=hour)
    rows = sdr.rows()
    assert [(r.ts.hour, r.value['n']) for r in rows] == [(9, 1), (10, 2), (11, 1), (13, 1)]
    assert [r.ts for r in rows] == sorted(r.ts for r in rows)


def test_a_cycle_without_any_station_is_counted_but_carries_no_measure(sdr):
    sdr.unavailable(utc(2026, 10, 8, 10, 5), 2182.0)
    sdr.unavailable(utc(2026, 10, 8, 10, 15), 2182.0)
    sdr.scan(utc(2026, 10, 8, 10, 25), 2182.0, STATIONS[0], signal_count=2, avg_power_db=-90.0, max_power_db=-70.0)
    rows = by_key(sdr.rows())
    none = rows[('sdr_fft_hourly:none:2182', utc(2026, 10, 8, 10))].value
    assert none['n'] == 2 and none['n_real'] == 0 and none['signals'] == 0
    assert none['power_mean_db'] is None and none['power_max_db'] is None and none['snr_mean_db'] is None and none['n_active'] == 0
    real = rows[('sdr_fft_hourly:Kiwi Gibraltar:2182', utc(2026, 10, 8, 10))].value
    assert (real['n'], real['n_real'], real['signals'], real['power_mean_db']) == (1, 1, 2, -90.0)


def test_a_replayed_stale_row_never_counts_as_a_measurement(sdr):
    sdr.scan(utc(2026, 10, 8, 10, 5), 2182.0, STATIONS[0], signal_count=2, avg_power_db=-90.0, max_power_db=-70.0,
             activity_level='low', snr_db=5.0, noise_floor_db=-100.0)
    sdr.scan(utc(2026, 10, 8, 10, 15), 2182.0, STATIONS[0], signal_count=1, avg_power_db=-94.0, max_power_db=-72.0,
             activity_level='none', snr_db=7.0, noise_floor_db=-98.0)
    sdr.stale(utc(2026, 10, 8, 10, 25), 2182.0, STATIONS[0])                  # rejouée : 99 signaux, -40 dB, niveau « high »
    sdr.stale(utc(2026, 10, 8, 10, 35), 2182.0, STATIONS[0])
    conn = sqlite3.connect(sdr.db)
    with closing(conn):
        conn.execute("UPDATE sdr_fft_activity SET is_anomaly = 1 WHERE data_state = 'stale'")
        conn.commit()
    value = sdr.rows()[0].value
    assert (value['n'], value['n_real']) == (4, 2)
    assert (value['signals'], value['signals_max']) == (3, 2)
    assert (value['power_mean_db'], value['power_min_db'], value['power_max_db']) == (-92.0, -94.0, -70.0)
    assert (value['snr_mean_db'], value['noise_floor_mean_db']) == (6.0, -99.0)
    assert (value['n_active'], value['n_anomaly']) == (1, 0)


def test_a_row_whose_measures_are_missing_does_not_poison_the_averages(sdr):
    sdr.scan(utc(2026, 10, 8, 10, 5), 2182.0, STATIONS[0], avg_power_db=-90.0, max_power_db=-70.0, snr_db=None, noise_floor_db=None)
    sdr.scan(utc(2026, 10, 8, 10, 15), 2182.0, STATIONS[0], avg_power_db=-94.0, max_power_db=-72.0, snr_db=8.0, noise_floor_db=-99.0)
    value = sdr.rows()[0].value
    assert value['n_real'] == 2 and value['power_mean_db'] == -92.0 and value['snr_mean_db'] == 8.0
    assert value['noise_floor_mean_db'] == -99.0


def test_the_resume_point_is_aligned_on_the_hour_so_an_hour_is_never_computed_from_a_fragment(sdr):
    for minute in (5, 25, 45):
        sdr.scan(utc(2026, 10, 8, 10, minute), 2182.0, STATIONS[0])
    whole = sdr.rows()[0].value
    assert whole['n'] == 3
    midway = sdr.rows(since=utc(2026, 10, 8, 10, 30))                       # reprise au milieu de l'heure
    assert len(midway) == 1 and midway[0].value == whole                    # même agrégat, pas 1 relevé sur 3
    assert sdr.rows(since=utc(2026, 10, 8, 11, 0)) == []


def test_an_old_database_without_the_late_columns_still_archives(tmp_path, monkeypatch):
    monkeypatch.setenv('GEOPOL_INSTANCE_DIR', str(tmp_path))
    with closing(sqlite3.connect(tmp_path / 'sdr.db')) as conn:                # DDL d'origine, avant les migrations
        conn.execute("""CREATE TABLE sdr_fft_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, frequency_khz REAL NOT NULL,
            scan_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP, signal_count INTEGER, avg_power_db REAL, max_power_db REAL,
            activity_level TEXT, is_anomaly BOOLEAN DEFAULT 0, notes TEXT)""")
        conn.execute("INSERT INTO sdr_fft_activity (frequency_khz, scan_time, signal_count, avg_power_db, max_power_db, "
                     "activity_level, is_anomaly) VALUES (2182.0, '2026-10-08 10:05:00', 3, -90.0, -70.0, 'high', 1)")
        conn.commit()
        rows = list(src.sdr_fft_hourly_rows(conn, None))
    assert len(rows) == 1 and rows[0].key == 'sdr_fft_hourly:inconnue:2182'
    assert rows[0].value['n_real'] == 1 and rows[0].value['n_anomaly'] == 1 and rows[0].value['snr_mean_db'] is None


def test_anomalies_are_counted_and_inactive_levels_are_not_active(sdr):
    sdr.scan(utc(2026, 10, 8, 10, 5), 2182.0, STATIONS[0], activity_level='none')
    sdr.scan(utc(2026, 10, 8, 10, 15), 2182.0, STATIONS[0], activity_level='unknown')
    sdr.scan(utc(2026, 10, 8, 10, 25), 2182.0, STATIONS[0], activity_level='medium')
    with closing(sqlite3.connect(sdr.db)) as conn:
        conn.execute('UPDATE sdr_fft_activity SET is_anomaly = 1 WHERE id IN (2, 3)')
        conn.commit()
    value = sdr.rows()[0].value
    assert (value['n'], value['n_active'], value['n_anomaly']) == (3, 1, 2)


def test_station_names_are_tidied_and_keys_fit_the_column(sdr):
    sdr.scan(utc(2026, 10, 8, 10, 5), 2182.0, 'Kiwi\n  Gibraltar \t(UK)')
    sdr.scan(utc(2026, 10, 8, 10, 6), 2182.0, 'x' * 400)
    keys = sorted(r.key for r in sdr.rows())
    assert keys[0] == 'sdr_fft_hourly:Kiwi Gibraltar (UK):2182'
    assert keys[1] == 'sdr_fft_hourly:' + 'x' * src.STATION_MAX + ':2182' and all(len(k) <= 200 for k in keys)


def test_a_full_pass_then_a_late_scan_updates_only_the_current_hour(sdr):
    for hour in (8, 9, 10):
        for minute in (5, 25):
            sdr.scan(utc(2026, 10, 8, hour, minute), 2182.0, STATIONS[0], signal_count=1)
    store = MemoryArchiveStore()
    first = runner.archive_sqlite(store, (src.SQLITE_SERIES[2],), now=NOW)['sdr_fft_hourly']
    assert src.SQLITE_SERIES[2].label == 'sdr_fft_hourly'
    assert (first['points'], first['inserted'], first['resumed_from']) == (3, 3, None)
    again = runner.archive_sqlite(store, (src.SQLITE_SERIES[2],), now=NOW)['sdr_fft_hourly']
    assert (again['inserted'], again['updated'], again['unchanged']) == (0, 0, 3)           # la marge de 6 h relit les trois heures
    sdr.scan(utc(2026, 10, 8, 10, 45), 2182.0, STATIONS[0], signal_count=5)
    third = runner.archive_sqlite(store, (src.SQLITE_SERIES[2],), now=NOW)['sdr_fft_hourly']
    assert (third['inserted'], third['updated']) == (0, 1)
    rows = store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:Kiwi Gibraltar:2182')
    assert [r['value']['n'] for r in rows] == [2, 2, 3] and rows[-1]['value']['signals'] == 7


def test_the_archive_is_written_in_chunks_and_a_failure_in_the_middle_loses_nothing_on_resume(sdr, monkeypatch):
    for hour in range(0, 10):
        sdr.scan(utc(2026, 10, 8, hour, 5), 2182.0, STATIONS[0])
    store = MemoryArchiveStore()
    monkeypatch.setattr(runner, 'CHUNK_ROWS', 3)
    real_upsert, calls = store.upsert_many, []

    def flaky(rows):
        calls.append(len(rows))
        if len(calls) == 3:
            raise RuntimeError('connexion perdue')
        return real_upsert(rows)

    monkeypatch.setattr(store, 'upsert_many', flaky)
    broken = runner.archive_sqlite(store, (src.SQLITE_SERIES[2],), now=NOW)['sdr_fft_hourly']
    assert calls == [3, 3, 3] and broken['error'] and broken['inserted'] == 6          # deux morceaux écrits, le troisième perdu
    assert broken['points'] == 9                                                       # lignes lues avant l'échec, tous morceaux
    kept = [r['ts'].hour for r in store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:Kiwi Gibraltar:2182')]
    assert kept == [0, 1, 2, 3, 4, 5]                                                  # les plus anciens : la reprise ne saute rien
    monkeypatch.setattr(store, 'upsert_many', real_upsert)
    resumed = runner.archive_sqlite(store, (src.SQLITE_SERIES[2],), now=NOW)['sdr_fft_hourly']
    assert resumed['error'] is None and resumed['points'] == 10 and resumed['inserted'] == 4
    assert [r['ts'].hour for r in store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:Kiwi Gibraltar:2182')] \
        == list(range(10))


def test_chunks_cut_an_iterable_without_losing_or_reordering_anything():
    assert list(runner.chunks(iter(range(7)), 3)) == [[0, 1, 2], [3, 4, 5], [6]]
    assert list(runner.chunks([], 3)) == [] and list(runner.chunks(range(3), 3)) == [[0, 1, 2]]


def test_the_other_sqlite_series_also_come_out_in_date_order(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'omega.db')) as conn:
        conn.execute('CREATE TABLE omega_timeseries (metric_key TEXT NOT NULL, timestamp TEXT NOT NULL, value REAL NOT NULL)')
        conn.executemany('INSERT INTO omega_timeseries VALUES (?,?,?)', [('a', f'2026-10-0{d}T12:00:00', d) for d in (5, 1, 3, 2, 4)])
        assert [r.ts.day for r in src.omega_timeseries_rows(conn, None)] == [1, 2, 3, 4, 5]
    with closing(sqlite3.connect(tmp_path / 'sdr.db')) as conn:
        conn.execute('CREATE TABLE sdr_fft_daily (id INTEGER PRIMARY KEY, scan_date TEXT, frequency_khz REAL)')
        conn.executemany('INSERT INTO sdr_fft_daily (scan_date, frequency_khz) VALUES (?, 2182.0)', [(f'2026-10-0{d}',) for d in (4, 2, 3)])
        assert [r.ts.day for r in src.sdr_fft_daily_rows(conn, None)] == [2, 3, 4]


def test_simulated_rows_and_the_forbidden_frequency_are_never_archived(sdr):
    sdr.scan(utc(2026, 3, 1, 10, 5), 2182.0, 'simulation', signal_count=9)
    sdr.scan(utc(2026, 3, 1, 10, 15), 8414.0, 'simulation', signal_count=9)
    sdr.scan(utc(2026, 10, 8, 10, 5), 121500.0, STATIONS[0], signal_count=7)
    sdr.scan(utc(2026, 10, 8, 10, 15), 2182.0, STATIONS[0], signal_count=1)
    rows = sdr.rows()
    assert [r.key for r in rows] == ['sdr_fft_hourly:Kiwi Gibraltar:2182'] and rows[0].value['signals'] == 1


def test_the_old_version_rows_whose_station_was_lost_are_filed_under_unknown_and_merge_with_nothing_else(sdr):
    sdr.scan(utc(2026, 4, 1, 10, 5), 2182.0, 'real', signal_count=3, avg_power_db=-90.0)
    sdr.scan(utc(2026, 4, 1, 10, 15), 2182.0, 'real', signal_count=1, avg_power_db=-94.0)
    sdr.scan(utc(2026, 4, 1, 10, 25), 2182.0, STATIONS[0], signal_count=5, avg_power_db=-80.0)
    rows = by_key(sdr.rows())
    unknown = rows[('sdr_fft_hourly:inconnue:2182', utc(2026, 4, 1, 10))].value
    assert (unknown['n'], unknown['signals'], unknown['power_mean_db']) == (2, 4, -92.0)
    assert rows[('sdr_fft_hourly:Kiwi Gibraltar:2182', utc(2026, 4, 1, 10))].value['signals'] == 5


def test_the_excluded_frequencies_include_every_frequency_the_sdr_forbids():
    """Contrat avec le service SDR : une fréquence interdite à la surveillance n'entre jamais dans l'archive horaire."""
    import ast
    tree = ast.parse((ROOT / 'Flask/sdr/services/fft_activity_service.py').read_text(encoding='utf-8'))
    forbidden = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'FORBIDDEN_FREQUENCIES_KHZ':
            forbidden = {c.value for c in node.value.elts}
    assert forbidden and forbidden <= set(src.EXCLUDED_KHZ)
    assert src.EXCLUDED_SOURCES == ('simulation',) and src.LEGACY_STATION_SOURCES == ('real',)


def test_the_registry_lists_the_hourly_series_after_the_daily_one():
    labels = [s.label for s in src.SQLITE_SERIES]
    assert labels == ['omega_timeseries', 'sdr_fft_daily', 'sdr_fft_hourly']
    assert {s.filename for s in src.SQLITE_SERIES if s.label.startswith('sdr')} == {'sdr.db'}
    assert max(len(s.source) for s in src.SQLITE_SERIES) <= 40                          # colonne `source` VARCHAR(40)


# --- vrai PostgreSQL ---------------------------------------------------------------------------------------------------------

PG_URL = os.environ.get('ARCHIVE_TEST_DATABASE_URL')


@pytest.mark.skipif(not PG_URL, reason='ARCHIVE_TEST_DATABASE_URL absent')
def test_pg_hourly_series_in_a_session_that_is_not_in_utc(sdr):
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
        store = PgArchiveStore(connect=connect)
        for hour in (22, 23):                                                 # autour de minuit UTC et d'un changement d'année
            for minute in (5, 25):
                sdr.scan(utc(2026, 12, 31, hour, minute), 2182.0, STATIONS[0], signal_count=1)
        sdr.scan(utc(2027, 1, 1, 0, 5), 2182.0, STATIONS[0], signal_count=2)
        spec = src.SQLITE_SERIES[2]
        first = runner.archive_sqlite(store, (spec,), now=utc(2027, 1, 1, 6))['sdr_fft_hourly']
        assert (first['points'], first['inserted'], first['error']) == (3, 3, None)
        stored = store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:Kiwi Gibraltar:2182')
        assert [(r['ts'].astimezone(timezone.utc).strftime('%Y-%m-%d %H'), r['granularity'], r['value']['n']) for r in stored] == [
            ('2026-12-31 22', 'hour', 2), ('2026-12-31 23', 'hour', 2), ('2027-01-01 00', 'hour', 1)]
        sdr.scan(utc(2027, 1, 1, 0, 35), 2182.0, STATIONS[0], signal_count=2)
        second = runner.archive_sqlite(store, (spec,), now=utc(2027, 1, 1, 6))['sdr_fft_hourly']
        assert (second['inserted'], second['updated']) == (0, 1)
        assert store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:Kiwi Gibraltar:2182')[-1]['value']['signals'] == 4
    finally:
        admin.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
        admin.close()
