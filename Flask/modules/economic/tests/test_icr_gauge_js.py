"""
Jauge ICR du Quant-Lab : un indice absent (aucune composante mesurée) s'affiche « — » au lieu de faire planter l'onglet.

Avant le 17/10/2026, le module publiait 100,0 « Stable » sans composante ; il publie désormais `None`. Ce test échouait
sur l'ancien script (`score.toFixed` sur null). Le DOM est une doublure : le test prouve la logique du rendu, pas
l'affichage réel dans un navigateur.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]

STUBS = """
const _els = {};
const _el = id => (_els[id] = _els[id] || {id, textContent: '', style: {}, attrs: {},
                   setAttribute(k, v) { this.attrs[k] = v; }, addEventListener() {}, classList: {add() {}, remove() {}}});
const _any = new Proxy(function () {}, {get: (t, k) => (k === Symbol.toPrimitive ? () => '' : _any), apply: () => _any});
var document = {getElementById: _el, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
                createElement: () => _el('tmp'), body: _any, readyState: 'loading'};
var window = {addEventListener() {}, location: {search: ''}, I18N: null};
var localStorage = {getItem: () => null, setItem() {}};
var Chart = function () { return {destroy() {}}; };
var fetch = () => Promise.resolve({ok: false, json: () => ({})});
"""


def _render(payload):
    script = (ROOT / 'static/economic/quant-lab.js').read_text(encoding='utf-8')
    program = STUBS + script + f"""
;try {{
  QuantLab._renderICRGauge({json.dumps(payload)});
  console.log(JSON.stringify({{ok: true, score: _els['icr-score'].textContent,
                              needle: (_els['icr-needle'] || {{style: {{}}}}).style.visibility || ''}}));
}} catch (e) {{ console.log(JSON.stringify({{ok: false, error: String(e)}})); }}
"""
    done = subprocess.run(['node', '-'], input=program, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(not shutil.which('node'), reason='node absent')
def test_an_absent_icr_is_shown_as_absent_without_breaking_the_tab():
    out = _render({'icr_index': None, 'level': 'INDISPONIBLE', 'level_label': 'Non disponible',
                   'level_color': '#94a3b8', 'official_cpi': None, 'divergence': None})
    assert out['ok'], out                                                      # avant : TypeError sur toFixed
    assert out['score'] == '—' and out['needle'] == 'hidden'


@pytest.mark.skipif(not shutil.which('node'), reason='node absent')
def test_a_measured_icr_is_still_drawn():
    out = _render({'icr_index': 104.2, 'level': 'TENSION', 'level_label': 'Tension', 'official_cpi': 102.0,
                   'divergence': 2.2})
    assert out['ok'] and out['score'] == '104.2' and out['needle'] == ''
