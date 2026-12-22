"""S7 de l'audit du site en ligne (21/12/2026), décision de l'auteur : l'Oracle ne publie pas de scénarios écrits d'avance.

Constat sur /oracle/history : une prévision à `llm_model: fallback` (id 2697), avec des probabilités 0,22 / 0,45 / 0,33 et
des moteurs (« dialogue multilatéral », « stabilité des marchés ») écrits selon le seul seuil de tension. Le dossier de
décision du Trade-Bot lisait ces probabilités (une absente comme 0) et cherchait leur texte dans des champs absents
(« title », « body ») : le méta-analyste recevait des probabilités sans texte.

Doublures : modèle de langue, Redis. Elles prouvent la logique, pas les sorties du serveur. Contrôle réel : /oracle/latest
après déploiement (`scenarios_status`, `scenarios_reason`).
"""

import json
import sys
import types

import pytest

FUSION = {'tension_score': 0.42, 'confidence': 0.4, 'ds_bel_tension': 0.2, 'ds_pl_tension': 0.6,
          'ds_bel_stable': 0.3, 'ds_pl_stable': 0.7, 'domain_scores': {'economic': 0.5, 'supply': 0.4},
          'timestamp': '2026-12-21T08:00:00'}


@pytest.fixture
def gen(monkeypatch):
    from Flask.oracle import scenario_generator as SG
    import Flask.utils.redis_cache as rcache
    monkeypatch.setattr(rcache, 'redis_get', lambda k: None)
    return SG.ScenarioGenerator()


def test_without_the_language_model_no_scenario_is_written(gen):
    out = gen.generate(dict(FUSION), {})                # tension et confiance sous les seuils : modèle non sollicité
    # Avant : trois scénarios statiques (0,30 / 0,50 / 0,20 pour cette tension) et llm_model « fallback »
    assert out['scenarios'] == {} and out['scenarios_status'] == 'unavailable'
    assert 'non sollicité' in out['scenarios_reason'] and out['llm_model'] is None
    assert out['key_risks'] == [] and out['key_opportunities'] == []
    assert out['ds_bel_tension'] == 0.2                  # les croyances mesurées restent publiées


def test_a_probability_the_model_does_not_give_stays_missing(gen, monkeypatch):
    content = {'scenarios': {'optimiste': {'description': 'Apaisement', 'probability': 0.2},
                             'neutre': {'description': 'Statu quo', 'probability': 0.4},
                             'pessimiste': {'description': 'Escalade'}}}
    fake = types.ModuleType('Flask.services.remote_llm_service')

    class RemoteLLMService:
        def generate_structured(self, **kw):
            return {'success': True, 'content': json.dumps(content), 'model': 'modele-test'}
    fake.RemoteLLMService = RemoteLLMService
    monkeypatch.setitem(sys.modules, 'Flask.services.remote_llm_service', fake)
    out = gen.generate(dict(FUSION), {}, force_llm=True)
    sc = out['scenarios']
    # Avant : la probabilité absente devenait 0 à la normalisation
    assert 'probability' not in sc['pessimiste'] or sc['pessimiste']['probability'] is None
    assert sc['optimiste']['probability'] == pytest.approx(0.333, abs=1e-3)
    assert out['scenarios_status'] == 'llm' and out['llm_model'] == 'modele-test'


class _RC:
    def __init__(self, kv):
        self.kv = kv

    def get(self, k):
        v = self.kv.get(k)
        return json.dumps(v) if v is not None else None


def test_the_decision_dossier_reads_the_published_text_and_no_zero(monkeypatch):
    from Flask.modules.tradebot.decision_framework import DecisionFramework
    oracle = dict(FUSION, scenarios={'neutre': {'description': 'Statu quo', 'probability': 0.5,
                                                'drivers': ['incertitude']},
                                     'pessimiste': {'description': 'Escalade'}})
    out = DecisionFramework()._build_oracle(_RC({'oracle:latest': oracle}))
    # Avant : texte vide (champs « title » et « body » absents), probabilité absente lue 0, optimiste inventé à 0
    assert out['scenarios']['neutre']['body'] == 'Statu quo' and out['scenarios']['neutre']['probability'] == 0.5
    assert out['scenarios']['pessimiste']['probability'] is None and 'optimiste' not in out['scenarios']
    empty = DecisionFramework()._build_oracle(_RC({'oracle:latest': dict(FUSION, scenarios={},
                                                                         scenarios_reason='modèle indisponible')}))
    assert empty['scenarios'] == {} and empty['scenarios_status'] == 'unavailable'
    assert empty['scenarios_reason'] == 'modèle indisponible'
