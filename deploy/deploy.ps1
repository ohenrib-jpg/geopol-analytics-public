<#
.SYNOPSIS
  Deploie GEOPOL Analytics sur le serveur : seuls les fichiers modifies depuis
  le dernier deploiement sont envoyes, avec sauvegarde et retour arriere.

.DESCRIPTION
  A lancer sous Windows, depuis le dossier du projet (depot git).

  1. Recupere la version a deployer sur GitHub (origin/main par defaut).
  2. Lit sur le serveur la version actuellement deployee (fichier .deployed_commit).
     Premier deploiement : base = etat de main avant la PR Investo-Meter (0c4f70f).
  3. Envoie uniquement les fichiers modifies entre ces deux versions.
  4. Apercu avant toute ecriture. Pour chaque fichier, le serveur compare sa
     version avec l'ancienne et la nouvelle :
       - fichier modifie directement sur le serveur -> signale, jamais ecrase sans accord ;
       - syntaxe Python / JSON verifiee avant d'ecrire.
  5. Sauvegarde (/var/backups/geopol-deploy/<date>), ecriture, redemarrage des
     services gunicorn / celery / beat detectes, verification HTTP, puis envoi
     des taches de recalcul (classification Tech, board, Facteur Z).

  Ne touche jamais a : requirements / pip, .env, instance/, static/data/, base de donnees.
  Si requirements.txt a change, le script s'arrete (option -AllowRequirementsChange).

.EXAMPLE
  .\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR -DryRun
  Apercu seul : rien n'est modifie sur le serveur.

.EXAMPLE
  .\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR
  Deploiement avec confirmation.

.EXAMPLE
  .\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR -Yes
  Sans question (mode non interactif) : s'arrete si un fichier a ete modifie sur le serveur
  (voir -OnConflict). Necessite une cle SSH (pas de mot de passe).

.EXAMPLE
  .\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR -Rollback
  Restaure la derniere sauvegarde et redemarre les services.

.NOTES
  Lancement si PowerShell bloque les scripts :
    powershell -ExecutionPolicy Bypass -File .\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR -DryRun
  Serveur par defaut : variable d'environnement GEOPOL_SSH (ex. root@203.0.113.10).
  Script place hors du projet : -ProjectDir C:\chemin\vers\geopol-analytics
  Avant la fusion de la PR sur GitHub : -Ref origin/dev/zen-gates-ocg1lj
#>
[CmdletBinding()]
param(
    [string]$Server = $env:GEOPOL_SSH,
    [int]$Port = 22,
    [string]$IdentityFile = '',
    [string]$AppDir = '/var/www/geopol',
    [string]$Ref = 'origin/main',
    [string]$Since = '',
    [switch]$DryRun,
    [switch]$Yes,
    [ValidateSet('Abort', 'Skip', 'Overwrite')]
    [string]$OnConflict = 'Abort',
    [switch]$NoRestart,
    [switch]$NoWarm,
    [switch]$AllowRequirementsChange,
    [switch]$Rollback,
    [string]$Backup = 'last',
    [switch]$ListBackups,
    [string]$PublicUrl = 'https://geopolanalytics.fr/investo-meter/',
    [string]$ProjectDir = ''
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# Base du tout premier deploiement : main avant la PR Investo-Meter
$FirstDeployBase = '0c4f70f05d650eae55ccc2db943bd036cf7e1932'
# Jamais envoyes sur le serveur
# Fichiers propres a l'integration continue (GitHub) : jamais copies sur le serveur, jamais pris pour ses dependances
$ExcludedPrefixes = @('deploy/', '.github/', 'requirements-ci.txt')

$script:RemotePy = @'
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Partie serveur du deploiement GEOPOL Analytics.
Envoyee et lancee par deploy.ps1 (ne pas lancer a la main, sauf " list ").

  preview  : compare les fichiers du serveur avec la version deployee (aucune ecriture)
  apply    : sauvegarde, ecrit les fichiers, redemarre les services, verifie
  rollback : restaure une sauvegarde (la derniere par defaut)
  list     : liste les sauvegardes
  cleanup  : supprime les fichiers temporaires d'un deploiement abandonne

Chaque ligne de sortie est " TYPE|champ|champ " : deploy.ps1 la met en forme.
Bibliotheque standard uniquement (Python 3.8+).
"""

import argparse
import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time

BACKUP_ROOT = '/var/backups/geopol-deploy'
MARKER = '.deployed_commit'
KEEP_BACKUPS = 10
LOCK_FILE = '/tmp/geopol-deploy.lock'
HEALTH_PATH = '/investo-meter/api/sectors'
HEALTH_TIMEOUT_S = 240          # gunicorn pre-charge ACLED/GDELT avant de repondre
DEFAULT_BROKER = 'redis://localhost:6379/0'   # meme defaut que Flask/celery_app.py
WARM_TASKS = [
    # (nom Celery, queue) - envoyees apres redemarrage
    ('Flask.tasks.ticker_tasks.classify_unclassified_tickers', 'data'),  # migration secteur Tech
    ('geopol.investo.precompute_board', 'data'),                          # enchaine precompute_sectors
    ('geopol.investo.precompute_facteur_z', 'data'),
]
RESTART_ORDER = {'worker': 0, 'beat': 1, 'web': 2}


# ----------------------------------------------------------------- sortie

def out(*parts):
    print('|'.join(str(p).replace('|', '/').replace('\n', ' ').replace('\r', '') for p in parts),
          flush=True)


def step(msg):
    out('STEP', msg)


def warn(msg):
    out('WARN', msg)


def fail(msg, code=1):
    out('ERR', msg)
    sys.exit(code)


# ----------------------------------------------------------------- fichiers

def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def digest(path, normalize=False):
    data = read_bytes(path)
    if normalize:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def same_content(a, b):
    """Contenu identique, a la fin de ligne pres (CRLF / LF)."""
    if not (os.path.isfile(a) and os.path.isfile(b)):
        return False
    return digest(a) == digest(b) or digest(a, True) == digest(b, True)


def git_blob_ids(path):
    """Identifiants git (brut et normalise LF) : deploy.ps1 cherche s'ils
    correspondent a une ancienne version connue de git."""
    data = read_bytes(path)
    ids = []
    for d in (data, data.replace(b'\r\n', b'\n')):
        ids.append(hashlib.sha1(b'blob %d\0' % len(d) + d).hexdigest())
    return ids


def safe_rel(path):
    """Chemin relatif sans " .. " ni chemin absolu."""
    norm = os.path.normpath(path)
    if os.path.isabs(norm) or norm.startswith('..') or '/../' in '/' + norm + '/':
        fail('Chemin refuse dans le manifeste : %s' % path)
    return norm


def owner_of(path):
    st = os.stat(path)
    return st.st_uid, st.st_gid


def chown_quiet(path, uid, gid):
    try:
        os.chown(path, uid, gid)
    except OSError:
        pass


def makedirs_owned(path, uid, gid, created):
    """mkdir -p en donnant les nouveaux dossiers au proprietaire de l'application."""
    missing = []
    p = path
    while p and not os.path.isdir(p):
        missing.append(p)
        p = os.path.dirname(p)
    for d in reversed(missing):
        os.mkdir(d, 0o755)
        chown_quiet(d, uid, gid)
        created.append(d)


# ----------------------------------------------------------------- espace de travail

class Workspace:
    def __init__(self, stamp):
        if not re.match(r'^[0-9]{8}-[0-9]{6}$', stamp):
            fail('Identifiant de deploiement invalide : %s' % stamp)
        self.stamp = stamp
        self.dir = '/tmp/geopol-deploy-%s' % stamp
        self.new = os.path.join(self.dir, 'new')
        self.old = os.path.join(self.dir, 'old')
        self.manifest = os.path.join(self.dir, 'manifest.tsv')

    def upload(self, name):
        return '/tmp/gd-%s-%s' % (self.stamp, name)

    def prepare(self):
        """Range les fichiers envoyes par scp et extrait les archives (idempotent)."""
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        for name, dest in (('manifest.tsv', self.manifest),
                           ('new.tar.gz', os.path.join(self.dir, 'new.tar.gz')),
                           ('old.tar.gz', os.path.join(self.dir, 'old.tar.gz'))):
            src = self.upload(name)
            if os.path.exists(src):
                shutil.move(src, dest)
        if not os.path.exists(self.manifest):
            fail('Manifeste introuvable (%s) : relancez deploy.ps1' % self.manifest)
        for arch, target in (('new.tar.gz', self.new), ('old.tar.gz', self.old)):
            path = os.path.join(self.dir, arch)
            os.makedirs(target, exist_ok=True)
            if os.path.exists(path) and not os.listdir(target):
                with tarfile.open(path, 'r:gz') as tar:
                    try:
                        tar.extractall(target, filter='data')
                    except TypeError:           # Python < 3.8.17 : pas de filtre
                        tar.extractall(target)

    def entries(self):
        rows = []
        with open(self.manifest, encoding='utf-8') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue
                status, _, path = line.partition('\t')
                rows.append((status[:1], safe_rel(path)))
        return rows

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)
        for name in ('manifest.tsv', 'new.tar.gz', 'old.tar.gz', 'remote.py'):
            try:
                os.remove(self.upload(name))
            except OSError:
                pass


