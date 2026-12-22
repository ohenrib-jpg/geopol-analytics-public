"""
Commandes du banc (à lancer depuis le dossier de l'application, en root) :

  etat        ce qui est prêt, ce qui tourne
  preparer    cas (site en marche), llama.cpp récent, modèles      — site EN MARCHE
  arreter     arrête le site, Celery et le llama-server de production
  essai       3 cas et 1 question par modèle, puis durée estimée     — site ARRÊTÉ
  lancer      tout le banc (reprend où il s'est arrêté)              — site ARRÊTÉ
  rapport     rapport.html et rapport.json
  redemarrer  relance exactement ce que « arreter » a arrêté
  actualiser  plus tard : résultats de marché arrivés à l'horizon     — site EN MARCHE
"""

import argparse
import json
import os
import signal
import sys
from datetime import datetime
from pathlib import Path

from . import host
from .candidates import BY_KEY, select


class Log:
    def __init__(self, workdir):
        self.path = Path(workdir) / 'logs' / 'banc.log'

    def __call__(self, msg=''):
        print(msg, flush=True)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(str(self.path), 'a', encoding='utf-8') as f:
                f.write('%s %s\n' % (datetime.now().strftime('%H:%M:%S'), msg))
        except OSError:
            pass


def _config_path(workdir):
    return Path(workdir) / 'config.json'


def _cases_path(workdir):
    return Path(workdir) / 'cas.json'


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    tmp.replace(path)


def _candidates(args, config=None):
    extra = [k for k in (args.avec or '').split(',') if k]
    only = [k for k in (args.seulement or '').split(',') if k]
    if not extra and not only and config:
        only = config.get('candidates') or []
    return select(extra, only)


def _machine(workdir):
    r = host.resources(workdir)
    return '%s vCPU, %s de mémoire' % (r['cpus'], host.gb(r['mem_total']))


# ── etat ────────────────────────────────────────────────────────────────────

def cmd_etat(args, log):
    from . import bench
    r = host.resources(args.dossier)
    log('Machine     : %s vCPU, mémoire %s (disponible %s), %s' % (
        r['cpus'], host.gb(r['mem_total']), host.gb(r['mem_available']), r['libc'] or 'libc ?'))
    log('Disque      : %s libres sur %s' % (host.gb(r['disk_free']), r['disk_path']))
    log('Application : %s' % args.appdir)
    units = host.app_units(args.appdir)
    for u in units:
        log('  service %-40s %-7s %s' % (u['Id'], u['kind'], u.get('ActiveState')))
    py = host.app_python(units)
    if py:
        log('Python de l’application : %s' % py)
        log('  -> copiez cette ligne dans le terminal :  PY=%s' % py)
    for p in host.llama_processes(exclude_under=args.dossier):
        log('  llama-server de production : pid %d, port %s, modèle %s, %s' % (
            p['pid'], p['port'], p['model'], p['unit'] or 'lancé hors systemd'))
    config = _load_json(_config_path(args.dossier))
    doc = _load_json(_cases_path(args.dossier))
    if not config:
        log('Banc       : non préparé (commande « preparer »)')
        return 0
    log('llama.cpp   : %s (%s)' % (config.get('llama_version'), config.get('binary')))
    for key in config['candidates']:
        path = Path(config['models'][key])
        log('  modèle %-12s %s %s' % (key, 'présent ' if path.exists() else 'MANQUANT', path))
    if doc:
        rows = bench.read_jsonl(bench.results_file(args.dossier))
        log('Cas         : %d arbitrages, %d questions (préparés le %s)' % (
            len(doc['cases']), len(doc['chat']), doc['meta'].get('prepared_at')))
        for key in config['candidates']:
            n_arb = len({x['item'] for x in rows if x['candidate'] == key and x['kind'] == 'arb'})
            n_chat = len({x['item'] for x in rows if x['candidate'] == key and x['kind'] == 'chat'})
            log('  %-12s %3d / %d arbitrages, %2d / %d questions' % (
                key, n_arb, len(doc['cases']), n_chat, len(doc['chat'])))
    state = _load_json(Path(args.dossier) / host.STATE_FILE)
    if state:
        log('Système arrêté par le banc le %s (« redemarrer » pour le relancer)' % state['stopped_at'])
    return 0


