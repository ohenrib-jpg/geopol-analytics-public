"""
Flask/sdr/init_sdr.py
Initialisation de la base de données SDR dédiée
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def init_sdr_database():
    """
    Initialise ou réinitialise la base de données SDR dédiée

    Returns:
        True si succès, False sinon
    """
    from Flask.sdr.sdr_database import create_sdr_database_manager
    from Flask.init.database_migrations import create_migration_manager
    from Flask.sdr.migrations_catalog import register_all_sdr_migrations
    from Flask.database_paths import get_instance_dir

    logger.info("[SDR-DB] Initialisation de la base de données SDR dédiée...")

    try:
        # 1. Créer le gestionnaire de base de données SDR
        sdr_db_manager = create_sdr_database_manager()

        logger.info(f"[SDR-DB] Base créée: {sdr_db_manager.db_path}")

        # 2. Créer le gestionnaire de migrations pour sdr.db
        instance_dir = str(get_instance_dir())
        migration_manager = create_migration_manager(instance_dir=instance_dir)

        # 3. Enregistrer les migrations SDR
        register_all_sdr_migrations(migration_manager)

        # 4. Exécuter les migrations
        success = migration_manager.run_migrations_for_database('sdr.db')

        if success:
            logger.info("[SDR-DB] ✅ Toutes les migrations SDR appliquées avec succès")

            # 5. Vérifier le statut
            status = migration_manager.get_migration_status('sdr.db')
            logger.info(f"[SDR-DB] Statut: {status}")

            # 6. Afficher les statistiques
            stats = sdr_db_manager.get_stats()
            logger.info("[SDR-DB] Statistiques de la base:")
            for table, count in stats.items():
                logger.info(f"[SDR-DB]   - {table}: {count}")

            return True
        else:
            logger.error("[SDR-DB] ❌ Échec de l'application des migrations SDR")
            return False

    except Exception as e:
        logger.error(f"[SDR-DB] ❌ Erreur lors de l'initialisation: {e}")
        import traceback
        traceback.print_exc()
        return False


def get_sdr_database_status():
    """
    Retourne le statut de la base de données SDR

    Returns:
        Dictionnaire avec le statut
    """
    from Flask.init.database_migrations import create_migration_manager
    from Flask.sdr.migrations_catalog import register_all_sdr_migrations
    from Flask.database_paths import get_instance_dir

    try:
        migration_manager = create_migration_manager(instance_dir=str(get_instance_dir()))
        register_all_sdr_migrations(migration_manager)

        status = migration_manager.get_migration_status('sdr.db')

        return {
            'exists': status.get('exists', False),
            'migrations_registered': status.get('migrations_registered', 0),
            'migrations_applied': status.get('migrations_applied', 0),
            'migrations_pending': status.get('migrations_pending', 0),
            'error': status.get('error', None)
        }

    except Exception as e:
        return {
            'exists': False,
            'migrations_registered': 0,
            'migrations_applied': 0,
            'migrations_pending': 0,
            'error': str(e)
        }


if __name__ == "__main__":
    print("="*60)
    print("INITIALISATION DE LA BASE DE DONNÉES SDR DÉDIÉE")
    print("="*60)

    success = init_sdr_database()

    if success:
        print("\n[OK] Base de données SDR initialisée avec succès")
        print("[INFO] Utilisez cette base pour:")
        print("  - Les flux SDR et RTL-SDR")
        print("  - L'activité et le monitoring")
        print("  - Les indicateurs faibles")
        print("  - Les signaux et émissions")
    else:
        print("\n[ERROR] Échec de l'initialisation")
