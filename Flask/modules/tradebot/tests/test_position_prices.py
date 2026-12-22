"""
Cours des positions et cours du CSI300 (audit du Trade-Bot du 28/11/2026, addendum 120 ; décisions de l'auteur du
28/11/2026).

1. Un cours d'une séance antérieure à l'ouverture d'une position ne déplace ni ne déclenche son stop, dans les deux
   moteurs. Cas réels : NVDA (v2, 23/11) ouverte à 167,04 au cours d'ouverture, gérée une minute après sur la clôture
   du vendredi (125,53) tenue pour fraîche : le stop suiveur est descendu à 139,00177 (relevé en base) et la position a
   été fermée une heure après ; AMAT (v1, 05/11) ouverte à 347,595, fermée 1,4 s après sur un faux stop de perte à la
   clôture précédente (369,40).
2. Le CSI300 (sh000300), sans cours yFinance du 17/10 au 28/11/2026, est lu dans le relevé AkShare que range le module
   économique ; sa séance se déduit de l'heure du relevé (le champ « date » d'AkShare est le jour du relevé).
3. Une recherche validée peut être écartée : elle sort de l'univers du Trade-Bot et reste suivie par l'Investo-Meter
   (SFRX).

4. Place ouverte, une position ne prend qu'un cours de la séance en cours (addendum 140, décision de l'auteur du
   05/12/2026). Cas réel : AMAT (v1), vente ouverte le 01/12, fermée à l'horizon le 04/12 à 16:13 CET à 344,08, la
   clôture du 03/12, alors que la séance avait ouvert à 325,08 ; onze sorties sur quarante-neuf faites place ouverte
   depuis le 14/10 (commande A5).

Les tests marqués « avant » échouent sur l'ancien code. Les doublures (Redis, base, carnet, horloge) prouvent la
logique, pas les cours du serveur : les commandes de contrôle des addenda 120 et 140 les vérifient.
"""

import json
from datetime import date, datetime, timezone

import pytest

from Flask.modules.tradebot import market_hours, pending_orders

pytest.importorskip('celery')
from Flask.tasks import tradebot_tasks, tradebot_v2_tasks  # noqa: E402

@pytest.fixture(autouse=True)
def static_universe(monkeypatch):
    """L'univers statique du Trade-Bot (TRACKED_ASSETS) : pas de registre Redis à interroger."""
    from Flask.modules.tradebot import config
    monkeypatch.setattr(config, '_load_registry', lambda: None)


MON_OPEN = datetime(2026, 11, 23, 14, 31, 4, tzinfo=timezone.utc)      # NVDA ouverte au cours d'ouverture du lundi
MON_LATER = datetime(2026, 11, 23, 14, 32, tzinfo=timezone.utc)
FRIDAY_CLOSE = {'price': 125.53, 'age_s': 60, 'source': 'live', 'as_of': '2026-11-21', 'stale': False,
                'missing_sessions': 0}
MONDAY_PRICE = {'price': 169.21, 'age_s': 60, 'source': 'live', 'as_of': '2026-11-23', 'stale': False,
                'missing_sessions': 0}


def nvda_trade():
    return {'id': 141, 'asset_id': 'NVDA', 'action': 'SELL', 'entry_price': 167.04, 'stop_price': 180.51176874465943,
            'risk_per_unit': 13.471775, 'layer': 'fast', 'horizon_days': 365, 'horizon_base_days': 365,
            'opened_at': MON_OPEN}


# ── 1. Un cours d'avant l'ouverture ne touche pas aux stops ─────────────────────────────────────────────────────────

def test_a_quote_of_an_earlier_session_is_not_a_price_for_the_position(monkeypatch):            # avant : absent
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(FRIDAY_CLOSE))
    assert tradebot_tasks.position_price(nvda_trade(), rc=None, now=MON_LATER) is None
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(MONDAY_PRICE))
    assert tradebot_tasks.position_price(nvda_trade(), rc=None, now=MON_LATER) == 169.21