# ── preparer ────────────────────────────────────────────────────────────────

def cmd_preparer(args, log):
    from . import cases, llama
    workdir = Path(args.dossier)
    workdir.mkdir(parents=True, exist_ok=True)
    host.load_dotenv(args.appdir)
    config = _load_json(_config_path(workdir)) or {}
    candidates = _candidates(args)
    log('Candidats : %s' % ', '.join(c['key'] for c in candidates))

    # 1. Les cas, tant que le site tourne (la recherche sémantique sert au chat)
    if args.sans_cas and _cases_path(workdir).exists():
        log('1. Cas : conservés (%s)' % _cases_path(workdir))
    else:
        db = os.environ.get('DATABASE_URL')
        if not db:
            log('DATABASE_URL introuvable (ni dans l’environnement ni dans %s/.env)' % args.appdir)
            return 2
        log('1. Arbitrages enregistrés et conflits rejoués depuis les observations (lecture seule)…')
        arb, stats = cases.load_cases(db, max_cases=args.max_cas, log=log)
        if not arb:
            log('Ni arbitrage v2 enregistré ni conflit dans les observations : rien à rejouer.')
            return 2
        log('   Contexte des questions du chat (recherche sémantique du site)…')
        chat = cases.build_chat_cases(log=log)
        _write_json(_cases_path(workdir), {'meta': {'prepared_at': datetime.now().isoformat(timespec='seconds'),
                                                    'cas': stats}, 'cases': arb, 'chat': chat})
        log('   -> %s' % _cases_path(workdir))

    # 2. llama.cpp
    log('2. llama.cpp…')
    libc = host.glibc_version(host.resources(workdir)['libc'])
    if not args.llama_server and libc and libc < (2, 35):
        log('   Attention : glibc %d.%d ; le binaire publié demande 2.35 (Ubuntu 22.04). '
            'S’il ne démarre pas, voir le plan B de PROCEDURE.md.' % libc)
    if args.llama_server:
        binary = Path(args.llama_server)
    else:
        try:
            binary = llama.install_llama_cpp(workdir, log=log)
        except Exception as e:
            log('   Installation impossible : %s' % e)
            log('   Plan B : compiler llama.cpp (voir PROCEDURE.md) puis --llama-server CHEMIN.')
            return 3
    try:
        version = llama.server_version(binary)
    except Exception as e:
        log(str(e))
        log('   Plan B : compiler llama.cpp (voir PROCEDURE.md) puis --llama-server CHEMIN.')
        return 3
    log('   llama-server %s : %s' % (version, binary))

    # 3. Modèles
    log('3. Modèles…')
    models = dict(config.get('models') or {})
    # Fichier du modèle de production : option, llama-server en marche, service systemd
    # (même arrêté), sinon celui déjà retenu par une préparation précédente
    current = args.modele_actuel or host.production_model(args.appdir, workdir)
    if not current and Path(models.get('actuel') or '').is_file():
        current = models['actuel']
    infos, missing_bytes = {}, 0
    for cand in candidates:
        if cand['key'] == 'actuel' and current and Path(current).exists():
            models['actuel'] = str(current)
            log('   actuel : %s' % current)
            continue
        dest = llama.model_path(workdir, cand)
        models[cand['key']] = str(dest)
        if not dest.exists():
            infos[cand['key']] = llama.hf_file_info(cand['repo'], cand['file']) or {}
            missing_bytes += infos[cand['key']].get('size') or 3e9
    free = host.resources(workdir)['disk_free']
    if missing_bytes and free < missing_bytes + 1.5e9:
        log('   Espace insuffisant : %s à télécharger, %s libres.' % (host.gb(missing_bytes), host.gb(free)))
        return 4
    for cand in candidates:
        if cand['key'] in infos:
            llama.ensure_model(workdir, cand, log=log, info=infos[cand['key']])
    _write_json(_config_path(workdir), {
        'candidates': [c['key'] for c in candidates], 'models': models,
        'binary': str(binary), 'llama_version': version,
        'prepared_at': datetime.now().isoformat(timespec='seconds')})
    log('Préparation terminée. Étape suivante : « arreter », puis « essai ».')
    return 0


