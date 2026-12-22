"""
Flask/modules/weak_signals/store.py
Tables PostgreSQL des signaux faibles et `MemorySignalStore`, de même interface, pour les tests.

- `signal_observations(metric, subject, day, value, n, quality)` : UNE valeur par mesure, sujet et jour (UTC). Le producteur de la
  mesure la réécrit au fil de la journée ; la dernière valeur lue l'emporte. C'est la série normalisée dont se nourrit la détection.
- `signal_events(metric, subject, day, ...)` : chaque écart notable détecté, avec sa référence, conservé (évaluation ultérieure).
- `omega_node_births(node_id, ...)` : première apparition de chaque nœud du graphe OMEGA (le graphe lui-même est reconstruit en
  entier toutes les 15 minutes et ne garde aucune date de création).
"""

import json
import logging
import os
import threading
from collections import namedtuple
from datetime import date, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

Observation = namedtuple('Observation', 'metric subject day value n quality')
Event = namedtuple('Event', 'metric subject day level direction z percentile value raw reference hits reads quality')
Birth = namedtuple('Birth', 'node_id label type domain first_seen seed stable')

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS signal_observations (
        metric            VARCHAR(60)  NOT NULL,
        subject           VARCHAR(100) NOT NULL,
        day               DATE         NOT NULL,
        value             DOUBLE PRECISION NOT NULL,
        n                 INTEGER      NOT NULL DEFAULT 1,
        quality           JSONB        NOT NULL DEFAULT '{}'::jsonb,
        first_recorded_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        recorded_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        PRIMARY KEY (metric, subject, day)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sigobs_day ON signal_observations (day DESC)",
    """
    CREATE TABLE IF NOT EXISTS signal_events (
        metric      VARCHAR(60)  NOT NULL,
        subject     VARCHAR(100) NOT NULL,
        day         DATE         NOT NULL,
        level       VARCHAR(8)   NOT NULL,
        direction   VARCHAR(4),
        z           DOUBLE PRECISION,
        percentile  DOUBLE PRECISION,
        value       DOUBLE PRECISION,
        raw         DOUBLE PRECISION,
        reference   JSONB        NOT NULL DEFAULT '{}'::jsonb,
        hits        SMALLINT     NOT NULL DEFAULT 0,
        reads       SMALLINT     NOT NULL DEFAULT 0,
        quality     JSONB        NOT NULL DEFAULT '{}'::jsonb,
        detected_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        PRIMARY KEY (metric, subject, day)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sigev_day ON signal_events (day DESC, level)",
    """
    CREATE TABLE IF NOT EXISTS omega_node_births (
        node_id    VARCHAR(160) PRIMARY KEY,
        label      TEXT         NOT NULL DEFAULT '',
        type       VARCHAR(40)  NOT NULL DEFAULT '',
        domain     VARCHAR(40)  NOT NULL DEFAULT '',
        first_seen TIMESTAMPTZ  NOT NULL,
        seed       BOOLEAN      NOT NULL DEFAULT FALSE,
        stable     BOOLEAN      NOT NULL DEFAULT TRUE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_omegabirth_seen ON omega_node_births (first_seen DESC)",
]


def clean(value):
    """Valeur acceptée par JSONB (pas de NaN ni d'infini, pas de NUL)."""
    from Flask.modules.archive.store import clean as _clean
    return _clean(value)


def dump(value) -> str:
    from Flask.modules.archive.store import dump as _dump
    return _dump(value)


class PgSignalStore:
    """PostgreSQL. `connect` est injectable (tests sur une base réelle) ; par défaut DATABASE_URL."""

    _ready = False
    _lock = threading.Lock()

    def __init__(self, connect=None):
        self._connect = connect or self._default_connect
        self._injected = connect is not None

    @staticmethod
    def _default_connect():
        url = os.environ.get('DATABASE_URL', '')
        if not url:
            raise RuntimeError('DATABASE_URL absent : les tables des signaux faibles sont inaccessibles')
        import psycopg2
        return psycopg2.connect(url)

    def ensure(self) -> None:
        if PgSignalStore._ready and not self._injected:
            return
        with PgSignalStore._lock:
            if PgSignalStore._ready and not self._injected:
                return
            conn = self._connect()
            try:
                cur = conn.cursor()
                for statement in SCHEMA:
                    cur.execute(statement)
                conn.commit()
                if not self._injected:
                    PgSignalStore._ready = True
            finally:
                conn.close()

    def _run(self, sql: str, params=None, many=None, fetch: bool = False):
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            if many is not None:
                from psycopg2.extras import execute_values
                out = execute_values(cur, sql, many, page_size=500, fetch=fetch)
            else:
                cur.execute(sql, params)
                out = cur.fetchall() if fetch else None
            conn.commit()
            return out
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # --- observations ------------------------------------------------------------------------------------------------------

    def upsert_observations(self, observations: Iterable[Observation]) -> Dict[str, int]:
        unique: Dict[tuple, Observation] = {}
        for o in observations:
            unique[(o.metric, o.subject, o.day)] = o                 # un seul point par clé et par lot : le dernier
        rows = list(unique.values())
        if not rows:
            return {'inserted': 0, 'updated': 0, 'unchanged': 0}
        flags = self._run(
            "INSERT INTO signal_observations (metric, subject, day, value, n, quality) VALUES %s "
            "ON CONFLICT (metric, subject, day) DO UPDATE SET value = EXCLUDED.value, n = EXCLUDED.n, quality = EXCLUDED.quality, "
            "recorded_at = NOW() WHERE (signal_observations.value, signal_observations.n, signal_observations.quality) "
            "IS DISTINCT FROM (EXCLUDED.value, EXCLUDED.n, EXCLUDED.quality) RETURNING (first_recorded_at = recorded_at)",
            many=[(o.metric, o.subject, o.day, float(o.value), int(o.n), dump(o.quality)) for o in rows], fetch=True)
        inserted = sum(1 for f in flags if f[0])
        return {'inserted': inserted, 'updated': len(flags) - inserted, 'unchanged': len(rows) - len(flags)}

    def series(self, metric: str, subject: str, since: Optional[date] = None) -> Dict[date, float]:
        rows = self._run("SELECT day, value FROM signal_observations WHERE metric = %s AND subject = %s "
                         "AND (%s::date IS NULL OR day >= %s) ORDER BY day", (metric, subject, since, since), fetch=True)
        return {d: v for d, v in rows}

    def observation(self, metric: str, subject: str, day: date) -> Optional[Observation]:
        rows = self._run("SELECT metric, subject, day, value, n, quality FROM signal_observations "
                         "WHERE metric = %s AND subject = %s AND day = %s", (metric, subject, day), fetch=True)
        return Observation(*rows[0]) if rows else None

    def subjects(self, metric: str, since: Optional[date] = None) -> List[str]:
        rows = self._run("SELECT DISTINCT subject FROM signal_observations WHERE metric = %s AND (%s::date IS NULL OR day >= %s) "
                         "ORDER BY subject", (metric, since, since), fetch=True)
        return [r[0] for r in rows]

    def coverage(self) -> List[dict]:
        """Par mesure et sujet : jours enregistrés, premier et dernier jour."""
        rows = self._run("SELECT metric, subject, count(*), min(day), max(day) FROM signal_observations "
                         "GROUP BY metric, subject ORDER BY metric, subject", fetch=True)
        return [{'metric': m, 'subject': s, 'days': c, 'first': a, 'last': b} for m, s, c, a, b in rows]

    # --- événements --------------------------------------------------------------------------------------------------------

    def upsert_events(self, events: Iterable[Event]) -> int:
        unique = {(e.metric, e.subject, e.day): e for e in events}
        rows = list(unique.values())
        if not rows:
            return 0
        self._run(
            "INSERT INTO signal_events (metric, subject, day, level, direction, z, percentile, value, raw, reference, hits, reads, quality) "
            "VALUES %s ON CONFLICT (metric, subject, day) DO UPDATE SET level = EXCLUDED.level, direction = EXCLUDED.direction, "
            "z = EXCLUDED.z, percentile = EXCLUDED.percentile, value = EXCLUDED.value, raw = EXCLUDED.raw, "
            "reference = EXCLUDED.reference, hits = EXCLUDED.hits, reads = EXCLUDED.reads, quality = EXCLUDED.quality, updated_at = NOW()",
            many=[(e.metric, e.subject, e.day, e.level, e.direction, e.z, e.percentile, e.value, e.raw, dump(e.reference),
                   e.hits, e.reads, dump(e.quality)) for e in rows])
        return len(rows)

    def withdraw_events(self, keys: Iterable[Tuple[str, str, date]]) -> int:
        """Retire les événements (mesure, sujet, jour) que la lecture courante ne donne plus (addendum 130). Rend leur nombre."""
        keys = sorted(set(keys))
        if not keys:
            return 0
        rows = self._run(
            "DELETE FROM signal_events WHERE (metric, subject, day) IN "
            "(SELECT m, s, d FROM unnest(%s::text[], %s::text[], %s::date[]) AS k(m, s, d)) RETURNING metric",
            ([k[0] for k in keys], [k[1] for k in keys], [k[2] for k in keys]), fetch=True)
        return len(rows)

    def events(self, since: Optional[date] = None) -> List[dict]:
        rows = self._run("SELECT metric, subject, day, level, direction, z, percentile, value, raw, reference, hits, reads, quality "
                         "FROM signal_events WHERE (%s::date IS NULL OR day >= %s) ORDER BY day DESC, metric, subject",
                         (since, since), fetch=True)
        return [Event(*r)._asdict() for r in rows]

    # --- nœuds OMEGA -------------------------------------------------------------------------------------------------------

    def known_node_ids(self) -> set:
        return {r[0] for r in self._run("SELECT node_id FROM omega_node_births", fetch=True)}

    def insert_births(self, births: Iterable[Birth]) -> int:
        rows = list({b.node_id: b for b in births}.values())
        if not rows:
            return 0
        out = self._run("INSERT INTO omega_node_births (node_id, label, type, domain, first_seen, seed, stable) VALUES %s "
                        "ON CONFLICT (node_id) DO NOTHING RETURNING node_id",
                        many=[(b.node_id, b.label, b.type, b.domain, b.first_seen, b.seed, b.stable) for b in rows], fetch=True)
        return len(out)

    def births_by_day(self, since: Optional[date] = None) -> Dict[date, List[Birth]]:
        """Naissances réelles (hors amorçage) par jour UTC."""
        rows = self._run("SELECT node_id, label, type, domain, first_seen, seed, stable FROM omega_node_births "
                         "WHERE NOT seed AND (%s::date IS NULL OR (first_seen AT TIME ZONE 'UTC')::date >= %s) ORDER BY first_seen",
                         (since, since), fetch=True)
        out: Dict[date, List[Birth]] = {}
        for r in rows:
            b = Birth(*r)
            out.setdefault(b.first_seen.astimezone(timezone.utc).date(), []).append(b)
        return out

    def has_births(self) -> bool:
        return bool(self._run("SELECT 1 FROM omega_node_births LIMIT 1", fetch=True))

    def first_birth_day(self) -> Optional[date]:
        """Jour UTC du premier passage d'enregistrement (le plus ancien nœud connu) : avant, on ne sait rien."""
        rows = self._run("SELECT (min(first_seen) AT TIME ZONE 'UTC')::date FROM omega_node_births", fetch=True)
        return rows[0][0] if rows else None


class MemorySignalStore:
    """Même contrat que PgSignalStore, en mémoire."""

    def __init__(self):
        self.obs: Dict[Tuple[str, str, date], Observation] = {}
        self.ev: Dict[Tuple[str, str, date], Event] = {}
        self.births: Dict[str, Birth] = {}

    def ensure(self) -> None:
        return None

    def upsert_observations(self, observations: Iterable[Observation]) -> Dict[str, int]:
        out = {'inserted': 0, 'updated': 0, 'unchanged': 0}
        unique = {(o.metric, o.subject, o.day): o for o in observations}
        for key, o in unique.items():
            stored = Observation(o.metric, o.subject, o.day, float(o.value), int(o.n), json.loads(dump(o.quality)))
            old = self.obs.get(key)
            if old is None:
                out['inserted'] += 1
            elif (old.value, old.n, old.quality) != (stored.value, stored.n, stored.quality):
                out['updated'] += 1
            else:
                out['unchanged'] += 1
                continue
            self.obs[key] = stored
        return out

    def series(self, metric: str, subject: str, since: Optional[date] = None) -> Dict[date, float]:
        return {o.day: o.value for k, o in sorted(self.obs.items(), key=lambda kv: kv[0][2])
                if o.metric == metric and o.subject == subject and (since is None or o.day >= since)}

    def observation(self, metric: str, subject: str, day: date) -> Optional[Observation]:
        return self.obs.get((metric, subject, day))

    def subjects(self, metric: str, since: Optional[date] = None) -> List[str]:
        return sorted({o.subject for o in self.obs.values() if o.metric == metric and (since is None or o.day >= since)})

    def coverage(self) -> List[dict]:
        groups: Dict[Tuple[str, str], List[date]] = {}
        for o in self.obs.values():
            groups.setdefault((o.metric, o.subject), []).append(o.day)
        return [{'metric': m, 'subject': s, 'days': len(d), 'first': min(d), 'last': max(d)}
                for (m, s), d in sorted(groups.items())]

    def upsert_events(self, events: Iterable[Event]) -> int:
        unique = {(e.metric, e.subject, e.day): e for e in events}
        for key, e in unique.items():
            self.ev[key] = Event(*[json.loads(dump(v)) if isinstance(v, dict) else v for v in e])
        return len(unique)

    def withdraw_events(self, keys: Iterable[Tuple[str, str, date]]) -> int:
        gone = [k for k in set(keys) if k in self.ev]
        for k in gone:
            del self.ev[k]
        return len(gone)

    def events(self, since: Optional[date] = None) -> List[dict]:
        return [e._asdict() for e in sorted(self.ev.values(), key=lambda e: (e.day, e.metric, e.subject), reverse=False)
                if since is None or e.day >= since][::-1]

    def known_node_ids(self) -> set:
        return set(self.births)

    def insert_births(self, births: Iterable[Birth]) -> int:
        added = 0
        for b in births:
            if b.node_id not in self.births:
                self.births[b.node_id] = b
                added += 1
        return added

    def births_by_day(self, since: Optional[date] = None) -> Dict[date, List[Birth]]:
        out: Dict[date, List[Birth]] = {}
        for b in sorted(self.births.values(), key=lambda b: b.first_seen):
            day = b.first_seen.astimezone(timezone.utc).date()
            if not b.seed and (since is None or day >= since):
                out.setdefault(day, []).append(b)
        return out

    def has_births(self) -> bool:
        return bool(self.births)

    def first_birth_day(self) -> Optional[date]:
        return min((b.first_seen.astimezone(timezone.utc).date() for b in self.births.values()), default=None)


STRONG_LEVELS = ('active', 'extreme')


def recent_strong_events(store=None, today: Optional[date] = None) -> int:
    """Événements actifs ou extrêmes d'hier et d'aujourd'hui (`signal_events`) : ce que comptent OMEGA et le balayage Delta.
    Un échec lève : l'appelant dit pourquoi la mesure manque, il n'écrit jamais zéro à sa place."""
    store = store if store is not None else PgSignalStore()
    today = today or date.today()
    return sum(1 for e in store.events(since=today - timedelta(days=1)) if e.get('level') in STRONG_LEVELS)
