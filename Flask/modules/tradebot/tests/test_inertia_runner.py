"""Trade-Bot v2.2, PR A1 : calcul quotidien et lecture à chaque scan de l'inertie mesurée et du modèle organisationnel.

Archive en mémoire (même contrat que PostgreSQL) et faux Redis : de la série de cours à la couche effective archivée.
"""

import json
import math
import random
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.tradebot import inertia_runner as R
from Flask.modules.tradebot import organisation as O
from Flask.modules.tradebot import v2_inputs

NOW = datetime(2026, 10, 12, 1, 40, tzinfo=timezone.utc)


class _Pipe:
    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def __getattr__(self, name):
        return lambda *a, **k: self.ops.append((name, a))

    def execute(self):
        for name, args in self.ops:
            getattr(self.rc, name)(*args)


class FakeRedis:
    def __init__(self):
        self.kv, self.h, self.lists, self.ttl = {}, {}, {}, {}

    def get(self, k):
        return self.kv.get(k)

    def mget(self, keys):
        return [self.kv.get(k) for k in keys]

    def setex(self, k, ttl, v):
        self.kv[k], self.ttl[k] = v, ttl

    def expire(self, k, ttl):
        self.ttl[k] = ttl

    def hgetall(self, k):
        return dict(self.h.get(k, {}))

    def hset(self, k, f, v):
        self.h.setdefault(k, {})[f] = v

    def hdel(self, k, f):
        self.h.get(k, {}).pop(f, None)

    def lpush(self, k, v):
        self.lists.setdefault(k, []).insert(0, v)

    def ltrim(self, k, a, b):
        self.lists[k] = self.lists.get(k, [])[a:b + 1]

    def pipeline(self):
        return _Pipe(self)


def _business_days(start, end):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _put(store, symbol, days, rets):
    p, rows = 100.0, []
    for d, r in zip(days, rets):
        p *= math.exp(r)
        rows.append(Row(R.PRICE_SOURCE, symbol, datetime(d.year, d.month, d.day, tzinfo=timezone.utc), 'day',
                        {'close': p, 'adj_close': p}))
    store.upsert_many(rows)


def _ar(phi, n, seed, sd=0.01):
    rnd, r, out = random.Random(seed), 0.0, []
    for _ in range(n):
        r = phi * r + rnd.gauss(0, sd)
        out.append(r)
    return out


@pytest.fixture(scope='module')
def store():
    st = MemoryArchiveStore()
    rnd = random.Random(7)
    days = _business_days(date(2024, 6, 3), date(2026, 10, 9))
    n = len(days)
    sysr = [rnd.gauss(0, 0.01) for _ in days]
    _put(st, 'ACWI', days, sysr)
    _put(st, '^VIX', days, [-3 * r + rnd.gauss(0, 0.03) for r in sysr])
    for sym in ('HYG', 'LQD', 'DX-Y.NYB'):
        _put(st, sym, days, [rnd.gauss(0, 0.003) for _ in days])
    _put(st, '^TNX', days, [rnd.gauss(0, 0.01) for _ in days])
    xle = [0.8 * r + rnd.gauss(0, 0.008) for r in sysr]
    _put(st, 'XLE', days, xle)
    _put(st, 'TREND', days, _ar(0.4, n, 1))                                        # persistance d'une séance
    _put(st, 'NOISE', days, _ar(0.0, n, 2))
    _put(st, 'PINNED', days, _ar(0.4, n, 3))
    calm = _ar(0.0, n - 20, 4, sd=0.005)
    _put(st, 'XOM', days, [0.2 * s + 1.2 * (x - 0.8 * s) + c for s, x, c in zip(sysr, xle, calm + _ar(0.0, 20, 5, sd=0.03))])
    # Sens des flux : marché et secteurs depuis 2012 (le calcul réel part de 1999)
    wdays = _business_days(date(2012, 1, 2), date(2026, 10, 9))
    gs = [rnd.gauss(0, 0.01) for _ in wdays]
    _put(st, '^GSPC', wdays, gs)
    for sym in ('XLK', 'XLF', 'XLV', 'XLY', 'XLP', 'XLI'):              # XLE garde sa série de facteur sectoriel
        _put(st, sym, wdays, [0.7 * g + rnd.gauss(0, 0.006) for g in gs])
    return st


