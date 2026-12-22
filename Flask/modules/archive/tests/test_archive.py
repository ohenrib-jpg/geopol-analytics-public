"""
Archive longue durée : lecture des séries volatiles (Redis, SQLite) et inscription idempotente dans `series_archive`.

Les formes de points ci-dessous sont celles que les producteurs écrivent (relevées dans leur code : `scheduled_tasks.py`,
`ais_transit.py`, `investo_tasks.py`, `energy_tasks.py`, `strategic_deps_tasks.py`, `refining_tasks.py`, `omega_memory.py`,
`sdr_tasks.py`), pas des extraits de production. Un test de contrat vérifie que chaque clé du registre est bien écrite par un
producteur du dépôt.

Sans PostgreSQL : MemoryArchiveStore. Avec ARCHIVE_TEST_DATABASE_URL (base jetable ; les objets sont créés dans un schéma
propre au test, supprimé à la fin) : le SQL réel, les partitions, la création concurrente.
"""

import fnmatch
import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from Flask.modules.archive import runner, sources as src, store as st
from Flask.modules.archive.store import MemoryArchiveStore, PgArchiveStore, Row

NOW = datetime(2026, 10, 8, 6, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[4]


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


class FakeRedis:
    """Les clés Redis contiennent du JSON texte, comme avec `redis_set` (decode_responses=True)."""

    def __init__(self, data=None):
        self.data = {k: v if isinstance(v, str) else json.dumps(v) for k, v in (data or {}).items()}

    def get(self, key):
        return self.data.get(key)

    def scan_iter(self, match=None, count=None):
        return iter([k for k in list(self.data) if fnmatch.fnmatch(k, match)])


CARRY = [{'date': '2026-10-06', 'score': 41.2, 'level': 'ELEVATED', 'signal_count': 3},
         {'date': '2026-10-07', 'score': 44.0, 'level': 'ELEVATED', 'signal_count': 4},
         {'date': '2026-10-08', 'score': 47.5, 'level': 'HIGH', 'signal_count': 5}]
TRANSIT = [{'schema': 2, 'timestamp': '2026-10-08T05:30:02.123456', 'passages': {'Ormuz': 61, 'Suez': 40},
            'total_vessels': 101, 'directional': {}, 'cargo_mix': {}},
           {'schema': 2, 'timestamp': '2026-10-08T06:00:03', 'passages': {'Ormuz': 58}, 'total_vessels': 58,
            'directional': {}, 'cargo_mix': {}}]
INVESTO = [{'avg_z': 1.234, 'ts': '2026-10-08T04:00:00.000001'}]
STRATEGIC = [{'date': '2026-10-07', 'scores': {'LITHIUM': 71.0}}, {'date': '2026-10-08', 'scores': {'LITHIUM': 72.5}}]
ESI = [{'date': '2026-10-08', 'scores': {'US': 62.1, 'FR': 55.0}, 'levels': {'US': 'moderate', 'FR': 'moderate'}}]
ICR_FR = [{'date': '2026-10-08', 'icr_index': 4.1, 'official_cpi': 2.2, 'divergence': 1.9, 'engel': 0.14, 'level': 'HIGH',
           'confidence': 0.7}]


def redis_with(**extra):
    data = {'economic:carry_trade:history': CARRY, 'lsi:transit:history': TRANSIT, 'investo:facteur_z:history': INVESTO,
            'energy:esi:history': ESI, 'economic:icr:FR:history': ICR_FR,
            # écrit par redis_set(key, json.dumps(liste)) : un texte JSON dans du JSON
            'strategic:deps:history': json.dumps(json.dumps(STRATEGIC))}
    data.update(extra)
    return FakeRedis(data)


# --- dates ------------------------------------------------------------------------------------------------------------------

def test_parse_ts_reads_dates_instants_and_epochs():
    assert runner.parse_ts('2026-10-08', NOW) == (utc(2026, 10, 8), 'day')
    assert runner.parse_ts('2026-10-08T05:30:02.123456', NOW) == (datetime(2026, 10, 8, 5, 30, 2, 123456, tzinfo=timezone.utc), 'instant')
    assert runner.parse_ts('2026-10-08T05:30:02Z', NOW)[0] == utc(2026, 10, 8, 5, 30, 2)
    assert runner.parse_ts('2026-10-08T07:30:02+02:00', NOW)[0] == utc(2026, 10, 8, 5, 30, 2)
    assert runner.parse_ts(1759900000, NOW)[0] == utc(2025, 10, 8, 5, 6, 40)


@pytest.mark.parametrize('bad', [None, True, False, '', ' ', 'abc', '2026-13-45', '2026-10-08T25:00:00', [], {}, 5, 1e12,
                                 float('nan'), '1970-01-01', '2099-01-01', 1000000000000000000])
def test_parse_ts_rejects_garbage_and_implausible_dates(bad):
    assert runner.parse_ts(bad, NOW) is None


@pytest.mark.parametrize('digits', ['1', '12', '123', '1234', '12345', '123456', '1234567', '123456789'])
def test_any_number_of_fraction_digits_is_read_the_same_on_every_python(digits):
    """Python 3.10 (CI) n'accepte que 3 ou 6 chiffres : l'analyse normalise."""
    parsed = runner.parse_ts(f'2026-10-08T05:30:02.{digits}Z', NOW)
    assert parsed is not None and parsed[0].replace(microsecond=0) == utc(2026, 10, 8, 5, 30, 2)
    assert parsed[0].microsecond == int((digits + '000000')[:6])


# --- extraction des points --------------------------------------------------------------------------------------------------

def test_points_use_the_first_date_field_present():
    rows, counts = runner.points_of([{'date': '2026-10-08', 'ts': '2026-10-01T00:00:00', 'v': 1},
                                     {'ts': '2026-10-02T03:00:00', 'v': 2}, {'timestamp': '2026-10-03T03:00:00', 'v': 3}],
                                    src.TS_FIELDS, 'k', NOW)
    assert [(r.ts, r.granularity, r.value['v']) for r in rows] == [
        (utc(2026, 10, 8), 'day', 1), (utc(2026, 10, 2, 3), 'instant', 2), (utc(2026, 10, 3, 3), 'instant', 3)]
    assert counts == {'points': 3, 'no_ts': 0, 'bad_ts': 0, 'not_a_point': 0}


def test_a_point_without_a_readable_date_is_counted_and_never_dated_now():
    rows, counts = runner.points_of([{'v': 1}, {'date': ''}, {'date': 'hier'}, {'date': '1970-01-01'}, 7, 'x',
                                     {'date': '2026-10-08', 'v': 2}], src.TS_FIELDS, 'k', NOW)
    assert [r.value['v'] for r in rows] == [2]
    assert counts == {'points': 5, 'no_ts': 2, 'bad_ts': 2, 'not_a_point': 2}


def test_a_value_that_is_not_a_list_is_an_error_not_an_empty_series():
    with pytest.raises(ValueError):
        runner.points_of({'date': '2026-10-08'}, src.TS_FIELDS, 'k', NOW)


@pytest.mark.parametrize('raw, expected', [
    ('2026-10-08T05:30:02.5Z', '2026-10-08T05:30:02.500000+00:00'),
    ('2026-10-08T05:30:02.12', '2026-10-08T05:30:02.120000'),
    ('2026-10-08T05:30:02.123456789+02:00', '2026-10-08T05:30:02.123456+02:00'),
    ('2026-10-08T05:30:02Z', '2026-10-08T05:30:02+00:00'),
    ('2026-10-08T05:30:02', '2026-10-08T05:30:02')])
def test_iso_text_is_normalised_for_python_3_10(raw, expected):
    """Testé sur le texte lui-même : Python 3.13 lit déjà n'importe quelle fraction, la CI en 3.10 non."""
    assert runner.normalise_iso(raw) == expected


def test_a_date_without_timezone_is_read_as_utc_whatever_the_machine_zone(monkeypatch):
    import time
    monkeypatch.setenv('TZ', 'Asia/Tokyo')
    time.tzset()
    try:
        assert runner.parse_ts('2026-10-08T05:30:02', NOW)[0] == utc(2026, 10, 8, 5, 30, 2)
        assert runner.parse_ts('2026-10-08T05:30:02+09:00', NOW)[0] == utc(2026, 10, 7, 20, 30, 2)
    finally:
        monkeypatch.undo()
        time.tzset()


def test_json_inside_json_is_decoded_once_more():
    assert runner.decode(json.dumps(json.dumps(STRATEGIC))) == STRATEGIC
    assert runner.decode(json.dumps(STRATEGIC)) == STRATEGIC
    with pytest.raises(ValueError):
        runner.decode(json.dumps('ce texte n est pas du JSON'))


# --- passage sur Redis ------------------------------------------------------------------------------------------------------

def run_redis(store, client, **kw):
    return runner.archive_redis(store, client, now=NOW, **kw)


def test_daily_history_is_archived_with_the_original_dates():
    store = MemoryArchiveStore()
    report = run_redis(store, redis_with())
    assert report['carry_trade']['inserted'] == 3 and report['carry_trade']['points'] == 3
    got = store.rows('redis', 'economic:carry_trade:history')
    assert [(g['ts'], g['granularity']) for g in got] == [(utc(2026, 10, 6), 'day'), (utc(2026, 10, 7), 'day'),
                                                          (utc(2026, 10, 8), 'day')]
    assert got[2]['value'] == CARRY[2]                                      # le point est conservé à l'identique


def test_intraday_points_keep_their_instant_and_the_whole_payload():
    store = MemoryArchiveStore()
    run_redis(store, redis_with())
    got = store.rows('redis', 'lsi:transit:history')
    assert [g['ts'] for g in got] == [datetime(2026, 10, 8, 5, 30, 2, 123456, tzinfo=timezone.utc), utc(2026, 10, 8, 6, 0, 3)]
    assert got[0]['value']['passages'] == {'Ormuz': 61, 'Suez': 40}
    assert store.rows('redis', 'investo:facteur_z:history')[0]['value'] == INVESTO[0]


def test_a_second_pass_changes_nothing():
    store, client = MemoryArchiveStore(), redis_with()
    first = run_redis(store, client)
    second = run_redis(store, client)
    assert sum(s['inserted'] for s in first.values()) == sum(s['points'] for s in first.values()) > 0
    assert sum(s['inserted'] + s['updated'] for s in second.values()) == 0
    assert sum(s['unchanged'] for s in second.values()) == sum(s['points'] for s in second.values())


def test_the_producer_rewriting_todays_point_updates_the_archive_with_the_last_value():
    store, client = MemoryArchiveStore(), redis_with()
    run_redis(store, client)
    later = [dict(p) for p in CARRY]
    later[2]['score'] = 52.0
    client.data['economic:carry_trade:history'] = json.dumps(later)
    report = run_redis(store, client)
    assert (report['carry_trade']['updated'], report['carry_trade']['inserted'], report['carry_trade']['unchanged']) == (1, 0, 2)
    assert store.rows('redis', 'economic:carry_trade:history')[2]['value']['score'] == 52.0


def test_points_the_producer_drops_or_lets_expire_stay_in_the_archive():
    """90 points au plus côté producteur, durée de vie de 7 jours : c'est exactement ce que l'archive doit retenir."""
    store, client = MemoryArchiveStore(), redis_with()
    run_redis(store, client)
    client.data['economic:carry_trade:history'] = json.dumps(CARRY[2:])         # les deux plus anciens ont été coupés
    run_redis(store, client)
    assert len(store.rows('redis', 'economic:carry_trade:history')) == 3
    del client.data['economic:carry_trade:history']                              # la clé a expiré
    report = run_redis(store, client)
    assert len(store.rows('redis', 'economic:carry_trade:history')) == 3
    assert report['carry_trade']['absent'] == ['economic:carry_trade:history'] and report['carry_trade']['errors'] == []


def test_a_wildcard_series_covers_every_country_found():
    store, client = MemoryArchiveStore(), redis_with(**{'economic:icr:DE:history': [dict(ICR_FR[0], icr_index=3.3)],
                                                        'economic:icr:history_unrelated': [{'date': '2026-10-08'}]})
    report = run_redis(store, client)
    assert report['icr']['keys'] == 2 and report['icr']['inserted'] == 2
    assert store.rows('redis', 'economic:icr:DE:history')[0]['value']['icr_index'] == 3.3
    assert store.rows('redis', 'economic:icr:history_unrelated') == []


def test_a_wildcard_series_with_no_key_is_reported_absent_not_failed():
    report = run_redis(MemoryArchiveStore(), FakeRedis())
    assert report['icr']['absent'] == ['economic:icr:*:history'] and report['icr']['errors'] == []


def test_a_broken_key_is_counted_and_the_others_are_still_archived():
    store = MemoryArchiveStore()
    client = redis_with(**{'economic:cascade_index:history': '{pas du json', 'economic:breadth:history': {'date': '2026-10-08'}})
    report = run_redis(store, client)
    assert len(report['cascade_index']['errors']) == 1 and 'cascade_index' in report['cascade_index']['errors'][0]
    assert len(report['breadth']['errors']) == 1                                  # un dictionnaire n'est pas une série
    assert report['carry_trade']['inserted'] == 3 and report['lsi_transit']['inserted'] == 2
    assert store.rows('redis', 'economic:cascade_index:history') == []


def test_a_store_failure_on_one_key_does_not_stop_the_others():
    class Flaky(MemoryArchiveStore):
        def upsert_many(self, rows):
            rows = list(rows)
            if rows and rows[0].key == 'economic:carry_trade:history':
                raise RuntimeError('connexion perdue')
            return super().upsert_many(rows)
    store = Flaky()
    report = run_redis(store, redis_with())
    assert 'connexion perdue' in report['carry_trade']['errors'][0]
    assert report['lsi_transit']['inserted'] == 2 and report['energy_esi']['inserted'] == 1


def test_strategic_deps_written_as_json_text_is_archived():
    store = MemoryArchiveStore()
    report = run_redis(store, redis_with())
    assert report['strategic_deps']['inserted'] == 2 and report['strategic_deps']['errors'] == []
    assert store.rows('redis', 'strategic:deps:history')[1]['value']['scores'] == {'LITHIUM': 72.5}


def test_redis_down_fails_the_pass_and_writes_nothing():
    store = MemoryArchiveStore()
    report = runner.run(store, None, sqlite_series=(), now=NOW)
    assert report['ok'] is False and report['error'] == 'redis_indisponible' and store.data == {}


def test_a_redis_exception_on_a_key_is_an_error_of_that_key():
    class Broken(FakeRedis):
        def get(self, key):
            if key == 'port:occupancy:history':
                raise ConnectionError('Redis ne répond plus')
            return super().get(key)
    report = run_redis(MemoryArchiveStore(), Broken(redis_with().data))
    assert 'Redis ne répond plus' in report['port_occupancy']['errors'][0] and report['carry_trade']['inserted'] == 3


# --- registre ---------------------------------------------------------------------------------------------------------------

def test_registry_labels_and_keys_are_unique_and_patterns_valid():
    labels = [s.label for s in src.REDIS_SERIES] + [s.label for s in src.SQLITE_SERIES]
    keys = [s.key for s in src.REDIS_SERIES]
    assert len(labels) == len(set(labels)) and len(keys) == len(set(keys))
    assert all(s.key.count('*') <= 1 and ' ' not in s.key for s in src.REDIS_SERIES)
    assert all(s.ts_fields for s in src.REDIS_SERIES)


PRODUCER_EXCEPTIONS = {   # clés construites par concaténation : les deux morceaux doivent exister dans le fichier indiqué
    'strategic:deps:history': ('Flask/tasks/strategic_deps_tasks.py',
                               ["REDIS_KEY_PREFIX = 'strategic:deps'", "HISTORY_KEY = f'{REDIS_KEY_PREFIX}:history'"]),
}


def test_every_registered_key_is_written_by_a_producer_in_the_repository():
    """Si un producteur renomme sa clé, l'archive ne lirait plus rien sans bruit : ce test casse à la place."""
    texts = {p: p.read_text(encoding='utf-8', errors='ignore') for p in (ROOT / 'Flask').rglob('*.py')
             if 'modules/archive' not in str(p) and '/tests/' not in str(p)}
    missing = []
    for spec in src.REDIS_SERIES:
        if spec.key in PRODUCER_EXCEPTIONS:
            path, needles = PRODUCER_EXCEPTIONS[spec.key]
            text = (ROOT / path).read_text(encoding='utf-8')
            if not all(n in text for n in needles):
                missing.append(spec.key)
            continue
        pattern = re.compile(re.escape(spec.key).replace(r'\*', r'[^\'"]*'))
        if not any(pattern.search(t) for t in texts.values()):
            missing.append(spec.key)
    assert missing == []


# --- SQLite -----------------------------------------------------------------------------------------------------------------

def make_omega(path, rows):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE omega_timeseries (metric_key TEXT NOT NULL, timestamp TEXT NOT NULL, value REAL NOT NULL,
                                       PRIMARY KEY (metric_key, timestamp));""")
    conn.executemany('INSERT INTO omega_timeseries VALUES (?,?,?)', rows)
    conn.commit()
    conn.close()


def make_sdr(path, rows):
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE sdr_fft_daily (id INTEGER PRIMARY KEY AUTOINCREMENT, scan_date TEXT NOT NULL,
        frequency_khz REAL NOT NULL, freq_name TEXT, freq_category TEXT, total_signals INTEGER DEFAULT 0,
        scan_count INTEGER DEFAULT 0, anomaly_count INTEGER DEFAULT 0, max_anomaly_lvl TEXT, first_anomaly_ts TEXT,
        last_anomaly_ts TEXT, max_ratio REAL DEFAULT 0.0, max_power_delta REAL DEFAULT 0.0, station_ids TEXT DEFAULT '[]',
        best_lat REAL, best_lon REAL, best_region TEXT, best_conf_km REAL, UNIQUE(scan_date, frequency_khz))""")
    conn.executemany('INSERT INTO sdr_fft_daily (scan_date, frequency_khz, freq_name, freq_category, total_signals, scan_count) '
                     'VALUES (?,?,?,?,?,?)', rows)
    conn.commit()
    conn.close()


