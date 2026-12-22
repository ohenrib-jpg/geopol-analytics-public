"""Pages et API de l'archive des rapports (/rapports, /rapport/<id>, /api/ia/reports) — audit rapports D5, décision PDF (a)."""

from pathlib import Path

import pytest
from flask import Flask

from Flask.modules.ia import reports_routes
from Flask.services import report_archive as ra

ROOT = Path(__file__).resolve().parents[4]

REPORT = {'id': 7, 'domain': 'economique-strategique', 'lang': 'fr', 'report_type': 'economique-strategique', 'query': 'q',
          'generated_at': '2026-10-08T16:00:00', 'title': 'Analyse économique et stratégique', 'model': 'm', 'provider': 'p',
          'html': '<article class="gp-report"><h1>Rapport &amp; données</h1></article>', 'markdown': '## 1. Résumé\nTexte.',
          'takeaways': '- un', 'sections': [], 'citations': [], 'chains': [], 'quality': {}, 'corpus': {}, 'snapshot': {},
          'articles_used': 5, 'rag_docs': 0}


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config['db_manager'] = object()
    app.register_blueprint(reports_routes.create_reports_blueprint())
    app.context_processor(lambda: {'user_authenticated': False, 'is_superadmin': False})   # variables du gabarit de base (injectées en production)
    monkeypatch.setattr(ra, 'get_report', lambda db, i: dict(REPORT) if i == 7 else None)
    monkeypatch.setattr(ra, 'neighbours', lambda db, r: {'previous': 6, 'next': None})
    monkeypatch.setattr(ra, 'twin', lambda db, r: {'id': 8, 'lang': 'en'})
    calls = {}

    def fake_list(db, domain=None, lang=None, q=None, limit=50, offset=0):
        calls.update(domain=domain, lang=lang, q=q, limit=limit, offset=offset)
        return {'items': [{k: v for k, v in REPORT.items() if k not in ('html', 'markdown')}], 'total': 1}
    monkeypatch.setattr(ra, 'list_reports', fake_list)
    c = app.test_client()
    c.calls = calls
    return c


def test_report_page_is_a_standalone_titled_document_with_toolbar(client):
    r = client.get('/rapport/7')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert '<title>GEOPOL — Analyse économique et stratégique — 2026-10-08 16:00 UTC (FR)</title>' in html   # titre = nom du PDF enregistré
    assert '<article class="gp-report"><h1>Rapport &amp; données</h1></article>' in html                      # document inséré tel quel
    assert 'href="/rapport/6"' in html and 'href="/rapport/8"' in html and 'href="/rapports"' in html          # précédent, jumeau EN, archives
    assert 'format=md' in html and 'window.print()' in html
    assert 'gp-toolbar' in html and '@media print' in html and '.gp-toolbar { display: none' in html          # barre absente à l'impression
    assert "window.print(); }, 500" not in html                                                              # pas d'impression automatique par défaut


def test_print_flag_triggers_the_print_dialog_on_load(client):
    html = client.get('/rapport/7?print=1').get_data(as_text=True)
    assert "setTimeout(function () { window.print(); }, 500)" in html


def test_unknown_report_is_a_404_page_not_a_crash(client):
    r = client.get('/rapport/999')
    assert r.status_code == 404 and 'Rapport introuvable' in r.get_data(as_text=True)


def test_list_api_validates_filters_and_passes_them_through(client):
    r = client.get('/api/ia/reports?domain=economique-strategique&lang=fr&q=pétrole&limit=10&offset=20')
    body = r.get_json()
    assert r.status_code == 200 and body['success'] and body['total'] == 1 and 'html' not in body['items'][0]
    assert client.calls == {'domain': 'economique-strategique', 'lang': 'fr', 'q': 'pétrole', 'limit': 10, 'offset': 20}
    assert client.get('/api/ia/reports?domain=../etc').status_code == 400
    assert client.get('/api/ia/reports?lang=xx').status_code == 400
    assert client.get('/api/ia/reports?limit=abc').status_code == 400


