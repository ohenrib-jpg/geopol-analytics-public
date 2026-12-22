"""
Sauvegarde hors serveur (`Flask/modules/backup/offsite.py`).

`restic`, `rclone` et un serveur Redis ne sont pas disponibles dans l'environnement d'essai : les commandes passent par un
EXÉCUTEUR FACTICE qui joue leur contrat (arguments, fichiers lus au moment de l'appel, sorties JSON de `restic backup --json` et
`restic snapshots --json`). Ce qui est réel ici : les bases SQLite (mode WAL, écritures en cours), le `pg_dump` du PostgreSQL local
(si ARCHIVE_TEST_DATABASE_URL est défini), les fichiers temporaires, les modes, le verrou, les codes de sortie, l'état JSON.
Non vérifié ici : le comportement de restic et de rclone eux-mêmes (premier essai sur le serveur, en dépôt local d'abord).
"""

import configparser
import json
import os
import re
import shutil
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from Flask.modules.backup import offsite as ob
from Flask.modules.backup.offsite import Config, Result

ROOT = Path(__file__).resolve().parents[4]
NOW = datetime(2026, 10, 11, 1, 40, tzinfo=timezone.utc)          # un dimanche
WEEKDAY = datetime(2026, 10, 8, 1, 40, tzinfo=timezone.utc)       # un jeudi
SECRET = 'S3cr€t/p@ss'
DUMP = (b"--\n-- PostgreSQL database dump\n--\n\nCREATE TABLE public.articles (id integer);\nCREATE TABLE public.series_archive (k text);\n"
        b"COPY public.articles (id) FROM stdin;\n1\n2\n\\.\nCOPY public.series_archive (k) FROM stdin;\na\n\\.\n\n"
        b"--\n-- PostgreSQL database dump complete\n--\n")

TOKEN = 'ab12' * 16                                              # même forme qu'un jeton de pg_dump (64 caractères), sans être aléatoire
DUMP_MODERN = DUMP.replace(b"dump\n--\n\n", b"dump\n--\n\n\\restrict " + TOKEN.encode() + b"\n\n", 1) + b"\n\\unrestrict " + TOKEN.encode() + b"\n\n"


@pytest.fixture(autouse=True)
def keep_umask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


class Fake:
    """Joue restic, pg_dump et redis-cli."""

    def __init__(self, tmp_path, *, pg='ok', restic_fail=(), repo=True, redis='ok', ages=None, forget_rc=0, check_rc=0,
                 dump_content=DUMP):
        self.tmp_path, self.pg, self.restic_fail, self.repo, self.redis = tmp_path, pg, set(restic_fail), repo, redis
        self.ages, self.forget_rc, self.check_rc, self.dump_content = ages, forget_rc, check_rc, dump_content
        self.calls, self.backups, self.published = [], [], []
        self.seen_env = {}

    def restic_sub(self, cmd):
        for word in cmd[1:]:
            if word in ('cat', 'init', 'backup', 'forget', 'check', 'snapshots', 'dump'):
                return word
        raise AssertionError(cmd)

    def __call__(self, cmd, env=None, input=None, timeout=None, stdout_path=None):
        self.calls.append(list(cmd))
        tool = cmd[0]
        if tool == 'pg_dump':
            self.seen_env = dict(env or {})
            assert not any(SECRET in part for part in cmd)                   # jamais de mot de passe en argument
            if self.pg == 'fail':
                return Result(1, '', 'pg_dump: erreur : connexion refusée')
            path = Path(next(c.split('=', 1)[1] for c in cmd if c.startswith('--file=')))
            if self.pg == 'none':
                return Result(0)
            path.write_bytes(self.dump_content if self.pg == 'ok' else DUMP[:60])
            return Result(0)
        if tool == 'redis-cli':
            if '--rdb' in cmd:
                if self.redis == 'fail':
                    return Result(1, '', 'Could not connect')
                Path(cmd[cmd.index('--rdb') + 1]).write_bytes(b'REDIS0011' + b'x' * 64 if self.redis == 'ok' else b'garbage')
                return Result(0)
            self.published.append((cmd, input))
            return Result(0)
        assert tool == 'restic', cmd
        sub = self.restic_sub(cmd)
        assert cmd[1:5] == ['--repo', self.repo_name, '--password-file', self.password_file]
        if sub == 'cat':
            return Result(0 if self.repo else 1, '', '' if self.repo else 'Fatal: unable to open config file')
        if sub == 'init':
            self.repo = True
            return Result(0)
        if sub == 'backup':
            tag = cmd[cmd.index('--tag') + 1]
            paths = cmd[cmd.index('--host') + 2:]
            self.backups.append({'tag': tag, 'paths': paths, 'host': cmd[cmd.index('--host') + 1],
                                 'existing': [Path(p).exists() for p in paths],
                                 'tail': Path(paths[0]).read_bytes()[-4096:] if Path(paths[0]).is_file() else None,
                                 'mode': stat.S_IMODE(Path(paths[0]).stat().st_mode) if Path(paths[0]).exists() else None})
            if tag in self.restic_fail:
                return Result(1, '', 'Fatal: unable to save snapshot: server unreachable')
            summary = {'message_type': 'summary', 'snapshot_id': 'abcdef0123456789', 'data_added': 5 * 1024 ** 2,
                       'total_bytes_processed': 40 * 1024 ** 2}
            return Result(0, json.dumps({'message_type': 'status', 'percent_done': 0.5}) + '\n' + json.dumps(summary) + '\n')
        if sub == 'forget':
            return Result(self.forget_rc, '', 'Fatal: forget' if self.forget_rc else '')
        if sub == 'check':
            return Result(self.check_rc, '', 'Fatal: pack corrupted' if self.check_rc else '')
        if sub == 'snapshots':
            ages = self.ages if self.ages is not None else {'postgres': 5, 'sqlite': 5, 'redis': 5, 'config': 5}
            groups = [{'group_key': {'tags': [tag]}, 'snapshots': [{
                'short_id': f'{tag[:4]}0000', 'time': (NOW - timedelta(hours=hours)).isoformat().replace('+00:00', 'Z'),
                'tags': [tag]}]} for tag, hours in ages.items()]
            return Result(0, json.dumps(groups))
        if sub == 'dump':
            assert stdout_path is not None
            Path(stdout_path).write_bytes(self.dump_content)
            return Result(0)
        raise AssertionError(cmd)


def make_cfg(tmp_path, **kw):
    app = tmp_path / 'app'
    (app / 'instance').mkdir(parents=True, exist_ok=True)
    (app / 'Flask' / 'instance').mkdir(parents=True, exist_ok=True)
    (app / '.env').write_text(f'# application\nexport DATABASE_URL="postgresql://geopol:{SECRET.replace("/", "%2F").replace("@", "%40")}'
                              f'@db.example:5433/geopol"\nREDIS_URL=redis://localhost:6380/1\n', encoding='utf-8')
    password = tmp_path / 'restic.pass'
    password.write_text('phrase secrète de test\n', encoding='utf-8')
    password.chmod(0o600)
    cfg = Config.from_env({'RESTIC_REPOSITORY': 'rclone:gdrive:geopol-backup', 'RESTIC_PASSWORD_FILE': str(password),
                           'GEOPOL_ROOT': str(app), 'GEOPOL_BACKUP_STATE': str(tmp_path / 'state'),
                           'GEOPOL_BACKUP_TMP': str(tmp_path / 'tmp'), 'PATH': '/usr/bin:/bin', **kw})
    return cfg


