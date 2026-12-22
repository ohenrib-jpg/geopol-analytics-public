"""
Ordres décidés marché fermé, exécutés au cours d'ouverture de la séance suivante (décision de l'auteur du 27/10/2026).

Constat dans les exports du 27/10 : le v2 a ouvert trois ventes le samedi 24 à 07 h 31 (heure de Paris) au cours de clôture
du vendredi, le v1 une vente d'AI.PA le samedi à 08 h 37 et une vente du DAX le vendredi à 19 h 13, après la clôture de
Francfort. Les deux tests de décision échouent sur l'ancien code (position ouverte aussitôt au cours de vendredi).

Doublures : une fausse base (requêtes reconnues par leur forme), un faux Redis, des cours d'ouverture donnés ici. Elles
prouvent la logique, pas les cours réels : sur le serveur, `SELECT * FROM tradebot_pending_orders ORDER BY id DESC LIMIT 20`.
"""

import json
import re
from datetime import date, datetime, timezone

import pytest

from Flask.modules.tradebot import market_hours as M
from Flask.modules.tradebot import pending_orders as P
from Flask.modules.tradebot.tests.test_costs import FakeDB

SAT_0531 = datetime(2026, 10, 24, 5, 31, tzinfo=timezone.utc)      # samedi 24, 07 h 31 à Paris
FRI_1713 = datetime(2026, 10, 23, 17, 13, tzinfo=timezone.utc)     # vendredi 23, 19 h 13 à Paris
MON_1000 = datetime(2026, 10, 26, 10, 0, tzinfo=timezone.utc)
WED_1500 = datetime(2026, 10, 14, 15, 0, tzinfo=timezone.utc)


# ── Séances ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('symbol, when, target, opening', [
    ('GOOGL', SAT_0531, '2026-10-26', '2026-10-26T13:30:00+00:00'),     # New York, lundi 9 h 30
    ('CRARF', SAT_0531, '2026-10-26', '2026-10-26T13:30:00+00:00'),     # hors cote américain
    ('AI.PA', SAT_0531, '2026-10-26', '2026-10-26T08:00:00+00:00'),     # Euronext, lundi 9 h (heure d'hiver)
    ('^GDAXI', FRI_1713, '2026-10-26', '2026-10-26T08:00:00+00:00'),    # après la clôture de Francfort
    ('GC=F', SAT_0531, '2026-10-26', '2026-10-25T22:00:00+00:00'),      # CME : dimanche 18 h à New York
    ('2222.SR', SAT_0531, '2026-10-25', '2026-10-25T07:00:00+00:00'),   # Riyad : du dimanche au jeudi
])
def test_a_decision_on_a_closed_market_waits_for_the_next_session(symbol, when, target, opening):
    w = M.decision_window(symbol, None, when, '2026-10-23')
    assert not w['open'] and w['reason'] == 'marche_ferme'
    assert w['target_session'] == target and w['next_open'] == opening


def test_open_continuous_and_unknown_markets_execute_at_once():
    assert M.decision_window('EURUSD=X', None, FRI_1713, '2026-10-23')['open']          # change : 13 h 13 à New York
    assert M.decision_window('BTC-USD', 'crypto', SAT_0531)['reason'] == 'continu'
    unknown = M.decision_window('XYZ.QQ', None, SAT_0531)
    assert unknown['open'] and unknown['reason'] == 'session_inconnue'                  # comportement inchangé, dit
    assert M.decision_window('AAPL', None, datetime(2026, 10, 27, 15, tzinfo=timezone.utc), '2026-10-27')['open']


def test_trading_hours_without_a_quote_of_the_day_wait_for_a_quoted_session():
    """Jour férié ou séance pas encore cotée : le cours lu est celui de la veille, l'ordre attend une séance cotée."""
    w = M.decision_window('AAPL', None, datetime(2026, 10, 27, 15, tzinfo=timezone.utc), '2026-10-26')
    assert not w['open'] and w['reason'] == 'seance_sans_cours_du_jour' and w['target_session'] == '2026-10-27'


def test_the_first_quoted_session_on_or_after_the_target_gives_the_open():
    bars = [(date(2026, 10, 23), 100.0), (date(2026, 10, 27), 97.5), (date(2026, 10, 28), 96.0)]
    assert P.first_open(bars, date(2026, 10, 26)) == (date(2026, 10, 27), 97.5)       # le 26 férié : séance du 27
    assert P.first_open(bars, date(2026, 10, 29)) is None


# ── Fausse base : ordres en attente et journal ───────────────────────────────────────────────────────────────────────────

