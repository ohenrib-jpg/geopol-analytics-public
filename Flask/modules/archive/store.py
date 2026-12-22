"""
Flask/modules/archive/store.py
Table `series_archive` (PostgreSQL, partitionnée par année) et `MemoryArchiveStore`, de même interface, pour les tests.

Une ligne = un point d'une série, tel que le producteur l'a écrit, daté de sa date d'origine :
    (source, key, ts) -> value
    source : 'redis' ou 'sqlite:<table>' ; key : la clé Redis, ou '<table>:<identifiant de série>' ; ts : instant du point
    (UTC) ; granularity : 'day' si le producteur ne donne que la date, 'instant' sinon.

Écriture idempotente : un point déjà archivé avec la même valeur n'est pas touché ; un point dont la valeur a changé est mis
à jour (un producteur réécrit le point du jour à chaque exécution, la dernière valeur de la journée est la bonne).
Une année = une partition : les années closes peuvent être détachées, compressées et sauvegardées à part.
"""

import json
import logging
import math
import os
import re
import threading
from collections import namedtuple
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

Row = namedtuple('Row', 'source key ts granularity value')

MIN_YEAR = 2000

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS series_archive (
        source      VARCHAR(40)  NOT NULL,
        key         VARCHAR(200) NOT NULL,
        ts          TIMESTAMPTZ  NOT NULL,
        granularity VARCHAR(8)   NOT NULL DEFAULT 'instant',
        value       JSONB        NOT NULL,
        first_archived_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        archived_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        PRIMARY KEY (source, key, ts)
    ) PARTITION BY RANGE (ts)
    """,
]


def clean(value):
    """Valeur acceptée par JSONB : pas de NaN ni d'infini (None à la place), pas de caractère NUL, clés en texte."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value.replace('\x00', '')
    if isinstance(value, dict):
        return {str(k).replace('\x00', ''): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def dump(value) -> str:
    return json.dumps(clean(value), ensure_ascii=False, default=str, allow_nan=False)


def close_price(value) -> Optional[float]:
    """Clôture d'une séance close d'une série de prix : ajustée de préférence, sinon brute. None pour une séance
    provisoire (`partial`), un cours absent ou non positif (rendements et logarithmes en ont besoin)."""
    if not isinstance(value, dict) or value.get('partial'):
        return None
    for field in ('adj_close', 'close'):
        price = value.get(field)
        if isinstance(price, (int, float)) and not isinstance(price, bool) and math.isfinite(price) and price > 0:
            return float(price)
    return None


def closes_from_values(points) -> List[tuple]:
    """[(jour UTC, clôture)] dans l'ordre chronologique, à partir de couples (instant, valeur)."""
    out = {}
    for ts, value in points:
        price = close_price(value)
        if price is None:
            continue
        day = ts.astimezone(timezone.utc).date() if isinstance(ts, datetime) else ts
        out[day] = price
    return sorted(out.items())


def dedupe(rows: Iterable[Row]) -> List[Row]:
    """Un seul point par (source, key, ts) : le dernier l'emporte. PostgreSQL refuse deux fois la même ligne dans un lot."""
    unique: Dict[tuple, Row] = {}
    for row in rows:
        unique[(row.source, row.key, row.ts)] = row
    return list(unique.values())


LEGACY_BEFORE = 2000                          # les années antérieures partagent UNE partition (historiques de prix : 1927...)
LEGACY_NAME = 'series_archive_pre2000'


def partition_name(year: int) -> str:
    return LEGACY_NAME if int(year) < LEGACY_BEFORE else f'series_archive_y{int(year)}'


def partition_bound(year: int) -> str:
    """Bornes d'une partition : l'année UTC, avec le fuseau écrit dans le littéral. Sans lui, PostgreSQL lit '2026-01-01'
    dans le fuseau de la session (Europe/Paris sur le serveur) : la partition 2026 s'arrêtait alors le 31 décembre à 23 h UTC
    et un point de la dernière heure de l'année n'avait aucune partition. Avant 2000 : une seule partition, sans borne basse
    (un siècle de séances quotidiennes tient en quelques dizaines de milliers de lignes ; 70 partitions vides n'apporteraient rien)."""
    if int(year) < LEGACY_BEFORE:
        return f"FOR VALUES FROM (MINVALUE) TO ('{LEGACY_BEFORE}-01-01 00:00:00+00')"
    return f"FOR VALUES FROM ('{int(year)}-01-01 00:00:00+00') TO ('{int(year) + 1}-01-01 00:00:00+00')"


def check_year(year: int, now: Optional[datetime] = None) -> bool:
    return MIN_YEAR <= year <= (now or datetime.now(timezone.utc)).year + 1


class PgArchiveStore:
    """PostgreSQL. `connect` est injectable (tests sur une base réelle) ; par défaut DATABASE_URL."""

    _ready = False
    _lock = threading.Lock()
    LOCK_TIMEOUT = '15s'      # une session de lecture oubliée ne doit pas bloquer la réparation des partitions indéfiniment

    def __init__(self, connect=None):
        self._connect = connect or self._default_connect
        self._injected = connect is not None

    @staticmethod
    def _default_connect():
        url = os.environ.get('DATABASE_URL', '')
        if not url:
            raise RuntimeError('DATABASE_URL absent : la table series_archive est inaccessible')
        import psycopg2
        return psycopg2.connect(url)

    def ensure(self) -> None:
        if PgArchiveStore._ready and not self._injected:
            return
        with PgArchiveStore._lock:
            if PgArchiveStore._ready and not self._injected:
                return
            conn = self._connect()
            try:
                cur = conn.cursor()
                for statement in SCHEMA:
                    cur.execute(statement)
                conn.commit()
                if not self._injected:
                    PgArchiveStore._ready = True
            finally:
                conn.close()

    def ensure_partitions(self, cur, years: Iterable[int]) -> None:
        """Répare les partitions dont les bornes ne sont pas l'année UTC, puis crée les partitions manquantes. La transaction
        se déroule en UTC (SET LOCAL) : les bornes lues et écrites ne dépendent pas du fuseau de la session. Verrou
        consultatif : deux workers ne créent pas la même partition en même temps."""
        cur.execute("SELECT set_config('lock_timeout', %s, true)", (self.LOCK_TIMEOUT,))
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('series_archive_partitions'))")
        cur.execute("SET LOCAL TIME ZONE 'UTC'")
        self.repair_partitions(cur)
        wanted = {}
        for year in sorted(set(years)):
            wanted.setdefault(partition_name(year), year)
        for name, year in wanted.items():
            cur.execute(f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF series_archive "  # nosec B608
                        f"{partition_bound(year)}")

    def repair_partitions(self, cur) -> List[str]:
        """Les partitions créées par la première version avaient les bornes de l'heure de Paris. Chacune est détachée, ses
        lignes sont reversées dans la table (elles retrouvent la partition de leur année UTC), puis elle est supprimée.
        Tout se passe dans la transaction de l'appelant : une panne ne laisse rien de moitié refait."""
        cur.execute("SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) FROM pg_inherits i "
                    "JOIN pg_class c ON c.oid = i.inhrelid WHERE i.inhparent = to_regclass('series_archive')")
        wrong = []
        for name, bound in cur.fetchall():
            match = re.fullmatch(r'series_archive_y(\d{4})', name)
            if match and bound != partition_bound(int(match.group(1))):
                wrong.append(name)
        for name in wrong:
            cur.execute(f"ALTER TABLE series_archive DETACH PARTITION {name}")  # nosec B608
            cur.execute(f"ALTER TABLE {name} RENAME TO {name}_old")  # nosec B608
        for name in wrong:
            old = f'{name}_old'
            cur.execute(f"SELECT DISTINCT extract(year FROM ts AT TIME ZONE 'UTC')::int FROM {old}")  # nosec B608
            years = {row[0] for row in cur.fetchall()} | {int(name[-4:])}
            for year in sorted(years):
                cur.execute(f"CREATE TABLE IF NOT EXISTS {partition_name(year)} PARTITION OF series_archive "  # nosec B608
                            f"{partition_bound(year)}")
            cur.execute("INSERT INTO series_archive (source, key, ts, granularity, value, first_archived_at, archived_at) "  # nosec B608
                        f"SELECT source, key, ts, granularity, value, first_archived_at, archived_at FROM {old}")
            cur.execute(f"DROP TABLE {old}")  # nosec B608
        if wrong:
            logger.warning('[ARCHIVE] partitions refaites en bornes UTC : %s', ', '.join(wrong))
        return wrong

    def upsert_many(self, rows: Iterable[Row]) -> Dict[str, int]:
        """Rend {'inserted', 'updated', 'unchanged'}."""
        rows = dedupe(rows)
        if not rows:
            return {'inserted': 0, 'updated': 0, 'unchanged': 0}
        self.ensure()
        conn = self._connect()
        try:
            from psycopg2.extras import execute_values
            cur = conn.cursor()
            self.ensure_partitions(cur, {r.ts.astimezone(timezone.utc).year for r in rows})
            flags = execute_values(
                cur,
                "INSERT INTO series_archive (source, key, ts, granularity, value) VALUES %s "
                "ON CONFLICT (source, key, ts) DO UPDATE SET value = EXCLUDED.value, granularity = EXCLUDED.granularity, "
                "archived_at = NOW() WHERE series_archive.value IS DISTINCT FROM EXCLUDED.value "
                # une ligne neuve a les deux horodatages égaux (même transaction) ; une ligne mise à jour a archived_at plus tard.
                # (`xmax` n'est pas lisible dans RETURNING sur une table partitionnée.)
                "RETURNING (first_archived_at = archived_at)",
                [(r.source, r.key, r.ts, r.granularity, dump(r.value)) for r in rows],
                template='(%s,%s,%s,%s,%s::jsonb)', page_size=500, fetch=True)
            conn.commit()
            inserted = sum(1 for f in flags if f[0])
            return {'inserted': inserted, 'updated': len(flags) - inserted, 'unchanged': len(rows) - len(flags)}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def max_ts(self, source: str) -> Optional[datetime]:
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT max(ts) FROM series_archive WHERE source = %s", (source,))
            return cur.fetchone()[0]
        finally:
            conn.close()

    def latest_by_key(self, source: str) -> Dict[str, datetime]:
        """Dernier instant archivé de chaque série d'une source : {clé: instant}."""
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT key, max(ts) FROM series_archive WHERE source = %s GROUP BY key", (source,))
            return {k: t for k, t in cur.fetchall()}
        finally:
            conn.close()

    def rows(self, source: str, key: str, since: Optional[datetime] = None, until: Optional[datetime] = None,
             limit: int = 1000) -> List[dict]:
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT ts, granularity, value FROM series_archive WHERE source = %s AND key = %s "
                        "AND (%s::timestamptz IS NULL OR ts >= %s) AND (%s::timestamptz IS NULL OR ts <= %s) "
                        "ORDER BY ts LIMIT %s", (source, key, since, since, until, until, limit))
            return [{'ts': t, 'granularity': g, 'value': v} for t, g, v in cur.fetchall()]
        finally:
            conn.close()

    def closes(self, source: str, key: str, until: Optional[datetime] = None) -> List[tuple]:
        """[(jour, clôture)] de toute une série de prix jusqu'à `until` inclus. Seuls la clôture et le marqueur de séance
        provisoire sont lus : trente ans de séances tiennent en quelques centaines de kilo-octets."""
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT ts, value->'adj_close', value->'close', value->'partial' FROM series_archive "
                        "WHERE source = %s AND key = %s AND (%s::timestamptz IS NULL OR ts <= %s) ORDER BY ts",
                        (source, key, until, until))
            return closes_from_values((t, {'adj_close': a, 'close': c, 'partial': p}) for t, a, c, p in cur.fetchall())
        finally:
            conn.close()

    def stats(self) -> Dict[str, dict]:
        """Par source : nombre de points, séries distinctes, premier et dernier instant."""
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT source, count(*), count(DISTINCT key), min(ts), max(ts) FROM series_archive GROUP BY source")
            return {s: {'points': n, 'series': k, 'first': a.isoformat() if a else None, 'last': b.isoformat() if b else None}
                    for s, n, k, a, b in cur.fetchall()}
        finally:
            conn.close()