# ----------------------------------------------------------------- classement

def classify(ws, appdir):
    """Compare, fichier par fichier, le serveur avec l'ancienne (base) et la nouvelle version.

    UPDATE   serveur = ancienne version       -> remplace
    CREATE   nouveau fichier                   -> cree
    ABSENT   modifie dans git mais absent ici  -> cree
    DELETE   supprime dans git, serveur = ancienne version -> deplace dans la sauvegarde
    SAME     deja a jour
    CONFLICT / CONFLICT_DEL : le serveur n'a ni l'ancienne ni la nouvelle version
    """
    plan = []
    for status, rel in ws.entries():
        cur = os.path.join(appdir, rel)
        new = os.path.join(ws.new, rel)
        old = os.path.join(ws.old, rel)
        exists = os.path.lexists(cur)
        if status == 'D':
            if not exists:
                cat = 'SAME'
            elif same_content(cur, old):
                cat = 'DELETE'
            else:
                cat = 'CONFLICT_DEL'
        else:
            if not os.path.isfile(new):
                fail('Fichier manquant dans l\'archive : %s' % rel)
            if not exists:
                cat = 'CREATE' if status == 'A' else 'ABSENT'
            elif same_content(cur, new):
                cat = 'SAME'
            elif status != 'A' and same_content(cur, old):
                cat = 'UPDATE'
            else:
                cat = 'CONFLICT'
        blobs = git_blob_ids(cur) if cat.startswith('CONFLICT') and os.path.isfile(cur) else []
        plan.append({'rel': rel, 'status': status, 'cat': cat, 'blobs': blobs})
    return plan


def check_sources(ws, plan):
    """Syntaxe Python et JSON des fichiers qui vont etre ecrits."""
    errors = 0
    for item in plan:
        if item['cat'] in ('SAME', 'DELETE', 'CONFLICT_DEL'):
            continue
        path = os.path.join(ws.new, item['rel'])
        if item['rel'].endswith('.py'):
            try:
                compile(read_bytes(path), item['rel'], 'exec')
            except SyntaxError as e:
                out('CHECK', 'PYERR', item['rel'], 'ligne %s : %s' % (e.lineno, e.msg))
                errors += 1
        elif item['rel'].endswith('.json'):
            try:
                json.loads(read_bytes(path).decode('utf-8-sig'))
            except ValueError as e:
                out('CHECK', 'JSONERR', item['rel'], str(e)[:120])
                errors += 1
    return errors


# ----------------------------------------------------------------- services systemd

def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 1, stdout=str(e))


def systemd_units():
    r = run(['systemctl', 'list-units', '--type=service', '--all', '--no-legend', '--plain',
             '--no-pager'])
    if r.returncode != 0:
        return []
    names = [line.split()[0] for line in r.stdout.splitlines() if line.strip()]
    names = [n for n in names if n.endswith('.service')]
    if not names:
        return []
    props = ['Id', 'ExecStart', 'WorkingDirectory', 'ActiveState', 'Environment',
             'EnvironmentFiles']
    r = run(['systemctl', 'show', '--no-pager'] + ['-p' + p for p in props] + names, timeout=120)
    units = []
    for block in r.stdout.split('\n\n'):
        d = {}
        for line in block.splitlines():
            k, sep, v = line.partition('=')
            if sep:
                d[k] = v
        if d.get('Id'):
            units.append(d)
    return units


def app_services(appdir):
    """Services gunicorn / celery de l'application (ceux qui citent son dossier en priorite)."""
    found = []
    for u in systemd_units():
        low = u.get('ExecStart', '').lower()
        where = ' '.join((u.get('ExecStart', ''), u.get('WorkingDirectory', ''),
                          u.get('EnvironmentFiles', '')))
        if 'gunicorn' in low:
            kind = 'web'
        elif 'celery' in low and re.search(r'\bbeat\b', low):
            kind = 'beat'
        elif 'celery' in low:
            kind = 'worker'
        elif appdir in where:
            kind = 'other'
        else:
            continue
        u['kind'] = kind
        u['mine'] = appdir in where
        found.append(u)
    mine = [u for u in found if u['mine']]
    return mine or found


def report_services(units):
    for u in units:
        out('SVC', u['kind'], u['Id'], u.get('ActiveState', '?'))


