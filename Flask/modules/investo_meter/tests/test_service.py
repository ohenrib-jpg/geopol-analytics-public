"""
Tests du service Investo-meter (sans Redis ni base reels).

FakeRedis implemente le sous-ensemble utilise par le service ; la base est
remplacee par des doubles qui renvoient des lignes preparees.
"""

import json
import types
from datetime import datetime, timedelta

import pytest

from Flask.modules.investo_meter.service import InvestoMeterService, SECTORS


class FakeRedis:
    def __init__(self):
        self.data, self.hashes, self.ttls, self.zsets = {}, {}, {}, {}

    def ping(self):
        return True

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        if ex:
            self.ttls[key] = ex
        return True

    def zadd(self, key, mapping, xx=False):
        z = self.zsets.setdefault(key, {})
        for member, score in mapping.items():
            if xx and member not in z:
                continue
            z[member] = score

    def setex(self, key, ttl, value):
        self.data[key] = value
        self.ttls[key] = ttl

    def delete(self, *keys):
        for k in keys:
            self.data.pop(k, None)

    def ttl(self, key):
        return self.ttls.get(key, -1)

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    def zcard(self, key):
        return 0

    def scan_iter(self, pattern, count=100):
        prefix = pattern.rstrip('*')
        return [k for k in list(self.data) if k.startswith(prefix)]

    def pipeline(self):
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, r):
        self.r, self.ops = r, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def watch(self, key):
        pass

    def get(self, key):
        return self.r.get(key)

    def multi(self):
        pass

    def setex(self, key, ttl, value):
        self.ops.append((key, ttl, value))

    def execute(self):
        for key, ttl, value in self.ops:
            self.r.setex(key, ttl, value)


def make_service(db=None):
    # Pas de connexion au vrai Redis : le client est remplace par FakeRedis
    original = InvestoMeterService._connect_redis
    InvestoMeterService._connect_redis = lambda self: None
    try:
        svc = InvestoMeterService(types.SimpleNamespace(db_manager=db))
    finally:
        InvestoMeterService._connect_redis = original
    svc._redis = FakeRedis()
    # Tests hermétiques : sans donnée en cache, le risque pays interrogeait en direct la BRI et le FMI (réseau), et le
    # résultat dépendait de la machine de test
    svc._get_bis_connector = lambda: None
    svc._get_imf_connector = lambda: None
    return svc


def put(svc, key, value):
    svc._redis.setex(key, 3600, json.dumps(value))


class TestPortfolio:
    def test_unpriced_asset_does_not_crash(self):
        svc = make_service()
        put(svc, 'investo:assets:all', [
            {'ticker': 'AAA', 'name': 'A', 'sector': 'semi', 'price': 10.0, 'chg': 2.0, 'geoScore': 40},
            {'ticker': 'BBB', 'name': 'B', 'sector': 'energy', 'price': None, 'chg': None, 'geoScore': None},
        ])
        result = svc.get_portfolio(['aaa', 'BBB', 'AAA'])
        assert [a['ticker'] for a in result['assets']] == ['AAA', 'BBB']
        assert result['summary']['avg_change'] == 2.0
        assert result['summary']['avg_geo_risk'] == 40


