"""
Rapport du banc : synthèse chiffrée (rapport.json) et page autonome (rapport.html)
avec le détail par cas et les réponses du chat à juger à l'aveugle.
"""

import html
import json
import random
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

from .bench import read_jsonl, results_file, servers_file

DIRECTIONAL = ('BUY', 'SELL')


def _median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 1) if values else None


def _p90(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return round(values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))], 1)


def _rate(num, den):
    return round(100.0 * num / den, 1) if den else None


def decision_stats(actions_outcomes):
    """Répartition des actions et résultats à l'horizon (classify_outcome)."""
    actions = Counter(a for a, _ in actions_outcomes)
    bets = Counter(o for a, o in actions_outcomes if a in DIRECTIONAL and o)
    holds = Counter(o for a, o in actions_outcomes if a == 'HOLD' and o)
    n = len(actions_outcomes)
    return {
        'actions': {k: actions.get(k, 0) for k in ('BUY', 'SELL', 'HOLD', 'WATCH')},
        'actions_pct': {k: _rate(actions.get(k, 0), n) for k in ('BUY', 'SELL', 'HOLD', 'WATCH')},
        'paris_evalues': sum(bets.values()),
        'paris': {k: bets.get(k, 0) for k in ('WIN', 'LOSS', 'NEUTRAL')},
        'taux_reussite_paris': _rate(bets.get('WIN', 0), bets.get('WIN', 0) + bets.get('LOSS', 0)),
        'hold': {k: holds.get(k, 0) for k in ('STABLE', 'MISSED', 'NEUTRAL')},
    }


def judged(action, case):
    """(action, résultat à l'horizon) : classify_outcome sur le mouvement connu du cas.
    Recalculé à chaque rapport : « actualiser » peut ajouter des mouvements arrivés à
    l'horizon après le banc, sans rejouer les modèles."""
    from Flask.modules.tradebot.measurement import classify_outcome
    o = case.get('outcome_pct')
    return action, (classify_outcome(action, o) if o is not None else None)


def summarize(doc, rows, loads, candidates, model_paths=None):
    cases = {c['case_id']: c for c in doc['cases']}

    baselines = {
        'enregistre': decision_stats([judged(c['recorded']['action'], c) for c in cases.values()
                                      if c.get('recorded')]),
        'distant': decision_stats([judged(c['reference']['action'], c)
                                   for c in cases.values() if c.get('reference')]),
    }
    models = []
    for cand in candidates:
        key = cand['key']
        arb = [r for r in rows if r['candidate'] == key and r['kind'] == 'arb' and r['item'] in cases]
        chat = [r for r in rows if r['candidate'] == key and r['kind'] == 'chat']
        mine = [x for x in loads if x['candidate'] == key]
        ref = [r for r in arb if r.get('agrees_reference') is not None]
        ok_calls = [r for r in arb if r.get('status') == 'ok']
        peaks = [x['peak_rss'] for x in mine if x.get('peak_rss')]
        models.append({
            'key': key, 'label': cand['label'],
            'file': Path((model_paths or {}).get(key) or cand.get('file') or '').name,
            'echec_chargement': next((x['error'] for x in mine if x['status'] == 'echec_chargement'), None),
            'cas': len(arb),
            'acceptes': sum(1 for r in arb if r['accepted']),
            'taux_acceptation': _rate(sum(1 for r in arb if r['accepted']), len(arb)),
            'rejets': dict(Counter(r['reason'] for r in arb if not r['accepted']).most_common(6)),
            'delais_depasses': sum(1 for r in arb if r.get('status') == 'timeout'),
            'accord_distant': _rate(sum(1 for r in ref if r['agrees_reference']), len(ref)),
            'cas_avec_reference': len(ref),
            'decisions': decision_stats([judged(r['action'], cases[r['item']]) for r in arb]),
            'duree_mediane_s': _median([r['elapsed'] for r in arb]),
            'duree_p90_s': _p90([r['elapsed'] for r in arb]),
            'lecture_tok_s': _median([r.get('prompt_per_s') for r in ok_calls]),
            'ecriture_tok_s': _median([r.get('gen_per_s') for r in ok_calls]),
            'jetons_reponse_median': _median([r.get('completion_tokens') for r in ok_calls]),
            'chargement_s': _median([x.get('load_s') for x in mine]),
            'memoire_pic_go': round(max(peaks) / 1e9, 2) if peaks else None,
            'chat_reponses': len(chat),
            'chat_duree_mediane_s': _median([r['elapsed'] for r in chat]),
            'chat_longueur_mediane': _median([len(r.get('answer') or '') for r in chat]),
        })
    return {'genere_le': datetime.now().isoformat(timespec='seconds'),
            'preparation': doc.get('meta', {}), 'references': baselines, 'modeles': models}


