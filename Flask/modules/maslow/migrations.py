"""
Flask/modules/maslow/migrations.py
Tables PostgreSQL pour Maslow Souverain.
"""

import logging

logger = logging.getLogger(__name__)

MIGRATIONS = [
    """
    CREATE TABLE IF NOT EXISTS maslow_snapshots (
        id SERIAL PRIMARY KEY,
        country VARCHAR(3) NOT NULL,
        snapshot_date DATE NOT NULL,
        level_1 FLOAT,
        level_2 FLOAT,
        level_3 FLOAT,
        level_4 FLOAT,
        level_5 FLOAT,
        gap FLOAT,
        gap_velocity FLOAT,
        tension_status VARCHAR(20),
        raw_components JSONB,
        created_at TIMESTAMP DEFAULT NOW(),
        UNIQUE(country, snapshot_date)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_maslow_country_date
    ON maslow_snapshots(country, snapshot_date DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS maslow_legislative_events (
        id SERIAL PRIMARY KEY,
        country VARCHAR(3) NOT NULL,
        event_date DATE NOT NULL,
        law_id VARCHAR(100),
        title TEXT,
        source_url TEXT,
        affected_levels INT[],
        estimated_impact FLOAT,
        impact_direction VARCHAR(10),
        detected_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_maslow_legis_country_date
    ON maslow_legislative_events(country, event_date DESC)
    """,
]


def run_migrations(db_manager):
    """Execute les migrations Maslow Souverain."""
    try:
        conn = db_manager.get_connection()
        for i, sql in enumerate(MIGRATIONS, 1):
            try:
                conn.execute(sql.strip())
                logger.debug("[MASLOW] Migration %d/%d OK", i, len(MIGRATIONS))
            except Exception as e:
                if 'already exists' in str(e).lower():
                    continue
                logger.warning("[MASLOW] Migration %d error: %s", i, e)
        conn.commit()
        logger.info("[MASLOW] 2 tables + 2 index crees/verifies")
    except Exception as e:
        logger.error("[MASLOW] Migration error: %s", e)
