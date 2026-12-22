"""
Flask/modules/relations/store.py
Stockage des événements de relation : table PostgreSQL `relation_events` (charge utile en JSONB, relue telle quelle pour
le RAG) et `MemoryStore`, de même interface, pour les tests et le développement sans base.

Clé d'unicité (source, source_id, acteur, cible) : un relevé qui repasse sur un acte déjà connu ne le duplique pas.
"""

import json
import logging
import os
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

from Flask.modules.relations.model import RelationEvent, row_to_dict

logger = logging.getLogger(__name__)

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS relation_events (
        id          BIGSERIAL PRIMARY KEY,
        source      VARCHAR(40)  NOT NULL,
        source_id   VARCHAR(200) NOT NULL,
        layer       VARCHAR(24)  NOT NULL,
        kind        VARCHAR(40)  NOT NULL,
        stance      VARCHAR(8)   NOT NULL DEFAULT 'neutral',
        actor       VARCHAR(8)   NOT NULL,
        target      VARCHAR(8)   NOT NULL DEFAULT '*',
        severity    SMALLINT     NOT NULL DEFAULT 2,
        event_date  DATE         NOT NULL,
        title       TEXT         NOT NULL,
        summary     TEXT         NOT NULL DEFAULT '',
        url         TEXT         NOT NULL DEFAULT '',
        payload     JSONB        NOT NULL DEFAULT '{}'::jsonb,
        observed_at TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        UNIQUE (source, source_id, actor, target)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_relev_date ON relation_events (event_date DESC)",
    "CREATE INDEX IF NOT EXISTS idx_relev_pair ON relation_events (actor, target, event_date DESC)",
    "CREATE INDEX IF NOT EXISTS idx_relev_layer ON relation_events (layer, event_date DESC)",
]

COLUMNS = ('id', 'source', 'source_id', 'layer', 'kind', 'stance', 'actor', 'target', 'severity', 'event_date',
           'title', 'summary', 'url', 'payload', 'observed_at')


def _filters(actor, target, layers, kinds, stances, since, until, min_severity, sources=None):
    """Clauses WHERE et paramètres communs aux requêtes de lecture."""
    where, params = ['severity >= %s'], [min_severity]
    if actor:
        where.append('actor = %s'); params.append(actor)
    if target:
        where.append('target = %s'); params.append(target)
    for column, values in (('layer', layers), ('kind', kinds), ('stance', stances), ('source', sources)):
        if values:
            where.append(f'{column} = ANY(%s)'); params.append(list(values))
    if since:
        where.append('event_date >= %s'); params.append(since)
    if until:
        where.append('event_date <= %s'); params.append(until)
    return ' AND '.join(where), params


