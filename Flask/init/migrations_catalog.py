"""
Flask/init/migrations_catalog.py
Catalogue de toutes les migrations pour les différentes databases

Ce module contient toutes les migrations cataloguées et les enregistre
dans le MigrationManager unifié.
"""

import logging
from Flask.init.database_migrations import MigrationManager

logger = logging.getLogger(__name__)


# ============================================================================
# MIGRATIONS POUR rss_analyzer.db
# ============================================================================

def migrate_rss_001_add_bayesian_columns(conn, cursor):
    """
    Migration 001 pour rss_analyzer.db
    Ajoute les colonnes pour l'analyse bayésienne à la table articles
    """
    columns_to_add = [
        ("bayesian_confidence", "REAL DEFAULT 0.0"),
        ("bayesian_evidence_count", "INTEGER DEFAULT 0"),
        ("original_sentiment_score", "REAL"),
        ("analyzed_at", "DATETIME"),
    ]

    for column_name, column_type in columns_to_add:
        try:
            cursor.execute(f"""
                ALTER TABLE articles
                ADD COLUMN {column_name} {column_type}
            """)
            logger.info(f"  ➕ Colonne ajoutée: {column_name}")
        except Exception as e:
            if "duplicate column" in str(e).lower():
                logger.debug(f"  [SKIP] Colonne {column_name} existe déjà")
            else:
                raise

    conn.commit()


def migrate_rss_002_create_corroboration_table(conn, cursor):
    """
    Migration 002 pour rss_analyzer.db
    Crée la table des corroborations d'articles
    """
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS article_corroborations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id INTEGER NOT NULL,
            similar_article_id INTEGER NOT NULL,
            similarity_score REAL NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE,
            FOREIGN KEY (similar_article_id) REFERENCES articles(id) ON DELETE CASCADE,
            UNIQUE(article_id, similar_article_id)
        )
    """)

    logger.info("  ➕ Table article_corroborations créée")
    conn.commit()


def migrate_rss_003_add_performance_indices(conn, cursor):
    """
    Migration 003 pour rss_analyzer.db
    Ajoute des index pour améliorer les performances
    """
    indices = [
        ("idx_corr_article", "article_corroborations", "article_id"),
        ("idx_corr_similar", "article_corroborations", "similar_article_id"),
        ("idx_corr_score", "article_corroborations", "similarity_score"),
        ("idx_articles_sentiment", "articles", "sentiment_type"),
        ("idx_articles_bayesian_conf", "articles", "bayesian_confidence"),
    ]

    for idx_name, table_name, column_name in indices:
        try:
            cursor.execute(f"""
                CREATE INDEX IF NOT EXISTS {idx_name}
                ON {table_name}({column_name})
            """)
            logger.info(f"  ➕ Index créé: {idx_name}")
        except Exception as e:
            if "already exists" in str(e).lower():
                logger.debug(f"  [SKIP] Index {idx_name} existe déjà")
            else:
                raise

    conn.commit()


def migrate_rss_004_add_batch_analysis_columns(conn, cursor):
    """
    Migration 004 pour rss_analyzer.db
    Ajoute les colonnes pour l'analyse batch harmonisée
    """
    columns_to_add = [
        ("harmonized", "INTEGER DEFAULT 0"),
        ("cluster_size", "INTEGER DEFAULT 1"),
        ("analysis_metadata", "TEXT"),
    ]

    for column_name, column_type in columns_to_add:
        try:
            cursor.execute(f"""
                ALTER TABLE articles
                ADD COLUMN {column_name} {column_type}
            """)
            logger.info(f"  ➕ Colonne ajoutée: {column_name}")
        except Exception as e:
            if "duplicate column" in str(e).lower():
                logger.debug(f"  [SKIP] Colonne {column_name} existe déjà")
            else:
                raise

    conn.commit()


def migrate_rss_005_add_social_propagation_columns(conn, cursor):
    """
    Migration 005 pour rss_analyzer.db
    Ajoute les colonnes manquantes à la table social_propagation
    """
    # D'abord vérifier si la table existe
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='social_propagation'
    """)

    if not cursor.fetchone():
        # Créer la table si elle n'existe pas
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS social_propagation (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        logger.info("  ➕ Table social_propagation créée")

    # Colonnes à ajouter
    columns_to_add = [
        ("node_post_id", "TEXT"),
        ("node_source", "TEXT"),
        ("node_timestamp", "DATETIME"),
        ("node_author", "TEXT"),
        ("origin_post_id", "TEXT"),
        ("origin_source", "TEXT"),
        ("origin_timestamp", "DATETIME"),
        ("hop_distance", "INTEGER"),
        ("propagation_speed_hours", "REAL"),
        ("engagement_score", "REAL"),
        ("virality_coefficient", "REAL"),
        ("sentiment_shift", "REAL"),
        ("confidence", "REAL"),
    ]

    for column_name, column_type in columns_to_add:
        try:
            cursor.execute(f"""
                ALTER TABLE social_propagation
                ADD COLUMN {column_name} {column_type}
            """)
            logger.info(f"  ➕ Colonne social_propagation.{column_name} ajoutée")
        except Exception as e:
            if "duplicate column" in str(e).lower():
                logger.debug(f"  [SKIP] Colonne {column_name} existe déjà")
            else:
                raise

    # Index pour performances
    indices = [
        ("idx_social_propagation_timestamp", "social_propagation", "node_timestamp"),
        ("idx_social_propagation_origin", "social_propagation", "origin_post_id"),
        ("idx_social_propagation_node", "social_propagation", "node_post_id"),
    ]

    for idx_name, table_name, column_name in indices:
        try:
            cursor.execute(f"""
                CREATE INDEX IF NOT EXISTS {idx_name}
                ON {table_name}({column_name})
            """)
            logger.info(f"  ➕ Index créé: {idx_name}")
        except Exception as e:
            if "already exists" in str(e).lower():
                logger.debug(f"  [SKIP] Index {idx_name} existe déjà")
            else:
                raise

    conn.commit()


# ============================================================================
# MIGRATIONS POUR geopol.db
# ============================================================================

def migrate_geopol_001_create_base_tables(conn, cursor):
    """
    Migration 001 pour geopol.db
    Crée les tables de base pour les données économiques
    """
    # Table pour les indicateurs économiques
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS economic_indicators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            country_code TEXT NOT NULL,
            indicator_code TEXT NOT NULL,
            year INTEGER NOT NULL,
            value REAL,
            source TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(country_code, indicator_code, year)
        )
    """)

    # Index pour performances
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_economic_country
        ON economic_indicators(country_code)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_economic_indicator
        ON economic_indicators(indicator_code)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_economic_year
        ON economic_indicators(year)
    """)

    logger.info("  ➕ Tables économiques créées")
    conn.commit()


