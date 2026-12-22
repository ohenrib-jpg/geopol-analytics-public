"""Feuille de style des rapports : jetons, impression, mise en ligne pour l'e-mail (audit rapports A2, C2)."""

from datetime import datetime, timezone

from Flask.modules.auth import daily_report as dr
from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import report_corpus as rc, report_document as rd, report_theme as th


def make_doc(lang='fr'):
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    return rd.render_report(raw_text=fx.REPORT_FR, report_type='synthese', lang=lang, corpus=corpus, snapshot=fx.SNAPSHOT,
                            model='stub', generated_at=datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))


def test_screen_stylesheet_uses_tokens_and_a_paper_background():
    css = th.stylesheet()
    assert '--navy:#0b1f4d' in css and 'var(--ink)' in css
    assert 'background:var(--paper)' in css                              # un document blanc, jamais « clair sur clair »
    assert 'rgba(232,244,240' not in css and '#64f0c8' not in css       # plus aucune couleur écrite pour un fond sombre


def test_print_stylesheet_forces_backgrounds_and_controls_page_breaks():
    css = th.stylesheet()
    printing = css[css.index('@media print'):]
    assert '@page{size:A4' in printing
    assert 'print-color-adjust:exact' in printing                        # cause du « fond non imprimé » de l'exemple
    for rule in ('.gp-fig', '.gp-causal', '.gp-scen', '.gp-table tr'):
        assert rule in printing and 'break-inside:avoid' in printing
    assert 'table-header-group' in printing and '.gp-noprint' in printing


def test_email_rules_are_resolved_and_have_no_media_or_background_image():
    css = th.email_rules()
    assert 'var(' not in css and '@media' not in css and 'background-image' not in css and 'url(' not in css


def test_inline_for_email_puts_rules_in_style_attributes_and_drops_style_tags():
    html = ('<article class="gp-report"><style>.x{color:red}</style><div class="gp-kpi"><div class="gp-kpi-value" style="color:#123">1</div></div>'
            '<table class="gp-table"><tr><td class="num pos">+1</td></tr></table><div class="gp-noprint">caché</div>'
            '<img src="/static/images/report_logo.jpg"></article>')
    out = th.inline_for_email(html, 'https://geopolanalytics.fr')
    assert '<style' not in out and 'caché' not in out and 'var(' not in out
    assert 'border-top:3px solid #0a57b0' in out                         # .gp-kpi
    assert 'font-size:20px' in out and out.count('color:#123') == 1      # le style local est conservé et l'emporte (placé en dernier)
    assert 'text-align:right' in out and 'color:#12805c' in out          # .gp-table .num et .gp-table .pos
    assert 'src="https://geopolanalytics.fr/static/images/report_logo.jpg"' in out


def test_email_renders_the_new_document_light_with_logo_attached_and_charts_embedded():
    doc = make_doc()
    html_in = doc['html'].replace('</article>', '<img alt="g" src="data:image/png;base64,iVBORw0KGgo="></article>')
    report = {'html': html_in, 'lang': 'fr', 'generated_at': '2026-10-08T16:00:00', 'model': 'stub', 'age_hours': 1.0}
    subject, html, text, images = dr.render(report, datetime(2026, 10, 8, 16, 30))
    assert '<style' not in html and 'var(--' not in html and 'background:#111' not in html     # cadre clair, pas l'ancien cadre sombre
    assert 'class="gp-report"' in html and 'Points clés' in html
    kinds = sorted(subtype for _, _, subtype in images)
    assert kinds == ['jpeg', 'png']                                       # logo du site (fichier joint) + graphique codé dans la page
    assert next(d for _, d, t in images if t == 'jpeg')[:2] == b'\xff\xd8'
    assert 'src="/static/' not in html and 'data:image' not in html


def test_email_keeps_the_dark_frame_for_reports_saved_before_the_new_format():
    legacy = {'html': '<p style="color:#e8f4f0">ancien</p>', 'lang': 'fr', 'generated_at': '2026-10-07T07:31:02', 'model': '', 'age_hours': 1.0}
    html = dr.render(legacy, datetime(2026, 10, 7, 10, 0))[1]
    assert 'background:#111' in html and 'background:#1a1a2e' in html


# ── Traduction à la volée : feuille de style et images protégées ───────────────

def test_translation_protects_the_stylesheet_and_images_and_restores_them():
    from Flask.tasks.translation_tasks import protect_for_translation, restore_after_translation
    doc = make_doc()
    html = doc['html'].replace('</article>', '<img src="data:image/png;base64,iVBORw0KGgo="></article>')
    text, ph = protect_for_translation(html)
    assert '<style' not in text and 'base64' not in text and len(text) < len(html) - 5000        # le LLM ne reçoit ni CSS ni images
    assert len(ph) == 2
    translated = text.replace('Points clés', 'Key takeaways').replace('lang="fr"', 'lang="fr"')
    restored = restore_after_translation(translated, ph, 'en')
    assert '<style>' in restored and 'data:image/png;base64,iVBORw0KGgo=' in restored and 'Key takeaways' in restored
    assert '<article class="gp-report" lang="en"' in restored


def test_methodology_note_states_what_was_not_transmitted_and_partial_windows():
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    plain = rd.render_report(raw_text=fx.REPORT_FR, report_type='synthese', lang='fr', corpus=corpus, snapshot=fx.SNAPSHOT,
                             model='stub', generated_at=datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))
    assert 'n\'ont pas pu être transmis' not in plain['html'] and 'Lecture partielle' not in plain['html']
    corpus['stats'].update({'relevant': 900, 'omitted': 500, 'pool_truncated': True, 'pool_oldest': '2026-10-08 15:17'})
    for lang, expected in (('fr', ("Sur 900 articles pertinents, 500 n'ont pas pu être transmis", 'antérieurs au 2026-10-08 15:17 UTC')),
                           ('en', ('Of 900 relevant articles, 500 could not be passed', 'older than 2026-10-08 15:17 UTC'))):
        html = rd.render_report(raw_text=fx.REPORT_FR, report_type='synthese', lang=lang, corpus=corpus, snapshot=fx.SNAPSHOT,
                                model='stub', generated_at=datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))['html']
        for fragment in expected:
            assert fragment.replace("'", '&#x27;') in html or fragment in html
