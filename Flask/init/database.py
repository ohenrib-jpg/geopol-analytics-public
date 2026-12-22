"""
Flask/init/database.py
Initialisation des DatabaseManagers et exécution des migrations
"""

import logging
from typing import Optional
from pathlib import Path

from ..context import AppContext

logger = logging.getLogger(__name__)


def init_database(ctx: AppContext) -> AppContext:
    """
    Initialise les DatabaseManagers.
    Backend sélectionné via DATABASE_BACKEND (env) : 'postgresql' ou 'sqlite' (défaut).
    Phase 1 : rss_analyzer.db → PostgreSQL (TERMINÉ).
    Phase 2 : geopol.db → PostgreSQL (TERMINÉ — economic_db_manager partage db_manager).
    """
    import os
    logger.info("[DATABASE] Initialisation des DatabaseManagers...")
    backend = os.environ.get('DATABASE_BACKEND', 'sqlite').lower()

    try:
        instance_dir = Path(ctx.config['instance_dir'])

        # ── db_manager (rss_analyzer) ──────────────────────────────────────────
        if backend == 'postgresql':
            from Flask.database_pg import PostgresDatabaseManager
            db_url = os.environ.get('DATABASE_URL', '')
            if not db_url:
                raise ValueError("DATABASE_BACKEND=postgresql mais DATABASE_URL non définie")
            ctx.db_manager = PostgresDatabaseManager(db_url)
            logger.info(f"[OK] PostgresDatabaseManager — rss_analyzer sur PostgreSQL")
        else:
            from Flask.database import DatabaseManager
            db_path = ctx.config.get('database_path') or str(instance_dir / 'rss_analyzer.db')
            ctx.db_manager = DatabaseManager(db_path)
            logger.info(f"[OK] DatabaseManager (SQLite): {db_path}")

        # ── economic_db_manager (geopol.db → PostgreSQL Phase 2) ──────────────
        if backend == 'postgresql':
            # Phase 2 : même base PostgreSQL que db_manager (DATABASE_URL)
            ctx.economic_db_manager = ctx.db_manager
            logger.info("[OK] economic_db_manager → PostgreSQL (partagé avec db_manager)")
        else:
            from Flask.database import DatabaseManager as _DM
            geopol_db_path = str(instance_dir / 'geopol.db')
            ctx.economic_db_manager = _DM(geopol_db_path)
            logger.info(f"[OK] DatabaseManager économique (SQLite): {geopol_db_path}")

        ctx.app.config['db_manager']          = ctx.db_manager
        ctx.app.config['economic_db_manager'] = ctx.economic_db_manager

        # ── Migrations SQLite (geopol.db uniquement si backend=postgresql) ─────
        logger.info("[MIGRATIONS] Exécution des migrations...")
        from .database_migrations import create_migration_manager
        from .migrations_catalog import register_all_migrations

        manager = create_migration_manager(instance_dir=ctx.config['instance_dir'])
        register_all_migrations(manager)

        if backend == 'postgresql':
            # Marquer les migrations rss_analyzer comme déjà appliquées
            # (le schéma est créé par PostgresDatabaseManager._init_db)
            import sqlite3 as _sq
            rss_db = str(instance_dir / 'rss_analyzer.db')
            _conn  = _sq.connect(rss_db)
            _conn.execute("""CREATE TABLE IF NOT EXISTS migrations
                (name TEXT PRIMARY KEY, checksum TEXT,
                 applied_at DATETIME DEFAULT CURRENT_TIMESTAMP, description TEXT)""")
            for mig_name in ['01_add_bayesian_columns', '02_create_corroboration_table',
                             '03_add_indices', '04_add_batch_analysis_columns',
                             '05_add_social_propagation_columns']:
                _conn.execute("INSERT OR IGNORE INTO migrations (name, description) VALUES (?,?)",
                              (mig_name, 'auto-marked (PostgreSQL backend)'))
            _conn.commit()
            _conn.close()

        success = manager.run_all_migrations()
        if success:
            logger.info("[OK] Migrations appliquées")
        else:
            logger.error("[ERROR] Certaines migrations ont échoué")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] init_database: {e}")
        raise


def get_database_status(ctx: AppContext) -> dict:
    """
    Retourne le statut des databases

    Args:
        ctx: AppContext avec db_manager initialisés

    Returns:
        dict: Statut {db_manager: bool, economic_db_manager: bool}
    """
    return {
        'db_manager': ctx.db_manager is not None,
        'economic_db_manager': ctx.economic_db_manager is not None,
    }