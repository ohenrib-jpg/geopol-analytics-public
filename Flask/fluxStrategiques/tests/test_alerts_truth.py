"""
Alertes des flux stratégiques (audit alertes, 7 octobre 2026) : la tâche Celery produisait 0 alerte sans le dire.

Constaté à la lecture : le générateur était construit SANS contexte d'application dans le worker, donc
  - alias d'import erroné (`GDELTStructuredConnector as GDELTConnector` puis `GDELTStructuredConnector()`) → NameError avalé ;
  - `YFinanceConnector.get_any_symbol_price(symbol)` appelé avec `module='alerts'` (réservé à l'orchestrateur) → TypeError avalée :
    AUCUNE alerte de prix n'a jamais été créée ;
  - service d'écriture : le premier appel du processus choisissait la base pour toute sa vie (SQLite local hors contexte) ;
  - aucune trace de passage : « a tourné sans rien produire » = « n'a jamais tourné ».
"""

import pathlib
import sys
import types
from datetime import datetime, timedelta

import pytest

from Flask.fluxStrategiques import alerts_integration as ai
from Flask.fluxStrategiques.alerts_generator import FluxAlertsGenerator

REPO = pathlib.Path(__file__).resolve().parents[3]


# ── Prix ────────────────────────────────────────────────────────────────────

class Orchestrator:
    def __init__(self):
        self.calls = []

    def get_any_symbol_price(self, symbol, module='default'):
        self.calls.append((symbol, module))
        return {'success': True, 'current_price': 10.0}


class RawYFinance:
    def __init__(self):
        self.calls = []

    def get_any_symbol_price(self, symbol):                       # signature réelle de YFinanceConnector
        self.calls.append(symbol)
        return {'success': True, 'current_price': 10.0}


def test_price_call_works_with_both_the_orchestrator_and_the_raw_connector():
    orch, raw = Orchestrator(), RawYFinance()
    assert FluxAlertsGenerator._symbol_price(orch, 'LIT')['success'] is True
    assert FluxAlertsGenerator._symbol_price(raw, 'LIT')['success'] is True     # avant : TypeError « unexpected keyword 'module' »
    assert orch.calls == [('LIT', 'alerts')] and raw.calls == ['LIT']


# ── GDELT ───────────────────────────────────────────────────────────────────

def test_the_gdelt_fallback_builds_the_connector_instead_of_a_nameerror(monkeypatch):
    class FakeGdelt:
        pass
    fake = types.ModuleType('Flask.modules.economic.connectors.gdelt')
    fake.GDELTStructuredConnector = FakeGdelt
    monkeypatch.setitem(sys.modules, 'Flask.modules.economic.connectors.gdelt', fake)
    app = types.SimpleNamespace(config={})                         # l'application ne fournit pas de connecteur partagé
    assert isinstance(FluxAlertsGenerator(app).gdelt_client, FakeGdelt)


def test_the_shared_gdelt_connector_of_the_app_is_preferred():
    shared = object()
    app = types.SimpleNamespace(config={'gdelt_structured_connector': shared})
    assert FluxAlertsGenerator(app).gdelt_client is shared


# ── Base d'écriture ─────────────────────────────────────────────────────────

def test_the_generator_writes_to_the_shared_database_of_the_app(monkeypatch):
    seen = []
    monkeypatch.setattr(ai, 'get_flux_alerts_service', lambda db_manager=None: seen.append(db_manager) or object())
    db = object()
    FluxAlertsGenerator(types.SimpleNamespace(config={'economic_db_manager': db})).alerts_service
    assert seen == [db]


def test_a_service_first_built_without_a_database_is_rebuilt_when_one_is_given(monkeypatch):
    built = []

    class FakeService:
        def __init__(self, db_path=None, db_manager=None):
            self._db_manager = db_manager
            built.append(db_manager)
    monkeypatch.setattr(ai, 'FluxStrategiquesAlertsService', FakeService)
    monkeypatch.setattr(ai, '_alerts_service', None)
    first = ai.get_flux_alerts_service()                           # hors contexte : repli local
    db = object()
    second = ai.get_flux_alerts_service(db_manager=db)             # le worker connaît maintenant la base partagée
    assert second is not first and second._db_manager is db and built == [None, db]
    assert ai.get_flux_alerts_service() is second                  # ensuite, le même pour tout le processus
    assert ai.get_flux_alerts_service(db_manager=object()) is second   # une base déjà choisie n'est pas remplacée