def test_a_quote_of_the_previous_session_serves_a_position_opened_before_it_while_its_market_is_closed(monkeypatch):
    # Réécrit le 05/12/2026 (addendum 140). La version de l'addendum 120 demandait la clôture du vendredi le lundi à
    # 9 h 32 à New York, place ouverte : c'est le défaut corrigé. Place fermée, la clôture de la veille est le cours.
    trade = dict(nvda_trade(), opened_at=datetime(2026, 11, 20, 15, tzinfo=timezone.utc))        # jeudi
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(FRIDAY_CLOSE))
    monday_8am = datetime(2026, 11, 23, 13, tzinfo=timezone.utc)                                 # 8 h à New York
    assert tradebot_tasks.position_price(trade, rc=None, now=monday_8am) == 125.53
    assert tradebot_tasks.position_price(trade, rc=None, now=MON_LATER) is None                  # place ouverte


def test_without_a_known_session_the_reading_time_is_compared_to_the_opening():
    trade = dict(nvda_trade(), asset_id='UNKNOWN^IDX')
    old = {'price': 1.0, 'age_s': 3600, 'as_of': None}
    assert tradebot_tasks.quote_predates_position(trade, old, now=MON_LATER) is True
    assert tradebot_tasks.quote_predates_position(trade, dict(old, age_s=30), now=MON_LATER) is False


class _Book:
    """Carnet doublure : positions ouvertes, fermetures et stops mis à jour."""
    def __init__(self, trades):
        self.trades, self.closed, self.stops = trades, [], []

    def get_open_positions(self):
        return [dict(t) for t in self.trades]

    def close_position(self, trade_id, price, reason):
        self.closed.append((trade_id, price, reason))

    def update_stop(self, trade_id, stop, horizon=None):
        self.stops.append((trade_id, stop))

    def mark_to_market(self, rc):
        return {}


class _Db:
    def __init__(self):
        self.updates = []

    def execute_update(self, sql, params=None):
        self.updates.append(params)


def test_the_v2_engine_does_not_trail_its_stop_on_the_friday_close(monkeypatch):               # réel ; avant : 139,00
    book = _Book([nvda_trade()])
    import Flask.modules.tradebot.portfolio_manager as pmod
    import Flask.modules.tradebot.risk_manager as rmod
    import Flask.modules.tradebot.v2_inputs as v2in
    monkeypatch.setattr(pmod, 'PortfolioManager', lambda db, b: book)
    monkeypatch.setattr(rmod.RiskManager, 'check_circuit_breaker', lambda self: False)
    monkeypatch.setattr(tradebot_v2_tasks, 'execute_pending', lambda db, b: {})
    monkeypatch.setattr(v2in, 'load_convictions', lambda rc: {'NVDA': -0.3459})
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(FRIDAY_CLOSE))
    tradebot_v2_tasks.manage_positions(_Db(), rc=None, book='v2')
    assert book.stops == [] and book.closed == []                     # avant : stop suiveur à 139,00177
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(MONDAY_PRICE))
    tradebot_v2_tasks.manage_positions(_Db(), rc=None, book='v2')
    assert book.closed == []                                          # 169,21 < stop initial 180,51 : la vente tient


def test_the_v1_engine_does_not_stop_out_on_the_previous_close(monkeypatch):                   # réel ; avant : absent
    from Flask.modules.tradebot.risk_manager import RiskManager
    amat = {'id': 77, 'asset_id': 'AMAT', 'action': 'SELL', 'entry_price': 347.595, 'layer': 'medium',
            'opened_at': datetime(2026, 11, 5, 14, 52, 26, tzinfo=timezone.utc)}
    book, db = _Book([amat]), _Db()
    rm = RiskManager(book, drivers={}, profile=None)
    # Heure réelle de la sortie (05/11, 9 h 52 à New York) : la règle de l'addendum 140 dépend de l'heure
    monkeypatch.setattr(tradebot_tasks, '_utcnow', lambda: datetime(2026, 11, 5, 14, 52, 28, tzinfo=timezone.utc),
                        raising=False)
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {
        'price': 369.4, 'age_s': 60, 'source': 'live', 'as_of': '2026-11-04', 'stale': False})
    assert tradebot_tasks.close_v1_positions(db, book, rm, rc=None) == 0 and book.closed == []
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {
        'price': 369.4, 'age_s': 60, 'source': 'live', 'as_of': '2026-11-05', 'stale': False})
    assert tradebot_tasks.close_v1_positions(db, book, rm, rc=None) == 1       # un vrai cours du jour : le stop joue
    assert book.closed[0][2] == 'stop_loss' and db.updates


