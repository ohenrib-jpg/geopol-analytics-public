"""
S3b, 15 octobre 2026 : contrat Investo-Meter → Trade-Bot (I-1), lecteur unique du Facteur Z, et affaiblissement des
scénarios de théorie des jeux selon la couverture de leurs sources.

I-1 : chaque écriture de l'Investo-Meter lue par le Trade-Bot est datée et versionnée (investo:stamps). Une donnée
périmée n'alimente plus le scan : seule la contribution qui en dépend est retirée (score média, couche corruption, cause
d'accélération), jamais l'actif entier ; pendant le préchauffage, ces contributions sont absentes, sans valeur par défaut.
"""

import json
import types
from datetime import datetime, timedelta, timezone

import pytest

from Flask.lib import data_catalog as catalog
from Flask.lib import facteur_z
from Flask.modules.tradebot import engine_v2 as e
from Flask.modules.tradebot import signal_aggregator as sa

NOW = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)
FZ = [{'id': 'energy', 'z': 1.4, 'rss': 40, 'social': 68, 'rssVol': 50, 'socVol': 9, 'diverge': True},
      {'id': 'semi', 'z': -0.3, 'rssVol': 30, 'socVol': 12},
      {'id': 'health', 'z': None, 'rssVol': 0, 'socVol': 0}]


class Redis:
    def __init__(self, data=None, stamps=None):
        self.kv = {k: json.dumps(v) for k, v in (data or {}).items()}
        self.h = {catalog.INVESTO_STAMPS_KEY: {k: json.dumps(v) for k, v in (stamps or {}).items()}}

    def get(self, k):
        return self.kv.get(k)

    def ttl(self, k):
        return -1 if k in self.kv else -2

    def hget(self, h, k):
        return self.h.get(h, {}).get(k)

    def hset(self, h, k, v):
        self.h.setdefault(h, {})[k] = v

    def setex(self, k, ttl, v):
        self.kv[k] = v

    def expire(self, *a):
        return True


def stamp(hours_ago):
    return {'computed_at': (NOW - timedelta(hours=hours_ago)).isoformat(), 'version': 'i1+r1'}


# ── Lecteur unique du Facteur Z ───────────────────────────────────────────────────────────────────────────────────

def test_a_sector_without_measurement_has_no_z_rather_than_zero():
    sectors = facteur_z.sectors(FZ)
    assert set(sectors) == {'energy', 'semi'} and sectors['energy']['social_n'] == 9
    assert facteur_z.mean_abs_z(sectors) == pytest.approx(0.85)
    assert facteur_z.max_abs_z(sectors, ('energy', 'agri')) == 1.4 and facteur_z.max_abs_z(sectors, ('agri',)) is None


def test_the_reader_dates_the_facteur_z_and_withholds_it_when_stale():
    hist = [{'avg_z': 0.5, 'ts': (NOW - timedelta(hours=23)).isoformat(), 'sectors': {'energy': 0.4}}]
    fresh = Redis({facteur_z.FZ_KEY: FZ, facteur_z.FZ_HISTORY_KEY: hist}, {facteur_z.FZ_KEY: stamp(1)})
    r = facteur_z.read(fresh, NOW)
    assert r['status'] == 'measured' and r['age_s'] == 3600 and r['sectors']['energy']['dz_24h'] == 1.0
    stale = Redis({facteur_z.FZ_KEY: FZ}, {facteur_z.FZ_KEY: stamp(5)})
    assert facteur_z.read(stale, NOW)['status'] == 'carried' and facteur_z.fresh_sectors(stale, NOW) == {}
    assert facteur_z.read(Redis(), NOW) == {'status': 'absent', 'age_s': None, 'sectors': {}}


def test_a_stale_facteur_z_is_no_longer_an_acceleration_cause():
    from Flask.modules.tradebot import inertia_runner as R
    assert R.fz_readings(Redis({R.FZ_KEY: FZ}, {R.FZ_KEY: stamp(1)}), NOW)['energy']['z'] == 1.4
    assert R.fz_readings(Redis({R.FZ_KEY: FZ}, {R.FZ_KEY: stamp(4)}), NOW) == {}


def test_the_media_scores_of_the_scan_read_the_single_reader():
    agg = sa.SignalAggregator()
    # Pétrole : secteurs energy + metals ; seul energy est mesuré → |z| 1,4 × 20
    assert agg._fz_for_asset({'facteur_z': FZ}, {'class': 'commodity_future', 'tickers': ['CL=F']}) == pytest.approx(28.0)
    assert agg._fz_for_asset({'facteur_z': None}, {'class': 'commodity_future', 'tickers': ['CL=F']}) is None
    assert sa._facteur_z_value(FZ) == pytest.approx(0.85)
    assert sa._facteur_z_value(None) is None and sa._facteur_z_value({'value': 1.2}) == 1.2


# ── I-1 : retrait de la seule contribution périmée ─────────────────────────────────────────────────────────────────

def test_only_present_but_stale_investo_readings_are_withheld():
    env = lambda present, stale: types.SimpleNamespace(present=present, stale=stale)       # noqa: E731
    assert sa.investo_withheld({'facteur_z': env(True, True), 'omega_latest': env(True, True)}) == ['facteur_z']
    assert sa.investo_withheld({'facteur_z': env(True, False)}) == []
    assert sa.investo_withheld({'facteur_z': env(False, True)}) == []          # absente : rien à retirer, déjà absente