@pytest.fixture
def instance(tmp_path, monkeypatch):
    monkeypatch.setenv('GEOPOL_INSTANCE_DIR', str(tmp_path))
    # Seul le dossier du test : un instance/omega.db de la machine (développement, serveur) ne doit rien changer au résultat
    monkeypatch.setattr(src, 'instance_dirs', lambda: [tmp_path])
    return tmp_path


def run_sqlite(store, series=src.SQLITE_SERIES):
    return runner.archive_sqlite(store, series, now=NOW)


def test_omega_points_are_copied_and_survive_the_seven_day_purge(instance):
    make_omega(instance / 'omega.db', [('vix', '2026-10-01T12:00:00.000001', 18.5), ('vix', '2026-10-07T12:00:00.000001', 21.0),
                                       ('brent', '2026-10-07T12:00:00.000001', 88.4)])
    store = MemoryArchiveStore()
    first = run_sqlite(store)['omega_timeseries']
    assert (first['inserted'], first['resumed_from']) == (3, None)
    conn = sqlite3.connect(instance / 'omega.db')                                  # OMEGA purge au-delà de 7 jours
    conn.execute("DELETE FROM omega_timeseries WHERE timestamp < '2026-10-05'")
    conn.execute("INSERT INTO omega_timeseries VALUES ('vix', '2026-10-08T05:00:00.000001', 22.5)")
    conn.commit()
    conn.close()
    second = run_sqlite(store)['omega_timeseries']
    assert second['inserted'] == 1 and second['resumed_from'] is not None
    vix = store.rows('sqlite:omega_timeseries', 'omega_timeseries:vix')
    assert [(r['ts'].day, r['value']) for r in vix] == [(1, {'v': 18.5}), (7, {'v': 21.0}), (8, {'v': 22.5})]


