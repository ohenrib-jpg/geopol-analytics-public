"""
Le serveur : environnement de l'application, services systemd, llama-server de
production, ressources.

Bibliothèque standard uniquement : « etat », « arreter » et « redemarrer »
doivent fonctionner même avec le python3 du système.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
DEFAULT_WORKDIR = Path('/var/lib/geopol-llm-bench')
STATE_FILE = 'services_arretes.json'

# Arrêt : d'abord ce qui reçoit des requêtes, en dernier le modèle ; redémarrage inverse
STOP_ORDER = ('web', 'other', 'beat', 'worker', 'llm')
START_ORDER = ('llm', 'worker', 'beat', 'other', 'web')


def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 1, stdout=str(e))


# ── Environnement de l'application ──────────────────────────────────────────

def load_dotenv(appdir=APP_DIR):
    """Charge le .env de l'application sans écraser l'environnement. Rend les clés lues."""
    try:
        lines = (Path(appdir) / '.env').read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    loaded = []
    for line in lines:
        if line.lstrip().startswith('#'):
            continue
        m = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$', line)
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
            value = value[1:-1]
        if key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


def resources(workdir):
    mem = {}
    try:
        with open('/proc/meminfo', encoding='utf-8') as f:
            for line in f:
                key, _, rest = line.partition(':')
                mem[key] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    probe = Path(workdir)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    disk = shutil.disk_usage(str(probe))
    try:
        libc = os.confstr('CS_GNU_LIBC_VERSION')
    except (ValueError, OSError, AttributeError):
        libc = None
    return {'cpus': os.cpu_count(), 'mem_total': mem.get('MemTotal'),
            'mem_available': mem.get('MemAvailable'), 'disk_free': disk.free,
            'disk_path': str(probe), 'libc': libc}


def glibc_version(libc):
    m = re.search(r'(\d+)\.(\d+)', libc or '')
    return (int(m.group(1)), int(m.group(2))) if m else None


def gb(n):
    return '%.1f Go' % (n / 1e9) if n is not None else '?'


# ── Services systemd de l'application ───────────────────────────────────────

def parse_systemctl_show(text):
    units = []
    for block in text.split('\n\n'):
        d = {}
        for line in block.splitlines():
            k, sep, v = line.partition('=')
            if sep:
                d[k] = v
        if d.get('Id'):
            units.append(d)
    return units


def classify_units(units, appdir):
    """Même repérage que deploy.ps1, plus le llama-server (kind « llm »)."""
    appdir = str(appdir)
    found = []
    for u in units:
        exec_start = u.get('ExecStart', '')
        low = exec_start.lower()
        where = ' '.join((exec_start, u.get('WorkingDirectory', ''), u.get('EnvironmentFiles', '')))
        if 'llama-server' in low:
            kind = 'llm'
        elif 'gunicorn' in low:
            kind = 'web'
        elif 'celery' in low and re.search(r'\bbeat\b', low):
            kind = 'beat'
        elif 'celery' in low:
            kind = 'worker'
        elif appdir in where:
            kind = 'other'
        else:
            continue
        found.append(dict(u, kind=kind, mine=appdir in where or kind == 'llm'))
    mine = [u for u in found if u['mine']]
    return mine or found


def app_units(appdir=APP_DIR):
    r = run(['systemctl', 'list-units', '--type=service', '--all', '--no-legend', '--plain',
             '--no-pager'])
    if r.returncode != 0:
        return []
    names = [line.split()[0] for line in r.stdout.splitlines() if line.strip()]
    names = [n for n in names if n.endswith('.service')]
    if not names:
        return []
    props = ['Id', 'ExecStart', 'WorkingDirectory', 'ActiveState', 'EnvironmentFiles']
    r = run(['systemctl', 'show', '--no-pager'] + ['-p' + p for p in props] + names, timeout=120)
    return classify_units(parse_systemctl_show(r.stdout), appdir)


def app_python(units):
    """Python de l'application, déduit du gunicorn ou du celery des services."""
    for u in units:
        m = re.search(r'path=(\S+?/bin/)(?:gunicorn|celery|python3?)\b', u.get('ExecStart', ''))
        if m:
            candidate = Path(m.group(1)) / 'python'
            if candidate.exists():
                return str(candidate)
    return None


