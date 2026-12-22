"""
Flask/modules/pattern_engine/migrations.py
Creation des 4 tables PostgreSQL pour le Causal Pattern Engine.
"""

import logging

logger = logging.getLogger(__name__)


def run_migrations(db_manager):
    """Cree les tables causal_snapshots, causal_outcomes, validated_chains, pattern_templates."""
    try:
        conn = db_manager.get_connection()

        conn.execute("""
            CREATE TABLE IF NOT EXISTS causal_snapshots (
                id SERIAL PRIMARY KEY,
                snapshot_id VARCHAR(64) UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT NOW(),
                trigger_type VARCHAR(50) NOT NULL,
                trigger_detail JSONB,

                omega_risk_level VARCHAR(20),
                omega_direction VARCHAR(20),
                omega_critical_count INT,
                omega_high_count INT,
                omega_resonance FLOAT,

                bed_score FLOAT,
                icr_fr FLOAT, icr_de FLOAT, icr_us FLOAT,
                carry_score FLOAT,
                cascade_score FLOAT,
                correlation_spy_tlt FLOAT,
                regime_label VARCHAR(30),
                lsi_score FLOAT,
                breadth_score FLOAT,
                refuge_score FLOAT,
                hhi_score FLOAT,
                fng_score FLOAT,
                energy_risk FLOAT,

                spy_price FLOAT, spy_change_pct FLOAT,
                vix_value FLOAT,
                yield_10y FLOAT, yield_2y FLOAT,
                btc_price FLOAT,
                gold_price FLOAT,

                oracle_scenarios JSONB,
                oracle_confidence FLOAT,

                feature_vector FLOAT[] DEFAULT '{}',

                resolution_status VARCHAR(20) DEFAULT 'pending',
                resolved_at TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS causal_outcomes (
                id SERIAL PRIMARY KEY,
                snapshot_id VARCHAR(64) REFERENCES causal_snapshots(snapshot_id),
                horizon_days INT NOT NULL,
                measured_at TIMESTAMP DEFAULT NOW(),

                spy_price FLOAT, spy_change_pct FLOAT,
                vix_value FLOAT, vix_change FLOAT,
                yield_10y FLOAT, yield_change FLOAT,
                btc_price FLOAT, btc_change_pct FLOAT,
                gold_price FLOAT, gold_change_pct FLOAT,

                best_matching_scenario VARCHAR(50),
                direction_match BOOLEAN,
                magnitude_match FLOAT,
                scenario_score FLOAT,

                UNIQUE(snapshot_id, horizon_days)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS validated_chains (
                id SERIAL PRIMARY KEY,
                chain_id VARCHAR(64) UNIQUE NOT NULL,
                snapshot_id VARCHAR(64) REFERENCES causal_snapshots(snapshot_id),
                outcome_id INT REFERENCES causal_outcomes(id),
                created_at TIMESTAMP DEFAULT NOW(),

                pattern_type VARCHAR(50) NOT NULL,
                confidence FLOAT NOT NULL,
                horizon_days INT NOT NULL,

                conditions_summary TEXT,
                outcome_summary TEXT,
                narrative TEXT,

                direction_accuracy FLOAT,
                magnitude_accuracy FLOAT,
                cross_domain_score FLOAT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS pattern_templates (
                id SERIAL PRIMARY KEY,
                template_id VARCHAR(64) UNIQUE NOT NULL,
                pattern_type VARCHAR(50) NOT NULL,
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW(),

                avg_feature_vector FLOAT[] DEFAULT '{}',
                condition_ranges JSONB,

                avg_outcome JSONB,
                outcome_distribution JSONB,

                chain_count INT DEFAULT 0,
                avg_confidence FLOAT DEFAULT 0,
                last_match_at TIMESTAMP,
                hit_rate FLOAT DEFAULT 0
            )
        """)

        # Extension Pensee8 — 5 nouvelles colonnes (2026-07-19)
        for col in ('sox_index', 'bdi_proxy', 'per_forward_spread',
                    'gold_rate_correlation', 'sector_rotation_score'):
            try:
                conn.execute(f"ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS {col} FLOAT")
            except Exception:
                pass  # colonne existe deja

        # Moteur v2 (audit du 16/10/2026, P1). DEFAULT 1 : toutes les lignes existantes sont marquées « héritées v1 »
        # au moment où la colonne apparaît ; le code v2 écrit 2 explicitement.
        for stmt in V2_COLUMNS:
            conn.execute(stmt)

        # Index
        for stmt in [
            "CREATE INDEX IF NOT EXISTS idx_snapshots_status ON causal_snapshots(resolution_status)",
            "CREATE INDEX IF NOT EXISTS idx_snapshots_created ON causal_snapshots(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_outcomes_snapshot ON causal_outcomes(snapshot_id)",
            "CREATE INDEX IF NOT EXISTS idx_chains_type ON validated_chains(pattern_type)",
            "CREATE INDEX IF NOT EXISTS idx_templates_type ON pattern_templates(pattern_type)",
            "CREATE INDEX IF NOT EXISTS idx_snapshots_version ON causal_snapshots(engine_version)",
        ]:
            conn.execute(stmt)

        conn.commit()
        requalified = requalify_legacy(conn)
        logger.info("[PATTERN_ENGINE] 4 tables + 6 index crees/verifies ; %d photographies héritées requalifiées",
                    requalified)

    except Exception as e:
        logger.error("[PATTERN_ENGINE] Migration error: %s", e)
        raise