def test_the_resume_point_goes_back_by_the_margin_so_a_late_point_is_not_lost(instance):
    make_omega(instance / 'omega.db', [('vix', '2026-10-08T05:00:00.000001', 22.5)])
    store = MemoryArchiveStore()
    run_sqlite(store)
    conn = sqlite3.connect(instance / 'omega.db')                                  # écrit après coup, avec un horodatage plus ancien
    conn.execute("INSERT INTO omega_timeseries VALUES ('brent', '2026-10-08T02:00:00.000001', 90.0)")
    conn.commit()
    conn.close()
    assert run_sqlite(store)['omega_timeseries']['inserted'] == 1


def test_sdr_daily_row_is_updated_through_the_day_and_keyed_by_frequency(instance):
    make_sdr(instance / 'sdr.db', [('2026-10-07', 2182.0, 'Détresse MF', 'marine', 14, 140),
                                   ('2026-10-08', 2182.0, 'Détresse MF', 'marine', 3, 30),
                                   ('2026-10-08', 8414.5, 'DSC HF', 'marine', 1, 30)])
    store = MemoryArchiveStore()
    first = run_sqlite(store)['sdr_fft_daily']
    assert first['inserted'] == 3
    conn = sqlite3.connect(instance / 'sdr.db')
    conn.execute("UPDATE sdr_fft_daily SET total_signals = 9, scan_count = 90 WHERE scan_date = '2026-10-08' AND frequency_khz = 2182.0")
    conn.commit()
    conn.close()
    second = run_sqlite(store)['sdr_fft_daily']
    assert (second['updated'], second['inserted']) == (1, 0)
    rows = store.rows('sqlite:sdr_fft_daily', 'sdr_fft_daily:2182')
    assert [(r['ts'], r['granularity']) for r in rows] == [(utc(2026, 10, 7), 'day'), (utc(2026, 10, 8), 'day')]
    assert rows[1]['value']['total_signals'] == 9 and 'id' not in rows[1]['value']
    assert store.rows('sqlite:sdr_fft_daily', 'sdr_fft_daily:8414.5')[0]['value']['freq_name'] == 'DSC HF'