TRACKED = {
    'TREND': {'label': 'Trend', 'tickers': ['TREND'], 'class': 'stock', 'layer': 'slow', 'sector': 'tech'},
    'NOISE': {'label': 'Noise', 'tickers': ['NOISE'], 'class': 'stock', 'layer': 'slow', 'sector': 'tech'},
    'PINNED': {'label': 'Pinned', 'tickers': ['PINNED'], 'class': 'stock', 'layer': 'medium', 'sector': 'tech'},
    'XOM': {'label': 'Exxon', 'tickers': ['XOM'], 'class': 'stock', 'layer': 'medium', 'sector': 'energy'},
    'NEW': {'label': 'Sans historique', 'tickers': ['NEW'], 'class': 'stock', 'layer': 'fast', 'sector': 'health'},
}


@pytest.fixture(scope='module')
def published(store):
    rc = FakeRedis()
    R.set_pin(rc, 'PINNED', 'slow', author='admin', note='test')
    report = R.run_and_publish(store=store, rc=rc, tracked=TRACKED, now=NOW)
    return rc, report


def test_the_daily_base_measures_pins_and_declares(published):
    rc, report = published
    assert report['ok'] and report['assets'] == 5
    base = json.loads(rc.kv[R.KEY_BASE])
    assert rc.ttl[R.KEY_BASE] == R.BASE_TTL and base['system']['symbol'] == 'ACWI'
    a = base['assets']
    assert (a['TREND']['source'], a['TREND']['layer_base'], a['TREND']['h_star']) == ('measured', 'fast', 1)
    assert (a['NOISE']['source'], a['NOISE']['layer_base']) == ('declared', 'slow')
    assert (a['PINNED']['source'], a['PINNED']['layer_base'], a['PINNED']['layer_measured']) == ('pin', 'slow', 'fast')
    assert (a['NEW']['source'], a['NEW']['reason']) == ('declared', 'aucune séance archivée')
    assert sum(report['sources'].values()) == 5 and report['sources']['pin'] == 1


def test_the_base_places_each_asset_in_the_organisation(published):
    rc, _ = published
    xom = json.loads(rc.kv[R.KEY_BASE])['assets']['XOM']
    org = xom['organisation']
    assert org['sector_factor'] == 'XLE' and org['dominant'] == 'divisionnalisee'
    assert org['coupling']['shares']['divisionnalisee'] > 0.5 and set(org['a_priori']) == {'adhocratie', 'pouvoir', 'missionnaire'}
    assert xom['vol_ratio'] > 2.5                                   # dernières séances agitées
    assert org['fit']['r2_base'] is not None


def test_the_flow_direction_is_published_with_its_history(published):
    rc, report = published
    flows = json.loads(rc.kv[R.KEY_FLOWS])
    assert flows['system'] == '^GSPC' and len(flows['groups']) == 7 and report['flow_points'] == len(flows['series'])
    assert flows['regime']['regime'] in ('descendant', 'ascendant') and 'h1' in flows['regime']
    assert json.loads(rc.kv[R.KEY_BASE])['flow']['regime'] == flows['regime']['regime']