class PgStore:
    """PostgreSQL. `connect` est injectable (tests sur une base réelle) ; par défaut DATABASE_URL."""

    _ready = False
    _lock = threading.Lock()

    def __init__(self, connect=None):
        self._connect = connect or self._default_connect

    @staticmethod
    def _default_connect():
        url = os.environ.get('DATABASE_URL', '')
        if not url:
            raise RuntimeError('DATABASE_URL absent : la table relation_events est inaccessible')
        import psycopg2
        return psycopg2.connect(url)

    def ensure(self) -> None:
        if PgStore._ready:
            return
        with PgStore._lock:
            if PgStore._ready:
                return
            conn = self._connect()
            try:
                cur = conn.cursor()
                for statement in SCHEMA:
                    cur.execute(statement)
                conn.commit()
                PgStore._ready = True
            finally:
                conn.close()

    def _rows(self, sql: str, params: list) -> List[dict]:
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            return [row_to_dict(dict(zip([d[0] for d in cur.description], r))) for r in cur.fetchall()]
        finally:
            conn.close()

    def insert_many(self, events: Iterable[RelationEvent]) -> int:
        events = list(events)
        if not events:
            return 0
        self.ensure()
        conn = self._connect()
        try:
            from psycopg2.extras import execute_values
            cur = conn.cursor()
            rows = [(e.source, e.source_id, e.layer, e.kind, e.stance, e.actor, e.target, int(e.severity),
                     e.event_date, e.title, e.summary, e.url, json.dumps(e.payload, ensure_ascii=False, default=str))
                    for e in events]
            inserted = execute_values(
                cur,
                "INSERT INTO relation_events (source, source_id, layer, kind, stance, actor, target, severity, "
                "event_date, title, summary, url, payload) VALUES %s "
                "ON CONFLICT (source, source_id, actor, target) DO NOTHING RETURNING id",
                rows, template='(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)', page_size=200, fetch=True)
            conn.commit()
            return len(inserted)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def query(self, actor=None, target=None, layers=None, kinds=None, stances=None, since=None, until=None,
              min_severity=1, limit=200, sources=None) -> List[dict]:
        where, params = _filters(actor, target, layers, kinds, stances, since, until, min_severity, sources)
        # `where` n'est composé que de fragments constants et de %s : les valeurs passent par les paramètres
        return self._rows(f"SELECT {', '.join(COLUMNS)} FROM relation_events WHERE {where} "  # nosec B608
                          "ORDER BY event_date DESC, id DESC LIMIT %s", params + [int(limit)])

    def act_counts(self, layers, until=None) -> List[dict]:
        """Nombre d'ACTES distincts par couche, source et jour : un texte officiel qui vise plusieurs pays occupe plusieurs lignes
        de la table (une par cible) mais ne fait qu'un acte. `until` : dernier jour compté (inclus)."""
        where, params = 'layer = ANY(%s)', [list(layers)]
        if until:
            where += ' AND event_date <= %s'
            params.append(until)
        # `where` n'est composé que de fragments constants et de %s : les valeurs passent par les paramètres
        return self._rows("SELECT layer, source, event_date AS day, COUNT(DISTINCT source_id) AS n FROM relation_events "  # nosec B608
                          f"WHERE {where} GROUP BY layer, source, event_date ORDER BY event_date, layer, source", params)

    def tightening_acts(self, layer: str, since) -> dict:
        """Actes distincts qui durcissent (stance 'tighten') d'une couche depuis `since`, et dernière observation de la
        couche (OMEGA, mesures de sanctions sur 7 jours glissants)."""
        rows = self._rows("SELECT COUNT(DISTINCT CASE WHEN stance = 'tighten' AND event_date >= %s "
                          "THEN source || '|' || source_id END) AS n, MAX(observed_at) AS last "
                          "FROM relation_events WHERE layer = %s", [since, layer])
        row = rows[0] if rows else {}
        return {'acts': int(row.get('n') or 0), 'last_observed': row.get('last')}

    def latest_date(self, source: str) -> Optional[date]:
        rows = self._rows("SELECT MAX(event_date) AS d FROM relation_events WHERE source = %s", [source])
        value = rows[0]['d'] if rows else None
        return date.fromisoformat(value) if value else None

    def source_counts(self) -> Dict[str, dict]:
        rows = self._rows("SELECT source, COUNT(*) AS n, MAX(event_date) AS last FROM relation_events GROUP BY source", [])
        return {r['source']: {'events': r['n'], 'last_event': r['last']} for r in rows}

    def pairs(self, since=None, min_severity=1, limit=500) -> List[dict]:
        where, params = _filters(None, None, None, None, None, since, None, min_severity)
        # même construction : fragments constants, valeurs en paramètres
        return self._rows("SELECT actor, target, COUNT(*) AS n, MAX(severity) AS max_severity, "
                          "SUM(CASE WHEN stance = 'tighten' THEN 1 ELSE 0 END) AS tighten, "
                          "SUM(CASE WHEN stance = 'ease' THEN 1 ELSE 0 END) AS ease "
                          f"FROM relation_events WHERE {where} GROUP BY actor, target "  # nosec B608
                          "ORDER BY n DESC, actor, target LIMIT %s", params + [int(limit)])

    def fetch_after_id(self, last_id: int, limit: int = 1000) -> List[dict]:
        return self._rows(f"SELECT {', '.join(COLUMNS)} FROM relation_events "  # nosec B608 : COLUMNS est constant
                          "WHERE id > %s ORDER BY id ASC LIMIT %s", [int(last_id), int(limit)])