class TestAlerts:
    def test_missing_facteur_z_keeps_other_sectors(self):
        svc = make_service()
        put(svc, 'investo:facteur_z', [
            {'id': 'energy', 'z': None},
            {'id': 'semi', 'z': 2.3, 'interp': 'x'},
        ])
        alerts = svc._fetch_alerts()
        assert [a['id'] for a in alerts if a['source'] == 'Facteur Z'] == ['fz-semi']

    def test_quant_lab_dict_scores(self):
        svc = make_service()
        put(svc, 'economic:carry_trade:signals', {'cpi': {'score': 85, 'level': 'HIGH'}})
        put(svc, 'economic:market_regime:signals', {'composite_score': 70, 'regime': 'risk_off'})
        put(svc, 'economic:concentration:signals', {'concentration_score': {'score': 90}})
        ids = {a['id'] for a in svc._fetch_alerts()}
        assert {'quant-carry', 'quant-regime', 'quant-concentration'} <= ids

    def test_conflict_alerts_carry_country(self):
        svc = make_service()
        put(svc, 'map:conflicts:geojson', {'features': [
            {'properties': {'country': 'Israel', 'title': 'Missile strike', 'fatalities': 12,
                            'tone': -7, 'id': 'e1', 'source': 'GDELT'}},
            {'properties': {'country': 'Atlantis', 'title': 'x'}},
        ]})
        conflict = [a for a in svc._fetch_alerts() if a['id'].startswith('conflict-')]
        assert len(conflict) == 1
        assert conflict[0]['country'] == 'IL' and conflict[0]['severity'] == 'critical'
        assert conflict[0]['sector'] == 'defense'


class TestMacroHelpers:
    def test_fred_history_keeps_latest_points_in_order(self):
        obs = [{'value': v} for v in range(30, 0, -1)]  # plus recent en premier
        hist = InvestoMeterService._fred_history(obs, n=24)
        assert hist[-1] == 30 and hist[0] == 7 and len(hist) == 24

    def test_guess_sector_uses_whole_words(self):
        svc = make_service()
        assert svc._guess_sector('Gaza ceasefire talks') == ''
        assert svc._guess_sector('Oil tanker seized') == 'energy'


class TestCountryRisk:
    def test_global_indicators_alone_use_fallback(self):
        svc = make_service()
        put(svc, 'stress:index', {'score': 90})
        put(svc, 'economic:market_fear_greed:latest', {'value': 10})
        score, source = svc._get_country_risk('FR')
        assert source == 'fallback'

    def test_conflict_zone_word_match(self):
        svc = make_service()
        put(svc, 'sec:local_conflicts:7_1', {'features': [
            {'properties': {'location': 'Jerusalem', 'tension_score': 80}}]})
        put(svc, 'stress:index', {'score': 50})
        # 'usa' ne doit plus trouver "jerusalem" : les Etats-Unis restent sans conflit
        score_us, source_us = svc._get_country_risk('US')
        score_il, source_il = svc._get_country_risk('IL')
        assert source_us == 'fallback'
        assert source_il != 'fallback'


class FakeDB:
    """Base factice : renvoie des lignes selon un predicat sur la requete."""

    def __init__(self, responder):
        self.responder = responder
        self.queries = []

    def execute_query(self, sql, params=()):
        self.queries.append((sql, params))
        return self.responder(sql, params)


class TestFacteurZ:
    def test_no_rows_is_unavailable_not_aligned(self):
        db = FakeDB(lambda sql, params: [(None, 0)])
        svc = make_service(db)
        result = svc.get_facteur_z(force=True)
        assert all(item['z'] is None and item.get('source') == 'unavailable' for item in result)

    def test_force_bypasses_cache(self):
        db = FakeDB(lambda sql, params: [(0.2, 5)] if 'articles' in sql else [(0.6, 5)])
        svc = make_service(db)
        put(svc, 'investo:facteur_z', [{'id': 'old'}])
        assert svc.get_facteur_z() == [{'id': 'old'}]
        fresh = svc.get_facteur_z(force=True)
        # rss 0.2 → 60/100, social 0.6 → 80/100 : z = (80 - 60) / 20
        assert fresh[0]['z'] == 1.0

    @pytest.mark.parametrize('rss,social,z,key,text', [
        (-0.4, 0.4, 2.0, 'fz_social_ahead', 'en avance sur la presse'),
        (0.0, 0.3, 0.75, 'fz_slight_social', "léger excès d'optimisme social"),
        (0.2, 0.2, 0.0, 'fz_aligned', 'alignés'),
        (0.3, 0.0, -0.75, 'fz_slight_press', 'un peu moins positifs que la presse'),
        (0.4, -0.4, -2.0, 'fz_press_negative', 'nettement moins positifs que la presse'),
    ])
    def test_interpretation_follows_the_sign_of_z(self, rss, social, z, key, text):
        """z = (social − presse) / 20 : z < 0 veut dire réseaux MOINS positifs que la presse. Les textes de z < 0 disaient
        « presse plus négative que le social » (l'inverse) jusqu'au 15 octobre 2026."""
        db = FakeDB(lambda sql, params: [(rss, 5)] if 'articles' in sql else [(social, 5)])
        item = make_service(db).get_facteur_z(force=True)[0]
        assert item['z'] == z and item['interp_key'] == key and text in item['interp'].lower()
        assert 'presse plus négative' not in item['interp'].lower() and 'scepticisme de la presse' not in item['interp'].lower()

    def test_queries_use_word_boundaries(self):
        db = FakeDB(lambda sql, params: [(0.1, 3)])
        svc = make_service(db)
        svc.get_facteur_z(force=True)
        sql, params = db.queries[0]
        assert '~*' in sql and params[0].startswith('(\\m')


