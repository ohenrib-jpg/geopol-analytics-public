"""
Banc d'essai des modèles locaux (banc_llm) : il doit juger chaque modèle
avec le prompt, le contrôle et l'évaluation de la production, survivre aux
coupures (réseau, interruption du banc) et rester comparable entre modèles.
"""

import hashlib
import http.server
import io
import json
import tarfile
import threading
import time
from datetime import datetime, timezone

import pytest

from Flask.modules.tradebot import arbiter_v2
from banc_llm import bench, cases, host, llama, report
from banc_llm.candidates import select

GOOD = ('Le regime de risque domine.\n```json\n{"action": "BUY", "confidence": 0.7, '
        '"dominant_layer": "tactical", "rationale": "La tendance l\'emporte.", '
        '"counter_argument": "Le regime reste tendu."}\n```')
TEMPLATE_ECHO = ('```json\n{"action": "BUY|SELL|HOLD|WATCH", "confidence": 0.0-1.0, '
                 '"dominant_layer": "none", "rationale": "1 a 2 phrases"}\n```')


def _row(rid=1, asset='GOLD', pct=3.1, provider='remote', ref_action='BUY', created='2026-09-20T10:00:00+00:00',
         conviction=0.33):
    return {
        'id': rid, 'asset_id': asset, 'created_at': created, 'action': 'WATCH', 'confidence': 0.5,
        'model_used': 'gemini-3.5-flash-lite', 'decision_path': 'llm', 'conviction': conviction,
        'book': 'v2', 'price_at_recommendation': 2400.0, 'outcome_pct_change': pct,
        'v2_evidence': {
            'layers': {'tactical': 0.6, 'strategic': -0.5, 'structural': 0.1}, 'intensity': 0.4,
            'contributions': [
                {'key': 'technical', 'layer': 'tactical', 'value': 0.6, 'label': 'Analyse technique'},
                {'key': 'risk_regime', 'layer': 'strategic', 'value': -0.5, 'label': 'Regime de risque',
                 'detail': 'z=-1.8'}],
            'arbitration': {'provider': provider, 'rejections': [], 'precedents': ['Crise 2019'],
                            'recommendation': {'action': ref_action, 'confidence': 0.6,
                                               'dominant_layer': 'tactical'}}},
    }


def _case(**kw):
    return cases.build_case(_row(**kw), 'Or', 'slow', 14)


# ── Cas : le prompt et le contrôle de la production ─────────────────────────

def test_case_replays_the_local_prompt_of_production():
    case = _case()
    evaluation = cases.evaluation_from_row(_row())
    assert case['user_prompt'] == arbiter_v2.build_prompt('GOLD', 'Or', evaluation, None, [], compact=True)
    assert case['system_prompt'] == arbiter_v2.SYSTEM_PROMPT
    assert 'Precedents' not in case['user_prompt']          # titres seuls archivés : personne ne les reçoit
    assert case['reference']['action'] == 'BUY' and case['outcome_source'] == 'systeme'
    # La conviction reconstruite suffit au contrôle de la production : un BUY à +0,33 est admis ; à +0,05
    # (sous le seuil d'action, correctif du 10 octobre 2026), il est rejeté
    rec, reason = arbiter_v2.validate(arbiter_v2.parse_response(GOOD), case['conv'])
    assert reason is None and rec['action'] == 'BUY'
    assert arbiter_v2.validate(arbiter_v2.parse_response(GOOD), _case(conviction=0.05)['conv']) == \
        (None, 'conviction_sous_le_seuil')
    assert _case(provider='local')['reference'] is None


def test_identical_situations_are_played_once_and_spread_over_assets():
    rows = [_case(rid=1), _case(rid=2), _case(rid=3, asset='WTI'), _case(rid=4, asset='BTC', pct=None)]
    unique = cases.dedupe(rows)
    assert [c['rec_ids'] for c in unique] == [[1, 2], [3], [4]]
    many = [dict(_case(rid=i, asset=a, provider='local', created='2026-09-%02dT10:00:00+00:00' % (i + 1)),
                 case_id='c%d' % i) for i, a in enumerate(['GOLD'] * 6 + ['WTI', 'BTC'])]
    chosen = cases.select_cases(many, 3)
    assert sorted(c['asset_id'] for c in chosen) == ['BTC', 'GOLD', 'WTI']
    # Les cas tranchés par le modèle distant (seul point de comparaison) passent d'abord
    refs = [dict(_case(rid=20 + i, created='2026-09-2%dT10:00:00+00:00' % i), case_id='r%d' % i)
            for i in range(2)]
    assert {'r0', 'r1'} <= {c['case_id'] for c in cases.select_cases(many + refs, 3)}