def attach(fake, cfg):
    fake.repo_name, fake.password_file = cfg.repository, cfg.password_file
    return fake


def which_all(tool):
    return '/usr/bin/' + tool


def make_sqlite(path, rows=3, wal=True):
    conn = sqlite3.connect(path)
    if wal:
        conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, v TEXT)')
    conn.executemany('INSERT INTO t (v) VALUES (?)', [(f'ligne {i}',) for i in range(rows)])
    conn.commit()
    return conn


def populate(cfg):
    make_sqlite(cfg.root / 'instance' / 'sdr.db', 5).close()
    make_sqlite(cfg.root / 'instance' / 'omega.db', 2).close()
    make_sqlite(cfg.root / 'Flask' / 'instance' / 'sdr.db', 7).close()        # même nom, autre dossier : ne doit pas écraser l'autre


@pytest.fixture
def setup(tmp_path):
    cfg = make_cfg(tmp_path)
    fake = attach(Fake(tmp_path), cfg)
    populate(cfg)
    return cfg, fake


# --- lecture de la configuration ------------------------------------------------------------------------------------------------

def test_the_env_file_is_read_with_quotes_export_comments_and_equal_signs():
    text = '# c\n\nexport A="un deux"\nB=\'trois\'\nC=a=b=c\n  D = 4 \nbroken line\r\nE="x"\r\n'
    assert ob.parse_env_file(text) == {'A': 'un deux', 'B': 'trois', 'C': 'a=b=c', 'D': '4', 'E': 'x'}


@pytest.mark.parametrize('url,expected', [
    ('postgresql://geopol:p%40ss%2Fw@db.example:5433/geopol',
     {'PGDATABASE': 'geopol', 'PGHOST': 'db.example', 'PGPORT': '5433', 'PGUSER': 'geopol', 'PGPASSWORD': 'p@ss/w'}),
    ('postgres://u@localhost/base', {'PGDATABASE': 'base', 'PGHOST': 'localhost', 'PGUSER': 'u'}),
    ('postgresql://root@/geotest?host=/var/run/postgresql', {'PGDATABASE': 'geotest', 'PGHOST': '/var/run/postgresql', 'PGUSER': 'root'}),
    ('postgresql://u:p@h:6000/b?sslmode=require&port=7000', {'PGDATABASE': 'b', 'PGHOST': 'h', 'PGPORT': '6000', 'PGUSER': 'u',
                                                            'PGPASSWORD': 'p', 'PGSSLMODE': 'require'})])
def test_the_connection_url_becomes_libpq_variables(url, expected):
    assert ob.pg_env_from_url(url) == expected


@pytest.mark.parametrize('url', ['mysql://u:p@h/b', 'pas une url', 'postgresql://u:p@h', 'postgresql://u:p@h/'])
def test_an_unreadable_connection_url_is_refused(url):
    with pytest.raises(ValueError):
        ob.pg_env_from_url(url)


def test_the_repository_is_shown_without_credentials():
    assert ob.mask_repository('s3:https://CLE:SECRET@s3.example.eu/bucket') == 's3:https://s3.example.eu/bucket'
    assert ob.mask_repository('rclone:gdrive:geopol-backup') == 'rclone:gdrive:geopol-backup'
    assert ob.mask_repository('/var/backups/essai') == '/var/backups/essai'
    assert ob.mask_repository('sftp://user@host//srv/backup') == 'sftp://host//srv/backup'


def test_the_configuration_needs_the_repository_and_the_password_file(tmp_path):
    with pytest.raises(ValueError, match='RESTIC_PASSWORD_FILE'):
        Config.from_env({'RESTIC_REPOSITORY': 'x'})
    with pytest.raises(ValueError, match='RESTIC_REPOSITORY'):
        Config.from_env({'RESTIC_PASSWORD_FILE': 'x'})
    with pytest.raises(ValueError, match='GEOPOL_KEEP_DAILY'):
        Config.from_env({'RESTIC_REPOSITORY': 'x', 'RESTIC_PASSWORD_FILE': 'y', 'GEOPOL_KEEP_DAILY': 'sept'})


def test_the_configuration_reads_the_application_env_file_and_applies_defaults(tmp_path):
    cfg = make_cfg(tmp_path)
    assert cfg.database_url.startswith('postgresql://geopol:') and cfg.redis_url == 'redis://localhost:6380/1'
    assert (cfg.keep_daily, cfg.keep_weekly, cfg.keep_monthly, cfg.prune_weekday, cfg.host) == (7, 4, 6, 6, 'geopol')
    assert cfg.limit_upload_kib is None and cfg.env['HOME'] and cfg.env['PATH']
    other = make_cfg(tmp_path, DATABASE_URL='postgresql://x@h/db', REDIS_URL='redis://r', GEOPOL_KEEP_DAILY='3',
                     RESTIC_LIMIT_UPLOAD='20000', GEOPOL_BACKUP_EXTRA='/etc/a:/etc/b', RESTIC_PACK_SIZE='64', HOME='/home/x')
    assert (other.database_url, other.redis_url, other.keep_daily, other.limit_upload_kib) == ('postgresql://x@h/db', 'redis://r', 3, 20000)
    assert other.config_paths[-2:] == ['/etc/a', '/etc/b'] and other.env['RESTIC_PACK_SIZE'] == '64' and other.env['HOME'] == '/home/x'


def test_only_the_settings_restic_and_rclone_need_are_passed_on(tmp_path):
    cfg = make_cfg(tmp_path, AWS_ACCESS_KEY_ID='k', RCLONE_CONFIG='/r.conf', RCLONE_DRIVE_USE_TRASH='false',
                   SECRET_KEY_FLASK='ne-doit-pas-passer', DATABASE_URL='postgresql://x@h/d')
    assert cfg.env['AWS_ACCESS_KEY_ID'] == 'k' and cfg.env['RCLONE_CONFIG'] == '/r.conf'
    assert ob.restic_env(cfg)['RCLONE_DRIVE_USE_TRASH'] == 'false'            # rclone, lancé par restic, la lit (corbeille de Drive)
    assert 'SECRET_KEY_FLASK' not in cfg.env and 'DATABASE_URL' not in cfg.env


# --- contrôles préalables --------------------------------------------------------------------------------------------------------

def test_preflight_passes_when_everything_is_in_place(setup):
    cfg, fake = setup
    result = ob.preflight(cfg, fake, which_all)
    assert result == {'ok': True, 'problems': [], 'warnings': []}
    assert fake.calls[-1][-2:] == ['cat', 'config']


