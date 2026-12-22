"""
Module Relations : graphe des relations dirigées entre États (A -> B).
6b-1 : mesures d'État (commerce, sanctions, restrictions d'entrée), table PostgreSQL `relation_events`, API en lecture,
domaine « relations » du RAG. Voir la partie 16 de `Flask/modules/cartographie/AUDIT_CARTE_2026-10.md`.
6b-2 : relations bilatérales (GDELT) et détecteur de bascule. 6b-4 : résolutions et votes par État du Conseil de sécurité de
l'ONU (`un_*.py`, partie 21 du même document) ; ces événements alimentent aussi le domaine « relations » du RAG.
"""

import logging

from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_relations(ctx: AppContext) -> AppContext:
    """Enregistre le blueprint `/relations`. La table est créée au premier accès (CREATE TABLE IF NOT EXISTS)."""
    try:
        from Flask.modules.relations.routes import create_relations_blueprint
        ctx.app.register_blueprint(create_relations_blueprint())
        logger.info("[OK] Module Relations : API /relations/api/{events,pairs,status}")
    except Exception as exc:
        logger.error("[ERROR] Échec init Relations : %s", exc, exc_info=True)
    return ctx