class TestUserPrefs:
    def test_invalid_numbers_are_ignored(self):
        svc = make_service()
        assert svc.save_user_settings(1, {'tab': 'marches', 'filters': {'riskMin': 'abc', 'riskMax': 1e999}})
        saved = json.loads(svc._redis.get('investo:user:1:settings'))
        assert 'filters' not in saved

    def test_panels_are_saved_and_filtered(self):
        svc = make_service()
        svc.save_user_settings(1, {'hiddenPanels': ['alerts', 'bogus'],
                                   'panelOrder': {'situation': ['alerts', 'heatmap', 'x']}})
        saved = json.loads(svc._redis.get('investo:user:1:settings'))
        assert saved['hiddenPanels'] == ['alerts']
        assert saved['panelOrder'] == {'situation': ['alerts', 'heatmap']}

    def test_portfolio_rejects_nan(self):
        svc = make_service()
        svc.save_user_portfolio(1, [{'ticker': 'AAA', 'qty': float('nan'), 'avg': 1},
                                    {'ticker': 'BBB', 'qty': 2, 'avg': None}])
        saved = json.loads(svc._redis.get('investo:user:1:portfolio'))
        assert saved == [{'ticker': 'BBB', 'qty': 2.0, 'avg': None}]


class TestReports:
    def test_unknown_sector_rejected_before_llm(self):
        svc = make_service()
        assert svc.generate_investment_report(topic='sector', sector='nope')['success'] is False

    def test_store_report_keeps_history(self):
        svc = make_service()
        for i in range(3):
            svc._store_report({'id': i})
        history = json.loads(svc._redis.get('investo:reports:history'))
        assert [r['id'] for r in history] == [2, 1, 0]


def test_sectors_have_unique_ids():
    ids = [s['id'] for s in SECTORS]
    assert len(ids) == len(set(ids))


class TestRegistryActivity:
    def test_touch_is_throttled_and_never_registers(self):
        from Flask.modules.economic.services.ticker_registry import ZSET_KEY
        svc = make_service()
        svc._redis.zsets[ZSET_KEY] = {'AAA': 1.0}
        svc._touch_tickers(['aaa', 'ZZZ'])
        first = svc._redis.zsets[ZSET_KEY]['AAA']
        assert first > 1.0 and 'ZZZ' not in svc._redis.zsets[ZSET_KEY]
        svc._touch_tickers(['AAA'])  # moins d'une heure : pas de nouvelle ecriture
        assert svc._redis.zsets[ZSET_KEY]['AAA'] == first


class TestInsightContext:
    def test_context_uses_board_data(self):
        svc = make_service()
        put(svc, 'investo:countries', [{'label': 'Iran', 'risk': 81, 'riskDelta': 6.5},
                                       {'label': 'France', 'risk': 30, 'riskDelta': 0}])
        put(svc, 'investo:alerts', [{'title': 'Missile strike', 'severity': 'critical', 'country': 'IL'}])
        ctx = svc._insight_context()
        assert any('Iran 81/100' in c for c in ctx)
        assert any('Missile strike (IL)' in c for c in ctx)


