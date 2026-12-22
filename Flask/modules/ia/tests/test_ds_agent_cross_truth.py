"""
DS_Agent : un critère sans mesure est inconnu, pas « faible » ni « stable » (décision Q11 de l'auteur, 08/12/2026).

Constats (audit satellite, § 15) :
- `cross_analyzer._detect_media_overweight` lisait `.get('conflict_events_change', 0)`, `.get('thermal_total', 0)` et
  `death_stats.get('day', 0)` : un indicateur absent devenait « stable » ou « faible », et l'insight « suraccentuation
  médiatique » se déclarait pour tout sujet d'au moins 15 articles, avec « décès True » dans sa description ;
- `_extract_indicators_for_topic` attribuait à chaque sujet le nombre mondial de conflits, et `_detect_undercovered`
  déclarait « sous-tension » un sujet peu couvert sur la foi de totaux mondiaux (règle 8) ;
- `_detect_corroboration` comptait la hausse de n'importe quelle matière, et n'importe quelle alerte HHI, pour le sujet ;
- le brief écrivait « Aucune corrélation détectée » même quand aucun critère n'avait pu être évalué (règle 6) ;
- `emergent_detector` fabriquait la valeur SDR précédente (90 % de la courante : +11 % à chaque cycle).

Le snapshot réel d'IndicatorsClient.get_geopolitical() porte `conflicts` (GeoJSON), `acled_news` et `death_stats` ;
ni `local_conflicts`, ni `change_24h`, ni `thermal_anomalies`. Les doublures ci-dessous en reprennent la forme : elles
prouvent la logique, pas les données du serveur (commande de contrôle au § 15 de l'audit).
"""
import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from Flask.services import llm_routes as lr

ROOT = Path(__file__).resolve().parents[4]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'DS_Agent' / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ca = load('ds_agent_cross_analyzer_under_test', 'cross_analyzer.py')


def ukraine_chunks(n=20):
    return [{'text': f'Ukraine : frappe n°{i} sur Kharkiv.', 'domain': 'conflict'} for i in range(n)]


def real_snapshot(death_stats=None):
    """Forme de IndicatorsClient.get_all() : le géopolitique tel que get_geopolitical() le construit."""
    features = [{'type': 'Feature', 'properties': {'country': 'Ukraine'}}] * 30
    return {
        'economic': {'indices': [], 'success': True},
        'geopolitical': {'conflicts': {'type': 'FeatureCollection', 'features': features}, 'acled_news': [],
                         'death_stats': death_stats or {}, 'success': True, 'timestamp': 0},
        'social': {}, 'flux': {}, 'thematic': {},
    }


# ── Suraccentuation : critères absents → pas d'insight ──────────────────────────────────────────────────────────────

def test_criteres_absents_aucune_suraccentuation():
    insights = ca.CrossAnalyzer().analyze(ukraine_chunks(), real_snapshot())
    assert [i.type for i in insights if i.type == 'media_overweight'] == []          # avant : insight à 0,70


def test_deces_mesures_seuls_ne_suffisent_pas():
    snapshot = real_snapshot({'day': 3, 'week': 20, 'month': 80})
    insights = ca.CrossAnalyzer().analyze(ukraine_chunks(), snapshot)
    assert [i.type for i in insights if i.type == 'media_overweight'] == []          # événements et thermique inconnus


def test_bilan_dit_ce_qui_manque():
    analyzer = ca.CrossAnalyzer()
    analyzer.analyze(ukraine_chunks(), real_snapshot({'day': 3, 'week': 20, 'month': 80}))
    cov = analyzer.last_coverage
    assert cov['topics'] == 1
    assert cov['detectors']['media_overweight'] == {
        'evaluated': 0, 'not_evaluable': 1, 'missing': ['conflict_events_change', 'thermal_total_global']}