def restart_services(units):
    todo = sorted((u for u in units if u['kind'] in RESTART_ORDER and u.get('ActiveState') == 'active'),
                  key=lambda u: RESTART_ORDER[u['kind']])
    if not todo:
        warn('Aucun service gunicorn / celery actif detecte : redemarrez-les a la main.')
        return False
    ok = True
    for u in todo:
        step('Redemarrage de %s (%s)' % (u['Id'], u['kind']))
        r = run(['systemctl', 'restart', u['Id']], timeout=300)
        state = 'failed'
        for _ in range(30):
            s = run(['systemctl', 'is-active', u['Id']]).stdout.strip()
            if s == 'active':
                state = 'active'
                break
            if s == 'failed':
                break
            time.sleep(2)
        out('SVC', u['kind'], u['Id'], state if r.returncode == 0 else 'failed')
        if state != 'active' or r.returncode != 0:
            ok = False
            for line in run(['journalctl', '-u', u['Id'], '-n', '25', '--no-pager'],
                            timeout=30).stdout.splitlines()[-25:]:
                out('LOG', u['Id'], line)
    return ok


def bind_address(appdir, units):
    for u in units:
        if u['kind'] == 'web':
            m = re.search(r'(?:--bind|-b)[ =]([^ ;]+)', u.get('ExecStart', ''))
            if m:
                return m.group(1)
    try:
        with open(os.path.join(appdir, 'gunicorn.conf.py'), encoding='utf-8') as f:
            m = re.search(r'^bind\s*=\s*[\'"]([^\'"]+)', f.read(), re.M)
            if m:
                return m.group(1)
    except OSError:
        pass
    return '127.0.0.1:5000'


def http_get(bind, path, timeout=10):
    if bind.startswith('unix:'):
        sock_path = bind[5:]

        class UnixConn(http.client.HTTPConnection):
            def connect(self):
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(timeout)
                self.sock.connect(sock_path)
        conn = UnixConn('localhost', timeout=timeout)
    else:
        host, _, port = bind.rpartition(':')
        host = host.strip('[]') or '127.0.0.1'
        if host in ('0.0.0.0', '::'):
            host = '127.0.0.1'
        conn = http.client.HTTPConnection(host, int(port or 80), timeout=timeout)
    try:
        conn.request('GET', path, headers={'Host': 'localhost'})
        resp = conn.getresponse()
        return resp.status, resp.read(2000)
    finally:
        conn.close()


def health_check(bind):
    step('Verification HTTP de l\'application (%s%s)' % (bind, HEALTH_PATH))
    deadline = time.time() + HEALTH_TIMEOUT_S
    last = 'pas de reponse'
    while time.time() < deadline:
        try:
            status, body = http_get(bind, HEALTH_PATH)
            if status == 200 and b'"success"' in body:
                out('HTTP', 'ok', status)
                return True
            last = 'HTTP %s' % status
        except OSError as e:
            last = str(e)
        time.sleep(5)
    out('HTTP', 'fail', last)
    return False


def venv_python(units):
    for kind in ('worker', 'web', 'beat'):
        for u in units:
            if u['kind'] != kind:
                continue
            m = re.search(r'path=([^ ;]+)', u.get('ExecStart', ''))
            if m:
                d = os.path.dirname(m.group(1))
                for name in ('python', 'python3'):
                    p = os.path.join(d, name)
                    if os.path.exists(p):
                        return p
    return shutil.which('python3') or 'python3'


def broker_env(appdir, units):
    env = dict(os.environ)
    files = [os.path.join(appdir, '.env')]
    for u in units:
        files += re.findall(r'(/[^ ]+) \(ignore_errors', u.get('EnvironmentFiles', ''))
        for kv in u.get('Environment', '').split():
            k, sep, v = kv.partition('=')
            if sep and k == 'CELERY_BROKER_URL':
                env[k] = v
    for path in files:
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                for line in f:
                    m = re.match(r'^\s*(?:export\s+)?CELERY_BROKER_URL\s*=\s*(.+?)\s*$', line)
                    if m:
                        env['CELERY_BROKER_URL'] = m.group(1).strip('\'"')
        except OSError:
            pass
    env.setdefault('CELERY_BROKER_URL', DEFAULT_BROKER)
    return env


def warm_caches(appdir, units):
    step('Envoi des taches de recalcul (classification Tech, board, Facteur Z)')
    code = ("import os, sys\n"
            "from celery import Celery\n"
            "app = Celery(broker=os.environ['CELERY_BROKER_URL'])\n"
            "for spec in sys.argv[1:]:\n"
            "    name, queue = spec.rsplit('@', 1)\n"
            "    app.send_task(name, queue=queue)\n"
            "    print('TASK|' + name + '|sent', flush=True)\n")
    py = venv_python(units)
    try:
        r = subprocess.run([py, '-c', code] + ['%s@%s' % t for t in WARM_TASKS],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                           env=broker_env(appdir, units), cwd=appdir, timeout=90)
        for line in r.stdout.splitlines():
            if line.startswith('TASK|'):
                print(line, flush=True)
        if r.returncode != 0:
            warn('Taches non envoyees (%s) : elles tourneront au prochain cycle Beat. %s'
                 % (py, r.stdout.strip().splitlines()[-1:] or ''))
    except (OSError, subprocess.TimeoutExpired) as e:
        warn('Taches non envoyees : %s' % e)


# ----------------------------------------------------------------- sauvegardes

def backups():
    if not os.path.isdir(BACKUP_ROOT):
        return []
    items = []
    for name in sorted(os.listdir(BACKUP_ROOT), reverse=True):
        meta_path = os.path.join(BACKUP_ROOT, name, 'meta.json')
        try:
            with open(meta_path, encoding='utf-8') as f:
                items.append((name, json.load(f)))
        except (OSError, ValueError):
            continue
    return items


def prune_backups():
    items = backups()
    for name, _ in items[KEEP_BACKUPS:]:
        shutil.rmtree(os.path.join(BACKUP_ROOT, name), ignore_errors=True)