def migrate_geopol_002_add_cache_metrics(conn, cursor):
    """
    Migration 002 pour geopol.db
    Ajoute les tables de métriques de cache (si elles n'existent pas déjà)
    """
    # Vérifier si la table existe déjà
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='economic_cache_metrics_daily'
    """)

    if cursor.fetchone() is None:
        # La table n'existe pas, la créer
        cursor.execute("""
            CREATE TABLE economic_cache_metrics_daily (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_date DATE NOT NULL UNIQUE,
                cache_source TEXT,
                cache_type TEXT,
                total_hits INTEGER DEFAULT 0,
                total_misses INTEGER DEFAULT 0,
                total_sets INTEGER DEFAULT 0,
                total_invalidations INTEGER DEFAULT 0,
                hit_rate REAL DEFAULT 0.0,
                avg_response_time_ms REAL DEFAULT 0.0,
                total_size_bytes INTEGER DEFAULT 0,
                entry_count INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_cache_metrics_date
            ON economic_cache_metrics_daily(metric_date)
        """)

        logger.info("  ➕ Table economic_cache_metrics_daily créée")
    else:
        logger.info("  [SKIP] Table economic_cache_metrics_daily existe déjà")

    conn.commit()


# (index, table, colonne) : tables des modules alertes, corroboration, SDR et avis aux voyageurs
GEOPOL_003_INDICES = [
    ("idx_alerts_active", "alerts", "active"),
    ("idx_alerts_sensitivity", "alerts", "sensitivity"),
    ("idx_corr_article", "article_corroborations", "article_id"),
    ("idx_corr_similar", "article_corroborations", "similar_article_id"),
    ("idx_corr_score", "article_corroborations", "similarity_score"),
    ("idx_kiwisdr_snapshot_timestamp", "kiwisdr_server_snapshots", "timestamp"),
    ("idx_sdr_spectrum_frequency", "sdr_spectrum_analysis", "frequency_id"),
    ("idx_sdr_spectrum_timestamp", "sdr_spectrum_analysis", "timestamp"),
    ("idx_sdr_activity_stream", "sdr_stream_activity", "stream_id"),
    ("idx_sdr_streams_active", "sdr_streams", "active"),
    ("idx_sdr_streams_frequency", "sdr_streams", "frequency_khz"),
    ("idx_travel_advice_history_country", "travel_advice_history", "country"),
    ("idx_travel_advice_scans_date", "travel_advice_scans", "scan_date"),
    ("idx_advisories_history_country", "travel_advisories_history", "country_code"),
    ("idx_advisories_history_changed", "travel_advisories_history", "changed_at"),
]


def create_index_if_possible(cursor, index_name: str, table_name: str, column_name: str) -> bool:
    """Crée l'index si la table et la colonne existent ; sinon l'ignore (retourne False).

    Ces tables appartiennent à d'autres modules (certaines n'existent que dans PostgreSQL) : sur un geopol.db neuf, la migration 003
    échouait à chaque initialisation (« no such table: main.alerts ») et, avec l'ancien gestionnaire, chaque échec déclenchait une
    restauration de la base vivante (environ 320 par jour en production, voir la partie 28 du document d'audit)."""
    cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table_name,))
    if cursor.fetchone() is None:
        logger.info(f"  [SKIP] Index {index_name} : table {table_name} absente de cette base")
        return False
    cursor.execute(f'PRAGMA table_info("{table_name}")')
    if column_name not in [row[1] for row in cursor.fetchall()]:
        logger.info(f"  [SKIP] Index {index_name} : colonne {table_name}.{column_name} absente")
        return False
    cursor.execute(f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name}({column_name})")
    logger.info(f"  ➕ Index créé: {index_name}")
    return True