# ── 4. Place ouverte, un cours de la séance en cours (addendum 140) ──────────────────────────────────────────────────

AMAT_OPENED = datetime(2026, 12, 1, 14, 43, tzinfo=timezone.utc)          # vente v1 ouverte le 01/12 à 15:43 CET
AMAT_EXIT = datetime(2026, 12, 4, 15, 13, tzinfo=timezone.utc)            # 04/12, 16:13 CET : place ouverte
THURSDAY_CLOSE = {'price': 344.08, 'age_s': 60, 'source': 'live', 'as_of': '2026-12-03', 'stale': False,
                  'missing_sessions': 0}
FRIDAY_PRICE = {'price': 330.0, 'age_s': 60, 'source': 'live', 'as_of': '2026-12-04', 'stale': False,
                'missing_sessions': 0}


def amat_trade(**extra):
    return dict({'id': 90, 'asset_id': 'AMAT', 'action': 'SELL', 'entry_price': 339.65, 'layer': 'medium',
                 'opened_at': AMAT_OPENED}, **extra)


def test_once_its_market_is_open_a_position_waits_for_a_quote_of_the_session(monkeypatch):     # réel ; avant : 344,08
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(THURSDAY_CLOSE))
    assert tradebot_tasks.position_price(amat_trade(), rc=None, now=AMAT_EXIT) is None
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(FRIDAY_PRICE))
    assert tradebot_tasks.position_price(amat_trade(), rc=None, now=AMAT_EXIT) == 330.0


def test_without_a_quote_session_the_reading_time_is_compared_to_the_session_opening():
    trade = amat_trade()
    before_open = {'price': 344.08, 'age_s': 3600, 'as_of': None}         # relevé à 15:13 CET, avant l'ouverture
    assert tradebot_tasks.quote_before_current_session(trade, before_open, now=AMAT_EXIT) is True
    assert tradebot_tasks.quote_before_current_session(trade, dict(before_open, age_s=600), now=AMAT_EXIT) is False


def test_markets_quoted_around_the_clock_keep_the_freshness_rule():
    gold = {'id': 1, 'asset_id': 'GOLD', 'action': 'BUY', 'opened_at': AMAT_OPENED}             # contrat à terme (CME)
    yesterday = {'price': 2650.0, 'age_s': 60, 'as_of': '2026-12-03', 'stale': False}
    assert tradebot_tasks.quote_before_current_session(gold, yesterday, now=AMAT_EXIT) is False


class _ScenarioClock(datetime):
    """L'heure du scénario (AMAT_EXIT) pour `risk_manager`, qui lit `datetime.now()` : son horizon de 7 jours (couche
    « medium ») se compte depuis l'ouverture du 01/12, pas depuis le jour où la suite tourne. Sans elle, le test
    échouait depuis le 08/12 (horizon dépassé à l'heure réelle, clôture `horizon_expiry` quel que soit le cours)."""

    @classmethod
    def now(cls, tz=None):
        return AMAT_EXIT if tz is None else AMAT_EXIT.astimezone(tz)


