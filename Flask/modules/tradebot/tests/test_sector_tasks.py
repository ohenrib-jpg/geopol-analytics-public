"""
Tâche du livre « secteurs » (`Flask/tasks/tradebot_sector_tasks.py`) : un pas complet sur des doublures (base, Redis,
cours, publication d'OMEGA). Prouve le branchement (lectures, état, journal `shadow_sector_*`, courbe de valeur, verrou,
place fermée), pas les cours ni les appréciations du serveur. Trois tests de correction échouent sur la version
d'avant : la couverture hors du cache des cours (`a9d212c`), le marquage à une clôture antérieure à l'exécution
(addendum 137), et ACWI absent de la requête horaire du cache (addendum 139).
"""

import json
import math
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.tasks import tradebot_sector_tasks as T

TRACKED = {**{a: {'class': 'stock', 'sector': 'defense', 'tickers': [a]} for a in ('D1', 'D2', 'D3')},
           **{a: {'class': 'stock', 'sector': 'semi', 'tickers': [a]} for a in ('S1', 'S2', 'S3')}}
THURSDAY = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)        # 10:00 à New York : place ouverte
SATURDAY = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)


class _Redis:
    def __init__(self, directions):
        self.kv, self.lists = {'omega:directions': json.dumps(directions)}, {}

    def get(self, key):
        return self.kv.get(key)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    def delete(self, key):
        self.kv.pop(key, None)

    def lpush(self, key, value):
        self.lists.setdefault(key, []).insert(0, value)

    def ltrim(self, key, start, end):
        self.lists[key] = self.lists.get(key, [])[start:end + 1]


class _DB:
    def __init__(self):
        self.state, self.audit = None, []

    def execute_query(self, sql, params=None):
        return [{'state': json.dumps(self.state)}] if 'tradebot_sector_book' in sql and self.state else []

    def execute_update(self, sql, params=None):
        if 'INSERT INTO tradebot_sector_book' in sql:
            self.state = json.loads(params[0])
        elif 'INSERT INTO tradebot_audit_log' in sql:
            self.audit.append((params[0], params[1], json.loads(params[3])))


def _directions(now, defense=0.5, semi=0.5):
    def entry(direction, score):
        e = {'direction': direction, 'score': score, 'coherence': 1.0, 'layer': 'fast'}
        return dict(e, intelligence=dict(e))
    assets = {a: entry('up', defense) for a in ('D1', 'D2', 'D3')}
    assets.update({a: entry('down', semi) for a in ('S1', 'S2', 'S3')})
    return {'computed_at': now.replace(tzinfo=None).isoformat(), 'assets': assets}


@pytest.fixture
def quotes(monkeypatch):
    def fake(asset, rc, now=None):
        return {'price': 100.0, 'stale': False, 'as_of': '2026-12-03', 'age_s': 60}
    monkeypatch.setattr('Flask.tasks.tradebot_tasks._get_price_quote', fake)


def test_a_full_step_rotates_trades_records_and_releases_its_lock(quotes):
    db, rc = _DB(), _Redis(_directions(THURSDAY))
    out = T.step(db, rc, now=THURSDAY, tracked=TRACKED, store=MemoryArchiveStore())
    assert out['omega_ok'] and out['events'][0] == 'sector_rotation' and out['events'].count('sector_trade') == 6
    assert len(db.state['positions']) == 6 and db.state['last_rotation'] == '2026-12-03'
    kinds = [k for k, _, _ in db.audit]
    assert kinds[0] == 'shadow_sector_rotation' and kinds.count('shadow_sector_trade') == 6
    assert all(detail['book'] == 'sectors' for _, _, detail in db.audit)
    assert len(rc.lists['tradebot:portfolio:sectors:equity_history']) == 1
    assert T.LOCK_KEY not in rc.kv


def test_a_step_already_running_is_not_doubled(quotes):
    db, rc = _DB(), _Redis(_directions(THURSDAY))
    rc.set(T.LOCK_KEY, 'en cours')
    assert T.step(db, rc, now=THURSDAY, tracked=TRACKED, store=MemoryArchiveStore())['skipped']
    assert db.state is None


def test_a_stale_publication_decides_nothing(quotes):
    db, rc = _DB(), _Redis(_directions(THURSDAY - timedelta(hours=2)))   # au-delà de 40 minutes
    out = T.step(db, rc, now=THURSDAY, tracked=TRACKED, store=MemoryArchiveStore())
    assert not out['omega_ok'] and out['events'] == [] and db.state['positions'] == {}


