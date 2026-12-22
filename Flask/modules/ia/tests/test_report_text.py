"""Texte brut du modèle → matière propre : chaînes causales, citations, schémas, sources de mémoire (audit rapports B1-B4)."""

import pytest

from Flask.services import report_text as rt
from Flask.services.report_markdown import CAUSAL_PLACEHOLDER, REF_CLOSE, REF_OPEN


# ── Chaînes causales (B1) ─────────────────────────────────────────────────────

@pytest.mark.parametrize('tag,conf', [
    ('[CAUSAL: VIX surge -> capital flight to gold (confidence: high)]', 'high'),                  # exemple du prompt
    ('[CAUSAL: EU semiconductor sanctions -> accelerated Chinese production (confidence: medium)]', 'medium'),
    ("[CAUSAL: hausse du VIX → fuite vers l'or (confiance: haute)]", 'high'),                       # seule forme reconnue avant
    ("[CAUSAL: hausse du VIX -> fuite vers l'or (confiance : haute)]", 'high'),
    ('[CAUSAL: oil shock → inflation | confidence: low]', 'low'),
    ('[CAUSAL: rate cut => dollar weakness, confidence medium]', 'medium'),
    ('[causal: A -> B (Confiance: Moyenne)]', 'medium'),
    ('[CAUSAL: A -> B (confidence: élevée)]', 'high'),
])
def test_every_documented_format_is_recognised(tag, conf):
    text, chains = rt.extract_causal(f'Le marché réagit. {tag}')
    assert len(chains) == 1 and chains[0]['confidence'] == conf
    assert 'CAUSAL' not in text.upper().replace('@@CAUSAL-1@@', '')
    assert CAUSAL_PLACEHOLDER.format(1) in text


def test_effect_may_contain_parentheses_and_numbers():
    text, chains = rt.extract_causal("Texte [CAUSAL: Middle Eastern escalation -> Brent crude above $103 (+4.2%) (confidence: high)].")
    assert chains[0]['effect'] == 'Brent crude above $103 (+4.2%)' and chains[0]['confidence'] == 'high'


def test_chain_without_confidence_is_kept_but_unrated():
    text, chains = rt.extract_causal('Ok. [CAUSAL: A -> B]')
    assert chains[0]['confidence'] is None
    feed = rt.causal_feed(chains, 'economique-strategique', '2026-10-08T10:00:00')
    assert feed['causal_chains'] == []                                 # une chaîne non notée ne part pas vers OMEGA


def test_placeholder_goes_after_its_paragraph_or_list():
    raw = "Premier paragraphe. [CAUSAL: A -> B (confidence: high)]\n\n- point un [CAUSAL: C -> D (confidence: low)]\n- point deux\n\nFin."
    text, chains = rt.extract_causal(raw)
    blocks = text.split('\n\n')
    assert blocks[0] == 'Premier paragraphe.' and blocks[1] == '@@CAUSAL-1@@'
    assert blocks[2].startswith('- point un') and '- point deux' in blocks[2] and blocks[3] == '@@CAUSAL-2@@'
    assert blocks[-1] == 'Fin.'
    assert [c['n'] for c in chains] == [1, 2]


def test_omega_feed_keeps_the_legacy_vocabulary_and_scores():
    _, chains = rt.extract_causal('[CAUSAL: A -> B (confidence: high)] [CAUSAL: C -> D (confidence: medium)] [CAUSAL: E -> F (confidence: low)]')
    feed = rt.causal_feed(chains, 'geopolitique-securite', '2026-10-08T10:00:00')
    got = [(c['confidence'], c['confidence_score']) for c in feed['causal_chains']]
    assert got == [('haute', 0.9), ('moyenne', 0.6), ('faible', 0.3)]
    assert feed['report_type'] == 'geopolitique-securite' and feed['@type'] == 'AnalysisReport'


def test_malformed_or_oversized_tags_are_left_alone():
    text, chains = rt.extract_causal('Voir [CAUSAL: sans flèche] et [CAUSAL: ' + 'x' * 400 + ' -> y (confidence: high)]')
    assert chains == [] and '[CAUSAL: sans flèche]' in text


# ── Schémas en caractères (B1) ────────────────────────────────────────────────

DIAGRAM = "Analyse du Golfe.\n\n[Iranian escalation]\n   │\n   ▼ (Confidence: High)\n[Brent above $100]\n\nSuite du texte."


def test_box_diagram_with_two_labels_becomes_a_causal_tag():
    out = rt.convert_or_strip_diagrams(DIAGRAM)
    assert '│' not in out and '▼' not in out
    assert '[CAUSAL: Iranian escalation -> Brent above $100 (confidence: High)]' in out
    assert 'Suite du texte.' in out and 'Analyse du Golfe.' in out


def test_box_diagram_without_labels_is_removed():
    out = rt.convert_or_strip_diagrams("Avant.\n┌──────┐\n│ boîte │\n└──────┘\nAprès.")
    assert out == 'Avant.\nAprès.'


def test_plain_arrows_and_brackets_in_prose_are_untouched():
    text = "Le pétrole → hausse. Voir [1] et [note]."
    assert rt.convert_or_strip_diagrams(text) == text


# ── Sources « de mémoire » (B3) ───────────────────────────────────────────────

def test_supplementary_reference_section_is_removed_but_following_sections_stay():
    raw = ("## 6. Weak signals\nTexte.\n\n### Supplementary Reference Sources\n- IMF WEO\n- World Bank\n- BIS\n\n"
           "## 7. Watch points\nDates.")
    out = rt.strip_trailing_sources(raw)
    assert 'IMF' not in out and 'Supplementary' not in out
    assert '## 7. Watch points' in out and 'Dates.' in out


