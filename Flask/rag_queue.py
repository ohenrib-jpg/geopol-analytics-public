"""
Flask/rag_queue.py
==================
Système de file d'attente pour la réindexation RAG automatique.

Architecture :
  - Table SQLite `rag_reindex_queue` (dans rss_analyzer.db)
  - Triggers automatiques sur INSERT/UPDATE des tables sources
  - RagQueue : gestionnaire de la file + détection de mode (server/ondemand)
  - IndexerWorker : thread daemon qui dépile la queue et appelle RagIndexer
  - Debouncing adaptatif selon le mode opérationnel

Modes :
  - server   : batch_threshold=100, max_delay=10 min   (GEOPOL_MODE=server)
  - ondemand : batch_threshold=5,   max_delay=30 sec   (GEOPOL_MODE=ondemand)
  Auto-détection via GEOPOL_MODE ou heuristique hostname si non défini.
"""

import os
import socket
import sqlite3
import threading
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Set, TYPE_CHECKING

if TYPE_CHECKING:
    from Flask.rag_indexer import RagIndexer

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration des modes
# ---------------------------------------------------------------------------

BATCH_CONFIG: Dict[str, Dict] = {
    'server': {
        'batch_threshold': 100,   # Nombre d'entrées en attente avant déclenchement
        'max_delay_sec': 600,     # Délai maximum entre deux passes (10 min)
        'check_interval_sec': 30, # Fréquence de vérification de la queue
        'description': 'Mode serveur continu — traitement massif différé',
    },
    'ondemand': {
        'batch_threshold': 5,     # Réactivité maximale pour usage workstation
        'max_delay_sec': 30,      # Réindexation rapide (30 sec)
        'check_interval_sec': 5,  # Vérification fréquente
        'description': 'Mode workstation — réindexation quasi-immédiate',
    },
}

# Noms des tables sources surveillées → domaine RAG associé
TABLE_DOMAIN_MAP: Dict[str, str] = {
    'articles': 'rss',
    'social_posts': 'social',
    'market_indices': 'economic',
    'commodities': 'economic',
    'demographic_data': 'demo',      # table réelle en production (37k lignes)
    'world_bank_indicators': 'demo', # table alternative World Bank
    'sdr_scans': 'sdr',
    'frequencies': 'sdr',
}

# Tables existantes selon chaque base SQLite
TABLES_RSS_DB: List[str] = ['articles', 'social_posts', 'demographic_data', 'world_bank_indicators']
TABLES_GEOPOL_DB: List[str] = ['market_indices', 'commodities']
# Note : world_bank_data, sdr_scans, frequencies → bases séparées, triggers via proxy


# ---------------------------------------------------------------------------
# SQL — Création de la table de queue et des triggers
# ---------------------------------------------------------------------------

CREATE_QUEUE_TABLE = """
CREATE TABLE IF NOT EXISTS rag_reindex_queue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    domain      TEXT    NOT NULL,
    record_id   INTEGER,
    table_name  TEXT    NOT NULL,
    operation   TEXT    NOT NULL DEFAULT 'insert',  -- 'insert' | 'update' | 'manual'
    status      TEXT    NOT NULL DEFAULT 'pending', -- 'pending' | 'processing' | 'done' | 'error'
    queued_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMP,
    error_msg   TEXT
);
"""

CREATE_QUEUE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_rag_queue_status_domain
    ON rag_reindex_queue (status, domain, queued_at);
