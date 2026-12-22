"""
Flask/sdr/migrations_catalog.py
Catalogue des migrations pour la base de données SDR
"""

import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)


def migrate_sdr_001_create_base_tables(conn, cursor):
    """
    Migration 001 pour sdr.db
    Crée les tables de base pour les données SDR
    """
    # Table des flux SDR
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sdr_streams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            frequency_khz INTEGER NOT NULL,
            type TEXT DEFAULT 'rtlsdr',
            description TEXT,
            active BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    logger.info("  ➕ Table sdr_streams créée")

    # Table d'activité quotidienne
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sdr_daily_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stream_id INTEGER NOT NULL,
            date DATE NOT NULL,
            activity_count INTEGER DEFAULT 0,
            observation_duration INTEGER DEFAULT 0,
            FOREIGN KEY(stream_id) REFERENCES sdr_streams(id),
            UNIQUE(stream_id, date)
        )
    """)
    logger.info("  ➕ Table sdr_daily_activity créée")

    # Table des émissions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sdr_emissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency INTEGER NOT NULL,
            strength REAL NOT NULL,
            bandwidth INTEGER,
            type TEXT,
            server TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            analysis TEXT
        )
    """)
    logger.info("  ➕ Table sdr_emissions créée")

    # Table d'analyse de spectre
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sdr_spectrum_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency_id INTEGER NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            total_peaks INTEGER NOT NULL,
            significant_emissions INTEGER NOT NULL,
            peaks_data TEXT,
            analysis_parameters TEXT,
            server_used TEXT
        )
    """)
    logger.info("  ➕ Table sdr_spectrum_analysis créée")

    # Table d'activité des flux en temps réel
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sdr_stream_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stream_id INTEGER NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'online',
            users_online INTEGER DEFAULT 0,
            signal_strength REAL DEFAULT 0.0,
            FOREIGN KEY(stream_id) REFERENCES sdr_streams(id)
        )
    """)
    logger.info("  ➕ Table sdr_stream_activity créée")

    conn.commit()


