"""Premier lot de rectifications des rapports (15 octobre 2026) : sous-scores du Fear & Greed, statut du tableau Z et lecture par le signe,
relations causales explicites (type, corroboration calculée, sources), notice méthodologique en trois couches dynamiques,
méthodologie du Facteur Z en fin de rapport."""

import html as _html
import re

import pytest

from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import data_snapshot as ds
from Flask.services import report_blocks as rb
from Flask.services import report_document as rd
from Flask.services import report_labels as rl
from Flask.services import report_layout as lay
from Flask.services import report_resources as rr
from Flask.services import report_text as rt


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    """Aucun service externe : chaque lecture Redis non simulée coûterait un délai de connexion."""
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_get', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(rc, 'redis_set', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(rc, 'persist_indicator', lambda *a, **k: None, raising=False)


def plain(html: str) -> str:
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', html)))


FG = {'value': 62, 'classification': 'Greed',
      'components': {'vix': 81, 'momentum': 42, 'safe_haven': 29, 'breadth': 61, 'factor_z': 75},
      'weights_used': {'vix': .25, 'momentum': .25, 'safe_haven': .2, 'breadth': .15, 'factor_z': .15},
      'inputs': {'vix': 15.08, 'momentum': 0.46, 'safe_haven': 1.2, 'breadth': [5, 8], 'factor_z': 0.71}, 'data_coverage': 100}


# ── A. Fear & Greed : des sous-scores, pas des niveaux de marché ──────────────────────────────────────────────

def test_fear_greed_rows_are_named_as_component_scores_with_their_market_input_and_weight():
    snap = {'snapshot_at': '2026-10-15T08:00:00+00:00', 'fear_greed_market': FG}
    fr, en = plain(rb.fear_greed(snap, 'fr')), plain(rb.fear_greed(snap, 'en'))
    assert 'Sous-score de volatilité (VIX) 81' in fr and 'VIX à 15,08 · poids 25 %' in fr
    assert 'VIX component score 81' in en and 'VIX at 15.08 · weight 25%' in en
    assert '5 indice(s) sur 8 en hausse' in fr and '5 of 8 indices up' in en
    assert 'ce n\'est pas un niveau de marché' in fr and 'it is not a market level' in en
    assert 'Vix' not in fr + en                                       # l'ancien libellé « Vix 81 », lu comme un VIX de 81


def test_fear_greed_without_recorded_inputs_shows_no_reconstructed_value():
    """Un cache écrit avant ce lot n'a ni `inputs` ni `weights_used` : aucune valeur n'est reconstituée, le sous-score reste lisible."""
    old = {'value': 34, 'components': {'vix': 28, 'momentum': 41}}
    html = rb.fear_greed({'snapshot_at': '2026-10-15T08:00:00+00:00', 'fear_greed_market': old}, 'fr')
    assert 'Sous-score de volatilité (VIX)' in html and 'VIX à' not in html and 'poids' not in html.lower() and 'ce n&#x27;est pas un niveau de marché' in html


def test_fear_greed_weights_are_the_effective_shares_and_missing_coverage_is_stated():
    partial = dict(FG, components={'vix': 81, 'momentum': 42}, weights_used={'vix': .25, 'momentum': .25}, inputs={}, data_coverage=50)
    text = plain(rb.fear_greed({'fear_greed_market': partial}, 'fr'))
    assert text.count('poids 50 %') == 2 and 'Composants disponibles : 50 % du poids total' in text
    assert 'Composants disponibles' not in plain(rb.fear_greed({'fear_greed_market': FG}, 'fr'))


def test_fear_greed_task_records_the_market_values_behind_each_sub_score(monkeypatch):
    import Flask.tasks.scheduled_tasks as st
    store = {
        'flux:prices:yf:all_indices': {'data': {'indices': {
            '^VIX': {'current_price': 15.08}, '^GSPC': {'change_percent': 0.46}, '^DJI': {'change_percent': 0.2},
            '^IXIC': {'change_percent': -0.1}, '^FCHI': {'change_percent': 0.3}}}},
        'flux:prices:yf:all_materials': {'data': {'commodities': {'GC=F': {'change_percent': 1.2}}}},
        'investo:facteur_z': [{'id': 'a', 'z': 1.0}, {'id': 'b', 'z': -0.5}]}
    saved = {}
    monkeypatch.setattr(st, 'redis_get', lambda key, *a, **k: store.get(key))
    monkeypatch.setattr(st, 'redis_set', lambda key, value, ttl=None: saved.__setitem__(key, value))
    out = st.compute_market_fear_greed.run()
    assert out['success']
    payload = saved['economic:market_fear_greed:latest']
    assert payload['inputs'] == {'vix': 15.08, 'momentum': 0.46, 'safe_haven': 1.2, 'breadth': [3, 4], 'factor_z': 0.75}
    assert payload['components']['vix'] == 81 and payload['weights_used']['vix'] == 0.25     # le calcul lui-même n'a pas changé


