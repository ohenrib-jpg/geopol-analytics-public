"""Modèle de coûts et comptabilité des positions (audit du 14 octobre 2026, D-1 ; arbitrage : sans effet de levier).

Invariant vérifié : après toutes les clôtures, valeur du portefeuille = capital initial + somme des résultats nets, à
l'achat comme à la vente à découvert, que la position ait été ouverte avant ou après le modèle de coûts.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import costs
from Flask.modules.tradebot import portfolio_manager as pm_mod
from Flask.modules.tradebot.config import INITIAL_CAPITAL

MODEL = {'version': 'c1', 'fees_bps': 5.0, 'slippage_bps': 10.0, 'borrow_bps_day': 2.0, 'short_collateral': 1.0}


# ── Modèle pur ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_entry_costs_for_a_buy_and_a_short_without_leverage():
    buy = costs.entry_costs('BUY', 100.0, 10, MODEL)
    assert buy == pytest.approx({'notional': 1000.0, 'fees': 0.5, 'slippage': 1.0, 'locked': 1000.0, 'cash_out': 1001.5})
    short = costs.entry_costs('SELL', 100.0, 10, MODEL)
    assert short['locked'] == 1000.0 and short['cash_out'] == pytest.approx(1001.5)       # garantie entière
    half = costs.entry_costs('SELL', 100.0, 10, dict(MODEL, short_collateral=0.5))
    assert half['locked'] == 500.0


def test_a_buy_and_a_short_of_the_same_move_have_symmetric_gross_results():
    opened = datetime(2026, 10, 1, tzinfo=timezone.utc)
    buy = {'action': 'BUY', 'quantity': 10, 'entry_price': 100.0, 'position_value': 1000.0, 'opened_at': opened,
           'cost_model': 'c1', 'fees_paid': 0.5, 'slippage_paid': 1.0, 'margin_locked': 1000.0}
    short = dict(buy, action='SELL')
    up = costs.settle(buy, 110.0, MODEL, closed_at=opened + timedelta(days=5))
    down = costs.settle(short, 90.0, MODEL, closed_at=opened + timedelta(days=5))
    assert up['pnl_gross'] == down['pnl_gross'] == pytest.approx(100.0)
    assert up['borrow'] == 0.0 and down['borrow'] == pytest.approx(1000.0 * 2 / 10_000 * 5)        # 1,00 €
    assert up['fees'] == pytest.approx(0.5 + 0.55) and down['fees'] == pytest.approx(0.5 + 0.45)
    assert up['pnl_net'] == pytest.approx(100.0 - 1.05 - (1.0 + 1.1))
    assert down['pnl_net'] == pytest.approx(100.0 - 0.95 - (1.0 + 0.9) - 1.0)
    assert up['pnl_pct'] == pytest.approx(up['pnl_net'] / 1000.0 * 100)                     # sur la valeur, pas la marge


def test_a_position_opened_before_the_model_pays_its_entry_costs_at_the_close():
    legacy = {'action': 'BUY', 'quantity': 10, 'entry_price': 100.0, 'position_value': 1000.0,
              'opened_at': datetime.now(timezone.utc), 'cost_model': None}
    out = costs.settle(legacy, 100.0, MODEL)
    assert out['fees'] == pytest.approx(1.0) and out['slippage'] == pytest.approx(2.0)
    assert out['pnl_net'] == pytest.approx(-3.0) and out['cash_in'] == pytest.approx(1000.0 - 3.0)


def test_the_live_value_counts_the_accrued_borrow_of_a_short():
    opened = datetime(2026, 10, 1, tzinfo=timezone.utc)
    short = {'action': 'SELL', 'quantity': 10, 'entry_price': 100.0, 'position_value': 1000.0, 'opened_at': opened,
             'margin_locked': 1000.0}
    assert costs.live_value(short, 95.0, MODEL, now=opened + timedelta(days=10)) == pytest.approx(1000 + 50 - 2.0)


def test_the_description_says_there_is_no_leverage():
    assert 'sans effet de levier' in costs.describe(MODEL) and 'sans effet' not in costs.describe(dict(MODEL, short_collateral=0.5))


# ── Comptabilité du carnet (base factice) ─────────────────────────────────────────────────────────────────────────────

class FakeDB:
    """Les requêtes du PortfolioManager, reconnues par leur forme."""

    def __init__(self):
        self.portfolio = None
        self.trades = []

    def execute_query(self, sql, params=()):
        sql = ' '.join(sql.split())
        if sql.startswith('SELECT * FROM tradebot_portfolio'):
            return [dict(self.portfolio)] if self.portfolio else []
        if sql.startswith('SELECT * FROM tradebot_trades WHERE id ='):
            return [dict(t) for t in self.trades if t['id'] == params[0] and t['is_open']]
        if sql.startswith('SELECT COALESCE(SUM(COALESCE(margin_locked, position_value))'):
            return [{'total': sum((t.get('margin_locked') if t.get('margin_locked') is not None else t['position_value'])
                                  for t in self.trades if t['is_open'])}]
        if sql.startswith('SELECT * FROM tradebot_trades WHERE is_open = TRUE'):
            return [dict(t) for t in self.trades if t['is_open']]
        if sql.startswith('SELECT causal_chain_ids'):
            return []
        raise AssertionError(sql)

    def execute_update(self, sql, params=()):
        sql = ' '.join(sql.split())
        if sql.startswith('INSERT INTO tradebot_portfolio'):
            cash, total, peak, book, capital = params
            self.portfolio = {'cash': cash, 'total_value': total, 'peak_value': peak, 'drawdown_pct': 0.0,
                              'circuit_breaker': False, 'book': book, 'initial_capital': capital}
        elif sql.startswith('UPDATE tradebot_portfolio SET cash'):
            cash, total, peak, dd, _, _ = params
            self.portfolio.update(cash=cash, total_value=total, peak_value=peak, drawdown_pct=dd)
        elif sql.startswith('INSERT INTO tradebot_trades'):
            cols = re.search(r'\((.*?)\) VALUES', sql).group(1).replace(' ', '').split(',')
            values = list(params)
            row = dict(zip([c for c in cols if c != 'last_mark_at'], values))
            row.update(id=len(self.trades) + 1, is_open=True, opened_at=datetime.now(timezone.utc))
            self.trades.append(row)
        elif sql.startswith('UPDATE tradebot_trades SET is_open = FALSE'):
            (exit_price, reason, pnl, pnl_pct, _mark, gross, fees, slip, borrow, model, trade_id) = params
            t = next(t for t in self.trades if t['id'] == trade_id)
            t.update(is_open=False, exit_price=exit_price, exit_reason=reason, pnl=pnl, pnl_pct=pnl_pct, pnl_gross=gross,
                     fees_paid=fees, slippage_paid=slip, borrow_paid=borrow, cost_model=model)
        else:
            raise AssertionError(sql)


@pytest.fixture
def book():
    return pm_mod.PortfolioManager(FakeDB(), book='v2')


def test_the_book_value_after_closes_is_the_capital_plus_the_net_results(book):
    a = book.open_position('GOLD', 'BUY', 2400.0, 2.0, 'medium', None, engine_version='v2.1')
    b = book.open_position('NASDAQ', 'SELL', 18_000.0, 0.5, 'fast', None, engine_version='v2.1')
    assert a and b
    state = book.get_state()
    entry_costs = (2400 * 2 + 18_000 * 0.5) * (5 + 10) / 10_000
    assert state['cash'] == pytest.approx(INITIAL_CAPITAL - 4800 - 9000 - entry_costs)
    assert state['total_value'] == pytest.approx(INITIAL_CAPITAL - entry_costs)          # les coûts d'entrée sont perdus
    r1 = book.close_position(1, 2500.0, 'take')
    r2 = book.close_position(2, 17_500.0, 'take')
    assert r1['pnl_gross'] == pytest.approx(200.0) and r2['pnl_gross'] == pytest.approx(250.0)
    assert r1['pnl'] < r1['pnl_gross'] and r2['pnl'] < r2['pnl_gross']
    final = book.get_state()
    assert final['cash'] == pytest.approx(final['total_value'])
    assert final['total_value'] == pytest.approx(INITIAL_CAPITAL + r1['pnl'] + r2['pnl'])
    stored = {t['id']: t for t in book.db.trades}
    assert stored[2]['cost_model'] == 'c1' and stored[2]['margin_locked'] == pytest.approx(9000.0)


def test_a_legacy_open_position_is_settled_net_and_keeps_the_invariant(book):
    book.get_state()
    book.db.portfolio.update(cash=INITIAL_CAPITAL - 1000.0)                 # ouverte avant le modèle, sans coûts payés
    book.db.trades.append({'id': 1, 'asset_id': 'ADM', 'action': 'BUY', 'entry_price': 100.0, 'quantity': 10,
                           'position_value': 1000.0, 'is_open': True, 'cost_model': None, 'margin_locked': None,
                           'opened_at': datetime.now(timezone.utc)})
    r = book.close_position(1, 100.0, 'expiry')
    assert r['pnl'] == pytest.approx(-3.0) and book.get_state()['total_value'] == pytest.approx(INITIAL_CAPITAL - 3.0)


def test_openings_without_cash_or_with_an_invalid_price_are_refused(book):
    assert book.open_position('BTC', 'BUY', 0.0, 1.0, 'fast', None) is None
    assert book.open_position('BTC', 'BUY', 100.0, 0.0, 'fast', None) is None
    assert book.open_position('BTC', 'SELL', 100.0, INITIAL_CAPITAL / 100.0, 'fast', None) is None   # garantie + coûts > caisse
    assert book.db.trades == []


# ── Rejeu des trades clos avant le modèle ─────────────────────────────────────────────────────────────────────────────

class ReplayDB(FakeDB):
    def execute_query(self, sql, params=()):
        flat = ' '.join(sql.split())
        if flat.startswith('SELECT * FROM tradebot_trades WHERE is_open = FALSE AND cost_model IS NULL'):
            return [dict(t) for t in self.trades if not t['is_open'] and t.get('cost_model') is None
                    and t.get('exit_price') is not None]
        return super().execute_query(sql, params)

    def execute_update(self, sql, params=()):
        flat = ' '.join(sql.split())
        if flat.startswith('UPDATE tradebot_trades SET pnl = %s, pnl_pct'):
            net, pct, gross, fees, slip, borrow, tag, trade_id = params
            t = next(t for t in self.trades if t['id'] == trade_id)
            if t.get('cost_model') is None:
                t.update(pnl=net, pnl_pct=pct, pnl_gross=gross, fees_paid=fees, slippage_paid=slip, borrow_paid=borrow,
                         cost_model=tag)
            return
        return super().execute_update(sql, params)


def test_the_replay_counts_then_writes_net_results_once_and_charges_each_book():
    from Flask.modules.tradebot import cost_replay
    db = ReplayDB()
    opened = datetime(2026, 10, 1, tzinfo=timezone.utc)
    db.trades = [
        {'id': 1, 'book': 'main', 'action': 'BUY', 'entry_price': 100.0, 'exit_price': 110.0, 'quantity': 10,
         'position_value': 1000.0, 'pnl': 100.0, 'is_open': False, 'cost_model': None, 'opened_at': opened,
         'closed_at': opened + timedelta(days=3)},
        {'id': 2, 'book': 'v2', 'action': 'SELL', 'entry_price': 100.0, 'exit_price': 90.0, 'quantity': 10,
         'position_value': 1000.0, 'pnl': 100.0, 'is_open': False, 'cost_model': None, 'opened_at': opened,
         'closed_at': opened + timedelta(days=10)},
    ]
    dry = cost_replay.replay(db, model=MODEL, apply=False)
    assert dry['main']['gross'] == 100.0 and dry['main']['net'] < 100.0 and dry['v2']['borrow'] == pytest.approx(2.0)
    assert db.trades[0]['pnl'] == 100.0 and db.portfolio is None                       # simulation : rien d'écrit
    applied = cost_replay.replay(db, model=MODEL, apply=True)
    assert applied == dry
    assert db.trades[0]['cost_model'] == cost_replay.REPLAY_TAG and db.trades[0]['pnl'] == pytest.approx(dry['main']['net'])
    assert db.portfolio['total_value'] < INITIAL_CAPITAL
    assert cost_replay.replay(db, model=MODEL, apply=True) == {}                       # idempotent


# ── Une seule règle de taille (D-2) ───────────────────────────────────────────────────────────────────────────────────

def test_the_main_book_sizes_like_the_v2_engine(book):
    from Flask.modules.tradebot.risk_manager import RiskManager
    from Flask.modules.tradebot.risk_v2 import RiskManagerV2
    rm = RiskManager(book)
    qty_full, value_full = rm.calculate_position_size(100.0, 'medium', confidence=1.0)
    qty_half, value_half = rm.calculate_position_size(100.0, 'medium', confidence=0.5)
    v2 = RiskManagerV2(book).size(100.0, 'medium', 1.0)
    assert value_full == pytest.approx(v2['value']) and value_half == pytest.approx(value_full / 2)
    # 0,5 % du capital risqué jusqu'au stop moyen (5 %) : 10 000 EUR, plafonné à 10 % du capital
    assert value_full == pytest.approx(min(INITIAL_CAPITAL * 0.005 / 0.05, INITIAL_CAPITAL * 0.10))


def test_the_decision_cache_fingerprint_carries_the_engine_version(monkeypatch):
    from Flask.modules.tradebot import decision_cache
    scan = {'tension': 40.0, 'delta': 2.0, 'layer': 'fast', 'components': {}}
    a = decision_cache.fingerprint('GOLD', scan)
    monkeypatch.setattr(decision_cache, 'ENGINE_VERSION', 'v9.9')
    assert decision_cache.fingerprint('GOLD', scan) != a