def test_each_scan_applies_the_acceleration_causes_and_remembers_them(published):
    rc, _ = published
    rc.kv[R.FZ_KEY] = json.dumps([{'id': 'energy', 'z': 1.5}, {'id': 'tech', 'z': 0.2}])
    ctx = {'XOM': {'news_total': 2, 'news_mean': 3.0, 'omega': None, 'contributions': [
               {'key': 'technical', 'value': 0.4, 'weight': 0.5}, {'key': 'geo_exposure', 'value': -0.4, 'weight': 0.2}]},
           'TREND': {'news_total': 12, 'news_mean': 3.0, 'omega': [1, 0.7, 0.8, 'fast'], 'contributions': []},
           'NOISE': {'news_total': None, 'news_mean': None, 'omega': None, 'contributions': []}}
    out = R.scan_update(rc, ctx, now=NOW)
    xom, trend, noise = out['assets']['XOM'], out['assets']['TREND'], out['assets']['NOISE']
    # XOM décroche aussi de son organisation (v2.2 : le découplage est une cause d'accélération)
    assert xom['decoupled'] and {c[0] for c in xom['causes']} == {'volatilite', 'facteur_z', 'decouplage'}
    assert xom['steps'] == 2 and xom['layer'] == 'fast' and xom['new_acceleration']
    assert {c[0] for c in trend['causes']} == {'presse', 'omega'} and trend['layer'] == 'fast'
    assert noise['causes'] == [] and noise['layer'] == 'slow' and noise['steps'] == 0
    assert xom['coherence'] is not None and xom['coherence'] < 1.0 and xom['dominant'] == 'divisionnalisee'
    latest = json.loads(rc.kv[R.KEY_LATEST])
    assert latest['assets']['XOM']['layer'] == 'fast' and latest['flow'] == out['flow']
    # Le Facteur Z retombe : la cause reste une demi-vie, résiduelle
    rc.kv[R.FZ_KEY] = json.dumps([{'id': 'energy', 'z': 0.1}])
    later = R.scan_update(rc, ctx, now=NOW + timedelta(days=1))['assets']['XOM']
    assert ['facteur_z', 1, 'residual', False] in later['causes']


def test_a_scan_without_published_base_reads_nothing():
    assert R.scan_update(FakeRedis(), {'XOM': {}}, now=NOW) == {}


def test_the_facteur_z_variation_over_24_hours_comes_from_the_sector_history():
    rc = FakeRedis()
    rc.kv[R.FZ_KEY] = json.dumps([{'id': 'energy', 'z': 1.1}, {'id': 'semi', 'z': -0.3}])
    rc.kv[R.FZ_HISTORY_KEY] = json.dumps([
        {'avg_z': 0.4, 'ts': (NOW - timedelta(hours=48)).replace(tzinfo=None).isoformat(), 'sectors': {'energy': -2.0}},
        {'avg_z': 0.3, 'ts': (NOW - timedelta(hours=23)).replace(tzinfo=None).isoformat(), 'sectors': {'energy': 0.1}},
        {'avg_z': 0.3, 'ts': (NOW - timedelta(hours=2)).replace(tzinfo=None).isoformat()},     # ancien format, sans secteurs
    ])
    fz = R.fz_readings(rc, NOW)
    assert fz['energy'] == {'z': 1.1, 'dz_24h': 1.0} and fz['semi'] == {'z': -0.3, 'dz_24h': None}


def test_pins_are_logged_and_can_be_removed():
    rc = FakeRedis()
    R.set_pin(rc, 'ADM', 'slow', author='olivier', note='cycle agricole')
    assert R.load_pins(rc) == {'ADM': 'slow'}
    entry = R.set_pin(rc, 'ADM', None, author='olivier')
    assert entry['from'] == 'slow' and entry['to'] is None and R.load_pins(rc) == {}
    assert len(rc.lists[R.KEY_PIN_LOG]) == 2
    with pytest.raises(ValueError):
        R.set_pin(rc, 'ADM', 'turbo')


def test_the_static_assets_take_their_sector_from_the_classifier():
    assert R.asset_sector({'tickers': ['BZ=F']}, 'BZ=F') == 'energy'
    assert R.asset_sector({'sector': 'other'}, 'SOXX') == 'semi'
    assert R.asset_sector({'sector': 'agri'}, 'ADM') == 'agri' and R.asset_sector({}, '^GSPC') is None