def test_snapshot_keeps_weights_and_inputs_of_the_fear_greed(monkeypatch):
    import Flask.utils.redis_cache as rc
    cache = {'economic:market_fear_greed:latest': dict(FG, fetched_at='x'),
             'investo:facteur_z': [{'id': 'rare', 'z': -1.25, 'rss': 60, 'social': 35, 'rssVol': 120, 'socVol': 30, 'interp': 'x'},
                                   {'id': 'tech', 'z': 0.1, 'rssVol': 'n/a'}]}
    monkeypatch.setattr(rc, 'redis_get', lambda key, *a, **k: cache.get(key), raising=False)
    monkeypatch.setattr(rc, 'redis_conn', lambda: None, raising=False)
    snap = ds.collect_market_snapshot()
    assert snap['fear_greed_market']['weights_used']['vix'] == .25 and snap['fear_greed_market']['inputs']['vix'] == 15.08
    rare, tech = snap['facteur_z_sectors']
    assert (rare['rss_n'], rare['social_n'], rare['rss'], rare['social']) == (120, 30, 60, 35)
    assert 'rss_n' not in tech                                        # une valeur illisible n'est pas recopiée


def test_prompt_names_the_fear_greed_components_as_scores_not_market_levels():
    text = ds.format_snapshot_for_prompt({'snapshot_at': '2026-10-15T08:00:00+00:00', 'fear_greed_market': FG})
    assert 'volatility (VIX) score=81 (VIX 15.08, weight 25%)' in text and 'NOT market levels' in text
    assert 'vix=81' not in text                                       # l'ancien « Composants : vix=81 » faisait lire un VIX de 81


# ── B. Facteur Z : statut du tableau, lecture par le signe ────────────────────────────────────────────────

def z_snap(*pairs):
    return {'snapshot_at': '2026-10-15T08:00:00+00:00', 'facteur_z_sectors': [{'id': i, 'z': z} for i, z in pairs]}


def test_status_line_when_the_largest_gap_crosses_divergence_but_not_the_marked_threshold():
    html = rb.facteur_z(z_snap(('rare', -1.25), ('energy', 0.3)), 'fr')
    text = plain(html)
    assert "Aucun secteur n'atteint le seuil d'écart marqué (|Z| ≥ 2)" in text
    assert 'Écart le plus marqué observé : Terres rares (−1,25)' in text and "seuil d'écart marqué non atteint" in text
    assert '<tr class="mid"><td>Terres rares' in html and 'class="strong"' not in html


def test_status_line_for_marked_gaps_and_for_no_divergence_at_all():
    marked = plain(rb.facteur_z(z_snap(('energy', 2.4), ('rare', -2.0), ('tech', 0.2)), 'en'))
    assert 'Marked gap (|Z| ≥ 2): Energy (+2.40), Rare earths (−2.00).' in marked
    none = plain(rb.facteur_z(z_snap(('tech', 0.4), ('energy', -1.1)), 'en'))
    assert 'No sector reaches the divergence threshold (|Z| ≥ 1.2)' in none and 'Largest gap observed: Energy (−1.10)' in none
    assert 'class="mid"' not in rb.facteur_z(z_snap(('tech', 0.4), ('energy', -1.1)), 'en')       # 1,1 n'est pas une divergence


@pytest.mark.parametrize('z,fr', [
    (1.5, 'Réseaux sociaux nettement plus positifs que la presse — euphorie retail possible'),
    (0.7, 'Réseaux sociaux un peu plus positifs que la presse'),
    (0.2, 'Narratifs alignés — pas de dissonance notable'),
    (-0.5, 'Réseaux sociaux un peu moins positifs que la presse'),
    (-2.3, 'Réseaux sociaux nettement moins positifs que la presse — scepticisme du public possible'),
])
def test_reading_follows_the_sign_of_z(z, fr):
    assert rl.z_reading(z, 'fr') == fr