# ── essai / lancer / rapport ────────────────────────────────────────────────

def _ready(args, log):
    config = _load_json(_config_path(args.dossier))
    doc = _load_json(_cases_path(args.dossier))
    if not config or not doc:
        log('Banc non préparé : lancez d’abord « preparer ».')
        return None, None, None
    candidates = _candidates(args, config)
    missing = [c['key'] for c in candidates if c['key'] not in config['models']
               or not Path(config['models'][c['key']]).exists()]
    if missing:
        log('Modèles manquants : %s (relancez « preparer »).' % ', '.join(missing))
        return None, None, None
    if not args.meme_si_actif:
        running = host.production_running(args.appdir, args.dossier)
        if running:
            log('Le système tourne encore (%s) : lancez « arreter » d’abord, '
                'ou --meme-si-actif pour passer outre (mesures faussées).' % ', '.join(running))
            return None, None, None
    return config, doc, candidates


def _run(args, log, **limits):
    from . import bench
    config, doc, candidates = _ready(args, log)
    if not config:
        return 2
    binary = Path(args.llama_server or config['binary'])
    try:
        outcome = bench.run(args.dossier, candidates, config['models'], doc, binary,
                            args.threads, args.ctx, args.port, chunk=args.tranche,
                            max_hours=args.max_heures, log=log, **limits)
    except KeyboardInterrupt:
        log('Arrêté. « lancer » reprendra là où le banc s’est arrêté.')
        return 130
    rows, total = bench.projection(args.dossier, candidates, doc)
    log('')
    log('%-14s %10s %10s %8s %8s %10s' % ('Modèle', 'arbitrage', 'chat', 'reste', 'reste', 'durée'))
    for r in rows:
        log('%-14s %10s %10s %8s %8s %10s' % (
            r['candidate'], 'ÉCHEC' if r['failed'] else '%s s' % r['mean_arb_s'],
            '%s s' % r['mean_chat_s'] if r['mean_chat_s'] else '—', r['left_arb'], r['left_chat'],
            '%s h' % r['estimate_h'] if r['estimate_h'] is not None else '—'))
    log('Durée restante estimée : %s h' % total)
    _write_report(args, config, doc, candidates, log)
    return 0 if outcome.get('stopped') is None else 1


def _write_report(args, config, doc, candidates, log):
    from . import report
    report.write_report(args.dossier, doc, candidates, extra={
        'llama_version': config.get('llama_version'), 'machine': _machine(args.dossier),
        'models': config.get('models')})
    log('Rapport : %s' % (Path(args.dossier) / 'rapport.html'))


def cmd_essai(args, log):
    return _run(args, log, limit_cases=args.cas, limit_chat=1)


def cmd_lancer(args, log):
    return _run(args, log)


def cmd_rapport(args, log):
    config = _load_json(_config_path(args.dossier))
    doc = _load_json(_cases_path(args.dossier))
    if not config or not doc:
        log('Banc non préparé.')
        return 2
    _write_report(args, config, doc, _candidates(args, config), log)
    return 0


def cmd_actualiser(args, log):
    """Résultats de marché arrivés à l'horizon depuis le banc : aucun modèle n'est
    rejoué, le site peut tourner."""
    from . import cases
    config = _load_json(_config_path(args.dossier))
    doc = _load_json(_cases_path(args.dossier))
    if not config or not doc:
        log('Banc non préparé.')
        return 2
    host.load_dotenv(args.appdir)
    db = os.environ.get('DATABASE_URL')
    if not db:
        log('DATABASE_URL introuvable (ni dans l’environnement ni dans %s/.env)' % args.appdir)
        return 2
    before = sum(1 for c in doc['cases'] if c.get('outcome_pct') is not None)
    added = cases.refresh_outcomes(doc, *cases.read_tables(db))
    doc['meta'].setdefault('cas', {})['avec_resultat'] = before + added
    doc['meta']['actualise_le'] = datetime.now().isoformat(timespec='seconds')
    _write_json(_cases_path(args.dossier), doc)
    waiting = len(doc['cases']) - before - added
    log('%d résultat(s) de marché ajouté(s) ; %d cas en ont un, %d attendent encore leur horizon.'
        % (added, before + added, waiting))
    _write_report(args, config, doc, _candidates(args, config), log)
    return 0