"""


def _make_trigger_sql(table_name: str, domain: str) -> List[str]:
    """Génère les triggers INSERT et UPDATE pour une table source."""
    trigger_insert = f"""
    CREATE TRIGGER IF NOT EXISTS rag_trg_{table_name}_insert
    AFTER INSERT ON {table_name}
    BEGIN
        INSERT INTO rag_reindex_queue (domain, record_id, table_name, operation)
        VALUES ('{domain}', NEW.id, '{table_name}', 'insert');
    END;
    """
    trigger_update = f"""
    CREATE TRIGGER IF NOT EXISTS rag_trg_{table_name}_update
    AFTER UPDATE ON {table_name}
    BEGIN
        INSERT INTO rag_reindex_queue (domain, record_id, table_name, operation)
        VALUES ('{domain}', NEW.id, '{table_name}', 'update');
    END;
    """
    return [trigger_insert, trigger_update]


# ---------------------------------------------------------------------------
# RagQueue — Gestionnaire de la file
# ---------------------------------------------------------------------------

class RagQueue:
    """
    Gère la table `rag_reindex_queue` et les triggers SQLite.
    Thread-safe via un verrou interne.
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._mode: Optional[str] = None

    # ------------------------------------------------------------------
    # Mode opérationnel
    # ------------------------------------------------------------------

    def detect_mode(self) -> str:
        """
        Détecte le mode d'exploitation :
        1. Variable d'environnement GEOPOL_MODE (valeur 'server' ou 'ondemand')
        2. Heuristique hostname : préfixe 'srv'/'vps'/'prod' → server, sinon ondemand
        """
        if self._mode:
            return self._mode

        env_mode = os.environ.get('GEOPOL_MODE', '').lower().strip()
        if env_mode in BATCH_CONFIG:
            self._mode = env_mode
            logger.info(f"[RagQueue] Mode via GEOPOL_MODE: {self._mode}")
            return self._mode

        hostname = socket.gethostname().lower()
        server_prefixes = ('srv', 'vps', 'prod', 'server', 'web', 'api', 'node')
        self._mode = 'server' if any(hostname.startswith(p) for p in server_prefixes) else 'ondemand'
        logger.info(f"[RagQueue] Mode auto-détecté ({hostname}): {self._mode}")
        return self._mode

    @property
    def config(self) -> Dict:
        return BATCH_CONFIG[self.detect_mode()]

    # ------------------------------------------------------------------
    # Installation des triggers et de la table
    # ------------------------------------------------------------------

    def install(self, tables_to_watch: Optional[Dict[str, str]] = None) -> bool:
        """
        Crée la table `rag_reindex_queue` et installe les triggers SQLite.

        Args:
            tables_to_watch: Dict {table_name: domain} à surveiller.
                             Par défaut = TABLE_DOMAIN_MAP filtré aux tables RSS DB.
        """
        if tables_to_watch is None:
            tables_to_watch = {t: d for t, d in TABLE_DOMAIN_MAP.items()
                               if t in TABLES_RSS_DB}

        try:
            with self._connect() as conn:
                conn.execute(CREATE_QUEUE_TABLE)
                conn.execute(CREATE_QUEUE_INDEX)
                conn.commit()

                # Vérifier les tables existantes avant d'installer les triggers
                existing = self._get_existing_tables(conn)
                installed_count = 0

                for table, domain in tables_to_watch.items():
                    if table not in existing:
                        logger.debug(f"[RagQueue] Table '{table}' inexistante — trigger ignoré")
                        continue
                    for sql in _make_trigger_sql(table, domain):
                        conn.execute(sql)
                    installed_count += 1
                    logger.debug(f"[RagQueue] Triggers installés: {table} → {domain}")

                conn.commit()
                logger.info(f"[RagQueue] Queue initialisée — {installed_count} table(s) surveillée(s)")
                return True

        except Exception as e:
            logger.error(f"[RagQueue] Erreur installation triggers: {e}")
            return False

    def _get_existing_tables(self, conn: sqlite3.Connection) -> Set[str]:
        """Retourne l'ensemble des tables existantes dans la connexion."""
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        return {row[0] for row in rows}

    # ------------------------------------------------------------------
    # Opérations sur la queue
    # ------------------------------------------------------------------

    def enqueue_manual(self, domain: str, record_id: Optional[int] = None,
                       table_name: str = 'manual') -> bool:
        """Enfile manuellement une demande de réindexation pour un domaine."""
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO rag_reindex_queue (domain, record_id, table_name, operation) "
                    "VALUES (?, ?, ?, 'manual')",
                    (domain, record_id, table_name)
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"[RagQueue] Erreur enqueue_manual: {e}")
            return False

    def enqueue_full_reindex(self) -> bool:
        """Déclenche une réindexation complète de tous les domaines."""
        domains = list(set(TABLE_DOMAIN_MAP.values())) + ['conflict', 'archive']
        ok = all(self.enqueue_manual(d, table_name='full_reindex') for d in domains)
        logger.info(f"[RagQueue] Réindexation complète enfilée ({len(domains)} domaines)")
        return ok

    def fetch_pending_batch(self, limit: int = 500) -> List[Dict]:
        """
        Récupère les entrées 'pending' groupées par domaine.
        Marque les entrées récupérées comme 'processing'.
        """
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT id, domain, record_id, table_name, operation FROM rag_reindex_queue "
                    "WHERE status = 'pending' "
                    "ORDER BY queued_at ASC "
                    "LIMIT ?",
                    (limit,)
                ).fetchall()

                if not rows:
                    return []

                ids = [r[0] for r in rows]
                placeholders = ','.join('?' * len(ids))
                conn.execute(
                    f"UPDATE rag_reindex_queue SET status='processing' WHERE id IN ({placeholders})",
                    ids
                )
                conn.commit()

            return [
                {'id': r[0], 'domain': r[1], 'record_id': r[2],
                 'table_name': r[3], 'operation': r[4]}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"[RagQueue] Erreur fetch_pending_batch: {e}")
            return []

    def mark_done(self, entry_ids: List[int]) -> None:
        """Marque une liste d'entrées comme traitées."""
        if not entry_ids:
            return
        try:
            with self._connect() as conn:
                placeholders = ','.join('?' * len(entry_ids))
                conn.execute(
                    f"UPDATE rag_reindex_queue "
                    f"SET status='done', processed_at=CURRENT_TIMESTAMP "
                    f"WHERE id IN ({placeholders})",
                    entry_ids
                )
                conn.commit()
        except Exception as e:
            logger.error(f"[RagQueue] Erreur mark_done: {e}")

    def mark_error(self, entry_ids: List[int], error_msg: str) -> None:
        """Marque une liste d'entrées comme erreur."""
        if not entry_ids:
            return
        try:
            with self._connect() as conn:
                placeholders = ','.join('?' * len(entry_ids))
                conn.execute(
                    f"UPDATE rag_reindex_queue "
                    f"SET status='error', processed_at=CURRENT_TIMESTAMP, error_msg=? "
                    f"WHERE id IN ({placeholders})",
                    [error_msg] + entry_ids
                )
                conn.commit()
        except Exception as e:
            logger.error(f"[RagQueue] Erreur mark_error: {e}")

    def count_pending(self) -> Dict[str, int]:
        """Retourne le nombre d'entrées pending par domaine."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT domain, COUNT(*) FROM rag_reindex_queue "
                    "WHERE status='pending' GROUP BY domain"
                ).fetchall()
            return {r[0]: r[1] for r in rows}
        except Exception as e:
            logger.error(f"[RagQueue] Erreur count_pending: {e}")
            return {}

    def purge_done(self, older_than_hours: int = 24) -> int:
        """Nettoie les entrées 'done' de plus de N heures."""
        try:
            cutoff = datetime.utcnow() - timedelta(hours=older_than_hours)
            with self._connect() as conn:
                cursor = conn.execute(
                    "DELETE FROM rag_reindex_queue WHERE status='done' AND processed_at < ?",
                    (cutoff.isoformat(),)
                )
                conn.commit()
            deleted = cursor.rowcount
            if deleted:
                logger.debug(f"[RagQueue] {deleted} entrées purgées (>{older_than_hours}h)")
            return deleted
        except Exception as e:
            logger.error(f"[RagQueue] Erreur purge_done: {e}")
            return 0

    def get_stats(self) -> Dict:
        """Statistiques globales de la queue."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT status, COUNT(*) FROM rag_reindex_queue GROUP BY status"
                ).fetchall()
                by_domain = conn.execute(
                    "SELECT domain, status, COUNT(*) FROM rag_reindex_queue GROUP BY domain, status"
                ).fetchall()

            stats_by_status = {r[0]: r[1] for r in rows}
            stats_by_domain: Dict[str, Dict] = {}
            for domain, status, count in by_domain:
                stats_by_domain.setdefault(domain, {})[status] = count

            return {
                'total': sum(stats_by_status.values()),
                'by_status': stats_by_status,
                'by_domain': stats_by_domain,
                'mode': self.detect_mode(),
                'config': self.config,
            }
        except Exception as e:
            logger.error(f"[RagQueue] Erreur get_stats: {e}")
            return {}

    # ------------------------------------------------------------------
    # Connexion
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        from Flask.database import get_optimized_connection
        return get_optimized_connection(self.db_path)