def test_investo_texts_for_negative_z_are_never_shown_because_they_say_the_opposite_of_the_formula():
    """z = (social − presse) / 20. Pour z < 0, Investo-Meter écrit « Presse plus négative que le social » : c'est l'inverse."""
    snap = {'facteur_z_sectors': [{'id': 'rare', 'z': -1.4, 'interp_key': 'fz_press_negative',
                                   'interp': 'Presse plus négative que le social — risque potentiellement sous-estimé'},
                                  {'id': 'tech', 'z': -0.6, 'interp_key': 'fz_slight_press', 'interp': 'Léger scepticisme de la presse'}]}
    for lang in ('fr', 'en'):
        text = plain(rb.facteur_z(snap, lang))
        assert 'plus négative' not in text and 'more negative' not in text and 'scepticisme de la presse' not in text and 'press scepticism' not in text
    prompt = ds.format_snapshot_for_prompt(snap)
    assert 'plus négative' not in prompt and 'Réseaux sociaux nettement moins positifs que la presse' in prompt


def test_sector_volumes_appear_only_when_both_counts_are_known():
    snap = {'facteur_z_sectors': [{'id': 'rare', 'z': -1.25, 'rss_n': 120, 'social_n': 30}, {'id': 'tech', 'z': 0.1, 'rss_n': 50}]}
    text = plain(rb.facteur_z(snap, 'fr'))
    assert 'presse : 120 articles · réseaux : 30 publications' in text and text.count('publications') == 1


def test_the_figure_note_says_the_z_is_a_scaled_gap_and_not_a_statistical_test():
    for lang, words in (('fr', 'pas un test statistique'), ('en', 'not a statistical test')):
        note = plain(rb.facteur_z(z_snap(('tech', 0.4)), lang).split('gp-fig-note')[1])
        assert words in note and '24' in note and '40' in note
    assert 'significatif' not in rl.labels('fr')['z_note'] and 'significant' not in rl.labels('en')['z_note']


def test_prompt_gives_the_definition_of_the_sector_z_and_only_divergent_sectors():
    text = ds.format_snapshot_for_prompt(z_snap(('rare', -1.25), ('tech', 0.1), ('energy', 0.9)))
    assert 'PAS un test statistique' in text and 'Z > 0 = réseaux plus positifs que la presse' in text
    assert 'rare : Z=-1.25' in text and 'tech : Z' not in text and 'energy : Z' not in text


def test_z_methodology_block_describes_only_what_the_report_uses():
    full = plain(rb.zfactor_methodology('fr', sector=True, feeds_fear_greed=True, has_global=True))
    assert 'Facteur Z — méthodologie' in full and '÷ 20' in full and 'ni un test statistique' in full
    assert 'sous-score « dissonance »' in full and 'Facteur Z global (V3.2)' in full and '§3.2' in full
    only_sector = plain(rb.zfactor_methodology('en', sector=True))
    assert 'Z = (social sentiment − press sentiment) ÷ 20' in only_sector and 'global Z-factor' not in only_sector and 'dissonance' not in only_sector
    only_global = plain(rb.zfactor_methodology('en', sector=False, has_global=True))
    assert 'global Z-factor' in only_global and '÷ 20' not in only_global
    assert rb.zfactor_methodology('en', sector=False) == ''


# ── C. Relations causales explicites ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('tag,conf,relation', [
    ('[CAUSAL: A -> B (confidence: high; type: causal)]', 'high', 'causal'),
    ('[CAUSAL: A -> B (type: precursor, confidence: medium)]', 'medium', 'precursor'),
    ('[CAUSAL: A -> B (confiance: faible ; type : association)]', 'low', 'association'),
    ('[CAUSAL: A -> B (confidence: high; type: documented causality)]', 'high', 'causal'),
    ('[CAUSAL: A -> B, type: corrélation]', None, 'association'),
    ('[CAUSAL: A -> B (confidence: high; type: tendance mystérieuse)]', 'high', None),     # type inconnu : jamais deviné
    ('[CAUSAL: A -> B (confidence: high)]', 'high', None),                                  # format d'avant ce lot
])
def test_causal_tag_carries_an_optional_relation_type(tag, conf, relation):
    _, chains = rt.extract_causal(f'Texte [1]. {tag}')
    assert len(chains) == 1 and chains[0]['confidence'] == conf and chains[0]['relation'] == relation
    assert chains[0]['cause'] == 'A' and chains[0]['effect'] == 'B'


