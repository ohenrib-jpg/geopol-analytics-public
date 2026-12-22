"""
QuotaBudgetTracker — EMMA Intelligence Platform

Suivi léger des budgets API par connecteur (quotas journaliers/mensuels).
Persistance SQLite dans instance/quota.db — survit aux redémarrages.
TTL adaptatif : quand budget > 80%, multiplie le TTL de cache pour préserver le quota.

Design inspiré des patterns multi-source avancés :
- acquire_or_skip()  : non-bloquant (contrairement au RateLimiter existant qui sleep)
- TTL adaptatif      : sert du stale plutôt que d'épuiser le quota
- Cascade explicite  : can_request() → skip source → passer à la suivante

Usage :
    from Flask.lib.quota_tracker import quota_tracker

    if quota_tracker.can_request('opensanctions'):
        data = connector.fetch()
        quota_tracker.record_request('opensanctions')
    else:
        data = get_cached_or_static()

    ttl = int(base_ttl * quota_tracker.adaptive_ttl_multiplier('opensanctions'))
"""

import sqlite3
import threading
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# ── Budgets par connecteur ─────────────────────────────────────────────────────
# { 'daily': int|None, 'monthly': int|None }   None = pas de limite
CONNECTOR_BUDGETS: Dict[str, Dict[str, Optional[int]]] = {
    'opensanctions': {'daily': None,  'monthly': 450},   # free tier ~500/mois, marge 10%
    'acled':         {'daily': 4500,  'monthly': None},  # OAuth, limite raisonnable
    'nasa_firms':    {'daily': 1400,  'monthly': None},  # ~10 req/10min → 1440/j max
    'who':           {'daily': None,  'monthly': None},  # public, pas de quota
    'safecast':      {'daily': None,  'monthly': None},  # public, pas de quota dur
    'celestrak':     {'daily': 20,    'monthly': None},  # TLE files : 1/h est suffisant
    'gdelt':         {'daily': 2000,  'monthly': None},  # raisonnable
    'adsb_exchange': {'daily': 500,   'monthly': None},  # free tier limité
}

# ── Paliers TTL adaptatif ─────────────────────────────────────────────────────
# (ratio_budget_utilisé, multiplicateur_TTL)
# Quand ratio > seuil → appliquer le multiplicateur au TTL de base
_TTL_SCALE = [
    (0.50, 1.0),   # < 50% utilisé  → TTL normal
    (0.70, 2.0),   # 50–70%         → TTL ×2
    (0.85, 4.0),   # 70–85%         → TTL ×4
    (0.95, 8.0),   # 85–95%         → TTL ×8
    (1.01, 20.0),  # > 95%          → TTL ×20 (quasi-gel)
]


