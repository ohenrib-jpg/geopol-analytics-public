"""
insights_store.py — DS_Agent / EMMA Intelligence Platform

Persistence des insights générés par CrossAnalyzer dans la base de données
geopol.db (table ds_agent_insights). Gère la migration automatique du schéma.

Usage:
    from insights_store import InsightsStore
    store = InsightsStore(db_path='../instance/geopol.db')
    insight = Insight(type='media_overweight', topic='Ukraine', confidence=0.8, ...)
    store.insert(insight)
    recent = store.get_recent(limit=10)
"""

import sqlite3
import logging
import time
from typing import List, Optional, Dict, Any
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Importer Insight depuis cross_analyzer (circular import géré)
try:
    from cross_analyzer import Insight
except ImportError:
    # Pour éviter circular import lors du chargement initial
    Insight = None


class InsightsStore:
    """
    Gestionnaire de persistence des insights dans geopol.db.

    Crée automatiquement la table si elle n'existe pas.
    Supporte les opérations CRUD basiques.
    """

    def __init__(self, db_path: str = '../instance/geopol.db', auto_migrate: bool = True):
        """
        Initialise le store.

        Args:
            db_path: Chemin vers geopol.db (peut être absolu ou relatif)
            auto_migrate: Crée la table si absente (défaut: True)
        """
        self.db_path = Path(db_path).resolve()
        self.conn: Optional[sqlite3.Connection] = None

        if auto_migrate:
            self._ensure_schema()

        logger.info("[InsightsStore] Initialisé sur %s", self.db_path)

    def _connect(self) -> sqlite3.Connection:
        """Établit une connexion SQLite (singleton)."""
        if self.conn is None:
            self.conn = sqlite3.connect(self.db_path, timeout=10)
            self.conn.row_factory = sqlite3.Row
        return self.conn

    def _close(self):
        """Ferme la connexion si ouverte."""
        if self.conn:
            self.conn.close()
            self.conn = None

    def _ensure_schema(self):
        """
        Crée la table ds_agent_insights si elle n'existe pas.
        Migration automatique à appeler après chaque changement de schéma.
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ds_agent_insights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                insight_type TEXT NOT NULL,
                topic TEXT NOT NULL,
                confidence REAL NOT NULL,
                description TEXT NOT NULL,
                rag_excerpts TEXT,  -- JSON array (max 3 excerpts)
                indicator_values TEXT,  -- JSON object
                timestamp REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Index pour requêtes courantes
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_insights_created_at
            ON ds_agent_insights(created_at DESC)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_insights_type_topic
            ON ds_agent_insights(insight_type, topic)
        ''')

        conn.commit()
        logger.info("[InsightsStore] Schéma vérifié/créé")

    def insert(self, insight: Insight) -> int:
        """
        Insère un insight dans la base.

        Args:
            insight: Objet Insight à sauvegarder.

        Returns:
            ID de l'insight inséré.
        """
        conn = self._connect()
        cursor = conn.cursor()

        # Sérialiser les champs JSON
        import json
        rag_excerpts_json = json.dumps(insight.rag_excerpts) if insight.rag_excerpts else None
        indicator_values_json = json.dumps(insight.indicator_values) if insight.indicator_values else None

        cursor.execute('''
            INSERT INTO ds_agent_insights
            (insight_type, topic, confidence, description, rag_excerpts, indicator_values, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            insight.type,
            insight.topic,
            insight.confidence,
            insight.description,
            rag_excerpts_json,
            indicator_values_json,
            insight.timestamp
        ))

        conn.commit()
        insight_id = cursor.lastrowid

        logger.debug("[InsightsStore] Insight inséré: ID=%d Type=%s Topic=%s",
                     insight_id, insight.type, insight.topic)

        return insight_id

    def insert_many(self, insights: List[Insight]) -> int:
        """
        Insère plusieurs insights en batch.

        Args:
            insights: Liste d'Insight à insérer.

        Returns:
            Nombre d'insights insérés.
        """
        if not insights:
            return 0

        conn = self._connect()
        cursor = conn.cursor()
        import json

        rows = []
        for insight in insights:
            rows.append((
                insight.type,
                insight.topic,
                insight.confidence,
                insight.description,
                json.dumps(insight.rag_excerpts) if insight.rag_excerpts else None,
                json.dumps(insight.indicator_values) if insight.indicator_values else None,
                insight.timestamp
            ))

        cursor.executemany('''
            INSERT INTO ds_agent_insights
            (insight_type, topic, confidence, description, rag_excerpts, indicator_values, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', rows)

        conn.commit()
        inserted = cursor.rowcount

        logger.info("[InsightsStore] %d insights insérés en batch", inserted)
        return inserted

    def get_recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère les insights les plus récents.

        Args:
            limit: Nombre maximum d'insights à retourner.

        Returns:
            Liste de dictionnaires (clés: id, type, topic, confidence, description, created_at, ...).
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM ds_agent_insights
            ORDER BY created_at DESC
            LIMIT ?
        ''', (limit,))

        rows = cursor.fetchall()
        import json
        results = []

        for row in rows:
            data = dict(row)
            # Désérialiser JSON
            if data.get('rag_excerpts'):
                try:
                    data['rag_excerpts'] = json.loads(data['rag_excerpts'])
                except:
                    data['rag_excerpts'] = []
            if data.get('indicator_values'):
                try:
                    data['indicator_values'] = json.loads(data['indicator_values'])
                except:
                    data['indicator_values'] = {}
            results.append(data)

        logger.debug("[InsightsStore] Récupéré %d insights récents", len(results))
        return results

    def get_by_topic(self, topic: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère les insights pour un sujet spécifique.

        Args:
            topic: Nom du sujet (ex: "Ukraine", "Lithium")
            limit: Nombre maximum.

        Returns:
            Liste d'insights triés par date décroissante.
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM ds_agent_insights
            WHERE topic = ?
            ORDER BY created_at DESC
            LIMIT ?
        ''', (topic, limit))

        rows = cursor.fetchall()
        import json
        results = []
        for row in rows:
            data = dict(row)
            if data.get('rag_excerpts'):
                try:
                    data['rag_excerpts'] = json.loads(data['rag_excerpts'])
                except:
                    data['rag_excerpts'] = []
            if data.get('indicator_values'):
                try:
                    data['indicator_values'] = json.loads(data['indicator_values'])
                except:
                    data['indicator_values'] = {}
            results.append(data)

        return results

    def get_by_type(self, insight_type: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère les insights par type (media_overweight, undercovered, etc.).

        Args:
            insight_type: Type d'insight.
            limit: Nombre maximum.

        Returns:
            Liste d'insights triés par date décroissante.
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM ds_agent_insights
            WHERE insight_type = ?
            ORDER BY created_at DESC
            LIMIT ?
        ''', (insight_type, limit))

        rows = cursor.fetchall()
        import json
        results = []
        for row in rows:
            data = dict(row)
            if data.get('rag_excerpts'):
                try:
                    data['rag_excerpts'] = json.loads(data['rag_excerpts'])
                except:
                    data['rag_excerpts'] = []
            if data.get('indicator_values'):
                try:
                    data['indicator_values'] = json.loads(data['indicator_values'])
                except:
                    data['indicator_values'] = {}
            results.append(data)

        return results

    def count_by_type(self) -> Dict[str, int]:
        """
        Compte le nombre d'insights par type.

        Returns:
            Dict: {type: count, ...}
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT insight_type, COUNT(*) as count
            FROM ds_agent_insights
            GROUP BY insight_type
            ORDER BY count DESC
        ''')

        results = {row['insight_type']: row['count'] for row in cursor.fetchall()}
        return results

    def prune_old(self, keep_last: int = 1000) -> int:
        """
        Supprime les insights les plus anciens, garde seulement les N plus récents.

        Args:
            keep_last: Nombre d'insights à conserver (défaut: 1000)

        Returns:
            Nombre de lignes supprimées.
        """
        conn = self._connect()
        cursor = conn.cursor()

        # Compter total
        cursor.execute('SELECT COUNT(*) FROM ds_agent_insights')
        total = cursor.fetchone()[0]

        if total <= keep_last:
            return 0

        # Supprimer les plus anciennes (par id, car created_at indexé)
        delete_count = total - keep_last
        cursor.execute('''
            DELETE FROM ds_agent_insights
            WHERE id NOT IN (
                SELECT id FROM ds_agent_insights
                ORDER BY created_at DESC
                LIMIT ?
            )
        ''', (keep_last,))

        conn.commit()
        logger.info("[InsightsStore] Supprimé %d anciens insights (total: %d -> %d)",
                    delete_count, total, keep_last)
        return delete_count

    def get_stats(self) -> Dict[str, Any]:
        """
        Retourne des statistiques sur les insights stockés.

        Returns:
            Dict avec clés: total, by_type (count par type), last_inserted (timestamp)
        """
        conn = self._connect()
        cursor = conn.cursor()

        # Total
        cursor.execute('SELECT COUNT(*) FROM ds_agent_insights')
        total = cursor.fetchone()[0]

        # By type
        cursor.execute('''
            SELECT insight_type, COUNT(*) as count
            FROM ds_agent_insights
            GROUP BY insight_type
        ''')
        by_type = {row['insight_type']: row['count'] for row in cursor.fetchall()}

        # Last inserted timestamp
        cursor.execute('SELECT MAX(timestamp) FROM ds_agent_insights')
        last_ts = cursor.fetchone()[0]

        return {
            'total': total,
            'by_type': by_type,
            'last_inserted': last_ts
        }

    def clear_all(self):
        """Supprime tous les insights (⚠️ opération destructrice)."""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM ds_agent_insights')
        conn.commit()
        logger.warning("[InsightsStore] Tous les insights supprimés")

    def close(self):
        """Ferme proprement la connexion."""
        self._close()


# ============== OMEGA THRESHOLD HISTORY STORE ==============

class OmegaThresholdStore:
    """
    Gestionnaire de persistence des ajustements de seuils Omega.
    Stocke l'historique des ajustements dans la table omega_threshold_history.
    """

    def __init__(self, db_path: str = '../instance/geopol.db', auto_migrate: bool = True):
        """
        Initialise le store des seuils Omega.

        Args:
            db_path: Chemin vers geopol.db (peut être absolu ou relatif)
            auto_migrate: Crée la table si absente (défaut: True)
        """
        self.db_path = Path(db_path).resolve()
        self.conn: Optional[sqlite3.Connection] = None

        if auto_migrate:
            self._ensure_schema()

        logger.info("[OmegaThresholdStore] Initialisé sur %s", self.db_path)

    def _connect(self) -> sqlite3.Connection:
        """Établit une connexion SQLite (singleton)."""
        if self.conn is None:
            self.conn = sqlite3.connect(self.db_path, timeout=10)
            self.conn.row_factory = sqlite3.Row
        return self.conn

    def _close(self):
        """Ferme la connexion si ouverte."""
        if self.conn:
            self.conn.close()
            self.conn = None

    def _ensure_schema(self):
        """
        Crée la table omega_threshold_history si elle n'existe pas.
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS omega_threshold_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_key TEXT NOT NULL,
                previous_value REAL NOT NULL,
                new_value REAL NOT NULL,
                adjustment_pct REAL NOT NULL,
                adjustment_type TEXT NOT NULL,  -- 'FP', 'FN', 'TP', 'TN'
                feedback_report_id TEXT,  -- ID du rapport de feedback
                adjusted_by TEXT DEFAULT 'OmegaTuner',
                timestamp REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Index pour requêtes courantes
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_thresholds_metric_timestamp
            ON omega_threshold_history(metric_key, timestamp DESC)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_thresholds_type
            ON omega_threshold_history(adjustment_type)
        ''')

        # Table pour les métriques d'apprentissage
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS learning_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_id TEXT NOT NULL,
                metric_type TEXT NOT NULL,          -- 'feedback', 'threshold_adjustment', 'api_status', 'performance'
                metric_name TEXT NOT NULL,          -- 'precision', 'recall', 'f1_score', 'threshold_changes', 'api_success'
                metric_value REAL NOT NULL,
                details TEXT,                       -- JSON avec détails supplémentaires
                timestamp REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Index pour requêtes courantes sur learning_metrics
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_learning_cycle_metric
            ON learning_metrics(cycle_id, metric_type, metric_name)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_learning_timestamp
            ON learning_metrics(timestamp DESC)
        ''')

        conn.commit()
        logger.info("[OmegaThresholdStore] Schéma vérifié/créé")

    def record_adjustment(
        self,
        metric_key: str,
        previous_value: float,
        new_value: float,
        adjustment_pct: float,
        adjustment_type: str,
        feedback_report_id: Optional[str] = None,
        adjusted_by: str = 'OmegaTuner'
    ) -> int:
        """
        Enregistre un ajustement de seuil dans l'historique.

        Args:
            metric_key: Clé de la métrique (ex: 'vix', 'conflict_events')
            previous_value: Valeur précédente du seuil
            new_value: Nouvelle valeur du seuil
            adjustment_pct: Pourcentage d'ajustement
            adjustment_type: Type d'ajustement ('FP', 'FN', 'TP', 'TN')
            feedback_report_id: ID du rapport de feedback qui a déclenché l'ajustement
            adjusted_by: Entité qui a effectué l'ajustement

        Returns:
            ID de l'enregistrement
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO omega_threshold_history
            (metric_key, previous_value, new_value, adjustment_pct,
             adjustment_type, feedback_report_id, adjusted_by, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            metric_key,
            previous_value,
            new_value,
            adjustment_pct,
            adjustment_type,
            feedback_report_id,
            adjusted_by,
            time.time()
        ))

        conn.commit()
        record_id = cursor.lastrowid

        logger.info(
            "[OmegaThresholdStore] Ajustement enregistré: %s %.2f -> %.2f (%.1f%%) type=%s",
            metric_key, previous_value, new_value, adjustment_pct, adjustment_type
        )
        return record_id

    def record_batch_adjustments(self, adjustments: List[Dict[str, Any]]) -> int:
        """
        Enregistre plusieurs ajustements en batch.

        Args:
            adjustments: Liste de dicts avec clés:
                - metric_key, previous_value, new_value, adjustment_pct, adjustment_type
                - feedback_report_id (optionnel), adjusted_by (optionnel)

        Returns:
            Nombre d'ajustements enregistrés
        """
        if not adjustments:
            return 0

        conn = self._connect()
        cursor = conn.cursor()

        rows = []
        for adj in adjustments:
            rows.append((
                adj['metric_key'],
                adj['previous_value'],
                adj['new_value'],
                adj['adjustment_pct'],
                adj['adjustment_type'],
                adj.get('feedback_report_id'),
                adj.get('adjusted_by', 'OmegaTuner'),
                time.time()
            ))

        cursor.executemany('''
            INSERT INTO omega_threshold_history
            (metric_key, previous_value, new_value, adjustment_pct,
             adjustment_type, feedback_report_id, adjusted_by, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', rows)

        conn.commit()
        inserted = cursor.rowcount
        logger.info("[OmegaThresholdStore] %d ajustements enregistrés en batch", inserted)
        return inserted

    def get_recent_adjustments(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Récupère les ajustements les plus récents.

        Args:
            limit: Nombre maximum d'ajustements à retourner

        Returns:
            Liste de dictionnaires d'ajustements
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM omega_threshold_history
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (limit,))

        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def get_adjustments_by_metric(self, metric_key: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère l'historique des ajustements pour une métrique spécifique.

        Args:
            metric_key: Clé de la métrique
            limit: Nombre maximum d'ajustements

        Returns:
            Liste d'ajustements triés par date décroissante
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM omega_threshold_history
            WHERE metric_key = ?
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (metric_key, limit))

        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def get_adjustment_stats(self) -> Dict[str, Any]:
        """
        Retourne des statistiques sur les ajustements.

        Returns:
            Dict avec:
                - total_adjustments: nombre total d'ajustements
                - by_metric: comptage par métrique
                - by_type: comptage par type (FP, FN, TP, TN)
                - avg_abs_pct: pourcentage moyen d'ajustement (absolu)
                - last_adjustment: timestamp du dernier ajustement
        """
        conn = self._connect()
        cursor = conn.cursor()

        # Total
        cursor.execute('SELECT COUNT(*) FROM omega_threshold_history')
        total = cursor.fetchone()[0]

        # Par métrique
        cursor.execute('''
            SELECT metric_key, COUNT(*) as count
            FROM omega_threshold_history
            GROUP BY metric_key
            ORDER BY count DESC
        ''')
        by_metric = {row['metric_key']: row['count'] for row in cursor.fetchall()}

        # Par type
        cursor.execute('''
            SELECT adjustment_type, COUNT(*) as count
            FROM omega_threshold_history
            GROUP BY adjustment_type
            ORDER BY count DESC
        ''')
        by_type = {row['adjustment_type']: row['count'] for row in cursor.fetchall()}

        # Moyenne ajustement absolue
        cursor.execute('''
            SELECT AVG(ABS(adjustment_pct)) as avg_abs_pct
            FROM omega_threshold_history
        ''')
        avg_abs_pct_row = cursor.fetchone()
        avg_abs_pct = avg_abs_pct_row[0] if avg_abs_pct_row[0] is not None else 0.0

        # Dernier ajustement
        cursor.execute('SELECT MAX(timestamp) FROM omega_threshold_history')
        last_ts = cursor.fetchone()[0]

        return {
            'total_adjustments': total,
            'by_metric': by_metric,
            'by_type': by_type,
            'avg_abs_pct': round(float(avg_abs_pct), 2) if avg_abs_pct else 0.0,
            'last_adjustment': last_ts
        }

    def get_metrics_with_most_adjustments(self, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Retourne les métriques avec le plus d'ajustements.

        Args:
            limit: Nombre maximum de métriques à retourner

        Returns:
            Liste de dicts avec métrique, count, last_adjustment
        """
        conn = self._connect()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT
                metric_key,
                COUNT(*) as adjustment_count,
                MAX(timestamp) as last_adjustment_ts
            FROM omega_threshold_history
            GROUP BY metric_key
            ORDER BY adjustment_count DESC
            LIMIT ?
        ''', (limit,))

        rows = cursor.fetchall()
        return [
            {
                'metric_key': row['metric_key'],
                'adjustment_count': row['adjustment_count'],
                'last_adjustment': row['last_adjustment_ts']
            }
            for row in rows
        ]

    # ============== LEARNING METRICS METHODS ==============

    def record_learning_metric(
        self,
        cycle_id: str,
        metric_type: str,
        metric_name: str,
        metric_value: float,
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[float] = None
    ) -> int:
        """
        Enregistre une métrique d'apprentissage dans la base.

        Args:
            cycle_id: Identifiant du cycle d'apprentissage
            metric_type: Type de métrique ('feedback', 'threshold_adjustment', 'api_status', 'performance')
            metric_name: Nom de la métrique ('precision', 'recall', 'f1_score', 'threshold_changes', 'api_success', etc.)
            metric_value: Valeur numérique de la métrique
            details: Détails supplémentaires en JSON (optionnel)
            timestamp: Timestamp UNIX (si None, utilise l'heure actuelle)

        Returns:
            ID de l'enregistrement
        """
        conn = self._connect()
        cursor = conn.cursor()

        import json
        details_json = json.dumps(details) if details else None
        ts = timestamp or time.time()

        cursor.execute('''
            INSERT INTO learning_metrics
            (cycle_id, metric_type, metric_name, metric_value, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (cycle_id, metric_type, metric_name, metric_value, details_json, ts))

        conn.commit()
        record_id = cursor.lastrowid

        logger.debug(
            "[OmegaThresholdStore] Métrique d'apprentissage enregistrée: %s/%s/%s = %.3f",
            cycle_id, metric_type, metric_name, metric_value
        )
        return record_id

    def record_learning_metrics_batch(self, metrics: List[Dict[str, Any]]) -> int:
        """
        Enregistre plusieurs métriques d'apprentissage en batch.

        Args:
            metrics: Liste de dicts avec clés:
                - cycle_id, metric_type, metric_name, metric_value
                - details (optionnel), timestamp (optionnel)

        Returns:
            Nombre de métriques enregistrées
        """
        if not metrics:
            return 0

        conn = self._connect()
        cursor = conn.cursor()
        import json

        rows = []
        for metric in metrics:
            rows.append((
                metric['cycle_id'],
                metric['metric_type'],
                metric['metric_name'],
                metric['metric_value'],
                json.dumps(metric.get('details')) if metric.get('details') else None,
                metric.get('timestamp', time.time())
            ))

        cursor.executemany('''
            INSERT INTO learning_metrics
            (cycle_id, metric_type, metric_name, metric_value, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', rows)

        conn.commit()
        inserted = cursor.rowcount
        logger.info("[OmegaThresholdStore] %d métriques d'apprentissage enregistrées en batch", inserted)
        return inserted

    def get_learning_metrics(
        self,
        cycle_id: Optional[str] = None,
        metric_type: Optional[str] = None,
        metric_name: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Récupère les métriques d'apprentissage avec filtres optionnels.

        Args:
            cycle_id: Filtrer par identifiant de cycle
            metric_type: Filtrer par type de métrique
            metric_name: Filtrer par nom de métrique
            start_time: Timestamp UNIX de début (inclus)
            end_time: Timestamp UNIX de fin (inclus)
            limit: Nombre maximum de résultats

        Returns:
            Liste de dictionnaires de métriques
        """
        conn = self._connect()
        cursor = conn.cursor()

        query = "SELECT * FROM learning_metrics WHERE 1=1"
        params = []

        if cycle_id:
            query += " AND cycle_id = ?"
            params.append(cycle_id)

        if metric_type:
            query += " AND metric_type = ?"
            params.append(metric_type)

        if metric_name:
            query += " AND metric_name = ?"
            params.append(metric_name)

        if start_time is not None:
            query += " AND timestamp >= ?"
            params.append(start_time)

        if end_time is not None:
            query += " AND timestamp <= ?"
            params.append(end_time)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()

        import json
        results = []
        for row in rows:
            data = dict(row)
            if data.get('details'):
                try:
                    data['details'] = json.loads(data['details'])
                except:
                    data['details'] = {}
            results.append(data)

        return results

    def get_learning_stats(
        self,
        cycle_id: Optional[str] = None,
        metric_type: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Retourne des statistiques agrégées sur les métriques d'apprentissage.

        Args:
            cycle_id: Filtrer par identifiant de cycle
            metric_type: Filtrer par type de métrique
            start_time: Timestamp UNIX de début
            end_time: Timestamp UNIX de fin

        Returns:
            Dict avec statistiques:
                - total_metrics: nombre total de métriques
                - by_type: comptage par type de métrique
                - by_name: comptage par nom de métrique (top 10)
                - avg_value_by_type: valeur moyenne par type
                - recent_cycles: liste des cycles récents (limit 10)
        """
        conn = self._connect()
        cursor = conn.cursor()

        # Construire la clause WHERE
        where_clauses = ["1=1"]
        params = []

        if cycle_id:
            where_clauses.append("cycle_id = ?")
            params.append(cycle_id)

        if metric_type:
            where_clauses.append("metric_type = ?")
            params.append(metric_type)

        if start_time is not None:
            where_clauses.append("timestamp >= ?")
            params.append(start_time)

        if end_time is not None:
            where_clauses.append("timestamp <= ?")
            params.append(end_time)

        where_sql = " AND ".join(where_clauses)

        # Total métriques
        cursor.execute(f"SELECT COUNT(*) FROM learning_metrics WHERE {where_sql}", params)
        total_metrics = cursor.fetchone()[0]

        # Par type
        cursor.execute(f'''
            SELECT metric_type, COUNT(*) as count
            FROM learning_metrics
            WHERE {where_sql}
            GROUP BY metric_type
            ORDER BY count DESC
        ''', params)
        by_type = {row['metric_type']: row['count'] for row in cursor.fetchall()}

        # Par nom (top 10)
        cursor.execute(f'''
            SELECT metric_name, COUNT(*) as count
            FROM learning_metrics
            WHERE {where_sql}
            GROUP BY metric_name
            ORDER BY count DESC
            LIMIT 10
        ''', params)
        by_name = {row['metric_name']: row['count'] for row in cursor.fetchall()}

        # Valeur moyenne par type
        avg_value_by_type = {}
        for mtype in by_type.keys():
            cursor.execute(f'''
                SELECT AVG(metric_value) as avg_value
                FROM learning_metrics
                WHERE {where_sql} AND metric_type = ?
            ''', params + [mtype])
            avg_row = cursor.fetchone()
            avg_value_by_type[mtype] = round(float(avg_row[0]), 3) if avg_row[0] is not None else 0.0

        # Cycles récents
        cursor.execute(f'''
            SELECT DISTINCT cycle_id
            FROM learning_metrics
            WHERE {where_sql}
            ORDER BY timestamp DESC
            LIMIT 10
        ''', params)
        recent_cycles = [row['cycle_id'] for row in cursor.fetchall()]

        return {
            'total_metrics': total_metrics,
            'by_type': by_type,
            'by_name': by_name,
            'avg_value_by_type': avg_value_by_type,
            'recent_cycles': recent_cycles
        }

    def clear_learning_metrics(self):
        """Supprime toutes les métriques d'apprentissage (⚠️ opération destructrice)."""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM learning_metrics')
        conn.commit()
        logger.warning("[OmegaThresholdStore] Toutes les métriques d'apprentissage supprimées")

    def clear_all(self):
        """Supprime tous les ajustements (⚠️ opération destructrice)."""
        conn = self._connect()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM omega_threshold_history')
        conn.commit()
        logger.warning("[OmegaThresholdStore] Tous les ajustements supprimés")

    def close(self):
        """Ferme proprement la connexion."""
        self._close()


# ============== FACTORY ==============

def get_insights_store(config: Optional[Dict[str, Any]] = None) -> InsightsStore:
    """
    Factory pour créer un InsightsStore avec configuration.

    Args:
        config: Dictionnaire optionnel:
            - INSIGHTS_DB_PATH (str) — chemin vers geopol.db
            - ENABLE_INSIGHTS_STORE (bool) — activer/désactiver

    Returns:
        Instance InsightsStore.
    """
    db_path = '../instance/geopol.db'
    if config and 'INSIGHTS_DB_PATH' in config:
        db_path = config['INSIGHTS_DB_PATH']

    if config and not config.get('ENABLE_INSIGHTS_STORE', True):
        logger.warning("[InsightsStore] Désactivé par configuration")
        return None

    return InsightsStore(db_path=db_path)


def get_omega_threshold_store(config: Optional[Dict[str, Any]] = None) -> OmegaThresholdStore:
    """
    Factory pour créer un OmegaThresholdStore avec configuration.

    Args:
        config: Dictionnaire optionnel:
            - THRESHOLD_DB_PATH (str) — chemin vers geopol.db
            - ENABLE_THRESHOLD_STORE (bool) — activer/désactiver

    Returns:
        Instance OmegaThresholdStore.
    """
    db_path = '../instance/geopol.db'
    if config and 'THRESHOLD_DB_PATH' in config:
        db_path = config['THRESHOLD_DB_PATH']

    if config and not config.get('ENABLE_THRESHOLD_STORE', True):
        logger.warning("[OmegaThresholdStore] Désactivé par configuration")
        return None

    return OmegaThresholdStore(db_path=db_path)


# ============== TESTS ==============

if __name__ == '__main__':
    import tempfile
    import os

    # Créer une DB temporaire pour test
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, 'test_geopol.db')
        print(f"Test DB: {test_db}")

        # Créer store
        store = InsightsStore(db_path=test_db, auto_migrate=True)
        print("Store initialisé")

        # Vérifier schéma
        conn = store._connect()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ds_agent_insights'")
        table = cursor.fetchone()
        print(f"Table existe: {table is not None}")

        # Tester insert (créer un Insight manuellement si import réussi)
        try:
            from cross_analyzer import Insight
        except:
            # Mock Insight class pour test
            class Insight:
                def __init__(self, type, topic, confidence, description, rag_excerpts=None, indicator_values=None, timestamp=None):
                    self.type = type
                    self.topic = topic
                    self.confidence = confidence
                    self.description = description
                    self.rag_excerpts = rag_excerpts or []
                    self.indicator_values = indicator_values or {}
                    self.timestamp = timestamp or time.time()
                def to_dict(self):
                    return {
                        'type': self.type,
                        'topic': self.topic,
                        'confidence': self.confidence,
                        'description': self.description,
                        'rag_excerpts': self.rag_excerpts,
                        'indicator_values': self.indicator_values,
                        'timestamp': self.timestamp
                    }

        test_insight = Insight(
            type='media_overweight',
            topic='TestPays',
            confidence=0.85,
            description='Test description',
            rag_excerpts=['Article 1', 'Article 2'],
            indicator_values={'test': 123}
        )

        store.insert(test_insight)
        print("Insight inséré")

        # Récupérer
        recent = store.get_recent(5)
        print(f"Récupéré {len(recent)} insights")
        if recent:
            print("Dernier insight:", recent[0]['topic'], recent[0]['confidence'])

        # Stats
        stats = store.get_stats()
        count_by_type = store.count_by_type()
        print(f"Stats: {stats}")
        print(f"Comptage par type: {count_by_type}")

        store.close()
        print("Store fermé — OK")

        # Tester OmegaThresholdStore
        print("\n=== Test OmegaThresholdStore ===")
        threshold_store = OmegaThresholdStore(db_path=test_db, auto_migrate=True)

        # Vérifier schéma
        conn = threshold_store._connect()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='omega_threshold_history'")
        table = cursor.fetchone()
        print(f"Table omega_threshold_history existe: {table is not None}")

        # Enregistrer un ajustement
        adj_id = threshold_store.record_adjustment(
            metric_key='vix',
            previous_value=5.0,
            new_value=6.0,
            adjustment_pct=20.0,
            adjustment_type='FP',
            feedback_report_id='test_feedback_001',
            adjusted_by='TestTuner'
        )
        print(f"Ajustement enregistré: ID={adj_id}")

        # Enregistrer plusieurs ajustements
        batch_adjustments = [
            {
                'metric_key': 'conflict_events',
                'previous_value': 5,
                'new_value': 7,
                'adjustment_pct': 40.0,
                'adjustment_type': 'FN',
                'feedback_report_id': 'test_feedback_001'
            },
            {
                'metric_key': 'thermal_total',
                'previous_value': 500,
                'new_value': 550,
                'adjustment_pct': 10.0,
                'adjustment_type': 'TP'
            }
        ]
        inserted = threshold_store.record_batch_adjustments(batch_adjustments)
        print(f"{inserted} ajustements enregistrés en batch")

        # Récupérer les ajustements récents
        recent = threshold_store.get_recent_adjustments(5)
        print(f"Récupéré {len(recent)} ajustements récents")
        for adj in recent:
            print(f"  - {adj['metric_key']}: {adj['previous_value']} -> {adj['new_value']} ({adj['adjustment_type']})")

        # Récupérer par métrique
        vix_adjustments = threshold_store.get_adjustments_by_metric('vix', 3)
        print(f"Ajustements VIX: {len(vix_adjustments)}")

        # Statistiques
        stats = threshold_store.get_adjustment_stats()
        print(f"Stats ajustements: total={stats['total_adjustments']}, avg_pct={stats['avg_abs_pct']}")
        print(f"  Par type: {stats['by_type']}")

        # Métriques les plus ajustées
        top_metrics = threshold_store.get_metrics_with_most_adjustments(3)
        print(f"Métriques les plus ajustées: {top_metrics}")

        threshold_store.close()
        print("OmegaThresholdStore fermé — OK")