def test_preflight_names_each_missing_piece(setup, tmp_path):
    cfg, fake = setup
    result = ob.preflight(cfg, fake, lambda tool: None if tool in ('restic', 'pg_dump') else '/usr/bin/' + tool)
    assert any('restic est introuvable' in p for p in result['problems']) and any('pg_dump est introuvable' in p for p in result['problems'])
    cfg.password_file = str(tmp_path / 'absent.pass')
    assert any('mot de passe introuvable' in p for p in ob.preflight(cfg, fake, which_all)['problems'])
    cfg2 = make_cfg(tmp_path / 'autre')
    cfg2.database_url = ''
    assert any('DATABASE_URL introuvable' in p for p in ob.preflight(cfg2, attach(Fake(tmp_path), cfg2), which_all)['problems'])
    cfg2.database_url = 'mysql://x'
    assert any('illisible' in p for p in ob.preflight(cfg2, attach(Fake(tmp_path), cfg2), which_all)['problems'])


def test_preflight_warns_about_a_password_file_open_to_others_and_rejects_an_empty_one(setup):
    cfg, fake = setup
    os.chmod(cfg.password_file, 0o644)
    result = ob.preflight(cfg, fake, which_all)
    assert result['ok'] and any('chmod 600' in w for w in result['warnings'])
    Path(cfg.password_file).write_text('')
    assert any('est vide' in p for p in ob.preflight(cfg, fake, which_all)['problems'])


def test_preflight_tells_how_to_create_a_repository_that_does_not_exist_yet(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, repo=False), cfg)
    result = ob.preflight(cfg, fake, which_all)
    assert not result['ok'] and 'offsite init' in result['problems'][0] and 'unable to open config' in result['problems'][0]


def test_preflight_only_warns_when_redis_cli_is_missing(setup):
    cfg, fake = setup
    result = ob.preflight(cfg, fake, lambda tool: None if tool == 'redis-cli' else '/usr/bin/' + tool)
    assert result['ok'] and any('redis-cli introuvable' in w for w in result['warnings'])


def test_init_creates_the_repository_once(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, repo=False), cfg)
    assert ob.init_repository(cfg, fake) == {'ok': True, 'message': 'dépôt créé'}
    assert ob.init_repository(cfg, fake)['message'].startswith('le dépôt existe déjà')
    assert [c[-1] for c in fake.calls if 'restic' == c[0]] == ['config', 'init', 'config']


# --- PostgreSQL ---------------------------------------------------------------------------------------------------------------

