"""Stockage des agrégats journaliers (mémoire ; PostgreSQL si RELATIONS_TEST_DATABASE_URL est défini), plan de lecture,
fraîcheur, passage complet avec état, API `/relations/api/daily` et `/relations/api/status`."""

import os
from datetime import date, datetime, timedelta

import pytest
from flask import Flask

from Flask.modules.relations import gdelt_events as g
from Flask.modules.relations import gdelt_runner as r
from Flask.modules.relations.daily_store import MemoryDailyStore, PgDailyStore
from Flask.modules.relations.routes import create_relations_blueprint
from Flask.modules.relations.tests.helpers import FakeResponse, FakeSession, load_bytes
from Flask.modules.relations.tests.test_gdelt_events import SAMPLE, make_zip

NOW = datetime(2026, 10, 7, 18, 20)
LASTUPDATE = load_bytes('gdelt_lastupdate.txt')          # dernier fichier publié : 7 octobre 2026, 18 h 00


def day_result(day=date(2026, 10, 6), ok=96, expected=96, pairs=None, **kw):
    pairs = {('US', 'IR'): {'n': 4, 'mentions': 9, 'gold': -3.5, 'tone': -12.25, 'q': [1, 0, 2, 1],
                            'codes': {'r04': 2, 'c042': 1}}} if pairs is None else pairs
    return g.DayResult(day=day, pairs=pairs, slots_expected=expected, slots_ok=ok, slots_missing=expected - ok,
                       rows_total=1000, rows_kept=4, **kw)


# ---- stockage ----------------------------------------------------------------------------------------------------

def stores():
    out = [pytest.param(lambda: MemoryDailyStore(), id='memoire')]
    url = os.environ.get('RELATIONS_TEST_DATABASE_URL')
    if url:
        def make():
            import psycopg2
            PgDailyStore._ready = False
            store = PgDailyStore(connect=lambda: psycopg2.connect(url))
            store.ensure()
            conn = psycopg2.connect(url)
            conn.cursor().execute('TRUNCATE relation_daily, relation_daily_coverage')
            conn.commit(); conn.close()
            return store
        out.append(pytest.param(make, id='postgresql'))
    return out


@pytest.fixture(params=stores())
def store(request):
    return request.param()


def test_replace_day_stores_rows_and_coverage(store):
    store.replace_day(day_result())
    rows = store.window(date(2026, 10, 1))
    assert len(rows) == 1
    row = rows[0]
    assert (row['day'], row['actor'], row['target'], row['n_events'], row['n_mentions']) == ('2026-10-06', 'US', 'IR', 4, 9)
    assert row['gold_sum'] == pytest.approx(-3.5) and row['tone_sum'] == pytest.approx(-12.25)
    assert [row['q1'], row['q2'], row['q3'], row['q4']] == [1, 0, 2, 1] and row['codes'] == {'r04': 2, 'c042': 1}
    cov = store.coverage(date(2026, 10, 1))
    assert len(cov) == 1 and cov[0]['day'] == '2026-10-06'
    assert (cov[0]['slots_expected'], cov[0]['slots_ok'], cov[0]['attempts']) == (96, 96, 1)


def test_replacing_a_day_never_counts_it_twice_and_counts_attempts(store):
    store.replace_day(day_result())
    store.replace_day(day_result())
    assert store.window(date(2026, 10, 1))[0]['n_events'] == 4          # remplacé, pas additionné
    assert store.coverage(date(2026, 10, 1))[0]['attempts'] == 2
    store.replace_day(day_result(pairs={('CN', 'JP'): {'n': 1, 'mentions': 1, 'gold': 1.0, 'tone': 0.0, 'q': [1, 0, 0, 0],
                                                       'codes': {}}}))
    rows = store.window(date(2026, 10, 1))
    assert [(x['actor'], x['target']) for x in rows] == [('CN', 'JP')]  # les anciennes lignes du jour ont disparu