# ── Sources muettes ─────────────────────────────────────────────────────────

def test_silent_sources_are_listed_not_hidden():
    class G(FluxAlertsGenerator):
        gdelt_client = None
        rss_enricher = object()
        yfinance_client = None
    assert G().unavailable_sources() == ['gdelt', 'prix']


# ── Trace de passage ────────────────────────────────────────────────────────

NOW = datetime(2026, 10, 7, 12, 0)


def _at(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).isoformat() + 'Z'


def test_no_trace_means_never_ran_which_is_not_the_same_as_nothing_to_report():
    out = ai.summarize_last_run(None, NOW)
    assert out == {'last_run': None, 'age_hours': None, 'stale': True}
    assert ai.summarize_last_run({}, NOW)['stale'] is True and ai.summarize_last_run('x', NOW)['stale'] is True


def test_a_recent_successful_run_is_healthy():
    out = ai.summarize_last_run({'at': _at(3), 'error': None, 'stats': {'gdelt_alerts': 2}}, NOW)
    assert out['stale'] is False and out['age_hours'] == 3.0 and out['last_run']['stats']['gdelt_alerts'] == 2


@pytest.mark.parametrize('last', [
    {'at': '2026-10-06T00:00:00Z', 'error': None},                 # plus de 14 h : le générateur est en panne
    {'at': '2026-10-07T11:00:00Z', 'error': 'boom'},                # passage en échec, même récent
    {'at': 'pas une date'},                                        # trace illisible
])
def test_old_failed_or_unreadable_runs_are_stale(last):
    assert ai.summarize_last_run(last, NOW)['stale'] is True


def test_the_cadence_and_the_stale_limit_agree():
    assert ai.ALERTS_STALE_HOURS == 14                              # 8 h 15 et 20 h 15 : 12 h d'écart + marge
    assert ai.summarize_last_run({'at': _at(13.5)}, NOW)['stale'] is False
    assert ai.summarize_last_run({'at': _at(14.5)}, NOW)['stale'] is True


# ── Câblage ─────────────────────────────────────────────────────────────────

def test_the_celery_task_runs_in_the_app_context_and_leaves_a_trace_even_on_failure():
    src = (REPO / 'Flask' / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    body = src[src.index('def generate_flux_alerts'):src.index("name='Flask.tasks.scheduled_tasks.precompute_flux_prices'")]
    assert 'FluxAlertsGenerator(app)' in body and 'app.app_context()' in body and 'get_alerts_generator()' not in body
    assert '_flux_alerts_trace(stats)' in body and '_flux_alerts_trace(error=str(e))' in body
    assert "'flux:alerts:last_run'" in src


def test_the_status_route_is_public_read_only_and_uses_the_same_summary():
    src = (REPO / 'Flask' / 'fluxStrategiques' / 'app_integration.py').read_text(encoding='utf-8')
    block = src[src.index('"/api/alerts/status"'):src.index('"/api/alerts/generate"')]
    assert 'summarize_last_run(_flux_redis_get("flux:alerts:last_run"))' in block and 'methods=' not in block.split('\n')[0]


def test_the_page_never_says_nothing_detected_without_a_recent_run():
    js = (REPO / 'Flask' / 'fluxStrategiques' / 'static' / 'fluxStrategiques' / 'views' / 'alerts.js').read_text(encoding='utf-8')
    block = js[js.index('const banner = renderGeneratorBanner'):js.index('// Stats en haut')]
    assert block.index('storedFailed || !status || status.stale') < block.index('renderEmptyState')
    assert "api.getAlertsStatus()" in js and 'role' in js[js.index('function renderGeneratorBanner'):js.index('Etat vide')]
