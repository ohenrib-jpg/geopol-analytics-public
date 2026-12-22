"""
Flask/modules/pattern_engine/analogues_runner.py
Passage quotidien de l'espace de marché (P1, phase 2, décisions du 17/10/2026) :
- bibliothèque des séances depuis décembre 1998, reconstruite depuis l'archive des prix et rangée dans PostgreSQL
  (`market_situations`, une ligne par séance, réécrite à chaque passage : les clôtures ajustées sont révisées) ;
- analogues de la situation du jour, publiés dans `pattern:analogues:latest` ;
- évaluation glissante le dimanche, ou quand aucune n'existe pour cette version de l'espace :
  `pattern:analogues:evaluation` et `market_analogue_evaluations` (historique des évaluations).

Aucun lecteur : ni OMEGA, ni rapport, ni contexte LLM, ni Trade-Bot ne lisent ces clés (injection suspendue jusqu'à
preuve, décision du 17/10/2026 ; un test le vérifie). L'évaluation est cette preuve, ou son absence ; elle est présentée
à l'auteur du projet avant toute décision.
"""

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

from . import analogues, market_space

logger = logging.getLogger(__name__)

KEY_LATEST = 'pattern:analogues:latest'
KEY_EVALUATION = 'pattern:analogues:evaluation'
LATEST_TTL = 93600                      # 26 h : jusqu'au passage suivant
EVALUATION_TTL = 8 * 86400
INJECTION = ('exclue (décision de l\'auteur du 17/10/2026, option a) : contexte descriptif affiché au Quant-Lab, '
             'n\'entre dans aucun calcul ; l\'évaluation glissante ne montre aucune habileté face à la référence')

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS market_situations (
        day           DATE PRIMARY KEY,
        space_version INT NOT NULL,
        vector        FLOAT8[] NOT NULL,
        coverage      FLOAT NOT NULL,
        vals          JSONB NOT NULL,
        provenance    JSONB NOT NULL,
        outcomes      JSONB NOT NULL,
        computed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market_analogue_evaluations (
        id            SERIAL PRIMARY KEY,
        run_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        space_version INT NOT NULL,
        result        JSONB NOT NULL
    )
    """,
)


def _dump(value) -> str:
    return json.dumps(value, default=str, ensure_ascii=False)


class PgSituationStore:
    """Tables de l'espace de marché. `connect` est injectable ; par défaut DATABASE_URL."""

    _ready = False
    _lock = threading.Lock()

    def __init__(self, connect=None):
        self._connect = connect or self._default_connect
        self._injected = connect is not None

    @staticmethod
    def _default_connect():
        url = os.environ.get('DATABASE_URL', '')
        if not url:
            raise RuntimeError('DATABASE_URL absent : tables de l\'espace de marché inaccessibles')
        import psycopg2
        return psycopg2.connect(url)

    def ensure(self) -> None:
        if PgSituationStore._ready and not self._injected:
            return
        with PgSituationStore._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                for statement in SCHEMA:
                    cur.execute(statement)
                conn.commit()
                if not self._injected:
                    PgSituationStore._ready = True
            finally:
                conn.close()

    def upsert(self, library) -> int:
        if not library:
            return 0
        self.ensure()
        conn = self._connect()
        try:
            from psycopg2.extras import execute_values
            cur = conn.cursor()
            execute_values(
                cur,
                "INSERT INTO market_situations (day, space_version, vector, coverage, vals, provenance, outcomes, "
                "computed_at) VALUES %s ON CONFLICT (day) DO UPDATE SET space_version = EXCLUDED.space_version, "
                "vector = EXCLUDED.vector, coverage = EXCLUDED.coverage, vals = EXCLUDED.vals, "
                "provenance = EXCLUDED.provenance, outcomes = EXCLUDED.outcomes, computed_at = NOW()",
                [(s['day'], s['space_version'], s['vector'], s['coverage'], _dump(s['values']),
                  _dump(s['provenance']), _dump(s['outcomes'])) for s in library],
                template='(%s, %s, %s::float8[], %s, %s::jsonb, %s::jsonb, %s::jsonb, NOW())', page_size=500)
            conn.commit()
            return len(library)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def save_evaluation(self, result: dict) -> None:
        self.ensure()
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("INSERT INTO market_analogue_evaluations (space_version, result) VALUES (%s, %s::jsonb)",
                        (result['space_version'], _dump(result)))
            conn.commit()
        finally:
            conn.close()


def evaluation_summary(result: Optional[dict]) -> Optional[dict]:
    """Ce que la photographie du jour rappelle de la dernière évaluation : habileté par horizon, années gagnées."""
    if not result:
        return None
    horizons = {}
    for h, block in (result.get('horizons') or {}).items():
        overall = block.get('overall') or {}
        horizons[str(h)] = {'n': overall.get('n'), 'n_independent': overall.get('n_independent'),
                            'brier_skill': overall.get('brier_skill'), 'median_skill': overall.get('median_skill'),
                            'years_better': block.get('years_better'), 'years_scored': block.get('years_scored')}
    return {'run_at': result.get('run_at'), 'space_version': result.get('space_version'), 'horizons': horizons,
            'reading': 'habileté > 0 : les analogues prévoient mieux que la référence naïve ; ≤ 0 : pas mieux'}


def _library_summary(library) -> dict:
    comparable = [s for s in library if s['coverage'] >= market_space.MIN_SPACE_COVERAGE]
    return {'days': len(library), 'comparable_days': len(comparable),
            'first_day': library[0]['day'].isoformat() if library else None,
            'first_comparable_day': comparable[0]['day'].isoformat() if comparable else None,
            'last_day': library[-1]['day'].isoformat() if library else None}


def run_and_publish(store=None, situations=None, sink: Optional[Callable] = None, get: Optional[Callable] = None,
                    now: Optional[datetime] = None, evaluate: Optional[bool] = None) -> dict:
    """Un passage. `evaluate` : True force l'évaluation, False l'interdit, None la lance le dimanche ou si aucune
    évaluation de cette version n'existe."""
    started = time.monotonic()
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(timezone.utc).date()
    if store is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()
    if situations is None:
        situations = PgSituationStore()
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    if get is None:
        from Flask.utils.redis_cache import redis_get as get

    report = {'success': True, 'error': None, 'generated_at': now.isoformat(),
              'space_version': market_space.SPACE_VERSION, 'archive_errors': {}, 'evaluated': False, 'persisted': 0}
    data = market_space.load(store, until=today)
    report['archive_errors'] = data.errors
    calendar = data.calendar(end=today)
    if market_space.CALENDAR_SYMBOL in data.errors or not calendar:
        reason = data.errors.get(market_space.CALENDAR_SYMBOL) or 'aucune séance du S&P (SPY) dans l\'archive'
        report.update(success=False, error=f'archive des prix : {reason}')
        sink(KEY_LATEST, {'status': 'unavailable', 'reason': report['error'], 'computed_at': now.isoformat(),
                          'space_version': market_space.SPACE_VERSION, 'injection': INJECTION}, LATEST_TTL)
        return report

    library = market_space.build_library(data, end=today)
    lib = analogues.Library(library)
    current = analogues.current(lib, data.situation(today))

    cached = get(KEY_EVALUATION)
    stale = not cached or cached.get('space_version') != market_space.SPACE_VERSION
    if evaluate or (evaluate is None and (today.weekday() == 6 or stale)):
        result = analogues.evaluate(lib)
        result.update(run_at=now.isoformat(), space_version=market_space.SPACE_VERSION,
                      library=_library_summary(library))
        sink(KEY_EVALUATION, result, EVALUATION_TTL)
        cached, report['evaluated'] = result, True

    errors = []
    try:
        report['persisted'] = situations.upsert(library)
        if report['evaluated']:
            situations.save_evaluation(cached)
    except Exception as exc:
        errors.append(f'persistance PostgreSQL : {type(exc).__name__}: {exc}'[:200])
    if data.errors:
        errors.append(f"séries illisibles : {', '.join(sorted(data.errors))}")
    if errors:
        report.update(success=False, error=' ; '.join(errors))

    payload = {**current, 'space_version': market_space.SPACE_VERSION, 'computed_at': now.isoformat(),
               'injection': INJECTION, 'library': _library_summary(library), 'archive_errors': data.errors,
               'warnings': errors, 'evaluation': evaluation_summary(cached),
               'method': {'k': analogues.K, 'exclude_recent_days': analogues.EXCLUDE_RECENT_DAYS,
                          'min_spacing_days': analogues.MIN_SPACING_DAYS,
                          'min_shared_coverage': market_space.MIN_SPACE_COVERAGE,
                          'significant_move_pct': analogues.SIGNIFICANT_MOVE}}
    sink(KEY_LATEST, payload, LATEST_TTL)
    report.update(status=current['status'], library=payload['library'], seconds=round(time.monotonic() - started, 1))
    return report