# ── llama-server de production ──────────────────────────────────────────────

def _arg(argv, *names):
    for i, a in enumerate(argv):
        for n in names:
            if a == n and i + 1 < len(argv):
                return argv[i + 1]
            if a.startswith(n + '='):
                return a.split('=', 1)[1]
    return None


def _unit_of(proc):
    try:
        text = (proc / 'cgroup').read_text(encoding='utf-8')
    except OSError:
        return None
    m = re.search(r'/([^/\s]+\.service)(?:/|$)', text, re.M)
    return m.group(1) if m else None


def llama_processes(exclude_under=None):
    """llama-server en cours (hors ceux du banc) : pid, commande, modèle, unité systemd."""
    found = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = [a.decode('utf-8', 'replace')
                    for a in (proc / 'cmdline').read_bytes().split(b'\0') if a]
        except OSError:
            continue
        if not argv or 'llama-server' not in os.path.basename(argv[0]):
            continue
        if exclude_under and str(argv[0]).startswith(str(exclude_under)):
            continue
        if (_environ(int(proc.name)) or {}).get('GEOPOL_LLM_BENCH'):
            continue      # serveur du banc
        try:
            cwd = os.readlink(str(proc / 'cwd'))
        except OSError:
            cwd = None
        model = _arg(argv, '-m', '--model')
        if model and cwd and not os.path.isabs(model):
            model = os.path.join(cwd, model)
        found.append({'pid': int(proc.name), 'argv': argv, 'cwd': cwd, 'model': model,
                      'port': _arg(argv, '--port'), 'unit': _unit_of(proc)})
    return found


def _unit_argv(exec_start):
    """Arguments d'une ligne ExecStart de « systemctl show » (argv[]=… ;)."""
    m = re.search(r'argv\[\]=([^;]*)', exec_start or '')
    return m.group(1).split() if m else (exec_start or '').split()


def production_model(appdir=APP_DIR, workdir=None, units=None):
    """Fichier GGUF du llama-server de production : processus en marche, sinon ligne
    de commande de son service systemd (utile une fois le système arrêté)."""
    for p in llama_processes(exclude_under=workdir):
        if p.get('model'):
            return p['model']
    for u in (units if units is not None else app_units(appdir)):
        if u.get('kind') != 'llm':
            continue
        argv = _unit_argv(u.get('ExecStart'))
        model = _arg(argv, '-m', '--model')
        if model:
            cwd = u.get('WorkingDirectory') or ''
            return model if os.path.isabs(model) or not cwd else os.path.join(cwd, model)
    return None


def _environ(pid):
    try:
        raw = Path('/proc/%d/environ' % pid).read_bytes()
    except OSError:
        return None
    env = {}
    for item in raw.split(b'\0'):
        k, sep, v = item.decode('utf-8', 'replace').partition('=')
        if sep:
            env[k] = v
    return env


def production_running(appdir, workdir):
    """Ce qui tourne encore du système (services actifs, llama-server de production)."""
    units = [u['Id'] for u in app_units(appdir) if u.get('ActiveState') == 'active']
    procs = ['llama-server pid %d' % p['pid'] for p in llama_processes(exclude_under=workdir)]
    return units + procs


# ── Arrêt et redémarrage ────────────────────────────────────────────────────

def _wait_state(unit, wanted, tries=30):
    state = '?'
    for _ in range(tries):
        state = run(['systemctl', 'is-active', unit]).stdout.strip()
        if state == wanted or (wanted == 'inactive' and state in ('inactive', 'failed')):
            return state
        if wanted == 'active' and state == 'failed':
            return state
        time.sleep(2)
    return state