# ---------------------------------------------------------------------------
# IndexerWorker — Thread daemon de réindexation
# ---------------------------------------------------------------------------

class IndexerWorker:
    """
    Thread daemon qui surveille RagQueue et déclenche RagIndexer.

    Logique de debouncing adaptatif :
      - Attend soit batch_threshold entrées, soit max_delay_sec secondes depuis
        la dernière entrée, avant de déclencher l'indexation.
      - check_interval_sec : fréquence de vérification de la queue.
    """

    def __init__(self, queue: RagQueue, indexer: 'RagIndexer'):
        self.queue = queue
        self.indexer = indexer
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_queue_entry_time: Optional[float] = None
        self._domains_to_reindex: Set[str] = set()

    def start(self) -> None:
        """Démarre le thread daemon (sauf en mode Celery où rag_tasks.py gère)."""
        import os
        if os.environ.get('USE_CELERY') == '1':
            logger.info("[IndexerWorker] Mode Celery — thread désactivé, géré par geopol.rag.reindex_check")
            return

        if self._thread and self._thread.is_alive():
            logger.warning("[IndexerWorker] Thread déjà en cours")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._worker_loop,
            name='rag-indexer-worker',
            daemon=True
        )
        self._thread.start()
        mode = self.queue.detect_mode()
        cfg = self.queue.config
        logger.info(
            f"[IndexerWorker] Démarré — mode={mode}, "
            f"batch={cfg['batch_threshold']}, max_delay={cfg['max_delay_sec']}s"
        )

    def stop(self, timeout: float = 5.0) -> None:
        """Arrête le thread proprement."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=timeout)
        logger.info("[IndexerWorker] Arrêté")

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # ------------------------------------------------------------------
    # Boucle principale
    # ------------------------------------------------------------------

    def _worker_loop(self) -> None:
        """Boucle principale du worker — check périodique + debouncing."""
        cfg = self.queue.config
        check_interval = cfg['check_interval_sec']
        batch_threshold = cfg['batch_threshold']
        max_delay = cfg['max_delay_sec']
        purge_counter = 0

        while not self._stop_event.is_set():
            try:
                pending = self.queue.count_pending()
                total_pending = sum(pending.values())

                if total_pending > 0:
                    # Mettre à jour l'horloge de la dernière activité
                    if self._last_queue_entry_time is None:
                        self._last_queue_entry_time = time.monotonic()

                    elapsed = time.monotonic() - self._last_queue_entry_time
                    should_process = (
                        total_pending >= batch_threshold
                        or elapsed >= max_delay
                    )

                    if should_process:
                        domains_affected = set(pending.keys())
                        logger.info(
                            f"[IndexerWorker] Déclenchement réindexation — "
                            f"{total_pending} entrées, domaines={domains_affected}"
                        )
                        self._process_batch(domains_affected)
                        self._last_queue_entry_time = None
                else:
                    self._last_queue_entry_time = None

                # Purge périodique des entrées 'done' (toutes les ~2h)
                purge_counter += check_interval
                if purge_counter >= 7200:
                    self.queue.purge_done(older_than_hours=24)
                    purge_counter = 0

            except Exception as e:
                logger.error(f"[IndexerWorker] Erreur boucle: {e}")

            self._stop_event.wait(timeout=check_interval)

    def _process_batch(self, domains: Set[str]) -> None:
        """
        Traite un batch d'entrées pending.
        Déduplique par domaine avant de lancer la réindexation.
        """
        entries = self.queue.fetch_pending_batch(limit=1000)
        if not entries:
            return

        # Dédupliquer : un seul appel par domaine suffit
        unique_domains: Set[str] = {e['domain'] for e in entries}
        entry_ids = [e['id'] for e in entries]

        success_domains: Set[str] = set()
        error_domains: Dict[str, str] = {}

        # Domaines à fort volume : mode incrémental pour préserver la RAM
        _INCREMENTAL_DOMAINS = {'rss', 'social', 'economic', 'conflict'}

        for domain in unique_domains:
            try:
                if domain in _INCREMENTAL_DOMAINS:
                    logger.info(f"[IndexerWorker] Réindexation incrémentale: {domain}")
                    self.indexer.index_domain_incremental(domain)
                else:
                    logger.info(f"[IndexerWorker] Réindexation complète: {domain}")
                    self.indexer.index_domain(domain)
                success_domains.add(domain)
            except Exception as e:
                error_msg = str(e)
                logger.error(f"[IndexerWorker] Erreur indexation '{domain}': {error_msg}")
                error_domains[domain] = error_msg

        # Marquer les résultats
        success_ids = [e['id'] for e in entries if e['domain'] in success_domains]
        error_ids = [e['id'] for e in entries if e['domain'] in error_domains]

        if success_ids:
            self.queue.mark_done(success_ids)
        for domain, err_msg in error_domains.items():
            domain_ids = [e['id'] for e in entries if e['domain'] == domain]
            self.queue.mark_error(domain_ids, err_msg)


# ---------------------------------------------------------------------------
# Factory Flask
# ---------------------------------------------------------------------------

def create_rag_queue(ctx) -> Optional['RagQueue']:
    """
    Crée et initialise une RagQueue à partir de l'AppContext Flask.
    Installe les triggers sur rss_analyzer.db.

    Retourne None si la queue ne peut pas être initialisée
    (le RAG reste fonctionnel, juste sans réindexation automatique).
    """
    try:
        db_path = _resolve_db_path(ctx)
        if not db_path:
            logger.warning("[RagQueue] Impossible de résoudre le chemin rss_analyzer.db")
            return None

        queue = RagQueue(db_path=db_path)
        ok = queue.install()
        if not ok:
            logger.warning("[RagQueue] Triggers non installés — fonctionnement dégradé")
        return queue
    except Exception as e:
        logger.error(f"[RagQueue] Erreur création: {e}")
        return None


def create_indexer_worker(ctx, queue: 'RagQueue',
                          indexer: 'RagIndexer') -> Optional[IndexerWorker]:
    """
    Crée et démarre un IndexerWorker à partir de l'AppContext Flask.
    Le thread est daemon — il s'arrête automatiquement à la fin de l'app.
    """
    try:
        worker = IndexerWorker(queue=queue, indexer=indexer)
        worker.start()
        return worker
    except Exception as e:
        logger.error(f"[IndexerWorker] Erreur création: {e}")
        return None


# ---------------------------------------------------------------------------
# Helpers internes
# ---------------------------------------------------------------------------

def _resolve_db_path(ctx) -> Optional[str]:
    """Résout le chemin absolu de rss_analyzer.db depuis AppContext."""
    # 1. Via db_manager si disponible
    if hasattr(ctx, 'db_manager') and ctx.db_manager:
        try:
            if hasattr(ctx.db_manager, 'db_path'):
                path = ctx.db_manager.db_path
                if path and Path(path).exists():
                    return str(path)
        except Exception:
            pass

    # 2. Fallback : chemin convention
    app = getattr(ctx, 'app', None)
    if app:
        instance = Path(app.instance_path)
        candidates = [
            instance / 'rss_analyzer.db',
            instance / 'geopol.db',
        ]
        for c in candidates:
            if c.exists():
                return str(c)

    # 3. Dernier recours : répertoire courant
    for name in ('instance/rss_analyzer.db', 'rss_analyzer.db'):
        p = Path(name)
        if p.exists():
            return str(p.resolve())

    return None


# ---------------------------------------------------------------------------
# API de monitoring (pour l'endpoint /api/rag/queue/stats)
# ---------------------------------------------------------------------------

def get_queue_status_dict(queue: Optional['RagQueue'],
                          worker: Optional['IndexerWorker']) -> Dict:
    """Retourne un dict JSON-serializable pour l'endpoint de monitoring."""
    if queue is None:
        return {'available': False, 'reason': 'Queue non initialisée'}

    stats = queue.get_stats()
    return {
        'available': True,
        'mode': queue.detect_mode(),
        'worker_alive': worker.is_alive() if worker else False,
        'queue_stats': stats,
        'config': BATCH_CONFIG[queue.detect_mode()],
    }