def test_the_v2_scan_reads_the_rhythm_before_the_contributions_and_archives_it(monkeypatch):
    """v2.2 : la couche effective est lue AVANT les contributions (momentum à l'horizon de l'actif), la cohérence est
    ajoutée APRÈS, puis la lecture est publiée et archivée."""
    from Flask.modules.tradebot import config
    monkeypatch.setattr(config, 'get_ta_summary_symbols', lambda: {})
    seen, published = {}, {}
    closes = [[(date(2026, 9, 1) + timedelta(days=i)).isoformat(), 80.0] for i in range(30)]
    base = {'h_star': 10, 'momentum': True, 'sigma': 0.01, 'crypto': False, 'recent_closes': closes,
            'organisation': {'coupling': {'shares': {'simple': 0.5}}, 'a_priori': {'pouvoir': 0.5}}}

    def fake_scan_rhythm(rc, contexts, now=None):
        seen.update(contexts)
        return {'assets': {'ADM': {'layer': 'medium', 'steps': 0, 'causes': [['presse', 1, 'active', False]],
                                   'new_acceleration': True, 'coherence': None}},
                'flow': {'regime': 'descendant'}, 'states': {}, 'base': {'ADM': base}}
    monkeypatch.setattr(R, 'scan_rhythm', fake_scan_rhythm)
    monkeypatch.setattr(R, 'finish_scan', lambda rc, scan, now=None: published.update(scan['assets']))
    rc = FakeRedis()
    tracked = {'ADM': {'label': 'ADM', 'class': 'stock', 'layer': 'medium'}}
    raw = {'_rss_sentiment': {'ADM': {'total': 7, 'avg_sentiment': 0.1, 'relative_sentiment': 0.2, 'tone_z': 0.5}},
           '_redis_missing': []}
    results = {'ADM': {'components': {'geopolitical': 30.0}, 'tension': 30.0, 'coverage': 0.8}}
    quotes = {'ADM': {'current_price': 88.0, 'change_percent': 1.0}}
    now = datetime(2026, 10, 2, 15, tzinfo=timezone.utc)
    summaries, _, obs = v2_inputs.evaluate_all(rc, tracked, raw, {}, results, quotes.get, persist=True, now=now)
    assert seen['ADM']['news_total'] == 7.0 and seen['ADM']['news_mean'] is None and 'contributions' not in seen['ADM']
    a = obs['assets']['ADM']
    assert a['inertia']['layer'] == 'medium' and obs['readings']['organisation_flow'] == {'regime': 'descendant'}
    # Momentum sur 10 séances : +10 % (88 contre 80), soit z = 0,0953 / (0,01·√10) ≈ 3,0
    assert a['rhythm']['h'] == 10 and a['rhythm']['ret'] == pytest.approx(0.09531, abs=1e-4)
    ev = json.loads(rc.kv[v2_inputs.V2_EVAL_KEY.format('ADM')])
    momentum = next(c for c in ev['contributions'] if c['key'] == 'momentum')
    assert momentum['value'] == 1.0 and '10 seance' in momentum['label']
    assert published['ADM']['coherence'] is not None and summaries['ADM']['coherence'] == published['ADM']['coherence']
    assert summaries['ADM']['new_acceleration'] and summaries['ADM']['sessions'] == 10
    assert 'omega' in summaries['ADM']['degraded'] and summaries['ADM']['omega_status'] == 'absent'


def test_the_inertia_task_is_routed_to_the_slow_queue_and_runs_after_the_price_archive():
    pytest.importorskip('celery')
    from Flask.celery_app import celery_app
    import Flask.tasks.tradebot_v2_tasks  # noqa: F401  (enregistre la tâche)
    assert celery_app.conf.task_routes['geopol.tradebot.compute_inertia'] == {'queue': 'slow'}
    entry = celery_app.conf.beat_schedule['tradebot-compute-inertia']
    assert entry['task'] == 'geopol.tradebot.compute_inertia' and (entry['schedule'].hour, entry['schedule'].minute) == ({1}, {40})
    prices = celery_app.conf.beat_schedule['archive-daily-prices']['schedule']
    assert (prices.hour, prices.minute) == ({0}, {50})
    assert 'geopol.tradebot.compute_inertia' in celery_app.tasks


