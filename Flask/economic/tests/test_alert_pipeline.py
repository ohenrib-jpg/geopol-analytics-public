"""
Chaîne des alertes économiques — régressions de l'audit /map (alertes).

Aucune alerte du module économique n'avait jamais déclenché. Causes retrouvées et verrouillées ici :
  1. condition vide acceptée (alerte « OR » de production) ;
  2. cours précédent non transmis à l'évaluation : « Hausse % », « Baisse % », « Variation abs » inopérants ;
     `previous_price` (écrit par le connecteur) non lu pour les indices ;
  3. indicateurs proposés mais illisibles (forex, crypto, macro) ignorés en silence ;
  4. e-mail : jamais envoyé (propriétaire jamais renseigné, variables d'environnement divergentes).
Les valeurs de test ont la FORME exacte du cache Redis écrit par precompute_flux_prices (relue dans le connecteur).
"""

import ast
import json
import pathlib
import sqlite3
import types

import pytest

from Flask.economic import alert_pipeline as ap
from Flask.economic.models.alert import EconomicAlert
from Flask.economic.services.alert_service import AlertService

REPO = pathlib.Path(__file__).resolve().parents[3]


# ── Faux Redis, de la forme exacte du cache de production ────────────────────

def _commodity(price, prev):
    return {'success': True, 'current_price': price, 'previous_price': prev,
            'change_percent': round((price - prev) / prev * 100, 2)}


class FakeRedis:
    def __init__(self, **keys):
        self.data = {k: json.dumps(v) for k, v in keys.items()}

    def get(self, key):
        return self.data.get(key)


def market_redis(gold=(4600.0, 4500.0), sp500=(6000.0, 5900.0), btc=(70000.0, 72000.0)):
    return FakeRedis(**{
        'flux:prices:yf:all_materials': {'success': True, 'data': {'success': True, 'commodities': {
            'GC=F': _commodity(*gold)}, 'stocks': {}}},
        'flux:prices:yf:all_indices': {'success': True, 'data': {'success': True, 'indices': {
            '^GSPC': _commodity(*sp500), 'BTC-USD': _commodity(*btc)}}},
    })


# ── Le catalogue ne propose que ce que le connecteur sait fournir ────────────

def _connector_symbols():
    src = (REPO / 'Flask' / 'modules' / 'economic' / 'connectors' / 'yfinance.py').read_text(encoding='utf-8')
    cls = next(n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == 'YFinanceConnector')
    out = {}
    for n in cls.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') in ('STRATEGIC_COMMODITIES', 'TRACKED_INDICES'):
            out[n.targets[0].id] = set(ast.literal_eval(n.value))
    return out


def test_every_market_indicator_is_a_symbol_the_connector_caches():
    """10 indicateurs sur 18 proposés par l'ancien formulaire n'étaient lus nulle part : le catalogue est maintenant vérifié."""
    cached = _connector_symbols()
    all_cached = cached['STRATEGIC_COMMODITIES'] | cached['TRACKED_INDICES']
    for ind in ap.INDICATORS:
        if ind['type'] == 'quant':
            continue
        assert ap.INDICATOR_SYMBOLS[ind['id']] in all_cached, f"{ind['id']} → symbole absent du cache Redis"


def test_catalogue_types_and_ids_are_consistent():
    ids = [i['id'] for i in ap.INDICATORS]
    assert len(ids) == len(set(ids))
    assert {i['type'] for i in ap.INDICATORS} <= set(ap.TYPE_LABELS)
    assert 'vix' not in ids and 'fed_rate' not in ids        # non lisibles : ne sont plus proposés


# ── Lecture des valeurs ──────────────────────────────────────────────────────

def test_resolve_reads_commodities_and_indices_with_previous_price():
    r = market_redis()
    assert ap.resolve_value('gold', r) == (4600.0, 4500.0)
    assert ap.resolve_value('sp500', r) == (6000.0, 5900.0)      # indices : `previous_price`, pas `previous_close`
    assert ap.resolve_value('bitcoin', r) == (70000.0, 72000.0)  # crypto lue dans all_indices