def cmd_arreter(args, log):
    host.stop_system(args.appdir, args.dossier, log=log)
    left = host.production_running(args.appdir, args.dossier)
    if left:
        log('Encore actif : %s' % ', '.join(left))
        return 1
    log('Système arrêté (PostgreSQL et Redis restent en marche). Relance : « redemarrer ».')
    return 0


def cmd_redemarrer(args, log):
    ok = host.start_system(args.dossier, log=log)
    log('Système relancé.' if ok else 'Relance incomplète : voir les messages ci-dessus.')
    return 0 if ok else 1


COMMANDS = {'etat': cmd_etat, 'preparer': cmd_preparer, 'arreter': cmd_arreter,
            'actualiser': cmd_actualiser,
            'essai': cmd_essai, 'lancer': cmd_lancer, 'rapport': cmd_rapport,
            'redemarrer': cmd_redemarrer}


def parser():
    p = argparse.ArgumentParser(prog='python -m banc_llm', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('commande', choices=sorted(COMMANDS))
    p.add_argument('--dossier', default=str(host.DEFAULT_WORKDIR),
                   help='dossier du banc (modèles, cas, résultats) [%(default)s]')
    p.add_argument('--appdir', default=str(host.APP_DIR), help='dossier de l’application [%(default)s]')
    p.add_argument('--avec', default='', help='candidats en plus : ' + ','.join(
        k for k, c in BY_KEY.items() if not c['default']))
    p.add_argument('--seulement', default='', help='liste exacte des candidats (clés séparées par des virgules)')
    p.add_argument('--llama-server', help='binaire llama-server à utiliser (plan B)')
    p.add_argument('--modele-actuel', help='fichier GGUF du modèle de production')
    p.add_argument('--max-cas', type=int, default=120, help='arbitrages rejoués au plus [%(default)s]')
    p.add_argument('--sans-cas', action='store_true', help='preparer : garder les cas déjà extraits')
    p.add_argument('--cas', type=int, default=3, help='essai : arbitrages par modèle [%(default)s]')
    p.add_argument('--threads', type=int, default=os.cpu_count() or 8)
    p.add_argument('--ctx', type=int, default=8192, help='contexte du llama-server [%(default)s]')
    p.add_argument('--port', type=int, default=8095)
    p.add_argument('--tranche', type=int, default=20, help='cas par tranche [%(default)s]')
    p.add_argument('--max-heures', type=float, help='lancer : s’arrête proprement après N heures')
    p.add_argument('--meme-si-actif', action='store_true', help='ne pas exiger l’arrêt du système')
    return p


def _interrupt(signum, frame):
    raise KeyboardInterrupt('signal %d' % signum)


def install_signal_handlers():
    """kill (SIGTERM) et coupure SSH (SIGHUP) : arrêt propre, llama-server du banc compris.
    Sous nohup, SIGHUP reste ignoré : le banc doit survivre à la déconnexion."""
    signal.signal(signal.SIGTERM, _interrupt)
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        signal.signal(signal.SIGHUP, _interrupt)


def main(argv=None):
    args = parser().parse_args(argv)
    install_signal_handlers()
    if str(args.appdir) not in sys.path:
        sys.path.insert(0, str(args.appdir))
    log = Log(args.dossier)
    try:
        code = COMMANDS[args.commande](args, log)
    except KeyboardInterrupt:
        log('Interrompu.')
        code = 130
    except ImportError as e:
        log('Module manquant (%s) : lancez le banc avec le python de l’application '
            '(« etat » l’indique), par exemple /var/www/geopol/venv/bin/python -m banc_llm …' % e)
        code = 2
    sys.exit(code)