def test_a_word_type_inside_the_effect_is_not_taken_for_the_relation_type():
    _, chains = rt.extract_causal('Texte. [CAUSAL: A -> prix du type X (confidence: high)]')
    assert chains[0]['effect'] == 'prix du type X' and chains[0]['relation'] is None


def test_references_of_a_relation_are_those_of_its_paragraph_its_list_item_or_the_previous_paragraph():
    raw = ("Premier [3, 4]. Suite [5]. [CAUSAL: A -> B (confidence: high)]\n\n"
           "Isolé [9].\n\n[CAUSAL: C -> D (confidence: low)]\n\n"
           "- point [7] [CAUSAL: E -> F (confidence: medium)]\n- autre [8]\n\n"
           "Sans renvoi. [CAUSAL: G -> H (confidence: low)]")
    _, chains = rt.extract_causal(raw)
    assert [c['cited'] for c in chains] == [[('a', 3), ('a', 4), ('a', 5)], [('a', 9)], [('a', 7)], []]


def _articles(*items):
    return [{'ref': i, 'source': s, 'source_type': t} for i, (s, t) in enumerate(items, 1)]


def chain_with(cited):
    return {'n': 1, 'cause': 'a', 'effect': 'b', 'confidence': 'high', 'relation': 'causal', 'cited': cited}


def corroboration(cited, order, articles, rag=None):
    c = chain_with(cited)
    rt.enrich_chains([c], order, articles, rag)
    return c['corroboration'], c['n_sources'], c['n_fragile'], c['sources']


ARTS = _articles(('Reuters', 'agency'), ('Le Monde', ''), ('Les Echos', ''), ('TASS', 'state_media'), ('r/worldnews', 'social'),
                 ('Le Monde', ''), ('Reuters', 'agency'))
ORDER = [('a', k) for k in range(1, 8)]


def test_corroboration_levels_are_computed_from_the_cited_distinct_sources():
    a = lambda *ns: [('a', n) for n in ns]
    assert corroboration([], ORDER, ARTS)[0] == 'none'
    assert corroboration(a(4, 5), ORDER, ARTS)[:3] == ('fragile', 2, 2)                      # que des sources à attribuer
    assert corroboration(a(1), ORDER, ARTS)[:2] == ('single', 1)
    assert corroboration(a(1, 7), ORDER, ARTS)[:2] == ('single', 1)                          # deux articles, un même éditeur
    assert corroboration(a(1, 2), ORDER, ARTS)[:2] == ('moderate', 2)
    assert corroboration(a(1, 2, 3), ORDER, ARTS)[:2] == ('strong', 3)
    assert corroboration(a(1, 2, 4), ORDER, ARTS)[:3] == ('moderate', 3, 1)                  # une source à attribuer ne corrobore pas


def test_dangling_references_and_annex_numbers_and_rag_documents():
    level, n, _, sources = corroboration([('a', 2), ('a', 3), ('a', 6)], [('a', 3), ('a', 2)], ARTS)    # 6 a été retiré du texte
    assert (level, n) == ('moderate', 2) and sources == [1, 2]                                         # numéros d'annexe, dans l'ordre
    assert corroboration([('a', 2), ('r', 1)], [('a', 2), ('r', 1)], ARTS, [{'source': 'FMI'}])[:2] == ('moderate', 2)
    assert corroboration([('a', 1), ('a', 7)], [('a', 1), ('a', 7)], [dict(ARTS[0]), dict(ARTS[6], source=None)])[:2] == ('moderate', 2)  # sans nom : distinctes


def test_a_publisher_both_solid_and_fragile_counts_as_fragile():
    arts = _articles(('Daily', ''), ('Daily', 'opinion'))
    assert corroboration([('a', 1), ('a', 2)], [('a', 1), ('a', 2)], arts)[:3] == ('fragile', 1, 1)


