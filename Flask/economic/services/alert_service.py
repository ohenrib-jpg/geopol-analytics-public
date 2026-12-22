"""
Service de gestion des alertes économiques
"""
import logging
import sqlite3
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta

from .base_service import BaseEconomicService
from ..models.alert import EconomicAlert, TriggeredAlert
from ..alert_pipeline import evaluate_condition
from ..config import EconomicConfig

logger = logging.getLogger(__name__)

class AlertService(BaseEconomicService):
    """Service de gestion des alertes économiques"""

    def __init__(self, db_manager):
        """
        Initialise le service d'alertes

        Args:
            db_manager: Instance du DatabaseManager
        """
        super().__init__(db_manager)
        self.init_alert_tables()

    def init_alert_tables(self):
        """Initialise les tables d'alertes dans la base de données"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Table des alertes configurées
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS economic_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT,
                    indicator_id TEXT NOT NULL,
                    indicator_type TEXT NOT NULL,
                    condition TEXT NOT NULL,
                    threshold REAL NOT NULL,
                    threshold_type TEXT NOT NULL,
                    active BOOLEAN DEFAULT TRUE,
                    user_id INTEGER,
                    email_notification BOOLEAN DEFAULT TRUE,
                    dashboard_notification BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Table des alertes déclenchées
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS triggered_economic_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alert_id INTEGER NOT NULL,
                    indicator_id TEXT NOT NULL,
                    indicator_type TEXT NOT NULL,
                    actual_value REAL NOT NULL,
                    threshold REAL NOT NULL,
                    condition TEXT NOT NULL,
                    triggered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    notified BOOLEAN DEFAULT FALSE,
                    notification_sent_at TIMESTAMP,
                    FOREIGN KEY (alert_id) REFERENCES economic_alerts(id)
                )
            """)

            # Index pour les performances
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_economic_alerts_active
                ON economic_alerts(active)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_triggered_alerts_alert_id
                ON triggered_economic_alerts(alert_id)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_triggered_alerts_triggered_at
                ON triggered_economic_alerts(triggered_at)
            """)

            conn.commit()
            conn.close()
            self._ensure_trace_columns()
            logger.info("[ALERTS] Tables d'alertes initialisées")

        except Exception as e:
            logger.error(f"[ALERTS] Erreur initialisation tables: {e}")
            raise

    # Colonnes de trace de la dernière vérification (migration non destructive, sans IF NOT EXISTS : portable SQLite/PG)
    TRACE_COLUMNS = (('last_checked_at', 'TIMESTAMP'), ('last_value', 'REAL'), ('last_status', 'TEXT'))

    def _ensure_trace_columns(self):
        for column, ddl in self.TRACE_COLUMNS:
            try:
                conn = self.db_manager.get_connection()
                try:
                    conn.cursor().execute(f"SELECT {column} FROM economic_alerts LIMIT 1")
                    conn.close()
                    continue                                   # déjà présente
                except Exception:
                    try:
                        conn.rollback()                        # PG : une requête en échec abîme la transaction
                    except Exception:
                        pass
                    conn.close()
                conn = self.db_manager.get_connection()
                conn.cursor().execute(f"ALTER TABLE economic_alerts ADD COLUMN {column} {ddl}")
                conn.commit()
                conn.close()
                logger.info(f"[ALERTS] Migration economic_alerts : colonne {column} ajoutée")
            except Exception as e:
                logger.error(f"[ALERTS] Migration colonne {column}: {e}")

    def create_alert(self, alert: EconomicAlert) -> int:
        """
        Crée une nouvelle alerte

        Args:
            alert: Configuration de l'alerte

        Returns:
            ID de l'alerte créée
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO economic_alerts
                (name, description, indicator_id, indicator_type, condition,
                 threshold, threshold_type, active, user_id, email_notification,
                 dashboard_notification, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                alert.name,
                alert.description,
                alert.indicator_id,
                alert.indicator_type,
                alert.condition,
                alert.threshold,
                alert.threshold_type,
                alert.active,
                alert.user_id,
                alert.email_notification,
                alert.dashboard_notification,
                alert.created_at.isoformat(),
                alert.updated_at.isoformat()
            ))

            alert_id = cursor.lastrowid
            conn.commit()
            conn.close()

            logger.info(f"[ALERTS] Alerte créée: {alert.name} (ID: {alert_id})")
            return alert_id

        except Exception as e:
            logger.error(f"[ALERTS] Erreur création alerte: {e}")
            raise

    def get_alert(self, alert_id: int) -> Optional[EconomicAlert]:
        """
        Récupère une alerte par son ID

        Args:
            alert_id: ID de l'alerte

        Returns:
            EconomicAlert ou None si non trouvée
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT * FROM economic_alerts WHERE id = ?
            """, (alert_id,))

            row = cursor.fetchone()
            conn.close()

            if row:
                return self._row_to_alert(row)
            return None

        except Exception as e:
            logger.error(f"[ALERTS] Erreur récupération alerte {alert_id}: {e}")
            return None

    def get_all_alerts(self) -> List[EconomicAlert]:
        """
        Récupère toutes les alertes

        Returns:
            Liste des alertes
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT * FROM economic_alerts ORDER BY created_at DESC
            """)

            alerts = []
            for row in cursor.fetchall():
                alerts.append(self._row_to_alert(row))

            conn.close()
            return alerts

        except Exception as e:
            logger.error(f"[ALERTS] Erreur récupération alertes: {e}")
            return []

    def get_active_alerts(self) -> List[EconomicAlert]:
        """
        Récupère les alertes actives

        Returns:
            Liste des alertes actives
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT * FROM economic_alerts
                WHERE active = true
                ORDER BY created_at DESC
            """)

            alerts = []
            for row in cursor.fetchall():
                alerts.append(self._row_to_alert(row))

            conn.close()
            return alerts

        except Exception as e:
            logger.error(f"[ALERTS] Erreur récupération alertes actives: {e}")
            return []

    def update_alert(self, alert_id: int, alert: EconomicAlert) -> bool:
        """
        Met à jour une alerte

        Args:
            alert_id: ID de l'alerte à mettre à jour
            alert: Nouvelles données de l'alerte

        Returns:
            True si mise à jour réussie
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                UPDATE economic_alerts
                SET name = ?, description = ?, indicator_id = ?, indicator_type = ?,
                    condition = ?, threshold = ?, threshold_type = ?, active = ?,
                    user_id = ?, email_notification = ?, dashboard_notification = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                alert.name,
                alert.description,
                alert.indicator_id,
                alert.indicator_type,
                alert.condition,
                alert.threshold,
                alert.threshold_type,
                alert.active,
                alert.user_id,
                alert.email_notification,
                alert.dashboard_notification,
                datetime.utcnow().isoformat(),
                alert_id
            ))

            success = cursor.rowcount > 0
            conn.commit()
            conn.close()

            if success:
                logger.info(f"[ALERTS] Alerte mise à jour: {alert_id}")
            return success

        except Exception as e:
            logger.error(f"[ALERTS] Erreur mise à jour alerte {alert_id}: {e}")
            return False

    def delete_alert(self, alert_id: int) -> bool:
        """
        Supprime une alerte

        Args:
            alert_id: ID de l'alerte à supprimer

        Returns:
            True si suppression réussie
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Supprimer d'abord les alertes déclenchées associées
            cursor.execute("""
                DELETE FROM triggered_economic_alerts WHERE alert_id = ?
            """, (alert_id,))

            # Supprimer l'alerte
            cursor.execute("""
                DELETE FROM economic_alerts WHERE id = ?
            """, (alert_id,))

            success = cursor.rowcount > 0
            conn.commit()
            conn.close()

            if success:
                logger.info(f"[ALERTS] Alerte supprimée: {alert_id}")
            return success

        except Exception as e:
            logger.error(f"[ALERTS] Erreur suppression alerte {alert_id}: {e}")
            return False

    def toggle_alert(self, alert_id: int, active: bool) -> bool:
        """
        Active/désactive une alerte

        Args:
            alert_id: ID de l'alerte
            active: Nouvel état

        Returns:
            True si mise à jour réussie
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                UPDATE economic_alerts
                SET active = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (active, alert_id))

            success = cursor.rowcount > 0
            conn.commit()
            conn.close()

            if success:
                status = "activée" if active else "désactivée"
                logger.info(f"[ALERTS] Alerte {status}: {alert_id}")
            return success

        except Exception as e:
            logger.error(f"[ALERTS] Erreur changement état alerte {alert_id}: {e}")
            return False

    def evaluate_alert(self, alert: EconomicAlert, current_value: float,
                      previous_value: Optional[float] = None) -> bool:
        """
        Évalue si une alerte doit être déclenchée (logique unique : alert_pipeline.evaluate_condition).
        Une condition de variation sans cours précédent n'est pas satisfaite (et non « inconnue » : voir run_check,
        qui distingue ce cas par le statut `no_reference`).
        """
        try:
            return bool(evaluate_condition(alert.condition, alert.threshold, current_value, previous_value))
        except Exception as e:
            logger.error(f"[ALERTS] Erreur évaluation alerte {alert.id}: {e}")
            return False

    def trigger_alert(self, alert: EconomicAlert, current_value: float,
                     previous_value: Optional[float] = None) -> Optional[int]:
        """
        Enregistre le déclenchement d'une alerte (affichage tableau de bord / page des alertes).
        L'e-mail n'est PAS envoyé ici : il dépend du compte propriétaire (préférence « Recevoir les alertes par
        email » de MES ALERTES) et se règle dans la tâche (auth_tasks.check_economic_price_alerts), qui marque
        ensuite l'alerte notifiée (mark_notified) seulement si un message est réellement parti.

        Returns:
            ID de l'alerte déclenchée ou None
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO triggered_economic_alerts
                (alert_id, indicator_id, indicator_type, actual_value,
                 threshold, condition, triggered_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                alert.id,
                alert.indicator_id,
                alert.indicator_type,
                current_value,
                alert.threshold,
                alert.condition,
                datetime.utcnow().isoformat()
            ))

            triggered_id = cursor.lastrowid
            conn.commit()
            conn.close()

            logger.info(f"[ALERTS] Alerte déclenchée: {alert.name} (ID: {triggered_id})")
            return triggered_id

        except Exception as e:
            logger.error(f"[ALERTS] Erreur déclenchement alerte {alert.id}: {e}")
            return None

    def record_check(self, alert_id: int, value: Optional[float], status: str) -> None:
        """Garde la trace de la dernière vérification (affichée sur la carte de l'alerte)."""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE economic_alerts SET last_checked_at = ?, last_value = ?, last_status = ?
                WHERE id = ?
            """, (datetime.utcnow().isoformat(), value, status, alert_id))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"[ALERTS] Erreur trace vérification {alert_id}: {e}")

    # ── Visibilité par compte ────────────────────────────────────────────────
    # Une alerte à user_id NULL est « partagée » (héritée d'avant les comptes) : visible de tous, modifiable par le
    # super-admin seul. Une alerte à user_id est celle d'un compte : visible de lui (et du super-admin) seulement.

    def get_visible_alerts(self, viewer_id: Optional[int], is_admin: bool = False,
                           only_mine: bool = False) -> List[EconomicAlert]:
        alerts = self.get_all_alerts()
        if is_admin and not only_mine:
            return alerts
        if only_mine:
            return [a for a in alerts if viewer_id is not None and a.user_id == viewer_id]
        return [a for a in alerts if a.user_id is None or (viewer_id is not None and a.user_id == viewer_id)]

    def delete_user_alerts(self, user_id: int) -> int:
        """Supprime toutes les alertes d'un compte et leurs déclenchements (suppression du compte). Renvoie leur nombre ;
        lève en cas d'erreur."""
        conn = self.db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM triggered_economic_alerts WHERE alert_id IN "
                           "(SELECT id FROM economic_alerts WHERE user_id = ?)", (user_id,))
            cursor.execute("DELETE FROM economic_alerts WHERE user_id = ?", (user_id,))
            n = cursor.rowcount
            conn.commit()
            return n
        finally:
            conn.close()

    def export_user_alerts(self, user_id: int) -> list:
        """Alertes d'un compte avec leurs déclenchements (export des données personnelles)."""
        out = []
        for alert in self.get_visible_alerts(user_id, False, only_mine=True):
            item = alert.to_dict()
            item.pop('user_id', None)
            triggers = []
            try:
                conn = self.db_manager.get_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM triggered_economic_alerts WHERE alert_id = ? ORDER BY triggered_at DESC",
                               (alert.id,))
                triggers = [self._row_to_triggered_alert(r).to_dict() for r in cursor.fetchall()]
                conn.close()
            except Exception as e:
                logger.error(f"[ALERTS] export déclenchements {alert.id}: {e}")
            item['triggers'] = triggers
            out.append(item)
        return out

    def count_user_alerts(self, user_id: int) -> int:
        return sum(1 for a in self.get_all_alerts() if a.user_id == user_id)

    def get_recent_triggered_alerts(self, hours: int = 24, viewer_id: Optional[int] = None,
                                    all_users: bool = True) -> List[TriggeredAlert]:
        """
        Alertes récemment déclenchées.

        all_users=True (usage interne : tâche, statistiques) : toutes. Sinon : alertes partagées + celles du
        compte `viewer_id` (un visiteur ne voit que les partagées).
        """
        try:
            since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            sql = """
                SELECT t.*, a.name as alert_name
                FROM triggered_economic_alerts t
                JOIN economic_alerts a ON t.alert_id = a.id
                WHERE t.triggered_at >= ?"""
            params = [since]
            if not all_users:
                if viewer_id is None:
                    sql += " AND a.user_id IS NULL"
                else:
                    sql += " AND (a.user_id IS NULL OR a.user_id = ?)"
                    params.append(viewer_id)
            sql += " ORDER BY t.triggered_at DESC"
            cursor.execute(sql, tuple(params))

            alerts = []
            for row in cursor.fetchall():
                alerts.append(self._row_to_triggered_alert(row))

            conn.close()
            return alerts

        except Exception as e:
            logger.error(f"[ALERTS] Erreur récupération alertes déclenchées: {e}")
            return []

    def cleanup_old_triggered_alerts(self, days: int = 30) -> int:
        """
        Nettoie les anciennes alertes déclenchées

        Args:
            days: Nombre de jours à conserver

        Returns:
            Nombre d'alertes supprimées
        """
        try:
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                DELETE FROM triggered_economic_alerts
                WHERE triggered_at < ?
            """, (cutoff,))

            deleted = cursor.rowcount
            conn.commit()
            conn.close()

            logger.info(f"[ALERTS] Alertes déclenchées nettoyées: {deleted}")
            return deleted

        except Exception as e:
            logger.error(f"[ALERTS] Erreur nettoyage alertes: {e}")
            return 0

    # ========== MÉTHODES POUR ALERTES COMMERCIALES (PHASE 3.1) ==========

    def store_trade_alert(self, trade_alert: Dict[str, Any]) -> Optional[int]:
        """
        Enregistre une alerte commerciale dans triggered_economic_alerts

        Convertit le format d'alerte commerciale (TradeService) vers
        le format d'alerte déclenchée (AlertService) et la persiste en base.

        Args:
            trade_alert: Alerte au format TradeService.get_trade_alerts()
                Exemple: {
                    'id': 'FR_2024_balance',
                    'type': 'BALANCE_VARIATION',
                    'severity': 'HIGH',
                    'country_code': 'FR',
                    'current_value': 12345.67,
                    'previous_value': 11000.00,
                    ...
                }

        Returns:
            ID de l'alerte déclenchée ou None en cas d'erreur
        """
        try:
            # Extraire les données de l'alerte commerciale
            indicator_id = trade_alert.get('indicator', 'trade_balance')
            indicator_type = 'trade'
            actual_value = trade_alert.get('current_value', 0)
            threshold = trade_alert.get('previous_value') or trade_alert.get('threshold', 0)
            condition = trade_alert.get('type', 'TRADE_ANOMALY')
            alert_id = 0  # Pas d'alerte configurée (détection automatique)

            # Insérer dans la base de données
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO triggered_economic_alerts
                (alert_id, indicator_id, indicator_type, actual_value, threshold,
                 condition, triggered_at, notified)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, FALSE)
            """, (
                alert_id,
                indicator_id,
                indicator_type,
                actual_value,
                threshold,
                condition
            ))

            triggered_id = cursor.lastrowid
            conn.commit()
            conn.close()

            # Log de l'activité
            self._log_activity(
                'trade_alert_triggered',
                'trade',
                'SUCCESS',
                f"Alerte commerciale enregistrée: {condition} - {trade_alert.get('country_code', 'N/A')} - Sévérité: {trade_alert.get('severity', 'N/A')}"
            )

            logger.info(f"[ALERTS] Alerte commerciale enregistrée (ID: {triggered_id}): {condition}")

            return triggered_id

        except Exception as e:
            logger.error(f"[ALERTS] Erreur stockage alerte commerciale: {e}")
            return None

    def get_trade_alerts_history(self, country_code: Optional[str] = None,
                                days: int = 30) -> List[TriggeredAlert]:
        """
        Récupère l'historique des alertes commerciales

        Args:
            country_code: Filtrer par pays (optionnel)
            days: Nombre de jours d'historique (défaut: 30)

        Returns:
            Liste des alertes déclenchées de type 'trade'
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Calculer la date limite
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            # Construire la requête
            query = """
                SELECT * FROM triggered_economic_alerts
                WHERE indicator_type = 'trade'
                AND triggered_at >= ?
            """
            params = [cutoff]

            # Ajouter le filtre par pays si spécifié
            if country_code:
                query += " AND indicator_id LIKE ?"
                params.append(f'%{country_code}%')

            query += " ORDER BY triggered_at DESC"

            cursor.execute(query, params)
            rows = cursor.fetchall()
            conn.close()

            # Convertir en objets TriggeredAlert
            alerts = [self._row_to_triggered_alert(row) for row in rows]

            logger.info(f"[ALERTS] Récupération historique alertes commerciales: {len(alerts)} alertes (pays: {country_code or 'tous'}, jours: {days})")

            return alerts

        except Exception as e:
            logger.error(f"[ALERTS] Erreur récupération historique alertes commerciales: {e}")
            return []

    def get_trade_alerts_by_severity(self, severity: str, days: int = 30) -> List[TriggeredAlert]:
        """
        Récupère les alertes commerciales par niveau de sévérité

        Note: La sévérité n'est pas stockée dans triggered_economic_alerts,
        donc cette méthode retourne toutes les alertes commerciales.
        Le filtrage par sévérité doit être fait côté client.

        Args:
            severity: Niveau de sévérité ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
            days: Nombre de jours d'historique

        Returns:
            Liste des alertes déclenchées
        """
        # Pour l'instant, retourner toutes les alertes commerciales
        # Le filtrage par sévérité doit être fait côté TradeService
        logger.warning(f"[ALERTS] Filtrage par sévérité '{severity}' non supporté en DB, retour de toutes les alertes")
        return self.get_trade_alerts_history(country_code=None, days=days)

    # ========== FIN MÉTHODES ALERTES COMMERCIALES ==========

    @staticmethod
    def _parse_dt(val) -> datetime:
        """Parse datetime depuis PostgreSQL (objet datetime) ou SQLite (string ISO)."""
        if val is None:
            return datetime.utcnow()
        if hasattr(val, 'year'):
            return val.replace(tzinfo=None)
        return datetime.fromisoformat(str(val).replace('Z', '+00:00'))

    def _row_to_alert(self, row) -> EconomicAlert:
        """Convertit une ligne SQL en objet EconomicAlert"""
        return EconomicAlert(
            id=row[0],
            name=row[1],
            description=row[2],
            indicator_id=row[3],
            indicator_type=row[4],
            condition=row[5],
            threshold=row[6],
            threshold_type=row[7],
            active=bool(row[8]),
            user_id=row[9],
            email_notification=bool(row[10]),
            dashboard_notification=bool(row[11]),
            created_at=self._parse_dt(row[12]),
            updated_at=self._parse_dt(row[13]),
            # colonnes de trace (ajoutées en fin de table par la migration)
            last_checked_at=self._parse_dt(row[14]) if len(row) > 14 and row[14] else None,
            last_value=row[15] if len(row) > 15 else None,
            last_status=row[16] if len(row) > 16 else None,
        )

    def _row_to_triggered_alert(self, row) -> TriggeredAlert:
        """Convertit une ligne SQL en objet TriggeredAlert"""
        return TriggeredAlert(
            id=row[0],
            alert_id=row[1],
            indicator_id=row[2],
            indicator_type=row[3],
            actual_value=row[4],
            threshold=row[5],
            condition=row[6],
            triggered_at=self._parse_dt(row[7]),
            notified=bool(row[8]),
            notification_sent_at=self._parse_dt(row[9]) if row[9] else None,
            alert_name=(row[10] if len(row) > 10 and row[10] else '')
        )

    def mark_notified(self, triggered_id: int):
        """Marque une alerte déclenchée comme notifiée (un e-mail est réellement parti)"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                UPDATE triggered_economic_alerts
                SET notified = true, notification_sent_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (triggered_id,))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[ALERTS] Erreur marquage notification {triggered_id}: {e}")