def test_window_filters_by_period_and_pair_and_totals_sum(store):
    for back, n in ((1, 2), (2, 3), (40, 5)):
        day = date(2026, 10, 7) - timedelta(days=back)
        store.replace_day(day_result(day=day, pairs={
            ('US', 'IR'): {'n': n, 'mentions': n, 'gold': -1.0 * n, 'tone': -2.0 * n, 'q': [0, 0, n, 0], 'codes': {}},
            ('IR', 'US'): {'n': 1, 'mentions': 1, 'gold': 0.0, 'tone': 0.0, 'q': [1, 0, 0, 0], 'codes': {}}}))
    assert len(store.window(date(2026, 8, 1))) == 6
    assert len(store.window(date(2026, 10, 1))) == 4
    assert len(store.window(date(2026, 8, 1), until=date(2026, 9, 30))) == 2
    assert [x['day'] for x in store.window(date(2026, 8, 1), actor='US', target='IR')] == ['2026-08-28', '2026-10-05', '2026-10-06']
    totals = store.totals(date(2026, 10, 1))
    assert (totals[0]['actor'], totals[0]['target'], totals[0]['n_events'], totals[0]['days']) == ('US', 'IR', 5, 2)
    assert len(store.coverage(date(2026, 10, 1))) == 2 and store.coverage(date(2026, 10, 1))[0]['day'] == '2026-10-05'


# ---- fraîcheur et plan -----------------------------------------------------------------------------------------

def test_freshness_levels():
    assert r.freshness(NOW - timedelta(minutes=20), NOW)['level'] == 'ok'
    assert r.freshness(NOW - timedelta(minutes=r.FRESH_MINUTES), NOW)['level'] == 'ok'
    assert r.freshness(NOW - timedelta(minutes=r.FRESH_MINUTES + 1), NOW)['level'] == 'late'
    assert r.freshness(NOW - timedelta(hours=7), NOW)['level'] == 'stale'
    assert r.freshness(None, NOW) == {'level': 'unknown', 'age_minutes': None, 'latest_slot': None}
    ahead = r.freshness(NOW + timedelta(minutes=9), NOW)              # fichier daté de la fin de son quart d'heure
    assert ahead['level'] == 'ok' and ahead['age_minutes'] == 0


def cov(day, ok=96, expected=96, attempts=1):
    return {'day': day.isoformat(), 'slots_expected': expected, 'slots_ok': ok, 'attempts': attempts}


def test_plan_starts_with_today_and_yesterday_then_catches_up_most_recent_first():
    today = date(2026, 10, 7)
    plan = r.plan_days([], today, catchup_per_run=3)
    assert plan == [today, today - timedelta(1), today - timedelta(2), today - timedelta(3), today - timedelta(4)]


def test_plan_does_not_reread_well_covered_days_but_retries_poor_ones_three_times_at_most():
    today = date(2026, 10, 7)
    rows = [cov(today - timedelta(2)), cov(today - timedelta(3), ok=60, attempts=1),
            cov(today - timedelta(4), ok=60, attempts=3), cov(today - timedelta(5), ok=87)]       # 87/96 = 0,906 : bonne
    plan = r.plan_days(rows, today, catchup_per_run=2)
    assert plan[:2] == [today, today - timedelta(1)]
    assert plan[2:] == [today - timedelta(3), today - timedelta(6)]      # J-3 relu ; J-4 abandonné ; J-5 correct ; J-6 jamais lu


