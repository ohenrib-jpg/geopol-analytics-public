"""
Flask/modules/backup/offsite.py
Sauvegarde HORS SERVEUR de GEOPOL : chiffrée et dédoublonnée par restic, vers la destination de votre choix (dossier local pour
l'essai, Google Drive via rclone, stockage objet S3 en Europe, SFTP...). La destination n'est qu'un réglage (`RESTIC_REPOSITORY`).

Ce que le passage sauvegarde (quatre composants, chacun avec son étiquette dans le dépôt restic) :
- `postgres` : `pg_dump` en format TEXTE (et non compressé : le dédoublonnage ne fonctionne que sur un texte stable, les envois
  suivants se réduisent à ce qui a changé), écrit dans un fichier temporaire, VÉRIFIÉ (code de retour, ligne de fin de
  `pg_dump`, taille) avant d'entrer dans le dépôt. Un `pg_dump` interrompu ne devient jamais un instantané qui a l'air valide ;
- `sqlite` : les fichiers `instance/*.db` copiés par l'API de sauvegarde de SQLite (copie cohérente pendant que les écrivains
  travaillent ; copier le fichier à la main pourrait donner une base corrompue) puis contrôlés (`PRAGMA quick_check`) ;
- `redis` : un RDB frais obtenu par `redis-cli --rdb` ;
- `config` : `.env`, unités systemd, configuration nginx, tâche cron existante.
`postgres` et `sqlite` sont CRITIQUES (leur échec donne le code de sortie 1) ; `redis` et `config` ne le sont pas (code 2).

Rétention et contrôle : le dimanche (ou avec `--prune`), `restic forget --prune` garde 7 jours, 4 semaines, 6 mois, puis
`restic check` relit 2 % des données du dépôt.

Fichiers : l'état du dernier passage est écrit dans `<état>/status.json` (publié aussi dans Redis, clé `backup:status`, 3 jours,
pour que la page d'état puisse afficher l'âge de la dernière sauvegarde) ; un verrou empêche deux passages simultanés ; aucun
secret n'est écrit dans le journal ni passé en argument de commande (la connexion PostgreSQL passe par des variables d'environnement).

Commandes : `run` (sauvegarde), `check` (contrôles préalables), `init` (crée le dépôt), `verify` (relit le dépôt et le dernier
instantané PostgreSQL), `status` (résumé du dernier passage).
    python -m Flask.modules.backup.offsite run
"""

import argparse
import fcntl
import glob
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

logger = logging.getLogger('geopol.backup')

COMPONENTS_CRITICAL = ('postgres', 'sqlite')
COMPONENTS_OTHER = ('redis', 'config')
TAGS = {'postgres': 'postgres', 'sqlite': 'sqlite', 'redis': 'redis', 'config': 'config'}
DUMP_NAME = 'geopol.sql'
DUMP_END_MARKER = b'PostgreSQL database dump complete'
MIN_FREE_BYTES = 2 * 1024 ** 3
QUICK_CHECK_LIMIT = 50000             # messages de PRAGMA quick_check lus par base (100 par défaut dans SQLite : trop peu pour trier)
NULL_FINDING = 'NULL value in '       # voir `check_copy`
IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
FREE_SPACE_FACTOR = 1.5               # place libre exigée : 1,5 fois la taille du dernier dump
STALE_HOURS = 36                      # un instantané PostgreSQL plus ancien est signalé
REDIS_KEY = 'backup:status'
REDIS_TTL = 3 * 86400
EXIT_OK, EXIT_CRITICAL, EXIT_OTHER, EXIT_LOCKED = 0, 1, 2, 3
DEFAULT_CONFIG_PATHS = ('/etc/systemd/system/*geopol*', '/etc/systemd/system/*celery*', '/etc/nginx/sites-available/*',
                        '/etc/cron.daily/geopol-pgdump')


# ---------------------------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------------------------

def parse_env_file(text: str) -> Dict[str, str]:
    """Fichier `.env` : `CLE=valeur`, `export CLE=valeur`, guillemets simples ou doubles, commentaires et lignes vides ignorés."""
    out: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        if line.startswith('export '):
            line = line[len('export '):].lstrip()
        key, _, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def pg_env_from_url(url: str) -> Dict[str, str]:
    """Variables d'environnement libpq d'une URL de connexion : le mot de passe ne figure jamais dans la ligne de commande.
    Reconnaît aussi `?host=/var/run/postgresql` (connexion par socket), `?port=` et `?sslmode=`."""
    parsed = urlparse(url)
    if parsed.scheme not in ('postgres', 'postgresql'):
        raise ValueError('DATABASE_URL illisible (attendu : postgresql://utilisateur:motdepasse@hôte:port/base)')
    query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
    env = {'PGDATABASE': unquote(parsed.path.lstrip('/'))}
    host = unquote(parsed.hostname) if parsed.hostname else query.get('host')
    if host:
        env['PGHOST'] = host
    port = parsed.port or query.get('port')
    if port:
        env['PGPORT'] = str(port)
    if parsed.username:
        env['PGUSER'] = unquote(parsed.username)
    if parsed.password:
        env['PGPASSWORD'] = unquote(parsed.password)
    if query.get('sslmode'):
        env['PGSSLMODE'] = query['sslmode']
    if not env['PGDATABASE']:
        raise ValueError('DATABASE_URL sans nom de base')
    return env


