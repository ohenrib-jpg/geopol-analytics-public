"""
Un compte désactivé perd sa session (audit alertes, 7 octobre 2026).

Avant : seule la route /auth/login contrôlait `is_active` ; `user_loader` ne le faisait pas, donc la session ou le
cookie « se souvenir de moi » d'un compte désactivé restait valable (365 jours par défaut).
"""

import pytest

from Flask.modules.auth import load_active_user
from Flask.modules.auth.models import UserManager


@pytest.fixture
def manager(tmp_path):
    return UserManager(db_path=str(tmp_path / 'users.db'))


def test_an_active_user_is_loaded(manager):
    user = manager.create('alice@example.org', 'motdepasse1')
    assert load_active_user(manager, str(user.id)).email == 'alice@example.org'


def test_a_deactivated_user_is_not_loaded_any_more(manager):
    user = manager.create('bob@example.org', 'motdepasse1')
    conn = manager._connect()
    conn.execute("UPDATE users SET is_active = 0 WHERE id = ?", (user.id,))
    conn.commit()
    conn.close()
    assert manager.get_by_id(user.id) is not None                  # le compte existe toujours...
    assert load_active_user(manager, str(user.id)) is None         # ...mais plus de session


@pytest.mark.parametrize('bad', ['999', 'abc', '', None])
def test_unknown_or_malformed_ids_give_no_user(manager, bad):
    assert load_active_user(manager, bad) is None


def test_the_flask_login_loader_uses_it():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[2] / 'auth' / '__init__.py').read_text(encoding='utf-8')
    assert 'return load_active_user(user_manager, user_id)' in src