def test_default_catchup_is_fifteen_days_so_the_window_builds_in_six_runs():
    today = date(2026, 10, 7)
    assert r.CATCHUP_PER_RUN == 15 and len(r.plan_days([], today)) == 17
    assert -(-88 // r.CATCHUP_PER_RUN) == 6


def test_plan_stays_inside_the_window_and_with_no_catchup_reads_two_days():
    today = date(2026, 10, 7)
    full = [cov(today - timedelta(n)) for n in range(2, 91)]
    assert r.plan_days(full, today) == [today, today - timedelta(1)]
    assert r.plan_days([], today, window_days=5, catchup_per_run=99) == [today - timedelta(n) for n in range(0, 6)]
    assert r.plan_days([], today, catchup_per_run=0) == [today, today - timedelta(1)]


# ---- passage complet -----------------------------------------------------------------------------------------------

def gdelt_session(lastupdate=LASTUPDATE, slots=None, status=200):
    """Faux GDELT : lastupdate.txt + archives de la fixture ; `slots(url)` peut rendre une réponse particulière."""
    good = make_zip(SAMPLE)

    def handler(url, params):
        if url.endswith('lastupdate.txt'):
            return lastupdate if not isinstance(lastupdate, Exception) else lastupdate
        if slots:
            out = slots(url)
            if out is not None:
                return out
        return good if status == 200 else FakeResponse(status=status)
    return FakeSession(handler)


def days_requested(session):
    return {c[0].rsplit('/', 1)[-1][:8] for c in session.calls if 'export' in c[0]}


def test_first_run_reads_today_yesterday_and_three_older_days():
    store, s = MemoryDailyStore(), gdelt_session()
    state = r.run(store, session=s, now=NOW, catchup_per_run=3, sleep=lambda x: None)
    assert state['ok'] and state['error'] is None and not state['budget_exhausted']
    assert [d['day'] for d in state['days']] == ['2026-10-07', '2026-10-06', '2026-10-05', '2026-10-04', '2026-10-03']
    assert state['freshness'] == {'level': 'ok', 'age_minutes': 20, 'latest_slot': '2026-10-07T18:00:00'}
    today = state['days'][0]
    assert today['slots_expected'] == 73 and today['slots_ok'] == 73       # jusqu'au fichier de 18 h seulement
    assert state['days'][1]['slots_expected'] == 96
    assert state['window'] == {'days_stored': 5, 'days_valid': 5, 'first_day': '2026-10-03', 'last_day': '2026-10-07'}
    assert len(store.coverage()) == 5 and store.window(date(2026, 10, 3))


def test_second_run_recomputes_today_and_yesterday_but_never_a_covered_older_day():
    store = MemoryDailyStore()
    r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=3, sleep=lambda x: None)
    before = {c['day']: c['attempts'] for c in store.coverage()}
    s2 = gdelt_session()
    state = r.run(store, session=s2, now=NOW + timedelta(hours=1), catchup_per_run=3, sleep=lambda x: None)
    assert [d['day'] for d in state['days']] == ['2026-10-07', '2026-10-06', '2026-10-02', '2026-10-01', '2026-09-30']
    assert days_requested(s2) == {'20261007', '20261006', '20261002', '20261001', '20260930'}
    after = {c['day']: c['attempts'] for c in store.coverage()}
    assert after['2026-10-07'] == before['2026-10-07'] + 1 and after['2026-10-05'] == before['2026-10-05']   # J-2 intact
    assert state['window']['days_stored'] == 8


def test_late_files_do_not_double_count_when_a_day_is_reread():
    store = MemoryDailyStore()
    r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=0, sleep=lambda x: None)
    first = [dict(x) for x in store.window(date(2026, 10, 6), date(2026, 10, 6))]
    r.run(store, session=gdelt_session(), now=NOW + timedelta(hours=1), catchup_per_run=0, sleep=lambda x: None)
    assert [dict(x) for x in store.window(date(2026, 10, 6), date(2026, 10, 6))] == first


def test_stale_gdelt_is_declared_down_with_the_age_in_the_message():
    old = b'1 x http://data.gdeltproject.org/gdeltv2/20261007070000.export.CSV.zip\n'
    state = r.run(MemoryDailyStore(), session=gdelt_session(lastupdate=old), now=NOW, catchup_per_run=0,
                  sleep=lambda x: None)
    assert state['freshness']['level'] == 'stale' and state['ok'] is False
    assert 'en retard de 680 minutes' in state['error']


def test_unreadable_lastupdate_is_reported_but_files_are_still_read():
    s = gdelt_session(lastupdate=FakeResponse(status=500))
    state = r.run(MemoryDailyStore(), session=s, now=NOW, catchup_per_run=0, sleep=lambda x: None)
    assert state['freshness']['level'] == 'unknown' and 'error' in state['freshness']
    assert state['ok'] is True
    assert state['days'][0]['slots_expected'] == 73           # repli : maintenant − 20 minutes = 18 h 00


def test_nothing_readable_is_a_failure_and_never_overwrites_stored_days_with_emptiness():
    store = MemoryDailyStore()
    r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=0, sleep=lambda x: None)
    kept = [dict(x) for x in store.window(date(2026, 10, 6), date(2026, 10, 7))]
    state = r.run(store, session=gdelt_session(status=404), now=NOW + timedelta(hours=1), catchup_per_run=0,
                  sleep=lambda x: None)
    assert state['ok'] is False and state['error'] == 'aucun fichier GDELT lu'
    assert all(d.get('skipped') == 'aucun fichier lu' for d in state['days'])
    assert [dict(x) for x in store.window(date(2026, 10, 6), date(2026, 10, 7))] == kept


