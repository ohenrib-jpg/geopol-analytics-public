"""Nature des sources (typologie éditoriale) et contrôle automatique des citations (décisions du 9 octobre 2026)."""

from datetime import datetime, timezone

import pytest

from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import report_citations as rc
from Flask.services import report_corpus as corpus_mod
from Flask.services import report_document as rd
from Flask.services import report_sources as rs
from Flask.services.report_markdown import DATA_REF, REF_CLOSE, REF_OPEN


def marks(text):
    """'… [3, 4]' → '… ⟦3, 4⟧' (la forme du texte après renumérotation)."""
    import re
    return re.sub(r'\[(\d+(?:, \d+)*)\]', lambda m: f'{REF_OPEN}{m.group(1)}{REF_CLOSE}', text)


# ── Typologie des sources ────────────────────────────────────────────────────

@pytest.mark.parametrize('name,feed_url,category,expected', [
    ('TASS - Agence officielle russe (World)', '', '', 'state_media'), ('RT News', '', '', 'state_media'),
    ('Breitbart News Network', '', '', 'partisan'), ('TWSJ Opinion', '', '', 'opinion'),
    ('Reddit r/CredibleDefense', '', '', 'social'), ('Google Actus Paris', '', '', 'aggregator'),
    ('flipboard.com/topic/midterms.rss', '', '', 'aggregator'), ('Oil price', '', '', 'trade'),
    ('SupplyChainBrain', '', '', 'trade'), ('Reuters Business', '', '', 'agency'), ('AP News', '', '', 'agency'),
    ('ECB Press', '', '', 'institution'), ('Chatham House', '', '', 'thinktank'),
    ('Quelque flux', 'https://www.reddit.com/r/geopolitics/.rss', '', 'social'),       # hôte de l'adresse du flux
    ('Quelque flux', 'https://www.rt.com/rss/news', '', 'state_media'),
    ('Quelque flux', '', 'thinktank', 'thinktank'), ('Quelque flux', '', 'Social', 'social'),   # catégorie saisie par l'administrateur
    ('Quelque flux', '', 'economie', ''),                                               # une catégorie de thème n'est pas un type
])
def test_known_exceptions_are_typed_whatever_the_feed_name_is(name, feed_url, category, expected):
    assert rs.classify_source(name, feed_url, category) == expected


@pytest.mark.parametrize('name', ['The Guardian World', 'France24 World', 'Le Monde Inter', 'FT', 'Capital.fr', 'Al Jazeera English',
                                  'Japan Today', 'Bloomberg Markets', 'CNBC - World News', 'Lenta'])
def test_ordinary_press_gets_no_tag(name):
    assert rs.classify_source(name) == ''                      # public service independent of its government = ordinary press


def test_short_fragments_match_whole_words_only():
    assert rs.classify_source('Capital Economics') == '' and rs.classify_source('Rapport du FMI') == 'institution'
    assert rs.classify_source('Snapshot du jour') == ''


def test_fragile_types_and_labels_in_both_languages():
    assert {t for t in rs.TYPE_LABELS if rs.is_fragile(t)} == {'state_media', 'partisan', 'opinion', 'social', 'aggregator'}
    assert rs.type_label('state_media', 'fr') == "média d'État" and rs.type_label('state_media', 'en') == 'state media'
    assert rs.type_label('', 'fr') == '' and rs.type_label('inconnu', 'en') == ''


def pool_article(i, title, source, content='x' * 50, feed_url='', **kw):
    d = {'id': i, 'title': title, 'source': source, 'content': content, 'feed_url': feed_url,
         'pub_date': '2026-10-08 10:00:00', 'themes': [], 'detailed_sentiment': 'neutral', 'link': f'https://ex.org/{i}'}
    d.update(kw)
    return d


def test_corpus_carries_the_source_type_into_the_prompt_and_the_stats():
    pool = [pool_article(1, 'Oil prices surge as Hormuz tensions rise sharply', 'TASS - Agence officielle russe'),
            pool_article(2, 'Wall Street ends lower as Treasury yields climb', 'Bloomberg', feed_url='https://feeds.bloomberg.com/x'),
            pool_article(3, 'Central bank holds rates amid inflation worries', 'Reddit r/economics')]
    c = corpus_mod.select_corpus(pool, 'economique-strategique', now=datetime(2026, 10, 8, 12), context_length=1_048_576)
    by_title = {a['title']: a['source_type'] for a in c['articles']}
    assert by_title['Oil prices surge as Hormuz tensions rise sharply'] == 'state_media'
    assert by_title['Wall Street ends lower as Treasury yields climb'] == ''
    assert c['stats']['by_source_type'] == {'state_media': 1, 'social': 1}
    prompt = corpus_mod.render_for_prompt(c, 'en')
    assert 'TASS - Agence officielle russe [state media] |' in prompt and 'Reddit r/economics [social media] |' in prompt
    assert 'Bloomberg [' not in prompt                                   # presse ordinaire : pas d'étiquette