def test_causal_component_shows_type_corroboration_sources_and_model_confidence():
    chain = {'n': 1, 'cause': 'sanctions', 'effect': 'Brent', 'confidence': 'high', 'relation': 'causal', 'corroboration': 'moderate',
             'n_sources': 3, 'n_fragile': 1, 'sources': [2, 5, 9]}
    fr, en = plain(lay.causal_component(chain, 'fr')), plain(lay.causal_component(chain, 'en'))
    assert 'Relation causalité documentée' in fr and 'Corroboration 3 sources distinctes (dont 1 à attribuer)' in fr
    assert 'Sources [2] [5] [9]' in fr and 'Confiance du modèle élevée' in fr
    assert 'Relation documented causality' in en and 'Model confidence high' in en
    html = lay.causal_component(chain, 'fr')
    assert 'href="#src-5"' in html and 'data-relation="causal"' in html and 'data-corroboration="moderate"' in html
    assert 'title="Estimation déclarée par le modèle, non mesurée' in html and 'title="Calculée par le système' in html
    assert 'Confiance élevée' not in html                                      # l'ancien libellé, ambigu


def test_causal_component_omits_what_is_unknown_and_caps_the_source_links():
    bare = lay.causal_component({'n': 1, 'cause': 'a', 'effect': 'b', 'confidence': None}, 'en')
    assert 'gp-causal-meta' not in bare and 'Relation' not in bare and 'Corroboration' not in bare
    many = lay.causal_component({'n': 1, 'cause': 'a', 'effect': 'b', 'confidence': 'low', 'sources': list(range(1, 10)),
                                 'corroboration': 'strong', 'n_sources': 9, 'n_fragile': 0}, 'en')
    assert many.count('<a href="#src-') == lay.MAX_SOURCE_LINKS and '+3' in many
    none = plain(lay.causal_component({'n': 1, 'cause': 'a', 'effect': 'b', 'confidence': 'low', 'corroboration': 'none',
                                       'n_sources': 0, 'n_fragile': 0, 'sources': []}, 'fr'))
    assert 'Corroboration aucune source citée' in none and 'Sources [' not in none


def test_omega_feed_keeps_existing_fields_and_adds_what_the_system_measured():
    _, chains = rt.extract_causal('Brent [1, 2]. [CAUSAL: A -> B (confidence: high; type: precursor)]')
    rt.enrich_chains(chains, [('a', 1), ('a', 2)], _articles(('Reuters', 'agency'), ('Le Monde', '')))
    entry = rt.causal_feed(chains, 'economique-strategique', '2026-10-15T10:00:00')['causal_chains'][0]
    assert entry['confidence'] == 'haute' and entry['confidence_score'] == 0.9 and entry['cause'] == 'A'     # champs historiques inchangés
    assert (entry['relation_type'], entry['corroboration'], entry['supporting_sources'], entry['fragile_sources']) == ('precursor', 'moderate', 2, 0)
    legacy = rt.causal_feed(rt.extract_causal('[CAUSAL: A -> B (confidence: low)]')[1], 'x', 't')['causal_chains'][0]
    assert 'relation_type' not in legacy and 'corroboration' not in legacy


# ── Plafond de la confiance publiée par la corroboration (décision du 15 octobre 2026) ────────────────────────

CAP_EXPECTED = {
    'none': {'high': 'low', 'medium': 'low', 'low': 'low'}, 'fragile': {'high': 'low', 'medium': 'low', 'low': 'low'},
    'single': {'high': 'medium', 'medium': 'medium', 'low': 'low'},
    'moderate': {'high': 'high', 'medium': 'medium', 'low': 'low'}, 'strong': {'high': 'high', 'medium': 'medium', 'low': 'low'},
}


@pytest.mark.parametrize('corroboration', list(CAP_EXPECTED))
@pytest.mark.parametrize('declared', ['high', 'medium', 'low'])
def test_the_published_confidence_is_the_declared_one_capped_never_raised(declared, corroboration):
    assert rt.effective_confidence(declared, corroboration, enabled=True) == CAP_EXPECTED[corroboration][declared]


def test_an_unmeasured_corroboration_or_a_switched_off_cap_leaves_the_declared_confidence():
    assert rt.effective_confidence('high', None, enabled=True) == 'high' and rt.effective_confidence('high', 'unknown', enabled=True) == 'high'
    assert rt.effective_confidence('high', 'none', enabled=False) == 'high' and rt.effective_confidence(None, 'none', enabled=True) is None


