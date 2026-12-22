"""PDF serveur des rapports (WeasyPrint) : rendu, sécurité du chargement des ressources, cache, repli sur l'impression,
pièce jointe de l'e-mail (décision du 8 octobre 2026 : « (b) j'accepte l'installation »)."""

import email
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from flask import Flask

from Flask.modules.auth import daily_report as dr
from Flask.modules.ia import reports_routes
from Flask.modules.ia.tests import report_fixtures as fx
from Flask.services import report_archive as ra, report_corpus as rc, report_document as rd, report_pdf as rp
from Flask.utils import mailer

ROOT = Path(__file__).resolve().parents[4]
needs_weasyprint = pytest.mark.skipif(not rp.available(), reason='WeasyPrint (ou Pango/Cairo) non installé')


def make_doc():
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    return rd.render_report(raw_text=fx.REPORT_FR, report_type='synthese', lang='fr', corpus=corpus, snapshot=fx.SNAPSHOT,
                            model='stub', generated_at=datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))


def pdftotext(data: bytes, tmp_path, first=None, last=None) -> str:
    if not shutil.which('pdftotext'):
        pytest.skip('pdftotext absent')
    f = tmp_path / 'x.pdf'
    f.write_bytes(data)
    cmd = ['pdftotext', '-layout'] + (['-f', str(first), '-l', str(last)] if first else []) + [str(f), '-']
    return subprocess.run(cmd, capture_output=True, text=True).stdout


@needs_weasyprint
def test_pdf_is_a_real_document_with_selectable_text_page_numbers_and_metadata(tmp_path):
    pdf = rp.render_pdf(make_doc()['html'], 'Synthèse stratégique', 'fr', '2026-10-08 16:00 UTC')
    assert pdf.startswith(b'%PDF') and len(pdf) > 20_000
    from weasyprint import HTML
    doc = HTML(string=rp._page(make_doc()['html'], 'Synthèse stratégique', 'fr', 'd'), base_url=ROOT.as_uri() + '/', url_fetcher=rp._fetcher).render()
    labels = []

    def walk(nodes):
        for n in nodes:
            labels.append(n[0])
            walk(n[2])
    walk(doc.make_bookmark_tree())
    assert any(l.startswith('1. Synthèse exécutive') for l in labels) and 'Annexe — Sources citées' in labels      # signets (lecteur PDF)
    assert 'Points clés' not in labels                                                                        # blocs d'en-tête : pas de signet
    text = pdftotext(pdf, tmp_path)
    assert 'Synthèse exécutive' in text and 'Annexe — Sources citées' in text and 'Points clés' in text     # texte SÉLECTIONNABLE
    assert 'GEOPOL Analytics — Synthèse stratégique — 2026-10-08 16:00 UTC' in text                      # pied de page courant
    import re
    assert re.search(r'\b2\s*/\s*\d+\s*$', pdftotext(pdf, tmp_path, 2, 2).strip(), re.M)                  # numéro de page / total
    assert 'GEOPOL Analytics — Synthèse' not in pdftotext(pdf, tmp_path, 1, 1)                           # couverture sans pied


@needs_weasyprint
def test_resource_loading_is_limited_to_data_uris_and_the_static_folder():
    for refused in ('http://169.254.169.254/latest/meta-data', 'https://exemple.org/x.png', 'file:///etc/passwd',
                    'file:///static/../etc/passwd', 'ftp://x/y'):
        with pytest.raises(ValueError):
            rp._fetcher(refused)
    assert rp._fetcher('file:///static/images/report_logo.jpg') is not None
    assert rp._fetcher('data:image/png;base64,iVBORw0KGgo=') is not None


@needs_weasyprint
def test_hostile_image_links_do_not_break_the_rendering_nor_leak_files(tmp_path):
    html = make_doc()['html'].replace('</article>', '<img src="file:///etc/passwd"><img src="http://127.0.0.1:9/x.png"></article>')
    pdf = rp.render_pdf(html, 'Titre', 'fr', 'date')
    assert pdf.startswith(b'%PDF') and b'root:x:0:0' not in pdf