# ── Tableau de bord super-administrateur ──────────────────────────────────────────────────────────────────────────────

def test_the_dashboard_payload_merges_the_base_the_last_scan_and_the_pin_log(published):
    rc, _ = published
    rc.lrange = lambda k, a, b: rc.lists.get(k, [])[a:b + 1]
    payload = R.dashboard_payload(rc, TRACKED)
    rows = {r['asset_id']: r for r in payload['assets']}
    assert set(rows) == set(TRACKED) and payload['families'] == O.FAMILIES and payload['flow']['regime']
    assert rows['TREND']['measured'] == 'fast' and rows['XOM']['dominant'] == 'divisionnalisee'
    assert rows['XOM']['latest']['layer'] == 'fast'                     # lecture du dernier scan
    assert payload['pin_log'][0]['asset_id'] == 'PINNED'


@pytest.fixture
def client(monkeypatch, published):
    from unittest.mock import MagicMock
    from flask import Flask
    from flask_login import LoginManager, UserMixin
    from Flask.modules.tradebot import routes

    class _User(UserMixin):
        def __init__(self, uid, superadmin):
            self.id, self.is_superadmin, self.username = uid, superadmin, 'olivier'

    rc, _ = published
    rc.lrange = lambda k, a, b: rc.lists.get(k, [])[a:b + 1]
    monkeypatch.setattr(routes, '_get_redis', lambda: rc)
    monkeypatch.setattr(routes, 'get_tracked_assets', lambda: TRACKED)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)
    lm.request_loader(lambda req: {'user': _User(1, False), 'admin': _User(2, True)}.get(req.headers.get('X-Test-User')))
    app.register_blueprint(routes.create_tradebot_blueprint(MagicMock(), MagicMock(), MagicMock(), MagicMock()))
    return app.test_client(), rc


@pytest.mark.parametrize('method,path', [('get', '/tradebot/api/inertia'), ('get', '/tradebot/api/organisation/flows'),
                                         ('post', '/tradebot/api/inertia/pin')])
def test_the_inertia_routes_are_for_the_superadmin_only(client, method, path):
    c, _ = client
    assert getattr(c, method)(path, json={'asset_id': 'XOM', 'layer': 'slow'}).status_code == 403
    assert getattr(c, method)(path, json={'asset_id': 'XOM', 'layer': 'slow'}, headers={'X-Test-User': 'user'}).status_code == 403


def test_the_superadmin_reads_the_panel_and_pins_a_layer_with_immediate_effect(client):
    c, rc = client
    admin = {'X-Test-User': 'admin'}
    data = c.get('/tradebot/api/inertia', headers=admin).get_json()
    assert len(data['assets']) == len(TRACKED)
    assert c.get('/tradebot/api/organisation/flows', headers=admin).get_json()['system'] == '^GSPC'
    assert c.post('/tradebot/api/inertia/pin', data='asset_id=XOM', headers=admin).status_code == 415
    assert c.post('/tradebot/api/inertia/pin', json={'asset_id': 'ZZZ', 'layer': 'slow'}, headers=admin).status_code == 400
    assert c.post('/tradebot/api/inertia/pin', json={'asset_id': 'XOM', 'layer': 'turbo'}, headers=admin).status_code == 400
    r = c.post('/tradebot/api/inertia/pin', json={'asset_id': 'XOM', 'layer': 'slow', 'note': 'cycle pétrolier'}, headers=admin)
    assert r.status_code == 200 and r.get_json()['entry']['author'] == 'olivier'
    xom = json.loads(rc.kv[R.KEY_BASE])['assets']['XOM']
    assert (xom['pin'], xom['layer_base'], xom['source']) == ('slow', 'slow', 'pin')
    c.post('/tradebot/api/inertia/pin', json={'asset_id': 'XOM', 'layer': None}, headers=admin)
    xom = json.loads(rc.kv[R.KEY_BASE])['assets']['XOM']
    assert xom['pin'] is None and xom['source'] in ('measured', 'declared')
