"""
Décision Q1a de l'auteur (08/12/2026) : `Flask/lib/omega_thermal_marking.py` marque absents les zéros de `thermal_total`
écrits depuis l'arrêt de Suomi NPP (02/11/2026, 13:00 UTC selon FIRMS), dans la série vivante d'OMEGA et dans l'archive.

Doublures : une vraie base SQLite (fichier temporaire, schéma créé par OmegaMemory lui-même) et une fausse connexion
PostgreSQL qui interprète en Python les trois requêtes du script (lecture, marquage, restauration), transaction comprise.
Elles prouvent la logique (ce qui est compté, supprimé, marqué, gardé, copié, restauré), pas le SQL sur un vrai PostgreSQL
ni les données du serveur : la simulation sur le serveur (commande en tête du module) lit les vraies lignes sans rien
écrire, et son rapport donne les comptes avant toute écriture.

Le script est un outil nouveau : il n'a pas d'ancienne version sur laquelle ces tests échoueraient d'abord.
"""

import copy
import json
import sqlite3
from datetime import datetime, timezone

import pytest

from Flask.lib import omega_thermal_marking as otm
from Flask.lib.omega_memory import OmegaMemory

UTC = timezone.utc
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)

# Série vivante : horodatages naïfs en UTC, comme les écrit OmegaMemory.save_timeseries (datetime.utcnow().isoformat())
LIVE = [
    ('2026-11-02T00:15:02.104511', 0.0),     # avant l'arrêt, premières heures du jour UTC : latence
    ('2026-11-02T12:45:01.000000', 287.0),   # avant l'arrêt : compte réel
    ('2026-11-02T13:15:00.500000', 312.0),   # depuis l'arrêt, non nul : acquisitions du 02/11 antérieures à l'arrêt
    ('2026-11-03T00:15:00.000000', 0.0),     # depuis l'arrêt : zéro fabriqué
    ('2026-12-07T10:15:03.123456', 0.0),
    ('2026-12-08T08:00:00.000001', 0.0),     # dernier zéro : une heure avant NOW, l'ancien collecteur est arrêté
]
OTHER_LIVE = [('vix', '2026-12-07T10:15:03.123456', 0.0)]        # un zéro d'une autre métrique : jamais touché

# Archive : la même série, plus des points antérieurs que la série vivante a perdus (7 jours glissants)
ARCHIVE = [
    (datetime(2026, 10, 20, 0, 10, tzinfo=UTC), 0.0),      # avant l'arrêt, latence
    (datetime(2026, 10, 20, 15, 0, tzinfo=UTC), 0.0),      # avant l'arrêt, hors premières heures (lecture en échec)
    (datetime(2026, 10, 21, 12, 0, tzinfo=UTC), 455.0),
] + [(otm.parse_ts(s)[0], v) for s, v in LIVE]
STOP_ZEROS_LIVE = 3          # 03/11 00:15, 07/12 10:15, 08/12 08:00
STOP_ZEROS_ARCHIVE = 3


def _db(tmp_path, live=LIVE, other=OTHER_LIVE):
    path = tmp_path / 'omega.db'
    OmegaMemory(db_path=str(path), cold_dir=str(tmp_path / 'cold'))._create_tables()
    conn = sqlite3.connect(str(path))
    with conn:
        conn.executemany('INSERT INTO omega_timeseries (metric_key, timestamp, value) VALUES (?,?,?)',
                         [('thermal_total', s, v) for s, v in live] + list(other))
        conn.execute("INSERT INTO omega_runs (timestamp, snapshot) VALUES (?, ?)",
                     ('2026-12-07T10:15:03', json.dumps({'thermal_total': 0.0})))
    conn.close()
    return path


def _live(path):
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute('SELECT metric_key, timestamp, value FROM omega_timeseries ORDER BY metric_key, timestamp').fetchall()
    finally:
        conn.close()


def _runs(path):
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute('SELECT timestamp, snapshot FROM omega_runs').fetchall()
    finally:
        conn.close()


class FakePg:
    """series_archive en mémoire ; une transaction : les écritures ne valent qu'après commit, close annule le reste."""

    def __init__(self, points=ARCHIVE, on_commit=None):
        self.table = {}
        for ts, v in points:
            self.table[(otm.ARCHIVE_SOURCE, otm.ARCHIVE_KEY, ts)] = {'granularity': 'instant', 'value': {'v': v},
                                                                     'first': ts, 'last': ts}
        other_ts = datetime(2026, 12, 7, 10, 15, 3, 123456, tzinfo=UTC)
        self.table[(otm.ARCHIVE_SOURCE, 'omega_timeseries:vix', other_ts)] = {'granularity': 'instant', 'value': {'v': 0.0},
                                                                             'first': other_ts, 'last': other_ts}
        self.committed = copy.deepcopy(self.table)
        self.on_commit = on_commit
        self.statements = []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = copy.deepcopy(self.table)
        if self.on_commit:
            self.on_commit(self)

    def rollback(self):
        self.table = copy.deepcopy(self.committed)

    def close(self):
        self.rollback()

    def values(self, key=otm.ARCHIVE_KEY):
        return {ts: row['value'] for (s, k, ts), row in sorted(self.committed.items(), key=lambda kv: kv[0][2]) if k == key}