def test_time_budget_stops_the_run_cleanly():
    state = r.run(MemoryDailyStore(), session=gdelt_session(), now=NOW, max_seconds=-1, sleep=lambda x: None)
    assert state['budget_exhausted'] is True and state['days'] == []


def test_database_failure_is_reported_not_raised():
    class Broken(MemoryDailyStore):
        def coverage(self, since=None):
            raise RuntimeError('connexion refusée')
    state = r.run(Broken(), session=gdelt_session(), now=NOW, sleep=lambda x: None)
    assert state['ok'] is False and 'base inaccessible' in state['error'] and state['days'] == []


def test_a_day_failing_to_store_is_reported_and_the_others_go_on():
    class FlakyStore(MemoryDailyStore):
        def replace_day(self, result):
            if result.day == date(2026, 10, 6):
                raise RuntimeError('écriture refusée')
            super().replace_day(result)
    state = r.run(FlakyStore(), session=gdelt_session(), now=NOW, catchup_per_run=1, sleep=lambda x: None)
    by_day = {d['day']: d for d in state['days']}
    assert 'écriture refusée' in by_day['2026-10-06']['error'] and 'error' not in by_day['2026-10-07']
    assert state['ok'] is True


def test_run_and_publish_writes_the_status_key():
    published = {}
    state = r.run_and_publish(store=MemoryDailyStore(), session=gdelt_session(), now=NOW, catchup_per_run=0,
                              sleep=lambda x: None, sink=lambda k, v, ttl: published.update(key=k, value=v, ttl=ttl))
    assert published['key'] == 'relations:gdelt:status' == r.KEY_STATUS
    assert published['value'] == state and published['ttl'] == r.TTL_STATUS


def test_publication_failure_does_not_break_the_run():
    def sink(k, v, ttl):
        raise RuntimeError('redis hors ligne')
    state = r.run_and_publish(store=MemoryDailyStore(), session=gdelt_session(), now=NOW, catchup_per_run=0,
                              sleep=lambda x: None, sink=sink)
    assert state['ok'] is True


def test_backfill_catches_up_the_requested_number_of_days():
    store = MemoryDailyStore()
    state = r.backfill(store=store, session=gdelt_session(), now=NOW, days=6, sleep=lambda x: None, sink=lambda *a: None)
    assert len(state['days']) == 7 and state['window']['days_stored'] == 7          # J à J-6
    assert state['window']['first_day'] == '2026-10-01'


# ---- API ---------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(create_relations_blueprint())
    daily = MemoryDailyStore()
    today = date.today()
    daily.replace_day(day_result(day=today - timedelta(days=1)))
    daily.replace_day(day_result(day=today - timedelta(days=2), ok=40))             # mal couvert
    daily.replace_day(day_result(day=today - timedelta(days=3), pairs={}))          # bien couvert, sans événement du couple
    app.config['RELATIONS_DAILY_STORE'] = daily
    app.config['RELATIONS_STORE'] = __import__('Flask.modules.relations.store', fromlist=['MemoryStore']).MemoryStore()
    return app.test_client()


def test_daily_api_returns_derived_metrics_and_flags_poorly_covered_days(client):
    body = client.get('/relations/api/daily?actor=us&target=ir&days=10').get_json()
    assert body['success'] and body['actor'] == 'US' and body['target'] == 'IR' and body['count'] == 3
    d3, d2, d1 = body['days']                                      # ordre chronologique
    assert d1['valid'] and d1['events'] == 4 and d1['tone'] == pytest.approx(-3.06) and d1['goldstein'] == pytest.approx(-0.88)
    assert d1['cooperation_share'] == 0.25 and d1['quad'] == [1, 0, 2, 1] and d1['codes'] == {'r04': 2, 'c042': 1}
    assert d2['valid'] is False and d2['coverage'] == pytest.approx(0.42)       # 40 / 96 : ce n'est pas un jour calme
    assert d3['valid'] and d3['events'] == 0 and d3['tone'] is None


def test_daily_api_requires_a_directed_pair_of_country_codes(client):
    for query in ('', '?actor=US', '?target=IR', '?actor=US&target=*', '?actor=USA&target=IR', '?actor=US&target=1R'):
        resp = client.get('/relations/api/daily' + query)
        assert resp.status_code == 400 and resp.get_json()['success'] is False, query


