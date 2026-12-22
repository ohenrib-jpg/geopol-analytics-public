"""Fixtures communes aux tests des alertes économiques : vrai AlertService sur SQLite."""

import sqlite3

import pytest

from Flask.economic.services.alert_service import AlertService


class SqliteDb:
    """Gestionnaire de base minimal (get_connection) : l'AlertService tourne sur du vrai SQL."""

    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


@pytest.fixture
def service(tmp_path, monkeypatch):
    # BaseEconomicService instancie un CacheManager qui n'a rien à voir ici : on le neutralise
    import Flask.economic.services.base_service as base
    monkeypatch.setattr(base, 'CacheManager', lambda db: None)
    return AlertService(SqliteDb(str(tmp_path / 'eco.db')))