def test_a_wal_database_with_an_open_writer_is_read_including_rows_not_yet_checkpointed(instance):
    """`sdr.db` est en mode WAL (`PRAGMA journal_mode=WAL` dans sdr_tasks) et une tâche l'écrit pendant que l'archiveur lit."""
    writer = sqlite3.connect(instance / 'sdr.db')
    writer.execute('PRAGMA journal_mode=WAL')
    writer.execute('PRAGMA wal_autocheckpoint=0')
    writer.execute("""CREATE TABLE sdr_fft_daily (id INTEGER PRIMARY KEY AUTOINCREMENT, scan_date TEXT NOT NULL,
        frequency_khz REAL NOT NULL, freq_name TEXT, total_signals INTEGER DEFAULT 0, UNIQUE(scan_date, frequency_khz))""")
    writer.execute("INSERT INTO sdr_fft_daily (scan_date, frequency_khz, freq_name, total_signals) VALUES ('2026-10-08', 2182.0, 'x', 4)")
    writer.commit()
    try:
        assert (instance / 'sdr.db-wal').exists() and (instance / 'sdr.db-wal').stat().st_size > 0   # lignes seulement dans le WAL
        store = MemoryArchiveStore()
        report = run_sqlite(store)['sdr_fft_daily']
        assert report['error'] is None and report['inserted'] == 1
        writer.execute("INSERT INTO sdr_fft_daily (scan_date, frequency_khz, freq_name, total_signals) VALUES ('2026-10-08', 8414.5, 'y', 1)")
        writer.commit()
        assert run_sqlite(store)['sdr_fft_daily']['inserted'] == 1
        assert writer.execute('SELECT count(*) FROM sdr_fft_daily').fetchone()[0] == 2        # l'écrivain n'a rien perdu
    finally:
        writer.close()