def test_annex_shows_the_source_type_in_the_report_language():
    articles = [{'ref': 1, 'id': 1, 'title': 'Pétrole en hausse', 'source': 'TASS', 'pub_date': '2026-10-08', 'url': '',
                 'content': '', 'source_type': 'state_media'}]
    for lang, tag in (('fr', "média d'État"), ('en', 'state media')):
        doc = rd.render_report(raw_text='## 1. Résumé\n\nLe pétrole monte [1].\n', report_type='synthese', lang=lang,
                               corpus={'articles': articles, 'stats': {'selected': 1, 'pool': 1}}, snapshot={}, model='stub',
                               generated_at=datetime(2026, 10, 9, tzinfo=timezone.utc))
        assert f'TASS · 2026-10-08 · {tag}' in doc['html'].replace('&#x27;', "'")
        assert doc['citations'][0]['source_type'] == 'state_media' and doc['quality']['source_types'] == {'state_media': 1}


# ── Contrôle des citations ───────────────────────────────────────────────────

ARTICLES = [
    {'ref': 1, 'title': 'WTO raises 2026 merchandise trade growth forecast to 3.9% as AI boom offsets hit from Middle East',
     'content': 'The World Trade Organization said trade volumes would rise 3.9% this year.', 'source': 'newsday', 'source_type': ''},
    {'ref': 2, 'title': "Fed's Musalem says tighter monetary policy needed to lower inflation",
     'content': 'St. Louis Fed President Alberto Musalem said rates may need to rise over the next six to nine months.',
     'source': 'feeds.bloomberg', 'source_type': ''},
    {'ref': 3, 'title': 'Zimbabwe Says No Justification to Delay Lithium Export Ban', 'content': 'Zimbabwe plans a ban on lithium concentrate exports.',
     'source': 'feeds.bloomberg', 'source_type': ''},
    {'ref': 4, 'title': 'The Mecca Pact: a test in Yemen', 'content': 'A security pact among Gulf producers.', 'source': 'Reddit r/CredibleDefense',
     'source_type': 'social'},
]
ORDER = [('a', 1), ('a', 2), ('a', 3), ('a', 4)]            # renvoi k du rapport = article k du corpus


def check(text, snapshot_text='', evidence=''):
    return rc.check_citations(marks(text), ORDER, ARTICLES, snapshot_text=snapshot_text, evidence_text=evidence)


def test_a_sentence_whose_figures_and_names_are_in_the_cited_article_is_not_flagged():
    r = check("The WTO forecasts trade growth of 3.9% in 2026 [1]. Alberto Musalem said rates may rise within nine months [2].")
    assert r['checked'] == 2 and r['flagged'] == [] and r['ok'] == 2


def test_a_figure_found_nowhere_is_the_strongest_alert():
    r = check("The WTO upgraded its forecast to 3.9% from 1.9% [1].")
    assert [f['kind'] for f in r['flagged']] == ['number_unsourced'] and '1.9' in r['flagged'][0]['missing']


def test_a_figure_from_the_market_data_or_the_documentary_context_is_sourced():
    assert check("The index stands at 46.2 [1].", snapshot_text='Logistics Stress Index: 46.2')['flagged'] == []
    assert check("The index stands at 46.2 [1].", evidence='stress level 46.2 per the BIS')['flagged'] == []
    assert check("Brent trades at $102.78 per barrel [1].")['flagged'][0]['kind'] == 'number_unsourced'


def test_a_wrong_reference_number_is_reported_with_the_article_that_holds_the_facts():
    r = check("The Mecca Pact and Zimbabwe lithium rules shaped the debate [1].")
    f = r['flagged'][0]
    assert f['kind'] == 'misattributed'
    assert any('Zimbabwe' in s for s in f['suggest']) and any('Mecca' in s for s in f['suggest'])


def test_a_sentence_with_a_single_specific_name_is_never_flagged_on_names_alone():
    assert check("Zimbabwe plans a lithium concentrate export ban [1].")['flagged'] == []      # trop peu pour conclure : pas d'alerte