class QuotaBudgetTracker:
    """
    Suivi des budgets API par connecteur.

    Thread-safe. Non-bloquant (jamais de sleep).
    Persistance SQLite + cache mémoire L1 pour les lectures fréquentes.
    """

    def __init__(self, db_path: Optional[str] = None):
        self._db_path: Optional[str] = db_path
        self._lock = threading.RLock()
        self._memory: Dict[tuple, int] = {}  # (connector, window_type, window_key) → count

    def init_app(self, app) -> None:
        """Initialise avec le contexte Flask (récupère le path instance/)."""
        instance_path = Path(app.instance_path)
        self._db_path = str(instance_path / 'quota.db')
        self._init_db()
        logger.info('[QUOTA] QuotaBudgetTracker initialisé → %s', self._db_path)

    def _init_db(self) -> None:
        if not self._db_path:
            return
        with sqlite3.connect(self._db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS quota_usage (
                    connector   TEXT NOT NULL,
                    window_type TEXT NOT NULL,
                    window_key  TEXT NOT NULL,
                    used        INTEGER DEFAULT 0,
                    updated_at  TEXT,
                    PRIMARY KEY (connector, window_type, window_key)
                )
            ''')
            conn.commit()

    # ── API publique ──────────────────────────────────────────────────────────

    def can_request(self, connector: str, cost: int = 1) -> bool:
        """
        Retourne True si le connecteur peut consommer `cost` requêtes.
        Non-bloquant — ne fait jamais de time.sleep().
        """
        budget = CONNECTOR_BUDGETS.get(connector, {})
        now = datetime.utcnow()
        with self._lock:
            for window_type, limit in (
                ('daily',   budget.get('daily')),
                ('monthly', budget.get('monthly')),
            ):
                if limit is None:
                    continue
                window_key = self._window_key(window_type, now)
                used = self._get_used(connector, window_type, window_key)
                if used + cost > limit:
                    logger.warning(
                        '[QUOTA] %s — %s budget épuisé: %d/%d',
                        connector, window_type, used, limit
                    )
                    return False
        return True

    def record_request(self, connector: str, cost: int = 1) -> None:
        """Enregistre `cost` requêtes utilisées par `connector`."""
        budget = CONNECTOR_BUDGETS.get(connector, {})
        now = datetime.utcnow()
        with self._lock:
            for window_type in ('daily', 'monthly'):
                if budget.get(window_type) is None:
                    continue
                window_key = self._window_key(window_type, now)
                self._increment(connector, window_type, window_key, cost)
                # Mettre à jour le cache mémoire
                key = (connector, window_type, window_key)
                self._memory[key] = self._memory.get(key, 0) + cost

    def adaptive_ttl_multiplier(self, connector: str) -> float:
        """
        Retourne un multiplicateur de TTL basé sur le budget restant.
        1.0 quand quota abondant → 20.0 quand quasi-épuisé.
        """
        budget = CONNECTOR_BUDGETS.get(connector, {})
        now = datetime.utcnow()
        max_ratio = 0.0
        with self._lock:
            for window_type, limit in (
                ('daily',   budget.get('daily')),
                ('monthly', budget.get('monthly')),
            ):
                if not limit:
                    continue
                window_key = self._window_key(window_type, now)
                used = self._get_used(connector, window_type, window_key)
                max_ratio = max(max_ratio, used / limit)

        for threshold, multiplier in _TTL_SCALE:
            if max_ratio <= threshold:
                return multiplier
        return _TTL_SCALE[-1][1]

    def get_status(self, connector: str) -> Dict[str, Any]:
        """Retourne l'état complet du budget pour monitoring/dashboard."""
        budget = CONNECTOR_BUDGETS.get(connector, {})
        now = datetime.utcnow()
        windows: Dict[str, Any] = {}
        with self._lock:
            for window_type, limit in (
                ('daily',   budget.get('daily')),
                ('monthly', budget.get('monthly')),
            ):
                window_key = self._window_key(window_type, now)
                used = self._get_used(connector, window_type, window_key) if limit else 0
                windows[window_type] = {
                    'limit':      limit,
                    'used':       used,
                    'remaining':  (limit - used) if limit else None,
                    'ratio':      (used / limit) if limit else 0.0,
                    'window_key': window_key,
                }
        return {
            'connector':       connector,
            'windows':         windows,
            'ttl_multiplier':  self.adaptive_ttl_multiplier(connector),
            'can_request':     self.can_request(connector),
        }

    def get_all_status(self) -> Dict[str, Any]:
        """Retourne l'état de tous les connecteurs connus."""
        return {name: self.get_status(name) for name in CONNECTOR_BUDGETS}

    # ── Helpers privés ────────────────────────────────────────────────────────

    @staticmethod
    def _window_key(window_type: str, now: datetime) -> str:
        if window_type == 'daily':
            return now.strftime('%Y-%m-%d')
        return now.strftime('%Y-%m')

    def _get_used(self, connector: str, window_type: str, window_key: str) -> int:
        """Cache mémoire L1 d'abord, SQLite ensuite."""
        mem_key = (connector, window_type, window_key)
        if mem_key in self._memory:
            return self._memory[mem_key]
        if not self._db_path:
            return 0
        try:
            with sqlite3.connect(self._db_path) as conn:
                row = conn.execute(
                    'SELECT used FROM quota_usage '
                    'WHERE connector=? AND window_type=? AND window_key=?',
                    (connector, window_type, window_key)
                ).fetchone()
                count = row[0] if row else 0
                self._memory[mem_key] = count
                return count
        except Exception as exc:
            logger.debug('[QUOTA] Erreur lecture SQLite: %s', exc)
            return 0

    def _increment(self, connector: str, window_type: str, window_key: str, cost: int) -> None:
        """Upsert atomique dans SQLite."""
        if not self._db_path:
            return
        try:
            with sqlite3.connect(self._db_path) as conn:
                conn.execute('''
                    INSERT INTO quota_usage
                        (connector, window_type, window_key, used, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(connector, window_type, window_key)
                    DO UPDATE SET
                        used       = used + excluded.used,
                        updated_at = excluded.updated_at
                ''', (connector, window_type, window_key, cost,
                      datetime.utcnow().isoformat()))
                conn.commit()
        except Exception as exc:
            logger.debug('[QUOTA] Erreur écriture SQLite: %s', exc)


# Singleton global
quota_tracker = QuotaBudgetTracker()