# ── Page HTML ───────────────────────────────────────────────────────────────

_CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--dim:#6b6a65;--line:#e3e0d8;--card:#fff;--accent:#2f6f5e;
--ok:#2f6f5e;--bad:#a8432f;--warn:#9a6b12;--chip:#f1eee6}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--fg:#ecebe6;--dim:#a19f97;--line:#34332f;
--card:#1e1e1b;--accent:#7cc3ad;--ok:#7cc3ad;--bad:#e08a75;--warn:#d8b25c;--chip:#2a2926}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 10px}
p.dim,.dim{color:var(--dim)}.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{font-weight:600;background:var(--chip)}
td.l{text-align:left;white-space:normal}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.note{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}
.q{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;margin:14px 0}
.ans{border-top:1px solid var(--line);padding:10px 0}.ans pre{white-space:pre-wrap;font:inherit;margin:6px 0}
.tag{display:inline-block;background:var(--chip);border-radius:4px;padding:0 6px;font-weight:600}
select,button{font:inherit}button{padding:6px 12px;border:1px solid var(--line);border-radius:6px;
background:var(--card);color:var(--fg);cursor:pointer}details{margin:10px 0}summary{cursor:pointer}
"""

_JS = """
(function(){
  var KEY='llm-bench-notes';
  function load(){try{return JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){return {}}}
  function save(v){try{localStorage.setItem(KEY,JSON.stringify(v))}catch(e){}}
  var notes=load();
  document.querySelectorAll('select[data-q]').forEach(function(s){
    var k=s.dataset.q+':'+s.dataset.a; if(notes[k]!==undefined) s.value=notes[k];
    s.addEventListener('change',function(){notes[k]=s.value;save(notes)});
  });
  var b=document.getElementById('copy');
  if(b) b.addEventListener('click',function(){
    var lines=[];document.querySelectorAll('.q').forEach(function(q){
      var parts=[];q.querySelectorAll('select[data-q]').forEach(function(s){
        parts.push(s.dataset.a+'='+(s.value||'-'))});
      lines.push(q.dataset.q+' '+parts.join(' '))});
    var text='Notes chat OMEGA (0-5)\\n'+lines.join('\\n');
    if(navigator.clipboard){navigator.clipboard.writeText(text).then(function(){b.textContent='Notes copiées'},
      function(){prompt('Copiez :',text)})}else{prompt('Copiez :',text)}
  });
})();
"""


def _e(v):
    return html.escape('' if v is None else str(v))


def _fmt(v, suffix=''):
    return '—' if v is None else '%s%s' % (v, suffix)


def _models_table(summary):
    head = ('<tr><th>Modèle</th><th>Cas</th><th>Réponses valides</th><th>Accord avec le distant</th>'
            '<th>BUY / SELL / HOLD / WATCH</th><th>Paris jugés</th><th>Réussite des paris</th>'
            '<th>HOLD stable / manqué</th><th>Durée médiane</th><th>p90</th><th>Écriture</th>'
            '<th>Mémoire</th></tr>')
    body = []
    for m in summary['modeles']:
        d = m['decisions']
        if m['echec_chargement'] and not m['cas']:
            body.append('<tr><td>%s</td><td class="l bad" colspan="11">Non chargé : %s</td></tr>'
                        % (_e(m['label']), _e(m['echec_chargement'][-300:])))
            continue
        acc = m['taux_acceptation']
        cls = 'ok' if acc is not None and acc >= 80 else 'bad' if acc is not None and acc < 50 else 'warn'
        body.append(
            '<tr><td>%s<br><span class="dim">%s</span></td><td>%d</td><td class="%s">%s</td><td>%s</td>'
            '<td>%s</td><td>%d</td><td>%s</td><td>%d / %d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (_e(m['label']), _e(m['file']), m['cas'], cls, _fmt(acc, ' %'),
               _fmt(m['accord_distant'], ' %') + ' <span class="dim">(%d)</span>' % m['cas_avec_reference'],
               ' / '.join(str(d['actions'][k]) for k in ('BUY', 'SELL', 'HOLD', 'WATCH')),
               d['paris_evalues'], _fmt(d['taux_reussite_paris'], ' %'),
               d['hold']['STABLE'], d['hold']['MISSED'], _fmt(m['duree_mediane_s'], ' s'),
               _fmt(m['duree_p90_s'], ' s'), _fmt(m['ecriture_tok_s'], ' j/s'),
               _fmt(m['memoire_pic_go'], ' Go')))
    for name, key in (('Décisions enregistrées (production)', 'enregistre'),
                      ('Modèle distant, quand il a tranché', 'distant')):
        d = summary['references'][key]
        body.append('<tr class="dim"><td>%s</td><td>%d</td><td>—</td><td>—</td><td>%s</td><td>%d</td>'
                    '<td>%s</td><td>%d / %d</td><td colspan="4">—</td></tr>'
                    % (_e(name), sum(d['actions'].values()),
                       ' / '.join(str(d['actions'][k]) for k in ('BUY', 'SELL', 'HOLD', 'WATCH')),
                       d['paris_evalues'], _fmt(d['taux_reussite_paris'], ' %'),
                       d['hold']['STABLE'], d['hold']['MISSED']))
    return '<div class="wrap"><table>%s%s</table></div>' % (head, ''.join(body))


def _rejections(summary):
    items = []
    for m in summary['modeles']:
        if m['rejets']:
            items.append('<li><b>%s</b> : %s</li>' % (_e(m['label']), ', '.join(
                '%s × %d' % (_e(k), v) for k, v in m['rejets'].items())))
    return '<ul>%s</ul>' % ''.join(items) if items else '<p class="dim">Aucun rejet.</p>'


def _cases_table(doc, rows, candidates):
    by = {(r['candidate'], r['item']): r for r in rows if r['kind'] == 'arb'}
    head = ('<tr><th>Actif</th><th>Date</th><th>Origine</th><th>Enregistré</th><th>Distant</th>'
            '<th>Mouvement</th>%s</tr>') % ''.join(
        '<th>%s</th>' % _e(c['label']) for c in candidates)
    body = []
    for c in doc['cases']:
        cells = []
        for cand in candidates:
            r = by.get((cand['key'], c['case_id']))
            if not r:
                cells.append('<td class="dim">—</td>')
            else:
                cls = {'WIN': 'ok', 'LOSS': 'bad'}.get(judged(r['action'], c)[1], '')
                txt = r['action'] if r['accepted'] else '%s <span class="dim">(%s)</span>' % (r['action'], _e(r['reason']))
                cells.append('<td class="%s">%s</td>' % (cls, txt))
        ref = (c.get('reference') or {}).get('action')
        move = c.get('outcome_pct')
        body.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>%s</tr>' % (
            _e(c['asset_id']), _e((c.get('created_at') or '')[:16].replace('T', ' ')),
            'décision' if c.get('source', 'decision') == 'decision' else 'observation',
            _e((c.get('recorded') or {}).get('action') or '—'), _e(ref or '—'),
            '—' if move is None else '%+.2f %%' % move, ''.join(cells)))
    return '<div class="wrap"><table>%s%s</table></div>' % (head, ''.join(body))


def _blind_chat(doc, rows, candidates):
    answers = {(r['candidate'], r['item']): r for r in rows if r['kind'] == 'chat'}
    blocks, keys = [], []
    for q in doc['chat']:
        present = [c for c in candidates if (c['key'], q['id']) in answers]
        if not present:
            continue
        order = list(present)
        random.Random('geopol-' + q['id']).shuffle(order)
        parts = []
        for i, cand in enumerate(order):
            letter = chr(65 + i)
            r = answers[(cand['key'], q['id'])]
            keys.append((q['id'], letter, cand['label']))
            opts = ''.join('<option value="%s">%s</option>' % (v, v) for v in ('', '0', '1', '2', '3', '4', '5'))
            status = '' if r.get('status') == 'ok' else ' <span class="bad">(%s)</span>' % _e(r.get('status'))
            parts.append('<div class="ans"><span class="tag">%s</span> <span class="dim">%s s</span>%s '
                         '<label>Note <select data-q="%s" data-a="%s">%s</select></label><pre>%s</pre></div>'
                         % (letter, _e(r.get('elapsed')), status, _e(q['id']), letter, opts,
                            _e(r.get('answer') or '(réponse vide)')))
        blocks.append('<div class="q" data-q="%s"><b>%s</b> — %s <span class="dim">(%d documents de contexte)</span>%s</div>'
                      % (_e(q['id']), _e(q['id']), _e(q['question']), q['context_docs'], ''.join(parts)))
    reveal = ''.join('<tr><td>%s</td><td>%s</td><td class="l">%s</td></tr>' % (_e(a), _e(b), _e(c))
                     for a, b, c in keys)
    return ''.join(blocks), reveal


def write_report(workdir, doc, candidates, extra=None):
    workdir = Path(workdir)
    rows = read_jsonl(results_file(workdir))
    loads = read_jsonl(servers_file(workdir))
    summary = summarize(doc, rows, loads, candidates, (extra or {}).get('models'))
    summary.update(extra or {})
    (workdir / 'rapport.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                          encoding='utf-8')
    chat_html, reveal = _blind_chat(doc, rows, candidates)
    meta = doc.get('meta', {})
    stats = meta.get('cas', {})
    page = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Banc des modèles locaux</title>
<style>%(css)s</style></head><body><main>
<h1>Banc des modèles locaux</h1>
<p class="dim">Rapport du %(date)s · cas préparés le %(prepared)s · llama.cpp %(llama)s · %(machine)s</p>
<div class="note">Chaque modèle a reçu le prompt d'arbitrage que la production envoie au modèle local
(version compacte, sans dossier ni précédents), avec les mêmes réglages (température 0,2, délai 180 s).
Ses réponses ont été jugées par <code>validate()</code> ; sans réponse valide, la production retient WATCH.
Le résultat à l'horizon est <code>classify_outcome()</code> appliqué au mouvement mesuré par le système.
Le modèle distant, lui, avait aussi le dossier complet : l'accord avec lui est un repère, pas une vérité.
Les situations « observation » sont reconstituées en rejouant le moteur v2 sur ses scans archivés, avec
ses propres fonctions : ce sont les conflits qu'il aurait soumis à l'arbitrage.</div>
<p>Sources : %(decisions)s décisions arbitrées enregistrées, et le moteur v2 rejoué sur %(observations)s scans
archivés (%(obs_from)s → %(obs_to)s), où les couches se contredisaient %(conflicts)s fois
(%(situations)s situations actif-jour). %(retenus)s cas rejoués, dont %(avec_reference)s tranchés par le
modèle distant et %(avec_resultat)s avec un résultat de marché.</p>
<h2>Synthèse</h2>%(table)s
<p class="dim">« Réussite des paris » : WIN / (WIN + LOSS) sur les BUY et SELL arrivés à l'horizon (bande neutre ±2 %%).
« Écriture » : jetons générés par seconde. Mémoire : pic du processus llama-server.</p>
<h2>Motifs de rejet</h2>%(rejections)s
<h2>Détail par cas</h2><details><summary>Afficher les %(n)d cas</summary>%(cases)s</details>
<h2>Chat OMEGA — à juger à l'aveugle</h2>
<p class="dim">Les réponses sont présentées dans un ordre tiré au hasard pour chaque question. Notez de 0 à 5
(exactitude, appui sur le contexte, français, concision), puis copiez vos notes.</p>
<button id="copy" type="button">Copier mes notes</button>%(chat)s
<details><summary>Révéler les modèles</summary><div class="wrap"><table>
<tr><th>Question</th><th>Lettre</th><th>Modèle</th></tr>%(reveal)s</table></div></details>
</main><script>%(js)s</script></body></html>""" % {
        'css': _CSS, 'js': _JS, 'date': _e(summary['genere_le'].replace('T', ' ')),
        'prepared': _e((meta.get('prepared_at') or '?').replace('T', ' ')),
        'llama': _e((extra or {}).get('llama_version', '?')), 'machine': _e((extra or {}).get('machine', '')),
        'decisions': stats.get('decisions', '?'), 'observations': stats.get('observations', 0),
        'obs_from': _e(stats.get('observations_du') or '—'), 'obs_to': _e(stats.get('observations_au') or '—'),
        'conflicts': stats.get('conflits_reconstitues', 0),
        'situations': stats.get('situations_reconstituees', 0),
        'retenus': stats.get('retenus', len(doc['cases'])), 'avec_reference': stats.get('avec_reference', '?'),
        'avec_resultat': stats.get('avec_resultat', '?'), 'table': _models_table(summary),
        'rejections': _rejections(summary), 'n': len(doc['cases']),
        'cases': _cases_table(doc, rows, candidates), 'chat': chat_html, 'reveal': reveal,
    }
    (workdir / 'rapport.html').write_text(page, encoding='utf-8')
    return summary