def test_suraccentuation_mesuree_decrit_ses_valeurs():
    indicators = {'conflict_events_change': 2.0, 'thermal_total_global': 120.0, 'deaths_day_global': 3.0}
    insight = ca.CrossAnalyzer()._detect_media_overweight('Ukraine', {'count': 20, 'samples': []}, indicators)
    assert insight is not None and insight.type == 'media_overweight'
    assert 'décès sur 24 h 3 dans le monde' in insight.description
    assert 'True' not in insight.description                                         # avant : « décès True »


# ── Un total mondial ne désigne pas un sujet (règle 8) ──────────────────────────────────────────────────────────────

def test_total_mondial_ne_designe_pas_un_sujet_sous_tension():
    """Si le snapshot portait un jour les totaux mondiaux que l'ancien code attendait, aucun sujet ne les reçoit."""
    chunks = [{'text': f'Mali : réunion n°{i} à Bamako.', 'domain': 'rss'} for i in range(6)]
    snapshot = real_snapshot()
    snapshot['geopolitical']['local_conflicts'] = [{'country': 'Ukraine'}] * 30
    snapshot['geopolitical']['thermal_anomalies'] = {'total': 2500, 'change_24h': 40}
    insights = ca.CrossAnalyzer().analyze(chunks, snapshot)
    assert [i.type for i in insights if i.type == 'undercovered'] == []              # avant : « Mali » sous-couvert


def test_corroboration_ne_compte_pas_les_autres_matieres():
    indicators = {'commodities': [{'name': 'Pétrole', 'change_percent': 8}, {'name': 'Or', 'change_percent': 6},
                                  {'name': 'Blé', 'change_percent': 9}],
                  'flux_alerts': []}
    insight = ca.CrossAnalyzer()._detect_corroboration('Lithium', {'count': 6, 'samples': []}, indicators)
    assert insight is None                                                           # avant : « signal fort » à 0,95


def test_garde_corroboration_mesuree():
    """Garde : trois signaux propres au sujet, tous mesurés, donnent l'insight, avant comme après."""
    indicators = {'commodities': [{'name': 'Lithium', 'change_percent': 12}],
                  'flux_alerts': [{'type': 'hhi_concentration', 'value': 2500, 'material': 'lithium'},
                                  {'type': 'supply', 'material': 'lithium'}]}
    insight = ca.CrossAnalyzer()._detect_corroboration('Lithium', {'count': 6, 'samples': []}, indicators)
    assert insight is not None and insight.type == 'corroboration'


# ── Le brief dit ce que l'analyse a pu évaluer ──────────────────────────────────────────────────────────────────────

NOT_EVALUATED = {'topics': 1, 'min_articles': 5, 'detectors': {
    'media_overweight': {'evaluated': 0, 'not_evaluable': 1, 'missing': ['conflict_events_change', 'thermal_total_global']},
    'undercovered': {'evaluated': 0, 'not_evaluable': 0, 'missing': []},
    'divergence': {'evaluated': 0, 'not_evaluable': 1, 'missing': ['indices (VIX)']},
    'corroboration': {'evaluated': 0, 'not_evaluable': 1, 'missing': ['commodities']}}}


@pytest.fixture
def daemon_module(monkeypatch):
    """daemon_analyzer chargé par son chemin, composants DS_Agent remplacés ; sys.path rétabli après le test."""
    monkeypatch.setattr(sys, 'path', list(sys.path))
    for name in ('omega_bridge', 'rag_bridge', 'indicators_client', 'cross_analyzer', 'emergent_detector', 'alert_dispatcher',
                 'omega_reporter'):
        monkeypatch.setitem(sys.modules, name, MagicMock())

    class FakeClient:
        def __init__(self, provider=None, model=None):
            self.provider, self.api_key = provider, 'k'

        def generate(self, system, user, **kw):
            return ''
    monkeypatch.setitem(sys.modules, 'llm_client', types.SimpleNamespace(LLMClient=FakeClient))
    return load('ds_agent_daemon_cross_truth', 'daemon_analyzer.py')


