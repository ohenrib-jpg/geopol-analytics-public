"""Purge des relevés bruts du SDR déjà archivés (audit fonctionnel, dernier tour, T2, demande de l'auteur du 22/12/2026).

`sdr_fft_activity` (sdr.db) n'avait ni purge ni index : des millions de lignes, relues en entier pour chaque fréquence à
chaque scan et à chaque passage de l'archive. L'archive en garde l'agrégat horaire par station et fréquence
(`sdr_fft_hourly`) ; après un passage réussi, elle supprime les relevés bruts déjà archivés et âgés de plus de 30 jours.

Base SQLite temporaire et MemoryArchiveStore : la logique, pas les volumes réels. Contrôle sur le serveur après
déploiement : rapport de `geopol.archive.archive_volatile_series` (`sqlite.sdr_fft_hourly.purged`) et
`SELECT MIN(scan_time), COUNT(*) FROM sdr_fft_activity`.
"""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.archive import runner, sources as src
from Flask.modules.archive.store import MemoryArchiveStore

NOW = datetime(2026, 12, 22, 0, 30, tzinfo=timezone.utc)
AGES_DAYS = (40, 31, 20, 0.05)          # 40 j, 31 j, 20 j, ~1 h


@pytest.fixture
def sdr_db(tmp_path, monkeypatch):
    monkeypatch.setenv('GEOPOL_INSTANCE_DIR', str(tmp_path))
    monkeypatch.setattr(src, 'instance_dirs', lambda: [tmp_path])
    path = tmp_path / 'sdr.db'
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE sdr_fft_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, frequency_khz REAL NOT NULL,
        scan_time TIMESTAMP, signal_count INTEGER, avg_power_db REAL, max_power_db REAL, activity_level TEXT,
        is_anomaly BOOLEAN DEFAULT 0, notes TEXT, source TEXT, data_state TEXT, snr_db REAL, noise_floor_db REAL)""")
    for days in AGES_DAYS:
        t = (NOW - timedelta(days=days)).replace(tzinfo=None).strftime('%Y-%m-%d %H:%M:%S')
        conn.execute("INSERT INTO sdr_fft_activity (frequency_khz, scan_time, signal_count, avg_power_db, source, "
                     "data_state) VALUES (8992.0, ?, 1, -50.0, 'C', 'real')", (t,))
    conn.commit()
    conn.close()
    return path


def _ages_left(path):
    conn = sqlite3.connect(path)
    rows = [r[0] for r in conn.execute('SELECT scan_time FROM sdr_fft_activity ORDER BY scan_time')]
    conn.close()
    return [round((NOW.replace(tzinfo=None) - datetime.fromisoformat(t)).total_seconds() / 86400) for t in rows]


HOURLY = next(s for s in src.SQLITE_SERIES if s.label == 'sdr_fft_hourly')


def test_raw_readings_already_archived_and_older_than_30_days_are_purged(sdr_db):
    store = MemoryArchiveStore()
    report = runner.archive_sqlite(store, (HOURLY,), now=NOW)['sdr_fft_hourly']
    assert report['error'] is None and report['inserted'] == 4          # les 4 heures sont archivées
    # Avant : aucune purge, les 4 relevés restent (la table grossit sans fin)
    assert _ages_left(sdr_db) == [20, 0]
    assert report['purged'] == 2
    assert len(store.rows('sqlite:sdr_fft_hourly', 'sdr_fft_hourly:C:8992')) == 4   # l'agrégat horaire reste


def test_nothing_is_purged_when_the_archive_pass_fails(sdr_db):
    class Failing(MemoryArchiveStore):
        def upsert_many(self, rows):
            raise RuntimeError('archive indisponible')
    report = runner.archive_sqlite(Failing(), (HOURLY,), now=NOW)['sdr_fft_hourly']
    assert report['error'] and _ages_left(sdr_db) == [40, 31, 20, 0]


def test_a_lagging_archive_bounds_the_purge(sdr_db):
    # Archive en retard (dernière heure archivée il y a 35 jours) : seules les lignes déjà copiées partent
    deleted = src.purge_sdr_fft_activity(sdr_db, NOW - timedelta(days=35), NOW, 6)
    assert deleted == 1 and _ages_left(sdr_db) == [31, 20, 0]
