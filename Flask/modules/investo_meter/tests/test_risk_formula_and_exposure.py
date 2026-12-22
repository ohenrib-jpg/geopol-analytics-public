"""
Audit du 14 octobre 2026 : formule du risque pays publiée (E-1) et exposition pays honnête (F-2).
"""

import json

import pytest

from Flask.modules.economic.services import ticker_classifier as tc
from Flask.modules.economic.services import ticker_registry as reg
from Flask.modules.investo_meter.service import (RISK_COMPONENTS, RISK_FORMULA_VERSION, RISK_WEIGHTS,
                                                 risk_formula_view)
from Flask.modules.investo_meter.tests.test_service import make_service, put


# ── E-1 : formule versionnée, poids effectifs, couverture ─────────────────────────────────────────────────────────────

def test_the_nominal_weights_sum_to_one_and_the_formula_is_versioned():
    assert abs(sum(RISK_WEIGHTS.values()) - 1.0) < 1e-9 and RISK_FORMULA_VERSION == 'r1'
    assert [c[0] for c in RISK_COMPONENTS] == ['secu', 'macro', 'conflict', 'energy', 'stress', 'travel', 'fear_greed']


def test_missing_components_are_published_with_the_effective_weights_of_the_others():
    view = risk_formula_view({'secu': (40.0, 0.40), 'conflict': (20.0, 0.10)}, 'partial', 1.04)
    rows = {r['id']: r for r in view['components']}
    assert view['coverage'] == 0.5 and view['version'] == 'r1' and view['z_modulator'] == 1.04
    assert rows['secu']['effective_weight'] == 0.8 and rows['conflict']['effective_weight'] == 0.2
    assert rows['macro'] == dict(rows['macro'], status='missing', value=None, effective_weight=0.0)
    assert abs(sum(r['effective_weight'] for r in view['components']) - 1.0) < 1e-9


def test_a_fallback_score_publishes_no_measured_component():
    view = risk_formula_view({'stress': (90.0, 0.05)}, 'fallback')
    assert view['coverage'] == 0.0 and all(r['status'] == 'missing' for r in view['components'])


def test_each_country_score_carries_its_formula():
    svc = make_service()
    put(svc, 'sec:local_conflicts:7_1', {'features': [{'properties': {'location': 'Jerusalem', 'tension_score': 80}}]})
    put(svc, 'stress:index', {'score': 50})
    put(svc, 'travel:advisories:latest', {'IL': {'level': 3}})
    assessment = svc._country_risk_assessment('IL')
    assert (assessment['score'], assessment['source']) == svc._get_country_risk('IL')
    rows = {r['id']: r for r in assessment['formula']['components']}
    assert rows['conflict']['status'] == rows['travel']['status'] == rows['stress']['status'] == 'measured'
    assert assessment['formula']['coverage'] == pytest.approx(0.20)
    assert rows['conflict']['effective_weight'] == pytest.approx(0.5)


def test_the_risk_formula_route_publishes_the_rules_and_each_country(monkeypatch):
    from flask import Flask
    from Flask.modules.investo_meter import routes as ir

    svc = make_service()
    put(svc, 'investo:countries', [{'code': 'FR', 'risk': 20,
                                    'risk_formula': risk_formula_view({'secu': (20.0, 0.4)}, 'partial')}])
    app = Flask(__name__)
    app.register_blueprint(ir.create_investo_meter_blueprint(None, svc))
    data = app.test_client().get('/investo-meter/api/risk-formula').get_json()
    assert data['version'] == 'r1' and len(data['components']) == 7 and 'STRUCTURELLE' in data['heatmap_base']
    assert data['countries']['FR']['coverage'] == 0.4


# ── F-2 : exposition pays inconnue plutôt que « US » ──────────────────────────────────────────────────────────────────

def test_an_unknown_country_is_no_longer_the_united_states():
    stock = tc.classify_ticker('ZZZQ', {'quoteType': 'EQUITY'})
    assert stock['country_expo'] == [] and stock['expo_status'] == 'unknown'
    etf = tc.classify_ticker('ZZZE', {'quoteType': 'ETF'})
    assert etf['country_expo'] == [] and etf['expo_status'] == 'unknown'
    known = tc.classify_ticker('BP', {'quoteType': 'EQUITY', 'country': 'United Kingdom'})
    assert known['country_expo'] == ['GB'] and known['expo_status'] == 'known'
    assert tc.classify_ticker('BTC-USD', {'quoteType': 'CRYPTOCURRENCY'})['expo_status'] == 'global'
    assert tc.exposure_status('commodity_future', []) == 'global'


def test_legacy_us_defaults_are_settled_from_the_cached_profile():
    legacy = {'country_expo': '["US"]', 'classification_source': 'yfinance_auto', 'asset_class': 'stock'}
    assert tc.legacy_us_default(legacy)
    assert not tc.legacy_us_default(dict(legacy, classification_source='manual'))
    assert not tc.legacy_us_default(dict(legacy, expo_status='known'))
    assert not tc.legacy_us_default(dict(legacy, country_expo='["GB"]'))
    assert tc.exposure_from_profile('ZZZQ', 'stock', {'quote_type': 'EQUITY', 'country': ''}) == ([], 'unknown')
    assert tc.exposure_from_profile('ZZZQ', 'stock', {'quote_type': 'EQUITY', 'country': 'United States'}) == (['US'], 'known')
    assert tc.exposure_from_profile('ZZZQ', 'stock', None) is None          # sans profil : à revérifier sur yFinance
    assert tc.exposure_from_profile('ZZ=F', 'commodity_future', None) == ([], 'global')