def feed_of(*specs):
    chains = [{'n': i, 'cause': f'c{i}', 'effect': f'e{i}', 'confidence': conf, 'corroboration': corr, 'n_sources': n, 'n_fragile': 0}
              for i, (conf, corr, n) in enumerate(specs, 1)]
    return rt.causal_feed(chains, 'economique-strategique', '2026-10-15T10:00:00')['causal_chains']


def test_feed_publishes_the_capped_confidence_and_keeps_what_the_model_declared():
    capped, kept, legacy = feed_of(('high', 'single', 1), ('high', 'strong', 4))[0], feed_of(('high', 'strong', 4))[0], None
    assert (capped['confidence'], capped['confidence_score'], capped['capped_by']) == ('moyenne', 0.6, 'single')
    assert (capped['declared_confidence'], capped['declared_confidence_score']) == ('haute', 0.9)
    assert (kept['confidence'], kept['confidence_score']) == ('haute', 0.9) and 'capped_by' not in kept
    legacy = rt.causal_feed(rt.extract_causal('Texte. [CAUSAL: A -> B (confidence: high)]')[1], 'x', 't')['causal_chains'][0]
    assert legacy['confidence_score'] == 0.9 and 'capped_by' not in legacy                  # rapport d'avant ce lot : rien n'est plafonné


def test_the_cap_can_be_switched_off_without_a_deployment(monkeypatch):
    monkeypatch.setenv('REPORT_CAUSAL_CAP', '0')
    entry = feed_of(('high', 'none', 0))[0]
    assert entry['confidence'] == 'haute' and 'capped_by' not in entry
    monkeypatch.setenv('REPORT_CAUSAL_CAP', '1')
    assert feed_of(('high', 'none', 0))[0]['confidence'] == 'faible'


def test_trade_bot_no_longer_reads_uncorroborated_high_chains_as_decisive():
    """Trois chaînes « high » faisaient un signal décisif (le Trade-Bot se passe alors du LLM) quelle que soit leur corroboration."""
    from Flask.modules.tradebot.causal_learning import assess_chains_with_reliability
    corroborated = assess_chains_with_reliability(feed_of(('high', 'strong', 4), ('high', 'moderate', 2), ('high', 'strong', 3)), {})
    alone = assess_chains_with_reliability(feed_of(('high', 'none', 0), ('high', 'fragile', 2), ('high', 'single', 1)), {})
    assert corroborated['signal'] == 'strong' and corroborated['decisive'] is True
    assert alone['decisive'] is False and alone['signal'] != 'strong' and alone['avg_reliability'] < 0.5


def test_cli_shows_which_chains_of_the_published_feed_were_capped(monkeypatch, capsys):
    import Flask.utils.redis_cache as rc
    feed = {'name': 'EMMA Intelligence — x', 'dateCreated': '2026-10-15T10:00:00',
            'causal_chains': feed_of(('high', 'single', 1), ('medium', 'strong', 3))}
    monkeypatch.setattr(rc, 'redis_get', lambda key, *a, **k: feed if key == 'omega:report_causal_chains' else None, raising=False)
    assert rt._main(['--env', '/nonexistent']) == 0
    out = capsys.readouterr().out
    assert 'haute → moyenne' in out and 'single' in out and '1 chaîne(s) plafonnée(s) sur 2' in out


def test_prompt_asks_for_the_relation_type_and_for_references_inside_the_paragraph():
    from Flask.services import report_generator as rg
    prompt = rg.ReportGenerator()._build_augmented_prompt('q', 'economique-strategique', fx.articles(), {}, ai_preference='remote', lang='en')
    assert 'type: causal)]' in prompt and 'precursor = one phenomenon observed before the other' in prompt
    assert 'association = concurrent movements, no causal claim' in prompt and 'YOUR own estimate' in prompt
    assert 'Do not label an association as causal' in prompt


# ── 4. Notice méthodologique en trois couches ────────────────────────────────────────────────────────────────

def test_snapshot_formatter_reports_exactly_the_sections_it_wrote():
    snap = {'snapshot_at': 'x', 'fear_greed_market': FG, 'vix': {'value': 15.0}, 'indices': {'^GSPC': {'name': 'S&P', 'price': 1, 'change_percent': 0}},
            'macro_weo': {}, 'energy_mix': {}, 'facteur_z_sectors': [{'id': 'a', 'z': 0.1}],
            'quant_lab': {'carry_trade': {'cpi_score': 40}, 'game_theory': {'overall_risk': ''}, 'regime': {'regime': 'calm', 'score': 1}},
            'flux_risk': {'a': {'risk_score': 3, 'material': 'm', 'region': 'r'}}}
    used = []
    text = ds.format_snapshot_for_prompt(snap, used)
    assert used == ['fear_greed_market', 'vix', 'indices', 'facteur_z_sectors', 'flux_risk', 'carry_trade', 'regime']
    assert 'Carry Trade CPI' in text and 'THEORIE DES JEUX' not in text                       # écrit seulement ce qui est marqué
    assert ds.format_snapshot_for_prompt(snap) == text                                        # `used` est facultatif


