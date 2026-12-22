"""Lots 2 et 3 de l'audit du module (12/12/2026) : jeu publié et sensibilité à alpha, bac à sable, export.

Les jeux classiques ont des équilibres connus : le bac à sable est vérifié contre eux, pas contre ses propres sorties.
Les routes sont testées avec Redis remplacé par une doublure (la logique, pas les données réelles).
"""

import csv
import io
import json

import numpy as np
import pytest
from flask import Flask
from flask_login import LoginManager

import Flask.utils.redis_cache as redis_cache
from Flask.modules.economic.routes_macro import create_macro_blueprint
from Flask.modules.game_theory import export
from Flask.modules.game_theory.sandbox import PRESETS, SANDBOX_MAX_STRATEGIES, analyze_game, clean_game
from Flask.modules.game_theory.scenarios.generic import GenericScenario
from Flask.modules.game_theory.solver import GameSolver

API = '/economic/api/macro/quant/game-theory'


def eq_set(result):
    return {(tuple(e['row']), tuple(e['col'])) for e in result['equilibria']}


# ── Bac à sable ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_prisoners_dilemma_dominance_and_pareto():
    r = analyze_game(clean_game({'preset': 'prisoners_dilemma'}))
    assert eq_set(r) == {((0.0, 1.0), (0.0, 1.0))}
    # Trahir domine strictement pour les deux ; l'équilibre est Pareto-dominé par (coopérer, coopérer)
    assert [(s['player'], s['removed']) for s in r['dominance_steps']] == [('row', 0), ('col', 0)]
    assert r['pareto_optimal'][0][0] is True and r['pareto_optimal'][1][1] is False
    assert r['zero_sum'] is False and r['minimax_value'] is None


def test_chicken_stag_hunt_and_battle_of_sexes_have_three_equilibria():
    assert eq_set(analyze_game(clean_game({'preset': 'chicken'}))) == {
        ((1.0, 0.0), (0.0, 1.0)), ((0.0, 1.0), (1.0, 0.0)), ((0.9, 0.1), (0.9, 0.1))}
    assert eq_set(analyze_game(clean_game({'preset': 'stag_hunt'}))) == {
        ((1.0, 0.0), (1.0, 0.0)), ((0.0, 1.0), (0.0, 1.0)), ((0.75, 0.25), (0.75, 0.25))}
    bos = analyze_game(clean_game({'preset': 'battle_of_sexes'}))
    assert ((0.6667, 0.3333), (0.3333, 0.6667)) in eq_set(bos)
    assert bos['security_level_row'] == pytest.approx(2 / 3, abs=1e-5)


def test_zero_sum_games_publish_the_von_neumann_value():
    for pid in ('matching_pennies', 'rock_paper_scissors'):
        r = analyze_game(clean_game({'preset': pid}))
        assert r['zero_sum'] is True
        assert r['minimax_value'] == pytest.approx(0.0, abs=1e-6)
        assert not any(e['pure'] for e in r['equilibria'])


def test_deterrence_shows_the_non_credible_threat_equilibrium():
    r = analyze_game(clean_game({'preset': 'deterrence'}))
    pure = {(tuple(e['row']), tuple(e['col'])) for e in r['equilibria'] if e['pure']}
    assert pure == {((1.0, 0.0), (0.0, 1.0)), ((0.0, 1.0), (1.0, 0.0))}


def test_best_responses_mark_exactly_the_pure_equilibria():
    for pid in PRESETS:
        r = analyze_game(clean_game({'preset': pid}))
        both = np.array(r['best_response_row']) & np.array(r['best_response_col'])
        pure_cells = {(int(np.argmax(e['row'])), int(np.argmax(e['col']))) for e in r['equilibria'] if e['pure']}
        assert {tuple(c) for c in np.argwhere(both)} == pure_cells, pid


@pytest.mark.parametrize('payload,message', [
    ({'row_strategies': ['a'], 'col_strategies': ['x', 'y'], 'payoff_row': [[1, 2]], 'payoff_col': [[1, 2]]},
     '2 à'),
    ({'row_strategies': [f's{i}' for i in range(SANDBOX_MAX_STRATEGIES + 1)], 'col_strategies': ['x', 'y'],
      'payoff_row': [], 'payoff_col': []}, '2 à'),
    ({'row_strategies': ['a', 'b'], 'col_strategies': ['x', 'y'], 'payoff_row': [[1, 2], [3]],
      'payoff_col': [[1, 2], [3, 4]]}, 'colonnes'),
    ({'row_strategies': ['a', 'b'], 'col_strategies': ['x', 'y'], 'payoff_row': [[1, 2], [3, 1e9]],
      'payoff_col': [[1, 2], [3, 4]]}, 'valeur entre'),
    ({'row_strategies': ['a', 'a'], 'col_strategies': ['x', 'y'], 'payoff_row': [[1, 2], [3, 4]],
      'payoff_col': [[1, 2], [3, 4]]}, 'double'),
    ({'preset': 'nope'}, 'inconnu'),
])
def test_invalid_games_are_refused(payload, message):
    with pytest.raises(ValueError, match=message):
        clean_game(payload)


# ── Jeu publié et sensibilité à alpha ────────────────────────────────────────────────────────────────────────────────

GENERIC = {'scenario_id': 'pd', 'label': 'Dilemme', 'row_actor': {'id': 'r', 'name': 'R', 'strategies': ['C', 'D']},
           'col_actor': {'id': 'c', 'name': 'C', 'strategies': ['C', 'D']},
           'payoff_A': [[3, 0], [5, 1]], 'payoff_B': [[3, 5], [0, 1]]}