@needs_weasyprint
def test_pdf_for_report_renders_once_and_serves_the_cache(tmp_path, monkeypatch):
    doc = make_doc()
    report = {'id': 42, 'html': doc['html'], 'lang': 'fr', 'domain': 'economique-strategique', 'title': 'Analyse', 'generated_at': '2026-10-08T16:00:00'}
    calls = []
    real = rp.render_pdf
    monkeypatch.setattr(rp, 'render_pdf', lambda *a, **k: calls.append(1) or real(*a, **k))
    first = rp.pdf_for_report(report, tmp_path)
    second = rp.pdf_for_report(report, tmp_path)
    assert first == second and len(calls) == 1 and (tmp_path / '42.pdf').is_file()
    assert not list(tmp_path.glob('*.tmp'))                                  # écriture atomique : aucun résidu
    assert rp.cached(42, tmp_path) == first and rp.cached(43, tmp_path) is None


def test_filename_is_explicit():
    assert rp.filename({'domain': 'economique-strategique', 'lang': 'en', 'generated_at': '2026-10-08T16:00:00'}) == \
        'geopol_economique-strategique_en_2026-10-08.pdf'


def test_ensure_pdf_never_raises_when_weasyprint_is_missing(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise rp.PdfUnavailable('libpango absente')
    monkeypatch.setattr(rp, 'render_pdf', boom)
    assert rp.ensure_pdf({'id': 1, 'html': '<article></article>', 'lang': 'fr', 'title': 't', 'generated_at': ''}, tmp_path) is False


# ── Route ────────────────────────────────────────────────────────────────────

REPORT = {'id': 7, 'domain': 'economique-strategique', 'lang': 'fr', 'title': 'Analyse', 'generated_at': '2026-10-08T16:00:00',
          'html': '<article class="gp-report"><h1>x</h1></article>'}


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config['db_manager'] = object()
    app.register_blueprint(reports_routes.create_reports_blueprint())
    monkeypatch.setattr(ra, 'get_report', lambda db, i: dict(REPORT) if i == 7 else None)
    return app.test_client()


def test_pdf_route_serves_the_pdf_inline_or_as_a_download(client, monkeypatch):
    monkeypatch.setattr(rp, 'pdf_for_report', lambda report, cache_dir=None: b'%PDF-1.7 contenu')
    inline = client.get('/rapport/7.pdf')
    assert inline.status_code == 200 and inline.mimetype == 'application/pdf' and inline.data.startswith(b'%PDF')
    assert inline.headers['Content-Disposition'].startswith('inline;') and 'geopol_economique-strategique_fr_2026-10-08.pdf' in inline.headers['Content-Disposition']
    assert client.get('/rapport/7.pdf?download=1').headers['Content-Disposition'].startswith('attachment;')


def test_pdf_route_falls_back_to_the_browser_print_page_when_weasyprint_is_missing(client, monkeypatch):
    def unavailable(report, cache_dir=None):
        raise rp.PdfUnavailable('OSError: cannot load library libpango-1.0-0')
    monkeypatch.setattr(rp, 'pdf_for_report', unavailable)
    r = client.get('/rapport/7.pdf?download=1')
    assert r.status_code == 302 and r.headers['Location'].endswith('/rapport/7?print=1')               # jamais une page d'erreur


def test_pdf_route_falls_back_on_any_rendering_error_and_404s_unknown_reports(client, monkeypatch):
    monkeypatch.setattr(rp, 'pdf_for_report', lambda report, cache_dir=None: (_ for _ in ()).throw(RuntimeError('boom')))
    assert client.get('/rapport/7.pdf').headers['Location'].endswith('/rapport/7?print=1')
    assert client.get('/rapport/999.pdf').status_code == 404


def test_report_page_offers_pdf_download_and_print(client):
    html = client.get('/rapport/7').get_data(as_text=True)
    assert '/rapport/7.pdf?download=1' in html and 'Télécharger le PDF' in html and 'window.print()' in html


# ── E-mail : pièce jointe PDF ────────────────────────────────────────────────

def test_mailer_builds_a_mixed_message_with_the_pdf_and_keeps_the_embedded_images():
    cfg = mailer.MailConfig('smtp.x', 587, 'geopol@x.fr', 'pw')
    msg = mailer.Message('a@x.fr', 'Sujet', html='<p>Corps</p><img src="cid:i1@geopol">', text='Corps',
                         images=(('i1@geopol', b'\x89PNG\r\n\x1a\n', 'png'),),
                         attachments=(('geopol_rapport.pdf', b'%PDF-1.7 contenu', 'application/pdf'),))
    parsed = email.message_from_string(mailer._build(cfg, msg).as_string())
    assert parsed.get_content_type() == 'multipart/mixed'
    kinds = [p.get_content_type() for p in parsed.walk()]
    assert 'multipart/related' in kinds and 'text/html' in kinds and 'image/png' in kinds and 'application/pdf' in kinds
    pdf = next(p for p in parsed.walk() if p.get_content_type() == 'application/pdf')
    assert pdf.get_filename() == 'geopol_rapport.pdf' and pdf.get_payload(decode=True) == b'%PDF-1.7 contenu'


def test_message_without_attachment_is_unchanged():
    cfg = mailer.MailConfig('smtp.x', 587, 'geopol@x.fr', 'pw')
    parsed = email.message_from_string(mailer._build(cfg, mailer.Message('a@x.fr', 'S', html='<p>x</p>', text='x')).as_string())
    assert parsed.get_content_type() == 'multipart/alternative'


def test_daily_report_attaches_the_prepared_pdf_only(tmp_path):
    (tmp_path / '42.pdf').write_bytes(b'%PDF-1.7 ' + b'x' * 2000)
    report = {'archive_id': 42, 'lang': 'fr', 'generated_at': '2026-10-08T07:31:02'}
    name, data, mime = dr.pdf_attachment(report, tmp_path)[0]
    assert name == 'geopol_economique-strategique_fr_2026-10-08.pdf' and mime == 'application/pdf' and data.startswith(b'%PDF')
    assert dr.pdf_attachment({**report, 'archive_id': 43}, tmp_path) == ()               # pas de PDF préparé : pas de rendu à l'envoi
    assert dr.pdf_attachment({**report, 'archive_id': None}, tmp_path) == ()             # version traduite à la volée : non archivée


def test_send_daily_report_passes_the_attachment_to_every_message(tmp_path):
    reports = tmp_path / 'reports'
    reports.mkdir()
    import json
    (reports / 'latest_economique-strategique_fr.json').write_text(json.dumps(
        {'html_content': '<article class="gp-report"><p>x</p></article>', 'generated_at': '2026-10-08T07:31:02', 'model': 'm', 'archive_id': 42}), encoding='utf-8')
    cache = tmp_path / 'cache'
    cache.mkdir()
    (cache / '42.pdf').write_bytes(b'%PDF-1.7 ' + b'x' * 2000)
    sent = []
    import Flask.services.report_pdf as pdf_mod
    original = pdf_mod.CACHE_DIR
    pdf_mod.CACHE_DIR = cache
    try:
        out = dr.send_daily_report(['a@x.fr', 'b@x.fr'], object(), directory=reports, now=datetime(2026, 10, 8, 9, 0),
                                   send_many=lambda cfg, msgs: (sent.extend(msgs) or (len(msgs), [])))
    finally:
        pdf_mod.CACHE_DIR = original
    assert out['status'] == dr.SENT and len(sent) == 2
    assert all(m.attachments and m.attachments[0][2] == 'application/pdf' for m in sent)