def brief_prompt(daemon_module, monkeypatch, coverage, insights=()):
    seen = {}

    def fake(origin, prompt, system=None, **kw):
        seen['prompt'] = prompt
        return '[FR] Quatre phrases de synthèse. [EN] Four summary sentences.', 'gemma'
    monkeypatch.setenv('GEMINI_API_KEY', 'cle-test')
    monkeypatch.setattr(lr, 'gemini_generate', fake)
    daemon = daemon_module.DaemonAnalyzer.__new__(daemon_module.DaemonAnalyzer)
    if coverage is not None:
        daemon.cross_coverage = coverage
    daemon._generate_llm_brief({'direction': 'STABLE'}, {}, list(insights), [])
    return seen['prompt']


def test_brief_dit_analyse_non_evaluee(daemon_module, monkeypatch):
    prompt = brief_prompt(daemon_module, monkeypatch, NOT_EVALUATED)
    assert 'Aucune corrélation détectée' not in prompt                               # avant : « Aucune corrélation détectée. »
    assert ('Analyse croisée non évaluée : indicateurs absents (conflict_events_change, thermal_total_global, '
            'indices (VIX), commodities).') in prompt


def test_brief_sans_analyse_ne_dit_pas_aucune_correlation(daemon_module, monkeypatch):
    prompt = brief_prompt(daemon_module, monkeypatch, None)
    assert 'Aucune corrélation détectée' not in prompt and 'Analyse croisée non exécutée.' in prompt


def test_brief_evalue_dit_ce_qui_reste_aveugle(daemon_module, monkeypatch):
    coverage = {'topics': 2, 'min_articles': 5, 'detectors': {
        'media_overweight': {'evaluated': 2, 'not_evaluable': 0, 'missing': []},
        'undercovered': {'evaluated': 0, 'not_evaluable': 2, 'missing': ['conflict_events']}}}
    prompt = brief_prompt(daemon_module, monkeypatch, coverage)
    assert ("Aucune corrélation détectée parmi les critères évaluables. Non évaluables faute d'indicateur : "
            "conflict_events.") in prompt


def test_garde_insight_present_reste_cite(daemon_module, monkeypatch):
    """Garde : un insight trouvé est cité dans le prompt, avant comme après."""
    insight = {'confidence': 0.9, 'description': 'Multiple signaux convergent sur Lithium'}
    prompt = brief_prompt(daemon_module, monkeypatch, None, [insight])
    assert '[0.9] Multiple signaux convergent sur Lithium' in prompt


def test_brief_de_secours_dit_analyse_non_evaluee(daemon_module):
    daemon = daemon_module.DaemonAnalyzer.__new__(daemon_module.DaemonAnalyzer)
    daemon.cross_coverage = NOT_EVALUATED
    brief = daemon._build_fallback_brief({'direction': 'STABLE'}, [], [])
    assert 'Aucun signal émergent. Analyse croisée non évaluée.' in brief
    assert 'No emerging signals. Cross-analysis not evaluated.' in brief


# ── Détecteur émergent : pas de valeur SDR précédente fabriquée ─────────────────────────────────────────────────────

def test_sdr_sans_valeur_precedente_aucune_hausse():
    ed = load('ds_agent_emergent_under_test', 'emergent_detector.py')
    detector = ed.EmergentDetector()
    indicators = {'geopolitical': {'thermal_anomalies': {'total': 300, 'change_24h': 40, 'zones': ['Sahel']}}}
    alerts = detector._detect_combination_patterns({'sdr_online': 100}, indicators, [], [])
    assert alerts == []                                                              # avant : « SDR online +11.1 % »


def test_garde_sdr_mesure_garde_l_alerte():
    """Garde : avec une valeur précédente mesurée, la combinaison se déclare, avant comme après."""
    ed = load('ds_agent_emergent_under_test', 'emergent_detector.py')
    detector = ed.EmergentDetector()
    indicators = {'geopolitical': {'thermal_anomalies': {'total': 300, 'change_24h': 40, 'zones': ['Sahel']}}}
    alerts = detector._detect_combination_patterns({'sdr_online': 130, 'sdr_prev': 100}, indicators, [], [])
    assert len(alerts) == 1 and alerts[0].category == 'combination'
