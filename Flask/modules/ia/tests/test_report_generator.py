"""Génération de bout en bout (IA distante simulée) : corpus par domaine, prompt, assemblage, porte de qualité, flux OMEGA
(audit rapports, 8 octobre 2026)."""

import pytest

from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import report_generator as rg
from Flask.services import report_text


class StubLLM:
    def __init__(self, outputs, success=True):
        self.outputs, self.success, self.calls = list(outputs), success, []

    def get_adaptive_params(self, provider, model):
        return {'context_length': 1_048_576, 'max_content_extract': 1200, 'max_rag_context': 30000, 'max_output_tokens': 48000}

    def generate_structured(self, system_prompt, user_prompt, report_type, provider_id, model, max_tokens):
        self.calls.append({'system': system_prompt, 'user': user_prompt})
        text = self.outputs.pop(0) if self.outputs else ''
        return {'success': self.success, 'content': text, 'model': 'stub-model', 'provider': 'stub',
                'generation_time_ms': 5, 'error': '' if self.success else 'panne simulée'}


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    """Heure figée à celle des articles de test : la fenêtre de lecture du corpus suit l'horloge, et les tests échouaient
    quelques jours après leur écriture (tous les articles hors fenêtre, repli sans filtre thématique)."""
    class Frozen(rg.datetime):
        @classmethod
        def now(cls, tz=None):
            return fx.NOW if tz is None else fx.NOW.replace(tzinfo=rg.timezone.utc).astimezone(tz)
    monkeypatch.setattr(rg, 'datetime', Frozen)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Ni imagerie satellite (réseau), ni Redis : les tests ne dépendent d'aucun service externe."""
    import Flask.services.chart_generator as cg
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(cg, 'generate_satellite_block', lambda *a, **k: '', raising=True)
    monkeypatch.setattr(rc, 'redis_get', lambda *a, **k: None, raising=False)


@pytest.fixture
def published(monkeypatch):
    feeds = []
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_set', lambda key, value, ttl=None: feeds.append((key, value, ttl)), raising=False)
    return feeds


def make(llm):
    return rg.ReportGenerator(remote_llm_service=llm)


def run(llm, report_type='economique-strategique', lang='fr', charts=('fear_greed_gauge', 'snapshot_indices'), articles=None):
    return make(llm).generate_strategic_report(
        user_query='rapport', report_type=report_type, articles=articles if articles is not None else fx.articles(),
        ai_preference='remote', provider='stub', model='', selected_charts=list(charts) or None,
        market_snapshot=fx.SNAPSHOT, lang=lang, pool_info={'themes': {}, 'feed_categories': {}})


def test_prompt_contains_only_relevant_articles_all_of_them_and_the_rigor_rules(published):
    llm = StubLLM([fx.REPORT_FR])
    run(llm)
    system, user = llm.calls[0]['system'], llm.calls[0]['user']
    prompt = system + '\n' + user
    assert 'NBA' not in prompt                                     # hors sujet écarté du corpus
    assert 'ALL provided in full' in user and 'relevant articles' in user
    assert 'Le pétrole bondit après de nouvelles sanctions contre l\'Iran' in user
    assert 'ONLY the qualitative scale' in system and 'Never recall figures from memory' in system
    assert 'Supplementary' not in prompt and 'SUPPLEMENTARY RESEARCH' not in prompt   # sources de mémoire retirées
    assert '<!-- CHART' not in prompt                                # plus de repères de graphique à poser
    assert 'Not yet analysed 1' in user                              # l'article non analysé n'est pas compté neutre
    assert '## Points clés' in user and 'Scénario A' in user and '| Date | Événement |' in user


def test_economic_report_excludes_pure_geopolitics_and_geopolitical_report_excludes_markets(published):
    eco = StubLLM([fx.REPORT_FR]); run(eco)
    assert 'Kharkiv' not in eco.calls[0]['user'] and 'Oil prices jump' in eco.calls[0]['user']
    geo = StubLLM([fx.REPORT_FR]); run(geo, 'geopolitique-securite')
    assert 'Kharkiv' in geo.calls[0]['user'] and 'Wall Street closes lower' not in geo.calls[0]['user']


def test_figures_are_placed_in_the_text_by_plan_and_by_valid_model_marker(published):
    no_marker = fx.REPORT_FR.replace('<!-- CHART:fear_greed_gauge -->', '')
    html = run(StubLLM([no_marker]), 'synthese')['report_html']
    assert html.index('id="sec-2"') < html.index('data-chart-id="fear_greed_gauge"') < html.index('id="sec-3"')   # plan : section 2
    assert html.index('id="sec-2"') < html.index('data-chart-id="snapshot_indices"') < html.index('id="sec-3"')
    html = run(StubLLM([fx.REPORT_FR]), 'synthese')['report_html']                 # repère valide du modèle : respecté (section 1)
    assert html.index('id="sec-1"') < html.index('data-chart-id="fear_greed_gauge"') < html.index('id="sec-2"')
    assert html.count('data-chart-id="fear_greed_gauge"') == 1