def test_source_databases_are_opened_read_only(instance):
    make_omega(instance / 'omega.db', [('vix', '2026-10-08T05:00:00.000001', 22.5)])
    conn = runner.open_readonly(instance / 'omega.db')
    try:
        assert conn.execute('SELECT count(*) FROM omega_timeseries').fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            conn.execute("INSERT INTO omega_timeseries VALUES ('x', '2026-10-08T06:00:00', 1.0)")
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            conn.execute('DELETE FROM omega_timeseries')
    finally:
        conn.close()


def test_a_missing_database_is_absent_not_failed(instance):
    report = run_sqlite(MemoryArchiveStore())
    assert report['omega_timeseries']['absent'] is True and report['omega_timeseries']['error'] is None


def test_a_corrupt_database_is_the_error_of_that_source_only(instance):
    (instance / 'omega.db').write_bytes(b'ceci n est pas une base SQLite' * 50)
    make_sdr(instance / 'sdr.db', [('2026-10-08', 2182.0, 'x', 'marine', 1, 1)])
    report = run_sqlite(MemoryArchiveStore())
    assert report['omega_timeseries']['error'] and report['sdr_fft_daily']['inserted'] == 1


def test_a_database_without_the_table_is_reported_without_crashing(instance):
    sqlite3.connect(instance / 'omega.db').close()
    report = run_sqlite(MemoryArchiveStore())
    assert 'no such table' in report['omega_timeseries']['error']


def test_the_source_databases_are_never_modified(instance):
    make_omega(instance / 'omega.db', [('vix', '2026-10-08T05:00:00.000001', 22.5)])
    before = (instance / 'omega.db').read_bytes()
    run_sqlite(MemoryArchiveStore())
    assert (instance / 'omega.db').read_bytes() == before
    assert not list(instance.glob('omega.db-*'))                                    # ni journal ni WAL créés


def test_a_full_pass_reports_the_errors_and_the_archive_totals(instance):
    store = MemoryArchiveStore()
    make_sdr(instance / 'sdr.db', [('2026-10-08', 2182.0, 'x', 'marine', 1, 1)])
    report = runner.run(store, redis_with(**{'economic:breadth:history': '{pas du json'}), now=NOW)
    assert report['ok'] is False and 'economic:breadth:history' in report['errors'][0]
    assert report['new_points'] == sum(s['inserted'] for s in report['redis'].values()) + 1
    assert report['archive']['redis']['points'] > 0 and report['archive']['sqlite:sdr_fft_daily']['points'] == 1


def test_a_clean_pass_is_ok(instance):
    report = runner.run(MemoryArchiveStore(), redis_with(), now=NOW)
    assert report['ok'] is True and report['error'] is None and report['errors'] == []


def test_run_and_publish_posts_the_report_with_a_three_day_ttl(instance):
    sent = {}
    report = runner.run_and_publish(MemoryArchiveStore(), redis_with(), sink=lambda k, v, ttl: sent.update(k=k, v=v, ttl=ttl),
                                    now=NOW)
    assert sent['k'] == 'archive:status' and sent['ttl'] == 3 * 86400 and sent['v'] is report


def test_a_publishing_failure_never_hides_the_report(instance):
    def boom(*a):
        raise RuntimeError('Redis indisponible')
    assert runner.run_and_publish(MemoryArchiveStore(), redis_with(), sink=boom, now=NOW)['ok'] is True


# --- valeurs et lots --------------------------------------------------------------------------------------------------------

def test_values_are_made_acceptable_for_jsonb():
    cleaned = st.clean({'a': float('nan'), 'b': [float('inf'), -float('inf'), 1.5], 'c\x00': 'x\x00y', 3: {'d': None}})
    assert cleaned == {'a': None, 'b': [None, None, 1.5], 'c': 'xy', '3': {'d': None}}
    assert json.loads(st.dump({'a': float('nan'), 'when': utc(2026, 10, 8)}))['a'] is None


def test_duplicates_in_one_batch_keep_the_last_point():
    a = Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 1})
    b = Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 2})
    assert st.dedupe([a, b]) == [b]
    store = MemoryArchiveStore()
    assert store.upsert_many([a, b]) == {'inserted': 1, 'updated': 0, 'unchanged': 0}
    assert store.rows('redis', 'k')[0]['value'] == {'v': 2}


def test_a_duplicated_date_in_a_producer_list_does_not_break_the_pass():
    store = MemoryArchiveStore()
    client = redis_with(**{'economic:carry_trade:history': CARRY + [dict(CARRY[2], score=99.0)]})
    report = run_redis(store, client)
    assert report['carry_trade']['errors'] == [] and len(store.rows('redis', 'economic:carry_trade:history')) == 3


def test_year_bounds():
    assert st.check_year(2026, NOW) and st.check_year(2027, NOW) and not st.check_year(2028, NOW) and not st.check_year(1999, NOW)


# --- tâche Celery -----------------------------------------------------------------------------------------------------------

celery = pytest.importorskip('celery')


def test_archive_task_is_routed_and_scheduled_four_times_a_day():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes['geopol.archive.archive_volatile_series'] == {'queue': 'data'}
    import inspect
    from Flask import celery_app as module
    source = inspect.getsource(module)
    assert "'archive-volatile-series'" in source and "'hour': '1,7,13,19', 'minute': 25" in source
    assert 'import Flask.tasks.archive_tasks' in source


def test_archive_task_logs_a_start_line(monkeypatch, caplog):
    import logging
    from Flask.tasks import archive_tasks as t
    report = {'ok': True, 'error': None, 'new_points': 0, 'redis': {}, 'sqlite': {}, 'seconds': 0.1}
    monkeypatch.setattr('Flask.modules.archive.runner.run_and_publish', lambda: report)
    with caplog.at_level(logging.INFO, logger='Flask.tasks.archive_tasks'):
        t.archive_volatile_series.run()
    assert [r.getMessage() for r in caplog.records][0] == '[ARCHIVE] démarrage'