def test_daily_api_caps_the_period(client):
    assert client.get('/relations/api/daily?actor=US&target=IR&days=100000').get_json()['count'] == 3
    assert client.get('/relations/api/daily?actor=US&target=IR&days=abc').get_json()['success'] is True


def test_status_api_carries_the_gdelt_state(client, monkeypatch):
    import Flask.utils.redis_cache as rc
    state = {'ok': True, 'freshness': {'level': 'ok'}}
    monkeypatch.setattr(rc, 'redis_get', lambda key: state if key == 'relations:gdelt:status' else None)
    body = client.get('/relations/api/status').get_json()
    assert body['success'] and body['gdelt'] == state and body['sources'] == {}


def test_status_api_without_redis_still_answers(client, monkeypatch):
    import Flask.utils.redis_cache as rc

    def boom(key):
        raise RuntimeError('redis hors ligne')
    monkeypatch.setattr(rc, 'redis_get', boom)
    body = client.get('/relations/api/status').get_json()
    assert body['success'] and body['gdelt'] == {}


def test_summary_api_returns_both_keys_with_their_dates(client, monkeypatch):
    import Flask.utils.redis_cache as rc
    data = {'relations:summary:latest': {'computed_at': '2026-10-07T12:00:00', 'countries': {}},
            'relations:candidates:latest': {'computed_at': '2026-10-07T12:00:00', 'candidates': []}}
    monkeypatch.setattr(rc, 'redis_get', lambda key: data.get(key))
    body = client.get('/relations/api/summary').get_json()
    assert body['success'] and body['summary']['computed_at'] == '2026-10-07T12:00:00' and body['candidates']['candidates'] == []


def test_summary_api_without_data_or_redis(client, monkeypatch):
    import Flask.utils.redis_cache as rc
    monkeypatch.setattr(rc, 'redis_get', lambda key: None)
    assert client.get('/relations/api/summary').get_json() == {'success': True, 'summary': None, 'candidates': None}

    def boom(key):
        raise RuntimeError('redis hors ligne')
    monkeypatch.setattr(rc, 'redis_get', boom)
    resp = client.get('/relations/api/summary')
    assert resp.status_code == 500 and resp.get_json()['success'] is False


# ---- empreinte du périmètre ---------------------------------------------------------------------------------------------

def test_scope_signature_changes_with_countries_lag_codes_and_version(monkeypatch):
    from Flask.modules.relations import scope
    base = scope.scope_signature()
    assert len(base) == 12 and base == scope.scope_signature()
    assert scope.scope_signature(scope.KEY_COUNTRIES | {'NZ'}) != base                          # un pays de plus
    assert scope.scope_signature(scope.KEY_COUNTRIES - {'US'}) != base                          # un pays de moins
    monkeypatch.setattr(scope, 'MAX_LAG_DAYS', 5)
    assert scope.scope_signature() != base
    monkeypatch.undo()
    monkeypatch.setitem(scope.TRACKED_BASE_CODES, '999', 'code ajouté')
    assert scope.scope_signature() != base
    monkeypatch.undo()
    monkeypatch.setattr(scope, 'AGGREGATION_VERSION', 2)
    assert scope.scope_signature() != base


def test_days_carry_the_signature_of_the_scope_they_were_computed_with():
    from Flask.modules.relations.scope import scope_signature
    store, s = MemoryDailyStore(), gdelt_session()
    r.run(store, session=s, now=NOW, catchup_per_run=0, sleep=lambda x: None)
    assert {c['scope'] for c in store.coverage()} == {scope_signature()}
    narrow = g.compute_day(gdelt_session(), date(2026, 10, 6), scope={'US', 'IR'}, sleep=lambda x: None)
    assert narrow.scope == scope_signature({'US', 'IR'}) != scope_signature()
    assert set(narrow.pairs) <= {('US', 'IR'), ('IR', 'US')}