def test_numbers_use_any_thousands_and_decimal_notation():
    assert rc._norm_number('25,121.57') == '25121.57' and rc._norm_number('3,9') == '3.9'
    assert rc._norm_number('31,000') == '31000' and rc._norm_number('31 000') == '31000'
    art = [{'ref': 1, 'title': 'FPI outflows', 'content': 'Withdrawals reached 31,000 crore in four sessions.', 'source': 's', 'source_type': ''}]
    r = rc.check_citations(marks('Investors withdrew 31 000 crore in October [1].'), [('a', 1)], art)
    assert r['flagged'] == []


def test_years_dates_times_and_single_digits_are_not_checked_as_figures():
    r = check("In 2026 the three scenarios begin on 2026-11-10 at 13:30 [1].")
    assert r['checked'] == 0 and r['flagged'] == [] and r['uncheckable'] == 1


def test_possessives_and_common_capitalised_words_do_not_create_false_alerts():
    r = check("However, Fed's Musalem is clear about rates [2].")
    assert r['flagged'] == []


def test_a_sentence_resting_only_on_fragile_sources_is_marked_even_when_accurate():
    r = check("Gulf producers discussed the Mecca Pact for Yemen [4].")
    kinds = [f['kind'] for f in r['flagged']]
    assert kinds == ['fragile_only'] and r['fragile_only'] == 1
    assert r['source_types'] == {'social': 1}


def test_citation_placed_after_the_full_stop_belongs_to_the_previous_sentence():
    out = rc.sentences_with_refs(marks("Trade growth reaches 3.9%. [1] A second claim stands alone."))
    assert out == [('Trade growth reaches 3.9%.', [1], False)]


def test_data_references_are_checked_against_the_market_data():
    text = f"The S&P 500 closed at 7,765.36 {DATA_REF}."
    r = rc.check_citations(text, [], [], snapshot_text='S&P 500 7765.36 -0.47%')
    assert r['checked'] == 1 and r['flagged'] == []
    assert rc.check_citations(text, [], [], snapshot_text='S&P 500 5800')['flagged'][0]['kind'] == 'number_unsourced'


def test_tables_headings_and_monitoring_bullets_are_not_claims():
    text = marks("## 7. Watch points\n\n| Date | Event |\n|---|---|\n| 2026-11-10 | Tariff truce expires [1] |\n\n"
                 "- **VIX Volatility Index and MOVE Index:** monitoring liquidity squeezes [2].\n")
    assert rc.sentences_with_refs(text) == []


def test_render_report_stores_the_check_in_quality_without_changing_the_document():
    corpus = {'articles': ARTICLES, 'stats': {'selected': 4, 'pool': 4}}
    for lang in ('en', 'fr'):
        doc = rd.render_report(raw_text="## 1. Summary\n\nThe WTO upgraded its forecast to 3.9% from 1.9% [1]. Zimbabwe bans lithium [3].\n",
                               report_type='synthese', lang=lang, corpus=corpus, snapshot={}, model='stub',
                               generated_at=datetime(2026, 10, 9, tzinfo=timezone.utc))
        cc = doc['quality']['citation_check']
        assert cc['checked'] >= 1 and cc['flagged'][0]['kind'] == 'number_unsourced' and cc['flagged_total'] == 1
        assert 'number_unsourced' not in doc['html']              # le document, lui, n'est pas modifié ni annoté


def test_check_failure_never_prevents_the_report(monkeypatch):
    monkeypatch.setattr(rc, 'check_citations', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom')))
    doc = rd.render_report(raw_text='## 1. A\n\nText [1].\n', report_type='synthese', lang='en',
                           corpus={'articles': ARTICLES, 'stats': {}}, snapshot={}, model='stub',
                           generated_at=datetime(2026, 10, 9, tzinfo=timezone.utc))
    assert doc['quality']['citation_check'] == {'error': 'boom'} and '<article' in doc['html']


def test_an_unsourced_figure_raises_a_quality_warning_but_never_a_critical_issue():
    base = {'sections': 7, 'expected_sections': 7, 'has_takeaways': True, 'cited': 5, 'coverage': 0.3, 'text_chars': 9000,
            'truncated': False, 'language_ok': True}
    clean = rd.quality_issues(dict(base, citation_check={'by_kind': {'weak_support': 2}}), 'en')
    flagged = rd.quality_issues(dict(base, citation_check={'by_kind': {'number_unsourced': 1}}), 'en')
    assert 'unsourced_numbers' not in clean['warnings'] and 'unsourced_numbers' in flagged['warnings']
    assert flagged['critical'] == clean['critical'] == []             # le rapport n'est pas régénéré pour cela