def test_the_published_game_carries_matrices_equilibria_and_a_monotone_alpha_sensitivity():
    game = GenericScenario(GENERIC).analyze({}).metadata['game']
    assert game['payoff_row'] == [[3.0, 0.0], [5.0, 1.0]] and game['payoff_col'] == [[3.0, 5.0], [0.0, 1.0]]
    assert game['equilibria'] == [{'row': [0.0, 1.0], 'col': [0.0, 1.0]}]
    alphas = [x['alpha'] for x in game['robust_by_alpha']]
    values = [x['value'] for x in game['robust_by_alpha']]
    assert alphas == [round(0.1 * k, 1) for k in range(11)]
    # La valeur d'un jeu à somme nulle croît avec chaque gain : elle croît avec alpha, entre les deux bornes
    assert values == sorted(values)
    assert values[0] == pytest.approx(GameSolver().minimax(game['zero_sum_low']).value)
    assert values[-1] == pytest.approx(GameSolver().minimax(game['zero_sum_high']).value)


# ── Export ───────────────────────────────────────────────────────────────────────────────────────────────────────────

SUMMARY = {
    'scenario': 'taiwan', 'label': 'Taiwan_Strait & co', 'timestamp': '2026-12-12T20:00:00',
    'game_value': 14.0, 'escalation_belief': 0.0, 'escalation_plausibility': 1.0, 'ds_ignorance': 1.0,
    'ds_confidence': 0.0, 'robust_interval': [-27.85, 20.65], 'robust_alpha': 0.5, 'overall_risk': 'undetermined',
    'delta_signals': {'china': None, 'us_taiwan': 0.21}, 'data_coverage': 0.25,
    'missing_sources': ['ais_transit'],
    'input_provenance': {'vix': {'status': 'measured', 'source': 'yfinance:^VIX', 'age_s': 120}},
    'game': {'row_actor': 'china', 'col_actor': 'us_taiwan', 'row_strategies': ['status_quo', 'grey_zone'],
             'col_strategies': ['routine', 'show_of_force'], 'payoff_row': [[0, -10], [24, 14]],
             'payoff_col': [[10, -1], [-20, 3]], 'equilibria': [{'row': [0.0, 1.0], 'col': [0.0, 1.0]}],
             'selection': 'max_combined_payoff', 'robust_by_alpha': [{'alpha': 0.0, 'value': -27.85},
                                                                      {'alpha': 1.0, 'value': 20.65}]},
}


def test_export_header_is_reproducible_and_says_what_is_unknown(tmp_path):
    h = export.header(SUMMARY, version='abc1234')
    assert h['sha256'] == export.fingerprint(dict(SUMMARY)) and len(h['sha256']) == 64
    assert h['code_version'] == 'abc1234' and h['data_coverage'] == 0.25
    assert export.code_version(str(tmp_path)) is None          # pas de .deployed_commit : version inconnue
    (tmp_path / '.deployed_commit').write_text('deadbeef\n', encoding='utf-8')
    assert export.code_version(str(tmp_path)) == 'deadbeef'


def test_csv_export_writes_absent_values_as_absent_never_zero():
    text = export.to_csv(SUMMARY, version='abc')
    rows = list(csv.reader(io.StringIO(text)))
    assert ['china', 'absent'] in rows and ['us_taiwan', '0.21'] in rows
    assert ['vix', 'measured', 'yfinance:^VIX', '120'] in rows
    assert ['grey_zone', '24 ; -20', '14 ; 3'] in rows


def test_latex_export_escapes_text_and_bolds_the_equilibrium_support():
    tex = export.to_latex(SUMMARY, version=None)
    assert 'Taiwan\\_Strait \\& co' in tex
    assert '\\textbf{14 ; 3}' in tex and '\\textbf{0 ; 10}' not in tex
    assert 'Version du code : inconnue' in tex
    assert '[-27.85 ; 20.65]' in tex


def test_json_export_round_trips():
    data = json.loads(export.to_json(SUMMARY, version='v'))
    assert data['result'] == SUMMARY and data['header']['scenario'] == 'taiwan'


# ── Routes ───────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    store = {'game_theory:taiwan:latest': SUMMARY}
    monkeypatch.setattr('Flask.modules.economic.routes_macro.redis_get', lambda key: store.get(key))
    monkeypatch.setattr('Flask.modules.economic.routes_macro.redis_set', lambda *a, **k: True)
    monkeypatch.setattr(redis_cache, 'redis_conn', lambda: None)     # limiteur sans Redis : ouvert (fail-open)
    app = Flask(__name__)
    app.secret_key = 'test'
    LoginManager(app)
    app.register_blueprint(create_macro_blueprint(None))
    return app.test_client()


def test_sandbox_routes(client):
    presets = client.get(API + '/sandbox/presets').get_json()
    assert presets['success'] and {p['id'] for p in presets['presets']} == set(PRESETS)
    r = client.post(API + '/sandbox', json={'preset': 'stag_hunt'}).get_json()
    assert r['success'] and len(r['equilibria']) == 3
    bad = client.post(API + '/sandbox', json={'row_strategies': ['a']})
    assert bad.status_code == 400


def test_sandbox_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr('Flask.utils.rate_limit.hit', lambda *a, **k: False)
    assert client.post(API + '/sandbox', json={'preset': 'chicken'}).status_code == 429


def test_export_route_serves_files_and_never_computes(client):
    r = client.get(API + '/export?scenario=taiwan&format=latex')
    assert r.status_code == 200 and 'attachment' in r.headers['Content-Disposition']
    assert r.headers['Content-Disposition'].endswith('taiwan_2026-12-12.tex"')
    assert client.get(API + '/export?scenario=kashmir&format=csv').status_code == 503
    assert client.get(API + '/export?scenario=taiwan&format=docx').status_code == 400
    assert client.get(API + '/export?scenario=../etc&format=csv').status_code == 400
