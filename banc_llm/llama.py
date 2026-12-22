"""
llama.cpp et les modèles : téléchargements reprenables et vérifiés, lancement
d'un llama-server dédié au banc, appel /v1/chat/completions en flux.

Le banc n'utilise jamais le llama-server de production : il installe une
version récente de llama.cpp dans son propre dossier (les architectures Qwen3.5
et Ministral 3 sont récentes) et la lance sur un autre port.

Bibliothèque standard uniquement.
"""

import hashlib
import http.client
import json
import os
import re
import socket
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

GITHUB_RELEASES = 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30'
HF_API = 'https://huggingface.co/api/models/{repo}?blobs=true'
HF_FILE = 'https://huggingface.co/{repo}/resolve/main/{file}'
HEADERS = {'User-Agent': 'geopol-llm-bench/1.0'}


class BenchError(RuntimeError):
    pass


def http_json(url, timeout=60):
    req = urllib.request.Request(url, headers=dict(HEADERS, Accept='application/json'))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def sha256_of(path, chunk=8 << 20):
    h = hashlib.sha256()
    with open(str(path), 'rb') as f:
        for block in iter(lambda: f.read(chunk), b''):
            h.update(block)
    return h.hexdigest()


def download(url, dest, size=None, sha256=None, log=print, attempts=8):
    """Téléchargement reprenable (fichier .part, en-tête Range), vérifié si possible.

    Un transfert coupé sans erreur (fin de flux prématurée) reprend aussi : seule
    la taille attendue dit qu'un fichier est complet."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    expected = size
    for attempt in range(1, attempts + 1):
        have = part.stat().st_size if part.exists() else 0
        if expected and have >= expected:
            break
        headers = dict(HEADERS)
        if have:
            headers['Range'] = 'bytes=%d-' % have
        problem = None
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                        timeout=120) as resp:
                if have and resp.status != 206:   # Range ignoré : on recommence
                    have = 0
                expected = expected or (have + int(resp.headers.get('Content-Length') or 0)) or None
                done, last = have, time.time()
                with open(str(part), 'ab' if have else 'wb') as f:
                    for block in iter(lambda: resp.read(1 << 20), b''):
                        f.write(block)
                        done += len(block)
                        if time.time() - last > 15:
                            log('    %s : %.0f %% (%.2f / %.2f Go)' % (
                                dest.name, 100.0 * done / expected if expected else 0, done / 1e9,
                                (expected or 0) / 1e9))
                            last = time.time()
            if not expected or part.stat().st_size >= expected:
                break
            problem = 'transfert coupé à %.2f Go' % (part.stat().st_size / 1e9)
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            problem = str(e) or e.__class__.__name__
        if attempt == attempts:
            raise BenchError('Téléchargement impossible de %s : %s' % (url, problem))
        log('    %s, reprise dans %d s…' % (problem, 3 * attempt))
        time.sleep(3 * attempt)
    got = part.stat().st_size
    if expected and got != expected:
        raise BenchError('%s : taille %d au lieu de %d' % (dest.name, got, expected))
    if sha256:
        log('    vérification de l’empreinte de %s…' % dest.name)
        digest = sha256_of(part)
        if digest != sha256:
            part.unlink()
            raise BenchError('%s : empreinte sha256 incorrecte, fichier supprimé' % dest.name)
    part.replace(dest)
    return dest


# ── Modèles ─────────────────────────────────────────────────────────────────

def hf_file_info(repo, filename):
    """Taille et empreinte du fichier sur Hugging Face (None si l'API ne répond pas)."""
    try:
        data = http_json(HF_API.format(repo=repo))
    except Exception:
        return None
    for s in data.get('siblings', []):
        if s.get('rfilename') == filename:
            lfs = s.get('lfs') or {}
            return {'size': lfs.get('size') or s.get('size'), 'sha256': lfs.get('sha256')}
    raise BenchError('%s absent du dépôt %s' % (filename, repo))


def model_path(workdir, candidate):
    return Path(workdir) / 'modeles' / candidate['file']


def ensure_model(workdir, candidate, log=print, info=None):
    dest = model_path(workdir, candidate)
    if dest.exists():
        return dest
    info = info or hf_file_info(candidate['repo'], candidate['file']) or {}
    log('  Téléchargement de %s (%s)…' % (candidate['file'],
                                         '%.2f Go' % (info['size'] / 1e9) if info.get('size') else '?'))
    return download(HF_FILE.format(repo=candidate['repo'], file=candidate['file']), dest,
                    size=info.get('size'), sha256=info.get('sha256'), log=log)


# ── llama.cpp ───────────────────────────────────────────────────────────────

def pick_asset(release):
    tag = release.get('tag_name', '')
    assets = release.get('assets') or []
    exact = 'llama-%s-bin-ubuntu-x64.tar.gz' % tag
    for a in assets:
        if a.get('name') == exact:
            return a
    for a in assets:
        if re.match(r'^llama-.+-bin-ubuntu-x64\.(tar\.gz|zip)$', a.get('name', '')):
            return a
    raise BenchError('Aucune archive « ubuntu-x64 » dans la version %s de llama.cpp' % tag)


def pick_release(releases):
    """Plus récente version publiant le binaire CPU Ubuntu x64. Les versions stables
    (v0.5.0…, marquées « latest ») n'en portent pas ; les compilations (b11371…,
    marquées « pre-release ») si."""
    for release in releases:
        if release.get('draft'):
            continue
        try:
            return release, pick_asset(release)
        except BenchError:
            continue
    raise BenchError('Aucune version récente de llama.cpp ne publie de binaire « ubuntu-x64 »')


def safe_extract(archive, target):
    """Extraction sans sortie du dossier cible (chemins absolus, « .. », liens externes)."""
    target = Path(target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(str(archive), 'r:*') as tar:
        members = []
        for m in tar.getmembers():
            dest = (target / m.name).resolve()
            if not str(dest).startswith(str(target) + os.sep) and dest != target:
                raise BenchError('Archive refusée : chemin hors du dossier (%s)' % m.name)
            if m.issym() or m.islnk():
                link = (dest.parent / m.linkname).resolve() if m.issym() else (target / m.linkname).resolve()
                if not str(link).startswith(str(target) + os.sep):
                    raise BenchError('Archive refusée : lien hors du dossier (%s)' % m.name)
            members.append(m)
        if hasattr(tarfile, 'data_filter'):
            tar.extractall(str(target), members=members, filter='data')
        else:
            tar.extractall(str(target), members=members)


def find_server(root):
    root = Path(root)
    if not root.exists():
        return None
    for p in sorted(root.rglob('llama-server')):
        if p.is_file():
            p.chmod(p.stat().st_mode | 0o111)
            return p
    return None


def server_version(binary):
    r = subprocess.run([str(binary), '--version'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=60, cwd=str(Path(binary).parent),
                       env=_server_env(binary))
    if r.returncode != 0:
        raise BenchError('llama-server ne démarre pas sur ce serveur :\n%s' % r.stdout[-1500:])
    m = re.search(r'version:\s*(.+)', r.stdout)
    return m.group(1).strip() if m else (r.stdout.strip().splitlines() or ['?'])[-1][:80]


def install_llama_cpp(workdir, log=print):
    """Dernière compilation publiée de llama.cpp (binaire CPU Ubuntu x64), dans le dossier du banc."""
    release, asset = pick_release(http_json(GITHUB_RELEASES))
    tag = release['tag_name']
    target = Path(workdir) / 'llama.cpp' / tag
    server = find_server(target)
    if server:
        return server
    digest = (asset.get('digest') or '')
    archive = Path(workdir) / 'llama.cpp' / asset['name']
    log('  Téléchargement de llama.cpp %s (%s)…' % (tag, asset['name']))
    download(asset['browser_download_url'], archive, size=asset.get('size'),
             sha256=digest[7:] if digest.startswith('sha256:') else None, log=log)
    safe_extract(archive, target)
    archive.unlink()
    server = find_server(target)
    if not server:
        raise BenchError('llama-server introuvable dans %s' % asset['name'])
    return server


BENCH_MARK = 'GEOPOL_LLM_BENCH'


def _server_env(binary):
    env = dict(os.environ)
    env[BENCH_MARK] = '1'          # distingue les serveurs du banc de celui de production
    libdir = str(Path(binary).parent)
    env['LD_LIBRARY_PATH'] = libdir + (':' + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
    return env


_HELP_CACHE = {}


def server_help(binary):
    key = str(binary)
    if key not in _HELP_CACHE:
        r = subprocess.run([key, '--help'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=60, cwd=str(Path(binary).parent),
                           env=_server_env(binary))
        _HELP_CACHE[key] = r.stdout
    return _HELP_CACHE[key]


def free_port(preferred):
    for port in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise BenchError('Aucun port libre à partir de %d' % preferred)


class LoadError(BenchError):
    pass


def exit_reason(code):
    """Cause lisible de l'arrêt d'un llama-server."""
    signals = {4: 'instruction processeur non prise en charge : binaire prévu pour un autre processeur',
               9: 'processus tué, mémoire probablement insuffisante',
               11: 'plantage (erreur de segmentation)', 6: 'arrêt sur erreur interne'}
    if code is None:
        return 'en cours'
    sig = -code if code < 0 else (code - 128 if code > 128 else None)
    if sig in signals:
        return signals[sig]
    return 'code de sortie %d' % code


class LlamaServer:
    """Un llama-server du banc pour un modèle : lancement, attente, mémoire, arrêt."""

    def __init__(self, binary, model, port, threads, ctx, log_path):
        self.binary, self.model = Path(binary), Path(model)
        self.port, self.threads, self.ctx = port, threads, ctx
        self.log_path = Path(log_path)
        self.proc = None
        self.load_s = None

    @property
    def base_url(self):
        return 'http://127.0.0.1:%d' % self.port

    def command(self):
        helptext = server_help(self.binary)
        cmd = [str(self.binary), '-m', str(self.model), '--host', '127.0.0.1',
               '--port', str(self.port), '-c', str(self.ctx), '-t', str(self.threads),
               '-np', '1', '--jinja']
        if '--threads-batch' in helptext:
            cmd += ['-tb', str(self.threads)]
        if '--no-webui' in helptext:
            cmd.append('--no-webui')
        # Comme le « /no_think » de la production : pas de réflexion préalable
        if re.search(r'--reasoning\s', helptext) or '-rea,' in helptext:
            cmd += ['--reasoning', 'off']
        return cmd

    def start(self, timeout=900):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(str(self.log_path), 'ab')
        log.write(('\n===== %s  %s =====\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), self.model.name)).encode())
        log.flush()
        self._log_offset = log.tell()      # le message d'erreur ne cite que ce lancement
        t0 = time.time()
        self.proc = subprocess.Popen(self.command(), cwd=str(self.binary.parent),
                                     env=_server_env(self.binary), stdout=log,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True)
        log.close()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                raise LoadError('le modèle ne se charge pas (%s) :\n%s' % (
                    exit_reason(self.proc.returncode), self._log_tail()))
            try:
                with urllib.request.urlopen(self.base_url + '/health', timeout=5) as r:
                    if r.status == 200:
                        self.load_s = round(time.time() - t0, 1)
                        return self
            except Exception:
                pass
            time.sleep(1)
        self.stop()
        raise LoadError('chargement trop long (> %d s)' % timeout)

    def _log_tail(self, n=25):
        try:
            with open(str(self.log_path), 'rb') as f:
                f.seek(getattr(self, '_log_offset', 0))
                lines = f.read().decode('utf-8', errors='replace').splitlines()
        except OSError:
            return ''
        return '\n'.join(lines[-n:])

    def peak_rss(self):
        """Pic de mémoire résidente du processus (octets)."""
        if not self.proc:
            return None
        try:
            for line in Path('/proc/%d/status' % self.proc.pid).read_text().splitlines():
                if line.startswith('VmHWM:'):
                    return int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            return None
        return None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=30)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()


# ── Appel du modèle ─────────────────────────────────────────────────────────

def chat(base_url, system_prompt, user_prompt, sampling, timeout_s, seed=42):
    """POST /v1/chat/completions en flux : le gabarit de conversation est celui du
    fichier GGUF. Au-delà de timeout_s, la connexion est fermée (le serveur arrête
    alors la génération) et l'appel compte comme un échec, comme en production."""
    body = {
        'messages': [{'role': 'system', 'content': system_prompt},
                     {'role': 'user', 'content': user_prompt}],
        'stream': True, 'seed': seed,
        'temperature': sampling['temperature'], 'top_p': sampling['top_p'],
        'top_k': sampling['top_k'], 'repeat_penalty': sampling['repeat_penalty'],
        'max_tokens': sampling['max_tokens'],
        'chat_template_kwargs': {'enable_thinking': False},
        'stream_options': {'include_usage': True},
    }
    req = urllib.request.Request(base_url + '/v1/chat/completions',
                                 data=json.dumps(body).encode('utf-8'), method='POST',
                                 headers=dict(HEADERS, **{'Content-Type': 'application/json'}))
    t0 = time.time()
    out = {'status': 'ok', 'content': '', 'reasoning_chars': 0, 'ttft': None, 'error': None,
           'prompt_tokens': None, 'completion_tokens': None, 'prompt_per_s': None,
           'gen_per_s': None}
    parts, reasoning = [], 0
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            for raw in resp:
                if time.time() - t0 > timeout_s:
                    out['status'] = 'timeout'
                    break
                line = raw.decode('utf-8', 'replace').strip()
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if data == '[DONE]':
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                for choice in chunk.get('choices') or []:
                    delta = choice.get('delta') or {}
                    if delta.get('content'):
                        if out['ttft'] is None:
                            out['ttft'] = round(time.time() - t0, 2)
                        parts.append(delta['content'])
                    if delta.get('reasoning_content'):
                        reasoning += len(delta['reasoning_content'])
                usage = chunk.get('usage') or {}
                if usage:
                    out['prompt_tokens'] = usage.get('prompt_tokens')
                    out['completion_tokens'] = usage.get('completion_tokens')
                timings = chunk.get('timings') or {}
                if timings:
                    out['prompt_per_s'] = _round(timings.get('prompt_per_second'))
                    out['gen_per_s'] = _round(timings.get('predicted_per_second'))
                    out['prompt_tokens'] = out['prompt_tokens'] or timings.get('prompt_n')
                    out['completion_tokens'] = out['completion_tokens'] or timings.get('predicted_n')
    except socket.timeout:
        out['status'] = 'timeout'
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        if isinstance(getattr(e, 'reason', None), socket.timeout):
            out['status'] = 'timeout'
        else:
            out['status'], out['error'] = 'error', (str(e) or e.__class__.__name__)[:300]
    out['content'] = ''.join(parts)
    out['reasoning_chars'] = reasoning
    out['elapsed'] = round(time.time() - t0, 2)
    return out


def _round(v, nd=1):
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None
