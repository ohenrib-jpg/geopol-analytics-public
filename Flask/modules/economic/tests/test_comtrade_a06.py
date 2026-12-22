"""
COMTRADE honnête et alertes commerciales calibrées (audit du 14/10/2026, A06 ; plan du 15/10/2026, T4).

Le connecteur transformait une panne en zéros (une réponse d'échec est un dict, donc « vraie »), envoyait tel quel
un pays inconnu à l'API, n'avait aucun cache en production et ne passait pas par le gouverneur de quotas. Les alertes
de la page n'étaient pas calculées. Le signal COMTRADE du dossier super-cycle du Trade-Bot ne s'allumait jamais.
"""

import json
import math
import sqlite3
from datetime import datetime, timezone

import pytest

from Flask.modules.economic import import_growth, trade_alerts
from Flask.modules.economic.connectors.comtrade import ComtradeConnector
from Flask.modules.economic.services.trade_service import TradeService


class FakeRedis:
    def __init__(self):
        self.data, self.ttl = {}, {}

    def get(self, k):
        return self.data.get(k)

    def mget(self, keys):
        return [self.data.get(k) for k in keys]

    def setex(self, k, ttl, v):
        self.data[k], self.ttl[k] = v, ttl

    def exists(self, k):
        return 1 if k in self.data else 0

    def delete(self, k):
        self.data.pop(k, None)


class SqliteManager:
    """Base économique simulée (SQLite ; en production PostgreSQL via PgConnection)."""
    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


class Response:
    def __init__(self, status, payload=None, text=''):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        return self._payload


@pytest.fixture
def connector(monkeypatch):
    monkeypatch.setattr(ComtradeConnector, 'REQUEST_DELAY', 0)
    monkeypatch.setattr('Flask.modules.economic.connectors.comtrade.time.sleep', lambda s: None)
    monkeypatch.setattr(ComtradeConnector, '_DB_READY', False)
    monkeypatch.setattr('Flask.modules.tradebot.quota_governor.may_call', lambda provider, critical=False: True)
    c = ComtradeConnector(config={'api_keys': ['k']}, redis_client=FakeRedis())
    c.calls = []
    return c


def _serve(c, handler):
    def get(url, params=None, timeout=None):
        c.calls.append(dict(params or {}))
        return handler(params or {})
    c.session.get = get


def _flow(value, flow, partner=0):
    return {'flowCode': flow, 'primaryValue': value, 'partnerCode': partner}


# ── Connecteur ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_countries_resolve_through_the_official_reporters_table():
    assert ComtradeConnector.reporter_code('FR') == '251'
    assert ComtradeConnector.reporter_code('fra') == '251'
    assert ComtradeConnector.reporter_code('251') == '251'
    assert ComtradeConnector.reporter_code('IN') == '699'          # Inde : 699 (356 a expiré en 1974)
    assert ComtradeConnector.reporter_code('DE') == '276'          # 280 (RFA d'avant 1990) a expiré
    assert ComtradeConnector.reporter_code('EU27') == '97'
    assert ComtradeConnector.reporter_code('TW') == '490'          # « Other Asia, nes »
    assert ComtradeConnector.reporter_code('ZZ') is None and ComtradeConnector.reporter_code('Atlantis') is None


def test_an_unknown_country_is_refused_without_calling_the_api(connector):
    _serve(connector, lambda p: Response(200, {'data': []}))
    out = connector.get_trade_by_cn('280530', 'Atlantis', 2025)
    assert out['success'] is False and out['error_type'] == 'unknown_reporter' and connector.calls == []


def test_a_failed_flow_is_missing_not_zero(connector):
    """La panne d'un flux (ici les exportations, quota) n'est plus comptée à zéro : valeur absente, partielle."""
    _serve(connector, lambda p: Response(200, {'data': [_flow(5e6, 'M')]}) if p['flowCode'] == 'M'
           else Response(429))
    out = connector.get_trade_by_cn('280530', 'FR', 2025)
    assert out['success'] is True and out['partial'] is True and out['missing_flows'] == ['exports']
    assert out['imports'] == 5.0 and out['exports'] is None
    assert out['trade_balance'] is None and out['dependency_ratio'] is None


def test_both_flows_failing_is_a_failure_not_an_empty_success(connector):
    _serve(connector, lambda p: Response(429))
    out = connector.get_trade_by_cn('280530', 'FR', 2025)
    assert out['success'] is False and out['unavailable'] is True and out['error_type'] == 'rate_limit'


