"""
A04 (audit du 14 octobre 2026 ; plan T2 du 15 octobre 2026) : cours datés en UTC, fraîcheur jugée à la séance du cours.

Un cours périmé (flux bloqué sur une ancienne séance, ou lecture trop vieille sans séance connue) ne sert ni à ouvrir,
ni à fermer, ni à évaluer. Une position sans cours frais garde son dernier marquage, signalé ; au-delà de la moitié des
positions périmées, la valeur du carnet n'est ni recalculée ni portée sur la courbe : une panne ne passe plus pour de la
stabilité.
"""

import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import quotes

WED = datetime(2026, 10, 14, 15, tzinfo=timezone.utc)        # mercredi
SAT = datetime(2026, 10, 17, 15, tzinfo=timezone.utc)
MON = datetime(2026, 10, 19, 8, tzinfo=timezone.utc)


# ── Horodatages ───────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def paris():
    old = os.environ.get('TZ')
    os.environ['TZ'] = 'Europe/Paris'
    time.tzset()
    yield
    if old is None:
        os.environ.pop('TZ', None)
    else:
        os.environ['TZ'] = old
    time.tzset()


def test_a_naive_timestamp_is_the_server_local_time_including_across_dst(paris):
    # cache_manager écrit datetime.now() sans fuseau : heure d'été (UTC+2) puis heure d'hiver (UTC+1)
    assert quotes.to_utc('2026-07-01T12:00:00') == datetime(2026, 7, 1, 10, tzinfo=timezone.utc)
    assert quotes.to_utc('2026-12-01T12:00:00') == datetime(2026, 12, 1, 11, tzinfo=timezone.utc)
    assert quotes.to_utc('2026-12-01T12:00:00+00:00') == datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    assert quotes.to_utc('2026-12-01T12:00:00Z') == datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    now = datetime(2026, 10, 25, 10, tzinfo=timezone.utc)                      # jour du passage à l'heure d'hiver
    assert quotes.age_s('2026-10-25T10:30:00', now) == 1800                      # 10 h 30 locale = 9 h 30 UTC
    assert quotes.to_utc('pas une date') is None and quotes.age_s(None, now) is None


# ── Séances ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_missing_sessions_count_weekdays_or_calendar_days_for_crypto():
    assert quotes.missing_sessions('2026-10-16', date(2026, 10, 19)) == 0        # vendredi → lundi : le week-end
    assert quotes.missing_sessions('2026-10-16', date(2026, 10, 20)) == 1        # lundi manquant (férié toléré)
    assert quotes.missing_sessions('2026-10-16', date(2026, 10, 21)) == 2        # flux bloqué
    assert quotes.missing_sessions('2026-10-15', date(2026, 10, 15)) == 0
    assert quotes.missing_sessions('2026-10-16', date(2026, 10, 15)) == 0        # séance asiatique déjà datée de demain
    assert quotes.missing_sessions('2026-10-16', date(2026, 10, 19), continuous=True) == 2
    assert quotes.missing_sessions('2026-01-02', date(2026, 10, 15)) > 100
    assert quotes.missing_sessions(None, date(2026, 10, 15)) is None


def test_a_quote_is_stale_by_its_session_or_without_one_by_the_age_of_its_reading():
    assert quotes.freshness('2026-10-13', WED - timedelta(minutes=5), WED)['stale'] is False
    stuck = quotes.freshness('2026-10-09', WED - timedelta(minutes=5), WED)       # lu à l'instant, séance du 9
    assert stuck == {'stale': True, 'missing_sessions': 2, 'age_s': 300}          # lundi et mardi manquent
    assert quotes.freshness('2026-10-16', SAT - timedelta(hours=40), SAT)['stale'] is False
    # Sans séance : 26 h en semaine, 74 h du samedi au lundi, 26 h toujours pour une crypto
    assert quotes.freshness(None, WED - timedelta(hours=27), WED)['stale'] is True
    assert quotes.freshness(None, MON - timedelta(hours=60), MON)['stale'] is False
    assert quotes.freshness(None, MON - timedelta(hours=60), MON, continuous=True)['stale'] is True
    assert quotes.freshness(None, None, WED)['stale'] is True
    assert quotes.is_continuous('crypto') and quotes.is_continuous(None, 'SOL-USD')
    assert not quotes.is_continuous('stock', 'XOM')


# ── Lecture des cours du Trade-Bot ────────────────────────────────────────────────────────────────────────────────────

class Redis:
    def __init__(self):
        self.kv, self.lists = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def setex(self, k, ttl, v):
        self.kv[k] = v

    def lpush(self, k, v):
        self.lists.setdefault(k, []).insert(0, v)

    def ltrim(self, k, a, b):
        self.lists[k] = self.lists.get(k, [])[a:b + 1]