def test_report_document_is_assembled_with_cited_sources_only(published):
    result = run(StubLLM([fx.REPORT_FR]), 'synthese')
    html = result['report_html']
    assert result['success'] is True
    assert html.startswith('<article class="gp-report"') and 'Points clés' in html
    assert 'CAUSAL' not in html and '│' not in html and 'Supplementary' not in html and 'FMI' not in html
    meta = result['metadata']
    assert meta['articles_selected'] == meta['corpus']['selected'] > 0
    q = meta['document']['quality']
    assert q['sections'] == 7 and q['chains'] == 3 and q['scenarios'] == 3 and q['issues']['critical'] == []
    assert len(meta['document']['citations']) == q['cited']


def test_omega_feed_receives_the_chains_with_the_legacy_vocabulary(published):
    run(StubLLM([fx.REPORT_FR]))
    key, feed, ttl = published[-1]
    assert key == 'omega:report_causal_chains' and ttl == 21600
    chains = feed['causal_chains']
    assert [c['declared_confidence'] for c in chains] == ['haute', 'haute', 'moyenne']        # ce que le modèle a écrit
    # publié : la 2e relation (schéma converti, une seule source dans le paragraphe qui précède) est plafonnée par sa corroboration
    assert [c['confidence'] for c in chains] == ['haute', 'moyenne', 'moyenne'] and chains[1]['capped_by'] == 'single'
    assert [c['confidence_score'] for c in chains] == [0.9, 0.6, 0.6] and 'capped_by' not in chains[0]
    assert feed['report_type'] == 'economique-strategique'


def test_truncated_report_is_regenerated_once_and_the_better_one_is_kept(published):
    truncated = "## Points clés\n- Un point [1].\n\n## 1. Synthèse\nUn début de rapport qui s'arrête au milieu d'une phrase sans jamais conclure et qui"
    llm = StubLLM([truncated, fx.REPORT_FR])
    result = run(llm)
    assert len(llm.calls) == 2 and 'INCOMPLETE' in llm.calls[1]['user']
    q = result['metadata']['document']['quality']
    assert q['retried'] is True and q['sections'] == 7 and q['issues']['critical'] == []


def test_a_report_that_stays_incomplete_is_flagged_not_presented_as_complete(published):
    truncated = "## 1. Synthèse\nUn rapport trop court qui s'arrête au milieu d'une phrase et qui"
    result = run(StubLLM([truncated, truncated]))
    q = result['metadata']['document']['quality']
    assert q['retried'] is True and q['issues']['critical']


def test_llm_failure_gives_a_degraded_document_with_the_data_still_there(published):
    result = run(StubLLM([''], success=False))
    html = result['report_html']
    assert result['success'] is False
    assert 'Mode dégradé' in html and 'panne simulée' in html
    assert 'data-chart-id="fear_greed_gauge"' in html and 'data-chart-id="snapshot_indices"' in html


def test_english_report_has_english_labels(published):
    result = run(StubLLM([fx.REPORT_EN]), lang='en')
    html = result['report_html']
    assert 'Key takeaways' in html and 'Annex — Sources cited' in html and 'Methodology note' in html
    assert '<th>Matière' not in html and 'Interprétation</th>' not in html and 'Annexe —' not in html     # étiquettes des blocs
    assert 'Indices and currencies' in html and 'Level' in html and 'Edition of' in html


def test_filter_fallback_when_no_article_matches_the_domain(published):
    arts = [{'id': 1, 'title': 'Recette de la tarte aux pommes', 'source': 'Cuisine', 'content': '', 'pub_date': '2026-10-08 10:00:00', 'themes': []},
            {'id': 2, 'title': 'Résultats du championnat', 'source': 'Sport', 'content': '', 'pub_date': '2026-10-08 09:00:00', 'themes': []}]
    llm = StubLLM([fx.REPORT_FR])
    result = run(llm, articles=arts)
    st = result['metadata']['corpus']
    assert st['filter_fallback'] is True and st['selected'] == 2
    assert 'sans tri par thème' in result['report_html']


def test_split_marker_gives_a_real_system_prompt(published):
    llm = StubLLM([fx.REPORT_FR])
    run(llm)
    assert llm.calls[0]['system'].startswith('You are a senior') and llm.calls[0]['user'].startswith('Produce a')
