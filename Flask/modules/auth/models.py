"""
Flask/modules/auth/models.py
Modèle User + UserManager.
PostgreSQL-aware : accepte db_manager (PostgresDatabaseManager) ou db_path (SQLite fallback).
PgCursor traduit automatiquement ?, AUTOINCREMENT, COLLATE NOCASE.
"""

import sqlite3
import logging
from datetime import datetime
from typing import Optional
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin

logger = logging.getLogger(__name__)


class User(UserMixin):
    """Objet User compatible Flask-Login."""

    def __init__(self, id: int, email: str, password_hash: str,
                 created_at: str, is_active: bool = True,
                 is_superadmin: bool = False, auth_epoch: int = 0,
                 email_verified: bool = False):
        self.id           = id
        self.email        = email
        self.password_hash = password_hash
        self.created_at   = created_at
        self._is_active   = is_active
        self.is_superadmin = is_superadmin
        self.auth_epoch   = int(auth_epoch or 0)
        self.email_verified = bool(email_verified)

    def get_id(self):
        """Identifiant de session « <id>.<époque> » : « me déconnecter partout » incrémente l'époque du compte, ce qui invalide
        d'un coup toutes les sessions et tous les cookies « se souvenir de moi » déjà émis (voir `load_active_user`)."""
        return f"{self.id}.{self.auth_epoch}"

    @property
    def is_active(self):
        return self._is_active

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id':         self.id,
            'email':      self.email,
            'created_at': self.created_at,
            'email_verified': self.email_verified,
        }


