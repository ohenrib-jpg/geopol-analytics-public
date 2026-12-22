"""Corrections tirées du premier rapport réel (économique-stratégique, anglais, 9 octobre 2026) : renvois aux données de marché
(« [Snapshot, 188] » restait tel quel et pointait nulle part), libellés français dans un rapport anglais (matières premières,
secteurs et interprétations du Facteur Z, « Source : »), lieu satellite géocodé en arabe, flèches « -> », étiquette « Likelihood »
en double dans les cartes de scénario, calendrier non trié, document de la base documentaire intitulé « Document »."""

import re
from datetime import datetime, timezone

import pytest

from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import chart_generator as cg
from Flask.services import data_snapshot as ds
from Flask.services import report_blocks as rb
from Flask.services import report_corpus as rc
from Flask.services import report_document as rd
from Flask.services import report_layout as rl
from Flask.services import report_markdown as md
from Flask.services import report_labels as lab
from Flask.services import report_text as rt
from Flask.services import report_theme as th
from Flask.services.report_generator import ReportGenerator


def render(text, lang='en', snapshot=None, rag=None):
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    return rd.render_report(raw_text=text, report_type='synthese', lang=lang, corpus=corpus, snapshot=snapshot or fx.SNAPSHOT,
                            rag_docs=rag, model='stub', generated_at=datetime(2026, 10, 9, 13, 30, tzinfo=timezone.utc))


# ── Renvois aux données de marché ────────────────────────────────────────────

@pytest.mark.parametrize('tag', ['[Snapshot]', '[Data]', '[Market data]', '[Snapshot; Quantitative Data]', '[Données de marché]',
                                 '[Quant Lab]'])
def test_data_citation_variants_become_one_data_mark(tag):
    out = rt.clean_model_output(f"Brent à 102 {tag}.")
    assert md.DATA_REF in out and '[' not in out.replace(md.DATA_REF, '')


def test_mixed_bracket_is_split_into_a_data_mark_and_a_numbered_reference():
    text = rt.clean_model_output("Chokepoint attacks [Snapshot, 3] and trade [Snapshot; 1, 2] but [2026] and [Reuters, 3] stay.")
    out, order, stats = rt.renumber_citations(text, n_articles=10)
    assert order == [('a', 3), ('a', 1), ('a', 2)]                      # [Snapshot, 3] : l'article 3 est une vraie citation
    assert f"{md.DATA_REF}{md.REF_OPEN}1{md.REF_CLOSE}" in out
    assert '[2026]' in out and '[Reuters, 3]' in out                      # ni une année ni un nom de source ne sont des renvois
    assert stats['data_refs'] == 2 and stats['dangling'] == 0


def test_data_marks_render_as_a_labelled_reference_with_an_annex_entry_in_each_language():
    for lang, label, annex in (('en', 'Data', 'Market and indicator data'), ('fr', 'Données', 'Données de marché et indicateurs')):
        report = render("## 1. Summary\n\nBrent at 102.78 [Snapshot] and S&P 500 down [Snapshot, 2].\n", lang)
        html = report['html']
        assert f'<a href="#src-data">{label}</a>' in html and md.DATA_LABEL_PLACEHOLDER not in html
        assert 'id="src-data"' in html and annex in html
        assert report['quality']['data_refs'] == 2
        assert any(c['kind'] == 'data' for c in report['citations'])
        assert f'[{label}]' in report['markdown']


def test_no_data_reference_no_data_entry_in_the_annex():
    report = render("## 1. Summary\n\nOnly an article [1].\n")
    assert 'src-data' not in report['html'] and report['quality']['data_refs'] == 0


# ── Libellés dans la langue du rapport ───────────────────────────────────────

