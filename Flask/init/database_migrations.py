"""
Flask/init/database_migrations.py
Gestionnaire unifié de migrations pour toutes les bases de données

Ce module fournit un MigrationManager qui :
- Gère plusieurs databases (rss_analyzer.db, geopol.db, etc.)
- Ne touche PAS à une base dont toutes les migrations sont déjà appliquées (lecture seule : ni copie, ni verrou)
- Avant de migrer : copie de sécurité par l'API de sauvegarde de SQLite (cohérente, WAL compris)
- Exécute chaque migration dans une transaction (BEGIN IMMEDIATE) : un échec l'annule, sans toucher au fichier
- N'écrase JAMAIS la base vivante avec une copie (voir ci-dessous) ; restauration manuelle : restore_backup()
- Verrou exclusif entre processus : deux workers ne migrent pas la même base en même temps
- Track les migrations appliquées par database
- Supporte l'exécution sécurisée avec checksums

Historique : jusqu'au 8 octobre 2026, ce gestionnaire copiait le fichier de la base vivante avec shutil.copy2 à CHAQUE
initialisation (une copie de fichier ignore le journal WAL et peut être prise en pleine écriture), puis, au moindre échec,
recopiait cette copie PAR-DESSUS la base vivante pendant que d'autres processus y travaillaient. Environ 320 restaurations
par jour ont été constatées en production, et les bases rss_analyzer.db et geopol.db, seules concernées, ont été abîmées
à plusieurs reprises (fichiers tronqués : en-tête valide, pages manquantes). Voir la partie 28 de
Flask/modules/cartographie/AUDIT_CARTE_2026-10.md.
"""

import sqlite3
import logging
import hashlib
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Callable, Optional, Tuple
from datetime import datetime
from dataclasses import dataclass

try:
    import fcntl
except ImportError:                       # Windows (poste de développement) : pas de verrou entre processus
    fcntl = None

logger = logging.getLogger(__name__)

SQLITE_TIMEOUT_SECONDS = 60      # attente d'un verrou SQLite tenu par un autre processus
LOCK_TIMEOUT_SECONDS = 120       # attente du verrou de migration d'une base


@dataclass
class MigrationInfo:
    """Information sur une migration"""
    name: str
    description: str
    database: str  # Nom de la database cible
    migration_func: Callable
    checksum: Optional[str] = None  # SHA256 du contenu de la migration
    dependencies: List[str] = None  # Liste des migrations dont celle-ci dépend

    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = []


