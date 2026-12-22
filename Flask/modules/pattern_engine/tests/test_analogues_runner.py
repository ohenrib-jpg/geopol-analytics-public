"""
P1 phase 2 — passage quotidien de l'espace de marché (fonctions nouvelles).

Archive en mémoire, fausse table et faux Redis : la logique de publication, de persistance et d'échec, pas les données
du serveur (commande de contrôle dans la PR).
"""

import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.pattern_engine import analogues_runner, market_space

SOURCE = 'prices:yfinance'
ROOT = Path(__file__).resolve().parents[4]


def _sessions(start, n):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = _sessions(date(2019, 1, 1), 600)


def _store(skip=()):
    store = MemoryArchiveStore()
    rows = []
    for k, symbol in enumerate(market_space.space_symbols()):
        if symbol in skip:
            continue
        base = {'^VIX': 18.0, '^VIX3M': 20.0, '^TNX': 2.5, '^IRX': 1.5, 'EURCHF=X': 1.1}.get(symbol, 100.0)
        for i, d in enumerate(DAYS):
            price = base * (1 + 0.03 * math.sin(i / (29 + k) * 2 * math.pi + k))
            rows.append(Row(SOURCE, symbol, datetime(d.year, d.month, d.day, tzinfo=timezone.utc), 'day',
                            {'close': price, 'adj_close': price}))
    store.upsert_many(rows)
    return store


class _Situations:
    def __init__(self, fail=False):
        self.rows, self.evaluations, self.fail = [], [], fail

    def upsert(self, library):
        if self.fail:
            raise RuntimeError('base injoignable')
        self.rows = list(library)
        return len(library)

    def save_evaluation(self, result):
        self.evaluations.append(result)


def _run(store=None, situations=None, cache=None, now=None, evaluate=None):
    cache = {} if cache is None else cache
    report = analogues_runner.run_and_publish(
        store=store or _store(), situations=situations or _Situations(),
        sink=lambda key, value, ttl: cache.__setitem__(key, value), get=cache.get,
        now=now or datetime(2021, 4, 21, 1, 0, tzinfo=timezone.utc), evaluate=evaluate)   # un mercredi
    return report, cache


def test_a_pass_publishes_the_analogues_of_the_day_and_keeps_the_library():
    situations = _Situations()
    report, cache = _run(situations=situations)
    latest = cache[analogues_runner.KEY_LATEST]
    assert report['success'] is True and latest['status'] == 'ok'
    assert set(latest['horizons']) == set(market_space.HORIZONS)
    assert latest['injection'].startswith('exclue')                  # option a du 17/10/2026
    assert len(situations.rows) == len([d for d in DAYS if d <= date(2021, 4, 21)])
    assert latest['library']['first_comparable_day'] is not None


def test_the_evaluation_runs_when_none_exists_then_only_on_sunday():
    report, cache = _run()
    assert report['evaluated'] is True and analogues_runner.KEY_EVALUATION in cache
    report, cache = _run(cache=cache)                                  # mercredi, évaluation déjà là
    assert report['evaluated'] is False
    report, cache = _run(cache=cache, now=datetime(2021, 4, 25, 5, 0, tzinfo=timezone.utc))   # dimanche
    assert report['evaluated'] is True
    stale = {analogues_runner.KEY_EVALUATION: {**cache[analogues_runner.KEY_EVALUATION], 'space_version': 0}}
    assert _run(cache=stale)[0]['evaluated'] is True                     # autre version de l'espace : refaite


def test_an_unreadable_calendar_is_announced_not_published_as_calm():
    class Broken(MemoryArchiveStore):
        def closes(self, source, key, until=None):
            raise RuntimeError('archive injoignable')

    report, cache = _run(store=Broken())
    assert report['success'] is False and 'archive injoignable' in report['error']
    assert cache[analogues_runner.KEY_LATEST]['status'] == 'unavailable'


def test_a_persistence_failure_is_reported_and_the_analogues_still_published():
    report, cache = _run(situations=_Situations(fail=True))
    assert report['success'] is False and 'persistance' in report['error']
    assert cache[analogues_runner.KEY_LATEST]['status'] == 'ok'
    assert cache[analogues_runner.KEY_LATEST]['warnings']


def test_a_missing_series_lowers_the_coverage_and_says_which_dimension():
    report, cache = _run(store=_store(skip=('EURCHF=X',)))
    latest = cache[analogues_runner.KEY_LATEST]
    assert latest['values']['chf_5d'] is None and latest['provenance']['chf_5d']['status'] == 'absent'
    assert latest['coverage'] < 1.0


def test_no_module_reads_the_analogues_injection_stays_suspended():
    # Décisions du 17/10/2026 : rien n'entre dans OMEGA, les rapports, les contextes LLM ni le Trade-Bot ; option a :
    # contexte descriptif affiché au Quant-Lab, par un seul fichier d'affichage
    allowed = {'Flask/modules/pattern_engine/analogues_runner.py', 'Flask/modules/pattern_engine/routes.py',
               'Flask/tasks/pattern_tasks.py',                        # l'écrivain, la consultation, la tâche
               'static/economic/market-analogues.js'}                 # l'affichage
    readers = []
    for path in list((ROOT / 'Flask').rglob('*.py')) + list((ROOT / 'static').rglob('*.js')) + \
            list((ROOT / 'templates').rglob('*.html')):
        rel = path.relative_to(ROOT).as_posix()
        if rel in allowed or '/tests/' in rel:
            continue
        text = path.read_text(encoding='utf-8', errors='ignore')
        if re.search(r"pattern:analogues|/api/patterns/analogues|analogues_runner|pattern_engine\.analogues", text):
            readers.append(rel)
    assert readers == []


def test_the_display_only_reads_and_says_the_analogues_are_outside_every_calculation():
    js = (ROOT / 'static' / 'economic' / 'market-analogues.js').read_text(encoding='utf-8')
    assert "fetch(API)" in js and not re.search(r"method\s*:|localStorage|sessionStorage|XMLHttpRequest", js)
    assert re.findall(r"window\.(\w+)", js) == ['MarketAnalogues']   # n'expose que l'affichage
    assert "n'entre dans aucun calcul" in analogues_runner.INJECTION and 'aucune habileté' in analogues_runner.INJECTION


def test_the_postgres_library_types_vectors_with_holes_as_float_arrays(monkeypatch):
    # Un vecteur avec des NULL sans type explicite serait du texte (même défaut qu'en phase 1, corrigé par float8[])
    import sys
    import types
    seen = {}
    extras = types.ModuleType('psycopg2.extras')
    extras.execute_values = lambda cur, sql, rows, template=None, page_size=None: seen.update(sql=sql, rows=rows,
                                                                                              template=template)
    monkeypatch.setitem(sys.modules, 'psycopg2', types.ModuleType('psycopg2'))
    monkeypatch.setitem(sys.modules, 'psycopg2.extras', extras)

    class Conn:
        def cursor(self):
            return self

        def execute(self, *a):
            pass

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    store = analogues_runner.PgSituationStore(connect=Conn)
    library = market_space.build_library(market_space.load(_store(skip=('BDRY',))), start=DAYS[300], end=DAYS[301])
    assert store.upsert(library) == 2
    assert '%s::float8[]' in seen['template'] and 'ON CONFLICT (day)' in seen['sql']
    assert None in seen['rows'][0][2]                                    # BDRY absent : trou dans le vecteur