class MemoryArchiveStore:
    """Même contrat que PgArchiveStore, en mémoire."""

    def __init__(self):
        self.data: Dict[tuple, Row] = {}
        self.partitions: set = set()

    def ensure(self) -> None:
        return None

    def upsert_many(self, rows: Iterable[Row]) -> Dict[str, int]:
        out = {'inserted': 0, 'updated': 0, 'unchanged': 0}
        for row in dedupe(rows):
            ident = (row.source, row.key, row.ts)
            stored = Row(row.source, row.key, row.ts, row.granularity, json.loads(dump(row.value)))
            old = self.data.get(ident)
            if old is None:
                out['inserted'] += 1
            elif old.value != stored.value:
                out['updated'] += 1
            else:
                out['unchanged'] += 1
                continue
            self.data[ident] = stored
            self.partitions.add(row.ts.astimezone(timezone.utc).year)
        return out

    def max_ts(self, source: str) -> Optional[datetime]:
        times = [r.ts for r in self.data.values() if r.source == source]
        return max(times) if times else None

    def latest_by_key(self, source: str) -> Dict[str, datetime]:
        latest: Dict[str, datetime] = {}
        for r in self.data.values():
            if r.source == source and (r.key not in latest or r.ts > latest[r.key]):
                latest[r.key] = r.ts
        return latest

    def rows(self, source: str, key: str, since=None, until=None, limit: int = 1000) -> List[dict]:
        found = sorted((r for r in self.data.values() if r.source == source and r.key == key
                        and (since is None or r.ts >= since) and (until is None or r.ts <= until)), key=lambda r: r.ts)
        return [{'ts': r.ts, 'granularity': r.granularity, 'value': r.value} for r in found[:limit]]

    def closes(self, source: str, key: str, until=None) -> List[tuple]:
        return closes_from_values((r.ts, r.value) for r in self.data.values()
                                  if r.source == source and r.key == key and (until is None or r.ts <= until))

    def stats(self) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for r in self.data.values():
            s = out.setdefault(r.source, {'points': 0, 'keys': set(), 'first': r.ts, 'last': r.ts})
            s['points'] += 1
            s['keys'].add(r.key)
            s['first'], s['last'] = min(s['first'], r.ts), max(s['last'], r.ts)
        return {name: {'points': s['points'], 'series': len(s['keys']), 'first': s['first'].isoformat(),
                       'last': s['last'].isoformat()} for name, s in out.items()}