def migrate_geopol_003_add_performance_indices(conn, cursor):
    """
    Migration 003 pour geopol.db
    Ajoute les indexes manquants pour optimiser les performances des requêtes (uniquement sur les tables présentes)
    """
    for index_name, table_name, column_name in GEOPOL_003_INDICES:
        create_index_if_possible(cursor, index_name, table_name, column_name)

    conn.commit()


# ============================================================================
# ENREGISTREMENT DES MIGRATIONS
# ============================================================================

def register_all_migrations(manager: MigrationManager):
    """
    Enregistre toutes les migrations dans le MigrationManager

    Args:
        manager: Instance de MigrationManager
    """
    logger.info("Enregistrement de toutes les migrations...")

    # Migrations pour rss_analyzer.db
    manager.register_migration(
        name="01_add_bayesian_columns",
        database="rss_analyzer.db",
        description="Ajoute les colonnes bayésiennes à la table articles",
        migration_func=migrate_rss_001_add_bayesian_columns
    )

    manager.register_migration(
        name="02_create_corroboration_table",
        database="rss_analyzer.db",
        description="Crée la table article_corroborations",
        migration_func=migrate_rss_002_create_corroboration_table,
        dependencies=["01_add_bayesian_columns"]
    )

    manager.register_migration(
        name="03_add_indices",
        database="rss_analyzer.db",
        description="Ajoute des index de performance",
        migration_func=migrate_rss_003_add_performance_indices,
        dependencies=["02_create_corroboration_table"]
    )

    manager.register_migration(
        name="04_add_batch_analysis_columns",
        database="rss_analyzer.db",
        description="Ajoute colonnes pour analyse batch harmonisée",
        migration_func=migrate_rss_004_add_batch_analysis_columns
    )

    manager.register_migration(
        name="05_add_social_propagation_columns",
        database="rss_analyzer.db",
        description="Ajoute colonnes à social_propagation",
        migration_func=migrate_rss_005_add_social_propagation_columns
    )

    # Migrations pour geopol.db
    manager.register_migration(
        name="01_create_base_tables",
        database="geopol.db",
        description="Crée les tables de base pour données économiques",
        migration_func=migrate_geopol_001_create_base_tables
    )

    manager.register_migration(
        name="02_add_cache_metrics",
        database="geopol.db",
        description="Ajoute tables de métriques de cache",
        migration_func=migrate_geopol_002_add_cache_metrics,
        dependencies=["01_create_base_tables"]
    )

    manager.register_migration(
        name="03_add_performance_indices",
        database="geopol.db",
        description="Ajoute les indexes manquants pour optimiser les performances",
        migration_func=migrate_geopol_003_add_performance_indices,
        dependencies=["02_add_cache_metrics"]
    )

    logger.info(f"✓ {len(manager.migrations)} databases avec migrations enregistrées")

    # Afficher le résumé
    for db_name, migrations in manager.migrations.items():
        logger.info(f"  - {db_name}: {len(migrations)} migrations")
