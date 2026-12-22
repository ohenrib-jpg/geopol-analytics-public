"""
Déroulé du banc : pour chaque modèle, chaque cas, l'appel tel que la production
le ferait, puis le jugement par les fonctions de la production :

- nettoyage de la réponse : LlamaClient._clean_chat_response ;
- lecture et contrôle : arbiter_v2.parse_response puis arbiter_v2.validate ;
- sans réponse valide, la production retient WATCH (conflict_unresolved) ;
- résultat à l'horizon : measurement.classify_outcome sur le mouvement mesuré.

Les cas passent par tranches, tous les modèles à chaque tranche : un banc
interrompu reste comparable entre modèles, et reprend là où il s'est arrêté.
"""

import json
import re
import statistics
import time
from datetime import datetime
from pathlib import Path

from . import llama

# LlamaClient.model_configs['default'] (appel structuré du Trade-Bot) et ['chat']
ARBITRATION_SAMPLING = {'temperature': 0.2, 'top_p': 0.85, 'top_k': 40,
                        'repeat_penalty': 1.1, 'max_tokens': 4096}
CHAT_SAMPLING = {'temperature': 0.3, 'top_p': 0.85, 'top_k': 40,
                 'repeat_penalty': 1.1, 'max_tokens': 1200}
# HybridLLMService._try_local_structured : timeout=180
ARBITRATION_TIMEOUT_S = 180
CHAT_TIMEOUT_S = 300
DEFAULT_CHUNK = 20
RAW_KEEP = 6000


def results_file(workdir):
    return Path(workdir) / 'resultats' / 'resultats.jsonl'


def servers_file(workdir):
    return Path(workdir) / 'resultats' / 'chargements.jsonl'


