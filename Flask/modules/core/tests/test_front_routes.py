"""
Appels des pages vers des routes inexistantes (audit fonctionnel du 17/12/2026, F2).

L'inventaire du 16/12 a trouvé douze appels, depuis des fichiers réellement servis, vers des routes qu'aucun module ne
déclare. Pour chaque fichier corrigé, ce test extrait les adresses appelées (fetch, $.ajax, href) et vérifie que chacune
correspond à une route déclarée par les blueprints qui la servent en production. Application minimale : seuls ces
blueprints, construits avec des doublures de leurs services (aucune donnée lue).

Hors du test, parce que leur code ne s'exécute sur aucune page servie : le panneau du spectre de static/js/app.js (il ne
démarre que sur une adresse contenant /weak-indicators, qui redirige ailleurs).
"""

import re
from pathlib import Path

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[4]
CALL = re.compile(r"""(?:fetch\(\s*|url\s*:\s*|href=)['"`](/[^'"`?#\s$]*)""")


class _NoSettings:
    def get_all_settings(self):
        return {'display': {}, 'ml': {}, 'email': {}}

    def is_email_enabled(self):
        return False


@pytest.fixture(scope='module')
def rules():
    app = Flask('front_routes_test')
    from Flask.settings_routes import create_settings_blueprint
    from Flask.learning_routes import create_learning_blueprint
    from Flask.security_governance import security_bp
    app.register_blueprint(create_settings_blueprint(None, _NoSettings()))
    app.register_blueprint(create_learning_blueprint(None))
    app.register_blueprint(security_bp)
    out = []
    for r in app.url_map.iter_rules():
        out.append(re.compile('^' + re.sub(r'<[^>]+>', '[^/]+', r.rule.rstrip('/')) + '/?$'))
    return out


def _calls(rel, start=None, end=None):
    text = (ROOT / rel).read_text(encoding='utf-8')
    if start:
        text = text[text.index(start):text.index(end) if end else None]
    return sorted(set(CALL.findall(text)))


@pytest.mark.parametrize('rel,start,end', [
    ('static/js/settings.js', 'static async loadEmailStatus', 'static togglePasswordVisibility'),
    ('static/js/continuous-learning.js', 'static async submitFeedback', None),
    ('templates/circuit_breaker_dashboard.html', None, None),
])
def test_every_address_called_by_the_page_is_a_declared_route(rules, rel, start, end):
    calls = _calls(rel, start, end)
    assert calls, 'aucun appel trouvé : extraction à revoir'
    missing = [u for u in calls if not any(rx.match(u) for rx in rules)]
    assert missing == []


def test_the_statistical_deviations_link_leads_to_the_weak_signals_tab(rules):
    html = (ROOT / 'templates/dashboard_analyses.html').read_text(encoding='utf-8')
    link = re.search(r'id="cs-sg-title".*?<a class="cs-more" href="([^"]+)"', html, re.S).group(1)
    path, _, anchor = link.partition('#')
    assert any(rx.match(path) for rx in rules)
    assert anchor == 'signaux'
    assert "location.hash === '#signaux'" in (ROOT / 'templates/security_governance.html').read_text(encoding='utf-8')