@pytest.fixture
def scan_env(monkeypatch):
    from Flask.modules.tradebot import cache_contract
    from Flask.modules.tradebot.tests.test_signal_hygiene import FakeRedis
    assets = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast', 'tickers': ['GC=F'],
                       'country_expo': ['CN']}}
    monkeypatch.setattr(sa, 'get_tracked_assets', lambda: assets)
    monkeypatch.setattr(sa.SignalAggregator, '_batch_rss_sentiment', lambda self, t, rc=None: {})
    monkeypatch.setattr(cache_contract, 'batch_read_contracted',
                        lambda rc, keys: {n: catalog.absent(k) for n, k in keys.items()})

    class StampedRedis(FakeRedis):
        def hget(self, h, k):
            return self.h.get(h, {}).get(k)
    return StampedRedis()


def test_a_stale_country_table_is_never_served_as_fresh(scan_env):
    rc = scan_env
    rc.kv['investo:countries'] = json.dumps([{'code': 'CN', 'risk_breakdown': {'corruption': 59.6}}])

    def dated(hours):
        rc.h[catalog.INVESTO_STAMPS_KEY] = {'investo:countries': json.dumps(
            {'computed_at': (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()})}
    agg = sa.SignalAggregator()
    dated(1)
    fresh = agg.scan(rc, persist=True)
    assert agg._geo_parts['GOLD']['corruption'] == 59.6
    readings = fresh['v2_observation']['readings']
    assert readings['investo_withheld'] == [] and 'corruption' not in readings['geo_carried']
    # Table périmée : la dernière valeur fraîche est reportée avec son âge (règle S3c, 24 h pour la corruption)
    dated(5)
    carried = agg.scan(rc, persist=True)['v2_observation']['readings']
    assert agg._geo_parts['GOLD']['corruption'] == 59.6 and 'corruption' in carried['geo_carried']
    assert carried['investo_withheld'] == []
    # Sans valeur fraîche en mémoire : la couche corruption est retirée, elle seule ; l'actif reste évalué
    rc.h.pop(sa.GEO_CARRY_KEY, None)
    stale = agg.scan(rc, persist=True)
    assert agg._geo_parts['GOLD']['corruption'] is None and set(agg._geo_parts['GOLD']) > {'corruption'}
    assert stale['v2_observation']['readings']['investo_withheld'] == ['countries']


def test_the_investo_meter_dates_and_versions_what_the_trade_bot_reads():
    from Flask.modules.investo_meter import service as S
    from Flask.modules.investo_meter.tests.test_service import make_service
    svc = make_service()
    svc._redis = Redis()
    svc._redis_write('investo:facteur_z', FZ, ttl=10800)
    svc._redis_write('investo:assets:all', [], ttl=600)                         # non lue par le Trade-Bot : pas datée
    stamps = svc._redis.h[S.INVESTO_STAMPS_KEY]
    assert set(stamps) == {'investo:facteur_z'}
    entry = json.loads(stamps['investo:facteur_z'])
    assert entry['version'] == f'{S.INVESTO_CONTRACT_VERSION}+{S.RISK_FORMULA_VERSION}' and entry['ttl'] == 10800
    assert S.INVESTO_STAMPS_KEY == catalog.INVESTO_STAMPS_KEY
    assert all((catalog.source(k) or catalog.Source('', 0)).stamped for k in S.INVESTO_STAMPED_KEYS)
    env = catalog.read(svc._redis, 'investo:facteur_z')
    assert env.status == 'measured' and env.age_s is not None and env.age_s < 60


# ── Couverture des scénarios dans le moteur v2 ────────────────────────────────────────────────────────────────────

def _inputs(**over):
    base = {'ta': None, 'change_pct': None, 'news': None, 'z': {}, 'geo_z': None, 'scenarios': {}, 'icr_tension': None,
            'lsi_score': None, 'real_rate_10y': None, 'supply_hhi': None}
    base.update(over)
    return base


def _gt(scenarios):
    cs = e.compute_contributions('GOLD', {'class': 'commodity_future'}, _inputs(scenarios=scenarios))
    return next(c for c in cs if c['key'] == 'game_theory')


def test_a_scenario_missing_half_its_sources_weighs_half():
    full = _gt({'kashmir': {'z': 2.0, 'ignorance': 0.2, 'coverage': 1.0}})
    half = _gt({'kashmir': {'z': 2.0, 'ignorance': 0.2, 'coverage': 0.5}})
    legacy = _gt({'kashmir': {'z': 2.0, 'ignorance': 0.2}})                    # résumé antérieur à S3b
    assert half['value'] == pytest.approx(full['value'] / 2) and legacy['value'] == pytest.approx(full['value'])
    # Ce qui n'est pas observé compte dans l'ignorance qui réduit la taille des positions (B-1)
    assert full['ignorance'] == pytest.approx(0.2) and half['ignorance'] == pytest.approx(1 - 0.8 * 0.5)
    assert 'couv.=50%' in half['detail'] and 'couv.' not in full['detail']


def test_the_scan_reads_each_scenario_coverage():
    from Flask.modules.tradebot import v2_inputs

    class R:
        def __init__(self, kv):
            self.kv = kv

        def get(self, k):
            return self.kv.get(k)

        def mget(self, keys):
            return [self.kv.get(k) for k in keys]
    rc = R({'game_theory:ormuz:latest': json.dumps({'escalation_belief': 0.4, 'escalation_plausibility': 0.6,
                                                    'ds_ignorance': 0.2, 'data_coverage': 0.75,
                                                    'missing_sources': ['ais_transit', 'lsi_composite']})})
    readings = v2_inputs.global_readings(rc, {})
    assert readings['scenarios']['ormuz']['coverage'] == 0.75
    assert readings['scenarios']['ormuz']['missing'] == ['ais_transit', 'lsi_composite']
