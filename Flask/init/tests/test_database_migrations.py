"""Gestionnaire de migrations : jamais d'écrasement de la base vivante, copies cohérentes, transactions, verrou.

Contexte (partie 28 du document d'audit) : l'ancienne version copiait le fichier de la base à chaque initialisation puis, au
moindre échec, recopiait cette copie par-dessus la base vivante (environ 320 fois par jour en production). Tous les tests
utilisent de vraies bases SQLite sur disque.
"""
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from Flask.init import database_migrations as dm
from Flask.init.database_migrations import MigrationManager

DB = 'test.db'


def create_a(conn, cursor):
    cursor.execute('CREATE TABLE IF NOT EXISTS a (id INTEGER PRIMARY KEY, v TEXT)')
    conn.commit()


def create_b(conn, cursor):
    cursor.execute('CREATE TABLE IF NOT EXISTS b (id INTEGER PRIMARY KEY)')
    conn.commit()


def create_c_then_fail(conn, cursor):
    cursor.execute('CREATE TABLE c (id INTEGER PRIMARY KEY)')
    cursor.execute("INSERT INTO c VALUES (1)")
    raise RuntimeError('migration cassée')


def manager_with(tmp_path, *funcs):
    manager = MigrationManager(instance_dir=str(tmp_path))
    previous = []
    for func in funcs:
        name = func.__name__
        manager.register_migration(name=name, database=DB, description=name, migration_func=func, dependencies=list(previous))
        previous = [name]
    return manager


def rows(path, sql):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def tables(path):
    return sorted(r[0] for r in rows(path, "SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1"))


def backups(tmp_path):
    return sorted(p.name for p in (tmp_path / 'migration_backups').glob('*'))


def live_wal_database(path, n=50):
    """Base en mode WAL dont les dernières écritures NE SONT PAS fusionnées dans le fichier principal (connexion gardée ouverte)."""
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA wal_autocheckpoint=0')
    conn.execute('CREATE TABLE IF NOT EXISTS a (id INTEGER PRIMARY KEY, v TEXT)')
    conn.executemany('INSERT INTO a (v) VALUES (?)', [(f'ligne {i}',) for i in range(n)])
    conn.commit()
    return conn


# --- état stable : rien à faire = rien de touché -------------------------------------------------------------------------------

def test_nothing_is_read_for_writing_copied_or_locked_when_every_migration_is_already_applied(tmp_path):
    manager = manager_with(tmp_path, create_a, create_b)
    assert manager.run_migrations_for_database(DB)
    db = tmp_path / DB
    before = (db.read_bytes(), db.stat().st_mtime_ns, db.stat().st_ino)
    for leftover in (tmp_path / 'migration_backups').glob('*'):
        leftover.unlink()
    again = manager_with(tmp_path, create_a, create_b)

    class Boom(MigrationManager):
        def _create_backup(self, database):
            raise AssertionError('copie inutile')

        def _migration_lock(self, database):
            raise AssertionError('verrou inutile')
    boom = Boom(instance_dir=str(tmp_path))
    boom.migrations = again.migrations
    assert boom.run_migrations_for_database(DB) is True
    assert (db.read_bytes(), db.stat().st_mtime_ns, db.stat().st_ino) == before
    assert backups(tmp_path) == []


def test_checking_for_pending_migrations_does_not_merge_a_leftover_wal_into_the_database(tmp_path):
    """Ouvrir une base en écriture puis la refermer fusionne son journal WAL dans le fichier principal (et supprime le -wal) :
    l'état stable ne doit rien modifier, y compris une base laissée avec un WAL par un processus arrêté."""
    live = tmp_path / 'vivant'
    live.mkdir()
    writer = sqlite3.connect(live / DB)
    writer.execute('PRAGMA journal_mode=WAL')
    writer.execute('PRAGMA wal_autocheckpoint=0')
    writer.execute('CREATE TABLE migrations (name TEXT PRIMARY KEY, checksum TEXT, applied_at DATETIME DEFAULT CURRENT_TIMESTAMP, description TEXT)')
    writer.execute("INSERT INTO migrations (name) VALUES ('create_a')")
    writer.execute('CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT)')
    writer.executemany('INSERT INTO a (v) VALUES (?)', [(f'ligne {i}',) for i in range(200)])
    writer.commit()
    assert (live / (DB + '-wal')).stat().st_size > 0
    dead = tmp_path / 'laisse-par-un-processus-arrete'
    dead.mkdir()
    shutil.copy2(live / DB, dead / DB)
    shutil.copy2(live / (DB + '-wal'), dead / (DB + '-wal'))
    writer.close()
    main_before = (dead / DB).read_bytes()
    wal_before = (dead / (DB + '-wal')).read_bytes()
    manager = manager_with(dead, create_a)
    assert manager.run_migrations_for_database(DB) is True
    assert (dead / DB).read_bytes() == main_before                              # fichier principal intact
    assert (dead / (DB + '-wal')).read_bytes() == wal_before                    # le WAL n'a pas été fusionné ni supprimé