class MemoryStore:
    """Même interface que PgStore, en mémoire."""

    def __init__(self):
        self.rows: List[dict] = []
        self._keys = set()

    def ensure(self) -> None:
        return None

    def insert_many(self, events: Iterable[RelationEvent]) -> int:
        added = 0
        for e in events:
            if e.key() in self._keys:
                continue
            self._keys.add(e.key())
            row = e.to_dict()
            row.update(id=len(self.rows) + 1, observed_at=datetime.now(timezone.utc).isoformat())
            self.rows.append(row)
            added += 1
        return added

    def tightening_acts(self, layer: str, since) -> dict:
        since = since.isoformat() if isinstance(since, date) else since
        rows = [r for r in self.rows if r['layer'] == layer]
        acts = {(r['source'], r['source_id']) for r in rows if r['stance'] == 'tighten' and r['event_date'] >= since}
        return {'acts': len(acts), 'last_observed': max((r['observed_at'] for r in rows), default=None)}

    def _select(self, actor=None, target=None, layers=None, kinds=None, stances=None, since=None, until=None,
                min_severity=1, sources=None) -> List[dict]:
        since = since.isoformat() if isinstance(since, date) else since
        until = until.isoformat() if isinstance(until, date) else until
        out = []
        for r in self.rows:
            if r['severity'] < min_severity or (actor and r['actor'] != actor) or (target and r['target'] != target):
                continue
            if (layers and r['layer'] not in layers) or (kinds and r['kind'] not in kinds) \
                    or (sources and r['source'] not in sources):
                continue
            if (stances and r['stance'] not in stances) or (since and r['event_date'] < since) \
                    or (until and r['event_date'] > until):
                continue
            out.append(r)
        return out

    def query(self, limit=200, **kw) -> List[dict]:
        rows = sorted(self._select(**kw), key=lambda r: (r['event_date'], r['id']), reverse=True)
        return [dict(r) for r in rows[:int(limit)]]

    def act_counts(self, layers, until=None) -> List[dict]:
        until = until.isoformat() if isinstance(until, date) else until
        acts: Dict[tuple, set] = {}
        for r in self.rows:
            if r['layer'] in layers and (not until or r['event_date'] <= until):
                acts.setdefault((r['event_date'], r['layer'], r['source']), set()).add(r['source_id'])
        return [{'layer': layer, 'source': source, 'day': day, 'n': len(ids)}
                for (day, layer, source), ids in sorted(acts.items())]

    def latest_date(self, source: str) -> Optional[date]:
        dates = [r['event_date'] for r in self.rows if r['source'] == source]
        return date.fromisoformat(max(dates)) if dates else None

    def source_counts(self) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for r in self.rows:
            entry = out.setdefault(r['source'], {'events': 0, 'last_event': ''})
            entry['events'] += 1
            entry['last_event'] = max(entry['last_event'], r['event_date'])
        return out

    def pairs(self, since=None, min_severity=1, limit=500) -> List[dict]:
        acc: Dict[tuple, dict] = {}
        for r in self._select(since=since, min_severity=min_severity):
            a = acc.setdefault((r['actor'], r['target']), {'actor': r['actor'], 'target': r['target'], 'n': 0,
                                                           'max_severity': 0, 'tighten': 0, 'ease': 0})
            a['n'] += 1
            a['max_severity'] = max(a['max_severity'], r['severity'])
            a['tighten'] += r['stance'] == 'tighten'
            a['ease'] += r['stance'] == 'ease'
        return sorted(acc.values(), key=lambda a: (-a['n'], a['actor'], a['target']))[:int(limit)]

    def fetch_after_id(self, last_id: int, limit: int = 1000) -> List[dict]:
        return [dict(r) for r in self.rows if r['id'] > last_id][:int(limit)]


def days_ago(n: int, today: Optional[date] = None) -> date:
    return (today or date.today()) - timedelta(days=n)