class FakeCursor:
    def __init__(self, pg):
        self.pg, self.rowcount, self._rows = pg, -1, []

    def execute(self, sql, params):
        self.pg.statements.append(sql)
        table = self.pg.table
        if sql == otm.PgArchive.SELECT:
            source, key = params
            found = sorted((ts, row) for (s, k, ts), row in table.items() if s == source and k == key)
            self._rows = [(ts.astimezone(timezone.utc), row['granularity'], copy.deepcopy(row['value']), row['first'],
                           row['last']) for ts, row in found]
        elif sql == otm.PgArchive.MARK:
            value, source, key, ts = params
            row = table.get((source, key, ts))
            v = row['value'].get('v') if row else None
            ok = row is not None and isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0
            if ok:
                row['value'], row['last'] = json.loads(value), 'NOW'
            self.rowcount = int(ok)
        elif sql == otm.PgArchive.RESTORE:
            value, source, key, ts, decision = params
            row = table.get((source, key, ts))
            ok = row is not None and row['value'].get('decision') == decision
            if ok:
                row['value'], row['last'] = json.loads(value), 'NOW'
            self.rowcount = int(ok)
        else:
            raise AssertionError(f'requête inattendue : {sql}')

    def fetchall(self):
        return self._rows


def test_the_simulation_counts_each_kind_of_point_and_writes_nothing(tmp_path):
    path = _db(tmp_path)
    pg = FakePg()
    before_live, before_archive = _live(path), copy.deepcopy(pg.committed)
    report = otm.run(commit=False, db_path=path, connect=lambda: pg, now=NOW)

    assert report['refused'] is None and report['mode'] == 'simulation'
    assert report['to_delete_live'] == STOP_ZEROS_LIVE and report['to_mark_archive'] == STOP_ZEROS_ARCHIVE
    since = report['archive']['since_stop']
    assert (since['zeros'], since['nonzero'], since['marked']) == (3, 1, 0)
    assert since['first_zero'] == '2026-11-03T00:15:00+00:00'
    before = report['archive']['before_stop']
    assert (before['zeros'], before['zeros_first_3h_utc'], before['nonzero']) == (3, 2, 2)
    assert report['collector_still_writing_zeros'] is False
    assert report['untouched'] == ['omega_runs', "archives JSON froides d'OMEGA", 'tradebot_v2_observations']
    assert _live(path) == before_live and pg.committed == before_archive
    assert report['backup'] is None and not list(tmp_path.glob('omega_q1a_*'))


def test_the_commit_marks_only_the_zeros_written_since_the_stop_and_keeps_what_was_written(tmp_path):
    path = _db(tmp_path)
    pg = FakePg()
    runs_before = _runs(path)
    report = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)

    assert report['refused'] is None
    assert report['written'] == {'live_deleted': STOP_ZEROS_LIVE, 'archive_marked': STOP_ZEROS_ARCHIVE}
    assert report['after'] == {'live_zeros_since_stop': 0, 'archive_zeros_since_stop': 0, 'archive_marked_since_stop': 3}

    values = pg.values()
    for ts, value in values.items():
        if ts >= otm.STOP_AT and value.get('written_value') == 0.0:
            assert value == {'v': None, 'absent': otm.REASON, 'written_value': 0.0,
                             'marked_absent_at': NOW.isoformat(), 'decision': 'auteur, 08/12/2026 (Q1a)'}
    assert sum(1 for v in values.values() if v.get('decision')) == 3
    # gardés : zéros antérieurs à l'arrêt (hors décision), comptes réels, autre métrique
    assert values[datetime(2026, 10, 20, 0, 10, tzinfo=UTC)] == {'v': 0.0}
    assert values[datetime(2026, 10, 20, 15, 0, tzinfo=UTC)] == {'v': 0.0}
    assert values[otm.parse_ts('2026-11-02T13:15:00.500000')[0]] == {'v': 312.0}
    assert list(pg.values('omega_timeseries:vix').values()) == [{'v': 0.0}]

    assert _live(path) == [('thermal_total', '2026-11-02T00:15:02.104511', 0.0),
                           ('thermal_total', '2026-11-02T12:45:01.000000', 287.0),
                           ('thermal_total', '2026-11-02T13:15:00.500000', 312.0),
                           ('vix', '2026-12-07T10:15:03.123456', 0.0)]
    assert _runs(path) == runs_before                   # omega_runs : ce que le moteur a vu, jamais réécrit
    assert all('omega_runs' not in s and 'tradebot' not in s for s in pg.statements)