RES = {'snapshot_used': ['indices', 'commodities', 'vix', 'fear_greed_market', 'facteur_z_sectors', 'carry_trade', 'macro_weo', 'indices'],
       'sentiment_stats': True, 'rag_docs': 3, 'rag_summary': True, 'intelligence': True, 'pattern': False, 'prompt_chars': 187000}
STATS = {'selected': 400, 'pool': 9000, 'window_hours': 48, 'off_topic': 100, 'excluded_topics': 20, 'duplicates': 7}
SNAP = {'snapshot_at': '2026-10-15T08:00:00+00:00'}


def describe(resources=RES, lang='en', **kw):
    args = dict(lang=lang, stats=STATS, snapshot=SNAP, model='gemini-3.5-flash-lite', figure_ids=['fear_greed_gauge', 'market_indices', 'theme_distribution'],
                satellite_places=['Strait of Hormuz'], cited_articles=64, selected=400, data_refs=5, chains=3,
                citation_check={'checked': 41, 'flagged_total': 2})
    args.update(kw)
    return rr.describe(resources, **args)


def test_three_layers_list_only_what_was_used():
    d = describe()
    source, derived, synth = ' '.join(d['source']), ' '.join(d['derived']), ' '.join(d['synth'])
    assert '400 press articles kept out of 9000 in the 48 h window (120 off-topic discarded, 7 duplicates merged)' in source
    assert 'Market data captured at 2026-10-15 08:00 UTC: stock indices and currencies, commodities, VIX, IMF macroeconomic forecasts.' in source
    assert '3 knowledge-base document(s)' in source
    assert 'the model does not see them' in source and 'Strait of Hormuz' in source
    assert 'market Fear & Greed index (composite), sector Z-factor, carry-trade pressure (CPI), corpus sentiment statistics' in derived
    assert 'structured knowledge-base context' in derived and 'Intelligence Engine' in derived
    assert 'Pattern Engine' not in derived and 'game theory' not in derived and 'ESI' not in derived          # non utilisés : absents
    assert 'Figures produced by the system: 3' in derived and 'Data not passed to the model: Stock indices — 3-month change (base 100), Breakdown by theme' in derived
    assert 'Model: gemini-3.5-flash-lite.' in synth and 'about 187 thousand characters' in synth
    assert '64 articles cited out of 400 read (16%). 5 reference(s) to market data. 3 causal relation(s).' in synth
    assert 'Automatic citation check: 2 alert(s) out of 41 checked sentences' in synth


def test_minimal_generation_does_not_suggest_that_every_module_took_part():
    res = {'snapshot_used': ['indices'], 'sentiment_stats': True, 'rag_docs': 0, 'rag_summary': False, 'intelligence': False, 'pattern': False}
    d = describe(res, satellite_places=[], figure_ids=[], chains=0, data_refs=0, citation_check=None, selected=400)
    assert d['source'][1].endswith('stock indices and currencies.') and len(d['source']) == 2
    assert d['derived'] == ['corpus sentiment statistics.']
    assert not any('Pattern' in x or 'Z-factor' in x or 'knowledge-base' in x for x in d['source'] + d['derived'])
    assert not any('causal' in x for x in d['synth'])


def test_fallback_model_unknown_transmission_and_french():
    assert 'Model: gemini-3.1-flash-lite (fallback from gemini-3.5-flash-lite).' in describe(model='gemini-3.1-flash-lite', fallback_from='gemini-3.5-flash-lite')['synth']
    unknown = describe(None)
    assert unknown['synth'][-1].startswith('The detail of the data passed to the model is not available')
    assert not any('Market data' in x for x in unknown['source']) and unknown['derived'] == ['Figures produced by the system: 3 (the model does not receive their image). Data not passed to the model: Stock indices — 3-month change (base 100), Breakdown by theme.']
    assert 'Modèle : gemini-3.5-flash-lite.' in describe(lang='fr')['synth']
    assert "Texte transmis au modèle : environ 187 milliers de caractères." in describe(lang='fr')['synth']