def test_a_fresh_database_gets_every_migration_marked_and_no_backup(tmp_path):
    manager = manager_with(tmp_path, create_a, create_b)
    assert manager.run_migrations_for_database(DB)
    assert tables(tmp_path / DB) == ['a', 'b', 'migrations']
    assert [r[0] for r in rows(tmp_path / DB, 'SELECT name FROM migrations ORDER BY name')] == ['create_a', 'create_b']
    assert backups(tmp_path) == []                                              # la base n'existait pas : rien à sauvegarder


def test_unknown_database_is_not_an_error(tmp_path):
    assert MigrationManager(instance_dir=str(tmp_path)).run_migrations_for_database('inconnue.db') is True
    assert not (tmp_path / 'inconnue.db').exists()


# --- copie de sécurité ----------------------------------------------------------------------------------------------------------

def test_the_backup_contains_the_writes_still_waiting_in_the_wal_which_a_file_copy_loses(tmp_path):
    writer = live_wal_database(tmp_path / DB, n=50)
    assert (tmp_path / (DB + '-wal')).stat().st_size > 0
    plain = tmp_path / 'copie-de-fichier.db'
    shutil.copy2(tmp_path / DB, plain)                                         # ce que faisait l'ancienne version
    try:
        lost = 50 - rows(plain, 'SELECT count(*) FROM a')[0][0]
    except sqlite3.Error:
        lost = 50                                                               # copie inutilisable
    assert lost > 0                                                             # le test discrimine : la copie de fichier perd des lignes
    manager = manager_with(tmp_path, create_a, create_b)
    assert manager.run_migrations_for_database(DB)
    (saved,) = [p for p in (tmp_path / 'migration_backups').glob(f'{DB}.backup_*')]
    assert rows(saved, 'SELECT count(*) FROM a') == [(50,)]                     # la copie par l'API de SQLite est complète
    assert rows(saved, 'PRAGMA integrity_check') == [('ok',)]
    writer.close()


def test_backup_rotation_keeps_the_two_newest_by_name_not_by_modification_time(tmp_path):
    manager = manager_with(tmp_path, create_a)
    names = ['test.db.backup_20261001_000000', 'test.db.backup_20261002_000000', 'test.db.backup_20261003_000000']
    for i, name in enumerate(names):
        path = tmp_path / 'migration_backups' / name
        path.write_bytes(b'x')
        os.utime(path, (1_000_000 - 10 * i, 1_000_000 - 10 * i))                # dates de fichier à l'envers des noms (copy2 les conserve)
    sqlite3.connect(tmp_path / DB).close()
    assert manager._create_backup(DB) is not None
    assert backups(tmp_path)[:2] == names[1:]                                   # on garde les deux plus récents par le NOM
    assert len(backups(tmp_path)) == 3 and 'test.db.backup_20261001_000000' not in backups(tmp_path)


def test_an_unreadable_database_gets_no_partial_backup_file(tmp_path):
    (tmp_path / DB).write_bytes(b'ceci n est pas une base SQLite' * 200)
    manager = manager_with(tmp_path, create_a)
    assert manager._create_backup(DB) is None
    assert backups(tmp_path) == []


# --- le cœur : un échec n'écrase jamais la base vivante ---------------------------------------------------------------------------

