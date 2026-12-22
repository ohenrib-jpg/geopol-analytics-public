"""
Bot Telegram d'Omega (audit alertes, 7 octobre 2026) : seules les commandes du chat configuré sont exécutées.

Avant : `_poll_once` exécutait la commande de n'importe quel chat. Un inconnu qui trouvait le bot pouvait lancer
un sweep (`/sweep`) ou couper toutes les alertes (`/mute 72`) ; la réponse partait vers le chat configuré.
"""

from Flask.lib.alerts.telegram_bot import TelegramAlerter

OWNER = 424242


def _bot(updates):
    bot = TelegramAlerter()
    bot._chat_id = OWNER
    bot._api_call = lambda method, params=None: {'ok': True, 'result': updates}
    handled = []
    bot._handle_command = lambda text, msg: handled.append(text)
    return bot, handled


def _update(uid, chat_id, text, key='message'):
    return {'update_id': uid, key: {'chat': {'id': chat_id}, 'text': text}}


def test_the_configured_chat_can_command_the_bot():
    bot, handled = _bot([_update(1, OWNER, '/status'), _update(2, str(OWNER), '/help')])
    bot._poll_once()
    assert handled == ['/status', '/help']                        # l'identifiant peut arriver en texte


def test_any_other_chat_is_ignored_even_for_destructive_commands():
    bot, handled = _bot([_update(1, 999, '/mute 72'), _update(2, -100123, '/sweep'), _update(3, OWNER, '/status')])
    bot._poll_once()
    assert handled == ['/status']
    assert bot._last_update_id == 3                               # les messages refusés sont quand même consommés (pas de boucle)


def test_edited_messages_are_checked_too_and_messages_without_a_chat_are_ignored():
    bot, handled = _bot([_update(1, 999, '/mute 72', key='edited_message'),
                         {'update_id': 2, 'message': {'text': '/mute 72'}},
                         {'update_id': 3, 'message': {'chat': {}, 'text': '/mute 72'}}])
    bot._poll_once()
    assert handled == []


def test_with_no_configured_chat_nobody_can_command_the_bot():
    bot, handled = _bot([_update(1, OWNER, '/status')])
    bot._chat_id = None
    bot._poll_once()
    assert handled == []