def test_on_a_saturday_orders_wait_for_monday_opening(quotes):
    db, rc = _DB(), _Redis(_directions(SATURDAY))
    out = T.step(db, rc, now=SATURDAY, tracked=TRACKED, store=MemoryArchiveStore())
    assert out['events'].count('sector_deferred') == 6 and db.state['positions'] == {}
    order = db.state['pending']['D1']
    assert order['session'] == '2026-12-07' and order['after'].startswith('2026-12-07T14:30')


def test_the_world_hedge_outside_the_quote_cache_is_filled_at_the_opening_and_marked_at_its_archived_close(monkeypatch):
    # ACWI n'est pas un actif suivi : sans cours au cache, il s'exécute à l'ouverture suivante (archive) et se réévalue
    # à sa dernière clôture archivée. Sans ce secours, la couverture resterait figée à son prix d'exécution.
    def fake(asset, rc, now=None):
        return None if asset == 'ACWI' else {'price': 100.0, 'stale': False, 'as_of': now.date().isoformat()}
    monkeypatch.setattr('Flask.tasks.tradebot_tasks._get_price_quote', fake)
    store = MemoryArchiveStore()
    store.upsert_many([Row('prices:yfinance', 'ACWI', datetime(2026, 12, d, tzinfo=timezone.utc), 'day',
                           {'open': o, 'close': c}) for d, o, c in ((3, 99.0, 100.0), (4, 101.0, 102.0))])
    db = _DB()
    # Jeudi : défense +0,5, semi-conducteurs −0,1 : exposition nette +0,4, couverte par une vente d'ACWI
    T.step(db, _Redis(_directions(THURSDAY, semi=0.1)), now=THURSDAY, tracked=TRACKED, store=store)
    assert 'ACWI' not in db.state['positions'] and db.state['pending']['ACWI']['session'] == '2026-12-04'
    friday = datetime(2026, 12, 4, 21, 30, tzinfo=timezone.utc)
    T.step(db, _Redis(_directions(friday, semi=0.1)), now=friday, tracked=TRACKED, store=store)
    hedge = db.state['positions']['ACWI']
    assert hedge['price'] == 101.0 and hedge['value'] < 0                       # ouverture du vendredi
    monday = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    value = hedge['value']
    T.step(db, _Redis(_directions(monday, semi=0.1)), now=monday, tracked=TRACKED, store=store)
    assert db.state['positions']['ACWI']['price'] == 102.0                      # clôture archivée du vendredi
    assert db.state['positions']['ACWI']['value'] == pytest.approx(value * 102.0 / 101.0)


def test_the_world_hedge_filled_at_the_opening_is_not_marked_back_to_the_close_archived_the_night_before(monkeypatch):
    # Comme en production : l'archive n'écrit la clôture d'une séance que la nuit suivante (00:50 UTC) ; l'ouverture du
    # jour vient de la barre quotidienne yFinance. Le vendredi après l'exécution, la dernière clôture archivée est celle
    # du jeudi : l'ancien code y réévaluait la couverture, exécutée au cours du vendredi.
    def fake(asset, rc, now=None):
        return None if asset == 'ACWI' else {'price': 100.0, 'stale': False, 'as_of': now.date().isoformat()}
    monkeypatch.setattr('Flask.tasks.tradebot_tasks._get_price_quote', fake)
    monkeypatch.setattr('Flask.modules.tradebot.pending_orders.open_from_yfinance',
                        lambda symbol, target: (date(2026, 12, 4), 101.0) if symbol == 'ACWI' else None)
    store = MemoryArchiveStore()

    def archive(day, close):
        store.upsert_many([Row('prices:yfinance', 'ACWI', datetime(2026, 12, day, tzinfo=timezone.utc), 'day',
                               {'open': close - 1.0, 'close': close})])
    archive(2, 99.0)
    db = _DB()
    T.step(db, _Redis(_directions(THURSDAY, semi=0.1)), now=THURSDAY, tracked=TRACKED, store=store)
    assert db.state['pending']['ACWI']['session'] == '2026-12-04'
    archive(3, 100.0)                                                           # nuit de jeudi à vendredi
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    T.step(db, _Redis(_directions(friday, semi=0.1)), now=friday, tracked=TRACKED, store=store)
    value = db.state['positions']['ACWI']['value']
    assert db.state['positions']['ACWI']['price'] == 101.0 and value < 0        # ouverture du vendredi (yFinance)
    later = friday + timedelta(minutes=30)
    T.step(db, _Redis(_directions(later, semi=0.1)), now=later, tracked=TRACKED, store=store)
    assert db.state['positions']['ACWI']['price'] == 101.0                      # pas la clôture du jeudi (100)
    archive(4, 102.0)                                                           # nuit de vendredi à samedi
    monday = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    T.step(db, _Redis(_directions(monday, semi=0.1)), now=monday, tracked=TRACKED, store=store)
    assert db.state['positions']['ACWI']['price'] == 102.0                      # clôture archivée du vendredi
    assert db.state['positions']['ACWI']['value'] == pytest.approx(value * 102.0 / 101.0)