def test_archive_task_reports_and_never_raises(monkeypatch):
    from Flask.tasks import archive_tasks as t
    report = {'ok': True, 'error': None, 'new_points': 5, 'redis': {'a': {'absent': []}}, 'sqlite': {}, 'seconds': 1.0}
    monkeypatch.setattr('Flask.modules.archive.runner.run_and_publish', lambda: report)
    assert t.archive_volatile_series.run() == {'success': True, 'error': None, 'new_points': 5}

    def boom():
        raise RuntimeError('base inaccessible')
    monkeypatch.setattr('Flask.modules.archive.runner.run_and_publish', boom)
    assert t.archive_volatile_series.run() == {'success': False, 'error': 'base inaccessible'}


def test_archive_task_does_not_present_a_failed_pass_as_a_success(monkeypatch):
    from Flask.tasks import archive_tasks as t
    report = {'ok': False, 'error': '1 source(s) en erreur : x', 'new_points': 0, 'redis': {}, 'sqlite': {}, 'seconds': 1.0}
    monkeypatch.setattr('Flask.modules.archive.runner.run_and_publish', lambda: report)
    assert t.archive_volatile_series.run() == {'success': False, 'error': '1 source(s) en erreur : x', 'new_points': 0}


@pytest.mark.parametrize('first', ['Flask.tasks.archive_tasks', 'Flask.tasks.scheduled_tasks', 'Flask.celery_app'])
def test_task_modules_import_in_any_order(first):
    import subprocess
    import sys
    done = subprocess.run([sys.executable, '-c', f'import {first}; print("ok")'], cwd=str(ROOT), capture_output=True, text=True,
                          timeout=180)
    assert done.returncode == 0 and done.stdout.strip().endswith('ok'), done.stderr[-600:]


# --- PostgreSQL réel --------------------------------------------------------------------------------------------------------

PG_URL = os.environ.get('ARCHIVE_TEST_DATABASE_URL')
pg = pytest.mark.skipif(not PG_URL, reason='nécessite PostgreSQL (ARCHIVE_TEST_DATABASE_URL)')


@pytest.fixture
def pgstore():
    import psycopg2
    schema = 'archive_test_' + uuid.uuid4().hex[:8]
    admin = psycopg2.connect(PG_URL)
    admin.autocommit = True
    admin.cursor().execute(f'CREATE SCHEMA {schema}')

    def connect():
        conn = psycopg2.connect(PG_URL)
        conn.cursor().execute(f'SET search_path TO {schema}')
        conn.commit()
        return conn
    try:
        yield PgArchiveStore(connect=connect), connect
    finally:
        admin.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
        admin.close()


@pytest.fixture(params=['UTC', 'Europe/Paris', 'Pacific/Auckland'])
def pgstore_tz(request):
    """Même base, mais la session PostgreSQL est dans un autre fuseau (le serveur de production est en Europe/Paris)."""
    import psycopg2
    schema = 'archive_test_' + uuid.uuid4().hex[:8]
    admin = psycopg2.connect(PG_URL)
    admin.autocommit = True
    admin.cursor().execute(f'CREATE SCHEMA {schema}')

    def connect():
        conn = psycopg2.connect(PG_URL)
        conn.cursor().execute(f"SET search_path TO {schema}; SET TIME ZONE '{request.param}'")
        conn.commit()
        return conn
    try:
        yield PgArchiveStore(connect=connect), connect
    finally:
        admin.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
        admin.close()


def partition_of(connect, key):
    """{ts UTC: nom de la partition} pour une clé."""
    rows = pg_rows(connect, "SELECT ts AT TIME ZONE 'UTC', tableoid::regclass::text FROM series_archive WHERE key = %s", (key,))
    return {ts.replace(tzinfo=timezone.utc): name.split('.')[-1] for ts, name in rows}


def bounds_of(connect):
    rows = pg_rows(connect, "SET LOCAL TIME ZONE 'UTC'; SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) FROM pg_inherits i "
                            "JOIN pg_class c ON c.oid = i.inhrelid WHERE i.inhparent = to_regclass('series_archive')")
    return dict(rows)


def pg_rows(connect, sql, params=()):
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        conn.close()


@pg
def test_pg_upsert_counts_inserted_updated_unchanged(pgstore):
    store, _ = pgstore
    rows = [Row('redis', 'k', utc(2026, 10, d), 'day', {'v': d}) for d in (6, 7, 8)]
    assert store.upsert_many(rows) == {'inserted': 3, 'updated': 0, 'unchanged': 0}
    assert store.upsert_many(rows) == {'inserted': 0, 'updated': 0, 'unchanged': 3}
    rows[2] = Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 80})
    rows.append(Row('redis', 'k', utc(2026, 10, 9), 'day', {'v': 9}))
    assert store.upsert_many(rows) == {'inserted': 1, 'updated': 1, 'unchanged': 2}
    assert [r['value']['v'] for r in store.rows('redis', 'k')] == [6, 7, 80, 9]


@pg
def test_pg_points_around_new_year_are_filed_by_utc_year_whatever_the_session_timezone(pgstore_tz, caplog):
    """Défaut de la première version : les bornes '2026-01-01' étaient lues dans le fuseau de la session ; en Europe/Paris, un
    point du 31 décembre 2026 à 23 h 30 UTC n'avait aucune partition (« no partition of relation found »)."""
    store, connect = pgstore_tz
    edge = [utc(2025, 12, 31, 23, 30), utc(2026, 1, 1, 0, 0), utc(2026, 1, 1, 0, 30), utc(2026, 12, 31, 23, 30),
            utc(2027, 1, 1, 0, 0), utc(2027, 1, 1, 0, 30)]
    for ts in edge:                                                     # un point par appel : aucune partition voisine ne dépanne
        store.upsert_many([Row('redis', 'edge', ts, 'instant', {'v': ts.isoformat()})])
    assert partition_of(connect, 'edge') == {
        utc(2025, 12, 31, 23, 30): 'series_archive_y2025', utc(2026, 1, 1, 0, 0): 'series_archive_y2026',
        utc(2026, 1, 1, 0, 30): 'series_archive_y2026', utc(2026, 12, 31, 23, 30): 'series_archive_y2026',
        utc(2027, 1, 1, 0, 0): 'series_archive_y2027', utc(2027, 1, 1, 0, 30): 'series_archive_y2027'}
    assert {name: bound for name, bound in bounds_of(connect).items()} == {
        f'series_archive_y{y}': f"FOR VALUES FROM ('{y}-01-01 00:00:00+00') TO ('{y + 1}-01-01 00:00:00+00')"
        for y in (2025, 2026, 2027)}
    assert store.upsert_many([Row('redis', 'edge', edge[3], 'instant', {'v': edge[3].isoformat()})])['unchanged'] == 1
    # des partitions correctes ne sont jamais « réparées » : la lecture de leurs bornes ne dépend pas du fuseau de la session
    assert not [r for r in caplog.records if 'refaites' in r.getMessage()]