def test_report_api_json_and_markdown_download(client):
    body = client.get('/api/ia/report/7').get_json()
    assert body['success'] and body['report']['html'].startswith('<article')
    md = client.get('/api/ia/report/7?format=md')
    assert md.status_code == 200 and md.mimetype == 'text/markdown'
    assert md.get_data(as_text=True).startswith('## 1. Résumé')
    assert 'geopol_economique-strategique_fr_2026-10-08.md' in md.headers['Content-Disposition']
    assert client.get('/api/ia/report/999').status_code == 404


def test_archive_list_page_renders_with_filters_and_i18n_hooks(client):
    r = client.get('/rapports')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'data-i18n="reports_archive.title"' in html and "fetch('/api/ia/reports?'" in html
    assert 'economique-strategique' in html and 'geopolitique-securite' in html          # filtres de domaine
    assert 'window.i18n' in html and "'i18n:ready'" in html


def test_archive_i18n_keys_exist_in_all_five_languages():
    import json
    keys = None
    for lang in ('fr', 'en', 'es', 'ru', 'zh'):
        d = json.load(open(ROOT / 'static' / 'i18n' / f'{lang}.json', encoding='utf-8'))['reports_archive']
        assert all(isinstance(v, str) and v.strip() for v in d.values()), lang
        assert keys is None or set(d) == keys, lang                                      # mêmes clés partout
        keys = set(d)
    html = (ROOT / 'templates' / 'rapports_ia.html').read_text(encoding='utf-8')
    import re
    for key in set(re.findall(r'reports_archive\.([a-z_]+)', html)):
        assert key in keys, key                                                          # toute clé utilisée par la page existe


CHECK = {'checked': 9, 'uncheckable': 2, 'ok': 7, 'flagged_total': 2, 'by_kind': {'number_unsourced': 1, 'fragile_only': 1}, 'source_types': {},
         'flagged': [{'kind': 'number_unsourced', 'sentence': 'The WTO upgraded its forecast from 1.9%.', 'refs': [1, 2], 'missing': ['1.9'],
                      'suggest': []},
                     {'kind': 'misattributed', 'sentence': 'The Mecca Pact shaped <b>the</b> debate.', 'refs': [3], 'missing': ['mecca'],
                      'suggest': ['The Mecca Pact — Reddit r/CredibleDefense']}]}


def test_citation_check_is_shown_under_the_report_for_the_web_page_only(client, monkeypatch):
    monkeypatch.setattr(ra, 'get_report', lambda db, i: dict(REPORT, quality={'citation_check': CHECK}) if i == 7 else None)
    html = client.get('/rapport/7').get_data(as_text=True)
    assert 'Contrôle automatique des citations' in html and '2 alerte(s) sur 9 phrases contrôlées ; 2 phrases non vérifiables' in html
    assert 'Nombre absent des sources' in html and 'Source probablement mal numérotée' in html
    assert 'The WTO upgraded its forecast from 1.9%.' in html and 'href="#src-1"' in html and 'Introuvable : 1.9' in html
    assert 'The Mecca Pact — Reddit r/CredibleDefense' in html
    assert '<b>the</b>' not in html and '&lt;b&gt;the&lt;/b&gt;' in html                    # texte du modèle échappé, jamais du HTML
    assert 'gp-check gp-noprint' in html and '<details class="gp-check gp-noprint" open>' in html     # ouvert s'il y a des alertes


def test_citation_check_block_is_absent_for_old_reports_and_collapsed_when_clean(client, monkeypatch):
    assert 'gp-check gp-noprint' not in client.get('/rapport/7').get_data(as_text=True)         # rapport archivé avant le contrôle
    clean = {'checked': 5, 'uncheckable': 1, 'ok': 5, 'flagged_total': 0, 'flagged': [], 'by_kind': {}}
    monkeypatch.setattr(ra, 'get_report', lambda db, i: dict(REPORT, quality={'citation_check': clean}) if i == 7 else None)
    html = client.get('/rapport/7').get_data(as_text=True)
    assert '<details class="gp-check gp-noprint">' in html and '0 alerte(s) sur 5 phrases contrôlées' in html
    monkeypatch.setattr(ra, 'get_report', lambda db, i: dict(REPORT, quality={'citation_check': {'error': 'boom'}}) if i == 7 else None)
    assert 'gp-check gp-noprint' not in client.get('/rapport/7').get_data(as_text=True)         # contrôle en échec : rien d'affiché