def test_postgres_is_dumped_checked_sent_and_the_temporary_file_removed(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    comp = ob.backup_postgres(cfg, fake)
    assert comp.ok and comp.critical and comp.error is None and comp.snapshot == 'abcdef01'
    assert comp.data_added == 5 * 1024 ** 2 and comp.source_bytes == len(DUMP)
    pg = [c for c in fake.calls if c[0] == 'pg_dump'][0]
    assert pg[:4] == ['pg_dump', '--format=plain', '--no-owner', '--no-privileges']
    assert fake.seen_env['PGPASSWORD'] == SECRET and fake.seen_env['PGHOST'] == 'db.example' and fake.seen_env['PGPORT'] == '5433'
    sent = fake.backups[0]
    assert sent['tag'] == 'postgres' and sent['host'] == 'geopol' and sent['paths'] == [str(cfg.tmp_dir / 'geopol.sql')]
    assert sent['existing'] == [True] and sent['tail'].rstrip().endswith(b'dump complete\n--'.rstrip())
    assert not (cfg.tmp_dir / 'geopol.sql').exists()


def test_a_dump_file_is_private_while_it_exists(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    os.umask(0o077)                                               # ce que `run_backup` fait avant tout composant

    class Writer(Fake):
        def __call__(self, cmd, **kw):
            result = super().__call__(cmd, **kw)
            return result
    fake = attach(Writer(cfg.root.parent), cfg)
    ob.backup_postgres(cfg, fake)
    assert fake.backups[0]['mode'] == 0o600


def test_a_failed_pg_dump_sends_nothing(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(cfg.root.parent, pg='fail'), cfg)
    comp = ob.backup_postgres(cfg, fake)
    assert not comp.ok and 'pg_dump a échoué (code 1)' in comp.error and 'connexion refusée' in comp.error
    assert fake.backups == [] and not (cfg.tmp_dir / 'geopol.sql').exists()


def test_a_truncated_dump_is_never_sent_even_when_pg_dump_returned_zero(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(cfg.root.parent, pg='truncated'), cfg)
    comp = ob.backup_postgres(cfg, fake)
    assert not comp.ok and 'tronqué' in comp.error and fake.backups == [] and not (cfg.tmp_dir / 'geopol.sql').exists()


def test_a_missing_dump_file_is_an_error(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(cfg.root.parent, pg='none'), cfg)
    assert 'aucun fichier' in ob.backup_postgres(cfg, fake).error and fake.backups == []


def test_not_enough_free_space_stops_before_the_dump(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    comp = ob.backup_postgres(cfg, fake, free_bytes=lambda path: 100 * 1024 ** 2)
    assert not comp.ok and 'place insuffisante' in comp.error and not [c for c in fake.calls if c[0] == 'pg_dump']


def test_the_space_needed_grows_with_the_size_of_the_last_dump(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    cfg.state_dir.mkdir(parents=True)
    (cfg.state_dir / 'status.json').write_text(json.dumps({'components': {'postgres': {'source_bytes': 8 * 1024 ** 3}}}))
    assert ob.last_dump_size(cfg) == 8 * 1024 ** 3
    assert not ob.backup_postgres(cfg, fake, free_bytes=lambda p: 11 * 1024 ** 3).ok         # 1,5 x 8 Go = 12 Go
    assert ob.backup_postgres(cfg, fake, free_bytes=lambda p: 13 * 1024 ** 3).ok
    cfg.tmp_dir.rmdir() if not any(cfg.tmp_dir.iterdir()) else None


def test_a_restic_failure_is_reported_and_the_temporary_dump_is_still_removed(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(cfg.root.parent, restic_fail={'postgres'}), cfg)
    comp = ob.backup_postgres(cfg, fake)
    assert not comp.ok and 'restic backup a échoué (code 1)' in comp.error and 'server unreachable' in comp.error
    assert not (cfg.tmp_dir / 'geopol.sql').exists()


def test_a_bad_connection_url_is_an_error_not_a_crash(setup):
    cfg, fake = setup
    cfg.database_url = 'mysql://x'
    cfg.tmp_dir.mkdir(parents=True)
    comp = ob.backup_postgres(cfg, fake)
    assert not comp.ok and 'illisible' in comp.error


# --- SQLite ---------------------------------------------------------------------------------------------------------------------

def test_every_sqlite_database_is_copied_consistently_with_its_own_path(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    seen = {}

    class Reader(Fake):
        def __call__(self, cmd, **kw):
            if cmd[0] == 'restic' and 'backup' in cmd:
                target = Path(cmd[-1])
                for copy in sorted(target.rglob('*.db')):
                    conn = sqlite3.connect(copy)
                    seen[str(copy.relative_to(target))] = conn.execute('SELECT count(*) FROM t').fetchone()[0]
                    conn.close()
            return super().__call__(cmd, **kw)
    reader = attach(Reader(cfg.root.parent), cfg)
    comp = ob.backup_sqlite(cfg, reader)
    assert comp.ok and comp.critical and comp.note.startswith('3 base(s)')
    assert seen == {'instance/sdr.db': 5, 'instance/omega.db': 2, 'Flask/instance/sdr.db': 7}
    assert reader.backups[0]['tag'] == 'sqlite' and not (cfg.tmp_dir / 'sqlite').exists()


def test_a_database_being_written_is_copied_without_corruption_and_without_blocking_the_writer(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    writer = make_sqlite(cfg.root / 'instance' / 'live.db', 10)
    writer.execute('BEGIN')
    writer.execute("INSERT INTO t (v) VALUES ('en cours, non validée')")          # transaction ouverte pendant la copie
    comp = ob.backup_sqlite(cfg, fake)
    assert comp.ok
    writer.execute("INSERT INTO t (v) VALUES ('le rédacteur n a pas été bloqué')")
    writer.commit()
    assert writer.execute('SELECT count(*) FROM t').fetchone()[0] == 12
    writer.close()


def test_only_db_files_are_copied_and_wal_files_are_not(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    (cfg.root / 'instance' / 'notes.txt').write_text('x')
    (cfg.root / 'instance' / 'sdr.db-wal').write_bytes(b'x')
    names = [p.name for p in ob.sqlite_files(cfg)]
    assert sorted(names) == ['omega.db', 'sdr.db', 'sdr.db']


def test_the_instance_directory_setting_adds_a_folder(setup, tmp_path):
    cfg, fake = setup
    outside = tmp_path / 'ailleurs'
    outside.mkdir()
    make_sqlite(outside / 'externe.db', 1).close()
    cfg.instance_dir = str(outside)
    assert 'externe.db' in [p.name for p in ob.sqlite_files(cfg)]
    cfg.tmp_dir.mkdir(parents=True)
    assert ob.backup_sqlite(cfg, fake).ok


class Snapshots(Fake):
    """Note les fichiers .db qui sont dans le dossier envoyé à restic au moment de la sauvegarde."""
    sent: list = None

    def __call__(self, cmd, **kw):
        if cmd[0] == 'restic' and 'backup' in cmd and Path(cmd[-1]).name == 'sqlite':
            target = Path(cmd[-1])
            self.sent = sorted(str(copy.relative_to(target)) for copy in target.rglob('*') if copy.is_file())
        return super().__call__(cmd, **kw)


def damage(path):
    """Abîme vraiment une base : une page intérieure du fichier est écrasée."""
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE gros (id INTEGER PRIMARY KEY, x TEXT)')
    conn.execute('CREATE INDEX i ON gros (x)')
    conn.executemany('INSERT INTO gros (x) VALUES (?)', [(f'ligne {i} ' * 5,) for i in range(20000)])
    conn.commit()
    conn.close()
    with open(path, 'r+b') as fh:
        fh.seek(4096 * 40)
        fh.write(b'\xff' * 4096)


def make_altered(path, old_rows=3):
    """Colonne NOT NULL DEFAULT ajoutée par ALTER TABLE après l'insertion de lignes (migration de oracle_db.py)."""
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE signals_history (id INTEGER PRIMARY KEY, a REAL)')
    conn.executemany('INSERT INTO signals_history (a) VALUES (?)', [(1.0,)] * old_rows)
    conn.commit()
    conn.execute('ALTER TABLE signals_history ADD COLUMN gt_composite REAL NOT NULL DEFAULT 0.5')
    conn.commit()
    conn.close()


def test_a_corrupted_database_fails_the_critical_component_but_the_healthy_ones_are_still_saved(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    (cfg.root / 'instance' / 'cassee.db').write_bytes(b'ceci n est pas une base SQLite' * 100)
    damage(cfg.root / 'instance' / 'abimee.db')
    fake = attach(Snapshots(cfg.root.parent), cfg)
    comp = ob.backup_sqlite(cfg, fake)
    assert not comp.ok and comp.critical
    assert 'cassee.db' in comp.error and 'abimee.db : database disk image is malformed' in comp.error
    assert 'instantané partiel : 3 base(s) sur 5' in comp.error
    assert fake.sent == ['Flask/instance/sdr.db', 'instance/omega.db', 'instance/sdr.db']          # ni la fausse base, ni l'abîmée
    assert comp.snapshot and comp.source_bytes > 0 and not (cfg.tmp_dir / 'sqlite').exists()
    assert comp.note.startswith('3 base(s) : ') and 'cassee.db' not in comp.note and 'abimee.db' not in comp.note


def test_when_no_database_is_healthy_nothing_is_sent(tmp_path):
    cfg = make_cfg(tmp_path)
    (cfg.root / 'instance').mkdir(parents=True, exist_ok=True)
    (cfg.root / 'instance' / 'cassee.db').write_bytes(b'ceci n est pas une base SQLite' * 100)
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(tmp_path), cfg)
    comp = ob.backup_sqlite(cfg, fake)
    assert not comp.ok and 'cassee.db' in comp.error and 'aucun instantané « sqlite » envoyé' in comp.error
    assert fake.backups == [] and comp.snapshot is None


def test_a_bad_database_does_not_hide_a_healthy_one_with_the_same_file_name(setup):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    (cfg.root / 'instance' / 'sdr.db').unlink()
    damage(cfg.root / 'instance' / 'sdr.db')                               # instance/sdr.db abîmée, Flask/instance/sdr.db saine (7 lignes)
    fake = attach(Snapshots(cfg.root.parent), cfg)
    comp = ob.backup_sqlite(cfg, fake)
    assert not comp.ok and fake.sent == ['Flask/instance/sdr.db', 'instance/omega.db']
    assert 'instantané partiel : 2 base(s) sur 3' in comp.error


def test_a_column_added_by_alter_table_is_a_warning_not_a_failure(setup):
    """SQLite 3.45 signale « NULL value in » pour chaque ancienne ligne alors que les valeurs se lisent (0,5) : la copie est faite."""
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    make_altered(cfg.root / 'instance' / 'oracle_signals.db', old_rows=3)
    conn = sqlite3.connect(cfg.root / 'instance' / 'oracle_signals.db')
    if conn.execute('PRAGMA quick_check').fetchone()[0] == 'ok':
        pytest.skip("cette version de SQLite ne signale pas les colonnes ajoutées par ALTER TABLE")
    assert conn.execute('SELECT count(*) FROM signals_history WHERE gt_composite = 0.5').fetchone()[0] == 3
    conn.close()
    fake = attach(Snapshots(cfg.root.parent), cfg)
    comp = ob.backup_sqlite(cfg, fake)
    assert comp.ok and comp.error is None and comp.snapshot
    assert 'instance/oracle_signals.db' in fake.sent
    assert 'oracle_signals.db : NULL value in signals_history.gt_composite (x3, colonne NOT NULL ajoutée par ALTER TABLE)' in comp.note
    assert 'aucune valeur réellement NULL' in comp.note
    assert comp.note.startswith('4 base(s) : ')


def test_real_null_values_in_a_not_null_column_are_counted_in_the_warning(tmp_path):
    path = tmp_path / 'null.db'
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE t (id INTEGER PRIMARY KEY, c REAL)')
    conn.executemany('INSERT INTO t (c) VALUES (?)', [(1.0,), (None,), (None,)])
    conn.commit()
    conn.execute('PRAGMA writable_schema=ON')                              # la contrainte est ajoutée après coup : deux NULL réels
    conn.execute("UPDATE sqlite_master SET sql = 'CREATE TABLE t (id INTEGER PRIMARY KEY, c REAL NOT NULL)' WHERE name = 't'")
    conn.commit()
    conn.close()
    conn = sqlite3.connect(path)
    problems, warnings = ob.check_copy(conn)
    conn.close()
    assert problems == [] and warnings == ['NULL value in t.c (x2, colonne NOT NULL ajoutée par ALTER TABLE) : 2 valeur(s) réellement NULL']


class Messages:
    """Connexion factice : renvoie les messages donnés pour quick_check et un compte pour le reste."""
    def __init__(self, messages, nulls=0):
        self.messages, self.nulls, self.sql = messages, nulls, []

    def execute(self, sql):
        self.sql.append(sql)
        if sql.startswith('PRAGMA quick_check'):
            return iter([(m,) for m in self.messages])
        return self

    def fetchone(self):
        return (self.nulls,)


def test_check_copy_sorts_the_messages_of_quick_check():
    assert ob.check_copy(Messages(['ok'])) == ([], [])
    problems, warnings = ob.check_copy(Messages(['NULL value in t.c', 'NULL value in t.c', 'row 4 missing from index i', 'Page 12: never used']))
    assert problems == ['row 4 missing from index i', 'Page 12: never used']        # un message d'un autre type reste un problème, même mêlé aux avertissements
    assert warnings == ['NULL value in t.c (x2, colonne NOT NULL ajoutée par ALTER TABLE) : aucune valeur réellement NULL']
    db = Messages(['NULL value in t.c; DROP TABLE t', 'NULL value in "x".y', 'NULL value in a.b.c'])          # noms douteux : jamais injectés dans du SQL
    ob.check_copy(db)
    assert db.sql == ['PRAGMA quick_check(50000)'] and ob.QUICK_CHECK_LIMIT == 50000


def test_check_copy_says_when_the_check_was_cut_short(monkeypatch):
    monkeypatch.setattr(ob, 'QUICK_CHECK_LIMIT', 3)
    problems, warnings = ob.check_copy(Messages(['NULL value in t.c'] * 3))
    assert problems == [] and warnings[-1] == 'contrôle limité aux 3 premiers messages'
    problems, warnings = ob.check_copy(Messages(['NULL value in t.c'] * 2))
    assert not any('limité' in w for w in warnings)
    problems, warnings = ob.check_copy(Messages(['NULL value in t.c', 'NULL value in t.c', 'Page 9: never used']))        # limite atteinte, mais un vrai problème
    assert problems == ['Page 9: never used'] and not any('limité' in w for w in warnings)


def test_several_findings_on_one_database_are_summarised(setup, monkeypatch):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    real = ob.check_copy
    monkeypatch.setattr(ob, 'check_copy', lambda db: (['row 4 missing from index i', 'Page 12: never used'], []) if db.execute(
        'PRAGMA database_list').fetchone()[2].endswith('omega.db') else real(db))
    comp = ob.backup_sqlite(cfg, fake)
    assert not comp.ok and 'omega.db : contrôle d\'intégrité de la copie : row 4 missing from index i (+1 autre(s))' in comp.error
    assert 'Page 12' not in comp.error and 'instantané partiel : 2 base(s) sur 3' in comp.error


def test_a_restic_failure_during_a_partial_run_is_reported_with_the_corrupted_files(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    (cfg.root / 'instance' / 'cassee.db').write_bytes(b'ceci n est pas une base SQLite' * 100)
    fake.restic_fail = {'sqlite'}
    comp = ob.backup_sqlite(cfg, fake)
    assert not comp.ok and 'cassee.db' in comp.error and 'restic backup a échoué' in comp.error and 'instantané partiel' not in comp.error


def test_no_database_at_all_is_not_a_failure(tmp_path):
    cfg = make_cfg(tmp_path)
    comp = ob.backup_sqlite(cfg, attach(Fake(tmp_path), cfg))
    assert comp.ok and comp.skipped and 'aucune base' in comp.note


# --- Redis et configuration ----------------------------------------------------------------------------------------------------

def test_redis_is_dumped_with_the_configured_url_checked_and_sent(setup):
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True)
    comp = ob.backup_redis(cfg, fake, which_all)
    assert comp.ok and not comp.critical and fake.backups[0]['tag'] == 'redis'
    assert ['redis-cli', '-u', 'redis://localhost:6380/1', '--rdb'] == fake.calls[0][:4]
    assert not (cfg.tmp_dir / 'redis.rdb').exists()


@pytest.mark.parametrize('mode,message', [('fail', 'redis-cli --rdb a échoué'), ('garbage', "n'est pas un RDB valide")])
def test_a_bad_redis_dump_is_refused(setup, mode, message):
    cfg, _ = setup
    cfg.tmp_dir.mkdir(parents=True)
    fake = attach(Fake(cfg.root.parent, redis=mode), cfg)
    comp = ob.backup_redis(cfg, fake, which_all)
    assert not comp.ok and message in comp.error and fake.backups == [] and not (cfg.tmp_dir / 'redis.rdb').exists()


def test_redis_is_skipped_without_redis_cli(setup):
    cfg, fake = setup
    comp = ob.backup_redis(cfg, fake, lambda tool: None)
    assert comp.ok and comp.skipped and fake.calls == []


def test_the_configuration_component_saves_the_files_that_exist_and_never_the_password_file(setup, tmp_path):
    cfg, fake = setup
    systemd = tmp_path / 'etc' / 'systemd'
    systemd.mkdir(parents=True)
    (systemd / 'geopol-web.service').write_text('x')
    (systemd / 'autre.service').write_text('x')
    (systemd / 'celery-data.service').write_text('x')
    cfg.config_paths = [str(systemd / '*geopol*'), str(systemd / '*celery*'), str(tmp_path / 'absent' / '*'), cfg.password_file]
    paths = ob.config_paths(cfg)
    assert paths == [str(cfg.root / '.env'), str(systemd / 'geopol-web.service'), str(systemd / 'celery-data.service')]
    assert cfg.password_file not in paths
    comp = ob.backup_config(cfg, fake)
    assert comp.ok and comp.note == '3 fichier(s)' and fake.backups[0]['tag'] == 'config' and fake.backups[0]['paths'] == paths


def test_the_configuration_component_is_skipped_when_nothing_exists(tmp_path):
    cfg = make_cfg(tmp_path)
    (cfg.root / '.env').unlink()
    cfg.config_paths = [str(tmp_path / 'rien' / '*')]
    comp = ob.backup_config(cfg, attach(Fake(tmp_path), cfg))
    assert comp.ok and comp.skipped and 'aucun fichier' in comp.note


# --- rétention ------------------------------------------------------------------------------------------------------------------

def test_retention_runs_on_sundays_only_unless_forced_or_skipped(setup):
    cfg, fake = setup
    assert ob.maintenance(cfg, fake, WEEKDAY).skipped and fake.calls == []
    comp = ob.maintenance(cfg, fake, NOW)
    assert comp.ok and not comp.skipped
    forget, check = fake.calls
    assert forget[5:] == ['forget', '--host', 'geopol', '--group-by', 'host,tags', '--keep-daily', '7', '--keep-weekly', '4',
                          '--keep-monthly', '6', '--prune']
    assert check[5:] == ['check', '--read-data-subset=2%']
    fake.calls.clear()
    assert ob.maintenance(cfg, fake, WEEKDAY, force=True).ok and len(fake.calls) == 2
    fake.calls.clear()
    assert ob.maintenance(cfg, fake, NOW, skip=True).skipped and fake.calls == []


def test_a_failed_forget_skips_the_check_and_a_failed_check_is_reported(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, forget_rc=1), cfg)
    comp = ob.maintenance(cfg, fake, NOW)
    assert not comp.ok and 'restic forget a échoué' in comp.error and len(fake.calls) == 1
    fake = attach(Fake(cfg.root.parent, check_rc=1), cfg)
    comp = ob.maintenance(cfg, fake, NOW)
    assert not comp.ok and 'restic check signale un problème' in comp.error and 'pack corrupted' in comp.error


def test_the_upload_limit_is_passed_to_restic(tmp_path):
    cfg = make_cfg(tmp_path, RESTIC_LIMIT_UPLOAD='20000')
    assert ob.restic_cmd(cfg, 'backup')[:7] == ['restic', '--repo', cfg.repository, '--password-file', cfg.password_file,
                                                '--limit-upload', '20000']


# --- passage complet ------------------------------------------------------------------------------------------------------------

def test_a_full_pass_saves_everything_writes_the_state_and_publishes_it(setup):
    cfg, fake = setup
    status = ob.run_backup(cfg, fake, now=NOW, which=which_all)
    assert status['ok'] and status['exit_code'] == 0 and status['critical_failed'] == [] and status['other_failed'] == []
    assert list(status['components']) == ['postgres', 'sqlite', 'redis', 'config', 'maintenance']
    assert [b['tag'] for b in fake.backups] == ['postgres', 'sqlite', 'redis', 'config']
    assert status['repository'] == 'rclone:gdrive:geopol-backup' and set(status['last_success']) == {'postgres', 'sqlite', 'redis', 'config', 'maintenance'}
    saved = json.loads((cfg.state_dir / 'status.json').read_text(encoding='utf-8'))
    assert saved['generated_at'] == status['generated_at'] and SECRET not in json.dumps(saved)
    command, payload = fake.published[0]
    assert command[:3] == ['redis-cli', '-u', 'redis://localhost:6380/1'] and command[3:] == ['-x', 'SETEX', 'backup:status', str(3 * 86400)]
    brief = json.loads(payload)
    assert brief['ok'] is True and brief['components']['postgres']['snapshot'] == 'abcdef01' and 'repository' not in brief
    assert not list(cfg.tmp_dir.iterdir())                                       # aucun fichier temporaire ne reste


def test_the_temporary_folder_is_private(setup):
    cfg, fake = setup
    ob.run_backup(cfg, fake, now=NOW, which=which_all)
    assert stat.S_IMODE(cfg.tmp_dir.stat().st_mode) == 0o700


def test_a_critical_failure_gives_exit_code_1_and_the_other_components_still_run(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, pg='fail'), cfg)
    status = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    assert status['exit_code'] == 1 and not status['ok'] and status['critical_failed'] == ['postgres']
    assert [b['tag'] for b in fake.backups] == ['sqlite', 'redis', 'config']
    assert 'postgres' not in status['last_success'] and 'sqlite' in status['last_success']


def test_a_non_critical_failure_gives_exit_code_2(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, redis='fail'), cfg)
    status = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    assert status['exit_code'] == 2 and status['other_failed'] == ['redis'] and status['critical_failed'] == []


def test_the_last_success_survives_a_later_failure(setup):
    cfg, fake = setup
    first = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    broken = attach(Fake(cfg.root.parent, pg='fail'), cfg)
    second = ob.run_backup(cfg, broken, now=WEEKDAY, which=which_all)
    assert second['last_success']['postgres'] == first['last_success']['postgres']
    assert second['last_success']['sqlite'] >= first['last_success']['sqlite']


def test_a_failed_preflight_stops_everything_with_a_clear_message(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, repo=False), cfg)
    status = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    assert status['exit_code'] == 1 and list(status['components']) == ['preflight']
    assert 'offsite init' in status['components']['preflight']['error'] and fake.backups == []
    assert (cfg.state_dir / 'status.json').exists()


def test_a_redis_publication_failure_never_changes_the_result(setup):
    cfg, fake = setup

    def broken(cmd, **kw):
        if cmd[0] == 'redis-cli' and '-x' in cmd:
            raise RuntimeError('redis arrêté')
        return fake(cmd, **kw)
    status = ob.run_backup(cfg, broken, now=WEEKDAY, which=which_all)
    assert status['exit_code'] == 0
    assert ob.publish_status(cfg, lambda *a, **k: Result(1), status) is False


def test_the_sunday_pass_runs_the_retention_and_no_prune_skips_it(setup):
    cfg, fake = setup
    sunday = ob.run_backup(cfg, fake, now=NOW, which=which_all)
    assert not sunday['components']['maintenance']['skipped'] and any('forget' in c for c in fake.calls)
    fake.calls.clear()
    skipped = ob.run_backup(cfg, fake, now=NOW, which=which_all, no_prune=True)
    assert skipped['components']['maintenance']['skipped'] and not any('forget' in c for c in fake.calls)
    fake.calls.clear()
    forced = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all, force_prune=True)
    assert not forced['components']['maintenance']['skipped']


def test_the_state_file_is_replaced_atomically_and_privately(setup):
    cfg, fake = setup
    ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    assert stat.S_IMODE(cfg.state_dir.stat().st_mode) == 0o700 and not (cfg.state_dir / 'status.tmp').exists()


# --- verrou et ligne de commande -----------------------------------------------------------------------------------------------

def env_for(cfg, tmp_path):
    return {'RESTIC_REPOSITORY': cfg.repository, 'RESTIC_PASSWORD_FILE': cfg.password_file, 'GEOPOL_ROOT': str(cfg.root),
            'GEOPOL_BACKUP_STATE': str(cfg.state_dir), 'GEOPOL_BACKUP_TMP': str(cfg.tmp_dir), 'PATH': '/usr/bin:/bin'}


def test_a_second_simultaneous_pass_is_refused(setup, tmp_path, capsys):
    cfg, fake = setup
    holder = ob.acquire_lock(cfg)
    try:
        assert ob.main(['run'], fake, env_for(cfg, tmp_path)) == ob.EXIT_LOCKED
        assert 'déjà en cours' in capsys.readouterr().err
        with pytest.raises(ob.Locked):
            ob.acquire_lock(cfg)
    finally:
        holder.close()
    assert ob.acquire_lock(cfg).close() is None                               # libéré à la fin du premier passage


def test_the_run_command_prints_a_summary_and_returns_the_exit_code(setup, tmp_path, capsys, monkeypatch):
    cfg, fake = setup
    monkeypatch.setattr(ob.shutil, 'which', which_all)
    monkeypatch.setattr(ob, 'preflight', lambda c, r, which=None: {'ok': True, 'problems': [], 'warnings': ['un avertissement']})
    assert ob.main(['run', '--no-prune'], fake, env_for(cfg, tmp_path)) == 0
    out = capsys.readouterr().out
    assert 'Dernier passage' in out and 'postgres' in out and 'instantané abcdef01' in out and 'un avertissement' in out


def test_check_init_and_status_commands(setup, tmp_path, capsys):
    cfg, fake = setup
    env = env_for(cfg, tmp_path)
    assert ob.main(['status'], fake, env) == 0 and 'Aucun passage enregistré' in capsys.readouterr().out
    assert ob.main(['init'], fake, env) == 0 and 'existe déjà' in capsys.readouterr().out
    cfg.password_file and Path(cfg.password_file).unlink()
    assert ob.main(['check'], fake, env) == ob.EXIT_CRITICAL
    assert 'PROBLÈME : fichier de mot de passe introuvable' in capsys.readouterr().out
    assert ob.main(['run'], fake, {'RESTIC_REPOSITORY': 'x'}) == ob.EXIT_CRITICAL and 'RESTIC_PASSWORD_FILE' in capsys.readouterr().err


def test_the_status_is_rendered_in_french_with_the_age_of_the_last_successes(setup):
    cfg, fake = setup
    status = ob.run_backup(cfg, fake, now=WEEKDAY, which=which_all)
    later = datetime.fromisoformat(status['generated_at']) + timedelta(hours=30)
    text = ob.render_status(status, later)
    assert 'OK' in text and 'dépôt : rclone:gdrive:geopol-backup' in text and 'dernier succès de postgres : il y a 30.0 h' in text
    assert 'instantané abcdef01, 5 Mo ajoutés, source 40 Mo' in text and ob.render_status({}) == 'Aucun passage enregistré.'


# --- vérification --------------------------------------------------------------------------------------------------------------

def test_verify_checks_the_repository_the_age_of_the_snapshots_and_restores_the_last_dump(setup):
    cfg, fake = setup
    result = ob.verify(cfg, fake, NOW)
    assert result['ok'], result
    assert result['snapshots']['postgres']['age_hours'] == 5.0 and result['snapshots']['postgres']['id'] == 'post0000'
    assert any('2 tables' in n and '2 copies de données' in n for n in result['notes'])
    assert not (cfg.tmp_dir / 'verify.sql').exists()
    assert fake.calls[0][5:] == ['check', '--read-data-subset=5%']
    dump = [c for c in fake.calls if 'dump' in c][0]
    assert dump[-4:] == ['--tag', 'postgres', 'latest', str(cfg.tmp_dir / 'geopol.sql')]


def test_verify_flags_old_or_missing_snapshots(setup):
    cfg, _ = setup
    fake = attach(Fake(cfg.root.parent, ages={'postgres': 40, 'redis': 2}), cfg)
    result = ob.verify(cfg, fake, NOW)
    assert not result['ok']
    assert any('« postgres » vieux de 40.0 h' in p for p in result['problems']) and any('aucun instantané « sqlite »' in p for p in result['problems'])


def test_verify_flags_a_truncated_or_empty_restored_dump_and_a_corrupted_repository(setup):
    cfg, _ = setup
    for content, message in ((DUMP[:80], 'tronqué'), (b'', 'vide')):
        fake = attach(Fake(cfg.root.parent, dump_content=content), cfg)
        assert any(message in p for p in ob.verify(cfg, fake, NOW)['problems'])
    fake = attach(Fake(cfg.root.parent, check_rc=1), cfg)
    assert any('restic check signale un problème' in p for p in ob.verify(cfg, fake, NOW)['problems'])


def test_a_dump_with_the_restrict_lines_of_recent_pg_dump_versions_is_accepted_and_a_truncated_one_is_not(setup, tmp_path):
    """Depuis août 2025 (13.22, 14.19, 15.14, 16.10, 17.6) pg_dump écrit `\\restrict <jeton>` en tête et `\\unrestrict <jeton>`
    APRÈS la ligne de fin : le contrôle ne doit pas lire la ligne de fin à une position fixe."""
    assert DUMP_MODERN.startswith(b"--\n-- PostgreSQL database dump\n--\n\n\\restrict ") and DUMP_MODERN.rstrip().split(b"\n")[-1].startswith(b"\\unrestrict ")
    assert DUMP_MODERN.index(b"dump complete") < DUMP_MODERN.index(b"\\unrestrict ") and len(DUMP_MODERN) - DUMP_MODERN.index(b"dump complete") > 80
    cfg, fake = setup
    cfg.tmp_dir.mkdir(parents=True, exist_ok=True)
    fake.dump_content = DUMP_MODERN
    comp = ob.backup_postgres(cfg, fake)
    assert comp.ok, comp.error
    path = tmp_path / 'modern.sql'
    path.write_bytes(DUMP_MODERN)
    assert ob.scan_dump(path) == {'size': len(DUMP_MODERN), 'tables': 2, 'copies': 2, 'complete': True}
    cut = DUMP_MODERN[:DUMP_MODERN.index(b"COPY public.series_archive")]            # coupé en plein milieu : ni ligne de fin ni \\unrestrict
    path.write_bytes(cut)
    assert ob.scan_dump(path)['complete'] is False
    fake.dump_content = cut
    bad = ob.backup_postgres(cfg, fake)
    assert not bad.ok and 'tronqué' in bad.error


def test_scan_dump_counts_tables_copies_and_the_end_marker(tmp_path):
    path = tmp_path / 'd.sql'
    path.write_bytes(DUMP)
    assert ob.scan_dump(path) == {'size': len(DUMP), 'tables': 2, 'copies': 2, 'complete': True}
    path.write_bytes(DUMP.replace(b'dump complete', b'dump'))
    assert ob.scan_dump(path)['complete'] is False
    assert ob.scan_dump(tmp_path / 'absent.sql') == {'size': 0, 'tables': 0, 'copies': 0, 'complete': False}


def test_snapshot_ages_picks_the_most_recent_snapshot_of_each_tag(setup):
    cfg, _ = setup
    class Two(Fake):
        def __call__(self, cmd, **kw):
            if 'snapshots' in cmd:
                groups = [{'snapshots': [
                    {'short_id': 'old00000', 'time': '2026-10-10T01:00:00.123456789Z', 'tags': ['postgres']},
                    {'short_id': 'new00000', 'time': '2026-10-11T00:00:00Z', 'tags': ['postgres', 'extra']}]}]
                return Result(0, json.dumps(groups))
            return super().__call__(cmd, **kw)
    two = attach(Two(cfg.root.parent), cfg)
    try:
        ages = ob.snapshot_ages(cfg, two, NOW)
    except ValueError:
        pytest.skip('analyse des horodatages à neuf décimales non supportée par cette version de Python')
    assert ages['postgres']['id'] == 'new00000' and ages['postgres']['age_hours'] == 1.7 and ages['extra']['id'] == 'new00000'
    with pytest.raises(RuntimeError):
        ob.snapshot_ages(cfg, lambda *a, **k: Result(1, '', 'Fatal'), NOW)


# --- pg_dump réel et exécution réelle ---------------------------------------------------------------------------------------------

PG_URL = os.environ.get('ARCHIVE_TEST_DATABASE_URL')


@pytest.mark.skipif(not PG_URL or not shutil.which('pg_dump'), reason='ARCHIVE_TEST_DATABASE_URL ou pg_dump absent')
def test_the_real_pg_dump_produces_a_dump_the_check_accepts(setup):
    cfg, fake = setup
    cfg.database_url = PG_URL
    cfg.tmp_dir.mkdir(parents=True)

    def hybrid(cmd, **kw):
        return ob.run_command(cmd, **kw) if cmd[0] == 'pg_dump' else fake(cmd, **kw)
    os.umask(0o077)                                               # ce que `run_backup` fait avant tout composant
    comp = ob.backup_postgres(cfg, hybrid)
    assert comp.ok, comp.error
    sent = fake.backups[0]
    assert sent['tag'] == 'postgres' and sent['tail'] and b'dump complete' in sent['tail'] and sent['mode'] == 0o600
    assert comp.source_bytes > 500 and not (cfg.tmp_dir / 'geopol.sql').exists()


def test_run_command_reports_missing_commands_timeouts_and_can_write_the_output_to_a_private_file(tmp_path):
    assert ob.run_command(['commande-qui-n-existe-pas']).returncode == 127
    slow = ob.run_command(['sleep', '5'], timeout=1)
    assert slow.returncode == 124 and 'délai dépassé' in slow.stderr
    target = tmp_path / 'sortie.bin'
    done = ob.run_command(['printf', 'abc'], stdout_path=target)
    assert done.returncode == 0 and target.read_bytes() == b'abc' and stat.S_IMODE(target.stat().st_mode) == 0o600
    echoed = ob.run_command(['cat'], input='bonjour')
    assert echoed.stdout == 'bonjour'
    piped = ob.run_command(['cat'], input='texte', stdout_path=tmp_path / 'cat.bin')
    assert (tmp_path / 'cat.bin').read_bytes() == b'texte' and piped.stdout == ''
    only_env = ob.run_command(['env'], env={'A': '1'})
    assert only_env.stdout.strip() == 'A=1'                                   # l'environnement du processus n'est pas hérité


# --- fichiers de déploiement ----------------------------------------------------------------------------------------------------

UNITS = ROOT / 'Flask' / 'modules' / 'backup' / 'systemd'
SHIPPED_FILES = ('geopol-backup.service', 'geopol-backup.timer', 'geopol-backup.env.example')


def excluded_prefixes():
    """Dossiers que `deploy/deploy.ps1` n'envoie jamais sur le serveur (lus dans le script lui-même)."""
    text = (ROOT / 'deploy' / 'deploy.ps1').read_text(encoding='utf-8')
    block = re.search(r"\$ExcludedPrefixes\s*=\s*@\(([^)]*)\)", text)
    return re.findall(r"'([^']+)'", block.group(1))


def test_the_files_the_server_needs_are_shipped_by_the_deployment_script():
    """Régression : le guide demandait `/var/www/geopol/deploy/server/...`, dossier que deploy.ps1 exclut de l'envoi."""
    prefixes = excluded_prefixes()
    assert 'deploy/' in prefixes                                            # le contrôle lit bien le vrai script
    assert any('deploy/server/geopol-backup.service'.startswith(prefix) for prefix in prefixes)      # et repère l'ancien emplacement
    for name in SHIPPED_FILES:
        assert (UNITS / name).is_file(), name
        relative = (UNITS / name).relative_to(ROOT).as_posix()
        assert not any(relative.startswith(prefix) for prefix in prefixes), f'{relative} ne serait pas envoyé sur le serveur'
    guide = (ROOT / 'Flask' / 'modules' / 'cartographie' / 'AUDIT_CARTE_2026-10.md').read_text(encoding='utf-8')
    assert 'deploy/server/geopol-backup' not in guide                       # le guide ne renvoie plus à l'ancien emplacement
    assert 'deploy/server' not in (ROOT / 'Flask' / 'modules' / 'backup' / 'offsite.py').read_text(encoding='utf-8')


def test_the_systemd_units_call_the_module_and_read_the_environment_file():
    service = configparser.ConfigParser(strict=False, interpolation=None)
    service.read(UNITS / 'geopol-backup.service', encoding='utf-8')
    assert service['Service']['Type'] == 'oneshot' and service['Service']['EnvironmentFile'] == '/etc/geopol-backup.env'
    command = service['Service']['ExecStart'].split()
    assert command[0].endswith('/.venv/bin/python') and command[1:3] == ['-m', 'Flask.modules.backup.offsite'] and command[3] == 'run'
    assert service['Service']['Nice'] == '10' and service['Service']['IOSchedulingClass'] == 'idle'
    timer = configparser.ConfigParser(strict=False, interpolation=None)
    timer.read(UNITS / 'geopol-backup.timer', encoding='utf-8')
    assert timer['Timer']['OnCalendar'] == '*-*-* 03:40:00' and timer['Timer']['Persistent'] == 'true'
    assert timer['Timer']['Unit'] == 'geopol-backup.service' and timer['Install']['WantedBy'] == 'timers.target'


def test_the_environment_example_only_uses_settings_the_module_knows():
    lines = (UNITS / 'geopol-backup.env.example').read_text(encoding='utf-8').splitlines()
    names = {line.lstrip('#').split('=', 1)[0] for line in lines if '=' in line and line.lstrip('#')[:1].isupper()}
    known = {'RESTIC_REPOSITORY', 'RESTIC_PASSWORD_FILE', 'RCLONE_CONFIG', 'RCLONE_DRIVE_USE_TRASH', 'RESTIC_PACK_SIZE', 'RESTIC_LIMIT_UPLOAD', 'GEOPOL_ROOT',
             'GEOPOL_BACKUP_STATE', 'GEOPOL_BACKUP_TMP', 'GEOPOL_BACKUP_EXTRA', 'GEOPOL_KEEP_DAILY', 'GEOPOL_KEEP_WEEKLY',
             'GEOPOL_KEEP_MONTHLY'}
    assert names == known
    uncommented = {line.split('=', 1)[0] for line in lines if line and not line.startswith('#') and '=' in line}
    assert uncommented == {'RESTIC_REPOSITORY', 'RESTIC_PASSWORD_FILE'}           # le strict minimum est actif, le reste est facultatif
    for name in ('GEOPOL_KEEP_DAILY', 'RESTIC_LIMIT_UPLOAD', 'GEOPOL_BACKUP_EXTRA', 'GEOPOL_BACKUP_TMP', 'GEOPOL_BACKUP_STATE'):
        assert f'environ.get(\'{name}\')' in (ROOT / 'Flask' / 'modules' / 'backup' / 'offsite.py').read_text(encoding='utf-8') \
            or f"number('{name}'" in (ROOT / 'Flask' / 'modules' / 'backup' / 'offsite.py').read_text(encoding='utf-8')


def test_the_example_file_gives_a_working_minimal_configuration(tmp_path):
    values = {}
    for line in (UNITS / 'geopol-backup.env.example').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#') and '=' in line:
            key, _, value = line.partition('=')
            values[key] = value
    cfg = Config.from_env(values)
    assert cfg.repository == '/var/backups/geopol-restic-essai' and cfg.password_file == '/root/.config/geopol-backup/restic.pass'