@pytest.mark.parametrize('heading', ['## Sources', '### Références', '## References', '## Bibliographie', '#### Sources complémentaires',
                                     '## 8. Sources de référence complémentaires'])
def test_known_source_headings_are_cut_to_the_end(heading):
    out = rt.strip_trailing_sources(f"## 7. Veille\nTexte.\n\n{heading}\n- a\n- b")
    assert 'Texte.' in out and '- a' not in out


def test_headings_that_merely_mention_sources_stay():
    raw = "## 3. Sources of tension\nUn texte."
    assert rt.strip_trailing_sources(raw) == raw


def test_internal_labels_are_removed():
    out = rt.strip_internal_labels("Voir [fear_greed_gauge] et [CONTEXTE ENRICHI : x] et [QUANT LAB] ici.\nSTATISTIQUES (60 articles analysés) :\nSuite.")
    assert 'fear_greed_gauge' not in out and 'CONTEXTE' not in out and 'QUANT' not in out and 'STATISTIQUES' not in out
    assert 'Suite.' in out


# ── Typographie (B4) ──────────────────────────────────────────────────────────

def test_space_before_period_and_comma_is_removed_but_not_in_tables_or_code():
    out = rt.fix_typography("Le S&P recule (-0.51%) . Au Moyen-Orient , le calme  revient .\n| a | b . |\n```\nx = 1 .\n```")
    assert out.startswith('Le S&P recule (-0.51%). Au Moyen-Orient, le calme revient.')
    assert '| a | b . |' in out and 'x = 1 .' in out


def test_clean_model_output_chain():
    raw = "<think>raisonnement</think>## 1. Résumé\nTexte . [CONTEXTE ENRICHI]\n\n### Supplementary Reference Sources\n- FMI"
    out = rt.clean_model_output(raw)
    assert out == '## 1. Résumé\nTexte.'


# ── Citations (B2) ────────────────────────────────────────────────────────────

def test_citations_are_renumbered_in_order_of_appearance():
    text = "Brent en hausse [7]. Or aussi [3, 7]. Dollar [12][3]."
    out, order, stats = rt.renumber_citations(text, n_articles=20)
    assert order == [('a', 7), ('a', 3), ('a', 12)]
    assert f"Brent en hausse {REF_OPEN}1{REF_CLOSE}." in out
    assert f"Or aussi {REF_OPEN}1, 2{REF_CLOSE}." in out
    assert f"Dollar {REF_OPEN}2, 3{REF_CLOSE}." in out
    assert stats['dangling'] == 0 and stats['kept'] == 5


def test_ranges_and_rag_documents():
    out, order, _ = rt.renumber_citations("Voir [2-4] et [R1, 5].", n_articles=10, n_rag=3)
    assert order == [('a', 2), ('a', 3), ('a', 4), ('r', 1), ('a', 5)]
    assert f"{REF_OPEN}1, 2, 3{REF_CLOSE}" in out and f"{REF_OPEN}4, 5{REF_CLOSE}" in out


def test_dangling_references_are_removed_and_counted():
    out, order, stats = rt.renumber_citations("Affirmation inventée [75]. Valide [4]. Mixte [4, 80].", n_articles=60)
    assert '[75]' not in out and '[80]' not in out
    assert order == [('a', 4)]
    assert stats['dangling'] == 2
    assert f"Valide {REF_OPEN}1{REF_CLOSE}." in out and f"Mixte {REF_OPEN}1{REF_CLOSE}." in out


def test_brackets_that_are_not_citations_survive():
    out, order, stats = rt.renumber_citations("Rapport [2026] et [note] et taux [4.5].", n_articles=60)
    assert out == "Rapport [2026] et [note] et taux [4.5]." and order == []


def test_space_left_by_a_removed_citation_is_closed():
    out, _, _ = rt.renumber_citations("Le S&P recule (-0.51%) [45] .", n_articles=10)
    assert out == "Le S&P recule (-0.51%)."


# ── Sections ──────────────────────────────────────────────────────────────────

def test_split_sections_and_numbers():
    pre, sections = rt.split_sections("Intro.\n\n## 1. Résumé\nTexte un.\n\n## 2. Indicateurs\nTexte deux.\n- a")
    assert pre == 'Intro.'
    assert [t for t, _ in sections] == ['1. Résumé', '2. Indicateurs']
    assert sections[1][1] == 'Texte deux.\n- a'
    assert [rt.section_number(t) for t, _ in sections] == [1, 2]
    assert rt.section_number('Sans numéro') is None


def test_no_sections():
    assert rt.split_sections('Juste un texte.') == ('Juste un texte.', [])


# ── Robustesse face aux habitudes des modèles ─────────────────────────────────

def test_leading_h1_is_dropped_and_bold_section_titles_are_cleaned():
    out = rt.clean_model_output("# Rapport géopolitique du jour\n\n## **1. Synthèse** :\nTexte.\n\n## 2. Suite\nAutre texte.")
    assert not out.startswith('#  ') and 'Rapport géopolitique du jour' not in out
    pre, sections = rt.split_sections(out)
    assert pre == '' and [t for t, _ in sections] == ['1. Synthèse', '2. Suite']


def test_h2_headings_in_the_middle_are_not_taken_for_a_leading_title():
    out = rt.clean_model_output("## 1. Synthèse\nTexte\n\n# Un titre isolé plus loin\nSuite")
    assert out.startswith('## 1. Synthèse') and '# Un titre isolé plus loin' in out