def envelope(as_of, minutes_ago=5, now=None):
    now = now or datetime.now(timezone.utc)
    return json.dumps({'data': {'current_price': 100.0, 'as_of': as_of},
                       'cached_at': '2000-01-01T00:00:00',                     # ignoré : la date UTC prime
                       'cached_at_utc': (now - timedelta(minutes=minutes_ago)).isoformat()})


@pytest.fixture
def tasks():
    pytest.importorskip('celery')
    from Flask.tasks import tradebot_tasks
    return tradebot_tasks


def test_a_stuck_feed_is_served_as_stale_and_never_as_the_current_price(tasks, monkeypatch):
    from Flask.modules.tradebot import config
    rc = Redis()
    key = config.yf_cache_key(config.get_yfinance_redis_keys()['GOLD'][0])
    rc.kv[key] = envelope('2026-10-09', now=WED)
    q = tasks._get_price_quote('GOLD', rc, now=WED)
    assert q['source'] == 'live' and q['stale'] is True and q['missing_sessions'] == 2 and q['age_s'] == 300
    assert tasks._last_price_key('GOLD') not in rc.kv                         # un cours périmé n'est pas mémorisé
    rc.kv[key] = envelope('2026-10-13', now=WED)
    q = tasks._get_price_quote('GOLD', rc, now=WED)
    assert q['stale'] is False and q['as_of'] == '2026-10-13'
    assert json.loads(rc.kv[tasks._last_price_key('GOLD')])['as_of'] == '2026-10-13'
    monkeypatch.setattr(tasks, '_get_price_quote', lambda aid, rc: dict(q, stale=True))
    assert tasks._get_current_price('GOLD', rc) is None
    monkeypatch.setattr(tasks, '_get_price_quote', lambda aid, rc: dict(q, stale=False))
    assert tasks._get_current_price('GOLD', rc) == 100.0


def test_the_last_known_price_keeps_its_session_and_is_judged_by_it(tasks):
    rc = Redis()
    tasks.remember_price(rc, 'XOM', 101.5, '2026-10-16')
    tasks.remember_price(rc, 'XOM', 101.5)                                   # le scan, sans séance : même cours
    memo = json.loads(rc.kv[tasks._last_price_key('XOM')])
    assert memo['as_of'] == '2026-10-16' and memo['at'].endswith('+00:00')
    q = tasks._get_price_quote('XOM', rc, now=datetime.now(timezone.utc))
    assert q['source'] == 'last_known' and q['as_of'] == '2026-10-16'
    tasks.remember_price(rc, 'XOM', 99.0)                                     # autre cours : séance inconnue
    assert 'as_of' not in json.loads(rc.kv[tasks._last_price_key('XOM')])


def test_the_catalog_reads_the_utc_date_of_a_cache_envelope_first(paris):
    from Flask.lib.data_catalog import extract_age
    now = datetime.now(timezone.utc)
    env = {'cached_at': (now - timedelta(minutes=10)).astimezone().replace(tzinfo=None).isoformat(),
           'cached_at_utc': (now - timedelta(minutes=10)).isoformat()}
    assert extract_age(env, now.timestamp()) == pytest.approx(600, abs=2)


def test_the_v2_carry_accepts_a_naive_or_aware_date():
    from Flask.modules.tradebot.v2_inputs import carried_quote
    now = datetime.now(timezone.utc)
    memo = {'price': 10.0, 'change': 1.0, 'at': (now - timedelta(minutes=30)).isoformat()}
    assert carried_quote(None, memo, now)[1] == pytest.approx(1800, abs=2)
    naive = dict(memo, at=(now - timedelta(minutes=30)).astimezone().replace(tzinfo=None).isoformat())
    assert carried_quote(None, naive, now)[1] == pytest.approx(1800, abs=2)


# ── Marquage du carnet ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def book(tasks):
    from Flask.modules.tradebot import portfolio_manager as pm_mod
    from Flask.modules.tradebot.tests.test_costs import FakeDB

    class DB(FakeDB):
        def execute_update(self, sql, params=()):
            flat = ' '.join(sql.split())
            if flat.startswith('UPDATE tradebot_trades SET last_mark_price'):
                t = next(t for t in self.trades if t['id'] == params[1])
                t.update(last_mark_price=params[0], mark_stale=False)
                return
            if flat.startswith('UPDATE tradebot_trades SET mark_stale = TRUE'):
                next(t for t in self.trades if t['id'] == params[0])['mark_stale'] = True
                return
            return super().execute_update(sql, params)

    pm = pm_mod.PortfolioManager(DB(), book='v2')
    for aid, price in (('GOLD', 2400.0), ('XOM', 110.0), ('BTC', 60_000.0)):
        pm.open_position(aid, 'BUY', price, 1.0, 'medium', None, engine_version='v2.2')
    return pm