class PendingDB(FakeDB):
    def __init__(self):
        super().__init__()
        self.orders, self.audits = [], []

    def execute_query(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('SELECT id, action FROM tradebot_pending_orders'):
            book, asset = params
            return [{'id': o['id'], 'action': o['action']} for o in self.orders
                    if o['book'] == book and o['asset_id'] == asset and o['status'] == 'pending']
        if s.startswith('SELECT * FROM tradebot_pending_orders'):
            book, prefix = params
            return [dict(o) for o in self.orders
                    if o['book'] == book and o['status'] == 'pending' and o['engine'].startswith(prefix[:-1])]
        if s.startswith('SELECT id FROM tradebot_recommendations'):
            return [{'id': 7}]
        return super().execute_query(sql, params)

    def execute_update(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('INSERT INTO tradebot_pending_orders'):
            cols = re.search(r'\((.*?)\) VALUES', s).group(1).replace(' ', '').split(',')
            row = dict(zip(cols, params), id=len(self.orders) + 1, status='pending', decided_at='2026-10-24T05:31:00')
            row['params'] = json.loads(row['params'])
            self.orders.append(row)
        elif s.startswith('UPDATE tradebot_pending_orders SET status'):
            status, reason, price, session, source, _status, oid = params
            next(o for o in self.orders if o['id'] == oid).update(
                status=status, status_reason=reason, fill_price=price, fill_session=session, fill_source=source)
        elif s.startswith('INSERT INTO tradebot_audit_log'):
            self.audits.append((params[0], params[1], params[2], json.loads(params[3])))
        else:
            super().execute_update(sql, params)


def test_a_same_direction_order_is_kept_and_an_opposite_one_replaces_it():
    db = PendingDB()
    w = M.decision_window('GC=F', None, SAT_0531)
    assert P.defer(db, 'v2', 'v2.3', 'GOLD', 'GC=F', 'SELL', 1, 'medium', 100.0, w, {})['status'] == 'pending'
    assert P.defer(db, 'v2', 'v2.3', 'GOLD', 'GC=F', 'SELL', 2, 'medium', 100.0, w, {})['status'] == 'kept'
    out = P.defer(db, 'v2', 'v2.3', 'GOLD', 'GC=F', 'BUY', 3, 'medium', 100.0, w, {})
    assert out['replaced'] == [1] and [o['status'] for o in db.orders] == ['replaced', 'pending']


# ── Moteur v2 : décision du samedi, exécution du lundi ───────────────────────────────────────────────────────────────────

def _v2_decision(monkeypatch, now):
    from Flask.modules.tradebot import engine_v2, v2_inputs
    from Flask.modules.tradebot.tests.test_engine_v22 import TABLES, _Redis, _omega
    from Flask.tasks import tradebot_tasks, tradebot_v2_tasks
    pytest.importorskip('celery')
    strong = TABLES + [_omega(0.8)]
    conv = engine_v2.conviction(strong, 'directed')
    conv.update(raw=conv['conviction'], half_life_h=84.0)
    rc = _Redis()
    rc.kv[v2_inputs.V2_EVAL_KEY.format('GOLD')] = json.dumps({
        'contributions': strong, 'conviction': conv, 'layer': 'medium', 'coherence': 0.9, 'ignorance': 0.0,
        'rhythm': {'h': 16, 'sigma': 0.01, 'ret': 0.05, 'sessions': 16, 'crypto': False, 'off': None}})
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {
        'price': 100.0, 'age_s': 3290, 'source': 'live', 'as_of': '2026-10-23', 'stale': False})
    monkeypatch.setattr(tradebot_tasks, '_insert_returning_id', lambda db, sql, params: 11)
    db = PendingDB()
    out = tradebot_v2_tasks.decide_and_record(db, rc, 'GOLD', {'tension': 40.0}, 'v2', now=now)
    return db, out, tradebot_v2_tasks


def test_a_v2_bet_decided_on_saturday_is_not_filled_at_fridays_close(monkeypatch):
    db, out, _ = _v2_decision(monkeypatch, SAT_0531)
    assert out['action'] == 'BUY' and db.trades == []                       # ancien code : ouverte à 100,0
    assert out['executed'] == 'deferred:pending'
    order = db.orders[0]
    assert (order['book'], order['action'], order['target_session'], order['market']) == ('v2', 'BUY', '2026-10-26',
                                                                                          'cme')
    assert order['reference_price'] == 100.0 and order['recommendation_id'] == 11
    assert db.audits[0][0] == 'shadow_order_deferred'


def test_the_order_fills_at_the_sessions_open_with_risk_and_size_recomputed(monkeypatch):
    db, _, tasks = _v2_decision(monkeypatch, SAT_0531)
    opens = {('GC=F', date(2026, 10, 26)): {'session': '2026-10-26', 'price': 96.0, 'source': 'archive'}}
    fetch = lambda symbol, target: opens.get((symbol, target))                 # noqa: E731
    waiting = tasks.execute_pending(db, 'v2', now=datetime(2026, 10, 25, 12, tzinfo=timezone.utc), fetch_open=fetch)
    assert waiting['waiting'] == ['GOLD'] and db.trades == []               # dimanche midi : la séance n'a pas commencé
    done = tasks.execute_pending(db, 'v2', now=MON_1000, fetch_open=fetch)
    assert done['filled'] == ['GOLD']
    trade = db.trades[0]
    assert trade['entry_price'] == 96.0 and trade['action'] == 'BUY'        # l'écart d'ouverture est subi
    assert trade['stop_price'] == pytest.approx(96.0 * 0.92)                 # stop recalculé sur le prix d'exécution
    assert db.orders[0]['status'] == 'filled' and db.orders[0]['fill_source'] == 'archive'
    opened = [a for a in db.audits if a[0] == 'shadow_position_opened'][0][3]
    assert opened['execution'] == 'next_open' and opened['reference_price'] == 100.0


def test_an_order_without_a_readable_open_expires_and_says_why(monkeypatch):
    db, _, tasks = _v2_decision(monkeypatch, SAT_0531)
    done = tasks.execute_pending(db, 'v2', now=datetime(2026, 10, 30, 12, tzinfo=timezone.utc),
                                 fetch_open=lambda s, t: None)
    assert done['expired'] == ['GOLD'] and db.trades == []
    assert db.orders[0]['status'] == 'expired' and '2026-10-26' in db.orders[0]['status_reason']


def test_a_v2_bet_during_the_session_still_opens_at_once(monkeypatch):
    db, out, _ = _v2_decision(monkeypatch, WED_1500)
    assert out['executed'] == 'opened' and db.orders == [] and db.trades[0]['entry_price'] == 100.0


# ── Moteur v1 : même règle ───────────────────────────────────────────────────────────────────────────────────────────────

class _RM:
    def can_open_position(self, asset_id, layer, action=None):
        return True, ''

    def calculate_position_size(self, price, layer, confidence=None, asset_id=None, action=None):
        return 7000.0 / price, 7000.0


def test_a_v1_order_on_the_dax_after_fridays_close_fills_at_mondays_open():
    pytest.importorskip('celery')
    from Flask.modules.tradebot.portfolio_manager import PortfolioManager
    from Flask.tasks import tradebot_tasks as T
    db = PendingDB()
    cfg = {'tickers': ['^GDAXI'], 'class': 'equity_index', 'layer': 'medium'}
    quote = {'price': 25181.65, 'source': 'live', 'as_of': '2026-10-23'}
    window = T._market_window('DAX', cfg, quote, now=FRI_1713)
    assert not window['open'] and window['symbol'] == '^GDAXI'
    T._defer_v1(db, 'DAX', 'SELL', None, 'medium', quote, window, 0.7)
    assert db.orders[0]['engine'].startswith('v1') and db.orders[0]['recommendation_id'] == 7
    assert db.audits[0][0] == 'order_deferred'
    pm = PortfolioManager(db)
    done = T.execute_pending_v1(db, pm, _RM(), now=MON_1000, fetch_open=lambda s, t: {
        'session': '2026-10-26', 'price': 24900.0, 'source': 'yfinance'})
    assert done['filled'] == ['DAX'] and db.trades[0]['entry_price'] == 24900.0
    assert [a[0] for a in db.audits] == ['order_deferred', 'position_opened']


def test_chinese_indices_declared_with_akshare_codes_keep_shanghai_hours():
    """Défaut de la première version : sh000001 (SHANGHAI) et sh000300 (CSI300) passaient pour des actions américaines."""
    assert M.yf_symbol('sh000001') == '000001.SS' and M.yf_symbol('sz399001') == '399001.SZ'
    assert M.market_of('sh000300') == 'shanghai'
    w = M.decision_window('sh000001', 'equity_index', datetime(2026, 10, 27, 14, tzinfo=timezone.utc), '2026-10-27')
    assert not w['open'] and w['target_session'] == '2026-10-28'            # 22 h à Shanghai : séance close


def test_the_price_archive_asks_for_the_yfinance_symbol_of_chinese_indices():
    """Constat du 27/10 : chaque nuit, SH000001 et SH000300 étaient demandés au fournisseur et échouaient."""
    from Flask.modules.archive import prices
    found = prices.dynamic_assets({'SHANGHAI': {'tickers': ['sh000001'], 'class': 'equity_index'},
                                   'PBR': {'tickers': ['PBR'], 'class': 'stock', 'label': 'Petrobras'}}, ())
    assert [a.symbol for a in found] == ['PBR']                             # 000001.SS est déjà dans l'univers déclaré