def test_a_day_computed_with_another_scope_is_replanned_and_not_valid_meanwhile():
    from Flask.modules.relations.scope import scope_signature
    today = date(2026, 10, 7)
    current, other = scope_signature(), scope_signature({'US', 'IR'})
    rows = [dict(cov(today - timedelta(2)), scope=current), dict(cov(today - timedelta(3)), scope=other),
            dict(cov(today - timedelta(4)), scope=other, attempts=3)]       # pas de limite de relectures pour un autre périmètre
    plan = r.plan_days(rows, today, catchup_per_run=3)
    assert plan[2:] == [today - timedelta(3), today - timedelta(4), today - timedelta(5)]
    assert r.is_valid_day(rows[0]) and not r.is_valid_day(rows[1])
    assert r.is_valid_day(cov(today)), 'sans empreinte enregistrée, le jour est jugé sur sa seule couverture'
    assert not r.is_valid_day(dict(cov(today, ok=60), scope=current))


def test_changing_the_scope_makes_the_next_runs_recompute_the_stored_days(monkeypatch):
    from Flask.modules.relations import scope
    store = MemoryDailyStore()
    r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=3, sleep=lambda x: None)
    assert r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=0, sleep=lambda x: None)['window']['days_valid'] == 5
    monkeypatch.setattr(scope, 'KEY_COUNTRIES', scope.KEY_COUNTRIES | {'NZ'})
    monkeypatch.setattr(r, 'scope_signature', scope.scope_signature)
    # hier et aujourd'hui sont relus tout de suite ; les trois jours plus anciens attendent leur tour
    state = r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=0, sleep=lambda x: None)
    assert state['window']['days_valid'] == 2 and state['window']['days_stored'] == 5
    state = r.run(store, session=gdelt_session(), now=NOW, catchup_per_run=3, sleep=lambda x: None)
    assert state['window']['days_valid'] == 5


def test_shift_detector_ignores_days_computed_with_another_scope():
    from Flask.modules.relations.shift_runner import valid_days_of
    from Flask.modules.relations.scope import scope_signature
    cov_rows = [dict(cov(date(2026, 10, 1)), scope=scope_signature()), dict(cov(date(2026, 10, 2)), scope='ancienne'),
                cov(date(2026, 10, 3))]
    assert valid_days_of(cov_rows) == {date(2026, 10, 1), date(2026, 10, 3)}


def test_daily_api_flags_a_day_from_another_scope_as_not_valid():
    day = date.today() - timedelta(days=1)
    app = Flask(__name__)
    app.register_blueprint(create_relations_blueprint())
    daily = MemoryDailyStore()
    res = day_result(day=day)
    res.scope = 'ancienne'
    daily.replace_day(res)
    app.config['RELATIONS_DAILY_STORE'] = daily
    body = app.test_client().get('/relations/api/daily?actor=US&target=IR&days=3').get_json()
    assert body['days'][0]['valid'] is False and body['days'][0]['coverage'] == 1.0


@pytest.mark.skipif(not os.environ.get('RELATIONS_TEST_DATABASE_URL'), reason='nécessite PostgreSQL')
def test_concurrent_replacements_of_the_same_day_never_mix_or_fail():
    """Le passage horaire et le rattrapage peuvent écrire le même jour en même temps : un seul gagne, sans erreur de clé."""
    import threading
    import psycopg2
    url = os.environ['RELATIONS_TEST_DATABASE_URL']
    PgDailyStore._ready = False
    store = PgDailyStore(connect=lambda: psycopg2.connect(url))
    store.ensure()
    conn = psycopg2.connect(url)
    conn.cursor().execute('TRUNCATE relation_daily, relation_daily_coverage')
    conn.commit(); conn.close()
    errors = []

    def pairs(n):
        return {(a, t): {'n': n, 'mentions': n, 'gold': 0.0, 'tone': 0.0, 'q': [n, 0, 0, 0], 'codes': {}}
                for a, t in (('US', 'IR'), ('IR', 'US'), ('CN', 'JP'), ('JP', 'CN'))}

    def writer(n):
        try:
            for _ in range(15):
                store.replace_day(day_result(pairs=pairs(n)))
        except Exception as exc:     # pragma: no cover - ne doit pas arriver
            errors.append(exc)
    threads = [threading.Thread(target=writer, args=(n,)) for n in (1, 2, 3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    rows = store.window(date(2026, 10, 1))
    assert len(rows) == 4 and len({row['n_events'] for row in rows}) == 1        # un seul écrivain a gagné, rien de mêlé
    assert store.coverage(date(2026, 10, 1))[0]['attempts'] == 45