def test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open(monkeypatch):  # avant : fermée
    from Flask.modules.tradebot import risk_manager
    from Flask.modules.tradebot.risk_manager import RiskManager
    book, db = _Book([amat_trade()]), _Db()
    rm = RiskManager(book, drivers={}, profile=None)
    monkeypatch.setattr(tradebot_tasks, '_utcnow', lambda: AMAT_EXIT, raising=False)
    monkeypatch.setattr(risk_manager, 'datetime', _ScenarioClock)        # même heure que le reste du scénario
    # Clôture de la veille à 360 : −6 % pour la vente, au-delà du stop de 5 % ; le cours du jour est à 330
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(THURSDAY_CLOSE, price=360.0))
    assert tradebot_tasks.close_v1_positions(db, book, rm, rc=None) == 0 and book.closed == []
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(FRIDAY_PRICE))
    assert tradebot_tasks.close_v1_positions(db, book, rm, rc=None) == 0 and book.closed == []  # 330 : la vente tient


def test_the_v2_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open(monkeypatch):  # avant : fermée
    book = _Book([amat_trade(stop_price=350.0, risk_per_unit=10.35, layer='fast', horizon_days=365,
                             horizon_base_days=365)])
    import Flask.modules.tradebot.portfolio_manager as pmod
    import Flask.modules.tradebot.risk_manager as rmod
    import Flask.modules.tradebot.v2_inputs as v2in
    monkeypatch.setattr(pmod, 'PortfolioManager', lambda db, b: book)
    monkeypatch.setattr(rmod.RiskManager, 'check_circuit_breaker', lambda self: False)
    monkeypatch.setattr(tradebot_v2_tasks, 'execute_pending', lambda db, b: {})
    monkeypatch.setattr(v2in, 'load_convictions', lambda rc: {'AMAT': -0.35})
    monkeypatch.setattr(tradebot_tasks, '_utcnow', lambda: AMAT_EXIT, raising=False)
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: dict(THURSDAY_CLOSE, price=360.0))
    tradebot_v2_tasks.manage_positions(_Db(), rc=None, book='v2')
    assert book.closed == []                                          # avant : stop à 350 franchi par la clôture d'hier


# ── 2. Le CSI300 par AkShare ─────────────────────────────────────────────────────────────────────────────────────────

class _Redis:
    def __init__(self, kv=None):
        self.kv = dict(kv or {})

    def get(self, k):
        return self.kv.get(k)

    def setex(self, k, ttl, v):
        self.kv[k] = v


def akshare_relay(timestamp, price=4063.06, opening=3909.0768):
    """Relevé réel du 28/11/2026 (commande de contrôle), horodaté en UTC pour le test."""
    return json.dumps({'success': True, 'data': {
        'success': True, 'timestamp': timestamp, 'source': 'AKShare',
        'indices': {'sh000300': {'success': True, 'symbol': 'sh000300', 'name': 'CSI 300', 'current_price': price,
                                 'open': opening, 'date': '2026-11-28', 'timestamp': timestamp}}}})


SAT = datetime(2026, 11, 28, 4, 30, tzinfo=timezone.utc)


def test_the_csi300_is_priced_from_the_akshare_relay_of_the_economic_module():                 # réel ; avant : None
    rc = _Redis({tradebot_tasks.AKSHARE_INDICES_KEY: akshare_relay('2026-11-28T03:01:09+00:00')})
    quote = tradebot_tasks._get_price_quote('CSI300', rc, now=SAT)
    assert quote['price'] == 4063.06 and quote['source'] == 'akshare'
    assert quote['as_of'] == '2026-11-27'                 # la séance du vendredi, pas le jour du relevé (samedi)
    assert quote['stale'] is False


def test_a_csi300_relay_of_an_old_session_is_stale():
    rc = _Redis({tradebot_tasks.AKSHARE_INDICES_KEY: akshare_relay('2026-11-23T03:01:09+00:00')})
    assert tradebot_tasks._get_price_quote('CSI300', rc, now=SAT)['stale'] is True


def test_an_index_priced_by_yfinance_does_not_read_akshare():
    rc = _Redis({tradebot_tasks.AKSHARE_INDICES_KEY: akshare_relay('2026-11-28T03:01:09+00:00')})
    assert tradebot_tasks._akshare_quote('NIKKEI', rc, SAT) is None


