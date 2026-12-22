"""Retrait complet du chat OMEGA (chantier LLM, lot 2, 10 octobre 2026). Décision de l'administrateur : le chat disparaît du
site (interface, routes, appels) ; le modèle local sera réservé au Trade-Bot et aux rapports Investo-Meter (lot 3). Dernier état
avec le chat : étiquette git « avant-retrait-chat-omega ». Ces contrôles empêchent un retour partiel (un bouton sans route, un
appel vers une route disparue)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def test_chat_modules_are_gone():
    for gone in ('Flask/modules/core/omega_chat_routes.py', 'Flask/lib/omega_chat_tools.py', 'Flask/lib/omega_chat_router.py'):
        assert not (ROOT / gone).exists(), gone
    assert 'omega_chat_routes' not in (ROOT / 'Flask/app_factory.py').read_text(encoding='utf-8')


def test_no_page_or_script_calls_the_chat_routes():
    callers = []
    for folder, patterns in (('templates', ('*.html',)), ('static/js', ('*.js',)), ('Flask', ('*.py',))):
        for pattern in patterns:
            for path in (ROOT / folder).rglob(pattern):
                if '/tests/' in path.as_posix():
                    continue
                if '/api/omega/chat' in path.read_text(encoding='utf-8', errors='ignore'):
                    callers.append(path.relative_to(ROOT).as_posix())
    assert callers == [], callers


def test_the_widget_and_the_tradebot_dialogue_are_gone():
    base = (ROOT / 'templates/base_emma.html').read_text(encoding='utf-8')
    assert 'gpa-fab' not in base and 'OMEGA CHAT' not in base and base.rstrip().endswith('</html>')
    tradebot = (ROOT / 'templates/tradebot_dashboard.html').read_text(encoding='utf-8')
    assert 'sendChat' not in tradebot and 'strategy-chat' not in tradebot and 'tb-chat' not in tradebot


def test_the_chat_quota_and_its_login_message_are_gone():
    from Flask.utils.access import QUOTAS
    assert 'chat' not in QUOTAS
    for lang in ('fr', 'en', 'es', 'ru', 'zh'):
        auth = json.loads((ROOT / f'static/i18n/{lang}.json').read_text(encoding='utf-8')).get('auth', {})
        assert 'chat_login' not in auth, lang