def mask_repository(repository: str) -> str:
    """Dépôt sans identifiants (`s3:https://clé:secret@hôte/...` -> `s3:https://hôte/...`)."""
    head, sep, tail = repository.partition('://')
    if sep and '@' in tail.split('/', 1)[0]:
        tail = tail.split('@', 1)[1]
    return head + sep + tail


@dataclass
class Config:
    repository: str
    password_file: str
    root: Path = Path('/var/www/geopol')
    database_url: str = ''
    redis_url: str = 'redis://localhost:6379/0'
    state_dir: Path = Path('/var/lib/geopol-backup')
    tmp_dir: Path = Path('/var/tmp/geopol-backup')
    host: str = 'geopol'
    keep_daily: int = 7
    keep_weekly: int = 4
    keep_monthly: int = 6
    prune_weekday: int = 6                       # dimanche (lundi = 0)
    check_subset: str = '2%'
    limit_upload_kib: Optional[int] = None
    config_paths: List[str] = field(default_factory=lambda: list(DEFAULT_CONFIG_PATHS))
    instance_dir: Optional[str] = None                      # GEOPOL_INSTANCE_DIR : dossier des bases SQLite hors de l'arborescence
    env: Dict[str, str] = field(default_factory=dict)       # environnement transmis à restic et rclone

    @classmethod
    def from_env(cls, environ: Optional[Dict[str, str]] = None) -> 'Config':
        environ = dict(os.environ if environ is None else environ)
        missing = [k for k in ('RESTIC_REPOSITORY', 'RESTIC_PASSWORD_FILE') if not environ.get(k)]
        if missing:
            raise ValueError('Réglage manquant : ' + ', '.join(missing) + ' (voir Flask/modules/backup/systemd/geopol-backup.env.example)')
        root = Path(environ.get('GEOPOL_ROOT') or '/var/www/geopol')
        app_env: Dict[str, str] = {}
        env_file = root / '.env'
        if env_file.is_file():
            app_env = parse_env_file(env_file.read_text(encoding='utf-8', errors='replace'))

        def number(name: str, default: int) -> int:
            value = environ.get(name)
            if value in (None, ''):
                return default
            try:
                return int(value)
            except ValueError:
                raise ValueError(f'{name} doit être un nombre entier : {value!r}')

        extra = [p for p in (environ.get('GEOPOL_BACKUP_EXTRA') or '').split(':') if p]
        limit = number('RESTIC_LIMIT_UPLOAD', 0)
        passed = {k: v for k, v in environ.items() if k.startswith(('RESTIC_', 'RCLONE_', 'AWS_', 'B2_', 'AZURE_', 'GOOGLE_'))
                  or k in ('PATH', 'HOME', 'TMPDIR', 'XDG_CACHE_HOME', 'XDG_CONFIG_HOME')}
        # sous systemd, un service sans utilisateur déclaré n'a pas toujours HOME : restic et rclone y rangent cache et jeton
        passed.setdefault('HOME', '/root')
        passed.setdefault('PATH', '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin')
        return cls(repository=environ['RESTIC_REPOSITORY'], password_file=environ['RESTIC_PASSWORD_FILE'], root=root,
                   database_url=environ.get('DATABASE_URL') or app_env.get('DATABASE_URL', ''),
                   redis_url=environ.get('REDIS_URL') or app_env.get('REDIS_URL') or 'redis://localhost:6379/0',
                   state_dir=Path(environ.get('GEOPOL_BACKUP_STATE') or '/var/lib/geopol-backup'),
                   tmp_dir=Path(environ.get('GEOPOL_BACKUP_TMP') or '/var/tmp/geopol-backup'),
                   host=environ.get('GEOPOL_BACKUP_HOST') or 'geopol',
                   keep_daily=number('GEOPOL_KEEP_DAILY', 7), keep_weekly=number('GEOPOL_KEEP_WEEKLY', 4),
                   keep_monthly=number('GEOPOL_KEEP_MONTHLY', 6), limit_upload_kib=limit or None,
                   config_paths=list(DEFAULT_CONFIG_PATHS) + extra,
                   instance_dir=environ.get('GEOPOL_INSTANCE_DIR') or app_env.get('GEOPOL_INSTANCE_DIR') or None, env=passed)


# ---------------------------------------------------------------------------------------------------------------
# Exécution des commandes
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Result:
    returncode: int
    stdout: str = ''
    stderr: str = ''


