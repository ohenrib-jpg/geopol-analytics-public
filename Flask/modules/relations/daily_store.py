"""
Flask/modules/relations/daily_store.py
Agrégats journaliers GDELT par couple dirigé de pays : tables PostgreSQL `relation_daily` (une ligne par jour, acteur,
cible) et `relation_daily_coverage` (une ligne par jour : fichiers GDELT lus sur fichiers attendus). `MemoryDailyStore`
a la même interface, pour les tests et le développement sans base.

Un jour est REMPLACÉ en entier (suppression puis insertion dans une transaction) : relire un jour ne peut pas le
compter deux fois. La couverture est la condition de validité d'un jour pour le détecteur de bascule.
"""

import json
import logging
import threading
from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from Flask.modules.relations.gdelt_events import DayResult
from Flask.modules.relations.model import row_to_dict
from Flask.modules.relations.store import PgStore

logger = logging.getLogger(__name__)

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS relation_daily (
        day        DATE             NOT NULL,
        actor      VARCHAR(2)       NOT NULL,
        target     VARCHAR(2)       NOT NULL,
        n_events   INTEGER          NOT NULL,
        n_mentions INTEGER          NOT NULL,
        gold_sum   DOUBLE PRECISION NOT NULL,
        tone_sum   DOUBLE PRECISION NOT NULL,
        q1         INTEGER          NOT NULL DEFAULT 0,
        q2         INTEGER          NOT NULL DEFAULT 0,
        q3         INTEGER          NOT NULL DEFAULT 0,
        q4         INTEGER          NOT NULL DEFAULT 0,
        codes      JSONB            NOT NULL DEFAULT '{}'::jsonb,
        PRIMARY KEY (day, actor, target)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_reldaily_pair ON relation_daily (actor, target, day DESC)",
    """
    CREATE TABLE IF NOT EXISTS relation_daily_coverage (
        day            DATE        PRIMARY KEY,
        slots_expected INTEGER     NOT NULL,
        slots_ok       INTEGER     NOT NULL,
        slots_missing  INTEGER     NOT NULL DEFAULT 0,
        slots_error    INTEGER     NOT NULL DEFAULT 0,
        rows_total     INTEGER     NOT NULL DEFAULT 0,
        rows_kept      INTEGER     NOT NULL DEFAULT 0,
        attempts       INTEGER     NOT NULL DEFAULT 1,
        computed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # empreinte du périmètre et des règles d'agrégation du jour (voir scope.scope_signature)
    "ALTER TABLE relation_daily_coverage ADD COLUMN IF NOT EXISTS scope VARCHAR(16) NOT NULL DEFAULT ''",
]

DAILY_COLUMNS = ('day', 'actor', 'target', 'n_events', 'n_mentions', 'gold_sum', 'tone_sum', 'q1', 'q2', 'q3', 'q4',
                 'codes')
COVERAGE_COLUMNS = ('day', 'slots_expected', 'slots_ok', 'slots_missing', 'slots_error', 'rows_total', 'rows_kept',
                    'attempts', 'computed_at', 'scope')


def _daily_row(day: date, actor: str, target: str, p: dict) -> dict:
    return {'day': day.isoformat(), 'actor': actor, 'target': target, 'n_events': p['n'], 'n_mentions': p['mentions'],
            'gold_sum': round(p['gold'], 3), 'tone_sum': round(p['tone'], 3), 'q1': p['q'][0], 'q2': p['q'][1],
            'q3': p['q'][2], 'q4': p['q'][3], 'codes': dict(p['codes'])}


class PgDailyStore:
    """PostgreSQL. `connect` est injectable (tests sur une base réelle) ; par défaut DATABASE_URL."""

    _ready = False
    _lock = threading.Lock()

    def __init__(self, connect=None):
        self._connect = connect or PgStore._default_connect

    def ensure(self) -> None:
        if PgDailyStore._ready:
            return
        with PgDailyStore._lock:
            if PgDailyStore._ready:
                return
            conn = self._connect()
            try:
                cur = conn.cursor()
                for statement in SCHEMA:
                    cur.execute(statement)
                conn.commit()
                PgDailyStore._ready = True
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

    def replace_day(self, result: DayResult) -> None:
        self.ensure()
        conn = self._connect()
        try:
            from psycopg2.extras import execute_values
            cur = conn.cursor()
            # un seul écrivain par jour à la fois (passage horaire et rattrapage peuvent se chevaucher) : sans ce verrou,
            # la seconde transaction réinsérerait des clés que la première vient de valider
            cur.execute('SELECT pg_advisory_xact_lock(%s)', [int(result.day.strftime('%Y%m%d'))])
            cur.execute('DELETE FROM relation_daily WHERE day = %s', [result.day])
            rows = [(result.day, a, t, p['n'], p['mentions'], round(p['gold'], 3), round(p['tone'], 3), p['q'][0],
                     p['q'][1], p['q'][2], p['q'][3], json.dumps(p['codes'])) for (a, t), p in result.pairs.items()]
            if rows:
                execute_values(cur, 'INSERT INTO relation_daily (day, actor, target, n_events, n_mentions, gold_sum, '
                                    'tone_sum, q1, q2, q3, q4, codes) VALUES %s', rows,
                               template='(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)', page_size=500)
            cur.execute(
                'INSERT INTO relation_daily_coverage (day, slots_expected, slots_ok, slots_missing, slots_error, '
                'rows_total, rows_kept, scope) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) '
                'ON CONFLICT (day) DO UPDATE SET slots_expected = EXCLUDED.slots_expected, slots_ok = EXCLUDED.slots_ok, '
                'slots_missing = EXCLUDED.slots_missing, slots_error = EXCLUDED.slots_error, '
                'rows_total = EXCLUDED.rows_total, rows_kept = EXCLUDED.rows_kept, scope = EXCLUDED.scope, '
                'attempts = relation_daily_coverage.attempts + 1, computed_at = NOW()',
                [result.day, result.slots_expected, result.slots_ok, result.slots_missing, result.slots_error,
                 result.rows_total, result.rows_kept, result.scope])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def coverage(self, since: Optional[date] = None) -> List[dict]:
        return self._rows(f"SELECT {', '.join(COVERAGE_COLUMNS)} FROM relation_daily_coverage "  # nosec B608 : constantes
                          "WHERE day >= %s ORDER BY day", [since or date(2000, 1, 1)])

    def window(self, since: date, until: Optional[date] = None, actor: Optional[str] = None,
               target: Optional[str] = None) -> List[dict]:
        where, params = ['day >= %s', 'day <= %s'], [since, until or date(2999, 1, 1)]
        if actor:
            where.append('actor = %s'); params.append(actor)
        if target:
            where.append('target = %s'); params.append(target)
        return self._rows(f"SELECT {', '.join(DAILY_COLUMNS)} FROM relation_daily "  # nosec B608 : fragments constants
                          f"WHERE {' AND '.join(where)} ORDER BY day, actor, target", params)

    def totals(self, since: date, limit: int = 200) -> List[dict]:
        return self._rows("SELECT actor, target, SUM(n_events) AS n_events, SUM(n_mentions) AS n_mentions, "
                          "SUM(gold_sum) AS gold_sum, SUM(tone_sum) AS tone_sum, COUNT(*) AS days "
                          "FROM relation_daily WHERE day >= %s GROUP BY actor, target "
                          "ORDER BY n_events DESC, actor, target LIMIT %s", [since, int(limit)])


class MemoryDailyStore:
    """Même interface que PgDailyStore, en mémoire."""

    def __init__(self):
        self.days: Dict[str, List[dict]] = {}
        self.cov: Dict[str, dict] = {}

    def ensure(self) -> None:
        return None

    def replace_day(self, result: DayResult) -> None:
        key = result.day.isoformat()
        self.days[key] = [_daily_row(result.day, a, t, p) for (a, t), p in result.pairs.items()]
        previous = self.cov.get(key, {}).get('attempts', 0)
        self.cov[key] = {'day': key, 'slots_expected': result.slots_expected, 'slots_ok': result.slots_ok,
                         'slots_missing': result.slots_missing, 'slots_error': result.slots_error,
                         'rows_total': result.rows_total, 'rows_kept': result.rows_kept, 'attempts': previous + 1,
                         'computed_at': datetime.now(timezone.utc).isoformat(), 'scope': result.scope}

    def coverage(self, since: Optional[date] = None) -> List[dict]:
        floor = (since or date(2000, 1, 1)).isoformat()
        return [dict(v) for k, v in sorted(self.cov.items()) if k >= floor]

    def window(self, since: date, until: Optional[date] = None, actor: Optional[str] = None,
               target: Optional[str] = None) -> List[dict]:
        lo, hi = since.isoformat(), (until or date(2999, 1, 1)).isoformat()
        out = []
        for key in sorted(self.days):
            if lo <= key <= hi:
                out.extend(dict(r) for r in sorted(self.days[key], key=lambda r: (r['actor'], r['target']))
                           if (not actor or r['actor'] == actor) and (not target or r['target'] == target))
        return out

    def totals(self, since: date, limit: int = 200) -> List[dict]:
        acc: Dict[tuple, dict] = {}
        for r in self.window(since):
            a = acc.setdefault((r['actor'], r['target']), {'actor': r['actor'], 'target': r['target'], 'n_events': 0,
                                                           'n_mentions': 0, 'gold_sum': 0.0, 'tone_sum': 0.0, 'days': 0})
            a['n_events'] += r['n_events']; a['n_mentions'] += r['n_mentions']
            a['gold_sum'] += r['gold_sum']; a['tone_sum'] += r['tone_sum']; a['days'] += 1
        return sorted(acc.values(), key=lambda a: (-a['n_events'], a['actor'], a['target']))[:int(limit)]
