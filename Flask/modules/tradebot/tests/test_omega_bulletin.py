"""
Bulletin d'OMEGA (S2) : protocole fixé avant les résultats, notation sur fenêtres sans recouvrement, verdict par couche,
contrefactuel sans OMEGA sur l'archive rejouée.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import omega_bulletin as B
from Flask.modules.tradebot import omega_bulletin_runner as runner
from Flask.modules.tradebot.replay_v2 import WITH_OMEGA, WITHOUT_OMEGA, replay

T0 = datetime(2026, 10, 1, 14, tzinfo=timezone.utc)


def _days(n, start=date(2026, 10, 1), step=1.0, price=100.0):
    """Séances quotidiennes : le cours monte de `step` par séance."""
    return [(start + timedelta(days=i), price + step * i) for i in range(n)]


def test_the_protocol_was_fixed_before_any_result():
    assert (B.PROTOCOL_DATE, B.MIN_CALLS, B.ALPHA, B.TABLES_MIN) == ('2026-10-14', 60, 0.05, 0.05)


def test_the_binomial_test_is_exact_and_needs_about_62_percent_on_60():
    assert B.binomial_p_greater(1, 1) == 0.5 and B.binomial_p_greater(10, 10) == 1 / 1024
    assert B.binomial_p_greater(0, 5) == 1.0 and B.binomial_p_greater(3, 0) is None
    threshold = min(k for k in range(61) if B.binomial_p_greater(k, 60) < B.ALPHA)
    assert threshold == 37 and round(threshold / 60, 2) == 0.62
    assert B.binomial_p_greater(5000, 9000) < 1e-20                   # grands effectifs : calcul exact, sans débordement


def test_calls_are_graded_on_non_overlapping_windows_from_the_next_close():
    closes = {'GOLD': _days(30)}
    calls = [{'asset': 'GOLD', 'at': T0 + timedelta(days=d), 'side': side, 'tables': tables}
             for d, side, tables in ((0, 1, 0.4), (1, 1, -0.3), (2, -1, 0.0), (5, -1, 0.2), (28, 1, None))]
    graded = B.grade(calls, closes, {'GOLD': 5})
    done = [g for g in graded if g['status'] == 'graded']
    # J0 retenu (entrée à la clôture du 2 octobre), J1 et J2 tombent dans sa fenêtre, J5 commence la suivante
    assert [g['entry_date'] for g in done] == ['2026-10-02', '2026-10-07']
    assert [g['hit'] for g in done] == [True, False] and done[0]['tables_hit'] is True and done[1]['tables_hit'] is True
    assert graded[-1]['status'] == 'pending'                         # J28 : horizon pas encore atteint
    assert 'tables_hit' not in B.grade(calls[2:3], closes, {'GOLD': 5})[0]   # tables trop faibles : pas de comparaison


def test_flat_moves_and_missing_prices_are_not_counted():
    flat = B.grade([{'asset': 'X', 'at': T0, 'side': 1}], {'X': _days(10, step=0.0)}, {'X': 3})
    assert flat[0]['status'] == 'flat'
    none = B.grade([{'asset': 'Y', 'at': T0, 'side': 1}, {'asset': 'Y', 'at': T0 + timedelta(days=9), 'side': 1}], {}, {})
    assert [g['status'] for g in none] == ['no_prices']
    assert B.stats(flat + none)['n'] == 0


def test_the_verdict_follows_the_preregistered_criterion():
    s = {'n': 59, 'p_value': 0.001, 'rate': 0.8, 'tables_rate': 0.5}
    assert B.verdict(s) == 'insufficient'
    assert B.verdict(dict(s, n=60, p_value=0.2)) == 'not_significant'
    assert B.verdict(dict(s, n=60, rate=0.64, tables_rate=0.66)) == 'below_tables'
    assert B.verdict(dict(s, n=60, rate=0.66, tables_rate=0.55)) == 'passed'
    assert B.verdict(dict(s, n=60, tables_rate=None)) == 'passed'


def test_the_horizon_of_an_asset_is_its_own_or_its_layer():
    assert B.horizon_of({'h_star': 20}) == 20
    assert B.horizon_of({'h_star': None, 'layer_base': 'fast'}) == 3 and B.horizon_of(None, 'slow') == 30
    assert B.domain_of({'class': 'commodity_future'}) == 'matières premières' and B.domain_of({}) == 'autre'


def test_only_the_first_directed_call_of_each_day_counts():
    calls = [{'asset': 'A', 'at': T0 + timedelta(hours=h), 'side': s} for h, s in ((3, -1), (0, 1), (30, 1))]
    first = B.first_daily(calls)
    assert [(c['at'].hour, c['side']) for c in first] == [(14, 1), (20, 1)]


def test_the_bulletin_reports_each_layer_with_its_verdict():
    graded = ([{'asset': 'A', 'at': T0, 'side': 1, 'layer': 'fast', 'domain': 'actions', 'kind': 'pays',
                'status': 'graded', 'hit': True, 'ret': 0.02}] * 40
              + [{'asset': 'A', 'at': T0, 'side': 1, 'layer': 'fast', 'domain': 'actions', 'kind': 'cours',
                  'status': 'graded', 'hit': False, 'ret': -0.01}] * 20)
    b = B.bulletin(graded, now=T0)
    fast = b['layers']['fast']
    assert (fast['n'], fast['hits'], fast['verdict']) == (60, 40, 'passed') and fast['p_value'] < 0.01
    assert b['layers']['slow']['verdict'] == 'insufficient' and b['kinds']['pays']['rate'] == 1.0
    assert b['protocol']['min_calls'] == 60 and b['first_call'] == T0.isoformat()


def test_the_counterfactual_counts_the_disagreements():
    c = B.counterfactual([('A', 'BUY', 'BUY'), ('B', 'BUY', 'SELL'), ('C', 'SELL', 'HOLD'), ('D', 'WATCH', 'BUY'),
                          ('E', 'HOLD', 'HOLD')])
    assert c == {'evaluations': 5, 'same_bet': 1, 'opposite_bet': 1, 'bet_only_with_omega': 1,
                 'bet_only_without_omega': 1}


# ── Une passe complète sur une archive simulée ────────────────────────────────────────────────────────────────────────

TRACKED = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast', 'tickers': ['GC=F']}}


def _rows(n_days=12):
    """Deux scans par jour ; OMEGA annonce la hausse de l'or (couche rapide, source « orientation »), et les tables
    du moteur aussi (taux réels nuls, conflit dans les pays producteurs)."""
    rows = []
    for d in range(n_days):
        for h in (9, 15):
            at = T0.replace(hour=h) + timedelta(days=d)
            rows.append({'observed_at': at.isoformat(), 'readings': {
                'real_rate_10y': 0.0, 'omega_status': 'ok',
                'omega_directions': {'computed_at': at.replace(tzinfo=None).isoformat(),
                                     'assets': {'GOLD': ['up', 0.9, 0.95, 'fast', 'orientation']}}},
                'assets': {'GOLD': {'price': 100.0 + d, 'change_pct': 1.0, 'geo': 20.0 + d,
                                    'rhythm': None, 'inertia': None}}})
    return rows


class _Store:
    def __init__(self, closes):
        self.closes, self.calls = closes, []

    def rows(self, source, symbol, since=None, limit=None):
        self.calls.append((source, symbol))
        return [{'ts': datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc), 'value': {'close': p}}
                for d, p in self.closes.get(symbol, [])]


def test_the_replay_scores_both_engines_in_one_pass():
    out = list(replay(_rows(2), TRACKED, {WITH_OMEGA: True, WITHOUT_OMEGA: False}))
    assert len(out) == 4
    _, asset, _, variants, omega = out[-1]
    with_conv = variants[WITH_OMEGA][0]['conviction']
    without_conv = variants[WITHOUT_OMEGA][0]['conviction']
    assert asset == 'GOLD' and omega == {'entry': ['up', 0.9, 0.95, 'fast', 'orientation'], 'status': 'ok',
                                         'entry_full': None}         # archive anterieure a la v2.3
    assert with_conv['omega'] == 0.9 and without_conv['omega'] is None and 'omega' in without_conv['degraded']
    assert with_conv['tables'] == without_conv['tables']


def test_a_full_pass_publishes_the_bulletin_and_the_counterfactual():
    store = _Store({'GC=F': _days(40, start=date(2026, 9, 25), step=0.5)})
    base = {'GOLD': {'h_star': 2, 'symbol': 'GC=F'}}
    result = runner.compute(_rows(12), TRACKED, base, store, now=T0)
    assert store.calls == [('prices:yfinance', 'GC=F')]
    fast = result['layers']['fast']
    # Douze jours d'appréciations, une fenêtre de 2 séances : une appréciation sur deux jours, toutes justes
    assert fast['n'] == 6 and fast['hits'] == 6 and fast['verdict'] == 'insufficient'
    assert result['kinds']['orientation']['n'] == 6
    assert result['domains']['matières premières']['n'] == 6
    assert result['observations']['scans'] == 24
    cf = result['counterfactual']
    assert cf['decisions']['evaluations'] == 24
    assert set(cf) == {'decisions', 'bets_with_omega', 'bets_without_omega'}


def test_the_bulletin_route_is_for_the_superadmin_only(monkeypatch):
    pytest.importorskip('flask_login')
    import json
    from unittest.mock import MagicMock
    from flask import Flask
    from flask_login import LoginManager, UserMixin
    from Flask.modules.tradebot import routes

    class _User(UserMixin):
        def __init__(self, uid, superadmin):
            self.id, self.is_superadmin, self.username = uid, superadmin, 'olivier'

    store = {}
    redis = MagicMock()
    redis.get.side_effect = store.get
    monkeypatch.setattr(routes, '_get_redis', lambda: redis)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)
    lm.request_loader(lambda req: {'user': _User(1, False), 'admin': _User(2, True)}.get(req.headers.get('X-Test-User')))
    app.register_blueprint(routes.create_tradebot_blueprint(MagicMock(), MagicMock(), MagicMock(), MagicMock()))
    c = app.test_client()
    path = '/tradebot/api/omega/bulletin'
    assert c.get(path).status_code == 403 and c.get(path, headers={'X-Test-User': 'user'}).status_code == 403
    missing = c.get(path, headers={'X-Test-User': 'admin'})
    assert missing.status_code == 404 and missing.get_json()['protocol']['min_calls'] == 60
    store[runner.KEY] = json.dumps({'overall': {'n': 3}, 'layers': {}})
    data = c.get(path, headers={'X-Test-User': 'admin'}).get_json()
    assert data['overall'] == {'n': 3} and 'insufficient' in data['verdicts']


def test_the_bulletin_task_runs_on_sundays_in_the_slow_queue():
    pytest.importorskip('celery')
    from Flask.celery_app import celery_app
    import Flask.tasks.tradebot_v2_tasks  # noqa: F401  (enregistre la tâche)
    assert celery_app.conf.task_routes['geopol.tradebot.omega_bulletin'] == {'queue': 'slow'}
    entry = celery_app.conf.beat_schedule['tradebot-omega-bulletin']
    assert entry['task'] == 'geopol.tradebot.omega_bulletin'
    assert (entry['schedule'].hour, entry['schedule'].minute, entry['schedule'].day_of_week) == ({4}, {20}, {0})
    assert 'geopol.tradebot.omega_bulletin' in celery_app.tasks