def run_command(cmd: List[str], env: Optional[Dict[str, str]] = None, input: Optional[str] = None,
                timeout: Optional[int] = None, stdout_path: Optional[Path] = None) -> Result:
    """Exécute une commande sans interpréteur de commandes ; l'environnement donné REMPLACE celui du processus. `stdout_path` :
    la sortie standard va dans ce fichier (privé, mode 600) au lieu de la mémoire : un dump de plusieurs gigaoctets."""
    try:
        if stdout_path is not None:
            fd = os.open(str(stdout_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'wb') as handle:
                done = subprocess.run(cmd, env=env, input=input.encode() if input else None, stdout=handle,
                                      stderr=subprocess.PIPE, text=False, timeout=timeout)
            return Result(done.returncode, '', (done.stderr or b'').decode('utf-8', 'replace'))
        done = subprocess.run(cmd, env=env, input=input, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return Result(127, '', f'commande introuvable : {cmd[0]}')
    except subprocess.TimeoutExpired:
        return Result(124, '', f'délai dépassé ({timeout} s) : {cmd[0]}')
    return Result(done.returncode, done.stdout or '', done.stderr or '')


Runner = Callable[..., Result]


def short(text: str, limit: int = 300) -> str:
    text = ' '.join((text or '').split())
    return text if len(text) <= limit else text[:limit] + '…'


def restic_cmd(cfg: Config, *args: str) -> List[str]:
    cmd = ['restic', '--repo', cfg.repository, '--password-file', cfg.password_file]
    if cfg.limit_upload_kib:
        cmd += ['--limit-upload', str(cfg.limit_upload_kib)]
    return cmd + list(args)


def restic_env(cfg: Config) -> Dict[str, str]:
    return dict(cfg.env)


def summary_of(stdout: str) -> dict:
    """Ligne de synthèse de `restic backup --json` (type `summary`) : instantané et volume ajouté."""
    out: dict = {}
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if doc.get('message_type') == 'summary':
            out = doc
    return out


@dataclass
class Component:
    name: str
    ok: bool = False
    critical: bool = False
    skipped: bool = False
    seconds: float = 0.0
    snapshot: Optional[str] = None
    data_added: Optional[int] = None
    source_bytes: Optional[int] = None
    note: Optional[str] = None
    error: Optional[str] = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def restic_backup(cfg: Config, run: Runner, comp: Component, tag: str, paths: List[str]) -> bool:
    done = run(restic_cmd(cfg, 'backup', '--json', '--tag', tag, '--host', cfg.host, *paths), env=restic_env(cfg))
    if done.returncode != 0:
        comp.error = f'restic backup a échoué (code {done.returncode}) : {short(done.stderr or done.stdout)}'
        return False
    info = summary_of(done.stdout)
    comp.snapshot = str(info.get('snapshot_id') or '')[:8] or None
    comp.data_added = info.get('data_added')
    if comp.source_bytes is None:                        # la taille mesurée avant l'envoi prime sur celle que restic rapporte
        comp.source_bytes = info.get('total_bytes_processed')
    return True


# ---------------------------------------------------------------------------------------------------------------
# Contrôles préalables
# ---------------------------------------------------------------------------------------------------------------

def preflight(cfg: Config, run: Runner, which=shutil.which) -> dict:
    """Ce qui doit être vrai avant une sauvegarde : outils présents, mot de passe lisible et privé, dépôt joignable."""
    problems: List[str] = []
    warnings: List[str] = []
    for tool in ('restic', 'pg_dump'):
        if not which(tool):
            problems.append(f'{tool} est introuvable (apt install {"restic" if tool == "restic" else "postgresql-client"})')
    if not cfg.database_url:
        problems.append('DATABASE_URL introuvable (ni dans l\'environnement ni dans le fichier .env de l\'application)')
    else:
        try:
            pg_env_from_url(cfg.database_url)
        except ValueError as exc:
            problems.append(str(exc))
    phrase_file = Path(cfg.password_file)
    if not phrase_file.is_file():
        problems.append(f'fichier de mot de passe introuvable : {cfg.password_file}')
    else:
        mode = phrase_file.stat().st_mode & 0o777
        if mode & 0o077:
            warnings.append(f'{cfg.password_file} est lisible par d\'autres comptes (mode {oct(mode)}) : chmod 600')
        if phrase_file.stat().st_size == 0:
            problems.append(f'{cfg.password_file} est vide')
    if not which('redis-cli'):
        warnings.append('redis-cli introuvable : le composant redis sera ignoré')
    if not problems and which('restic'):
        done = run(restic_cmd(cfg, 'cat', 'config'), env=restic_env(cfg), timeout=300)
        if done.returncode != 0:
            problems.append("le dépôt restic n'est pas joignable ou n'existe pas encore (python -m Flask.modules.backup.offsite init) : "
                            + short(done.stderr))
    return {'ok': not problems, 'problems': problems, 'warnings': warnings}


def init_repository(cfg: Config, run: Runner) -> dict:
    existing = run(restic_cmd(cfg, 'cat', 'config'), env=restic_env(cfg), timeout=300)
    if existing.returncode == 0:
        return {'ok': True, 'message': 'le dépôt existe déjà : rien à faire'}
    done = run(restic_cmd(cfg, 'init'), env=restic_env(cfg), timeout=600)
    if done.returncode != 0:
        return {'ok': False, 'message': 'restic init a échoué : ' + short(done.stderr or done.stdout)}
    return {'ok': True, 'message': 'dépôt créé'}


# ---------------------------------------------------------------------------------------------------------------
# Composants
# ---------------------------------------------------------------------------------------------------------------

def last_dump_size(cfg: Config) -> int:
    try:
        previous = json.loads((cfg.state_dir / 'status.json').read_text(encoding='utf-8'))
        return int(previous['components']['postgres'].get('source_bytes') or 0)
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def backup_postgres(cfg: Config, run: Runner, free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free) -> Component:
    comp = Component('postgres', critical=True)
    started = time.monotonic()
    dump = cfg.tmp_dir / DUMP_NAME
    try:
        pg_env = pg_env_from_url(cfg.database_url)
        needed = max(MIN_FREE_BYTES, int(FREE_SPACE_FACTOR * last_dump_size(cfg)))
        free = free_bytes(cfg.tmp_dir)
        if free < needed:
            comp.error = (f'place insuffisante dans {cfg.tmp_dir} : {free // 1024 ** 2} Mo libres, {needed // 1024 ** 2} Mo '
                          'nécessaires pour le fichier temporaire')
            return comp
        env = dict(cfg.env)
        env.update(pg_env)
        done = run(['pg_dump', '--format=plain', '--no-owner', '--no-privileges', f'--file={dump}'], env=env, timeout=3 * 3600)
        if done.returncode != 0:
            comp.error = f'pg_dump a échoué (code {done.returncode}) : {short(done.stderr)}'
            return comp
        if not dump.is_file() or dump.stat().st_size == 0:
            comp.error = "pg_dump n'a produit aucun fichier"
            return comp
        with open(dump, 'rb') as fh:
            fh.seek(max(0, dump.stat().st_size - 4096))
            tail = fh.read()
        if DUMP_END_MARKER not in tail:
            comp.error = "le fichier produit par pg_dump est tronqué (ligne de fin absente) : il n'est pas envoyé"
            return comp
        comp.source_bytes = dump.stat().st_size
        comp.ok = restic_backup(cfg, run, comp, TAGS['postgres'], [str(dump)])
    except ValueError as exc:
        comp.error = str(exc)
    except OSError as exc:
        comp.error = f'{type(exc).__name__}: {short(str(exc))}'
    finally:
        try:
            dump.unlink()
        except OSError:
            pass
        comp.seconds = round(time.monotonic() - started, 1)
    return comp


def sqlite_files(cfg: Config) -> List[Path]:
    """Bases SQLite de l'application (`instance/*.db`, `Flask/instance/*.db`, dossier `GEOPOL_INSTANCE_DIR`)."""
    dirs: List[Path] = []
    if cfg.instance_dir:
        dirs.append(Path(cfg.instance_dir))
    dirs += [cfg.root / 'instance', cfg.root / 'Flask' / 'instance']
    found, seen = [], set()
    for directory in dirs:
        for path in sorted(directory.glob('*.db')):
            if path.resolve() not in seen:
                seen.add(path.resolve())
                found.append(path)
    return found


def check_copy(db: sqlite3.Connection) -> tuple:
    """Verdict de `PRAGMA quick_check` sur une copie : (problèmes, avertissements).

    SQLite 3.45 (Ubuntu 24.04) signale « NULL value in table.colonne », une fois par ancienne ligne, pour toute colonne
    `NOT NULL DEFAULT x` ajoutée par `ALTER TABLE ... ADD COLUMN` (reproduit : les lignes se lisent normalement, aucune n'est
    NULL, et la signalisation disparaît dès que les lignes sont réécrites). C'est un avertissement : refuser la copie priverait de
    sauvegarde une base parfaitement lisible. Tout autre message (page abîmée, index incohérent, ...) reste un problème."""
    messages = [row[0] for row in db.execute(f'PRAGMA quick_check({QUICK_CHECK_LIMIT})')]
    if messages == ['ok']:
        return [], []
    problems = [m for m in messages if not m.startswith(NULL_FINDING)]
    warnings = []
    for message, count in Counter(m for m in messages if m.startswith(NULL_FINDING)).items():
        where = message[len(NULL_FINDING):]
        text = f'{message} (x{count}, colonne NOT NULL ajoutée par ALTER TABLE)'
        table, _, column = where.partition('.')
        if IDENTIFIER.match(table) and IDENTIFIER.match(column):
            # `IS NULL` serait réduit à « faux » par SQLite sur une colonne déclarée NOT NULL : typeof() lit réellement la valeur stockée
            real = db.execute(f'SELECT count(*) FROM "{table}" WHERE typeof("{column}") = \'null\'').fetchone()[0]
            text += f' : {real} valeur(s) réellement NULL' if real else ' : aucune valeur réellement NULL'
        warnings.append(text)
    if not problems and len(messages) >= QUICK_CHECK_LIMIT:
        warnings.append(f'contrôle limité aux {QUICK_CHECK_LIMIT} premiers messages')
    return problems, warnings


def backup_sqlite(cfg: Config, run: Runner) -> Component:
    """Copie chaque base par l'API de sauvegarde de SQLite, la contrôle, puis envoie les copies saines. Une base abîmée ne prive
    pas les autres de sauvegarde : l'instantané est alors PARTIEL et le composant en échec (code de sortie 1, relancé chaque nuit)."""
    comp = Component('sqlite', critical=True)
    started = time.monotonic()
    target = cfg.tmp_dir / 'sqlite'
    try:
        files = sqlite_files(cfg)
        if not files:
            comp.ok, comp.skipped, comp.note = True, True, 'aucune base SQLite trouvée'
            return comp
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, mode=0o700)
        failures: List[str] = []
        warnings: List[str] = []
        saved: List[Path] = []
        total = 0
        for path in files:
            try:
                relative = path.resolve().relative_to(cfg.root.resolve())
            except ValueError:
                relative = Path('externe') / path.name
            copy = target / relative                             # le chemin relatif évite que deux dossiers `instance` se mélangent
            copy.parent.mkdir(parents=True, exist_ok=True)
            bad = True                                           # reste vrai tant que la copie n'a pas passé son contrôle
            try:
                source = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=60)
                try:
                    destination = sqlite3.connect(str(copy))
                    try:
                        source.backup(destination)
                        problems, notes = check_copy(destination)
                    finally:
                        destination.close()
                finally:
                    source.close()
                if problems:
                    failures.append(f'{path.name} : contrôle d\'intégrité de la copie : {short(problems[0], 120)}'
                                    + (f' (+{len(problems) - 1} autre(s))' if len(problems) > 1 else ''))
                else:
                    bad = False
                    saved.append(path)
                    total += copy.stat().st_size
                    warnings += [f'{path.name} : {n}' for n in notes]
            except sqlite3.Error as exc:
                failures.append(f'{path.name} : {short(str(exc), 160)}')
            if bad:
                for leftover in (copy, Path(str(copy) + '-journal')):          # jamais de copie douteuse dans l'instantané
                    try:
                        leftover.unlink()
                    except OSError:
                        pass
        restic_ok = False
        if saved:
            comp.source_bytes = total
            restic_ok = restic_backup(cfg, run, comp, TAGS['sqlite'], [str(target)])
        errors = list(failures)
        if saved and not restic_ok:
            errors.append(comp.error or 'restic backup a échoué')
        if failures:
            errors.append(f'instantané partiel : {len(saved)} base(s) sur {len(files)}' if saved and restic_ok
                          else 'aucun instantané « sqlite » envoyé')
        comp.error = ' ; '.join(errors) or None
        comp.ok = bool(saved) and restic_ok and not failures
        comp.note = f'{len(saved)} base(s) : ' + ', '.join(p.name for p in saved) + ''.join(f' ; avertissement : {w}' for w in warnings)
    except OSError as exc:
        comp.error = f'{type(exc).__name__}: {short(str(exc))}'
    finally:
        shutil.rmtree(target, ignore_errors=True)
        comp.seconds = round(time.monotonic() - started, 1)
    return comp