def migrate_sdr_002_create_kiwisdr_tables(conn, cursor):
    """
    Migration 002 pour sdr.db
    Crée les tables KiwiSDR
    """
    # Table des serveurs KiwiSDR
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kiwisdr_servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            location TEXT,
            users INTEGER DEFAULT 0,
            users_max INTEGER DEFAULT 4,
            status TEXT DEFAULT 'online',
            last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    logger.info("  ➕ Table kiwisdr_servers créée")

    # Table des fréquences surveillées par KiwiSDR
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kiwisdr_monitored_frequencies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency_khz INTEGER NOT NULL,
            name TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            active BOOLEAN DEFAULT 1,
            category TEXT
        )
    """)
    logger.info("  ➕ Table kiwisdr_monitored_frequencies créée")

    # Table d'activité par fréquence KiwiSDR
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kiwisdr_frequency_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency_id INTEGER NOT NULL,
            date DATE NOT NULL,
            emission_count INTEGER DEFAULT 0,
            observation_duration INTEGER DEFAULT 0,
            notes TEXT,
            observer TEXT,
            FOREIGN KEY(frequency_id) REFERENCES kiwisdr_monitored_frequencies(id)
        )
    """)
    logger.info("  ➕ Table kiwisdr_frequency_activity créée")

    # Table des snapshots serveurs KiwiSDR
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kiwisdr_server_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            total_servers INTEGER NOT NULL,
            online_servers INTEGER NOT NULL,
            full_servers INTEGER NOT NULL,
            snapshot_data TEXT
        )
    """)
    logger.info("  ➕ Table kiwisdr_server_snapshots créée")

    conn.commit()


def migrate_sdr_003_create_weak_indicators_tables(conn, cursor):
    """
    Migration 003 pour sdr.db
    Crée les tables d'indicateurs faibles
    """
    # Table de monitoring des indicateurs faibles
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS weak_indicators_monitoring (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency_khz INTEGER NOT NULL,
            emissions_count INTEGER DEFAULT 0,
            activity_level TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            analysis_data TEXT
        )
    """)
    logger.info("  ➕ Table weak_indicators_monitoring créée")

    # Table des patterns détectés dans les indicateurs faibles
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS weak_indicators_patterns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            frequency_khz INTEGER NOT NULL,
            pattern_type TEXT,
            confidence REAL,
            detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            details TEXT
        )
    """)
    logger.info("  ➕ Table weak_indicators_patterns créée")

    conn.commit()


def migrate_sdr_004_add_performance_indices(conn, cursor):
    """
    Migration 004 pour sdr.db
    Ajoute les indexes de performance
    """
    # Indexes pour sdr_streams
    indices = [
        ("idx_sdr_streams_active", "sdr_streams", "active"),
        ("idx_sdr_streams_frequency", "sdr_streams", "frequency_khz"),
        ("idx_sdr_streams_type", "sdr_streams", "type"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour sdr_daily_activity
    indices = [
        ("idx_sdr_activity_stream", "sdr_daily_activity", "stream_id"),
        ("idx_sdr_activity_date", "sdr_daily_activity", "date"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour sdr_emissions
    indices = [
        ("idx_sdr_emissions_frequency", "sdr_emissions", "frequency"),
        ("idx_sdr_emissions_timestamp", "sdr_emissions", "timestamp"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour sdr_spectrum_analysis
    indices = [
        ("idx_sdr_spectrum_frequency", "sdr_spectrum_analysis", "frequency_id"),
        ("idx_sdr_spectrum_timestamp", "sdr_spectrum_analysis", "timestamp"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour sdr_stream_activity
    indices = [
        ("idx_sdr_activity_stream_realtime", "sdr_stream_activity", "stream_id"),
        ("idx_sdr_activity_status", "sdr_stream_activity", "status"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour kiwisdr_servers
    indices = [
        ("idx_kiwisdr_servers_status", "kiwisdr_servers", "status"),
        ("idx_kiwisdr_servers_last_seen", "kiwisdr_servers", "last_seen"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour kiwisdr_monitored_frequencies
    indices = [
        ("idx_kiwisdr_freq_active", "kiwisdr_monitored_frequencies", "active"),
        ("idx_kiwisdr_freq_khz", "kiwisdr_monitored_frequencies", "frequency_khz"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour kiwisdr_frequency_activity
    indices = [
        ("idx_kiwisdr_activity_freq", "kiwisdr_frequency_activity", "frequency_id"),
        ("idx_kiwisdr_activity_date", "kiwisdr_frequency_activity", "date"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour kiwisdr_server_snapshots
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_kiwisdr_snapshot_timestamp
        ON kiwisdr_server_snapshots(timestamp)
    """)
    logger.info("  ➕ Index créé: idx_kiwisdr_snapshot_timestamp")

    # Indexes pour weak_indicators_monitoring
    indices = [
        ("idx_weak_monitoring_frequency", "weak_indicators_monitoring", "frequency_khz"),
        ("idx_weak_monitoring_timestamp", "weak_indicators_monitoring", "timestamp"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    # Indexes pour weak_indicators_patterns
    indices = [
        ("idx_weak_patterns_frequency", "weak_indicators_patterns", "frequency_khz"),
        ("idx_weak_patterns_confidence", "weak_indicators_patterns", "confidence"),
    ]

    for idx_name, table_name, column_name in indices:
        cursor.execute(f"""
            CREATE INDEX IF NOT EXISTS {idx_name}
            ON {table_name}({column_name})
        """)
        logger.info(f"  ➕ Index créé: {idx_name}")

    conn.commit()


def migrate_sdr_005_add_initial_data(conn, cursor):
    """
    Migration 005 pour sdr.db
    Ajoute les données initiales (flux SDR par défaut)
    """
    from datetime import datetime, timedelta
    import random

    # Flux RTL-SDR par défaut
    rtlsdr_streams = [
        ('RTL-SDR HF General', 'rtl://local', 14300, 'Surveillance générale bande HF'),
        ('RTL-SDR Maritime', 'rtl://local', 2182, 'Fréquence maritime de détresse'),
        ('RTL-SDR Aviation', 'rtl://local', 121500, 'Fréquence urgence aviation 121.5 MHz'),
        ('RTL-SDR Military', 'rtl://local', 6998, 'Communications militaires'),
        ('RTL-SDR Diplomatic', 'rtl://local', 8992, 'Communications gouvernementales'),
        ('RTL-SDR UVB-76', 'rtl://local', 4625, 'Station mystérieuse russe')
    ]

    cursor.execute("SELECT COUNT(*) FROM sdr_streams")
    count = cursor.fetchone()[0]

    if count == 0:
        for stream in rtlsdr_streams:
            cursor.execute("""
                INSERT INTO sdr_streams (name, url, frequency_khz, description)
                VALUES (?, ?, ?, ?)
            """, stream)
        logger.info(f"  ➕ {len(rtlsdr_streams)} flux SDR par défaut ajoutés")

    # Données d'activité d'exemple
    cursor.execute("SELECT id FROM sdr_streams")
    stream_ids = [row[0] for row in cursor.fetchall()]

    if stream_ids:
        # Données des 30 derniers jours
        for i in range(30):
            date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')

            for stream_id in stream_ids:
                # Activité aléatoire mais réaliste
                activity = random.randint(0, 100)
                duration = random.randint(300, 7200)  # 5min à 2h

                if activity > 0:  # Seulement si activité détectée
                    cursor.execute("""
                        INSERT INTO sdr_daily_activity
                        (stream_id, date, activity_count, observation_duration)
                        VALUES (?, ?, ?, ?)
                    """, (stream_id, date, activity, duration))

        logger.info("  ➕ Données d'activité générées (30 jours)")

    conn.commit()


def register_all_sdr_migrations(manager):
    """
    Enregistre toutes les migrations SDR dans le MigrationManager

    Args:
        manager: Instance de MigrationManager
    """
    logger.info("Enregistrement de toutes les migrations SDR...")

    # Migrations pour sdr.db
    manager.register_migration(
        name="01_create_base_tables",
        database="sdr.db",
        description="Crée les tables de base pour données SDR",
        migration_func=migrate_sdr_001_create_base_tables
    )

    manager.register_migration(
        name="02_create_kiwisdr_tables",
        database="sdr.db",
        description="Crée les tables KiwiSDR",
        migration_func=migrate_sdr_002_create_kiwisdr_tables,
        dependencies=["01_create_base_tables"]
    )

    manager.register_migration(
        name="03_create_weak_indicators_tables",
        database="sdr.db",
        description="Crée les tables d'indicateurs faibles",
        migration_func=migrate_sdr_003_create_weak_indicators_tables,
        dependencies=["02_create_kiwisdr_tables"]
    )

    manager.register_migration(
        name="04_add_performance_indices",
        database="sdr.db",
        description="Ajoute les indexes de performance",
        migration_func=migrate_sdr_004_add_performance_indices,
        dependencies=["03_create_weak_indicators_tables"]
    )

    manager.register_migration(
        name="05_add_initial_data",
        database="sdr.db",
        description="Ajoute les données initiales (flux SDR par défaut)",
        migration_func=migrate_sdr_005_add_initial_data,
        dependencies=["04_add_performance_indices"]
    )

    logger.info(f"✓ {len(manager.migrations.get('sdr.db', []))} migrations SDR enregistrées")
