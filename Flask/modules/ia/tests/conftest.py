"""Les tests des rapports ne dépendent d'aucun service externe : le compteur d'appels LLM n'ouvre pas de connexion Redis réelle
(les tests du compteur lui-même remplacent `_redis` par un faux)."""

import pytest

from Flask.services import llm_usage


@pytest.fixture(autouse=True)
def no_real_redis_for_llm_usage(monkeypatch):
    monkeypatch.setattr(llm_usage, '_redis', lambda: None)
    monkeypatch.setattr(llm_usage, '_down_until', 0.0)