class TestClassifier:
    def test_country_map_uses_real_codes(self):
        from Flask.modules.economic.services.ticker_classifier import classify_ticker
        assert classify_ticker('BP', {'quoteType': 'EQUITY', 'country': 'United Kingdom'})['country_expo'] == ['GB']
        assert classify_ticker('INFY', {'quoteType': 'EQUITY', 'country': 'India'})['country_expo'] == ['IN']
        # Perou suivi depuis le 10 octobre 2026 : son propre code, plus le proxy chilien
        assert classify_ticker('BAP', {'quoteType': 'EQUITY', 'country': 'Peru'})['country_expo'] == ['PE']
        # hors referentiel : proxy regional explicite
        assert classify_ticker('THYAO.IS', {'quoteType': 'EQUITY', 'country': 'Turkey'})['country_expo'] == ['GR']

    def test_unknown_future_is_not_energy(self):
        from Flask.modules.economic.services.ticker_classifier import classify_ticker
        assert classify_ticker('ES=F')['sector'] == 'finance'
        assert classify_ticker('XYZ=F')['sector'] == 'other'


class TestTechSector:
    def test_classifier_splits_tech_and_semis(self):
        from Flask.modules.economic.services.ticker_classifier import classify_ticker
        msft = classify_ticker('MSFT', {'quoteType': 'EQUITY', 'sector': 'Technology',
                                        'industry': 'Software - Infrastructure', 'country': 'United States'})
        nvda = classify_ticker('NVDA', {'quoteType': 'EQUITY', 'sector': 'Technology',
                                        'industry': 'Semiconductors', 'country': 'United States'})
        wmt = classify_ticker('WMT', {'quoteType': 'EQUITY', 'sector': 'Consumer Defensive',
                                      'industry': 'Discount Stores', 'country': 'United States'})
        assert (msft['sector'], nvda['sector'], wmt['sector']) == ('tech', 'semi', 'consumer')
        assert msft['taxonomy_v'] == 2

    def test_sector_etfs(self):
        from Flask.modules.economic.services.ticker_classifier import classify_ticker
        assert classify_ticker('XLK', {'quoteType': 'ETF'})['sector'] == 'tech'
        assert classify_ticker('XLF', {'quoteType': 'ETF'})['sector'] == 'finance'

    def test_service_mapping_and_heatmap(self):
        from Flask.modules.investo_meter.service import HEATMAP_BASE
        assert InvestoMeterService._map_yf_sector('Technology', 'Consumer Electronics') == 'tech'
        assert InvestoMeterService._map_yf_sector('Technology', 'Semiconductors') == 'semi'
        assert InvestoMeterService._map_yf_sector('Communication Services', 'Electronic Gaming & Multimedia') == 'telecom'
        us = HEATMAP_BASE['US']
        assert us['tech'] == round(0.6 * us['telecom'] + 0.4 * us['semi'])
        assert all('tech' in v for v in HEATMAP_BASE.values())
        assert 'tech' in {s['id'] for s in SECTORS}


class FakeYF:
    def __init__(self, quotes):
        self.quotes = quotes

    def get_any_symbol_price(self, symbol):
        q = self.quotes.get(symbol)
        return {'success': q is not None, 'current_price': q}


class TestFxRates:
    def test_rates_are_inverted_and_kept_on_failure(self):
        svc = make_service()
        svc.ctx.yfinance_connector = FakeYF({'EURUSD=X': 1.25, 'EURGBP=X': 0.8})
        fx = svc.get_fx_rates(force=True)
        assert fx['rates']['USD'] == 0.8 and fx['rates']['GBP'] == 1.25 and fx['rates']['EUR'] == 1.0
        # la paire GBP echoue au run suivant : le dernier taux connu est conserve
        svc.ctx.yfinance_connector = FakeYF({'EURUSD=X': 1.0})
        fx = svc.get_fx_rates(force=True)
        assert fx['rates']['USD'] == 1.0 and fx['rates']['GBP'] == 1.25