def test_resolve_rebuilds_previous_from_change_percent():
    r = FakeRedis(**{'flux:prices:yf:all_indices': {'data': {'indices': {'^FCHI': {'current_price': 110.0, 'change_percent': 10.0}}}}})
    cur, prev = ap.resolve_value('cac40', r)
    assert cur == 110.0 and prev == pytest.approx(100.0)


def test_resolve_unreadable_returns_none():
    assert ap.resolve_value('gold', FakeRedis()) == (None, None)
    assert ap.resolve_value('indicateur_inconnu', market_redis()) == (None, None)
    broken = types.SimpleNamespace(get=lambda k: (_ for _ in ()).throw(ConnectionError('redis down')))
    assert ap.resolve_value('gold', broken) == (None, None)


def test_resolve_quant_scores_are_flat_and_dotted():
    r = FakeRedis(**{'economic:carry_trade:signals': {'cpi': {'score': 61.5}},
                     'economic:market_fear_greed:latest': {'value': 23}})
    assert ap.resolve_value('carry_cpi', r) == (61.5, None)
    assert ap.resolve_value('fear_greed', r) == (23.0, None)


# ── Conditions ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize('cond,thr,cur,prev,expected', [
    ('>', 100, 101, None, True), ('>', 100, 100, None, False), ('<', 100, 99, None, True),
    ('increase_pct', 2, 4600, 4500, True),          # +2,22 %
    ('increase_pct', 3, 4600, 4500, False),
    ('decrease_pct', 2, 70000, 72000, True),        # −2,78 %
    ('decrease_pct', 5, 70000, 72000, False),
    ('change_abs', 50, 4600, 4500, True), ('change_abs', 500, 4600, 4500, False),
    ('increase_abs', 50, 4600, 4500, True), ('decrease_abs', 50, 4600, 4500, False),
    ('change_pct', 2, 4600, 4500, True),
])
def test_evaluate_condition(cond, thr, cur, prev, expected):
    assert ap.evaluate_condition(cond, thr, cur, prev) is expected


@pytest.mark.parametrize('cond', sorted(ap.NEEDS_REFERENCE))
def test_variation_conditions_without_reference_are_unknown_not_false(cond):
    """Distinguer « condition non remplie » de « impossible à évaluer » : le second doit se voir."""
    assert ap.evaluate_condition(cond, 1, 100, None) is None
    assert ap.evaluate_condition('increase_pct', 1, 100, 0) is None       # division par zéro évitée


def test_unknown_condition_is_not_evaluable():
    assert ap.evaluate_condition('', 1, 100, 99) is None


# ── Validation du formulaire ─────────────────────────────────────────────────

def _payload(**kw):
    base = {'name': 'Or > 4550', 'indicator_id': 'gold', 'condition': '>', 'threshold': '4550'}
    base.update(kw)
    return base


def test_validate_accepts_a_good_alert_and_derives_type_and_threshold_type():
    ok, res = ap.validate_alert_payload(_payload(condition='increase_pct', threshold=2, indicator_type='macro',
                                                 threshold_type='absolute'))
    assert ok and res['indicator_type'] == 'commodity' and res['threshold_type'] == 'percentage'
    assert res['threshold'] == 2.0


@pytest.mark.parametrize('bad', [
    {'condition': ''},                         # l'alerte « OR » de production
    {'condition': 'sideways'}, {'name': '   '}, {'name': 'x' * 81}, {'indicator_id': 'fed_rate'},
    {'indicator_id': ''}, {'threshold': 'abc'}, {'threshold': None}, {'threshold': float('inf')},
    {'condition': 'increase_pct', 'threshold': 0}, {'condition': 'change_abs', 'threshold': -3},
    {'description': 'd' * 301},
])
def test_validate_rejects_incomplete_alerts(bad):
    ok, msg = ap.validate_alert_payload(_payload(**bad))
    assert not ok and isinstance(msg, str) and msg


