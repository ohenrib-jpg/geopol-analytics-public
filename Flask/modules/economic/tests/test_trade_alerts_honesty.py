"""
Alertes commerciales (audit alertes, 7 octobre 2026) : « faux sain ».

Le service branché en production est un bouchon qui renvoie toujours `alerts: []` ; la page affichait « Aucune alerte
commerciale détectée — toutes les balances commerciales sont normales » et des compteurs à zéro. Rien n'était calculé.
Le bouchon a d'abord dit `computed: False` ; depuis le 16/10/2026 (A06), le service de production sert les alertes
calibrées de la tâche quotidienne, et dit encore « non disponible » tant qu'aucun calcul n'a abouti.
"""

import pathlib
import types

from flask import Flask

from Flask.modules.economic.routes_trade import create_trade_blueprint
from Flask.modules.economic.services.trade_service import TradeService

REPO = pathlib.Path(__file__).resolve().parents[4]


def _service_without_snapshot():
    """Service de production avant le premier calcul quotidien : ni Redis ni base ne contiennent d'instantané."""
    return TradeService(types.SimpleNamespace(db_cache_get=lambda key, max_age_s: None), redis_client=None)


def _client(service):
    app = Flask(__name__)
    app.register_blueprint(create_trade_blueprint(types.SimpleNamespace(trade_service=service, alert_service=None)))
    return app.test_client()


def test_without_a_computation_the_service_says_it_computed_nothing():
    out = _service_without_snapshot().get_trade_alerts()
    assert out['success'] is True and out['computed'] is False and out['alerts'] == []
    assert 'non disponible' in out['message']


def test_alerts_route_passes_the_flag_through():
    body = _client(_service_without_snapshot()).get('/api/trade/alerts').get_json()
    assert body['computed'] is False and body['alerts'] == []


def test_stats_route_does_not_invent_zeros_when_nothing_is_computed():
    body = _client(_service_without_snapshot()).get('/api/trade/alerts/stats').get_json()
    assert body['success'] is True and body['computed'] is False and body['stats'] is None


def test_stats_route_still_serves_real_detections():
    real = types.SimpleNamespace(get_trade_alerts=lambda **kw: {
        'success': True, 'alerts': [{'country_code': 'FR', 'type': 'HAUSSE_IMPORTS'}],
        'stats': {'total': 1, 'critical': 1, 'high': 0, 'medium': 0, 'by_type': {}},
        'coverage': {'series_measured': 70, 'series_requested': 80}})
    body = _client(real).get('/api/trade/alerts/stats').get_json()
    assert body['stats']['total_alerts'] == 1 and body['stats']['countries_affected'] == 1 and 'computed' not in body
    assert body['coverage']['series_measured'] == 70


def test_the_page_never_shows_normal_when_nothing_was_computed():
    js = (REPO / 'static' / 'economic' / 'trade-alerts.js').read_text(encoding='utf-8')
    render = js[js.index('renderAlerts() {'):js.index('coverageNotice() {')]
    assert render.index('!this.computed') < render.index('Aucune variation au-delà des seuils calibrés')
    assert 'non disponible' in render and "ce n\\'est pas la preuve" in render
    assert "this.computed = data.computed !== false" in js
    assert 'Toutes les balances commerciales sont normales' not in js     # jamais pour des séries absentes
    stats = js[js.index('updateStats() {'):]
    assert stats.index('!this.computed') < stats.index('filtered.length')              # pas de compteurs à zéro non plus


def test_the_alert_rows_are_escaped_once_not_twice():
    """safeHTML échappe toutes ses valeurs : les lignes déjà construites, passées dans un safeHTML englobant,
    s'affichaient en code HTML brut. Le cadre du tableau ne les ré-échappe plus."""
    js = (REPO / 'static' / 'economic' / 'trade-alerts.js').read_text(encoding='utf-8')
    assert '<tbody>${rows}</tbody>' in js and 'safeHTML`\n            <table>' not in js
    row = js[js.index('createAlertRow(alert) {'):js.index('updateStats() {')]
    assert "+ this.formatVariation(alert.variation_percent, alert.direction) +" in row


def test_the_page_filters_the_types_the_detector_produces():
    html = (REPO / 'templates' / 'economic' / 'trade-alerts.html').read_text(encoding='utf-8')
    for kind in ('HAUSSE_IMPORTS', 'CHUTE_IMPORTS', 'HAUSSE_EXPORTS', 'CHUTE_EXPORTS'):
        assert f'value="{kind}"' in html
    assert 'ANOMALIE_PIB' not in html and 'DEFICIT_CRITIQUE' not in html


# ── COMTRADE (audit du 14/10/2026, A06) ─────────────────────────────────────────────────────────────────────────────

def test_the_legacy_duplicate_trade_service_is_gone():
    """Flask/economic/services/trade_service.py (doublon hérité, jamais chargé) répondait « succès » avec des
    échanges nuls quand COMTRADE échouait : supprimé, le service de production est celui de modules/economic."""
    assert not (REPO / 'Flask' / 'economic' / 'services' / 'trade_service.py').exists()
    assert 'trade_service' not in (REPO / 'Flask' / 'economic' / '__init__.py').read_text(encoding='utf-8')
    services = (REPO / 'Flask' / 'init' / 'services.py').read_text(encoding='utf-8')
    assert 'from Flask.modules.economic.services.trade_service import TradeService' in services
    assert 'class TradeService' not in services                          # plus de bouchon


def test_an_unavailable_source_is_a_503_not_a_bad_request():
    down = types.SimpleNamespace(get_country_trade_balance=lambda c, y: {'success': False, 'unavailable': True})
    assert _client(down).get('/api/trade/country/FR').status_code == 503
    bad = types.SimpleNamespace(get_country_trade_balance=lambda c, y: {'success': False, 'error': 'pays inconnu'})
    assert _client(bad).get('/api/trade/country/FR').status_code == 400
