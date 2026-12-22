"""
Tâche Celery compute_stress_index : un échec de calcul est PUBLIÉ (REGLES_DU_PROJET.md « Vérité des données » 4), pas passé sous silence.

Avant correction : sans succès, la tâche n'écrivait rien : la dernière valeur (jusqu'à 7 h) restait servie comme si elle
était courante. Désormais la réponse « aucune source disponible » remplace l'ancienne, et aucun score n'est ajouté à la
série historique. Doublures de Redis et de persist_indicator : la logique est prouvée, pas le serveur.
"""

import json

import Flask.tasks.scheduled_tasks as st


class FakeRedis:
    def __init__(self, kv=None):
        self.kv = dict(kv or {})

    def get(self, key):
        return self.kv.get(key)

    def set(self, key, value, nx=False, ex=None):
        return True

    def delete(self, *keys):
        pass


def run(monkeypatch, kv=None):
    written, persisted = [], []
    monkeypatch.setattr(st, 'redis_conn', lambda: FakeRedis(kv))
    monkeypatch.setattr(st, 'redis_set', lambda key, value, ttl: written.append((key, value, ttl)))
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'persist_indicator', lambda *a, **k: persisted.append((a, k)))
    result = st.compute_stress_index()
    return result, written, persisted


def test_a_failed_computation_replaces_the_previous_value_and_is_not_historised(monkeypatch):
    result, written, persisted = run(monkeypatch)
    assert result['success'] is False and result['score'] is None
    assert [(k, v['success'], v['score'], ttl) for k, v, ttl in written] == [('stress:index', False, None, 25200)]
    assert persisted == []


def test_a_successful_computation_is_published_and_historised(monkeypatch):
    result, written, persisted = run(monkeypatch, {'economic:fear_greed:latest': json.dumps({'value': 20})})
    assert result['success'] is True and result['score'] == 80.0
    assert [(k, v['score']) for k, v, _ in written] == [('stress:index', 80.0)]
    assert len(persisted) == 1