def run_repair(store, connect):
    """La réparation seule, dans une transaction qu'on annule et qu'on ferme toujours (un verrou resté ouvert bloquerait la
    suppression du schéma de test)."""
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SET LOCAL TIME ZONE 'UTC'")
        return store.repair_partitions(cur)
    finally:
        conn.rollback()
        conn.close()


def make_v1_partitions(connect, rows, years=(2025, 2026, 2027)):
    """Reproduit l'état de la production : partitions créées par la première version, bornes lues dans le fuseau de la
    session (Europe/Paris), puis des lignes réelles dedans."""
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SET TIME ZONE 'Europe/Paris'")
        for year in years:
            cur.execute(f"CREATE TABLE series_archive_y{year} PARTITION OF series_archive "
                        f"FOR VALUES FROM ('{year}-01-01') TO ('{year + 1}-01-01')")
        for key, ts, value in rows:
            cur.execute("INSERT INTO series_archive (source, key, ts, granularity, value) VALUES ('redis', %s, %s, 'instant', %s::jsonb)",
                        (key, ts, json.dumps(value)))
        conn.commit()
    finally:
        conn.close()


@pg
def test_pg_partitions_created_with_local_time_bounds_are_rebuilt_without_losing_a_row(pgstore):
    store, connect = pgstore
    store.ensure()
    rows = [('a', utc(2025, 12, 31, 23, 30), {'v': 1}),      # année 2026 en heure de Paris, 2025 en UTC
            ('a', utc(2026, 3, 1, 12, 0), {'v': 2}),
            ('a', utc(2026, 12, 31, 23, 30), {'v': 3}),      # année 2027 en heure de Paris, 2026 en UTC
            ('b', utc(2026, 7, 1, 0, 0), {'v': 4})]
    make_v1_partitions(connect, rows)
    assert partition_of(connect, 'a')[utc(2025, 12, 31, 23, 30)] == 'series_archive_y2026'    # l'état fautif, vérifié
    before = pg_rows(connect, "SELECT key, ts, value, first_archived_at, archived_at FROM series_archive ORDER BY key, ts")
    assert store.upsert_many([Row('redis', 'a', utc(2026, 4, 1), 'day', {'v': 5})]) == {'inserted': 1, 'updated': 0, 'unchanged': 0}
    after = pg_rows(connect, "SELECT key, ts, value, first_archived_at, archived_at FROM series_archive "
                             "WHERE NOT (key = 'a' AND ts = %s) ORDER BY key, ts", (utc(2026, 4, 1),))
    assert after == before                                             # aucune ligne perdue ni modifiée, horodatages d'archivage compris
    assert partition_of(connect, 'a')[utc(2025, 12, 31, 23, 30)] == 'series_archive_y2025'
    assert partition_of(connect, 'a')[utc(2026, 12, 31, 23, 30)] == 'series_archive_y2026'
    assert bounds_of(connect) == {f'series_archive_y{y}': f"FOR VALUES FROM ('{y}-01-01 00:00:00+00') TO ('{y + 1}-01-01 00:00:00+00')"
                                  for y in (2025, 2026, 2027)}
    assert not pg_rows(connect, "SELECT 1 FROM pg_tables WHERE tablename LIKE %s AND schemaname = current_schema", ('%\\_old',))
    assert run_repair(store, connect) == []                               # rien à refaire au passage suivant


def test_partition_bounds_name_their_timezone():
    assert st.partition_bound(2026) == "FOR VALUES FROM ('2026-01-01 00:00:00+00') TO ('2027-01-01 00:00:00+00')"
    assert st.partition_name(2026) == 'series_archive_y2026'


@pg
def test_pg_rows_moved_by_the_repair_get_the_partition_of_their_own_utc_year(pgstore):
    """La seule partition fautive est celle de 2026 (heure de Paris) ; ses lignes du 31 décembre 2025 à 23 h 30 UTC et du
    31 décembre 2026 à 23 h 30 UTC relèvent de 2025 et de 2026 en UTC : la partition 2025 n'existe pas encore."""
    store, connect = pgstore
    store.ensure()
    make_v1_partitions(connect, [('a', utc(2025, 12, 31, 23, 30), {'v': 1}), ('a', utc(2026, 5, 1), {'v': 2})], years=(2026,))
    store.upsert_many([Row('redis', 'z', utc(2026, 6, 1), 'day', {'v': 0})])
    assert partition_of(connect, 'a') == {utc(2025, 12, 31, 23, 30): 'series_archive_y2025', utc(2026, 5, 1): 'series_archive_y2026'}