def test_the_last_session_of_shanghai_follows_its_calendar():
    assert market_hours.last_session_date('shanghai', SAT) == date(2026, 11, 27)                 # samedi → vendredi
    assert market_hours.last_session_date('shanghai', datetime(2026, 11, 30, 1, tzinfo=timezone.utc)) \
        == date(2026, 11, 27)                                                                    # lundi 9 h, avant 9 h 30
    assert market_hours.last_session_date('shanghai', datetime(2026, 11, 30, 2, tzinfo=timezone.utc)) \
        == date(2026, 11, 30)


def test_a_deferred_csi300_order_opens_at_the_akshare_opening_of_its_session_only():
    rc = _Redis({'flux:prices:ak:main_indices': akshare_relay('2026-11-27T03:01:09+00:00')})
    assert pending_orders.open_from_akshare('000300.SS', date(2026, 11, 27), rc) == (date(2026, 11, 27), 3909.0768)
    assert pending_orders.open_from_akshare('000300.SS', date(2026, 11, 26), rc) is None        # pas sa séance
    assert pending_orders.open_from_akshare('NVDA', date(2026, 11, 27), rc) is None


# ── 3. Une validation révoquée (SFRX) ────────────────────────────────────────────────────────────────────────────────

class _RegistryRedis:
    def __init__(self):
        self.z = {'SFRX': 1.0}
        self.h = {'economic:ticker_meta:SFRX': {'source': 'validated', 'first_source': 'investo_search',
                                                'validated_at': '2026-10-24T07:06:00'}}

    def zscore(self, key, member):
        return self.z.get(member)

    def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def hset(self, key, mapping=None):
        self.h.setdefault(key, {}).update(mapping or {})


def test_a_validated_search_can_be_rejected_and_leaves_the_bot_universe(monkeypatch):          # avant : refus
    from Flask.modules.economic.services import ticker_registry
    r = _RegistryRedis()
    monkeypatch.setattr(ticker_registry, '_redis', lambda: r)
    result = ticker_registry.reject_candidate('sfrx', author='admin', note='chasse aux épaves, 0,0026 $')
    assert result['success'] is True and result['revoked'] is True
    meta = r.h['economic:ticker_meta:SFRX']
    assert meta['source'] == 'investo_search' and meta['candidate_status'] == 'rejected'
    assert meta['source'] not in ticker_registry.BOT_SOURCES      # le Trade-Bot ne le lit plus
    assert 'SFRX' in r.z                                          # l'Investo-Meter le suit toujours


def test_a_second_rejection_keeps_the_date_author_and_note_of_the_first(monkeypatch):
    # Relevé du 29/11/2026 : la commande de retrait de SFRX, relancée, a réécrit la date du rejet du 28/11 (add. 121)
    from datetime import datetime
    from Flask.modules.economic.services import ticker_registry
    r = _RegistryRedis()
    monkeypatch.setattr(ticker_registry, '_redis', lambda: r)
    first = ticker_registry.reject_candidate('SFRX', author='auteur', note='chasse aux épaves',
                                             now=datetime(2026, 11, 28, 7, 26, 42))
    second = ticker_registry.reject_candidate('SFRX', author='autre', note='relance',
                                              now=datetime(2026, 11, 29, 11, 18, 38))
    meta = r.h['economic:ticker_meta:SFRX']
    assert (meta['rejected_at'], meta['rejected_by'], meta['rejection_note']) == (
        '2026-11-28T07:26:42', 'auteur', 'chasse aux épaves')
    assert meta['validation_revoked_at'] == '2026-11-28T07:26:42'
    assert first['revoked'] is True
    assert second['success'] is True and second.get('already_rejected') is True


def test_a_bot_source_cannot_be_rejected_as_a_search(monkeypatch):
    from Flask.modules.economic.services import ticker_registry
    r = _RegistryRedis()
    r.h['economic:ticker_meta:SFRX'] = {'source': 'seed'}
    monkeypatch.setattr(ticker_registry, '_redis', lambda: r)
    assert ticker_registry.reject_candidate('SFRX')['success'] is False
