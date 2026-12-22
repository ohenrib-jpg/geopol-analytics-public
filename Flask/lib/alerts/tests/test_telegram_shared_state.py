"""
Bot Telegram partagé entre processus (constat du 26/10/2026, à la mise en service de Telegram sur le serveur) : chaque
processus qui crée l'application (deux workers gunicorn, les workers Celery, une commande lancée à la main) démarrait
son propre lecteur de commandes, et l'état « muet » vivait dans la mémoire du seul processus qui avait reçu /mute.

Telegram n'accepte qu'un getUpdates à la fois ; un /mute reçu par gunicorn ne coupait pas les alertes envoyées par
Celery. Doublure : un faux Redis (SET NX EX, GET, EXPIRE, SETEX, DELETE) partagé par deux « processus ».
"""

from datetime import datetime, timedelta

import pytest

from Flask.lib.alerts import telegram_bot as tb


class _Redis:
    def __init__(self):
        self.store, self.ttl = {}, {}

    def set(self, k, v, nx=False, ex=None):
        if nx and k in self.store:
            return None
        self.store[k], self.ttl[k] = v, ex
        return True

    def get(self, k):
        return self.store.get(k)

    def expire(self, k, s):
        self.ttl[k] = s

    def setex(self, k, s, v):
        self.store[k], self.ttl[k] = v, s

    def delete(self, k):
        self.store.pop(k, None)


@pytest.fixture
def shared(monkeypatch):
    rc = _Redis()
    monkeypatch.setattr(tb, '_redis', lambda: rc)
    return rc


def test_only_one_process_reads_the_commands(shared, monkeypatch):
    first, second = tb.TelegramAlerter(), tb.TelegramAlerter()
    monkeypatch.setattr(tb.os, 'getpid', lambda: 101)
    assert first._hold_poller()
    monkeypatch.setattr(tb.os, 'getpid', lambda: 202)
    assert not second._hold_poller()                              # l'autre processus attend
    monkeypatch.setattr(tb.os, 'getpid', lambda: 101)
    assert first._hold_poller() and shared.ttl[tb.POLLER_KEY] == tb.POLLER_TTL_S   # renouvelé par son porteur
    shared.delete(tb.POLLER_KEY)                                  # porteur mort : le verrou expire
    monkeypatch.setattr(tb.os, 'getpid', lambda: 202)
    assert second._hold_poller()


def test_a_mute_received_by_one_process_silences_the_others(shared):
    web, worker = tb.TelegramAlerter(), tb.TelegramAlerter()
    assert web._cmd_mute('2').startswith('🔇')
    assert worker._is_muted()                                     # le worker Celery qui envoie les alertes se tait
    assert shared.ttl[tb.MUTE_KEY] == 7200
    until = worker._mute_until()
    assert timedelta(hours=1.9) < until - datetime.utcnow() <= timedelta(hours=2)
    worker._enabled = True
    assert worker.send_notice('avis') is False                    # le mode muet vaut aussi pour les avis
    web._cmd_unmute()
    assert not worker._is_muted()
