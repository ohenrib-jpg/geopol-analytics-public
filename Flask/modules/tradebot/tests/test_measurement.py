"""
Mesure de performance du Trade-Bot (arbitrage du 2026-10-01) : un HOLD est une
abstention, jamais un gain ; les metriques publiques portent sur les trades.
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import measurement as m


@pytest.mark.parametrize('action,pct,expected', [
    ('BUY', 3.0, 'WIN'), ('BUY', -3.0, 'LOSS'), ('BUY', 1.0, 'NEUTRAL'),
    ('SELL', -3.0, 'WIN'), ('SELL', 3.0, 'LOSS'), ('SELL', -1.5, 'NEUTRAL'),
    ('HOLD', 1.0, 'STABLE'), ('HOLD', -1.9, 'STABLE'), ('HOLD', 6.0, 'MISSED'),
    ('HOLD', -7.0, 'MISSED'), ('HOLD', 3.5, 'NEUTRAL'),
    ('WATCH', 9.0, 'NEUTRAL'),
])
def test_classify_outcome(action, pct, expected):
    assert m.classify_outcome(action, pct) == expected


def test_hold_is_never_a_win():
    for pct in (-10, -3, -1, 0, 1, 3, 10):
        assert m.classify_outcome('HOLD', pct) not in ('WIN', 'LOSS')


def _trade(pnl, pct=None, reason='horizon_expiry', days=3, is_open=False):
    opened = datetime(2026, 9, 1, tzinfo=timezone.utc)
    return {'pnl': pnl, 'pnl_pct': pct if pct is not None else pnl / 20.0,
            'exit_reason': reason, 'is_open': is_open,
            'opened_at': opened, 'closed_at': opened + timedelta(days=days)}


def test_trade_metrics_profit_factor_and_expectancy():
    trades = [_trade(100), _trade(50), _trade(-30), _trade(-90, reason='stop_loss'),
              _trade(999, is_open=True)]  # position ouverte : ignoree
    t = m.trade_metrics(trades)
    assert t['closed_trades'] == 4
    assert (t['wins'], t['losses']) == (2, 2)
    assert t['win_rate_pct'] == 50.0
    assert t['total_pnl'] == 30.0
    assert t['expectancy'] == 7.5
    assert t['profit_factor'] == 1.25          # 150 / 120
    assert t['avg_win'] == 75.0 and t['avg_loss'] == -60.0
    assert t['exit_reasons'] == {'horizon_expiry': 3, 'stop_loss': 1}
    assert t['avg_holding_days'] == 3.0


def test_trade_metrics_without_losses_has_no_profit_factor():
    t = m.trade_metrics([_trade(10), _trade(20)])
    assert t['profit_factor'] is None
    assert m.trade_metrics([])['win_rate_pct'] is None


def _series(values, start=datetime(2026, 9, 1, 12, tzinfo=timezone.utc)):
    return [{'timestamp': (start + timedelta(days=i)).isoformat(), 'total_value': v}
            for i, v in enumerate(values)]


def test_equity_max_drawdown():
    eq = m.equity_metrics(_series([100_000, 102_000, 99_960, 101_000, 103_000]), 100_000)
    assert eq['max_drawdown_pct'] == 2.0       # 102 000 → 99 960


def test_sharpe_requires_enough_days():
    short = m.equity_metrics(_series([100_000 + i * 10 for i in range(10)]), 100_000)
    assert short['sharpe'] is None and short['days_observed'] == 10
    values = [100_000]
    for i in range(40):
        values.append(values[-1] * (1.002 if i % 3 else 0.999))
    long = m.equity_metrics(_series(values), 100_000)
    assert long['sharpe'] is not None and long['sharpe'] > 0


def test_equity_uses_last_point_of_each_day_in_any_order():
    pts = _series([100_000, 101_000])
    pts.append({'timestamp': '2026-09-01T23:00:00+00:00', 'total_value': 99_000})
    eq = m.equity_metrics(list(reversed(pts)), 100_000)
    assert eq['days_observed'] == 2
    assert eq['max_drawdown_pct'] == 1.0


def test_decision_metrics_separates_bets_and_abstentions():
    rows = [
        {'action': 'BUY', 'outcome': 'WIN', 'outcome_pct_change': 4.0, 'decision_path': 'algo',
         'price_at_recommendation': 10},
        {'action': 'SELL', 'outcome': 'LOSS', 'outcome_pct_change': 3.0, 'decision_path': 'llm',
         'price_at_recommendation': 10},
        {'action': 'HOLD', 'outcome': 'WIN', 'decision_path': 'llm',       # ancienne etiquette
         'price_at_recommendation': 10},
        {'action': 'HOLD', 'outcome': 'MISSED', 'decision_path': 'needs_llm',
         'price_at_recommendation': None},
        {'action': 'WATCH', 'outcome': None, 'decision_path': 'algo',
         'price_at_recommendation': 10},
    ]
    d = m.decision_metrics(rows)
    calls = d['directional_calls']
    assert (calls['wins'], calls['losses'], calls['hit_rate_pct']) == (1, 1, 50.0)
    assert calls['avg_signed_move_pct'] == 0.5          # (+4 - 3) / 2
    abst = d['abstentions']
    assert (abst['stable'], abst['missed'], abst['justified_pct']) == (1, 1, 50.0)
    assert d['llm_share_pct'] == 60.0                   # llm + needs_llm sur 5
    assert d['priced_pct'] == 80.0
    assert d['pending_evaluation'] == 1


def test_llm_share_alert():
    assert m.llm_share_alert(None, 25) is None
    assert m.llm_share_alert(20, 25) is None
    assert '92' in m.llm_share_alert(92.2, 25)


def test_summarize_keeps_the_worst_drawdown():
    s = m.summarize([], _series([100_000, 99_500]), [], 100_000, stored_max_drawdown=1.2)
    assert s['equity']['max_drawdown_pct'] == 1.2