def test_the_copy_holds_what_changed_and_the_restore_puts_it_back(tmp_path):
    path = _db(tmp_path)
    pg = FakePg()
    original_live, original_archive = _live(path), copy.deepcopy(pg.committed)
    report = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)

    folder = tmp_path / 'omega_q1a_20261208T090000Z'
    assert report['backup'] == str(folder)
    saved_live = json.loads((folder / otm.LIVE_FILE).read_text(encoding='utf-8'))
    assert [r['stamp'] for r in saved_live] == ['2026-11-03T00:15:00.000000', '2026-12-07T10:15:03.123456',
                                                '2026-12-08T08:00:00.000001']
    assert len(json.loads((folder / otm.ARCHIVE_FILE).read_text(encoding='utf-8'))) == 3
    assert _live(folder / otm.DB_COPY) == original_live                # copie de toute la base, prise avant l'écriture

    assert otm.restore(folder, commit=False, db_path=path, connect=lambda: pg)['written'] is None
    restored = otm.restore(folder, commit=True, db_path=path, connect=lambda: pg)
    assert restored['written'] == {'live_inserted': 3, 'archive_restored': 3}
    assert _live(path) == original_live
    assert {k: r['value'] for k, r in pg.committed.items()} == {k: r['value'] for k, r in original_archive.items()}


def test_a_second_run_finds_nothing_left_and_makes_no_copy(tmp_path):
    path = _db(tmp_path)
    pg = FakePg()
    otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)
    again = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW.replace(minute=5))

    assert again['to_delete_live'] == 0 and again['to_mark_archive'] == 0
    assert again['written'] == {'live_deleted': 0, 'archive_marked': 0} and again['backup'] is None
    assert again['archive']['since_stop']['marked'] == 3
    assert len(list(tmp_path.glob('omega_q1a_*'))) == 1


def test_nothing_is_written_while_the_old_collector_still_writes_zeros(tmp_path):
    path = _db(tmp_path, live=LIVE + [('2026-12-08T08:45:00.000000', 0.0)])       # 15 min avant NOW
    pg = FakePg()
    before_live, before_archive = _live(path), copy.deepcopy(pg.committed)
    report = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)

    assert report['collector_still_writing_zeros'] is True
    assert 'ancien collecteur tourne encore' in report['refused']
    assert _live(path) == before_live and pg.committed == before_archive and report['backup'] is None


def test_nothing_is_written_when_the_archive_is_out_of_reach(tmp_path):
    path = _db(tmp_path)
    before = _live(path)

    def refuse():
        raise RuntimeError('DATABASE_URL absent : la table series_archive est inaccessible')

    report = otm.run(commit=True, db_path=path, connect=refuse, now=NOW)
    assert report['refused'].startswith('archive inaccessible (RuntimeError')
    assert _live(path) == before


def test_a_failure_on_the_live_series_cancels_the_archive_marks(tmp_path, monkeypatch):
    path = _db(tmp_path)
    pg = FakePg()
    before_live, before_archive = _live(path), copy.deepcopy(pg.committed)
    monkeypatch.setattr(otm, 'DELETE_LIVE', 'DELETE FROM table_absente WHERE metric_key = ? AND timestamp = ?')
    with pytest.raises(sqlite3.OperationalError):
        otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)
    assert _live(path) == before_live and pg.committed == before_archive


def test_a_row_put_back_to_zero_by_a_concurrent_archiving_is_reported_and_marked_by_a_second_run(tmp_path):
    path = _db(tmp_path)
    rezeroed = otm.parse_ts('2026-12-07T10:15:03.123456')[0]

    def archiver_writes_after_us(pg):
        pg.on_commit = None
        pg.table[(otm.ARCHIVE_SOURCE, otm.ARCHIVE_KEY, rezeroed)]['value'] = {'v': 0.0}
        pg.committed = copy.deepcopy(pg.table)

    pg = FakePg(on_commit=archiver_writes_after_us)
    report = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW)
    assert report['after']['archive_zeros_since_stop'] == 1

    again = otm.run(commit=True, db_path=path, connect=lambda: pg, now=NOW.replace(minute=10))
    assert again['written'] == {'live_deleted': 0, 'archive_marked': 1}
    assert again['after']['archive_zeros_since_stop'] == 0


def test_a_missing_database_is_said_not_guessed(tmp_path):
    report = otm.run(commit=True, db_path=tmp_path / 'absente.db', connect=lambda: FakePg(), now=NOW)
    assert report['refused'].startswith('omega.db introuvable')