def stop_system(appdir, workdir, log=print):
    """Arrête services et llama-server de production ; note ce qu'il faudra relancer."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    state_path = workdir / STATE_FILE
    state = {'stopped_at': None, 'units': [], 'manual_llama': []}
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding='utf-8'))
    units = [u for u in app_units(appdir) if u.get('ActiveState') == 'active']
    procs = [p for p in llama_processes(exclude_under=workdir)
             if not p['unit'] or p['unit'] not in {u['Id'] for u in units}]
    systemd_llama = {p['unit'] for p in procs if p['unit']}
    manual = [p for p in procs if not p['unit']]
    if not units and not procs:
        log('Rien à arrêter : aucun service actif ni llama-server de production.')
        return state
    known = {u['id'] for u in state['units']}
    for u in units:
        if u['Id'] not in known:
            state['units'].append({'id': u['Id'], 'kind': u['kind']})
    for unit in systemd_llama:
        if unit not in known:
            state['units'].append({'id': unit, 'kind': 'llm'})
    for p in manual:
        state['manual_llama'].append({'argv': p['argv'], 'cwd': p['cwd'], 'env': _environ(p['pid']),
                                      'port': p['port']})
    state['stopped_at'] = state['stopped_at'] or datetime.now().isoformat(timespec='seconds')
    # Écrit AVANT d'arrêter : en cas d'interruption, « redemarrer » sait quoi relancer
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')

    order = {k: i for i, k in enumerate(STOP_ORDER)}
    for u in sorted(state['units'], key=lambda x: order.get(x['kind'], 9)):
        log('Arrêt de %s (%s)…' % (u['id'], u['kind']))
        run(['systemctl', 'stop', u['id']], timeout=180)
        log('  -> %s' % _wait_state(u['id'], 'inactive'))
    for p in manual:
        pid = next((q['pid'] for q in procs if q['argv'] == p['argv']), None)
        if pid is None:
            continue
        log('Arrêt du llama-server lancé à la main (pid %d)…' % pid)
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(30):
                time.sleep(1)
                os.kill(pid, 0)
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        log('  -> arrêté')
    return state


def _health(port, timeout=180):
    url = 'http://127.0.0.1:%s/health' % port
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(3)
    return False


def start_system(workdir, log=print):
    """Relance exactement ce que « arreter » a arrêté, dans l'ordre inverse."""
    workdir = Path(workdir)
    state_path = workdir / STATE_FILE
    if not state_path.exists():
        log('Aucun arrêt enregistré (%s absent) : rien à relancer.' % state_path)
        return True
    state = json.loads(state_path.read_text(encoding='utf-8'))
    ok = True
    order = {k: i for i, k in enumerate(START_ORDER)}
    units = sorted(state['units'], key=lambda x: order.get(x['kind'], 9))
    for u in [x for x in units if x['kind'] == 'llm']:
        ok = _start_unit(u, log) and ok
    for p in state['manual_llama']:
        log_path = workdir / 'logs' / 'llama-production-relance.log'
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log('Relance du llama-server de production : %s' % ' '.join(p['argv']))
        with open(str(log_path), 'ab') as out:
            subprocess.Popen(p['argv'], cwd=p['cwd'] or None, env=p['env'] or None, stdout=out,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             start_new_session=True)
        if p.get('port') and not _health(p['port']):
            log('  -> ne répond pas sur le port %s (journal : %s)' % (p['port'], log_path))
            ok = False
        else:
            log('  -> relancé (journal : %s)' % log_path)
    for u in [x for x in units if x['kind'] != 'llm']:
        ok = _start_unit(u, log) and ok
    if ok:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        state_path.replace(state_path.with_name('services_arretes.%s.json' % stamp))
    return ok


def _start_unit(u, log):
    log('Démarrage de %s (%s)…' % (u['id'], u['kind']))
    r = run(['systemctl', 'start', u['id']], timeout=300)
    state = _wait_state(u['id'], 'active')
    log('  -> %s' % state)
    if state != 'active' or r.returncode != 0:
        for line in run(['journalctl', '-u', u['id'], '-n', '15', '--no-pager'],
                        timeout=30).stdout.splitlines()[-15:]:
            log('     ' + line)
        return False
    return True
