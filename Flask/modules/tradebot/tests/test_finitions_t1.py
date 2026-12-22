"""
Finitions du Trade-Bot (plan du 15 octobre 2026, PR T1).

F-1 : une recherche de l'Investo-Meter passe 7 jours en quarantaine, invisible du Trade-Bot, puis devient candidate si
elle a un prix et une classification ; elle n'entre dans l'univers du bot que validée par le super-administrateur
(arbitrage du 15/10/2026, qui garde la règle du 14/10 : jamais d'inscription anonyme dans le bot). Une découverte du bot
la reprend à son compte avec sa propre chaîne causale.
Capital : réglable (TRADEBOT_CAPITAL), mémorisé par chaque carnet à sa création.
Découverte « récit émergent » : Facteur Z sectoriel (lecteur unique) au lieu du Facteur Z social global.
Cache v2 : un conflit identique reprend l'arbitrage déjà rendu (llm_cached) ; le cache du v1 ne sert jamais le v2.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from Flask.lib import data_catalog as catalog
from Flask.modules.economic.services import ticker_registry as reg
from Flask.modules.tradebot import config, decision_cache, watchlist_manager as wm

NOW = datetime(2026, 10, 15, 12)


class RegistryRedis:
    def __init__(self):
        self.z, self.h, self.kv = {}, {}, {}

    def zscore(self, key, member):
        return self.z.get(member)

    def zadd(self, key, mapping, xx=False):
        for m, sc in mapping.items():
            if not xx or m in self.z:
                self.z[m] = sc

    def zcard(self, key):
        return len(self.z)

    def zrange(self, key, a, b):
        return list(self.z)

    def zrangebyscore(self, key, lo, hi, withscores=False):
        items = [(m, sc) for m, sc in self.z.items() if (lo == '-inf' or sc >= lo) and (hi == '+inf' or sc <= hi)]
        return items if withscores else [m for m, _ in items]

    def zrem(self, key, member):
        return self.z.pop(member, None) is not None

    def delete(self, key):
        self.h.pop(key, None)

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def hset(self, key, field=None, value=None, mapping=None):
        d = self.h.setdefault(key, {})
        if mapping:
            d.update({k: str(v) if isinstance(v, int) else v for k, v in mapping.items()})
        else:
            d[field] = value

    def hincrby(self, key, field, n=1):
        d = self.h.setdefault(key, {})
        d[field] = str(int(d.get(field) or 0) + n)
        return int(d[field])

    def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def get(self, key):
        return self.kv.get(key)

    def setex(self, key, ttl, value):
        self.kv[key] = value


@pytest.fixture
def registry(monkeypatch):
    rc = RegistryRedis()
    prices = {}
    monkeypatch.setattr(reg, '_redis', lambda: rc)
    monkeypatch.setattr(reg, '_yf_price', lambda t: {'current_price': prices[t]} if t in prices else None)
    return rc, prices


def classify(rc, ticker, **extra):
    rc.h[reg.META_PREFIX + ticker].update(dict(
        {'sector': 'tech', 'asset_class': 'stock', 'inertia_layer': 'medium', 'taxonomy_v': '2',
         'classification_source': 'yfinance_auto', 'status': 'active'}, **extra))


# ── F-1 : quarantaine, candidats, validation ──────────────────────────────────────────────────────────────────────────

def test_a_search_is_quarantined_for_seven_days_and_counts_its_requests(registry):
    rc, _ = registry
    assert reg.register_ticker('nvda', name='NVIDIA')['status'] == 'pending'
    meta = rc.h[reg.META_PREFIX + 'NVDA']
    assert meta['source'] == reg.SEARCH_SOURCE == 'investo_search'
    end = datetime.fromisoformat(meta['quarantine_until']) - datetime.fromisoformat(meta['registered_at'])
    assert end == timedelta(days=reg.QUARANTINE_DAYS) == timedelta(days=7)
    reg.register_ticker('NVDA')
    assert rc.h[reg.META_PREFIX + 'NVDA']['requests'] == '2'
    assert 'quarantine_until' not in rc.h.get(reg.META_PREFIX + 'GLD', {})
    reg.register_ticker('GLD', source='seed')
    assert 'quarantine_until' not in rc.h[reg.META_PREFIX + 'GLD']           # le socle n'est pas une recherche


def test_a_candidate_needs_the_end_of_quarantine_a_price_and_a_classification(registry):
    rc, prices = registry
    reg.register_ticker('NVDA')
    classify(rc, 'NVDA')
    prices['NVDA'] = 120.0
    meta = rc.h[reg.META_PREFIX + 'NVDA']
    registered = datetime.fromisoformat(meta['registered_at'])
    assert reg.candidate_state(meta, 120.0, registered + timedelta(days=3)) == ('quarantine', [])
    later = registered + timedelta(days=8)
    assert reg.candidate_state(meta, 120.0, later) == ('eligible', [])
    state, missing = reg.candidate_state(dict(meta, taxonomy_v='1', status='error'), None, later)
    assert state == 'incomplete' and len(missing) == 3
    assert reg.candidate_state(dict(meta, classification_source='manual', taxonomy_v=''), 1.0, later)[0] == 'eligible'
    # Une recherche d'avant le 15/10/2026 (source 'SEC', sans date de fin) sort de quarantaine 7 jours après son inscription
    legacy = {'source': 'SEC', 'registered_at': '2026-09-01T10:00:00', 'sector': 'tech', 'asset_class': 'stock',
              'inertia_layer': 'medium', 'taxonomy_v': '2'}
    assert reg.quarantine_end(legacy) == '2026-09-08T10:00:00'
    assert reg.candidate_state(legacy, 5.0, NOW) == ('eligible', [])
    assert reg.candidate_state({'source': 'tradebot'}, 5.0, NOW) == ('', [])


def test_only_the_superadmin_validation_brings_a_search_into_the_bot(registry, monkeypatch):
    rc, prices = registry
    reg.register_ticker('GLD', source='seed')
    reg.register_ticker('SNOW')
    classify(rc, 'SNOW')
    prices['SNOW'] = 150.0
    registered = datetime.fromisoformat(rc.h[reg.META_PREFIX + 'SNOW']['registered_at'])
    refused = reg.validate_candidate('SNOW', author='olivier', now=registered + timedelta(days=2))
    assert not refused['success'] and refused['state'] == 'quarantine'
    groups = reg.search_candidates(now=registered + timedelta(days=8))
    assert [c['ticker'] for c in groups['eligible']] == ['SNOW'] and groups['quarantine'] == []

    def universe():
        monkeypatch.setattr(config, '_load_registry', lambda: reg.get_active_tickers(max_age_days=90))
        return set(config.get_tracked_assets())

    assert 'SNOW' not in universe() and 'GOLD' in universe()
    ok = reg.validate_candidate('snow', author='olivier', note='logiciel', now=registered + timedelta(days=8))
    assert ok == {'success': True, 'ticker': 'SNOW', 'source': 'validated', 'first_source': 'investo_search'}
    meta = rc.h[reg.META_PREFIX + 'SNOW']
    assert meta['validated_by'] == 'olivier' and meta['source'] in reg.PROTECTED_SOURCES
    assert 'SNOW' in universe()
    assert reg.BOT_SOURCES >= {'seed', 'manual', 'validated'} and not reg.BOT_SOURCES & reg.CANDIDATE_SOURCES


def test_a_rejected_search_stays_followed_by_the_investo_meter_but_is_no_longer_proposed(registry):
    rc, prices = registry
    reg.register_ticker('ZZZQ', source='visitor')
    rc.h[reg.META_PREFIX + 'ZZZQ']['quarantine_until'] = '2026-01-01T00:00:00'
    assert reg.reject_candidate('ZZZQ', author='olivier', note='doublon')['success']
    groups = reg.search_candidates(now=NOW)
    assert groups['rejected'] == 1 and not groups['eligible'] and not groups['incomplete']
    assert 'ZZZQ' in rc.z
    assert not reg.reject_candidate('GLD')['success']                     # absent, ou pas une recherche


def test_the_bot_discovery_adopts_a_ticker_first_registered_by_a_search(registry):
    rc, _ = registry
    reg.register_ticker('CCJ')
    assert not wm._is_registered(rc, 'CCJ')            # une recherche ne bloque pas la découverte du bot
    out = reg.register_ticker('CCJ', source='intelligence', inertia_layer='slow')
    assert out['already_registered'] and out['adopted_from'] == 'investo_search'
    meta = rc.h[reg.META_PREFIX + 'CCJ']
    assert meta['source'] == 'intelligence' and meta['first_source'] == 'investo_search'
    assert wm._is_registered(rc, 'CCJ')
    # Une recherche ne retire jamais un ticker du périmètre du bot
    reg.register_ticker('CCJ', source='investo_search')
    assert rc.h[reg.META_PREFIX + 'CCJ']['source'] == 'intelligence'


def test_the_cleanup_never_removes_a_validated_search(registry):
    rc, _ = registry
    for t, src in (('NVDA', 'validated'), ('OLD', 'investo_search')):
        rc.z[t] = 0.0
        rc.h[reg.META_PREFIX + t] = {'source': src}
    assert reg.cleanup_inactive(max_age_days=30) == 1 and set(rc.z) == {'NVDA'}


@pytest.fixture
def client(monkeypatch, registry):
    from unittest.mock import MagicMock
    from flask import Flask
    from flask_login import LoginManager, UserMixin
    from Flask.modules.tradebot import routes

    class _User(UserMixin):
        def __init__(self, uid, superadmin):
            self.id, self.is_superadmin, self.username = uid, superadmin, 'olivier'

    audits = []
    monkeypatch.setattr(wm, '_persist_audit', lambda *a: audits.append(a))
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)
    lm.request_loader(lambda req: {'user': _User(1, False), 'admin': _User(2, True)}.get(req.headers.get('X-Test-User')))
    app.register_blueprint(routes.create_tradebot_blueprint(MagicMock(), MagicMock(), MagicMock(), MagicMock()))
    return app.test_client(), registry, audits


def test_the_candidate_routes_are_for_the_superadmin_and_journal_each_decision(client):
    c, (rc, prices), audits = client
    for method, path in (('get', '/tradebot/api/registry/candidates'),
                         ('post', '/tradebot/api/registry/candidates/validate')):
        assert getattr(c, method)(path, json={'ticker': 'NVDA'}).status_code == 403
        assert getattr(c, method)(path, json={'ticker': 'NVDA'}, headers={'X-Test-User': 'user'}).status_code == 403
    admin = {'X-Test-User': 'admin'}
    reg.register_ticker('NVDA')
    classify(rc, 'NVDA')
    prices['NVDA'] = 120.0
    data = c.get('/tradebot/api/registry/candidates', headers=admin).get_json()
    assert [q['ticker'] for q in data['quarantine']] == ['NVDA'] and data['manual_to_review'] == []
    assert c.post('/tradebot/api/registry/candidates/validate', json={'ticker': 'NVDA'}, headers=admin).status_code == 409
    rc.h[reg.META_PREFIX + 'NVDA']['quarantine_until'] = '2026-01-01T00:00:00'
    assert c.post('/tradebot/api/registry/candidates/promote', json={'ticker': 'NVDA'}, headers=admin).status_code == 404
    assert c.post('/tradebot/api/registry/candidates/validate', data='x', headers=admin).status_code == 415
    r = c.post('/tradebot/api/registry/candidates/validate', json={'ticker': 'NVDA', 'note': 'ok'}, headers=admin)
    assert r.status_code == 200 and rc.h[reg.META_PREFIX + 'NVDA']['source'] == 'validated'
    assert audits == [('registry', 'NVDA', 'VALIDATE', {'author': 'olivier', 'note': 'ok', 'first_source': 'investo_search'})]


def test_the_dashboard_panel_writes_data_as_text_only():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[4] / 'static' / 'js' / 'tradebot_registry.js').read_text(encoding='utf-8')
    assert 'innerHTML' not in js and '/tradebot/api/registry/candidates' in js
    html = (Path(__file__).resolve().parents[4] / 'templates' / 'tradebot_dashboard.html').read_text(encoding='utf-8')
    assert 'id="registry-section"' in html and 'tradebot_registry.js' in html


# ── Capital initial ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_each_book_keeps_the_capital_it_was_opened_with(monkeypatch):
    from Flask.modules.tradebot import portfolio_manager as pmod
    from Flask.modules.tradebot.tests.test_costs import FakeDB
    assert pmod.starting_capital({'initial_capital': 50_000}) == 50_000
    assert pmod.starting_capital({'initial_capital': None}) == config.LEGACY_CAPITAL == 100_000
    monkeypatch.setattr(pmod, 'INITIAL_CAPITAL', 25_000.0)
    pm = pmod.PortfolioManager(FakeDB(), 'v2')
    state = pm.get_state()
    assert state['initial_capital'] == state['cash'] == 25_000.0 and pm.initial_capital() == 25_000.0


def test_the_capital_comes_from_the_environment_with_a_floor(monkeypatch):
    monkeypatch.setenv('TRADEBOT_CAPITAL', '250000')
    assert config._env_float('TRADEBOT_CAPITAL', config.LEGACY_CAPITAL, 1_000.0) == 250_000.0
    monkeypatch.setenv('TRADEBOT_CAPITAL', 'beaucoup')
    assert config._env_float('TRADEBOT_CAPITAL', config.LEGACY_CAPITAL, 1_000.0) == config.LEGACY_CAPITAL
    monkeypatch.setenv('TRADEBOT_CAPITAL', '10')
    assert config._env_float('TRADEBOT_CAPITAL', config.LEGACY_CAPITAL, 1_000.0) == 1_000.0


# ── Découverte « récit émergent » sur le Facteur Z sectoriel ──────────────────────────────────────────────────────────

class StampedRedis:
    def __init__(self, sectors, hours_ago=1.0):
        computed = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        self.kv = {'investo:facteur_z': json.dumps(sectors)}
        self.h = {catalog.INVESTO_STAMPS_KEY: {'investo:facteur_z': json.dumps(
            {'computed_at': computed.isoformat(), 'version': 'i1+r1'})}}

    def get(self, k):
        return self.kv.get(k)

    def ttl(self, k):
        return -1 if k in self.kv else -2

    def hget(self, h, k):
        return self.h.get(h, {}).get(k)


FZ = [{'id': 'defense', 'z': -1.6, 'rssVol': 40, 'socVol': 12, 'diverge': True},
      {'id': 'energy', 'z': 0.4, 'rssVol': 30, 'socVol': 9, 'diverge': False}]


def test_the_narrative_strategy_proposes_the_producers_of_the_diverging_sector(monkeypatch):
    from Flask.modules.tradebot import ticker_discovery as td
    monkeypatch.setattr(config, 'get_tracked_assets', lambda: {'LMT': {'sector': 'defense'}})
    out = td._strategy_narrative_emergence(StampedRedis(FZ), {'LMT'}, {'LMT': {'tension': 50}})
    tickers = {c['ticker'] for c in out}
    assert tickers == set(config.STRATEGIC_PRODUCERS['defense']) - {'LMT'}
    assert all(c['source'] == 'narrative' and 'Facteur Z defense' in c['reason'] for c in out)
    assert out[0]['priority_score'] == pytest.approx(1.6 * 20 + 50)
    assert 'reseaux moins positifs' in out[0]['reason']
    # Facteur Z périmé (au-delà de sa fraîcheur de 3 h) : la stratégie se tait plutôt que de lire une valeur reportée
    assert td._strategy_narrative_emergence(StampedRedis(FZ, hours_ago=10), set(), {}) == []
    assert td._strategy_narrative_emergence(StampedRedis(FZ[1:]), set(), {}) == []


def test_the_legacy_global_facteur_z_keys_are_no_longer_read_by_the_discovery():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / 'ticker_discovery.py').read_text(encoding='utf-8')
    code = '\n'.join(line for line in src.splitlines() if not line.strip().startswith('#'))
    assert "_safe_json(rc, 'social:facteur_z:latest')" not in code and "'ts:investo_facteur_z')" not in code


# ── Cache des arbitrages v2 ───────────────────────────────────────────────────────────────────────────────────────────

CONV = {'conviction': 0.21, 'layers': {'fast': 0.4, 'medium': -0.3, 'slow': 0.12}, 'omega': 0.5,
        'omega_status': 'directed', 'half_life_h': 30.0}


def test_the_v2_fingerprint_rounds_to_the_tenth_and_changes_with_omega_or_the_position():
    fp = decision_cache.v2_fingerprint('GOLD', CONV, 0.24, 0)
    same = dict(CONV, conviction=0.18, layers={'fast': 0.38, 'medium': -0.31, 'slow': 0.14})
    assert decision_cache.v2_fingerprint('GOLD', same, 0.21, 0) == fp
    assert decision_cache.v2_fingerprint('GOLD', dict(CONV, omega=-0.5), 0.24, 0) != fp
    assert decision_cache.v2_fingerprint('GOLD', CONV, 0.24, 1) != fp
    assert decision_cache.v2_fingerprint('GOLD', CONV, 0.36, 0) != fp
    zero = dict(CONV, conviction=-0.04)
    assert decision_cache.v2_fingerprint('GOLD', zero, 0.2, 0) == decision_cache.v2_fingerprint(
        'GOLD', dict(CONV, conviction=0.04), 0.2, 0)                             # -0,0 et 0,0 : même empreinte
    assert decision_cache.v2_ttl(CONV) == 12 * 3600                            # demi-vie 30 h : 15 h, plafonné
    assert decision_cache.v2_ttl(dict(CONV, half_life_h=4)) == 2 * 3600
    assert decision_cache.v2_ttl(dict(CONV, half_life_h=1)) == 3600 and decision_cache.v2_ttl({}) == 2 * 3600


def test_only_a_successful_arbitration_is_kept_and_never_under_the_v1_keys():
    rc = RegistryRedis()
    decision_cache.put_v2_arbitration(rc, 'abc', {'recommendation': None}, 3600)
    assert rc.kv == {}
    decision_cache.put_v2_arbitration(rc, 'abc', {'recommendation': {'action': 'BUY'}, 'provider': 'remote',
                                                  'precedents': [{'title': 'Ormuz 2019', 'text': 'long'}]}, 3600)
    assert list(rc.kv) == ['tradebot:decision_cache:v2:abc']
    got = decision_cache.get_v2_arbitration(rc, 'abc')
    assert got['recommendation'] == {'action': 'BUY'} and got['precedents'] == [{'title': 'Ormuz 2019'}]
    assert decision_cache.get_cached_decision(rc, 'abc') is None


def test_a_repeated_v2_conflict_reuses_the_arbitration_without_calling_the_llm(monkeypatch):
    pytest.importorskip('celery')
    from Flask.modules.tradebot import arbiter_v2, engine_v2, v2_inputs
    from Flask.modules.tradebot.tests.test_costs import FakeDB
    from Flask.tasks import tradebot_tasks, tradebot_v2_tasks

    class Redis(RegistryRedis):
        def hset(self, key, field=None, value=None, mapping=None):
            super().hset(key, field, value, mapping)

        def incr(self, key):
            self.kv[key] = int(self.kv.get(key) or 0) + 1
            return self.kv[key]

        def expire(self, *a):
            return True

    class DB(FakeDB):
        def execute_update(self, sql, params=()):
            if ' '.join(sql.split()).startswith('INSERT INTO tradebot_audit_log'):
                return
            return super().execute_update(sql, params)

    contributions = [{'key': 'technical', 'layer': 'tactical', 'value': 0.6, 'weight': 0.5, 'label': 'technique'},
                     {'key': 'risk_regime', 'layer': 'strategic', 'value': -0.5, 'weight': 0.35, 'label': 'regime'},
                     {'key': 'real_rates', 'layer': 'structural', 'value': 0.1, 'weight': 0.35, 'label': 'taux'}]
    conv = engine_v2.conviction(contributions, 'absent')
    conv.update(raw=conv['conviction'], half_life_h=30.0)
    rc = Redis()
    rc.kv[v2_inputs.V2_EVAL_KEY.format('GOLD')] = json.dumps({
        'contributions': contributions, 'conviction': conv, 'layer': 'medium', 'coherence': 0.9})
    monkeypatch.setattr(engine_v2, 'decide', lambda *a, **k: {
        'action': 'WATCH', 'path': 'needs_llm', 'reason': 'conflict', 'confidence': 0.0, 'stratum': 'B'})
    calls = []

    def arbitrate(llm, asset_id, label, evaluation, dossier, remote_ok):
        calls.append(asset_id)
        return {'recommendation': {'action': 'HOLD', 'confidence': 0.4, 'dominant_layer': 'medium'},
                'model_used': 'flash-lite', 'provider': 'remote', 'rejections': [], 'precedents': []}

    monkeypatch.setattr(arbiter_v2, 'arbitrate', arbitrate)
    recorded = []
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {'price': 100.0, 'age_s': 0, 'source': 'live'})
    monkeypatch.setattr(tradebot_tasks, '_insert_returning_id', lambda db, sql, params: recorded.append(params) or 1)
    first = tradebot_v2_tasks.decide_and_record(DB(), rc, 'GOLD', {'tension': 40.0}, 'v2')
    second = tradebot_v2_tasks.decide_and_record(DB(), rc, 'GOLD', {'tension': 40.0}, 'v2')
    assert calls == ['GOLD'] and first['action'] == second['action'] == 'HOLD'
    paths = [p[7] for p in recorded]
    assert paths == ['llm', 'llm_cached']
    assert [json.loads(p[-1])['arbitration']['cached'] for p in recorded] == [False, True]
    assert rc.kv['tradebot:v2:llm_calls:' + datetime.now(timezone.utc).strftime('%Y%m%d')] == 1   # quota : un seul appel


def test_a_cached_arbitration_counts_in_the_llm_share():
    from Flask.modules.tradebot import measurement
    rows = [{'action': 'HOLD', 'decision_path': p} for p in ('llm', 'llm_cached', 'algo', 'algo')]
    assert measurement.decision_metrics(rows)['llm_share_pct'] == 50.0