def _append(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')


def read_jsonl(path):
    out = []
    try:
        with open(str(path), encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue      # ligne tronquée par une interruption
    except OSError:
        pass
    return out


def _strip_think(text):
    text = re.sub(r'<think(?:ing)?>.*?</think(?:ing)?>', '', text or '', flags=re.S | re.I)
    return re.sub(r'</?think(?:ing)?>', '', text, flags=re.I).strip()


def score_arbitration(case, call):
    """Jugement d'une réponse d'arbitrage avec les fonctions de la production."""
    from Flask.llama_client import LlamaClient
    from Flask.modules.tradebot import arbiter_v2
    from Flask.modules.tradebot.measurement import classify_outcome

    cleaned = LlamaClient._clean_chat_response(None, call['content']) if call['content'] else ''
    rec, reason = None, None
    if call['status'] != 'ok' or len(cleaned) < 2:
        reason = 'echec'     # même motif que la production (« local:echec »)
    else:
        rec, reason = arbiter_v2.validate(arbiter_v2.parse_response(cleaned), case['conv'])
    effective = rec['action'] if rec else 'WATCH'
    outcome = (classify_outcome(effective, case['outcome_pct'])
               if case.get('outcome_pct') is not None else None)
    ref = (case.get('reference') or {}).get('action')
    return {'accepted': rec is not None, 'reason': reason, 'recommendation': rec,
            'action': effective, 'outcome': outcome,
            'agrees_reference': (effective == ref) if ref else None,
            'raw': call['content'][:RAW_KEEP]}


def _record(candidate, kind, item_id, call, extra):
    rec = {'candidate': candidate['key'], 'kind': kind, 'item': item_id,
           'at': datetime.now().isoformat(timespec='seconds')}
    for k in ('status', 'elapsed', 'ttft', 'prompt_tokens', 'completion_tokens',
              'prompt_per_s', 'gen_per_s', 'reasoning_chars', 'error'):
        rec[k] = call.get(k)
    rec.update(extra)
    return rec


def plan_rounds(cases, chat, chunk, limit_cases=None, limit_chat=None):
    """Tranches de cas ; le chat passe avec la première tranche."""
    cases = cases[:limit_cases] if limit_cases is not None else cases
    chat = chat[:limit_chat] if limit_chat is not None else chat
    rounds = [cases[i:i + chunk] for i in range(0, len(cases), chunk)] or [[]]
    return [(r, list(chat) if i == 0 else []) for i, r in enumerate(rounds)]


def run(workdir, candidates, model_paths, doc, binary, threads, ctx, port,
        chunk=DEFAULT_CHUNK, limit_cases=None, limit_chat=None, max_hours=None,
        log=print, server_factory=None):
    """Joue les cas manquants. Rend {'complete': bool, 'stopped': motif ou None}."""
    workdir = Path(workdir)
    results = results_file(workdir)
    done = {(r['candidate'], r['kind'], r['item']) for r in read_jsonl(results)}
    failed = set()
    deadline = time.time() + max_hours * 3600 if max_hours else None
    factory = server_factory or (lambda cand, path: llama.LlamaServer(
        binary, path, llama.free_port(port), threads, ctx,
        workdir / 'logs' / ('llama-%s.log' % cand['key'])))
    rounds = plan_rounds(doc['cases'], doc['chat'], chunk, limit_cases, limit_chat)

    for n, (round_cases, round_chat) in enumerate(rounds, 1):
        for cand in candidates:
            if cand['key'] in failed:
                continue
            todo = ([('arb', c) for c in round_cases if (cand['key'], 'arb', c['case_id']) not in done]
                    + [('chat', q) for q in round_chat if (cand['key'], 'chat', q['id']) not in done])
            if not todo:
                continue
            if deadline and time.time() > deadline:
                log('Durée maximale atteinte : arrêt propre. Relancez « lancer » pour continuer.')
                return {'complete': False, 'stopped': 'duree'}
            log('[tranche %d/%d] %s : %d appel(s)' % (n, len(rounds), cand['label'], len(todo)))
            server = factory(cand, model_paths[cand['key']])
            try:
                server.start()
            except llama.LoadError as e:
                failed.add(cand['key'])
                _append(servers_file(workdir), {'candidate': cand['key'], 'status': 'echec_chargement',
                                                'error': str(e)[-1500:], 'round': n})
                log('  ÉCHEC du chargement, modèle écarté du banc :\n  ' + str(e).replace('\n', '\n  '))
                continue
            t_round = time.time()
            try:
                llama.chat(server.base_url, 'Tu es un assistant.', 'Bonjour.',
                           dict(CHAT_SAMPLING, max_tokens=8), 60)          # mise en route
                for kind, item in todo:
                    if deadline and time.time() > deadline:
                        break
                    if kind == 'arb':
                        call = llama.chat(server.base_url, item['system_prompt'], item['user_prompt'],
                                          ARBITRATION_SAMPLING, ARBITRATION_TIMEOUT_S)
                        rec = _record(cand, 'arb', item['case_id'], call, score_arbitration(item, call))
                        log('  %-10s %-5s %6.1f s  %s' % (item['asset_id'][:10], rec['action'],
                                                          call['elapsed'],
                                                          'accepté' if rec['accepted'] else rec['reason']))
                    else:
                        call = llama.chat(server.base_url, item['system_prompt'], item['user_prompt'],
                                          CHAT_SAMPLING, CHAT_TIMEOUT_S)
                        answer = _strip_think(call['content'])
                        rec = _record(cand, 'chat', item['id'], call, {'answer': answer[:RAW_KEEP]})
                        log('  chat %s %6.1f s  %d caractères' % (item['id'], call['elapsed'], len(answer)))
                    _append(results, rec)
                    done.add((cand['key'], kind, rec['item']))
            except KeyboardInterrupt:
                log('Interrompu : les réponses déjà obtenues sont conservées.')
                raise
            finally:
                peak = server.peak_rss()
                server.stop()
                _append(servers_file(workdir), {'candidate': cand['key'], 'status': 'ok', 'round': n,
                                                'load_s': server.load_s, 'peak_rss': peak,
                                                'busy_s': round(time.time() - t_round, 1)})
    complete = all((c['key'], 'arb', a['case_id']) in done or c['key'] in failed
                   for c in candidates for r, _ in rounds for a in r)
    return {'complete': complete, 'stopped': None}


def projection(workdir, candidates, doc):
    """Durée restante estimée, d'après les temps mesurés de chaque modèle."""
    rows = read_jsonl(results_file(workdir))
    loads = read_jsonl(servers_file(workdir))
    n_rounds = max(1, -(-len(doc['cases']) // DEFAULT_CHUNK))
    out, total = [], 0.0
    for cand in candidates:
        mine = [r for r in rows if r['candidate'] == cand['key']]
        arb = [r['elapsed'] for r in mine if r['kind'] == 'arb' and r.get('elapsed') is not None]
        chat = [r['elapsed'] for r in mine if r['kind'] == 'chat' and r.get('elapsed') is not None]
        load = [x['load_s'] for x in loads if x['candidate'] == cand['key'] and x.get('load_s')]
        failed = any(x['candidate'] == cand['key'] and x['status'] == 'echec_chargement' for x in loads)
        left_arb = len(doc['cases']) - len({r['item'] for r in mine if r['kind'] == 'arb'})
        left_chat = len(doc['chat']) - len({r['item'] for r in mine if r['kind'] == 'chat'})
        if failed or not arb:
            est = None
        else:
            est = (left_arb * statistics.mean(arb)
                   + left_chat * (statistics.mean(chat) if chat else 3 * statistics.mean(arb))
                   + n_rounds * (statistics.mean(load) if load else 30))
            total += est
        out.append({'candidate': cand['key'], 'label': cand['label'], 'failed': failed,
                    'mean_arb_s': round(statistics.mean(arb), 1) if arb else None,
                    'mean_chat_s': round(statistics.mean(chat), 1) if chat else None,
                    'left_arb': left_arb, 'left_chat': left_chat,
                    'estimate_h': round(est / 3600, 2) if est is not None else None})
    return out, round(total / 3600, 2)