def test_validate_rejects_non_object():
    assert ap.validate_alert_payload(None)[0] is False


def test_threshold_may_be_negative_for_level_conditions():
    assert ap.validate_alert_payload(_payload(condition='<', threshold=-5))[0]


# ── Service + boucle de vérification (SQLite réel, faux Redis) ───────────────

def _make(service, **kw):
    fields = dict(name='A', indicator_id='gold', indicator_type='commodity', condition='>', threshold=4000.0,
                  threshold_type='absolute', user_id=1)
    fields.update(kw)
    alert = EconomicAlert(**fields)
    alert.id = service.create_alert(alert)
    return alert


def test_trace_columns_are_migrated_on_an_old_table(tmp_path, monkeypatch):
    import Flask.economic.services.base_service as base
    monkeypatch.setattr(base, 'CacheManager', lambda db: None)
    from Flask.economic.tests.conftest import SqliteDb
    path = str(tmp_path / 'old.db')
    conn = sqlite3.connect(path)       # table d'avant la trace : 14 colonnes
    conn.execute("""CREATE TABLE economic_alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT,
        indicator_id TEXT NOT NULL, indicator_type TEXT NOT NULL, condition TEXT NOT NULL, threshold REAL NOT NULL,
        threshold_type TEXT NOT NULL, active BOOLEAN DEFAULT TRUE, user_id INTEGER, email_notification BOOLEAN DEFAULT TRUE,
        dashboard_notification BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("INSERT INTO economic_alerts (name, indicator_id, indicator_type, condition, threshold, threshold_type, created_at, updated_at)"
                 " VALUES ('OR','gold','commodity','',4551,'absolute','2026-09-04T06:44:05','2026-09-04T06:44:05')")
    conn.commit()
    conn.close()
    svc = AlertService(SqliteDb(path))
    [alert] = svc.get_all_alerts()
    assert alert.name == 'OR' and alert.last_status is None and alert.last_checked_at is None
    svc.record_check(alert.id, 4500.0, 'invalid')
    assert svc.get_alert(alert.id).last_status == 'invalid'


def test_run_check_triggers_a_level_alert_and_records_the_trace(service):
    a = _make(service, condition='>', threshold=4000.0)
    summary = ap.run_check(service, market_redis())
    assert summary['triggered'] == 1 and summary['statuses'] == {'triggered': 1}
    [trig] = service.get_recent_triggered_alerts(hours=1)
    assert trig.alert_id == a.id and trig.actual_value == 4600.0 and trig.alert_name == 'A'
    assert trig.to_dict()['alert_name'] == 'A'                 # le nom arrive enfin à l'affichage
    got = service.get_alert(a.id)
    assert got.last_status == 'triggered' and got.last_value == 4600.0 and got.last_checked_at is not None


def test_variation_alerts_now_trigger(service):
    """Avant : jamais (cours précédent non transmis). Or +2,22 % sur la veille ; Bitcoin −2,78 %."""
    _make(service, name='or +2%', condition='increase_pct', threshold=2.0, threshold_type='percentage')
    _make(service, name='btc -2%', indicator_id='bitcoin', indicator_type='crypto', condition='decrease_pct',
          threshold=2.0, threshold_type='percentage')
    _make(service, name='sp abs', indicator_id='sp500', indicator_type='index', condition='change_abs', threshold=50.0)
    summary = ap.run_check(service, market_redis())
    assert summary['triggered'] == 3


def test_not_met_is_recorded_and_does_not_trigger(service):
    a = _make(service, condition='>', threshold=9999.0)
    summary = ap.run_check(service, market_redis())
    assert summary['triggered'] == 0 and summary['statuses'] == {'not_met': 1}
    assert service.get_alert(a.id).last_status == 'not_met'
    assert service.get_recent_triggered_alerts(hours=1) == []


def test_empty_condition_alert_is_reported_not_silently_skipped(service):
    """L'alerte « OR » de production : condition '' → statut `invalid`, listée dans les problèmes du bilan."""
    a = _make(service, condition='')
    summary = ap.run_check(service, market_redis())
    assert summary['statuses'] == {'invalid': 1}
    assert summary['problems'][0]['id'] == a.id and summary['problems'][0]['status'] == 'invalid'
    assert service.get_alert(a.id).last_status == 'invalid'


def test_unreadable_indicator_is_reported(service):
    a = _make(service, indicator_id='fed_rate', indicator_type='macro')
    summary = ap.run_check(service, market_redis())
    assert summary['statuses'] == {'no_value': 1} and summary['problems'][0]['id'] == a.id


def test_variation_without_reference_is_reported(service):
    r = FakeRedis(**{'flux:prices:yf:all_materials': {'data': {'commodities': {'GC=F': {'current_price': 4600.0}}}}})
    _make(service, condition='increase_pct', threshold=2.0)
    assert ap.run_check(service, r)['statuses'] == {'no_reference': 1}


def test_cooldown_prevents_repeated_triggers(service):
    _make(service)
    assert ap.run_check(service, market_redis())['triggered'] == 1
    again = ap.run_check(service, market_redis())
    assert again['triggered'] == 0 and again['statuses'] == {'cooldown': 1}
    assert len(service.get_recent_triggered_alerts(hours=1)) == 1


def test_inactive_alerts_are_not_checked(service):
    a = _make(service)
    service.toggle_alert(a.id, False)
    assert ap.run_check(service, market_redis())['checked'] == 0


def test_notify_is_called_only_on_real_trigger_and_marks_notified_only_when_sent(service):
    _make(service, name='envoyée')
    _make(service, name='refusée', indicator_id='sp500', indicator_type='index', threshold=1.0)
    _make(service, name='non remplie', threshold=99999.0)
    calls = []

    def notify(alert, value, previous, triggered_id):
        calls.append(alert.name)
        return alert.name == 'envoyée'

    summary = ap.run_check(service, market_redis(), notify=notify)
    assert sorted(calls) == ['envoyée', 'refusée'] and summary['notified'] == 1
    notified = {t.alert_name: t.notified for t in service.get_recent_triggered_alerts(hours=1)}
    assert notified == {'envoyée': True, 'refusée': False}


def test_notify_failure_does_not_stop_the_run(service):
    _make(service, name='a')
    _make(service, name='b', indicator_id='sp500', indicator_type='index', threshold=1.0)

    def boom(*args):
        raise RuntimeError('smtp down')

    summary = ap.run_check(service, market_redis(), notify=boom)
    assert summary['triggered'] == 2 and summary['notified'] == 0


# ── Visibilité par compte ────────────────────────────────────────────────────

def test_visibility_shared_own_and_admin(service):
    _make(service, name='partagée', user_id=None)
    _make(service, name='alice', user_id=1)
    _make(service, name='bob', user_id=2)
    names = lambda alerts: sorted(a.name for a in alerts)
    assert names(service.get_visible_alerts(None)) == ['partagée']                      # visiteur
    assert names(service.get_visible_alerts(1)) == ['alice', 'partagée']
    assert names(service.get_visible_alerts(1, only_mine=True)) == ['alice']
    assert names(service.get_visible_alerts(99, is_admin=True)) == ['alice', 'bob', 'partagée']
    assert service.count_user_alerts(1) == 1 and service.count_user_alerts(3) == 0


def test_triggered_feed_is_scoped_by_viewer(service):
    _make(service, name='partagée', user_id=None)
    _make(service, name='alice', user_id=1)
    _make(service, name='bob', user_id=2)
    ap.run_check(service, market_redis())
    seen = lambda **kw: sorted(t.alert_name for t in service.get_recent_triggered_alerts(hours=1, **kw))
    assert seen() == ['alice', 'bob', 'partagée']                                       # usage interne
    assert seen(all_users=False, viewer_id=None) == ['partagée']
    assert seen(all_users=False, viewer_id=1) == ['alice', 'partagée']