def test_the_exposure_coverage_alerts_beyond_five_percent():
    entries = ([{'ticker': f'K{i}', 'asset_class': 'stock', 'expo_status': 'known'} for i in range(18)]
               + [{'ticker': 'U1', 'asset_class': 'etf', 'expo_status': 'unknown'},
                  {'ticker': 'L1', 'asset_class': 'stock', 'expo_status': 'unverified'},
                  {'ticker': 'BTC-USD', 'asset_class': 'crypto', 'expo_status': 'global'}])
    cov = reg.exposure_coverage(entries)
    assert (cov['assets'], cov['unknown'], cov['unverified']) == (20, 1, 1)
    assert cov['share_unknown'] == 0.05 and not cov['alert'] and cov['unknown_tickers'] == ['U1']
    entries.append({'ticker': 'U2', 'asset_class': 'stock', 'expo_status': 'unknown'})
    assert reg.exposure_coverage(entries)['alert']


def test_the_registry_reports_the_exposure_status_of_old_entries():
    assert reg._expo_status({'country_expo': '["US"]', 'classification_source': 'yfinance_auto',
                             'asset_class': 'stock'}, ['US']) == 'unverified'
    assert reg._expo_status({'classification_source': 'manual', 'asset_class': 'stock'}, ['US']) == 'known'
    assert reg._expo_status({'asset_class': 'etf'}, []) == 'unknown'
    assert reg._expo_status({'expo_status': 'global', 'asset_class': 'crypto'}, []) == 'global'


def test_an_asset_without_known_country_has_no_geo_score():
    svc = make_service()
    put(svc, 'investo:heatmap', {'US': {'tech': 60}})
    svc._load_registry_assets = lambda: [
        {'ticker': 'ZZZQ', 'name': 'Inconnue', 'cls': 'stock', 'ccy': 'USD', 'sector': 'tech', 'expo': []},
        {'ticker': 'AAPL', 'name': 'Apple', 'cls': 'stock', 'ccy': 'USD', 'sector': 'tech', 'expo': ['US']}]
    svc._get_yfinance = lambda: None
    assets = {a['ticker']: a for a in svc.get_assets(force=True)}
    assert assets['ZZZQ']['geoScore'] is None and assets['AAPL']['geoScore'] == 60


class _RegistryRedis:
    """Le registre des tickers : un ensemble trié et une fiche par ticker."""

    def __init__(self, metas):
        self.zset = {tk: 1_900_000_000.0 for tk in metas}
        self.hashes = {reg.META_PREFIX + tk: dict(m) for tk, m in metas.items()}
        self.kv = {}

    def zrange(self, key, a, b):
        return list(self.zset)

    def zrangebyscore(self, key, lo, hi, withscores=False):
        return list(self.zset.items()) if withscores else list(self.zset)

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def hset(self, key, field=None, value=None, mapping=None):
        h = self.hashes.setdefault(key, {})
        if mapping:
            h.update(mapping)
        if field is not None:
            h[field] = value

    def hdel(self, key, field):
        self.hashes.get(key, {}).pop(field, None)

    def setex(self, key, ttl, value):
        self.kv[key] = value


def test_the_classification_pass_settles_the_legacy_us_defaults_without_network(monkeypatch):
    pytest.importorskip('celery')
    import Flask.utils.redis_cache as rc_mod
    from Flask.tasks import ticker_tasks

    metas = {
        # Ancien défaut : profil en cache sans pays → inconnu
        'ZZZQ': {'sector': 'tech', 'asset_class': 'stock', 'country_expo': '["US"]',
                 'classification_source': 'yfinance_auto', 'taxonomy_v': str(tc.TAXONOMY_VERSION)},
        # Vrai pays américain dans le profil → confirmé
        'AAPL': {'sector': 'tech', 'asset_class': 'stock', 'country_expo': '["US"]',
                 'classification_source': 'yfinance_auto', 'taxonomy_v': str(tc.TAXONOMY_VERSION)},
        # Classement manuel : jamais touché
        'MANU': {'sector': 'tech', 'asset_class': 'stock', 'country_expo': '["US"]',
                 'classification_source': 'manual', 'taxonomy_v': str(tc.TAXONOMY_VERSION)},
    }
    profiles = {'ticker:profile:ZZZQ': {'fundamentals': {'quote_type': 'EQUITY', 'country': ''}},
                'ticker:profile:AAPL': {'fundamentals': {'quote_type': 'EQUITY', 'country': 'United States'}}}
    r = _RegistryRedis(metas)
    monkeypatch.setattr(rc_mod, 'redis_conn', lambda: r)
    monkeypatch.setattr(rc_mod, 'redis_get', lambda key: profiles.get(key))
    monkeypatch.setattr(reg, '_redis', lambda: r)
    monkeypatch.setattr(reg, 'redis_get', lambda key: None)
    out = ticker_tasks.classify_unclassified_tickers.run(limit=0)
    meta = lambda tk: r.hashes[reg.META_PREFIX + tk]                       # noqa: E731
    assert json.loads(meta('ZZZQ')['country_expo']) == [] and meta('ZZZQ')['expo_status'] == 'unknown'
    assert json.loads(meta('AAPL')['country_expo']) == ['US'] and meta('AAPL')['expo_status'] == 'known'
    assert meta('MANU')['country_expo'] == '["US"]' and 'expo_status' not in meta('MANU')
    assert out['expo_fixed'] == ['ZZZQ:unknown'] and out['attempts'] == 0
    coverage = json.loads(r.kv[reg.EXPO_COVERAGE_KEY])
    assert coverage['unknown_tickers'] == ['ZZZQ'] and coverage['assets'] == 3