LLM_TEXT = fx.REPORT_FR.replace("(confiance: haute)]", "(confidence: high; type: causal)]")


def render(lang='fr', resources=RES, snapshot=None, figures=None, text=LLM_TEXT):
    corpus = {'articles': [dict(a, ref=i) for i, a in enumerate(fx.articles(), 1)], 'stats': dict(STATS)}
    return rd.render_report(raw_text=text, report_type='economique-strategique', lang=lang, corpus=corpus, snapshot=snapshot or fx.SNAPSHOT,
                            figures=figures or {}, model='stub-model', resources=resources, with_style=False)


def test_document_orders_annex_then_z_methodology_then_three_layer_note():
    report = render(figures={'facteur_z_table': '<div data-chart-id="facteur_z_table"></div>'})
    html = report['html']
    assert html.index('id="annex"') < html.index('class="gp-zmethod"') < html.index('class="gp-note"')
    note = html[html.index('class="gp-note"'):]
    assert note.index('Données sources') < note.index('Analyses dérivées') < note.index('Synthèse du rapport') < note.index("Échelle de probabilité")
    assert 'Facteur Z — méthodologie' in html and 'Modèle : stub-model.' in note
    assert report['quality']['method_layers']['synth'][0] == 'Modèle : stub-model.'


def test_no_z_methodology_when_the_report_does_not_use_the_z_factor():
    res = dict(RES, snapshot_used=['indices', 'vix'])
    assert 'gp-zmethod' not in render(resources=res)['html']
    assert 'gp-zmethod' in render(resources=dict(RES, snapshot_used=['facteur_z']))['html']          # le Facteur Z global transmis suffit
    assert 'gp-zmethod' not in render(resources=None)['html']


def test_chains_of_the_document_carry_the_system_measures_and_the_model_declarations():
    report = render()
    first = report['chains'][0]
    assert first['confidence'] == 'high' and first['relation'] == 'causal'
    assert first['corroboration'] in ('none', 'fragile', 'single', 'moderate', 'strong') and 'sources' in first and 'cited' not in first
    assert 'class="gp-chip gp-corr' in report['html'] and 'Confiance du modèle' in report['html']


def test_render_without_resources_or_snapshot_still_works_as_for_the_local_model():
    report = rd.render_report(raw_text=fx.REPORT_FR, report_type='economique-strategique', lang='fr',
                              corpus={'articles': [], 'stats': {'selected': 12, 'pool': 12}}, model='llama.cpp', with_style=False)
    note = report['html'][report['html'].index('class="gp-note"'):]
    assert 'Modèle : llama.cpp.' in note and '12 articles de presse retenus.' in note
    assert 'Données de marché' not in note and 'articles cités sur' not in note


# ── Génération de bout en bout : le générateur transmet ce qu'il a réellement écrit dans le prompt ─────────────

def test_prompt_builder_fills_resources_with_what_the_prompt_really_contains(monkeypatch):
    from Flask.services import report_generator as rg
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_get', lambda *a, **k: None, raising=False)
    snap = dict(fx.SNAPSHOT, snapshot_at='2026-10-15T08:00:00+00:00')
    res = {}
    prompt = rg.ReportGenerator()._build_augmented_prompt(
        'q', 'economique-strategique', fx.articles(), {'context_summary': 'Indicateurs : ...', 'documents': [{'title': 't'}] * 2},
        ai_preference='remote', market_snapshot=snap, lang='en', resources_out=res)
    assert res['snapshot_used'] == ['fear_greed_market', 'vix', 'indices', 'commodities', 'facteur_z_sectors', 'carry_trade', 'logistics']
    assert res['rag_docs'] == 2 and res['rag_summary'] and res['sentiment_stats'] and res['pattern'] is False
    assert 'KNOWLEDGE-BASE CONTEXT' in prompt and 'Carry Trade CPI' in prompt
    empty = {}
    rg.ReportGenerator()._build_augmented_prompt('q', 'economique-strategique', fx.articles(), {}, ai_preference='remote', lang='en', resources_out=empty)
    assert empty['snapshot_used'] == [] and empty['rag_docs'] == 0 and empty['rag_summary'] is False