def test_no_line_in_either_direction_is_not_a_measured_zero(connector):
    """Aucune ligne dans les deux sens : année pas encore déclarée (ou produit absent) — pas un commerce nul."""
    _serve(connector, lambda p: Response(200, {'data': []}))
    out = connector.get_trade_by_cn('280530', 'FR', 2025)
    assert out['success'] is False and out['unavailable'] is True and out['error_type'] == 'no_record'


def test_no_line_in_one_direction_of_a_declared_year_is_a_flagged_zero(connector):
    _serve(connector, lambda p: Response(200, {'data': [_flow(2e6, 'M')]} if p['flowCode'] == 'M' else {'data': []}))
    out = connector.get_trade_by_cn('280530', 'FR', 2025)
    assert out['success'] is True and out['partial'] is False and out['exports'] == 0.0
    assert out['no_record_flows'] == ['exports'] and out['trade_balance'] == -2.0


def test_the_world_partner_is_not_a_supplier(connector):
    """partnerCode arrive en entier : 0 (« Monde ») devenait l'unique fournisseur, HHI fabriqué à 1."""
    _serve(connector, lambda p: Response(200, {'data': [_flow(3e6, 'M', partner=0)]}))
    out = connector.get_trade_data('251', '280530', 2025, flow_code='M')
    assert out['imports'] == 3.0 and out['import_sources'] == {}


def test_a_world_only_answer_no_longer_gives_a_maximal_concentration(connector):
    """Avant : le « Monde » unique fournisseur → HHI 1,0 (quatre fois le seuil neutre de 0,25), lu par
    flux:hhi:latest dans la conviction du v2 et le signal super-cycle du v1. Maintenant : pas de série."""
    from Flask.fluxStrategiques.indicators.hhi import HHITemporalAnalyzer
    _serve(connector, lambda p: Response(200, {'data': [_flow(4e6, p['flowCode'], partner=0)]}))
    out = HHITemporalAnalyzer(connector).get_temporal_hhi('280530', reporter='FR', start_year=2022, end_year=2023)
    assert out['success'] is False and out['series'] == []


def test_a_region_names_its_missing_countries_and_does_not_count_them(connector):
    def handler(p):
        if p['reporterCode'] == '276':
            return Response(503)                                    # l'Allemagne en panne
        return Response(200, {'data': [_flow(1e6, p['flowCode'])]})
    _serve(connector, handler)
    out = connector.get_trade_by_cn('280530', 'EU27', 2025)
    assert out['success'] is True and out['partial'] is True and out['coverage']['missing'] == ['276']
    assert out['imports'] == 5.0 and out['exports'] == 5.0                 # 5 pays mesurés, pas 6 dont un à zéro
    assert out['data_source']['confidence'] == 'partial'


def test_a_region_with_no_country_measured_fails(connector):
    _serve(connector, lambda p: Response(429))
    out = connector.get_trade_by_cn('280530', 'EU27', 2025)
    assert out['success'] is False and out['unavailable'] is True and out['coverage']['imports'] == []


def test_the_all_products_balance_publishes_its_coverage(connector):
    def handler(p):
        if p['cmdCode'] == '270900':
            return Response(200, {'data': [_flow(9e6, p['flowCode'])]})
        return Response(400)                        # refus propre à ce produit (un 429 couperait tout)
    _serve(connector, handler)
    out = connector.get_trade_balance('FR', 'all', '2025')
    assert out['success'] is True and out['partial'] is True
    assert out['coverage'] == {'requested': 4, 'measured': 1, 'missing': ['280530', '280519', '854231']}
    assert out['products']['280530'] is None and out['products']['270900']['balance'] == 0.0


def test_the_all_products_balance_fails_when_nothing_is_measured(connector):
    _serve(connector, lambda p: Response(429))
    out = connector.get_trade_balance('FR', 'all', '2025')
    assert out['success'] is False and out['unavailable'] is True and out['coverage']['measured'] == 0


def test_every_http_call_goes_through_the_quota_governor(connector, monkeypatch):
    monkeypatch.setattr('Flask.modules.tradebot.quota_governor.may_call', lambda provider, critical=False: False)
    _serve(connector, lambda p: Response(200, {'data': [_flow(1e6, 'M')]}))
    out = connector.get_trade_data('251', '280530', 2025, flow_code='M')
    assert out['success'] is False and out['error_type'] == 'quota' and connector.calls == []


def test_answers_are_cached_in_redis_with_a_ttl_in_seconds(connector):
    _serve(connector, lambda p: Response(200, {'data': [_flow(1e6, 'M')]}))
    year = datetime.now().year - 1
    first = connector.get_trade_data('251', '280530', year, flow_code='M')
    second = connector.get_trade_data('251', '280530', year, flow_code='M')
    assert first == second and len(connector.calls) == 1
    ttl = [t for k, t in connector._rc.ttl.items() if k.startswith('comtrade:cache:')]
    assert ttl == [7 * 24 * 3600]                 # 7 jours, et non 168 secondes comme avant


