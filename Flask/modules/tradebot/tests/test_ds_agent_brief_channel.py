"""
Canal du brief DS_Agent vers le Trade-Bot (Q12 de l'audit satellite, décision de l'auteur du 11/12/2026 : réparer).

Le démon écrit dans Redis `omega:ds_agent_report` un objet qui porte `brief_fr`, puis envoie le même brief, brut
(« [FR] … [EN] … »), à /api/omega/ds-agent-report, qui réécrivait la clé avec `report` seul. Le cadre de décision lit
`brief_fr` : il recevait une chaîne vide, publiée `available: True` (relevé sur le site le 08/12/2026, et de nouveau le
11/12/2026 à 13:13 UTC : la clé ne porte que `received_at`, `report`, `source`, `timestamp`).

Réparation : la route découpe le brief comme le démon ; le cadre de décision dit le brief absent quand il manque ; le
même brief entre dans l'extrait du dossier que lit l'arbitre du moteur v2, pour que la bascule touche les deux moteurs
de la même façon.

Doublures : un faux Redis partagé par le démon et la route, un faux client HTTP (la route appelée par le client de test
de Flask). Elles prouvent la logique du canal, pas le contenu des briefs réels ; sur le serveur, après déploiement :
    redis-cli get omega:ds_agent_report | python3 -c "import sys,json; d=json.load(sys.stdin); print(sorted(d)); print(d.get('brief_fr','')[:300])"
"""
import importlib.util
import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from flask import Flask

from Flask.modules.core import omega_routes
from Flask.modules.tradebot import arbiter_v2
from Flask.modules.tradebot.decision_framework import DecisionFramework
from Flask.utils import access

ROOT = Path(__file__).resolve().parents[4]

BILINGUAL = ("[FR]\nLes marchés énergétiques progressent. Aucune corrélation détectée. Tensions persistantes. "
             "Vigilance STABLE.\n\n[EN]\nEnergy markets are rising. No correlation detected. Persistent tensions. "
             "Alert level STABLE.")
FR = "Les marchés énergétiques progressent. Aucune corrélation détectée. Tensions persistantes. Vigilance STABLE."
EN = "Energy markets are rising. No correlation detected. Persistent tensions. Alert level STABLE."


class FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value
        return True


@pytest.fixture
def redis_store(monkeypatch):
    store = FakeRedis()
    monkeypatch.setattr(omega_routes, 'REDIS_AVAILABLE', True)
    monkeypatch.setattr(omega_routes, '_get_redis', lambda: store, raising=False)
    return store


@pytest.fixture
def client(redis_store, monkeypatch):
    monkeypatch.setattr(access, '_is_internal', lambda: True)   # appel interne (le démon), sans session
    app = Flask(__name__)
    app.register_blueprint(omega_routes.create_omega_blueprint({}))
    return app.test_client()