SNAP = dict(fx.SNAPSHOT, commodities={
    'GC=F': {'name': 'Or', 'price': 4208.9, 'change_percent': 1.25},
    'KE=F': {'name': 'Blé dur KRWW', 'price': 735.75, 'change_percent': -0.07},
    'URA': {'name': 'Uranium ETF', 'price': 38.56, 'change_percent': -3.4},
    'XX=F': {'name': 'Matière inconnue', 'price': 1.0, 'change_percent': 0.0}},
    facteur_z_sectors=[
        {'id': 'rare', 'z': -1.25, 'interp': 'Presse plus négative que le social — risque potentiellement sous-estimé'},
        {'id': 'tech', 'z': -0.45, 'interp': 'texte libre', 'interp_key': 'fz_aligned'},
        {'id': 'zzz', 'z': 0.1, 'interp': 'Interprétation inconnue'}])


def test_commodity_names_follow_the_report_language_and_kansas_wheat_is_not_durum():
    en, fr = rb.commodities_table(SNAP, 'en'), rb.commodities_table(SNAP, 'fr')
    assert '<td>Gold</td>' in en and '<td>Uranium ETF</td>' in en and 'Hard red winter wheat (Kansas)' in en
    assert '<td>Or</td>' in fr and 'Blé d&#x27;hiver (Kansas)' in fr
    assert 'Blé dur' not in en + fr and 'Matière inconnue' in en       # nom inconnu : celui du cliché, jamais perdu


def test_factor_z_reading_comes_from_the_sign_not_from_the_investo_texts():
    """z = (social − presse) / 20 : un z négatif veut dire que les réseaux sont MOINS positifs que la presse. Le texte d'Investo-Meter
    pour z < 0 (« Presse plus négative que le social ») dit l'inverse : le rapport ne l'emploie pas (lot 1 du 15 octobre 2026)."""
    en, fr = rb.facteur_z(SNAP, 'en'), rb.facteur_z(SNAP, 'fr')
    assert '<td>Rare earths</td>' in en and '<td>Terres rares</td>' in fr
    assert 'Social media markedly less positive than the press' in en and 'Press more negative' not in en
    assert 'Réseaux sociaux nettement moins positifs que la presse' in fr and 'Presse plus négative' not in fr
    assert 'Aligned narratives' in en                                                          # |z| < 0,5
    assert '<td>zzz</td>' in en                                                                # secteur inconnu : identifiant affiché tel quel


def test_punctuation_and_note_follow_the_language():
    en, fr = rb.commodities_table(SNAP, 'en'), rb.commodities_table(SNAP, 'fr')
    assert 'Source: Yahoo Finance' in en and 'Source : Yahoo Finance' in fr
    z = rb.facteur_z(SNAP, 'en')
    assert 'Source' not in z.split('gp-fig-note')[1] and 'not a statistical test' in z     # une note, pas une « source »


def test_indices_figure_title_reflects_its_content():
    assert lab.labels('en')['fig_indices'] == 'Indices and currencies' and lab.labels('fr')['fig_indices'] == 'Indices et devises'


# ── Satellite : une clé de la table n'est pas un nom à chercher sur Internet ─────────────────────────────

def test_table_key_is_resolved_locally_never_sent_to_the_geocoder(monkeypatch):
    import requests

    def boom(*a, **k):
        raise AssertionError('Nominatim ne doit pas être appelé pour une clé de la table')
    monkeypatch.setattr(requests, 'get', boom)
    for key in ('red_sea', 'bab_el_mandeb', 'hormuz'):
        lat, lon, label, found = cg._geocode_location(key)
        assert found == key and (lat, lon) == (cg.PLACES[key]['lat'], cg.PLACES[key]['lon'])
    assert cg._geocode_location('Red Sea')[3] == 'red_sea'              # un nom libre reste reconnu par ses alias


# ── Cartes de scénario, flèches, calendrier ──────────────────────────────────

SCEN = ("<h3>Scenario A — Calm</h3><p class=\"gp-kv\"><strong>Likelihood:</strong> plausible — Signals converge [4].</p>"
        "<p class=\"gp-kv\"><strong>Horizon:</strong> 3-12 months</p><p class=\"gp-kv\"><strong>Strategic impact:</strong> Rates fall.</p>")