def _series_payload(rows):
    return {'data': [{'reporterCode': int(r), 'cmdCode': hs, 'flowCode': f, 'refYear': y, 'primaryValue': v,
                      'netWgt': w, 'partnerCode': 0} for r, hs, f, y, v, w in rows]}


def test_annual_series_come_in_one_call_and_absent_years_stay_absent(connector, tmp_path):
    connector._db_manager = SqliteManager(str(tmp_path / 'eco.db'))
    rows = [('251', '280530', 'M', y, 100.0 + y, 10.0) for y in (2021, 2022, 2024)]   # 2023 non déclarée
    _serve(connector, lambda p: Response(200, _series_payload(rows)))
    out = connector.get_annual_series(['FR'], ['280530', '270900'], [2021, 2022, 2023, 2024], ('M', 'X'))
    assert len(connector.calls) == 1
    call = connector.calls[0]
    assert call['period'] == '2021,2022,2023,2024' and call['cmdCode'] == '280530,270900' and call['flowCode'] == 'M,X'
    cells = out['values']['251']['280530']['M']
    assert sorted(cells) == ['2021', '2022', '2024'] and '2023' not in cells          # jamais 0 pour 2023
    assert out['cached'] is False

    again = connector.get_annual_series(['FR'], ['280530', '270900'], [2021, 2022, 2023, 2024], ('M', 'X'))
    assert again['cached'] is True and len(connector.calls) == 1


def test_annual_series_survive_a_redis_flush_through_the_database(connector, tmp_path):
    connector._db_manager = SqliteManager(str(tmp_path / 'eco.db'))
    _serve(connector, lambda p: Response(200, _series_payload([('251', '280530', 'M', 2024, 5.0, None)])))
    connector.get_annual_series(['FR'], ['280530'], [2024], ('M',))
    connector._rc.data.clear()                                                    # Redis vidé
    out = connector.get_annual_series(['FR'], ['280530'], [2024], ('M',))
    assert out['cached'] is True and len(connector.calls) == 1
    assert out['values']['251']['280530']['M']['2024'] == {'value_usd': 5.0, 'net_wgt_kg': None}


def test_the_database_upsert_is_translated_for_postgresql():
    """PgCursor change INSERT OR REPLACE en ON CONFLICT DO NOTHING (qui ne remplace rien) : le cache écrit un
    vrai upsert, traduit tel quel."""
    from Flask.database_pg import PgCursor
    q = PgCursor._translate("INSERT INTO comtrade_cache (cache_key, payload, fetched_at) VALUES (?, ?, ?) "
                            "ON CONFLICT (cache_key) DO UPDATE SET payload = excluded.payload, "
                            "fetched_at = excluded.fetched_at")
    assert q.count('%s') == 3 and 'DO NOTHING' not in q and q.endswith('fetched_at = excluded.fetched_at')


# ── Alertes calibrées ──────────────────────────────────────────────────────────────────────────────────────────────

def _steady(start=2014, end=2025, jump=None, base=1000.0):
    """Croissance régulière d'environ 4 % par an (bruit déterministe), puis un saut éventuel la dernière année."""
    pts, v = {}, base
    for i, y in enumerate(range(start, end + 1)):
        pts[y] = v
        v *= 1.04 + (0.01 if i % 2 else -0.01)
    if jump is not None:
        pts[end] = pts[end - 1] * jump
    return pts


def test_changes_are_only_computed_between_consecutive_measured_years():
    pts = {2019: 100.0, 2020: 110.0, 2022: 50.0, 2023: 0.0, 2024: 60.0}
    assert [y for y, _ in trade_alerts.annual_changes(pts)] == [2020]          # 2021 absente, 2023 nulle


def test_a_jump_is_judged_against_the_series_own_history():
    a = trade_alerts.assess_series(_steady(jump=1.6), newest_year=2025)
    assert a['status'] == 'measured' and a['calibrated'] is True and a['n_history'] == 10
    assert a['z'] > 3 and a['severity'] == 'CRITICAL' and round(a['variation_percent']) == 60
    calm = trade_alerts.assess_series(_steady(), newest_year=2025)
    assert calm['severity'] is None