def save_meta(bdir, meta):
    with open(os.path.join(bdir, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=1)


def read_marker(appdir):
    try:
        with open(os.path.join(appdir, MARKER), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def write_marker(appdir, value, uid, gid):
    path = os.path.join(appdir, MARKER)
    if value:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(value + '\n')
        chown_quiet(path, uid, gid)
    elif os.path.exists(path):
        os.remove(path)


# ----------------------------------------------------------------- commandes

def lock():
    fh = open(LOCK_FILE, 'w')
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fail('Un autre deploiement est en cours sur ce serveur.')
    return fh


def check_appdir(appdir):
    if not os.path.isdir(appdir):
        fail('Dossier de l\'application introuvable : %s (option -AppDir)' % appdir)
    if not os.access(appdir, os.W_OK):
        fail('Pas de droit d\'ecriture sur %s (connectez-vous en root)' % appdir)


def cmd_preview(args):
    check_appdir(args.appdir)
    ws = Workspace(args.stamp)
    ws.prepare()
    units = app_services(args.appdir)
    out('INFO', 'marker', read_marker(args.appdir))
    out('INFO', 'python', venv_python(units))
    out('INFO', 'bind', bind_address(args.appdir, units))
    out('INFO', 'user', os.environ.get('USER') or str(os.geteuid()))
    report_services(units)
    plan = classify(ws, args.appdir)
    for item in plan:
        out('FILE', item['cat'], item['rel'], ','.join(item['blobs']))
    errors = check_sources(ws, plan)
    out('RESULT', 'ok' if not errors else 'check_failed', errors)


def cmd_apply(args):
    guard = lock()
    check_appdir(args.appdir)
    ws = Workspace(args.stamp)
    ws.prepare()
    overwrite = set(json.loads(base64.b64decode(args.overwrite_b64).decode('utf-8'))) \
        if args.overwrite_b64 else set()
    plan = classify(ws, args.appdir)
    if check_sources(ws, plan):
        fail('Erreur de syntaxe dans les fichiers a deployer : rien n\'a ete modifie.')

    todo = []
    for item in plan:
        cat = item['cat']
        if cat == 'SAME':
            continue
        if cat.startswith('CONFLICT') and item['rel'] not in overwrite:
            out('FILE', 'SKIP', item['rel'], '')
            continue
        todo.append(item)

    uid, gid = owner_of(args.appdir)
    bdir = os.path.join(BACKUP_ROOT, args.stamp)
    files_dir = os.path.join(bdir, 'files')
    os.makedirs(files_dir, mode=0o700, exist_ok=True)
    meta = {'stamp': args.stamp, 'date': time.strftime('%Y-%m-%d %H:%M:%S'),
            'target': args.target, 'base': args.base,
            'previous_marker': read_marker(args.appdir),
            'backed_up': [], 'created': [], 'created_dirs': [], 'rolled_back': False}

    # 1. Sauvegarde de tout ce qui va etre remplace ou supprime
    step('Sauvegarde dans %s' % bdir)
    for item in todo:
        cur = os.path.join(args.appdir, item['rel'])
        if os.path.isfile(cur):
            dst = os.path.join(files_dir, item['rel'])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(cur, dst)
            st = os.stat(cur)
            chown_quiet(dst, st.st_uid, st.st_gid)
            meta['backed_up'].append(item['rel'])
    shutil.copy2(os.path.abspath(__file__), os.path.join(bdir, 'remote.py'))
    save_meta(bdir, meta)

    # 2. Ecriture ; en cas d'erreur, retour automatique a l'etat sauvegarde
    step('Ecriture de %d fichier(s)' % len(todo))
    try:
        for item in todo:
            cur = os.path.join(args.appdir, item['rel'])
            new = os.path.join(ws.new, item['rel'])
            if item['cat'] in ('DELETE', 'CONFLICT_DEL'):
                os.remove(cur)
            elif os.path.isfile(cur):
                with open(new, 'rb') as src, open(cur, 'wb') as dst:   # garde proprietaire et droits
                    shutil.copyfileobj(src, dst)
            else:
                makedirs_owned(os.path.dirname(cur), uid, gid, meta['created_dirs'])
                shutil.copyfile(new, cur)
                os.chmod(cur, 0o755 if os.stat(new).st_mode & 0o111 else 0o644)
                chown_quiet(cur, uid, gid)
                meta['created'].append(item['rel'])
            out('FILE', 'DONE_' + item['cat'], item['rel'], '')
        write_marker(args.appdir, args.target, uid, gid)
    except Exception as e:  # noqa: BLE001 - tout echec d'ecriture doit restaurer
        save_meta(bdir, meta)
        warn('Echec pendant l\'ecriture (%s) : restauration automatique...' % e)
        restore(args.appdir, bdir, meta)
        fail('Deploiement annule, fichiers restaures. Aucun service redemarre.')
    save_meta(bdir, meta)
    out('INFO', 'backup', args.stamp)

    # 3. Services
    ok = True
    if args.no_restart:
        warn('Services non redemarres (-NoRestart) : le nouveau code sera actif au prochain redemarrage.')
    else:
        units = app_services(args.appdir)
        ok = restart_services(units)
        if any(u['kind'] == 'web' for u in units):
            ok = health_check(bind_address(args.appdir, units)) and ok
        if ok and not args.no_warm:
            warm_caches(args.appdir, units)
    ws.cleanup()
    prune_backups()
    guard.close()
    out('RESULT', 'ok' if ok else 'services_failed', args.stamp)


def restore(appdir, bdir, meta):
    files_dir = os.path.join(bdir, 'files')
    for rel in reversed(meta.get('created', [])):
        try:
            os.remove(os.path.join(appdir, rel))
        except OSError:
            pass
    for d in reversed(meta.get('created_dirs', [])):
        try:
            os.rmdir(d)
        except OSError:
            pass
    for rel in meta.get('backed_up', []):
        src = os.path.join(files_dir, rel)
        dst = os.path.join(appdir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isfile(dst):
            with open(src, 'rb') as s, open(dst, 'wb') as d:
                shutil.copyfileobj(s, d)
        else:
            shutil.copy2(src, dst)
            st = os.stat(src)
            chown_quiet(dst, st.st_uid, st.st_gid)
    uid, gid = owner_of(appdir)
    write_marker(appdir, meta.get('previous_marker', ''), uid, gid)


def cmd_rollback(args):
    guard = lock()
    check_appdir(args.appdir)
    items = [(n, m) for n, m in backups() if not m.get('rolled_back')]
    if args.backup and args.backup != 'last':
        items = [(n, m) for n, m in backups() if n == args.backup]
    if not items:
        fail('Aucune sauvegarde a restaurer.')
    name, meta = items[0]
    bdir = os.path.join(BACKUP_ROOT, name)
    step('Restauration de la sauvegarde %s (deploiement du %s, version %s)'
         % (name, meta.get('date'), (meta.get('target') or '')[:10]))
    restore(args.appdir, bdir, meta)
    meta['rolled_back'] = True
    save_meta(bdir, meta)
    out('INFO', 'restored', name, len(meta.get('backed_up', [])), len(meta.get('created', [])))
    ok = True
    if not args.no_restart:
        units = app_services(args.appdir)
        ok = restart_services(units)
        if any(u['kind'] == 'web' for u in units):
            ok = health_check(bind_address(args.appdir, units)) and ok
    Workspace(args.stamp).cleanup() if args.stamp else None
    guard.close()
    out('RESULT', 'ok' if ok else 'services_failed', name)


def cmd_list(args):
    items = backups()
    if not items:
        out('INFO', 'no_backup', '')
    for name, meta in items:
        out('BACKUP', name, meta.get('date', ''), (meta.get('target') or '')[:10],
            len(meta.get('backed_up', [])), len(meta.get('created', [])),
            'rolled_back' if meta.get('rolled_back') else '')
    out('INFO', 'marker', read_marker(args.appdir) if os.path.isdir(args.appdir) else '')
    out('RESULT', 'ok', len(items))


def cmd_cleanup(args):
    Workspace(args.stamp).cleanup()
    out('RESULT', 'ok', '')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['preview', 'apply', 'rollback', 'list', 'cleanup'])
    p.add_argument('--stamp', default='')
    p.add_argument('--appdir', default='/var/www/geopol')
    p.add_argument('--target', default='')
    p.add_argument('--base', default='')
    p.add_argument('--overwrite-b64', default='')
    p.add_argument('--backup', default='last')
    p.add_argument('--no-restart', action='store_true')
    p.add_argument('--no-warm', action='store_true')
    args = p.parse_args()
    args.appdir = os.path.abspath(args.appdir)
    {'preview': cmd_preview, 'apply': cmd_apply, 'rollback': cmd_rollback,
     'list': cmd_list, 'cleanup': cmd_cleanup}[args.command](args)


if __name__ == '__main__':
    main()
'@

# --------------------------------------------------------------- affichage

function Write-Title([string]$Text) {
    Write-Host ''
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Write-Ok([string]$Text)   { Write-Host "  [OK] $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "  [!]  $Text" -ForegroundColor Yellow }
function Write-Info([string]$Text) { Write-Host "       $Text" }

function Stop-Deploy([string]$Text) {
    Write-Host ''
    Write-Host "  [X]  $Text" -ForegroundColor Red
    throw [System.OperationCanceledException]::new($Text)
}

function Confirm-Step([string]$Question) {
    if ($Yes) { return $true }
    try {
        $answer = [string](Read-Host "$Question (o/N)")   # $null (fin d'entree) -> '' -> non
    } catch {
        return $false
    }
    return ($answer -match '^(o|oui|y|yes)$')
}

# --------------------------------------------------------------- outils

function Invoke-Git {
    # Fonction simple ($args) : les options comme " -c " passent telles quelles a git
    $output = & git @args
    if ($LASTEXITCODE -ne 0) { Stop-Deploy "git $($args -join ' ') a echoue (code $LASTEXITCODE)" }
    return $output
}

function Invoke-NativeQuiet {
    # PowerShell 5.1 : " 2>$null " sur une commande externe leve une erreur quand
    # $ErrorActionPreference vaut Stop - assoupli le temps de l'appel (portee locale)
    $ErrorActionPreference = 'Continue'
    $exe = $args[0]
    $rest = @($args | Select-Object -Skip 1)
    return (& $exe @rest 2>$null)
}

function Get-SshOptions {
    # -n : ssh ne lit pas le clavier / l'entree standard (sinon il avale les reponses aux questions)
    $opts = @('-n', '-p', "$Port", '-o', 'ConnectTimeout=20', '-o', 'ServerAliveInterval=30')
    if ($Yes) { $opts += @('-o', 'BatchMode=yes') }      # jamais de question de mot de passe
    if ($IdentityFile) { $opts += @('-i', $IdentityFile) }
    return $opts
}

$script:RemoteLines = @()

function Invoke-Remote([string]$Command, [switch]$Stream) {
    $opts = Get-SshOptions
    $full = "PYTHONIOENCODING=utf-8 $Command"
    $script:RemoteLines = @()
    if ($Stream) {
        & ssh @opts $Server $full | ForEach-Object {
            $script:RemoteLines += $_
            Show-RemoteLine $_
        }
    } else {
        $script:RemoteLines = @(& ssh @opts $Server $full)
    }
    $code = $LASTEXITCODE
    if ($code -eq 255) {
        Stop-Deploy "Connexion SSH impossible a $Server (port $Port). Verifiez -Server / -Port / la cle SSH."
    }
    return $code
}

function Send-Files([string[]]$Files) {
    $opts = @('-q', '-P', "$Port", '-o', 'ConnectTimeout=20')
    if ($Yes) { $opts += @('-o', 'BatchMode=yes') }
    if ($IdentityFile) { $opts += @('-i', (Resolve-Path $IdentityFile).Path) }
    # Noms relatifs : un chemin " C:\... " peut etre pris par scp pour " serveur C "
    Push-Location (Split-Path -Parent $Files[0])
    try {
        $names = @($Files | ForEach-Object { Split-Path -Leaf $_ })
        & scp @opts @names "$($Server):/tmp/"
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($code -ne 0) { Stop-Deploy "Envoi des fichiers (scp) vers $Server impossible." }
}

function Write-Utf8NoBom([string]$Path, [string]$Text) {
    $Text = $Text -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText($Path, $Text, [System.Text.UTF8Encoding]::new($false))
}

function Get-RemoteRecords([string]$Type) {
    # Une ligne " TYPE|a|b " = un enregistrement (string[]) ; appeler avec @(...)
    $records = @()
    foreach ($line in $script:RemoteLines) {
        if ($line -is [string] -and $line.StartsWith("$Type|")) {
            $records += , ($line.Split('|'))
        }
    }
    return $records
}

$CategoryLabels = @{
    'UPDATE'       = 'mis a jour'
    'CREATE'       = 'nouveaux'
    'ABSENT'       = 'absents du serveur (crees)'
    'DELETE'       = 'supprimes (gardes dans la sauvegarde)'
    'SAME'         = 'deja a jour'
    'SKIP'         = 'ignores (modifies sur le serveur)'
}

function Show-RemoteLine([string]$Line) {
    $f = $Line.Split('|')
    switch ($f[0]) {
        'STEP' { Write-Info "> $($f[1])" }
        'WARN' { Write-Warn $f[1] }
        'ERR'  { Write-Host "  [X]  $($f[1])" -ForegroundColor Red }
        'SVC'  {
            if ($f[3] -eq 'active') { Write-Ok "$($f[2]) redemarre" }
            else { Write-Host "  [X]  $($f[2]) : $($f[3])" -ForegroundColor Red }
        }
        'LOG'  { Write-Host "         $($f[2])" -ForegroundColor DarkGray }
        'HTTP' {
            if ($f[1] -eq 'ok') { Write-Ok "L'application repond (HTTP $($f[2]))" }
            else { Write-Host "  [X]  L'application ne repond pas : $($f[2])" -ForegroundColor Red }
        }
        'TASK' { Write-Ok "Tache envoyee : $($f[1])" }
        'FILE' {
            if ($f[1] -eq 'SKIP') { Write-Warn "Ignore (modifie sur le serveur) : $($f[2])" }
        }
        'INFO' { }
        'RESULT' { }
        'CHECK' { Write-Host "  [X]  Syntaxe : $($f[2]) - $($f[3])" -ForegroundColor Red }
        default { if ($Line) { Write-Host "       $Line" -ForegroundColor DarkGray } }
    }
}

function Test-KnownBlob([string]$Path, [string[]]$BlobIds) {
    # Le contenu du serveur est-il une version enregistree dans git (ancienne version) ?
    if (-not $BlobIds -or $BlobIds.Count -eq 0) { return $false }
    $raw = Invoke-NativeQuiet git log --all --format= --raw --no-abbrev '--' $Path
    foreach ($l in @($raw)) {
        if ($l -match '^:\S+ \S+ ([0-9a-f]{40}) ([0-9a-f]{40})') {
            if ($BlobIds -contains $Matches[1] -or $BlobIds -contains $Matches[2]) { return $true }
        }
    }
    return $false
}

# --------------------------------------------------------------- etapes

function Initialize-Deploy {
    foreach ($tool in 'git', 'ssh', 'scp') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
            Stop-Deploy "Commande introuvable : $tool. Installez Git for Windows et le client OpenSSH (Parametres > Fonctionnalites facultatives)."
        }
    }
    if (-not $Server) {
        Stop-Deploy "Serveur non precise : ajoutez -Server root@IP_DU_SERVEUR (ou definissez la variable GEOPOL_SSH)."
    }
    $root = $null
    if ($ProjectDir) {
        if (-not (Test-Path $ProjectDir)) { Stop-Deploy "Dossier introuvable (-ProjectDir) : $ProjectDir" }
        $root = Invoke-NativeQuiet git -C $ProjectDir rev-parse --show-toplevel
        if ($LASTEXITCODE -ne 0 -or -not $root) { Stop-Deploy "$ProjectDir n'est pas un depot git (clone de geopol-analytics)." }
        Set-Location $root
        return $root
    }
    if ($PSScriptRoot) { $root = Invoke-NativeQuiet git -C $PSScriptRoot rev-parse --show-toplevel }
    if ($LASTEXITCODE -ne 0 -or -not $root) { $root = Invoke-NativeQuiet git rev-parse --show-toplevel }
    if ($LASTEXITCODE -ne 0) { $root = $null }
    if (-not $root) {
        Stop-Deploy ("Dossier du projet introuvable. Placez-vous dans votre clone de geopol-analytics (cd C:\...\geopol-analytics) " +
                     "ou ajoutez -ProjectDir C:\...\geopol-analytics.")
    }
    Set-Location $root
    return $root
}

function Send-RemoteScript([string]$TmpDir, [string]$Stamp) {
    $py = Join-Path $TmpDir "gd-$Stamp-remote.py"
    Write-Utf8NoBom $py $script:RemotePy
    return $py
}

function Invoke-ListBackups([string]$TmpDir, [string]$Stamp) {
    Write-Title 'Sauvegardes sur le serveur'
    Send-Files @(Send-RemoteScript $TmpDir $Stamp)
    $null = Invoke-Remote "python3 /tmp/gd-$Stamp-remote.py list --appdir '$AppDir'; rm -f /tmp/gd-$Stamp-remote.py"
    $rows = @(Get-RemoteRecords 'BACKUP')
    if ($rows.Count -eq 0) { Write-Info 'Aucune sauvegarde.' }
    foreach ($r in $rows) {
        $state = if ($r[6] -eq 'rolled_back') { ' (deja restauree)' } else { '' }
        Write-Info ("{0}  {1}  version {2}  {3} fichier(s) sauvegarde(s), {4} cree(s){5}" -f $r[1], $r[2], $r[3], $r[4], $r[5], $state)
    }
    $marker = Get-RemoteRecords 'INFO' | Where-Object { $_[1] -eq 'marker' } | Select-Object -First 1
    if ($marker -and $marker[2]) { Write-Info "Version deployee actuellement : $($marker[2].Substring(0, [Math]::Min(10, $marker[2].Length)))" }
}

function Invoke-Rollback([string]$TmpDir, [string]$Stamp) {
    Write-Title "Retour arriere (sauvegarde : $Backup)"
    if (-not (Confirm-Step "Restaurer la sauvegarde '$Backup' et redemarrer les services ?")) {
        Write-Warn 'Annule.'
        return
    }
    Send-Files @(Send-RemoteScript $TmpDir $Stamp)
    $flags = if ($NoRestart) { '--no-restart' } else { '' }
    $null = Invoke-Remote "python3 /tmp/gd-$Stamp-remote.py rollback --stamp $Stamp --appdir '$AppDir' --backup '$Backup' $flags" -Stream
    $result = Get-RemoteRecords 'RESULT' | Select-Object -First 1
    if ($result -and $result[1] -eq 'ok') { Write-Ok "Sauvegarde $($result[2]) restauree." }
    else { Stop-Deploy 'Le retour arriere a rencontre un probleme (voir ci-dessus).' }
}

function Invoke-Deploy([string]$TmpDir, [string]$Stamp) {
    # 1. Version a deployer
    Write-Title 'Version a deployer'
    if ($Ref -like 'origin/*') {
        Write-Info 'Recuperation de GitHub (git fetch)...'
        $null = Invoke-Git fetch origin --prune --quiet
    }
    $target = (Invoke-Git rev-parse --verify "$Ref^{commit}") | Select-Object -First 1
    $subject = (Invoke-Git log -1 '--format=%h  %ad  %s' '--date=format:%d/%m/%Y %H:%M' $target) | Select-Object -First 1
    Write-Info "$Ref -> $subject"

    # 2. Version actuellement sur le serveur
    Write-Title "Serveur $Server"
    $null = Invoke-Remote "test -d '$AppDir' && echo APPDIR_OK; cat '$AppDir/.deployed_commit' 2>/dev/null; command -v python3 >/dev/null && echo PY_OK"
    if ($script:RemoteLines -notcontains 'APPDIR_OK') { Stop-Deploy "Dossier $AppDir introuvable sur le serveur (option -AppDir)." }
    if ($script:RemoteLines -notcontains 'PY_OK') { Stop-Deploy 'python3 introuvable sur le serveur.' }
    $marker = @($script:RemoteLines | Where-Object { $_ -match '^[0-9a-f]{40}$' }) | Select-Object -First 1

    if ($Since) {
        $base = (Invoke-Git rev-parse --verify "$Since^{commit}") | Select-Object -First 1
        Write-Info "Base imposee (-Since) : $($base.Substring(0, 10))"
    } elseif ($marker) {
        $null = Invoke-NativeQuiet git cat-file -e "$marker^{commit}"
        if ($LASTEXITCODE -ne 0) {
            Stop-Deploy "La version deployee ($($marker.Substring(0, 10))) est inconnue de votre depot local. Faites 'git fetch' ou precisez -Since."
        }
        $base = $marker
        Write-Info "Version deployee : $((Invoke-Git log -1 '--format=%h  %s' $base) | Select-Object -First 1)"
    } else {
        $base = $FirstDeployBase
        Write-Warn "Premier deploiement avec ce script : base = $($base.Substring(0, 7)) (main avant la PR Investo-Meter)."
        Write-Info 'Chaque fichier du serveur qui ne correspond pas a cette base sera signale avant ecriture.'
    }
    if ($base -eq $target) {
        if (-not $marker -and -not $Since) {
            # Premier deploiement et $Ref = base : la PR n'est pas encore dans main
            Write-Warn "$Ref ($($target.Substring(0, 7))) ne contient encore aucune modification a deployer."
            Write-Info 'La Pull Request est-elle fusionnee sur GitHub ? Sinon, deployez la branche :'
            Write-Info "  .\deploy\deploy.ps1 -Server $Server -Ref origin/dev/zen-gates-ocg1lj -DryRun"
            $script:ExitCode = 1
            return
        }
        Write-Ok 'Le serveur est deja a jour : rien a deployer.'
        return
    }
    & git merge-base --is-ancestor $base $target
    if ($LASTEXITCODE -ne 0) {
        Stop-Deploy "La version deployee n'est pas un ancetre de $Ref (retour a une version plus ancienne ?). Utilisez -Rollback, ou -Since pour forcer une base."
    }

    # 3. Fichiers modifies
    $raw = (& git -c core.quotepath=false diff --no-renames --name-status -z $base $target) -join "`n"
    if ($LASTEXITCODE -ne 0) { Stop-Deploy 'git diff a echoue.' }
    $parts = $raw.Split([char]0) | Where-Object { $_ -ne '' }
    $changes = @()
    for ($i = 0; $i + 1 -lt $parts.Count; $i += 2) {
        $status = $parts[$i].Trim().Substring(0, 1)
        $path = $parts[$i + 1].Trim()
        $excluded = $false
        foreach ($prefix in $ExcludedPrefixes) { if ($path.StartsWith($prefix)) { $excluded = $true } }
        if (-not $excluded) { $changes += [pscustomobject]@{ Status = $status; Path = $path } }
    }
    if ($changes.Count -eq 0) {
        Write-Ok 'Aucun fichier applicatif modifie.'
        return
    }
    $reqs = @($changes | Where-Object { $_.Path -match '(^|/)requirements[^/]*\.txt$' })
    if ($reqs.Count -gt 0 -and -not $AllowRequirementsChange) {
        Stop-Deploy ("Dependances modifiees ({0}) : installez-les d'abord a la main sur le serveur, puis relancez avec -AllowRequirementsChange." -f (($reqs | ForEach-Object { $_.Path }) -join ', '))
    }
    Write-Info "$($changes.Count) fichier(s) modifie(s) entre $($base.Substring(0, 7)) et $($target.Substring(0, 7))."

    # 4. Archives : nouvelle version (A/M/T) et ancienne version (M/T/D) pour la comparaison
    $newPaths = @($changes | Where-Object { $_.Status -ne 'D' } | ForEach-Object { $_.Path })
    $oldPaths = @($changes | Where-Object { $_.Status -ne 'A' } | ForEach-Object { $_.Path })
    $files = @()
    # Ligne de commande Windows limitee (~32 000 caracteres) : au-dela, archive complete
    $fullArchive = (($newPaths + $oldPaths) -join ' ').Length -gt 24000
    if ($fullArchive) { Write-Info 'Nombreux fichiers : envoi de l''archive complete.'; $newArgs = @(); $oldArgs = @() }
    else { $newArgs = $newPaths; $oldArgs = $oldPaths }
    $manifest = Join-Path $TmpDir "gd-$Stamp-manifest.tsv"
    Write-Utf8NoBom $manifest ((($changes | ForEach-Object { "$($_.Status)`t$($_.Path)" }) -join "`n") + "`n")
    $files += $manifest
    if ($newPaths.Count -gt 0) {
        $newTar = Join-Path $TmpDir "gd-$Stamp-new.tar.gz"
        $null = Invoke-Git -c core.autocrlf=false archive --format=tar.gz -o $newTar $target @newArgs
        $files += $newTar
    }
    if ($oldPaths.Count -gt 0) {
        $oldTar = Join-Path $TmpDir "gd-$Stamp-old.tar.gz"
        $null = Invoke-Git -c core.autocrlf=false archive --format=tar.gz -o $oldTar $base @oldArgs
        $files += $oldTar
    }
    $files += Send-RemoteScript $TmpDir $Stamp
    $size = ($files | ForEach-Object { (Get-Item $_).Length } | Measure-Object -Sum).Sum
    Write-Info ("Envoi vers le serveur ({0:N0} Ko)..." -f ($size / 1KB))
    Send-Files $files
    $remote = "python3 /tmp/gd-$Stamp-remote.py"
    $cleanup = "$remote cleanup --stamp $Stamp >/dev/null 2>&1; rm -f /tmp/gd-$Stamp-remote.py"

    # 5. Apercu (aucune ecriture sur le serveur)
    Write-Title 'Apercu'
    $null = Invoke-Remote "$remote preview --stamp $Stamp --appdir '$AppDir'"
    foreach ($e in (Get-RemoteRecords 'ERR')) { Write-Host "  [X]  $($e[1])" -ForegroundColor Red }
    $result = Get-RemoteRecords 'RESULT' | Select-Object -First 1
    if (-not $result) {
        $script:RemoteLines | Where-Object { $_ -notmatch '^(FILE|SVC|INFO)\|' } | ForEach-Object { Write-Host "       $_" -ForegroundColor DarkGray }
        $null = Invoke-Remote $cleanup
        Stop-Deploy "L'apercu n'a pas abouti sur le serveur (voir ci-dessus)."
    }
    $checks = @(Get-RemoteRecords 'CHECK')
    foreach ($c in $checks) { Write-Host "  [X]  Syntaxe ($($c[1])) : $($c[2]) - $($c[3])" -ForegroundColor Red }
    if ($checks.Count -gt 0) {
        $null = Invoke-Remote $cleanup
        Stop-Deploy 'Erreur de syntaxe dans les fichiers a deployer : rien n''a ete modifie.'
    }

    $plan = @(Get-RemoteRecords 'FILE' | ForEach-Object {
        [pscustomobject]@{ Cat = $_[1]; Path = $_[2]; Blobs = @(($_[3] -split ',') | Where-Object { $_ }) }
    })
    $knownOld = @(); $serverEdits = @()
    foreach ($item in ($plan | Where-Object { $_.Cat -like 'CONFLICT*' })) {
        if (Test-KnownBlob $item.Path $item.Blobs) { $knownOld += $item } else { $serverEdits += $item }
    }
    foreach ($cat in 'UPDATE', 'CREATE', 'ABSENT', 'DELETE', 'SAME') {
        $group = @($plan | Where-Object { $_.Cat -eq $cat })
        if ($group.Count -eq 0) { continue }
        Write-Host ("  {0,4}  {1}" -f $group.Count, $CategoryLabels[$cat])
        if ($cat -ne 'SAME') { $group | Select-Object -First 40 | ForEach-Object { Write-Host "          $($_.Path)" -ForegroundColor DarkGray } }
        if ($cat -ne 'SAME' -and $group.Count -gt 40) { Write-Host "          ... et $($group.Count - 40) autre(s)" -ForegroundColor DarkGray }
    }
    if ($knownOld.Count -gt 0) {
        Write-Host ("  {0,4}  ancienne version connue de git sur le serveur (remplacee)" -f $knownOld.Count)
        $knownOld | ForEach-Object { Write-Host "          $($_.Path)" -ForegroundColor DarkGray }
    }
    if ($serverEdits.Count -gt 0) {
        Write-Warn ("{0} fichier(s) modifie(s) directement sur le serveur (contenu absent de git) :" -f $serverEdits.Count)
        $serverEdits | ForEach-Object { Write-Host "          $($_.Path)" -ForegroundColor Yellow }
    }
    $services = @(Get-RemoteRecords 'SVC')
    if ($services.Count -gt 0) {
        Write-Info 'Services detectes :'
        foreach ($s in $services) {
            $action = if ($s[1] -in 'worker', 'beat', 'web' -and $s[3] -eq 'active' -and -not $NoRestart) { 'sera redemarre' } else { 'non redemarre' }
            Write-Host ("          {0,-40} {1,-7} {2,-9} {3}" -f $s[2], $s[1], $s[3], $action) -ForegroundColor DarkGray
        }
    } else {
        Write-Warn 'Aucun service gunicorn / celery detecte : ils devront etre redemarres a la main.'
    }

    $toWrite = @($plan | Where-Object { $_.Cat -notin 'SAME' }).Count
    if ($toWrite -eq 0) {
        Write-Ok 'Tous les fichiers sont deja a jour sur le serveur.'
    }
    if ($DryRun) {
        $null = Invoke-Remote $cleanup
        Write-Title "Apercu termine (-DryRun) : rien n'a ete modifie sur le serveur."
        return
    }

    # 6. Fichiers modifies sur le serveur : decision
    $overwrite = @($knownOld | ForEach-Object { $_.Path })
    if ($serverEdits.Count -gt 0) {
        $choice = $OnConflict
        if (-not $Yes) {
            Write-Host ''
            Write-Host '  Que faire des fichiers modifies directement sur le serveur ?'
            Write-Host '    E = les ecraser (leur version reste dans la sauvegarde)'
            Write-Host '    I = les ignorer (le reste est deploye)'
            Write-Host '    A = tout annuler'
            $answer = ''
            try { $answer = [string](Read-Host '  Votre choix (E/I/A)') } catch { $answer = 'A' }
            $choice = switch -Regex ($answer) { '^[eE]' { 'Overwrite' } '^[iI]' { 'Skip' } default { 'Abort' } }
        }
        if ($choice -eq 'Abort') {
            $null = Invoke-Remote $cleanup
            Stop-Deploy 'Deploiement annule : fichiers modifies sur le serveur (relancez avec -OnConflict Skip ou Overwrite).'
        }
        if ($choice -eq 'Overwrite') { $overwrite += @($serverEdits | ForEach-Object { $_.Path }) }
        else { Write-Warn 'Ces fichiers seront laisses tels quels.' }
    }

    if (-not (Confirm-Step "Deployer $($target.Substring(0, 7)) sur $Server$(if (-not $NoRestart) { ' et redemarrer les services' })")) {
        $null = Invoke-Remote $cleanup
        Write-Warn 'Annule : rien n''a ete modifie.'
        return
    }

    # 7. Deploiement
    Write-Title 'Deploiement'
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject @($overwrite) -Compress)))
    $flags = @()
    if ($NoRestart) { $flags += '--no-restart' }
    if ($NoWarm) { $flags += '--no-warm' }
    $code = Invoke-Remote "$remote apply --stamp $Stamp --appdir '$AppDir' --target $target --base $base --overwrite-b64 '$b64' $($flags -join ' ')" -Stream
    $result = Get-RemoteRecords 'RESULT' | Select-Object -First 1
    $done = @(Get-RemoteRecords 'FILE' | Where-Object { $_[1] -like 'DONE_*' }).Count

    if (-not $result) {
        Stop-Deploy "Le deploiement s'est interrompu (code $code). Si des fichiers ont ete ecrits : .\deploy\deploy.ps1 -Server $Server -Rollback"
    }
    Write-Title 'Resultat'
    Write-Ok "$done fichier(s) deploye(s) - sauvegarde $($result[2]) (/var/backups/geopol-deploy)."
    if ($result[1] -ne 'ok') {
        Write-Host '  [X]  Un service ou la verification HTTP a echoue (journaux ci-dessus).' -ForegroundColor Red
        Write-Host "       Retour arriere : .\deploy\deploy.ps1 -Server $Server -Rollback" -ForegroundColor Red
        $script:ExitCode = 2
        return
    }

    if ($PublicUrl -and -not $NoRestart) {
        try {
            $resp = Invoke-WebRequest -Uri $PublicUrl -UseBasicParsing -TimeoutSec 30 -MaximumRedirection 3
            Write-Ok "Site public : $PublicUrl -> HTTP $($resp.StatusCode)"
        } catch {
            Write-Warn "Site public injoignable depuis ce PC ($PublicUrl) : $($_.Exception.Message)"
        }
    }
    Write-Host ''
    Write-Host '  A verifier dans le navigateur (Ctrl+F5 pour recharger les scripts) :' -ForegroundColor Cyan
    Write-Info '- fiches F, AAPL et BZ=F : articles pertinents, barre de sentiment = meme nombre que la liste ;'
    Write-Info '- dans 2 a 3 h : TTL de investo:facteur_z et date de investo:insight:daily.'
    Write-Info "Retour arriere si besoin : .\deploy\deploy.ps1 -Server $Server -Rollback"
}

# --------------------------------------------------------------- programme

$previousLocation = Get-Location
$previousEncoding = [Console]::OutputEncoding
$tmp = $null
$script:ExitCode = 0
try {
    try {
        [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)   # sortie du serveur en UTF-8
    } catch {
        # PowerShell ISE : pas de console reelle (sans effet sur le deploiement)
    }
    $root = Initialize-Deploy
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) "geopol-deploy-$stamp"
    $null = New-Item -ItemType Directory -Path $tmp -Force
    Write-Host "GEOPOL Analytics - deploiement ($root)" -ForegroundColor Cyan

    if ($ListBackups) { Invoke-ListBackups $tmp $stamp }
    elseif ($Rollback) { Invoke-Rollback $tmp $stamp }
    else { Invoke-Deploy $tmp $stamp }
} catch [System.OperationCanceledException] {
    $script:ExitCode = 1
} catch {
    Write-Host "  [X]  Erreur inattendue : $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "       $($_.InvocationInfo.PositionMessage)" -ForegroundColor DarkGray
    $script:ExitCode = 1
} finally {
    try { [Console]::OutputEncoding = $previousEncoding } catch { }
    if ($tmp -and (Test-Path $tmp)) { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
    Set-Location $previousLocation
}
exit $script:ExitCode