def test_the_hourly_price_batch_asks_for_the_world_hedge(monkeypatch):
    # ACWI n'est pas dans le registre : sans la requête horaire groupée du cache des cours, il n'a aucun cours pendant
    # la séance et ne se réévalue qu'à sa clôture archivée, la nuit (addendum 139). Doublure du connecteur : prouve la
    # liste demandée, rien de la réponse de Yahoo.
    import contextlib
    from Flask.tasks import scheduled_tasks as S
    asked = {}

    class Connector:
        def batch_fetch_prices(self, **kwargs):
            asked.update(kwargs)
            return {}

    class App:
        config = {'yfinance_connector': Connector()}

        def app_context(self):
            return contextlib.nullcontext()

    monkeypatch.setattr(S, '_get_app', lambda: App())
    monkeypatch.setattr(S, 'redis_conn', lambda: None)
    assert S.batch_refresh_yfinance()['success']
    assert 'ACWI' in asked['extra_symbols']
    assert {'SOXX', 'ITA', 'LMT', 'DX-Y.NYB'} <= set(asked['extra_symbols'])     # la liste de l'Investo-Meter reste


def test_the_world_hedge_quoted_in_the_cache_trades_and_is_marked_during_the_session(monkeypatch):
    prices = {'ACWI': 100.0}

    def fake(asset, rc, now=None):
        return {'price': prices.get(asset, 100.0), 'stale': False, 'as_of': now.date().isoformat()}
    monkeypatch.setattr('Flask.tasks.tradebot_tasks._get_price_quote', fake)
    db = _DB()
    T.step(db, _Redis(_directions(THURSDAY, semi=0.1)), now=THURSDAY, tracked=TRACKED, store=MemoryArchiveStore())
    hedge = db.state['positions']['ACWI']
    assert 'ACWI' not in db.state['pending'] and hedge['price'] == 100.0 and hedge['value'] < 0   # au cours du moment
    prices['ACWI'] = 101.0
    later = THURSDAY + timedelta(minutes=30)
    T.step(db, _Redis(_directions(later, semi=0.1)), now=later, tracked=TRACKED, store=MemoryArchiveStore())
    assert db.state['positions']['ACWI']['price'] == 101.0                       # réévalué pendant la séance


def test_basket_parts_follow_the_archived_volatility_and_a_us_quote_under_one_dollar_pays_more(monkeypatch):
    # Corrections de S1 et S5 du 03/12/2026, sur la tâche : σ lue dans l'archive (61 clôtures aux rendements
    # logarithmiques alternés ±r donnent σ robuste = 1,4826 × r), poids égal pour un panier sans archive, 100 points de
    # base pour S1 coté 0,50 $ à New York.
    def fake(asset, rc, now=None):
        return {'price': 0.5 if asset == 'S1' else 100.0, 'stale': False, 'as_of': now.date().isoformat()}
    monkeypatch.setattr('Flask.tasks.tradebot_tasks._get_price_quote', fake)
    store = MemoryArchiveStore()
    for asset, r in (('D1', 0.01), ('D2', 0.02), ('D3', 0.04)):
        price, rows = 100.0, []
        for k in range(61):
            price *= math.exp(r if k % 2 else -r)
            rows.append(Row('prices:yfinance', asset, THURSDAY - timedelta(days=61 - k), 'day', {'close': price}))
        store.upsert_many(rows)
    db = _DB()
    out = T.step(db, _Redis(_directions(THURSDAY)), now=THURSDAY, tracked=TRACKED, store=store)
    assert out['events'][0] == 'sector_rotation'
    pos = db.state['positions']
    assert pos['D1']['value'] == pytest.approx(50_000.0 * 4 / 7, rel=1e-6)
    assert pos['D2']['value'] == pytest.approx(50_000.0 * 2 / 7, rel=1e-6)
    assert pos['S1']['value'] == pytest.approx(pos['S2']['value'])
    cost = {asset: detail['cost'] for kind, asset, detail in db.audit if kind == 'shadow_sector_trade'}
    assert cost['S1'] == pytest.approx(50_000.0 / 3 * 0.01, abs=1e-3)
    assert cost['S2'] == pytest.approx(50_000.0 / 3 * 15 / 1e4, abs=1e-3)
    rotation = next(d for k, _, d in db.audit if k == 'shadow_sector_rotation')
    assert rotation['baskets'] == {'defense': 'inverse_volatility', 'semi': 'equal'}