def test_a_short_history_is_marked_uncalibrated():
    short = {2022: 100.0, 2023: 104.0, 2024: 101.0, 2025: 190.0}
    a = trade_alerts.assess_series(short, newest_year=2025)
    assert a['calibrated'] is False and a['z'] is None and a['severity'] == 'MEDIUM'
    small = trade_alerts.assess_series({2023: 100.0, 2024: 104.0, 2025: 125.0}, newest_year=2025)
    assert small['severity'] is None                                             # +20 % : sous +50 %


def test_a_series_that_stopped_is_stale_not_alerting():
    a = trade_alerts.assess_series(_steady(end=2021, jump=3.0), newest_year=2025)
    assert a['status'] == 'stale' and a['last_year'] == 2021


def _series_response(code, points_by_hs_flow):
    values = {code: {}}
    for (hs, flow), pts in points_by_hs_flow.items():
        values[code].setdefault(hs, {})[flow] = {str(y): {'value_usd': v, 'net_wgt_kg': None} for y, v in pts.items()}
    return {'success': True, 'values': values}


def test_detection_reports_alerts_and_coverage():
    countries = {'FR': trade_alerts.PRIORITY_COUNTRIES['FR'], 'US': trade_alerts.PRIORITY_COUNTRIES['US']}
    series = {
        'FR': _series_response('251', {('280530', 'M'): _steady(jump=1.6), ('270900', 'X'): _steady()}),
        'US': {'success': False, 'error': 'Quota epuise (403)'},
    }
    out = trade_alerts.detect(series, 2025, '2026-10-16T07:30:00+00:00', countries)
    assert out['computed'] is True and len(out['alerts']) == 1
    alert = out['alerts'][0]
    assert alert['type'] == 'HAUSSE_IMPORTS' and alert['severity'] == 'CRITICAL' and alert['calibrated'] is True
    assert alert['country_code'] == 'FR' and alert['hs_code'] == '280530' and 'écarts-types' in alert['message']
    cov = out['coverage']
    assert cov['series_requested'] == 16 and cov['series_measured'] == 2 and cov['series_missing'] == 14
    assert cov['countries_unavailable'] == [{'country': 'US', 'error': 'Quota epuise (403)'}]
    assert out['stats']['critical'] == 1 and '2/16 séries mesurées' in out['message']


def test_nothing_measured_is_not_available_not_normal():
    out = trade_alerts.detect({}, 2025, '2026-10-16T07:30:00+00:00')
    assert out['computed'] is False and out['alerts'] == [] and 'non disponible' in out['message']


def test_compute_makes_one_call_per_country_for_all_years_and_products():
    calls = []

    class Conn:
        def get_annual_series(self, reporters, hs_codes, years, flows):
            calls.append((tuple(reporters), tuple(hs_codes), tuple(years), flows))
            return {'success': True, 'values': {}}
    trade_alerts.compute(Conn(), now=datetime(2026, 10, 16, tzinfo=timezone.utc))
    assert len(calls) == len(trade_alerts.PRIORITY_COUNTRIES) == 10
    reporters, hs, years, flows = calls[0]
    assert len(reporters) == 1 and set(hs) == set(trade_alerts.STRATEGIC_PRODUCTS) and flows == ('M', 'X')
    assert years == tuple(range(2014, 2026))


def test_the_service_serves_the_published_snapshot(tmp_path):
    rc = FakeRedis()
    conn = ComtradeConnector(config={'api_keys': ['k']}, redis_client=rc, db_manager=SqliteManager(str(tmp_path / 'e.db')))
    series = {'FR': _series_response('251', {('280530', 'M'): _steady(jump=1.6)}),
              'DE': _series_response('276', {('280530', 'X'): _steady(jump=0.4)})}
    snap = trade_alerts.detect(series, 2025, '2026-10-16T07:30:00+00:00')
    trade_alerts.publish(rc, conn, snap)
    service = TradeService(conn, redis_client=rc)
    out = service.get_trade_alerts()
    assert out['computed'] is True and len(out['alerts']) == 2 and 'history' not in out
    only_fr = service.get_trade_alerts(countries=['fr'])
    assert [a['country_code'] for a in only_fr['alerts']] == ['FR'] and only_fr['stats']['total'] == 1

    rc.data.clear()                                                    # Redis vidé : la base prend le relais
    assert len(TradeService(conn, redis_client=rc).get_trade_alerts()['alerts']) == 2

    hist = service.get_historical_trade_data('FR', years=3)
    assert [r['year'] for r in hist['historical_data']] == [2023, 2024, 2025]
    assert hist['historical_data'][0]['products']['280530']['exports'] is None     # non déclaré : null, pas 0
    assert service.get_historical_trade_data('BR')['success'] is False