def test_scenario_card_labels_its_justification_instead_of_repeating_likelihood():
    html, n = rl.decorate_scenarios(SCEN, 'en')
    assert n == 1 and '<span>Likelihood: plausible</span>' in html and '<span>Horizon: 3-12 months</span>' in html
    body = html.split('gp-scen-body')[1]
    assert '<strong>Basis:</strong> Signals converge' in body and 'Likelihood:' not in body
    fr, _ = rl.decorate_scenarios(SCEN.replace('Likelihood', 'Probabilité'), 'fr')
    assert 'Probabilité : plausible' in fr and 'Justification :' in fr.split('gp-scen-body')[1]


def test_scenario_head_stays_with_the_start_of_its_body_across_pages():
    html, _ = rl.decorate_scenarios(SCEN, 'en')
    assert re.search(r'<div class="gp-scen-start"><div class="gp-scen-head">.*?</div><div class="gp-scen-body">.*?Basis', html, re.S)
    css = th.stylesheet()
    printing = css[css.index('@media print'):]
    assert '.gp-scen-start{break-inside:avoid}' in printing
    assert re.search(r'\.gp-fig,[^{]*\.gp-note-layer[^{]*\.gp-zmethod\{break-inside:avoid\}', printing)   # une couche de la notice n'est jamais coupée en deux


def test_causal_arrows_written_by_the_model_become_real_arrows():
    html = rl.causal_component({'cause': 'Hormuz attacks', 'effect': 'crude spike -> inflation => rate hikes', 'confidence': 'high'}, 'en')
    assert 'crude spike → inflation → rate hikes' in html and '-&gt;' not in html and '=&gt;' not in html


def test_calendar_table_is_sorted_chronologically():
    table = "| Date | Event |\n|---|---|\n| 2026-11-10 | C |\n| 2026-10-15 | A |\n| 2026-10-28 | B |\n"
    html = md.to_html(table)
    assert [m for m in re.findall(r'<td>(.)</td></tr>', html)] == ['A', 'B', 'C']
    unsorted = "| Name | Event |\n|---|---|\n| z | 2 |\n| a | 1 |\n"
    assert md.to_html(unsorted).index('>z<') < md.to_html(unsorted).index('>a<')    # les autres tableaux gardent l'ordre du modèle
    mixed = "| Date | Event |\n|---|---|\n| soon | B |\n| 2026-10-15 | A |\n"
    assert md.to_html(mixed).index('>soon<') < md.to_html(mixed).index('2026-10-15')   # dates non ISO : ordre du modèle conservé


# ── Documents de la base documentaire ────────────────────────────────────────

def test_knowledge_base_document_without_title_gets_its_opening_words_as_title():
    t = ReportGenerator._doc_title("Gallium export controls tighten. China's MOFCOM announced new licensing rules for gallium and germanium "
                                   "exports starting in August with detailed requirements", {})
    assert t == 'Gallium export controls tighten'
    assert ReportGenerator._doc_title('', {'type': 'bis_credit'}) == 'bis_credit'
    assert ReportGenerator._doc_title('', {}) == 'Knowledge-base document'
    long = ReportGenerator._doc_title('word ' * 60, {})
    assert len(long) <= 105 and long.endswith('…')


# ── Données du prompt : l'écart crédit/PIB se lit avec son signe ─────────────────────────────────────────────

def test_negative_credit_gap_is_not_flagged_as_an_alert_but_a_positive_one_is(monkeypatch):
    snap = {'snapshot_at': '2026-10-09T13:30:00+00:00',
            'macro_credit_gap': {'FR': {'value': -15.74}, 'GB': {'value': -20.12}, 'XX': {'value': 12.3}, 'YY': {'value': 3.0}}}
    text = ds.format_snapshot_for_prompt(snap)
    lines = {l.strip().split(' : ')[0]: l for l in text.split('\n') if ' pp' in l}
    assert 'ALERTE' not in lines['FR'] and 'désendettement' in lines['FR'] and 'ALERTE' not in lines['GB']
    assert 'ALERTE' in lines['XX'] and 'au-dessus de sa tendance' in lines['XX']
    assert 'au-dessus de sa tendance' in lines['YY'] and 'ALERTE' not in lines['YY']
    assert 'ne mesure pas la dette publique' in text