V2_COLUMNS = (
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS engine_version INT DEFAULT 1",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS coverage FLOAT",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS provenance JSONB",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS gold_trend_gap FLOAT",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS btc_trend_gap FLOAT",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS sox_trend_gap FLOAT",
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS bdi_change_5d FLOAT",
    # Vecteur recalculé (masqué) des photographies héritées, depuis leurs colonnes brutes réellement mesurées
    "ALTER TABLE causal_snapshots ADD COLUMN IF NOT EXISTS requalified_vector FLOAT[]",
    "ALTER TABLE causal_outcomes ADD COLUMN IF NOT EXISTS engine_version INT DEFAULT 1",
    "ALTER TABLE causal_outcomes ADD COLUMN IF NOT EXISTS base_date DATE",
    "ALTER TABLE causal_outcomes ADD COLUMN IF NOT EXISTS outcome_date DATE",
    "ALTER TABLE causal_outcomes ADD COLUMN IF NOT EXISTS source VARCHAR(64)",
    "ALTER TABLE validated_chains ADD COLUMN IF NOT EXISTS engine_version INT DEFAULT 1",
    "ALTER TABLE pattern_templates ADD COLUMN IF NOT EXISTS engine_version INT DEFAULT 1",
    "ALTER TABLE pattern_templates ADD COLUMN IF NOT EXISTS coverage FLOAT",
)


def requalify_legacy(conn):
    """Photographies héritées (v1) : vecteur recalculé depuis les seules colonnes brutes mesurées, couverture, et
    clôture du suivi (statut « legacy » : leurs suites ne sont plus mesurées, elles n'entrent dans aucun modèle).
    Idempotent : ne traite que les lignes pas encore requalifiées. Retourne le nombre de lignes traitées."""
    from .models import legacy_feature_vector

    rows = conn.execute(
        "SELECT * FROM causal_snapshots WHERE engine_version < 2 AND coverage IS NULL"
    ).fetchall()
    done = 0
    for row in rows:
        data = {k: row[k] for k in row.keys()} if hasattr(row, 'keys') else {}
        if not data.get('snapshot_id'):
            continue
        vec, cov = legacy_feature_vector(data)
        conn.execute(
            "UPDATE causal_snapshots SET requalified_vector = %s::float8[], coverage = %s, "
            "resolution_status = CASE WHEN resolution_status = 'pending' THEN 'legacy' ELSE resolution_status END "
            "WHERE snapshot_id = %s",
            (vec, cov, data['snapshot_id']))
        done += 1
    if done:
        conn.commit()
    return done