# ── Signal COMTRADE du dossier du Trade-Bot ───────────────────────────────────────────────────────────────────────

def _eu_values(rows):
    values = {}
    for rep, hs, year, value, weight in rows:
        cell = {'value_usd': value, 'net_wgt_kg': weight}
        values.setdefault(rep, {}).setdefault(hs, {}).setdefault('M', {})[str(year)] = cell
    return values


def test_import_growth_uses_extra_eu_imports_by_weight_when_declared():
    values = _eu_values([('97', '2709', 2024, 100.0, 1000.0), ('97', '2709', 2025, 150.0, 1300.0)])
    g = import_growth.growth(values, '2709', [2023, 2024, 2025])
    assert g['yoy_growth_pct'] == 30.0 and g['basis'] == 'poids' and g['scope'].startswith('UE')
    assert (g['previous_year'], g['year']) == (2024, 2025)


def test_import_growth_only_sums_members_measured_both_years():
    values = _eu_values([('251', '2603', 2024, 100.0, None), ('251', '2603', 2025, 120.0, None),
                         ('276', '2603', 2025, 900.0, None)])        # l'Allemagne n'a que 2025 : exclue
    g = import_growth.growth(values, '2603', [2023, 2024, 2025])
    assert g['yoy_growth_pct'] == 20.0 and g['basis'] == 'valeur' and g['reporters'] == ['251']
    assert g['top_importers'][0] == 'Allemagne'
    assert import_growth.growth({}, '2603', [2023, 2024, 2025]) is None


def test_import_growth_is_published_for_measured_materials_only():
    rc = FakeRedis()

    class Conn:
        def get_annual_series(self, reporters, hs_codes, years, flows):
            assert reporters[0] == '97' and flows == ('M',) and len(hs_codes) == 11
            return {'success': True,
                    'values': _eu_values([('97', '2709', 2024, 100.0, None), ('97', '2709', 2025, 130.0, None)])}
    out = import_growth.compute_and_publish(Conn(), rc, now=datetime(2026, 10, 16, tzinfo=timezone.utc))
    assert out['published'] == 1 and 'COPPER' in out['missing']
    payload = json.loads(rc.data['economic:comtrade:import_growth:OIL'])
    assert payload['success'] is True and payload['yoy_growth_pct'] == 30.0 and payload['signal_since']
    assert rc.ttl['economic:comtrade:import_growth:OIL'] == 8 * 86400


def test_the_dossier_signal_reads_the_import_growth():
    from Flask.modules.tradebot.decision_framework import DecisionFramework
    rc = FakeRedis()
    check = DecisionFramework._check_comtrade_volumes
    assert check(None, 'WTI', rc) is None                                         # rien de mesuré : éteint
    rc.data['economic:comtrade:import_growth:OIL'] = json.dumps(
        {'success': True, 'hs_code': '2709', 'yoy_growth_pct': 30.0, 'basis': 'poids', 'year': 2025,
         'previous_year': 2024, 'scope': 'UE (importations extra-UE)', 'top_importers': ['Allemagne']})
    sig = check(None, 'BRENT', rc)
    assert sig['growth_pct'] == 30.0 and sig['basis'] == 'poids' and sig['years'] == [2024, 2025]
    rc.data['economic:comtrade:import_growth:OIL'] = json.dumps({'success': True, 'yoy_growth_pct': 12.0})
    assert check(None, 'WTI', rc) is None                                         # sous +20 %


def test_the_observation_archive_dates_the_signal():
    from Flask.modules.tradebot.v2_inputs import comtrade_signal_reading
    rc = FakeRedis()
    rc.data['economic:comtrade:import_growth:GOLD'] = json.dumps(
        {'success': True, 'yoy_growth_pct': -8.5, 'basis': 'valeur', 'year': 2025})
    out = comtrade_signal_reading(rc)
    assert out['since'] == import_growth.SIGNAL_SINCE
    assert out['materials'] == {'GOLD': {'growth_pct': -8.5, 'basis': 'valeur', 'year': 2025}}
    assert comtrade_signal_reading(None) == {'since': import_growth.SIGNAL_SINCE, 'materials': {}}


def test_the_daily_task_is_scheduled():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[4]
    celery = (root / 'Flask' / 'celery_app.py').read_text(encoding='utf-8')
    assert "'task': 'Flask.tasks.scheduled_tasks.compute_trade_alerts'" in celery
    tasks = (root / 'Flask' / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    assert "name='Flask.tasks.scheduled_tasks.compute_trade_alerts'" in tasks
    assert math.isclose(trade_alerts.SEUIL_NON_CALIBRE, math.log(1.5))