def test_a_failing_migration_is_rolled_back_and_the_live_file_is_never_replaced(tmp_path):
    writer = live_wal_database(tmp_path / DB, n=5)
    manager = manager_with(tmp_path, create_a, create_c_then_fail)
    inode = (tmp_path / DB).stat().st_ino
    assert manager.run_migrations_for_database(DB) is False
    assert (tmp_path / DB).stat().st_ino == inode
    check = sqlite3.connect(tmp_path / DB)
    assert 'c' not in [r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")]    # DDL et INSERT annulés
    assert [r[0] for r in check.execute('SELECT name FROM migrations')] == ['create_a']                     # seule la migration réussie est notée
    check.close()
    writer.close()


@pytest.mark.parametrize('mode', ['delete', 'wal'])
def test_writes_made_by_other_processes_between_the_backup_and_the_failure_survive(tmp_path, mode):
    """Scénario observé en production : l'ancienne version recopiait la copie par-dessus la base et faisait « voyager dans le passé »
    (en mode WAL les écritures récentes restent dans le fichier -wal, que la restauration n'écrasait pas : seul le mode classique les perdait)."""
    writer = sqlite3.connect(tmp_path / DB)
    writer.execute(f'PRAGMA journal_mode={mode}')
    writer.execute('CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT)')
    writer.executemany('INSERT INTO a (v) VALUES (?)', [(f'ligne {i}',) for i in range(5)])
    writer.commit()

    class Concurrent(MigrationManager):
        def _create_backup(self, database):
            path = super()._create_backup(database)
            writer.execute("INSERT INTO a (v) VALUES ('écrite par un autre worker après la copie')")
            writer.commit()
            return path
    manager = Concurrent(instance_dir=str(tmp_path))
    manager.register_migration('create_c_then_fail', DB, 'x', create_c_then_fail)
    assert manager.run_migrations_for_database(DB) is False
    assert rows(tmp_path / DB, "SELECT count(*) FROM a WHERE v LIKE 'écrite par un autre worker%'") == [(1,)]
    assert rows(tmp_path / DB, 'SELECT count(*) FROM a') == [(6,)]
    writer.close()


def test_an_unreadable_database_is_left_byte_for_byte_alone(tmp_path):
    junk = b'SQLite format 3\x00' + b'\x00' * 4000                              # en-tête plausible, contenu inutilisable
    (tmp_path / DB).write_bytes(junk)
    manager = manager_with(tmp_path, create_a)
    assert manager.run_migrations_for_database(DB) is False
    assert (tmp_path / DB).read_bytes() == junk                                 # ni écrite, ni restaurée, ni tronquée
    assert backups(tmp_path) == []
    assert not [p for p in tmp_path.glob('*') if p.name.startswith(DB + '-')]   # pas même de journal laissé


def test_a_truncated_database_like_the_production_one_is_not_touched(tmp_path):
    full = tmp_path / 'source.db'
    conn = sqlite3.connect(full)
    conn.execute('CREATE TABLE gros (id INTEGER PRIMARY KEY, x TEXT)')
    conn.executemany('INSERT INTO gros (x) VALUES (?)', [('ligne %d ' % i * 5,) for i in range(5000)])
    conn.commit()
    conn.close()
    data = full.read_bytes()
    cut = data[:len(data) // 2 // 4096 * 4096]                                  # en-tête valide, la moitié des pages seulement
    (tmp_path / DB).write_bytes(cut)
    manager = manager_with(tmp_path, create_a)
    assert manager.run_migrations_for_database(DB) is False
    assert (tmp_path / DB).read_bytes() == cut and backups(tmp_path) == []


def test_missing_dependency_applies_nothing(tmp_path):
    manager = MigrationManager(instance_dir=str(tmp_path))
    manager.register_migration('b', DB, 'b', create_b, dependencies=['a_inexistante'])
    assert manager.run_migrations_for_database(DB) is False
    assert 'b' not in tables(tmp_path / DB)


# --- restauration manuelle ---------------------------------------------------------------------------------------------------

def test_manual_restore_writes_into_the_database_and_other_connections_see_it(tmp_path):
    manager = manager_with(tmp_path, create_a)
    conn = sqlite3.connect(tmp_path / DB)
    conn.execute('CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT)')
    conn.execute("INSERT INTO a (v) VALUES ('avant')")
    conn.commit()
    backup = manager._create_backup(DB)
    conn.execute("INSERT INTO a (v) VALUES ('après')")
    conn.commit()
    inode = (tmp_path / DB).stat().st_ino
    assert conn.execute('SELECT count(*) FROM a').fetchone()[0] == 2
    assert manager.restore_backup(DB, backup) is True
    assert (tmp_path / DB).stat().st_ino == inode                               # le fichier n'est pas remplacé
    assert conn.execute('SELECT count(*) FROM a').fetchone()[0] == 1            # la connexion déjà ouverte voit la base restaurée
    conn.close()
    assert manager.restore_backup(DB, tmp_path / 'absente') is False


# --- verrou entre processus ---------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(getattr(dm, 'fcntl', None) is None, reason='verrou fcntl indisponible sur cette plateforme')
def test_two_workers_never_run_the_same_migration_twice(tmp_path):
    calls = []
    inside = threading.Event()
    release = threading.Event()

    def slow_migration(conn, cursor):
        calls.append(threading.current_thread().name)
        cursor.execute('CREATE TABLE IF NOT EXISTS slow (id INTEGER PRIMARY KEY)')
        conn.commit()
        inside.set()
        release.wait(10)

    def build():
        manager = MigrationManager(instance_dir=str(tmp_path))
        manager.register_migration('slow', DB, 'lente', slow_migration)
        return manager
    results = {}

    def run(name):
        results[name] = build().run_migrations_for_database(DB)
    first = threading.Thread(target=run, args=('premier',), name='premier')
    second = threading.Thread(target=run, args=('second',), name='second')
    first.start()
    assert inside.wait(10)
    second.start()
    time.sleep(1.0)                                                             # le second est arrivé au verrou et attend
    assert calls == ['premier'] and second.is_alive()
    release.set()
    first.join(10)
    second.join(10)
    assert results == {'premier': True, 'second': True}
    assert calls == ['premier']                                                 # le second a relu l'état sous verrou : rien à refaire


@pytest.mark.skipif(getattr(dm, 'fcntl', None) is None, reason='verrou fcntl indisponible sur cette plateforme')
def test_a_lock_that_stays_taken_makes_the_run_give_up_without_touching_the_database(tmp_path, monkeypatch):
    monkeypatch.setattr(dm, 'LOCK_TIMEOUT_SECONDS', 0.5)
    holder = manager_with(tmp_path, create_a)
    other = manager_with(tmp_path, create_a)
    with holder._migration_lock(DB):
        assert other.run_migrations_for_database(DB) is False
    assert not (tmp_path / DB).exists()
    assert other.run_migrations_for_database(DB) is True                        # une fois le verrou libéré, tout fonctionne


@pytest.mark.skipif(getattr(dm, 'fcntl', None) is None, reason='verrou fcntl indisponible sur cette plateforme')
def test_an_unusable_lock_file_never_prevents_the_migrations(tmp_path):
    (tmp_path / f'.migrations-{DB}.lock').mkdir()                              # le « fichier » de verrou est un dossier : open() échoue
    manager = manager_with(tmp_path, create_a)
    assert manager.run_migrations_for_database(DB) is True
    assert 'a' in tables(tmp_path / DB)


@pytest.mark.skipif(getattr(dm, 'fcntl', None) is None, reason='verrou fcntl indisponible sur cette plateforme')
def test_an_unexpected_flock_error_degrades_to_no_lock_instead_of_waiting_two_minutes(tmp_path, monkeypatch):
    def broken(handle, operation):
        raise OSError(37, 'No locks available')
    monkeypatch.setattr(dm.fcntl, 'flock', broken)
    started = time.monotonic()
    assert manager_with(tmp_path, create_a).run_migrations_for_database(DB) is True
    assert time.monotonic() - started < 5


def test_without_fcntl_migrations_still_run(tmp_path, monkeypatch):
    monkeypatch.setattr(dm, 'fcntl', None)
    manager = manager_with(tmp_path, create_a)
    assert manager.run_migrations_for_database(DB) is True
    assert 'a' in tables(tmp_path / DB)


def test_no_code_path_replaces_the_database_file_with_a_copy():
    """Garde-fou de structure : ce module n'importe pas shutil et n'appelle aucune fonction de copie, de déplacement ou de
    suppression de fichier sur la base (la seule suppression admise est celle d'une copie de sécurité : Path.unlink)."""
    import ast
    tree = ast.parse(Path(dm.__file__).read_text(encoding='utf-8'))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert 'shutil' not in imported
    called = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert not called & {'copy', 'copy2', 'copyfile', 'copyfileobj', 'move', 'replace', 'rename', 'rmtree', 'truncate', 'write_bytes'}