class MigrationManager:
    """
    Gestionnaire unifié de migrations pour toutes les databases

    Usage:
        manager = MigrationManager(instance_dir="instance")
        manager.register_migration(
            name="001_add_column_foo",
            database="rss_analyzer.db",
            description="Ajoute la colonne foo à la table articles",
            migration_func=my_migration_function
        )
        manager.run_all_migrations()
    """

    def __init__(self, instance_dir: str = "instance"):
        self.instance_dir = Path(instance_dir)
        self.migrations: Dict[str, List[MigrationInfo]] = {}  # Par database
        self.backup_dir = self.instance_dir / "migration_backups"
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def register_migration(
        self,
        name: str,
        database: str,
        description: str,
        migration_func: Callable,
        dependencies: List[str] = None
    ):
        """
        Enregistre une migration

        Args:
            name: Nom unique de la migration (ex: "001_add_bayesian_columns")
            database: Nom du fichier database (ex: "rss_analyzer.db")
            description: Description de la migration
            migration_func: Fonction qui effectue la migration (reçoit conn, cursor)
            dependencies: Liste des noms de migrations dont celle-ci dépend
        """
        if database not in self.migrations:
            self.migrations[database] = []

        # Calculer le checksum de la fonction
        checksum = self._compute_migration_checksum(migration_func)

        migration = MigrationInfo(
            name=name,
            description=description,
            database=database,
            migration_func=migration_func,
            checksum=checksum,
            dependencies=dependencies or []
        )

        self.migrations[database].append(migration)
        logger.debug(f"Migration enregistrée: {name} pour {database}")

    def _compute_migration_checksum(self, func: Callable) -> str:
        """Calcule le checksum SHA256 d'une fonction de migration"""
        try:
            import inspect
            source = inspect.getsource(func)
            return hashlib.sha256(source.encode()).hexdigest()
        except Exception as e:
            logger.warning(f"Impossible de calculer checksum: {e}")
            return None

    def _get_db_path(self, database: str) -> Path:
        """Retourne le chemin complet vers une database"""
        return self.instance_dir / database

    MAX_BACKUPS_PER_DB = 3  # Garder seulement les 3 derniers backups par base

    @staticmethod
    def _open_readonly(path: Path) -> sqlite3.Connection:
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=SQLITE_TIMEOUT_SECONDS)

    def _pending_migrations(self, database: str) -> List[MigrationInfo]:
        """Migrations pas encore appliquées, par une lecture seule (aucune écriture, aucune copie).

        Lève sqlite3.Error si la base est illisible : l'appelant ne doit alors RIEN faire de plus."""
        migrations = self.migrations.get(database, [])
        db_path = self._get_db_path(database)
        if not db_path.exists():
            return list(migrations)
        conn = self._open_readonly(db_path)
        try:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'migrations'").fetchone()
            if has_table is None:
                return list(migrations)
            applied = {row[0] for row in conn.execute("SELECT name FROM migrations")}
        finally:
            conn.close()
        return [m for m in migrations if m.name not in applied]

    @contextmanager
    def _migration_lock(self, database: str):
        """Verrou exclusif entre processus pour les migrations d'une base (fichier .migrations-<base>.lock, jamais supprimé).

        Si le verrou est indisponible (plateforme sans fcntl, fichier inaccessible), on continue sans lui : le verrou protège
        d'une course entre workers, il ne doit jamais empêcher l'application de démarrer. Seule l'attente dépassée lève TimeoutError."""
        handle = None
        if fcntl is not None:
            try:
                handle = open(self.instance_dir / f".migrations-{database}.lock", "a+")
            except OSError as e:
                logger.warning(f"Verrou de migration indisponible pour {database} ({e}) : migrations sans verrou")
        if handle is None:
            yield
            return
        with handle:
            deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except (BlockingIOError, PermissionError):             # verrou tenu par un autre processus
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"migrations de {database} déjà en cours dans un autre processus depuis plus de {LOCK_TIMEOUT_SECONDS} s")
                    time.sleep(0.2)
                except OSError as e:
                    logger.warning(f"Verrou de migration inutilisable pour {database} ({e}) : migrations sans verrou")
                    yield
                    return
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _create_backup(self, database: str) -> Optional[Path]:
        """Copie de sécurité avant migration, par l'API de sauvegarde de SQLite (rotation: max 3 par base).

        Une simple copie de fichier ignorerait le journal WAL et pourrait être prise en pleine écriture : elle ne serait pas
        une base valide. L'API produit une copie cohérente sans bloquer les écrivains. Jamais bloquant : sans copie, on migre quand même."""
        db_path = self._get_db_path(database)

        if not db_path.exists():
            logger.warning(f"Database {database} n'existe pas encore, pas de backup")
            return None

        self._rotate_backups(database)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.backup_dir / f"{database}.backup_{timestamp}"

        try:
            source = self._open_readonly(db_path)
            try:
                destination = sqlite3.connect(str(backup_path))
                try:
                    source.backup(destination)
                finally:
                    destination.close()
            finally:
                source.close()
            logger.info(f"Backup créé: {backup_path}")
            return backup_path
        except (sqlite3.Error, OSError) as e:
            try:
                backup_path.unlink()
            except OSError:
                pass
            logger.warning(f"Backup impossible pour {database} : {e} — migrations sans backup")
            return None

    def _rotate_backups(self, database: str):
        """Supprime les anciens backups, ne garde que les MAX_BACKUPS_PER_DB - 1 plus récents (le nom porte l'horodatage)"""
        try:
            existing = sorted(self.backup_dir.glob(f"{database}.backup_*"), key=lambda p: p.name)
            to_delete = existing[:-(self.MAX_BACKUPS_PER_DB - 1)] if len(existing) >= self.MAX_BACKUPS_PER_DB else []
            for old_backup in to_delete:
                old_backup.unlink()
                logger.debug(f"Ancien backup supprimé: {old_backup.name}")
        except Exception as e:
            logger.warning(f"Rotation backups {database}: {e}")

    def restore_backup(self, database: str, backup_path) -> bool:
        """Restauration MANUELLE, jamais appelée automatiquement.

        Le contenu de la copie est écrit DANS la base par l'API de sauvegarde de SQLite (verrouillage correct, les autres
        connexions voient le nouveau contenu) ; le fichier de la base n'est jamais remplacé ni tronqué par une copie de fichier.
        Les écritures faites dans la base depuis la copie sont perdues : à réserver à une base réellement endommagée."""
        backup_path = Path(backup_path)
        if not backup_path.exists():
            logger.error(f"Backup introuvable: {backup_path}")
            return False
        try:
            source = self._open_readonly(backup_path)
            try:
                target = sqlite3.connect(str(self._get_db_path(database)), timeout=SQLITE_TIMEOUT_SECONDS)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
            logger.info(f"Base {database} restaurée depuis {backup_path}")
            return True
        except sqlite3.Error as e:
            logger.error(f"Erreur restauration backup: {e}")
            return False

    def _init_migrations_table(self, conn: sqlite3.Connection):
        """Initialise la table de tracking des migrations"""
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS migrations (
                name TEXT PRIMARY KEY,
                checksum TEXT,
                applied_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                description TEXT
            )
        """)
        conn.commit()

    def _is_migration_applied(self, conn: sqlite3.Connection, migration_name: str) -> bool:
        """Vérifie si une migration a déjà été appliquée"""
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM migrations WHERE name = ?",
            (migration_name,)
        )
        return cursor.fetchone() is not None

    def _mark_migration_complete(
        self,
        conn: sqlite3.Connection,
        migration: MigrationInfo
    ):
        """Marque une migration comme complétée"""
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO migrations (name, checksum, description)
            VALUES (?, ?, ?)
            """,
            (migration.name, migration.checksum, migration.description)
        )
        conn.commit()

    def _check_dependencies(
        self,
        conn: sqlite3.Connection,
        migration: MigrationInfo
    ) -> Tuple[bool, List[str]]:
        """
        Vérifie que toutes les dépendances d'une migration sont satisfaites

        Returns:
            (dependencies_met, missing_migrations)
        """
        if not migration.dependencies:
            return True, []

        cursor = conn.cursor()
        missing = []

        for dep_name in migration.dependencies:
            cursor.execute(
                "SELECT name FROM migrations WHERE name = ?",
                (dep_name,)
            )
            if cursor.fetchone() is None:
                missing.append(dep_name)

        return len(missing) == 0, missing

    def run_migrations_for_database(self, database: str) -> bool:
        """
        Exécute les migrations en attente pour une database spécifique

        Rien n'est copié ni écrit si toutes les migrations sont déjà appliquées. Sinon : verrou entre processus, copie de
        sécurité par l'API de SQLite, puis chaque migration dans sa transaction. En cas d'échec la transaction est annulée ;
        la base vivante n'est JAMAIS remplacée par une copie de fichier.

        Returns:
            True si toutes les migrations ont réussi (ou s'il n'y en avait aucune à faire), False sinon
        """
        if database not in self.migrations:
            logger.debug(f"Aucune migration enregistrée pour {database}")
            return True

        try:
            if not self._pending_migrations(database):
                logger.debug(f"Migrations de {database} : rien à faire")
                return True
        except sqlite3.Error as e:
            logger.error(f"ERREUR de lecture de l'état des migrations de {database}: {e} — base laissée telle quelle")
            return False

        try:
            with self._migration_lock(database):
                return self._apply_pending(database)
        except TimeoutError as e:
            logger.error(f"Migrations de {database} abandonnées : {e}")
            return False

    def _apply_pending(self, database: str) -> bool:
        db_path = self._get_db_path(database)

        try:
            pending = self._pending_migrations(database)     # relu sous verrou : un autre processus a pu migrer entre-temps
        except sqlite3.Error as e:
            logger.error(f"ERREUR de lecture de l'état des migrations de {database}: {e} — base laissée telle quelle")
            return False
        if not pending:
            return True

        logger.info(f"\n{'='*80}")
        logger.info(f"MIGRATIONS POUR: {database}")
        logger.info(f"{'='*80}")

        backup_path = self._create_backup(database)
        conn = None

        try:
            conn = sqlite3.connect(db_path, timeout=SQLITE_TIMEOUT_SECONDS, isolation_level=None)
            conn.execute(f"PRAGMA busy_timeout={SQLITE_TIMEOUT_SECONDS * 1000}")

            # Initialiser la table de tracking
            self._init_migrations_table(conn)

            applied_count = 0
            skipped_count = len(self.migrations[database]) - len(pending)

            for migration in pending:
                # Vérifier les dépendances
                deps_ok, missing = self._check_dependencies(conn, migration)
                if not deps_ok:
                    logger.error(
                        f"[ERROR] {migration.name} - Dépendances manquantes: {missing}"
                    )
                    raise Exception(
                        f"Migration {migration.name} nécessite: {', '.join(missing)}"
                    )

                # Exécuter la migration dans sa transaction (le DDL de SQLite est transactionnel)
                logger.info(f"[RUN] {migration.name}: {migration.description}")
                conn.execute("BEGIN IMMEDIATE")
                try:
                    migration.migration_func(conn, conn.cursor())
                    self._mark_migration_complete(conn, migration)
                    logger.info(f"[OK] {migration.name} terminée")
                    applied_count += 1

                except Exception as e:
                    logger.error(f"[ERROR] {migration.name} a échoué: {e}")
                    if conn.in_transaction:
                        conn.rollback()
                    raise

            logger.info(f"\nMigrations pour {database}:")
            logger.info(f"  - Appliquées: {applied_count}")
            logger.info(f"  - Ignorées: {skipped_count}")
            logger.info(f"{'='*80}\n")

            return True

        except Exception as e:
            logger.error(f"ERREUR durant les migrations de {database}: {e}")
            logger.error(
                f"La base {database} n'a PAS été remplacée : la migration en cours a été annulée par sa transaction. "
                f"Copie de sécurité: {backup_path or 'aucune'} (restauration manuelle: MigrationManager.restore_backup)"
            )
            return False

        finally:
            if conn is not None:
                conn.close()

    def run_all_migrations(self) -> bool:
        """
        Exécute toutes les migrations pour toutes les databases

        Returns:
            True si toutes les migrations ont réussi, False sinon
        """
        logger.info("\n" + "="*80)
        logger.info("EXÉCUTION DE TOUTES LES MIGRATIONS")
        logger.info("="*80 + "\n")

        all_success = True

        for database in self.migrations.keys():
            success = self.run_migrations_for_database(database)
            if not success:
                all_success = False
                logger.error(f"Échec des migrations pour {database}")

        if all_success:
            logger.info("\n✓ Toutes les migrations ont réussi\n")
        else:
            logger.error("\n✗ Certaines migrations ont échoué\n")

        return all_success

    def get_migration_status(self, database: str = None) -> Dict:
        """
        Retourne le statut des migrations

        Args:
            database: Si spécifié, retourne le statut pour cette database uniquement

        Returns:
            Dictionnaire avec le statut des migrations
        """
        status = {}

        databases = [database] if database else self.migrations.keys()

        for db in databases:
            db_path = self._get_db_path(db)

            if not db_path.exists():
                status[db] = {
                    "exists": False,
                    "migrations_registered": len(self.migrations.get(db, [])),
                    "migrations_applied": 0,
                    "migrations_pending": len(self.migrations.get(db, []))
                }
                continue

            try:
                conn = sqlite3.connect(db_path)
                self._init_migrations_table(conn)
                cursor = conn.cursor()

                cursor.execute("SELECT COUNT(*) FROM migrations")
                applied_count = cursor.fetchone()[0]

                registered = self.migrations.get(db, [])
                registered_count = len(registered)

                # Calculer les migrations en attente
                pending = []
                for mig in registered:
                    if not self._is_migration_applied(conn, mig.name):
                        pending.append(mig.name)

                conn.close()

                status[db] = {
                    "exists": True,
                    "migrations_registered": registered_count,
                    "migrations_applied": applied_count,
                    "migrations_pending": len(pending),
                    "pending_list": pending
                }

            except Exception as e:
                status[db] = {
                    "error": str(e)
                }

        return status


def create_migration_manager(instance_dir: str = "instance") -> MigrationManager:
    """
    Factory function pour créer un MigrationManager

    Args:
        instance_dir: Répertoire contenant les databases

    Returns:
        Instance de MigrationManager
    """
    return MigrationManager(instance_dir=instance_dir)