@pg
def test_pg_a_forgotten_reading_session_makes_the_repair_fail_fast_and_the_next_pass_succeeds(pgstore):
    """Une session de lecture restée ouverte (psql oublié) bloque DETACH PARTITION : sans délai, la tâche attendrait jusqu'à
    sa limite de temps en tenant le verrou consultatif. Avec lock_timeout, la passe échoue vite, rien n'est modifié, et la
    suivante répare dès que la session est fermée."""
    import time
    import psycopg2
    store, connect = pgstore
    store.ensure()
    store.LOCK_TIMEOUT = '1s'
    make_v1_partitions(connect, [('a', utc(2026, 5, 1), {'v': 1})], years=(2026,))
    reader = connect()
    try:
        reader.cursor().execute('SELECT count(*) FROM series_archive')                  # transaction de lecture laissée ouverte
        started = time.monotonic()
        with pytest.raises(psycopg2.errors.LockNotAvailable):
            store.upsert_many([Row('redis', 'b', utc(2026, 6, 1), 'day', {'v': 2})])
        assert time.monotonic() - started < 10
    finally:
        reader.close()
    assert bounds_of(connect) == {                                                        # rien n'a été refait à moitié
        'series_archive_y2026': "FOR VALUES FROM ('2025-12-31 23:00:00+00') TO ('2026-12-31 23:00:00+00')"}
    assert pg_rows(connect, 'SELECT count(*) FROM series_archive') == [(1,)]
    assert store.upsert_many([Row('redis', 'b', utc(2026, 6, 1), 'day', {'v': 2})])['inserted'] == 1
    assert pg_rows(connect, 'SELECT count(*) FROM series_archive') == [(2,)]


@pg
def test_pg_a_correct_table_is_left_alone_by_the_repair(pgstore):
    store, connect = pgstore
    store.upsert_many([Row('redis', 'k', utc(2026, 6, 1), 'day', {'v': 1})])
    assert run_repair(store, connect) == []


@pg
def test_pg_a_batch_larger_than_a_page_is_counted_across_pages(pgstore):
    store, _ = pgstore
    from datetime import timedelta
    rows = [Row('sqlite:omega_timeseries', 'omega_timeseries:vix', utc(2026, 9, 1) + timedelta(minutes=15 * i), 'instant', {'v': i})
            for i in range(1300)]                                              # 3 pages de 500
    assert store.upsert_many(rows) == {'inserted': 1300, 'updated': 0, 'unchanged': 0}
    rows[1250] = rows[1250]._replace(value={'v': -1})
    assert store.upsert_many(rows) == {'inserted': 0, 'updated': 1, 'unchanged': 1299}


@pg
def test_pg_unchanged_points_are_not_rewritten(pgstore):
    store, connect = pgstore
    row = Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 1})
    store.upsert_many([row])
    before = pg_rows(connect, 'SELECT archived_at, xmin::text FROM series_archive')
    store.upsert_many([row])
    assert pg_rows(connect, 'SELECT archived_at, xmin::text FROM series_archive') == before


@pg
def test_pg_one_partition_per_year_is_created_on_demand(pgstore):
    store, connect = pgstore
    store.upsert_many([Row('redis', 'k', utc(2024, 12, 31, 23), 'instant', {'v': 1}),
                       Row('redis', 'k', utc(2026, 1, 1), 'day', {'v': 2}),
                       Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 3})])
    names = sorted(r[0] for r in pg_rows(connect, "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
                                                  "JOIN pg_class p ON p.oid = i.inhparent WHERE p.relname = 'series_archive'"))
    assert names == ['series_archive_y2024', 'series_archive_y2026']
    per_partition = dict(pg_rows(connect, 'SELECT tableoid::regclass::text, count(*) FROM series_archive GROUP BY 1'))
    assert {k.split('.')[-1]: v for k, v in per_partition.items()} == {'series_archive_y2024': 1, 'series_archive_y2026': 2}


@pg
def test_pg_a_batch_with_a_repeated_point_does_not_fail(pgstore):
    store, _ = pgstore
    out = store.upsert_many([Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 1}), Row('redis', 'k', utc(2026, 10, 8), 'day', {'v': 2})])
    assert out['inserted'] == 1 and store.rows('redis', 'k')[0]['value'] == {'v': 2}


@pg
def test_pg_non_finite_numbers_and_nul_characters_are_stored(pgstore):
    store, _ = pgstore
    store.upsert_many([Row('redis', 'k', utc(2026, 10, 8), 'day', {'a': float('nan'), 'b': 'x\x00y', 'c': [float('inf')]})])
    assert store.rows('redis', 'k')[0]['value'] == {'a': None, 'b': 'xy', 'c': [None]}


@pg
def test_pg_range_filter_order_and_statistics(pgstore):
    store, _ = pgstore
    store.upsert_many([Row('redis', 'a', utc(2026, 10, d), 'day', {'v': d}) for d in (8, 6, 7)] +
                      [Row('sqlite:x', 'b', utc(2026, 10, 1), 'day', {'v': 0})])
    assert [r['value']['v'] for r in store.rows('redis', 'a')] == [6, 7, 8]
    assert [r['value']['v'] for r in store.rows('redis', 'a', since=utc(2026, 10, 7), until=utc(2026, 10, 7))] == [7]
    assert store.max_ts('redis') == utc(2026, 10, 8) and store.max_ts('absent') is None
    stats = store.stats()
    assert (stats['redis']['points'], stats['redis']['series'], stats['sqlite:x']['points']) == (3, 1, 1)


@pg
def test_pg_workers_creating_the_same_new_partitions_at_once_all_succeed(pgstore):
    store, _ = pgstore
    store.ensure()
    errors, barrier, years = [], threading.Barrier(8), range(2010, 2022)

    def work(i):
        try:
            barrier.wait()
            store.upsert_many([Row('redis', f'k{i}', utc(y, 3, 1), 'day', {'v': i}) for y in years])
        except Exception as exc:
            errors.append(repr(exc)[:160])
    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and store.stats()['redis']['points'] == 8 * len(years)


@pg
def test_pg_full_pass_matches_the_memory_store(pgstore, instance):
    store, _ = pgstore
    make_omega(instance / 'omega.db', [('vix', '2026-10-08T05:00:00.000001', 22.5)])
    memory = MemoryArchiveStore()
    for target in (store, memory):
        runner.run(target, redis_with(), now=NOW)
    again = runner.run(store, redis_with(), now=NOW)
    assert again['new_points'] == 0
    for source in ('redis', 'sqlite:omega_timeseries'):
        assert store.stats()[source]['points'] == memory.stats()[source]['points']
    assert store.rows('redis', 'lsi:transit:history') == memory.rows('redis', 'lsi:transit:history')
