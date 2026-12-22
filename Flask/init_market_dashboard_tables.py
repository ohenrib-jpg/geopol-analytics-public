"""
Initialisation des tables pour le Dashboard Marchés 3 Zones
"""

import sqlite3
import os
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def init_market_dashboard_tables(db_path='rss_analyzer.db'):
    """Initialise les tables du dashboard marchés"""

    logger.info("=" * 70)
    logger.info("INITIALISATION TABLES DASHBOARD MARCHES 3 ZONES")
    logger.info("=" * 70)

    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Lire le fichier SQL
        migration_file = os.path.join(
            os.path.dirname(__file__),
            'migrations',
            'create_market_dashboard_tables.sql'
        )

        with open(migration_file, 'r', encoding='utf-8') as f:
            sql_script = f.read()

        # Exécuter le script
        cursor.executescript(sql_script)
        conn.commit()

        # Vérifier les tables créées
        cursor.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name LIKE '%market%'
            ORDER BY name
        """)

        tables = cursor.fetchall()

        logger.info("\nTables creees:")
        for table in tables:
            cursor.execute(f"SELECT COUNT(*) FROM {table[0]}")
            count = cursor.fetchone()[0]
            logger.info(f"  - {table[0]}: {count} enregistrements")

        conn.close()

        logger.info("\nMigration terminee avec succes!")
        logger.info("=" * 70)

        return True

    except Exception as e:
        logger.error(f"Erreur initialisation tables: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == '__main__':
    init_market_dashboard_tables()
