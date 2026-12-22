"""
Lot 4c (audit alertes, 7 octobre 2026) : la page /account, les pieds d'e-mail qui y renvoient, et le contenu des e-mails
d'alerte de mots-clés (titres de flux et mot-clé saisis par l'utilisateur : jamais insérés tels quels dans le HTML).
"""

import os
import re
import types
from pathlib import Path

import pytest
from flask import Flask

REPO = Path(__file__).resolve().parents[4]


# ── La page /account ────────────────────────────────────────────────────────

def test_the_account_route_is_public_and_renders_the_page():
    """Route publique : la page ne contient aucune donnée (tout passe par les API protégées) ; un visiteur y voit l'invitation."""
    from Flask.modules.main.routes import create_main_blueprint
    app = Flask(__name__, template_folder=str(REPO / 'templates'), static_folder=str(REPO / 'static'))
    app.secret_key = 'test'
    app.register_blueprint(create_main_blueprint(types.SimpleNamespace(app=app)))

    @app.context_processor
    def _ctx():
        return {'user_authenticated': False, 'current_user': types.SimpleNamespace(is_authenticated=False), 'is_superadmin': False}

    r = app.test_client().get('/account')
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert 'id="account-page"' in page and 'js/account.js' in page and 'id="acc-visitor"' in page
    assert '@' not in re.sub(r'(?s)<script.*?</script>|<style.*?</style>', '', page).split('id="acc-email"')[1][:60]   # aucun e-mail rendu côté serveur


def test_the_account_page_is_declared_in_the_route_protections_as_public():
    """Le test d'arbitrage des routes ne doit pas la prendre pour une route oubliée : elle est publique PAR CHOIX."""
    src = (REPO / 'Flask' / 'modules' / 'main' / 'routes.py').read_text(encoding='utf-8')
    block = src[src.index("@bp.route('/account')"):src.index("@bp.route('/privacy')")]
    assert 'render_template(\'account.html\')' in block
    assert 'login_required' not in block                     # pas de redirection : le visiteur voit l'invitation


# ── Pieds d'e-mail : la page Mon compte ─────────────────────────────────────

def test_account_url_follows_the_public_base_url(monkeypatch):
    from Flask.utils import mailer
    monkeypatch.delenv('PUBLIC_BASE_URL', raising=False)
    assert mailer.account_url() == 'https://geopolanalytics.fr/account'
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://test.example.org/')
    assert mailer.public_base_url() == 'https://test.example.org'
    assert mailer.account_url() == 'https://test.example.org/account'
    monkeypatch.setenv('PUBLIC_BASE_URL', '')                 # variable vide : valeur par défaut, pas une URL cassée
    assert mailer.account_url() == 'https://geopolanalytics.fr/account'


@pytest.fixture
def sent(monkeypatch, tmp_path):
    """Service d'alertes réel ; l'envoi d'e-mail est remplacé par un enregistreur."""
    from Flask.modules.auth.alerts_service import UserAlertsService
    from Flask.utils import mailer
    box = []
    monkeypatch.setattr(mailer, 'send_mail', lambda cfg, to, subject, html=None, **kw: box.append((to, subject, html)) or True)
    svc = UserAlertsService(db_path=str(tmp_path / 'users.db'))
    email_service = types.SimpleNamespace(email='geopol@example.org', password='x', smtp_server='smtp.example.org', smtp_port=587)
    return svc, email_service, box


def test_keyword_alert_email_escapes_every_foreign_string(sent):
    svc, email_service, box = sent
    report = {'count': 4, 'articles': [
        {'title': '<img src=x onerror=alert(1)>Titre', 'link': 'javascript:alert(1)', 'feed_url': '<b>flux</b>', 'pub_date': '2026-10-07'},
        {'title': 'Normal & "propre"', 'link': 'https://exemple.org/a?x=1&y=2', 'feed_url': 'https://f.example/rss', 'pub_date': '2026-10-06'},
    ]}
    assert svc._send_alert_email(email_service, 'u@example.org', 'keyword_rss', {'keyword': '<script>alert(1)</script>'}, report)
    html = box[0][2]
    assert '<script>' not in html and '<img' not in html and '<b>flux' not in html
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html
    assert 'javascript:' not in html.lower()                    # lien non http(s) neutralisé
    assert 'href="#"' in html
    assert 'href="https://exemple.org/a?x=1&amp;y=2"' in html   # lien http(s) conservé, esperluette échappée
    assert 'Normal &amp; &quot;propre&quot;' in html or 'Normal &amp; &#x27;propre&#x27;' in html or 'Normal &amp; "propre"' in html


def test_zone_alert_email_escapes_the_zone_and_survives_odd_counts(sent):
    svc, email_service, box = sent
    assert svc._send_alert_email(email_service, 'u@example.org', 'zone_conflict', {'zone': '"><svg onload=1>'}, {'count': 7, 'articles': []})
    assert '<svg' not in box[0][2] and '&lt;svg' in box[0][2]
    assert '<strong>7 articles</strong>' in box[0][2]
    # titre manquant, lien absent, date absente : pas d'exception, un tiret et un lien neutre
    assert svc._send_alert_email(email_service, 'u@example.org', 'keyword_rss', {'keyword': 'mot'},
                                 {'count': 1, 'articles': [{'title': None, 'link': None}]})
    assert 'href="#"' in box[1][2]


def test_every_alert_email_footer_points_to_the_account_page(sent, monkeypatch):
    """Les trois e-mails (mots-clés / zones, économique, rapport quotidien) renvoient à /account, plus au « menu MES ALERTES »."""
    svc, email_service, box = sent
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://test.example.org')
    svc._send_alert_email(email_service, 'u@example.org', 'keyword_rss', {'keyword': 'mot'}, {'count': 3, 'articles': []})
    assert 'https://test.example.org/account' in box[0][2] and 'MES ALERTES' not in box[0][2]
    for rel in ('Flask/tasks/auth_tasks.py', 'Flask/modules/auth/daily_report.py'):
        src = (REPO / rel).read_text(encoding='utf-8')
        assert 'account_url()' in src, rel
        assert 'menu du compte → MES ALERTES' not in src, rel
