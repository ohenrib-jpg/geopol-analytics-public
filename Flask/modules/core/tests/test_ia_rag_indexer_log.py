"""L'indexeur RAG installé n'est pas annoncé absent (audit fonctionnel du 17/12/2026, lot 3).

Journal du serveur (A18) : « [SKIP] RAG Indexer v2 (rag_indexer): 'RagEmbedder' object has no attribute '_can_load' »,
369 fois en 30 jours. L'indexeur était créé et posé dans l'application, puis la ligne de journal lisait un attribut qui
n'existe pas : l'erreur faisait annoncer le RAG absent, alors que ses recherches tournaient (« embedder=OK »).

Doublure : le module `rag_indexer` est remplacé par un module qui rend un indexeur dont l'encodeur est un vrai
`RagEmbedder`, construit sans appel au service. Le reste de `init_ia` tourne tel quel, sans base.
"""
import logging
import sys
import types

from flask import Flask

from Flask.rag_indexer import RagEmbedder


class _Ctx:
    pass


def _run_init_ia(monkeypatch, backend):
    embedder = RagEmbedder.__new__(RagEmbedder)      # sans __init__ : pas d'appel au service BGE-M3
    embedder._backend = backend

    class Indexer:
        pass

    indexer = Indexer()
    indexer.embedder = embedder
    fake = types.ModuleType('rag_indexer')
    fake.create_rag_indexer = lambda ctx: indexer
    monkeypatch.setitem(sys.modules, 'rag_indexer', fake)
    from Flask.modules.ia import init_ia
    ctx = _Ctx()
    ctx.app, ctx.db_manager, ctx.config = Flask('test_ia'), None, {}
    init_ia(ctx)
    return ctx, indexer


def test_an_installed_indexer_is_not_announced_as_skipped(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger='Flask.modules.ia')
    ctx, indexer = _run_init_ia(monkeypatch, backend='service')
    assert ctx.rag_indexer is indexer and ctx.app.config['RAG_INDEXER'] is indexer
    messages = [r.getMessage() for r in caplog.records if r.name == 'Flask.modules.ia']
    assert not any('[SKIP] RAG Indexer' in m for m in messages)
    assert any('RAG Indexer v2 (FAISS) — service BGE-M3 joignable' in m for m in messages)


def test_a_service_not_ready_yet_is_said_as_such(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger='Flask.modules.ia')
    _run_init_ia(monkeypatch, backend=None)
    messages = [r.getMessage() for r in caplog.records if r.name == 'Flask.modules.ia']
    assert any('service BGE-M3 pas encore prêt' in m for m in messages)