def load_daemon(monkeypatch):
    """daemon_analyzer chargé par son chemin, composants DS_Agent remplacés ; sys.path rétabli après le test."""
    monkeypatch.setattr(sys, 'path', list(sys.path))
    for name in ('omega_bridge', 'rag_bridge', 'indicators_client', 'cross_analyzer', 'emergent_detector',
                 'alert_dispatcher', 'omega_reporter'):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    monkeypatch.setitem(sys.modules, 'llm_client', types.SimpleNamespace(LLMClient=MagicMock()))
    spec = importlib.util.spec_from_file_location('ds_agent_daemon_brief_channel',
                                                  ROOT / 'DS_Agent' / 'daemon_analyzer.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_daemon_report(monkeypatch, client, store, brief_text):
    """Un cycle de publication du démon : écriture Redis directe, puis envoi HTTP à la route (le même ordre qu'en ligne)."""
    daemon_mod = load_daemon(monkeypatch)
    monkeypatch.setitem(sys.modules, 'redis', types.SimpleNamespace(from_url=lambda *a, **k: store))
    posted = []

    def send_report_to_dashboard(text, source='DS_Agent'):
        resp = client.post('/api/omega/ds-agent-report', json={'report': text, 'source': source})
        posted.append(resp.status_code)
        return resp.status_code == 200
    monkeypatch.setattr(daemon_mod, 'REPORTER_AVAILABLE', True)
    monkeypatch.setattr(daemon_mod, 'send_report_to_dashboard', send_report_to_dashboard)
    monkeypatch.setattr(daemon_mod, 'save_report_to_log', lambda entry: None)
    daemon = daemon_mod.DaemonAnalyzer.__new__(daemon_mod.DaemonAnalyzer)
    monkeypatch.setattr(daemon, '_generate_llm_brief', lambda *a, **k: brief_text, raising=False)
    daemon._generate_omega_report({}, {}, [], [])
    assert posted == [200], 'la route doit avoir reçu le brief'
    return json.loads(store.get('omega:ds_agent_report'))


def ds_brief_seen_by_v1(store):
    return DecisionFramework()._build_causal_intelligence(store)['ds_agent_brief']


# ── Le canal de bout en bout ─────────────────────────────────────────────────

def test_the_french_brief_reaches_the_decision_framework_after_the_daemon_posts_it(monkeypatch, client, redis_store):
    stored = run_daemon_report(monkeypatch, client, redis_store, BILINGUAL)
    assert stored['brief_fr'] == FR and stored['brief_en'] == EN
    seen = ds_brief_seen_by_v1(redis_store)
    assert seen['available'] is True
    assert seen['brief_fr'] == FR


def test_the_route_splits_a_brief_as_the_daemon_does(client, redis_store):
    resp = client.post('/api/omega/ds-agent-report', json={'report': BILINGUAL, 'source': 'DS_Agent'})
    assert resp.status_code == 200
    stored = json.loads(redis_store.get('omega:ds_agent_report'))
    assert (stored['brief_fr'], stored['brief_en']) == (FR, EN)
    assert stored['report'] == BILINGUAL          # le texte reçu reste, pour le tableau de bord et le graphe OMEGA
    # une seule langue, sans marqueurs : tout en français, comme le démon
    client.post('/api/omega/ds-agent-report', json={'report': 'Vigilance STABLE, aucune alerte.'})
    stored = json.loads(redis_store.get('omega:ds_agent_report'))
    assert (stored['brief_fr'], stored['brief_en']) == ('Vigilance STABLE, aucune alerte.', '')


@pytest.mark.parametrize('raw', [BILINGUAL, '  [FR] Un. [EN] One.  ', 'Sans marqueurs.', '[FR] Seul le français [EN]   ',
                                 '[FR]\n\n[EN] Only English', 'Avant [FR] Un. [EN] One.', ''])
def test_the_route_and_the_daemon_split_every_brief_the_same_way(monkeypatch, raw):
    from Flask.lib.ds_agent_brief import split_bilingual
    daemon_mod = load_daemon(monkeypatch)
    assert split_bilingual(raw) == daemon_mod.DaemonAnalyzer._parse_bilingual_brief(raw)


def test_the_brief_served_in_english_is_the_english_part(client, redis_store):
    client.post('/api/omega/ds-agent-report', json={'report': BILINGUAL})
    report = client.get('/api/omega/ds-agent-brief?lang=en').get_json()['report']
    assert report['report'] == EN


# ── Le cadre de décision dit l'absence ───────────────────────────────────────

def test_a_report_without_a_french_brief_is_published_absent_not_empty(redis_store):
    # la forme relevée sur le site le 11/12/2026 (route d'avant la réparation, ou ligne d'état du repli Celery)
    redis_store.set('omega:ds_agent_report', json.dumps({
        'report': '[13:10 UTC] Cycle DS_Agent — 1 cycle(s) — 0 alerte(s)', 'source': 'DS_Agent/Celery',
        'timestamp': '2026-12-11T13:10:31Z', 'received_at': '2026-12-11T13:10:31Z'}))
    seen = ds_brief_seen_by_v1(redis_store)
    assert seen['available'] is False
    assert 'brief_fr' not in seen or not seen['brief_fr']
    assert seen['reason']


def test_no_report_at_all_is_published_absent_with_its_reason(redis_store):
    seen = ds_brief_seen_by_v1(redis_store)
    assert seen['available'] is False and seen['reason']


# ── Le moteur v2 reçoit le même brief ────────────────────────────────────────

STRONG = {'conviction': {'conviction': 0.6, 'intensity': 0.6, 'layers': {}},
          'contributions': []}


def v2_prompt(dossier):
    return arbiter_v2.build_prompt('GOLD', 'Or', STRONG, dossier, [])


def test_the_v2_arbiter_reads_the_same_brief_as_the_v1_dossier(redis_store, monkeypatch):
    redis_store.set('omega:ds_agent_report', json.dumps({'brief_fr': FR, 'brief_en': EN, 'report': FR,
                                                         'timestamp': '2026-12-11T13:10:31Z'}))
    brief = ds_brief_seen_by_v1(redis_store)
    dossier = {'decision_framework': {'causal_intelligence': {'ds_agent_brief': brief}}}
    prompt = v2_prompt(dossier)
    assert '"ds_agent_brief": {"available": true, "brief_fr": "' + FR + '"' in prompt


def test_the_v2_arbiter_is_told_when_the_brief_is_absent(redis_store):
    brief = ds_brief_seen_by_v1(redis_store)
    dossier = {'decision_framework': {'causal_intelligence': {'ds_agent_brief': brief}}}
    prompt = v2_prompt(dossier)
    assert '"ds_agent_brief": {"available": false, "reason": "' in prompt