class UserManager:
    """CRUD utilisateurs — SQLite ou PostgreSQL via db_manager."""

    def __init__(self, db_path: str = None, db_manager=None):
        self._db_manager = db_manager
        self.db_path     = db_path
        self._create_table()

    def _connect(self):
        if self._db_manager:
            return self._db_manager.get_connection()
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _create_table(self):
        try:
            conn = self._connect()
            # PgCursor._translate() gère : AUTOINCREMENT→SERIAL, COLLATE NOCASE→ '', ?→%s
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT    NOT NULL,
                    created_at    TEXT    NOT NULL,
                    is_active     INTEGER NOT NULL DEFAULT 1
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS mailing_subscriptions (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id      INTEGER NOT NULL REFERENCES users(id),
                    sub_alerts   INTEGER NOT NULL DEFAULT 0,
                    sub_weekly   INTEGER NOT NULL DEFAULT 0,
                    updated_at   TEXT    NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_alerts (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id        INTEGER NOT NULL REFERENCES users(id),
                    type           TEXT    NOT NULL,
                    params_json    TEXT    NOT NULL DEFAULT '{}',
                    created_at     TEXT    NOT NULL,
                    is_active      INTEGER NOT NULL DEFAULT 1,
                    last_triggered TEXT
                )
            """)
            # Migrations : colonnes ajoutées après coup (chacune isolée : « existe déjà » n'arrête pas les suivantes)
            #   is_superadmin      : administration
            #   auth_epoch         : « me déconnecter partout » (invalide les sessions déjà émises)
            #   email_verified(_at): l'adresse a été confirmée par un lien reçu à cette adresse
            for column, ddl in (
                ('is_superadmin', "ALTER TABLE users ADD COLUMN is_superadmin INTEGER NOT NULL DEFAULT 0"),
                ('auth_epoch', "ALTER TABLE users ADD COLUMN auth_epoch INTEGER NOT NULL DEFAULT 0"),
                ('email_verified', "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0"),
                ('email_verified_at', "ALTER TABLE users ADD COLUMN email_verified_at TEXT"),
            ):
                try:
                    conn.execute(ddl)
                    conn.commit()
                    logger.info(f"[AUTH] Colonne {column} ajoutée")
                except Exception:
                    try:
                        conn.rollback()          # PostgreSQL : une instruction en échec annule la transaction en cours
                    except Exception:
                        pass                      # colonne existe déjà

            conn.commit()
            # Profils de carte personnalisés (audit /map) : un profil = un nom + les couches cochées, PAR COMPTE.
            # Isolé dans son propre bloc : une erreur ici ne doit empêcher ni la migration ci-dessus ni le commit des autres tables.
            try:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS user_map_profiles (
                        id           INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id      INTEGER NOT NULL REFERENCES users(id),
                        name         TEXT    NOT NULL,
                        layers_json  TEXT    NOT NULL DEFAULT '[]',
                        created_at   TEXT    NOT NULL,
                        updated_at   TEXT    NOT NULL,
                        UNIQUE (user_id, name)
                    )
                """)
                conn.commit()
            except Exception as e:
                logger.error(f"[AUTH] Table user_map_profiles: {e}")
                try:
                    conn.rollback()
                except Exception:
                    pass

            conn.close()
            logger.info("[AUTH] Tables users / mailing_subscriptions / user_alerts / user_map_profiles OK")
        except Exception as e:
            logger.error(f"[AUTH] Erreur création tables: {e}")

    # ── Lecture ───────────────────────────────────────────────

    def get_by_id(self, user_id: int):
        try:
            conn = self._connect()
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            conn.close()
            return self._row_to_user(row) if row else None
        except Exception as e:
            logger.error(f"[AUTH] get_by_id({user_id}): {e}")
            return None

    def get_by_email(self, email: str):
        try:
            conn = self._connect()
            row = conn.execute(
                "SELECT * FROM users WHERE LOWER(email) = ?", (email.strip().lower(),)
            ).fetchone()
            conn.close()
            return self._row_to_user(row) if row else None
        except Exception as e:
            logger.error(f"[AUTH] get_by_email: {e}")
            return None

    # ── Écriture ──────────────────────────────────────────────

    def create(self, email: str, password: str):
        """Crée un utilisateur. Retourne User ou None si email déjà pris."""
        email = email.strip().lower()
        if self.get_by_email(email):
            return None
        try:
            pw_hash = generate_password_hash(password)
            now = datetime.utcnow().isoformat()
            conn = self._connect()
            cursor = conn.execute(
                "INSERT INTO users (email, password_hash, created_at, is_active) VALUES (?,?,?,1)",
                (email, pw_hash, now)
            )
            user_id = cursor.lastrowid
            conn.commit()
            conn.close()
            return User(user_id, email, pw_hash, now, True)
        except Exception as e:
            logger.error(f"[AUTH] create({email}): {e}")
            return None

    def set_password(self, user_id: int, new_password: str) -> bool:
        """Remplace le mot de passe (haché) d'un compte ET change l'époque de ses sessions : toutes les sessions déjà
        ouvertes (autres appareils, cookies « se souvenir de moi ») cessent de valoir ; l'appelant rouvre la session
        courante s'il veut que l'appareil en cours reste connecté. True si une ligne a été modifiée."""
        try:
            conn = self._connect()
            cur = conn.execute("UPDATE users SET password_hash = ?, auth_epoch = auth_epoch + 1 WHERE id = ?",
                               (generate_password_hash(new_password), user_id))
            changed = cur.rowcount > 0
            conn.commit()
            conn.close()
            return changed
        except Exception as e:
            logger.error(f"[AUTH] set_password({user_id}): {e}")
            return False

    def bump_auth_epoch(self, user_id: int) -> bool:
        """« Me déconnecter partout » : incrémente l'époque du compte, invalide toutes ses sessions déjà émises."""
        try:
            conn = self._connect()
            cur = conn.execute("UPDATE users SET auth_epoch = auth_epoch + 1 WHERE id = ?", (user_id,))
            changed = cur.rowcount > 0
            conn.commit()
            conn.close()
            return changed
        except Exception as e:
            logger.error(f"[AUTH] bump_auth_epoch({user_id}): {e}")
            return False

    def mark_email_verified(self, user_id: int, email: str = None) -> bool:
        """Marque l'adresse comme confirmée. Si `email` est donné, la confirmation ne vaut que pour CETTE adresse : si le
        compte a changé d'adresse entre-temps, rien n'est modifié (un ancien lien ne confirme pas la nouvelle adresse)."""
        try:
            conn = self._connect()
            now = datetime.utcnow().isoformat()
            if email is None:
                cur = conn.execute("UPDATE users SET email_verified = 1, email_verified_at = ? WHERE id = ?", (now, user_id))
            else:
                cur = conn.execute("UPDATE users SET email_verified = 1, email_verified_at = ? WHERE id = ? AND LOWER(email) = ?",
                                   (now, user_id, email.strip().lower()))
            changed = cur.rowcount > 0
            conn.commit()
            conn.close()
            return changed
        except Exception as e:
            logger.error(f"[AUTH] mark_email_verified({user_id}): {e}")
            return False

    def change_email(self, user_id: int, old_email: str, new_email: str) -> str:
        """Remplace l'adresse (déjà confirmée par lien) si le compte a toujours `old_email` et si `new_email` est libre.
        Retour : 'ok' | 'taken' | 'stale' (le compte n'a plus l'ancienne adresse) | 'error'. L'adresse est alors vérifiée."""
        new_email = new_email.strip().lower()
        try:
            other = self.get_by_email(new_email)
            if other is not None and other.id != user_id:
                return 'taken'
            conn = self._connect()
            now = datetime.utcnow().isoformat()
            cur = conn.execute(
                "UPDATE users SET email = ?, email_verified = 1, email_verified_at = ? WHERE id = ? AND LOWER(email) = ?",
                (new_email, now, user_id, old_email.strip().lower()))
            changed = cur.rowcount > 0
            conn.commit()
            conn.close()
            return 'ok' if changed else 'stale'
        except Exception as e:
            logger.error(f"[AUTH] change_email({user_id}): {e}")
            return 'error'

    # Tables qui référencent users(id) (clé étrangère sous PostgreSQL) : à vider avant la ligne du compte
    LINKED_TABLES = ('user_alerts', 'mailing_subscriptions', 'user_map_profiles')

    def delete(self, user_id: int) -> Optional[dict]:
        """Supprime le compte ET ses lignes dans les tables liées, en UNE transaction : tout ou rien (un échec en cours de
        route annule tout, le compte reste intact). Renvoie le nombre de lignes supprimées par table, ou None si échec."""
        conn = None
        try:
            conn = self._connect()
            counts = {}
            for table in self.LINKED_TABLES:
                cur = conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
                counts[table] = max(cur.rowcount, 0)
            cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            counts['users'] = max(cur.rowcount, 0)
            if not counts['users']:
                conn.rollback()
                conn.close()
                return None
            conn.commit()
            conn.close()
            return counts
        except Exception as e:
            logger.error(f"[AUTH] delete({user_id}): {e}")
            try:
                if conn is not None:
                    conn.rollback()
                    conn.close()
            except Exception:
                pass
            return None

    # ── Helpers ───────────────────────────────────────────────

    def promote_superadmin(self, email: str) -> bool:
        """Promeut un utilisateur en super-admin."""
        try:
            conn = self._connect()
            # L'adresse du super-admin est fournie par l'opérateur du serveur (variable d'environnement) : vérifiée d'office
            conn.execute("UPDATE users SET is_superadmin = 1, email_verified = 1, email_verified_at = ? WHERE LOWER(email) = ?",
                         (datetime.utcnow().isoformat(), email.strip().lower()))
            conn.commit()
            conn.close()
            logger.info("[AUTH] %s promu super-admin", email)
            return True
        except Exception as e:
            logger.error("[AUTH] promote_superadmin(%s): %s", email, e)
            return False

    @staticmethod
    def _row_to_user(row) -> User:
        # is_superadmin peut ne pas exister sur d'anciennes DB
        try:
            sa = bool(row['is_superadmin'])
        except (KeyError, IndexError):
            sa = False
        def col(name, default=0):                    # colonnes ajoutées après coup : absentes d'une ancienne base
            try:
                return row[name]
            except (KeyError, IndexError):
                return default
        return User(
            id            = row['id'],
            email         = row['email'],
            password_hash = row['password_hash'],
            created_at    = str(row['created_at']) if row['created_at'] else '',
            is_active     = bool(row['is_active']),
            is_superadmin = sa,
            auth_epoch    = col('auth_epoch') or 0,
            email_verified = bool(col('email_verified')),
        )