def backup_redis(cfg: Config, run: Runner, which=shutil.which) -> Component:
    comp = Component('redis')
    started = time.monotonic()
    rdb = cfg.tmp_dir / 'redis.rdb'
    try:
        if not which('redis-cli'):
            comp.ok, comp.skipped, comp.note = True, True, 'redis-cli introuvable : ignoré'
            return comp
        done = run(['redis-cli', '-u', cfg.redis_url, '--rdb', str(rdb)], env=dict(cfg.env), timeout=1800)
        if done.returncode != 0:
            comp.error = f'redis-cli --rdb a échoué (code {done.returncode}) : {short(done.stderr or done.stdout)}'
            return comp
        if not rdb.is_file() or rdb.stat().st_size == 0 or rdb.read_bytes()[:5] != b'REDIS':
            comp.error = "le fichier obtenu n'est pas un RDB valide"
            return comp
        comp.source_bytes = rdb.stat().st_size
        comp.ok = restic_backup(cfg, run, comp, TAGS['redis'], [str(rdb)])
    except OSError as exc:
        comp.error = f'{type(exc).__name__}: {short(str(exc))}'
    finally:
        try:
            rdb.unlink()
        except OSError:
            pass
        comp.seconds = round(time.monotonic() - started, 1)
    return comp