# ── Conflits reconstitués depuis les observations archivées ─────────────────

class _Pipe:
    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def __getattr__(self, name):
        return lambda *a, **k: self.ops.append((name, a))

    def execute(self):
        for name, args in self.ops:
            getattr(self.rc, name)(*args)


class _Redis:
    def __init__(self):
        self.kv, self.h = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def mget(self, keys):
        return [self.kv.get(k) for k in keys]

    def setex(self, k, ttl, v):
        self.kv[k] = v

    def expire(self, k, ttl):
        pass

    def hgetall(self, k):
        return dict(self.h.get(k, {}))

    def hset(self, k, f, v):
        self.h.setdefault(k, {})[f] = v

    def pipeline(self):
        return _Pipe(self)


TRACKED = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast'},
           'NASDAQ': {'label': 'Nasdaq', 'class': 'equity_index', 'layer': 'medium'},
           'WTI': {'label': 'Pétrole WTI', 'class': 'commodity_future', 'layer': 'fast'}}


def _production_scans(monkeypatch, n=40):
    """n scans périodiques du vrai moteur v2 : (observations archivées, évaluations).
    Après le choc, l'or est porté par le risk-off, l'escalade à Taïwan et des taux réels nuls, mais son graphique
    reste baissier : conviction nette au-delà du seuil d'action, contestée par la couche tactique, seul conflit que
    le moteur soumet au LLM (correctif du 10 octobre 2026)."""
    import math
    import random
    from Flask.modules.tradebot import config, v2_inputs
    from Flask.tasks.tradebot_tasks import _finite

    monkeypatch.setattr(config, 'get_ta_summary_symbols', lambda: {k: k for k in TRACKED})
    rnd, rc = random.Random(11), _Redis()
    rc.kv['flux:macro:fred:real_rates'] = json.dumps({'success': True, 'data': {'DFII10': {'latest_value': 0.0}}})
    observations, evaluations = [], []
    for i in range(n):
        shock = 3.0 if i >= 30 else 0.0          # montée du stress après l'échauffement
        rc.kv['oracle:latest'] = json.dumps({'ds_bel_tension': 0.3 + 0.02 * rnd.random() + 0.05 * shock,
                                             'ds_bel_stable': 0.4})
        rc.kv['game_theory:taiwan:latest'] = json.dumps(
            {'escalation_belief': 0.2 + 0.01 * rnd.random() + 0.05 * shock, 'escalation_plausibility': 0.4, 'ds_ignorance': 0.1})
        shared = {'regime_composite': 40 + rnd.gauss(0, 2) + 6 * shock,
                  'refuge_flow': {'rfi': {'score': 50 + rnd.gauss(0, 2) + 5 * shock}},
                  'carry': {'cpi': {'score': 45 + rnd.gauss(0, 2)}},
                  'bonds': {'stress_score': {'score': 30 + rnd.gauss(0, 2) + 4 * shock}},
                  'breadth': {'bsi': {'score': 55 + rnd.gauss(0, 2)}},
                  'real_cost': {'icr_index': 3.0}, 'logistics': {'score': 62.0}, 'flux_hhi': {'hhi': 0.4},
                  'ta_summary': {'assets': {
                      'NASDAQ': {'trend_direction': 'up', 'candlestick': {'bullish_count': 3, 'bearish_count': 0},
                                 'triangle': {'detected': True, 'breakout_bias': 'up', 'breakout_probability': 70}},
                      'GOLD': {'trend_direction': 'down', 'candlestick': {'bullish_count': 0, 'bearish_count': 3}}}}}
        raw = {'_rss_sentiment': {'NASDAQ': {'total': 5, 'avg_sentiment': 0.3}}}
        results = {a: {'components': {'geopolitical': 20 + rnd.gauss(0, 3) + 4 * shock}, 'tension': 30.0,
                       'coverage': 0.8} for a in TRACKED}
        quotes = {a: {'current_price': 100 * math.exp(0.01 * i), 'change_percent': 1.5} for a in TRACKED}
        at = datetime(2026, 9, 1 + i // 24, i % 24, tzinfo=timezone.utc)      # un scan par heure
        _, _, obs = v2_inputs.evaluate_all(rc, TRACKED, raw, shared, results, quotes.get, persist=True, now=at)
        observations.append({'observed_at': at.isoformat(),
                             'readings': json.loads(json.dumps(_finite(obs['readings']))),
                             'assets': json.loads(json.dumps(_finite(obs['assets'])))})
        evaluations.append({a: json.loads(rc.kv[v2_inputs.V2_EVAL_KEY.format(a)]) for a in TRACKED})
    return observations, evaluations


def test_replaying_the_archive_gives_the_production_evaluations(monkeypatch):
    observations, evaluations = _production_scans(monkeypatch)
    replay = list(cases.replay_observations(observations, TRACKED))
    assert len(replay) == len(observations) * len(TRACKED)
    for k, (_, asset, _, evaluation, decision) in enumerate(replay):
        prod = evaluations[k // len(TRACKED)][asset]
        assert evaluation['contributions'] == prod['contributions']
        assert evaluation['conviction'] == prod['conviction']
        assert decision['path'] == prod['decision']['path']
    assert any(d['path'] == 'needs_llm' for *_, d in replay)        # des conflits à arbitrer


def test_reconstructed_conflicts_join_the_recorded_decisions(monkeypatch):
    observations, _ = _production_scans(monkeypatch)
    recorded = dict(_row(rid=7, asset='GOLD', pct=None), created_at='2026-09-01T02:00:00+00:00')
    chosen, stats = cases.assemble([recorded], observations, TRACKED, {'fast': 0.1, 'medium': 0.1}, 50,
                                   now=cases._parse_dt('2026-10-01T00:00:00+00:00'))
    origins = {c['source'] for c in chosen}
    assert origins == {'decision', 'observation'} and stats['decisions'] == 1
    assert stats['conflits_reconstitues'] >= stats['situations_reconstituees'] > 0
    observed = [c for c in chosen if c['source'] == 'observation']
    assert all(c['recorded'] is None and c['reference'] is None for c in observed)
    assert len({(c['asset_id'], c['created_at'][:10]) for c in observed}) == len(observed)   # un par actif-jour
    # Horizon de 0,1 jour : le prix observé ensuite donne le résultat (+1 % par scan horaire)
    assert any(c['outcome_source'] == 'observations' and c['outcome_pct'] > 0 for c in observed)
    assert user_prompt_is_production(observed[0])


def user_prompt_is_production(case):
    return case['system_prompt'] == arbiter_v2.SYSTEM_PROMPT and '### Contributions signees du moteur' in case['user_prompt']


def test_the_newest_build_with_the_binary_is_chosen():
    releases = [{'tag_name': 'v0.5.0', 'assets': [{'name': 'nightly-tag.txt'}]},
                {'tag_name': 'b11371', 'assets': [{'name': 'llama-b11371-bin-ubuntu-vulkan-x64.tar.gz'},
                                                  {'name': 'llama-b11371-bin-ubuntu-x64.tar.gz'}]},
                {'tag_name': 'b11370', 'assets': [{'name': 'llama-b11370-bin-ubuntu-x64.tar.gz'}]}]
    release, asset = llama.pick_release(releases)
    assert (release['tag_name'], asset['name']) == ('b11371', 'llama-b11371-bin-ubuntu-x64.tar.gz')
    with pytest.raises(llama.BenchError):
        llama.pick_release(releases[:1])


# ── Jugement : fonctions de la production ───────────────────────────────────

def _call(content, status='ok'):
    return {'status': status, 'content': content, 'elapsed': 1.0}


def test_answers_are_judged_like_production():
    case = _case(pct=3.1)
    good = bench.score_arbitration(case, _call(GOOD))
    assert good['accepted'] and good['action'] == 'BUY' and good['outcome'] == 'WIN'
    assert good['agrees_reference'] is True
    echo = bench.score_arbitration(case, _call(TEMPLATE_ECHO))
    # Sans réponse valide, la production retient WATCH : observation, jamais un gain
    assert (echo['accepted'], echo['reason'], echo['action'], echo['outcome']) == (
        False, 'json_absent', 'WATCH', 'NEUTRAL')
    late = bench.score_arbitration(case, _call(GOOD[:40], status='timeout'))
    assert late['reason'] == 'echec' and late['action'] == 'WATCH'
    # Un SELL soutenu par la couche stratégique, mais contraire à la conviction nette (+0,33) : rejeté
    against = bench.score_arbitration(case, _call(GOOD.replace('"BUY"', '"SELL"')
                                                  .replace('"tactical"', '"strategic"')))
    assert (against['accepted'], against['reason'], against['action']) == (
        False, 'pari_contraire_a_la_conviction', 'WATCH')
    assert bench.score_arbitration(_case(pct=None), _call(GOOD))['outcome'] is None


def test_sampling_is_the_production_sampling():
    from Flask.llama_client import LlamaClient
    configs = LlamaClient(endpoint='http://127.0.0.1:9').model_configs
    for name, ours in (('default', bench.ARBITRATION_SAMPLING), ('chat', bench.CHAT_SAMPLING)):
        assert {k: configs[name][k] for k in ours} == ours


# ── Appel du modèle : flux, délai, coupures ─────────────────────────────────

class _Handler(http.server.BaseHTTPRequestHandler):
    script = []          # (délai, texte) envoyés en flux
    blob = b''
    truncate_at = None   # premier téléchargement coupé à cet octet

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == '/health':
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        data = type(self).blob
        start = 0
        rng = self.headers.get('Range')
        if rng:
            start = int(rng.split('=')[1].rstrip('-'))
            self.send_response(206)
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        cut = type(self).truncate_at
        if cut is not None and not rng:
            type(self).truncate_at = None
            self.wfile.write(body[:cut])          # fin de flux prématurée, sans erreur
            return
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        try:
            for delay, text in type(self).script:
                time.sleep(delay)
                chunk = {'choices': [{'delta': {'content': text}}]}
                self.wfile.write(('data: %s\n\n' % json.dumps(chunk)).encode())
                self.wfile.flush()
            final = {'choices': [], 'usage': {'prompt_tokens': 500, 'completion_tokens': 42},
                     'timings': {'prompt_per_second': 80.5, 'predicted_per_second': 11.2}}
            self.wfile.write(('data: %s\n\ndata: [DONE]\n\n' % json.dumps(final)).encode())
        except (BrokenPipeError, ConnectionResetError):
            pass


@pytest.fixture
def fake_server():
    class H(_Handler):
        script = [(0, 'Bon'), (0, 'jour')]
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield 'http://127.0.0.1:%d' % srv.server_address[1], H
    srv.shutdown()


def test_streamed_answer_and_measures(fake_server):
    url, _ = fake_server
    out = llama.chat(url, 's', 'u', bench.CHAT_SAMPLING, 10)
    assert out['status'] == 'ok' and out['content'] == 'Bonjour'
    assert (out['prompt_tokens'], out['completion_tokens'], out['prompt_per_s'], out['gen_per_s']) == (
        500, 42, 80.5, 11.2)


def test_a_late_answer_counts_as_a_failure(fake_server):
    url, handler = fake_server
    handler.script = [(0, 'a'), (1.5, 'b'), (1.5, 'c')]
    out = llama.chat(url, 's', 'u', bench.CHAT_SAMPLING, 1)
    assert out['status'] == 'timeout' and out['elapsed'] < 4


def test_download_resumes_a_cut_transfer_and_checks_the_file(fake_server, tmp_path):
    url, handler = fake_server
    handler.blob = bytes(range(256)) * 4000
    handler.truncate_at = 300000
    digest = hashlib.sha256(handler.blob).hexdigest()
    dest = llama.download(url + '/m.gguf', tmp_path / 'm.gguf', size=len(handler.blob), sha256=digest,
                          log=lambda m: None)
    assert dest.read_bytes() == handler.blob and not (tmp_path / 'm.gguf.part').exists()
    with pytest.raises(llama.BenchError):
        llama.download(url + '/x.gguf', tmp_path / 'x.gguf', size=len(handler.blob), sha256='0' * 64,
                       log=lambda m: None)
    assert not (tmp_path / 'x.gguf.part').exists()


# ── Installation de llama.cpp ───────────────────────────────────────────────

def _tar(path, entries):
    with tarfile.open(str(path), 'w:gz') as tar:
        for name, kind, payload in entries:
            info = tarfile.TarInfo(name)
            if kind == 'sym':
                info.type, info.linkname = tarfile.SYMTYPE, payload
                tar.addfile(info)
            else:
                data = payload.encode()
                info.size, info.mode = len(data), 0o755
                tar.addfile(info, io.BytesIO(data))


def test_release_archive_is_extracted_inside_its_folder(tmp_path):
    good = tmp_path / 'llama-b1-bin-ubuntu-x64.tar.gz'
    _tar(good, [('llama-b1/llama-server', 'file', '#!/bin/sh\n'),
                ('llama-b1/libllama.so.0', 'file', 'x'),
                ('llama-b1/libllama.so', 'sym', 'libllama.so.0')])
    llama.safe_extract(good, tmp_path / 'out')
    assert llama.find_server(tmp_path / 'out').name == 'llama-server'
    for bad in ([('../evil', 'file', 'x')], [('llama-b1/lib.so', 'sym', '/etc/passwd')]):
        path = tmp_path / 'bad.tar.gz'
        _tar(path, bad)
        with pytest.raises(llama.BenchError):
            llama.safe_extract(path, tmp_path / 'bad')
    release = {'tag_name': 'b9', 'assets': [{'name': 'llama-b9-bin-ubuntu-vulkan-x64.tar.gz'},
                                            {'name': 'llama-b9-bin-ubuntu-x64.tar.gz'}]}
    assert llama.pick_asset(release)['name'] == 'llama-b9-bin-ubuntu-x64.tar.gz'


def test_a_crashing_server_says_why_with_its_own_log_only(tmp_path):
    binary = tmp_path / 'llama-server'
    binary.write_text('#!/bin/sh\necho "chargement du modele"\nkill -ILL $$\n')
    binary.chmod(0o755)
    log = tmp_path / 'llama.log'
    log.write_text('ancien lancement réussi\n')
    server = llama.LlamaServer(binary, tmp_path / 'm.gguf', llama.free_port(8095), 1, 512, log)
    with pytest.raises(llama.LoadError) as err:
        server.start(timeout=20)
    message = str(err.value)
    assert 'instruction processeur non prise en charge' in message
    assert 'chargement du modele' in message and 'ancien lancement' not in message
    assert llama.exit_reason(-9).startswith('processus tué') and llama.exit_reason(1) == 'code de sortie 1'


# ── Services du serveur ─────────────────────────────────────────────────────

SHOW = """Id=geopol-web.service
ExecStart={ path=/var/www/geopol/venv/bin/gunicorn ; argv[]=/var/www/geopol/venv/bin/gunicorn -c gunicorn.conf.py }
WorkingDirectory=/var/www/geopol
ActiveState=active

Id=geopol-beat.service
ExecStart={ path=/var/www/geopol/venv/bin/celery ; argv[]=celery -A Flask.celery_app beat }
WorkingDirectory=/var/www/geopol
ActiveState=active

Id=geopol-worker.service
ExecStart={ path=/var/www/geopol/venv/bin/celery ; argv[]=celery -A Flask.celery_app worker -Q llm }
WorkingDirectory=/var/www/geopol
ActiveState=active

Id=llama.service
ExecStart={ path=/opt/llama/llama-server ; argv[]=/opt/llama/llama-server -m /opt/models/q.gguf --port 8081 }
WorkingDirectory=/opt/llama
ActiveState=active

Id=postgresql.service
ExecStart={ path=/usr/lib/postgresql/16/bin/postgres }
ActiveState=active
"""


def test_services_of_the_application_and_its_model_are_found():
    units = host.classify_units(host.parse_systemctl_show(SHOW), '/var/www/geopol')
    assert {u['Id']: u['kind'] for u in units} == {
        'geopol-web.service': 'web', 'geopol-beat.service': 'beat',
        'geopol-worker.service': 'worker', 'llama.service': 'llm'}
    assert host._arg(['llama-server', '-m', 'a.gguf', '--port=8081'], '--port') == '8081'
    assert host.STOP_ORDER.index('web') < host.STOP_ORDER.index('worker') < host.STOP_ORDER.index('llm')


def test_the_production_model_is_found_even_when_its_service_is_stopped(monkeypatch):
    monkeypatch.setattr(host, 'llama_processes', lambda exclude_under=None: [])
    units = host.classify_units(host.parse_systemctl_show(SHOW.replace(
        'Id=llama.service\n', 'Id=llama.service\n').replace('ActiveState=active\n\nId=postgresql',
                                                          'ActiveState=inactive\n\nId=postgresql')),
        '/var/www/geopol')
    assert host.production_model(units=units) == '/opt/models/q.gguf'
    assert host.production_model(units=[]) is None


def test_nohup_keeps_the_bench_alive_after_logout():
    import signal as sig
    from banc_llm import cli
    previous = (sig.getsignal(sig.SIGHUP), sig.getsignal(sig.SIGTERM))
    try:
        sig.signal(sig.SIGHUP, sig.SIG_IGN)          # ce que fait nohup
        cli.install_signal_handlers()
        assert sig.getsignal(sig.SIGHUP) == sig.SIG_IGN
        assert sig.getsignal(sig.SIGTERM) == cli._interrupt
        sig.signal(sig.SIGHUP, sig.SIG_DFL)          # lancé sans nohup
        cli.install_signal_handlers()
        assert sig.getsignal(sig.SIGHUP) == cli._interrupt
    finally:
        sig.signal(sig.SIGHUP, previous[0])
        sig.signal(sig.SIGTERM, previous[1])


def test_dotenv_never_overrides_the_environment(tmp_path, monkeypatch):
    (tmp_path / '.env').write_text('# commentaire\nexport DATABASE_URL="postgresql://u@h/db"\n'
                                   'GEOPOL_X=1\n', encoding='utf-8')
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('GEOPOL_X', 'garde')
    assert host.load_dotenv(tmp_path) == ['DATABASE_URL']
    import os
    assert os.environ['DATABASE_URL'] == 'postgresql://u@h/db' and os.environ['GEOPOL_X'] == 'garde'


# ── Déroulé : tranches, reprise, rapport ────────────────────────────────────

class _FakeServer:
    def __init__(self, url, fail=False):
        self.base_url, self.fail, self.load_s = url, fail, 0.1

    def start(self):
        if self.fail:
            raise llama.LoadError('architecture inconnue')

    def peak_rss(self):
        return 2 * 10 ** 9

    def stop(self):
        pass


def _doc(n=5):
    arb = [dict(_case(rid=i, pct=[3.1, -4.0, None, 0.5, 6.0][i % 5]), case_id='c%d' % i) for i in range(n)]
    chat = [{'id': 'q01', 'question': 'Pourquoi ?', 'context_docs': 0, 'system_prompt': 's',
             'user_prompt': 'Pourquoi ?'}]
    return {'meta': {'prepared_at': '2026-10-02T20:00:00', 'cas': {'decisions': 9}}, 'cases': arb, 'chat': chat}


def test_rounds_keep_models_comparable_and_resume_after_an_interruption(fake_server, tmp_path):
    url, handler = fake_server
    handler.script = [(0, GOOD)]
    doc = _doc()
    cands = select(only=['actuel', 'phinance', 'qwen35_4b'])
    paths = {c['key']: '/m/%s.gguf' % c['key'] for c in cands}
    factory = lambda cand, path: _FakeServer(url, fail=cand['key'] == 'qwen35_4b')
    first = bench.run(tmp_path, cands, paths, doc, 'llama-server', 4, 8192, 8095, chunk=2,
                      limit_cases=None, max_hours=None, log=lambda m: None, server_factory=factory)
    rows = bench.read_jsonl(bench.results_file(tmp_path))
    assert first['complete']
    assert sorted((r['candidate'], r['kind']) for r in rows).count(('actuel', 'arb')) == 5
    assert not [r for r in rows if r['candidate'] == 'qwen35_4b']
    # Reprise : rien n'est rejoué
    bench.run(tmp_path, cands, paths, doc, 'llama-server', 4, 8192, 8095, chunk=2,
              log=lambda m: None, server_factory=factory)
    assert len(bench.read_jsonl(bench.results_file(tmp_path))) == len(rows)
    proj, total = bench.projection(tmp_path, cands, doc)
    assert {p['candidate']: p['failed'] for p in proj}['qwen35_4b'] is True
    assert {p['candidate']: p['left_arb'] for p in proj}['actuel'] == 0


def test_pilot_plays_the_first_cases_of_every_model(fake_server, tmp_path):
    url, handler = fake_server
    handler.script = [(0, GOOD)]
    doc = _doc()
    cands = select(only=['actuel', 'phinance'])
    bench.run(tmp_path, cands, {c['key']: 'x' for c in cands}, doc, 'llama-server', 4, 8192, 8095,
              limit_cases=2, limit_chat=1, log=lambda m: None,
              server_factory=lambda cand, path: _FakeServer(url))
    rows = bench.read_jsonl(bench.results_file(tmp_path))
    assert sorted((r['candidate'], r['item']) for r in rows) == [
        ('actuel', 'c0'), ('actuel', 'c1'), ('actuel', 'q01'),
        ('phinance', 'c0'), ('phinance', 'c1'), ('phinance', 'q01')]


def test_report_scores_with_classify_outcome_and_hides_the_models(fake_server, tmp_path):
    url, handler = fake_server
    handler.script = [(0, GOOD)]
    doc = _doc()
    cands = select(only=['actuel', 'phinance'])
    bench.run(tmp_path, cands, {c['key']: 'x' for c in cands}, doc, 'llama-server', 4, 8192, 8095,
              log=lambda m: None, server_factory=lambda cand, path: _FakeServer(url))
    summary = report.write_report(tmp_path, doc, cands, extra={'llama_version': 'b1', 'machine': '8 vCPU'})
    m = summary['modeles'][0]
    # BUY partout ; mouvements +3,1 / -4,0 / inconnu / +0,5 / +6,0 -> 2 WIN, 1 LOSS, 1 NEUTRAL
    assert m['taux_acceptation'] == 100.0 and m['decisions']['paris'] == {'WIN': 2, 'LOSS': 1, 'NEUTRAL': 1}
    assert m['decisions']['taux_reussite_paris'] == 66.7
    assert m['accord_distant'] == 100.0 and m['memoire_pic_go'] == 2.0
    assert summary['references']['enregistre']['actions']['WATCH'] == 5
    page = (tmp_path / 'rapport.html').read_text(encoding='utf-8')
    blind = page.split('Révéler les modèles')[0].split("à juger à l'aveugle")[1]
    assert 'Phinance' not in blind and 'data-a="A"' in blind and 'data-a="B"' in blind
    assert json.loads((tmp_path / 'rapport.json').read_text(encoding='utf-8'))['modeles'][1]['key'] == 'phinance'


def test_market_results_arrive_later_without_replaying_the_models(fake_server, tmp_path):
    """Banc joué avant l'horizon : « actualiser » ajoute les mouvements ensuite."""
    url, handler = fake_server
    handler.script = [(0, GOOD)]
    doc = _doc()
    for c in doc['cases']:
        c['outcome_pct'], c['outcome_source'] = None, None
    doc['cases'][0]['rec_ids'] = [41]
    cands = select(only=['actuel'])
    bench.run(tmp_path, cands, {'actuel': 'x'}, doc, 'llama-server', 4, 8192, 8095,
              log=lambda m: None, server_factory=lambda cand, path: _FakeServer(url))
    before = report.write_report(tmp_path, doc, cands)
    assert before['modeles'][0]['decisions']['paris_evalues'] == 0
    played = len(bench.read_jsonl(bench.results_file(tmp_path)))
    # Plus tard : le système a mesuré la décision 41 ; les prix observés font le reste
    created = cases._parse_dt(doc['cases'][1]['created_at'])
    obs = [{'observed_at': created + cases.timedelta(days=14, hours=1),
            'readings': {}, 'assets': {'GOLD': {'price': 2400.0 * 1.05}}}]
    added = cases.refresh_outcomes(doc, [{'id': 41, 'outcome_pct_change': -3.0}], obs,
                                   now=created + cases.timedelta(days=30))
    assert added == len(doc['cases'])
    assert doc['cases'][0]['outcome_source'] == 'systeme'
    assert {c['outcome_source'] for c in doc['cases'][1:]} == {'observations'}
    after = report.write_report(tmp_path, doc, cands)
    assert after['modeles'][0]['decisions']['paris'] == {'WIN': 4, 'LOSS': 1, 'NEUTRAL': 0}
    assert len(bench.read_jsonl(bench.results_file(tmp_path))) == played        # rien de rejoué