def quotes_for(fresh, stale=()):
    def get(aid, rc):
        if aid in fresh:
            return {'price': fresh[aid], 'stale': False, 'source': 'live'}
        if aid in stale:
            return {'price': 1.0, 'stale': True, 'source': 'live'}
        return None
    return get


def test_a_position_without_a_fresh_price_keeps_its_mark_flagged(tasks, book, monkeypatch):
    from Flask.modules.tradebot.portfolio_manager import equity_history_key, mark_status_key
    rc = Redis()
    monkeypatch.setattr(tasks, '_get_price_quote', quotes_for({'GOLD': 2500.0, 'XOM': 120.0}, stale={'BTC'}))
    out = book.mark_to_market(rc)
    assert out['marked'] == 2 and out['stale'] == ['BTC'] and out['excluded'] is False
    trades = {t['asset_id']: t for t in book.db.trades}
    assert trades['GOLD']['last_mark_price'] == 2500.0 and trades['BTC']['mark_stale'] is True
    assert 'last_mark_price' not in trades['BTC'] or trades['BTC']['last_mark_price'] != 1.0
    point = json.loads(rc.lists[equity_history_key('v2')][0])
    assert point['stale_positions'] == 1 and point['timestamp'].endswith('+00:00')
    status = json.loads(rc.kv[mark_status_key('v2')])
    assert status['stale_share'] == pytest.approx(1 / 3, abs=1e-3) and not status['excluded']


def test_beyond_half_stale_the_book_value_is_neither_recomputed_nor_drawn(tasks, book, monkeypatch):
    from Flask.modules.tradebot.portfolio_manager import equity_history_key, mark_status_key
    rc = Redis()
    before = book.get_state()['total_value']
    monkeypatch.setattr(tasks, '_get_price_quote', quotes_for({'GOLD': 9_999.0}, stale={'XOM'}))   # BTC : aucun cours
    out = book.mark_to_market(rc)
    assert out['excluded'] is True and out['stale'] == ['BTC', 'XOM'] and out['total_value'] == before
    assert book.get_state()['total_value'] == before and equity_history_key('v2') not in rc.lists
    assert json.loads(rc.kv[mark_status_key('v2')])['excluded'] is True
    assert quotes.mark_summary(2, ['A'], WED)['excluded'] is False                 # exactement la moitié : compté


def test_a_v2_decision_never_opens_nor_takes_a_reference_on_a_stale_price(tasks, monkeypatch):
    from Flask.modules.tradebot import engine_v2, v2_inputs
    from Flask.modules.tradebot.tests.test_costs import FakeDB
    from Flask.modules.tradebot.tests.test_engine_v22 import TABLES, _Redis, _omega
    from Flask.tasks import tradebot_v2_tasks

    class DB(FakeDB):
        def execute_update(self, sql, params=()):
            if ' '.join(sql.split()).startswith('INSERT INTO tradebot_audit_log'):
                return
            return super().execute_update(sql, params)

    strong = TABLES + [_omega(0.8)]
    conv = engine_v2.conviction(strong, 'directed')
    conv.update(raw=conv['conviction'], half_life_h=84.0)
    rc = _Redis()
    rc.kv[v2_inputs.V2_EVAL_KEY.format('GOLD')] = json.dumps({
        'contributions': strong, 'conviction': conv, 'layer': 'medium', 'coherence': 0.9, 'ignorance': 0.0,
        'rhythm': {'h': 16, 'sigma': 0.01, 'ret': 0.05, 'sessions': 16, 'crypto': False, 'off': None}})
    recorded = []
    monkeypatch.setattr(tasks, '_get_price_quote', lambda aid, rc: {
        'price': 100.0, 'age_s': 120, 'source': 'live', 'as_of': '2026-10-09', 'stale': True, 'missing_sessions': 3})
    monkeypatch.setattr(tasks, '_insert_returning_id', lambda db, sql, params: recorded.append(params) or 1)
    db = DB()
    out = tradebot_v2_tasks.decide_and_record(db, rc, 'GOLD', {'tension': 40.0}, 'v2', now=WED)   # séance en cours
    assert out['action'] == 'BUY' and out['executed'] is None and db.trades == []
    params = recorded[0]
    assert params[11] is None and params[12] is None                          # ni prix de référence ni âge
    evidence = json.loads(params[-1])
    assert evidence['quote'] == {'source': 'live', 'as_of': '2026-10-09', 'age_s': 120, 'stale': True,
                                 'missing_sessions': 3}