def config_paths(cfg: Config) -> List[str]:
    found: List[str] = []
    for pattern in [str(cfg.root / '.env')] + cfg.config_paths:
        for match in sorted(glob.glob(pattern)):
            if match not in found and match != cfg.password_file:
                found.append(match)
    return found


def backup_config(cfg: Config, run: Runner) -> Component:
    comp = Component('config')
    started = time.monotonic()
    try:
        paths = config_paths(cfg)
        if not paths:
            comp.ok, comp.skipped, comp.note = True, True, 'aucun fichier de configuration trouvé'
            return comp
        comp.note = f'{len(paths)} fichier(s)'
        comp.ok = restic_backup(cfg, run, comp, TAGS['config'], paths)
    finally:
        comp.seconds = round(time.monotonic() - started, 1)
    return comp


def maintenance(cfg: Config, run: Runner, today: datetime, force: bool = False, skip: bool = False) -> Component:
    comp = Component('maintenance')
    started = time.monotonic()
    try:
        if skip or not (force or today.weekday() == cfg.prune_weekday):
            comp.ok, comp.skipped, comp.note = True, True, 'rétention et contrôle : le dimanche'
            return comp
        forget = run(restic_cmd(cfg, 'forget', '--host', cfg.host, '--group-by', 'host,tags',
                                '--keep-daily', str(cfg.keep_daily), '--keep-weekly', str(cfg.keep_weekly),
                                '--keep-monthly', str(cfg.keep_monthly), '--prune'), env=restic_env(cfg), timeout=4 * 3600)
        if forget.returncode != 0:
            comp.error = f'restic forget a échoué (code {forget.returncode}) : {short(forget.stderr or forget.stdout)}'
            return comp
        check = run(restic_cmd(cfg, 'check', f'--read-data-subset={cfg.check_subset}'), env=restic_env(cfg), timeout=4 * 3600)
        if check.returncode != 0:
            comp.error = f'restic check signale un problème (code {check.returncode}) : {short(check.stderr or check.stdout)}'
            return comp
        comp.ok = True
        comp.note = f'conservé : {cfg.keep_daily} jours, {cfg.keep_weekly} semaines, {cfg.keep_monthly} mois ; contrôle de {cfg.check_subset}'
    finally:
        comp.seconds = round(time.monotonic() - started, 1)
    return comp


