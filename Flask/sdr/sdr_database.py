"""
Flask/sdr/sdr_database.py
Gestionnaire de base de données dédiée pour le module SDR (Software Defined Radio)

Ce module gère exclusivement les tables liées à la radio logicielle :
- Flux SDR et RTL-SDR
- Activité et monitoring
- Signaux et émissions
- Détection d'indicateurs faibles
"""

import sqlite3
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


class SDRDatabaseManager:
    """Gestionnaire de base de données dédiée pour le module SDR"""

    def __init__(self, db_path: Optional[str] = None):
        """
        Initialise le gestionnaire de base de données SDR

        Args:
            db_path: Chemin vers la base de données. Si None, utilise instance/sdr.db
        """
        if db_path is None:
            # Déterminer le chemin automatiquement
            current_dir = Path(__file__).parent
            project_root = current_dir.parent.parent
            instance_dir = project_root / 'instance'
            instance_dir.mkdir(exist_ok=True)
            db_path = str(instance_dir / 'sdr.db')

        self.db_path = db_path
        logger.info(f"[SDR-DB] Base de données SDR: {db_path}")
        self._init_sdr_database()

    def get_connection(self) -> sqlite3.Connection:
        """Retourne une connexion à la base de données SDR"""
        from Flask.database import get_optimized_connection
        return get_optimized_connection(self.db_path)

    def _init_sdr_database(self):
        """Initialise toutes les tables du module SDR"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # ========================================================================
            # TABLES SDR PRINCIPALES
            # ========================================================================

            # Table des flux SDR (RTL-SDR et autres)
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

            # Table d'activité quotidienne des flux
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

            # Table des émissions détectées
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

            # ========================================================================
            # TABLES WebSDR / OpenWebRX
            # ========================================================================

            # Table des serveurs WebSDR/OpenWebRX (utilisée par websdr_checker.py)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS websdr_servers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    location TEXT,
                    country TEXT,
                    latitude REAL,
                    longitude REAL,
                    status TEXT DEFAULT 'unknown',
                    last_seen TIMESTAMP,
                    response_time REAL,
                    freq_range TEXT,
                    sdr_type TEXT DEFAULT 'websdr',
                    freq_min_khz REAL DEFAULT 0,
                    freq_max_khz REAL DEFAULT 30000,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # ========================================================================
            # TABLES KiwiSDR
            # ========================================================================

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

            # ========================================================================
            # TABLES INDICATEURS FAIBLES
            # ========================================================================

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

            # ========================================================================
            # INDEXES DE PERFORMANCE
            # ========================================================================

            # Indexes pour sdr_streams
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_streams_active ON sdr_streams(active)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_streams_frequency ON sdr_streams(frequency_khz)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_streams_type ON sdr_streams(type)")

            # Indexes pour sdr_daily_activity
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_activity_stream ON sdr_daily_activity(stream_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_activity_date ON sdr_daily_activity(date)")

            # Indexes pour sdr_emissions
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_emissions_frequency ON sdr_emissions(frequency)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_emissions_timestamp ON sdr_emissions(timestamp)")

            # Indexes pour sdr_spectrum_analysis
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_spectrum_frequency ON sdr_spectrum_analysis(frequency_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_spectrum_timestamp ON sdr_spectrum_analysis(timestamp)")

            # Indexes pour sdr_stream_activity
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_activity_stream_realtime ON sdr_stream_activity(stream_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sdr_activity_status ON sdr_stream_activity(status)")

            # Indexes pour websdr_servers
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_websdr_servers_status ON websdr_servers(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_websdr_servers_last_seen ON websdr_servers(last_seen)")

            # Indexes pour kiwisdr_servers
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_servers_status ON kiwisdr_servers(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_servers_last_seen ON kiwisdr_servers(last_seen)")

            # Indexes pour kiwisdr_monitored_frequencies
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_freq_active ON kiwisdr_monitored_frequencies(active)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_freq_khz ON kiwisdr_monitored_frequencies(frequency_khz)")

            # Indexes pour kiwisdr_frequency_activity
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_activity_freq ON kiwisdr_frequency_activity(frequency_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_activity_date ON kiwisdr_frequency_activity(date)")

            # Indexes pour kiwisdr_server_snapshots
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_kiwisdr_snapshot_timestamp ON kiwisdr_server_snapshots(timestamp)")

            # Indexes pour weak_indicators_monitoring
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_weak_monitoring_frequency ON weak_indicators_monitoring(frequency_khz)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_weak_monitoring_timestamp ON weak_indicators_monitoring(timestamp)")

            # Indexes pour weak_indicators_patterns
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_weak_patterns_frequency ON weak_indicators_patterns(frequency_khz)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_weak_patterns_confidence ON weak_indicators_patterns(confidence)")

            conn.commit()
            logger.info("[OK] Toutes les tables et indexes SDR ont été créés avec succès")

        except Exception as e:
            logger.error(f"[ERROR] Erreur lors de l'initialisation SDR: {e}")
            conn.rollback()
            raise

        finally:
            conn.close()

    def get_tables_list(self) -> List[str]:
        """Retourne la liste des tables SDR"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()
        return tables

    def get_indexes_list(self) -> Dict[str, List[str]]:
        """Retourne les indexes par table"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT t.name, i.name
            FROM sqlite_master t
            LEFT JOIN sqlite_master i ON i.type='index' AND i.tbl_name = t.name
            WHERE t.type='table' AND t.name NOT LIKE 'sqlite_%'
            ORDER BY t.name, i.name
        """)

        indexes_by_table = {}
        for table, index in cursor.fetchall():
            if table not in indexes_by_table:
                indexes_by_table[table] = []
            if index:
                indexes_by_table[table].append(index)

        conn.close()
        return indexes_by_table

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques de la base SDR"""
        conn = self.get_connection()
        cursor = conn.cursor()

        stats = {}

        # Compter les enregistrements par table
        tables = self.get_tables_list()
        for table in tables:
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                count = cursor.fetchone()[0]
                stats[table] = count
            except:
                stats[table] = "N/A"

        # Statistiques spécifiques
        try:
            cursor.execute("SELECT COUNT(*) FROM sdr_streams WHERE active = 1")
            stats['active_streams'] = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM weak_indicators_monitoring")
            stats['weak_indicators'] = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM sdr_emissions")
            stats['emissions'] = cursor.fetchone()[0]
        except:
            pass

        conn.close()
        return stats


def create_sdr_database_manager(db_path: Optional[str] = None) -> SDRDatabaseManager:
    """Factory function pour créer un SDRDatabaseManager"""
    return SDRDatabaseManager(db_path)


if __name__ == "__main__":
    # Test de création
    print("="*60)
    print("CRÉATION DE LA BASE DE DONNÉES SDR DÉDIÉE")
    print("="*60)

    manager = create_sdr_database_manager()

    print(f"\n[OK] Base créée: {manager.db_path}")
    print(f"\n[OK] Tables créées:")
    for table in manager.get_tables_list():
        print(f"  - {table}")

    print(f"\n[OK] Statistiques:")
    stats = manager.get_stats()
    for table, count in stats.items():
        print(f"  - {table}: {count}")

    print("\n🎉 Base de données SDR prête!")