# ---------------------------------------------------------------------------------------------------------------
# Passage complet
# ---------------------------------------------------------------------------------------------------------------

def previous_status(cfg: Config) -> dict:
    try:
        return json.loads((cfg.state_dir / 'status.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def build_status(cfg: Config, components: List[Component], started: datetime, seconds: float, previous: dict,
                 preflight_result: Optional[dict] = None) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    critical_failed = [c.name for c in components if c.critical and not c.ok]
    other_failed = [c.name for c in components if not c.critical and not c.ok]
    last_success = dict((previous.get('last_success') or {}))
    for c in components:
        if c.ok and not c.skipped:
            last_success[c.name] = now
    exit_code = EXIT_CRITICAL if critical_failed else EXIT_OTHER if other_failed else EXIT_OK
    return {'generated_at': now, 'started_at': started.isoformat(), 'ok': exit_code == EXIT_OK, 'exit_code': exit_code,
            'seconds': round(seconds, 1), 'repository': mask_repository(cfg.repository), 'host': cfg.host,
            'critical_failed': critical_failed, 'other_failed': other_failed,
            'components': {c.name: c.as_dict() for c in components}, 'last_success': last_success,
            'warnings': (preflight_result or {}).get('warnings', [])}


def write_status(cfg: Config, status: dict) -> None:
    cfg.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = cfg.state_dir / 'status.json'
    partial = target.with_suffix('.tmp')
    partial.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(partial, target)


def publish_status(cfg: Config, run: Runner, status: dict) -> bool:
    """Copie de l'état dans Redis pour la page d'état de l'application ; un échec ne change pas le résultat de la sauvegarde."""
    brief = {k: status[k] for k in ('generated_at', 'ok', 'exit_code', 'seconds', 'critical_failed', 'other_failed', 'last_success')}
    brief['components'] = {n: {'ok': c['ok'], 'skipped': c['skipped'], 'snapshot': c['snapshot'], 'error': c['error']}
                           for n, c in status['components'].items()}
    try:
        done = run(['redis-cli', '-u', cfg.redis_url, '-x', 'SETEX', REDIS_KEY, str(REDIS_TTL)],
                   env=dict(cfg.env), input=json.dumps(brief, ensure_ascii=False), timeout=60)
        return done.returncode == 0
    except Exception as exc:                           # noqa: BLE001 : jamais bloquant
        logger.warning('[SAUVEGARDE] état non publié dans Redis : %s', exc)
        return False


class Locked(Exception):
    pass


def acquire_lock(cfg: Config):
    cfg.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = open(cfg.state_dir / 'lock', 'w')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise Locked()
    return handle


def run_backup(cfg: Config, run: Runner = run_command, now: Optional[datetime] = None, force_prune: bool = False,
               no_prune: bool = False, which=shutil.which) -> dict:
    """Un passage : contrôles préalables, quatre composants, rétention le dimanche, état. Rend l'état (avec `exit_code`)."""
    started = now or datetime.now(timezone.utc)
    t0 = time.monotonic()
    os.umask(0o077)                                              # fichiers temporaires privés : la base contient des comptes
    previous = previous_status(cfg)
    check = preflight(cfg, run, which)
    components: List[Component] = []
    if not check['ok']:
        failed = Component('preflight', critical=True, error=' ; '.join(check['problems']))
        components.append(failed)
    else:
        cfg.tmp_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(cfg.tmp_dir, 0o700)
        # `which` suit jusqu'au composant redis : les contrôles préalables et l'étape doivent voir les mêmes outils
        components.append(backup_postgres(cfg, run))
        components.append(backup_sqlite(cfg, run))
        components.append(backup_redis(cfg, run, which))
        components.append(backup_config(cfg, run))
        components.append(maintenance(cfg, run, started, force=force_prune, skip=no_prune))
    status = build_status(cfg, components, started, time.monotonic() - t0, previous, check)
    try:
        write_status(cfg, status)
    except OSError as exc:
        logger.error('[SAUVEGARDE] état non écrit : %s', exc)
    publish_status(cfg, run, status)
    return status


# ---------------------------------------------------------------------------------------------------------------
# Vérification et lecture de l'état
# ---------------------------------------------------------------------------------------------------------------

def snapshot_ages(cfg: Config, run: Runner, now: Optional[datetime] = None) -> Dict[str, dict]:
    """Dernier instantané de chaque étiquette : {étiquette: {'id', 'time', 'age_hours'}}."""
    now = now or datetime.now(timezone.utc)
    done = run(restic_cmd(cfg, 'snapshots', '--json', '--latest', '1', '--group-by', 'tags'), env=restic_env(cfg), timeout=600)
    if done.returncode != 0:
        raise RuntimeError('restic snapshots a échoué : ' + short(done.stderr or done.stdout))
    out: Dict[str, dict] = {}
    for group in json.loads(done.stdout or '[]'):
        for snap in group.get('snapshots') or []:
            when = datetime.fromisoformat(snap['time'].replace('Z', '+00:00'))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            for tag in snap.get('tags') or []:
                previous = out.get(tag)
                if previous is None or when > previous['_when']:
                    out[tag] = {'id': str(snap.get('short_id') or snap.get('id', ''))[:8], 'time': when.isoformat(),
                                'age_hours': round((now - when).total_seconds() / 3600, 1), '_when': when}
    for value in out.values():
        value.pop('_when', None)
    return out


def scan_dump(path: Path) -> dict:
    """Lit un dump texte en flux : taille, nombre de `CREATE TABLE` et de `COPY`, présence de la ligne de fin de pg_dump."""
    tables = copies = 0
    complete = False
    size = path.stat().st_size if path.exists() else 0
    if size:
        with open(path, 'rb') as fh:
            for line in fh:
                if line.startswith(b'CREATE TABLE '):
                    tables += 1
                elif line.startswith(b'COPY '):
                    copies += 1
                elif line.startswith(b'--') and DUMP_END_MARKER in line:
                    complete = True
    return {'size': size, 'tables': tables, 'copies': copies, 'complete': complete}


def verify(cfg: Config, run: Runner, now: Optional[datetime] = None) -> dict:
    """Relit le dépôt (5 % des données), contrôle l'âge de chaque dernier instantané et RESTAURE le dernier dump PostgreSQL dans
    un fichier temporaire pour vérifier qu'il est complet. La restauration complète dans une base jetable est décrite dans le guide."""
    problems: List[str] = []
    notes: List[str] = []
    check = run(restic_cmd(cfg, 'check', '--read-data-subset=5%'), env=restic_env(cfg), timeout=4 * 3600)
    if check.returncode != 0:
        problems.append('restic check signale un problème : ' + short(check.stderr or check.stdout))
    else:
        notes.append('dépôt contrôlé (5 % des données relues)')
    try:
        ages = snapshot_ages(cfg, run, now)
    except (RuntimeError, ValueError, KeyError) as exc:
        ages = {}
        problems.append(str(exc))
    for tag in ('postgres', 'sqlite'):
        if tag not in ages:
            problems.append(f'aucun instantané « {tag} » dans le dépôt')
        elif ages[tag]['age_hours'] > STALE_HOURS:
            problems.append(f'dernier instantané « {tag} » vieux de {ages[tag]["age_hours"]} h (plus de {STALE_HOURS} h)')
    if 'postgres' in ages:
        cfg.tmp_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        restored = cfg.tmp_dir / 'verify.sql'
        try:
            os.umask(0o077)
            dumped = run(restic_cmd(cfg, 'dump', '--tag', 'postgres', 'latest', str(cfg.tmp_dir / DUMP_NAME)), env=restic_env(cfg),
                         timeout=4 * 3600, stdout_path=restored)
            if dumped.returncode != 0:
                problems.append('restauration du dump impossible : ' + short(dumped.stderr))
            else:
                scan = scan_dump(restored)
                if not scan['size']:
                    problems.append('le dump restauré est vide')
                elif not scan['complete']:
                    problems.append('le dump restauré est tronqué (ligne de fin absente)')
                else:
                    notes.append(f"dump restauré : {scan['size'] // 1024 ** 2} Mo, {scan['tables']} tables, "
                                 f"{scan['copies']} copies de données, ligne de fin présente")
        finally:
            try:
                restored.unlink()
            except OSError:
                pass
    return {'ok': not problems, 'problems': problems, 'notes': notes, 'snapshots': ages}


def render_status(status: dict, now: Optional[datetime] = None) -> str:
    if not status:
        return 'Aucun passage enregistré.'
    now = now or datetime.now(timezone.utc)
    lines = [f"Dernier passage : {status['generated_at']} ({status['seconds']} s) -> "
             f"{'OK' if status['ok'] else 'PROBLÈME (code ' + str(status['exit_code']) + ')'} ; dépôt : {status['repository']}"]
    for name, c in status['components'].items():
        state = 'ignoré' if c.get('skipped') else 'ok' if c['ok'] else 'ÉCHEC'
        extra = ''
        if c.get('snapshot'):
            extra += f" instantané {c['snapshot']}"
        if c.get('data_added') is not None:
            extra += f", {c['data_added'] // 1024 ** 2} Mo ajoutés"
        if c.get('source_bytes'):
            extra += f", source {c['source_bytes'] // 1024 ** 2} Mo"
        lines.append(f"  {name:<12} {state:<7} {c['seconds']:>7} s{extra}" + (f" — {c['error']}" if c.get('error') else '')
                     + (f" ({c['note']})" if c.get('note') and c['ok'] else ''))
    for name, when in sorted((status.get('last_success') or {}).items()):
        try:
            age = (now - datetime.fromisoformat(when)).total_seconds() / 3600
            lines.append(f'  dernier succès de {name} : il y a {age:.1f} h')
        except ValueError:
            pass
    lines += [f'  avertissement : {w}' for w in status.get('warnings') or []]
    return '\n'.join(lines)


# ---------------------------------------------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None, run: Runner = run_command, environ: Optional[Dict[str, str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('command', choices=['run', 'check', 'init', 'verify', 'status'])
    parser.add_argument('--prune', action='store_true', help='force la rétention et le contrôle même hors dimanche')
    parser.add_argument('--no-prune', action='store_true', help='saute la rétention et le contrôle')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    try:
        cfg = Config.from_env(environ)
    except ValueError as exc:
        print(f'[SAUVEGARDE] {exc}', file=sys.stderr)
        return EXIT_CRITICAL
    if args.command == 'status':
        print(render_status(previous_status(cfg)))
        return EXIT_OK
    if args.command == 'check':
        result = preflight(cfg, run)
        for problem in result['problems']:
            print(f'PROBLÈME : {problem}')
        for warning in result['warnings']:
            print(f'avertissement : {warning}')
        print('Contrôles préalables : ' + ('OK' if result['ok'] else 'ÉCHEC'))
        return EXIT_OK if result['ok'] else EXIT_CRITICAL
    if args.command == 'init':
        result = init_repository(cfg, run)
        print(result['message'])
        return EXIT_OK if result['ok'] else EXIT_CRITICAL
    if args.command == 'verify':
        result = verify(cfg, run)
        for note in result['notes']:
            print(f'ok : {note}')
        for tag, snap in sorted(result['snapshots'].items()):
            print(f"instantané {tag:<9} {snap['id']}  {snap['time']}  ({snap['age_hours']} h)")
        for problem in result['problems']:
            print(f'PROBLÈME : {problem}')
        print('Vérification : ' + ('OK' if result['ok'] else 'ÉCHEC'))
        return EXIT_OK if result['ok'] else EXIT_CRITICAL
    try:
        lock = acquire_lock(cfg)
    except Locked:
        print('[SAUVEGARDE] un passage est déjà en cours', file=sys.stderr)
        return EXIT_LOCKED
    try:
        status = run_backup(cfg, run, force_prune=args.prune, no_prune=args.no_prune)
    finally:
        lock.close()
    print(render_status(status))
    return status['exit_code']


if __name__ == '__main__':
    sys.exit(main())
