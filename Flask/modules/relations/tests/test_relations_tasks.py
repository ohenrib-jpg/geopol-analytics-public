"""Tâches Celery des relations : enchaînement lecture GDELT -> détecteur, sans réseau ni Redis (fonctions injectées)."""

import pytest

pytest.importorskip('celery')

from Flask.tasks import relations_tasks as t   # noqa: E402


STATE = {'ok': True, 'error': None, 'days': [{'day': '2026-10-07'}, {'day': '2026-10-06'}], 'budget_exhausted': False,
         'freshness': {'level': 'ok', 'age_minutes': 12}, 'window': {'days_stored': 90, 'days_valid': 90}}


def run_task(fn, *a, **kw):
    return fn.run(*a, **kw)


@pytest.mark.parametrize('first', ['Flask.tasks.scheduled_tasks', 'Flask.tasks.relations_tasks', 'Flask.celery_app'])
def test_task_modules_import_in_any_order(first):
    """`relations_tasks` importait `_task_dedup` depuis `scheduled_tasks` : importer `scheduled_tasks` en premier (les
    commandes de contrôle du serveur le font) échouait sur un import circulaire. Un processus neuf par ordre d'import."""
    import os
    import subprocess
    import sys
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
    done = subprocess.run([sys.executable, '-c', f'import {first}; print("ok")'], cwd=root, capture_output=True, text=True,
                          timeout=180)
    assert done.returncode == 0 and done.stdout.strip().endswith('ok'), done.stderr[-600:]


def test_routes_and_beat_are_declared():
    from Flask.celery_app import celery_app
    routes = celery_app.conf.task_routes
    assert routes['geopol.relations.collect_gdelt'] == {'queue': 'data'}
    assert routes['geopol.relations.gdelt_backfill'] == {'queue': 'data'}
    import inspect
    from Flask import celery_app as module
    source = inspect.getsource(module)
    assert "'relations-gdelt-hourly'" in source and "'schedule': {'minute': 25}" in source


def test_collect_gdelt_reads_then_detects_and_returns_both(monkeypatch):
    calls = {}

    def fake_gdelt(**kw):
        calls['gdelt'] = kw
        return dict(STATE)

    def fake_shift(gdelt=None, **kw):
        calls['shift'] = gdelt
        return {'ok': True, 'error': None, 'as_of': '2026-10-06', 'shifts': 12, 'corroborated': 1, 'new_events': 2,
                'skipped': None}
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.run_and_publish', fake_gdelt)
    monkeypatch.setattr('Flask.modules.relations.shift_runner.run_and_publish', fake_shift)
    out = run_task(t.collect_gdelt)
    assert calls['gdelt'] == {'catchup_per_run': 15, 'max_seconds': 1200}
    assert calls['shift']['ok'] is True                         # l'état de GDELT est transmis au détecteur
    assert out['success'] is True and out['freshness'] == 'ok' and out['days'] == ['2026-10-07', '2026-10-06']
    assert out['shifts'] == {'as_of': '2026-10-06', 'shifts': 12, 'corroborated': 1, 'new_events': 2, 'skipped': None,
                             'ok': True}


def test_a_detector_crash_never_hides_the_gdelt_report(monkeypatch):
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.run_and_publish', lambda **kw: dict(STATE))

    def boom(**kw):
        raise RuntimeError('détecteur en panne')
    monkeypatch.setattr('Flask.modules.relations.shift_runner.run_and_publish', boom)
    out = run_task(t.collect_gdelt)
    assert out['success'] is True and out['shifts']['ok'] is False and 'en panne' in out['shifts']['error']


def test_a_gdelt_failure_is_reported_and_the_detector_does_not_run(monkeypatch):
    def boom(**kw):
        raise RuntimeError('base inaccessible')
    ran = []
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.run_and_publish', boom)
    monkeypatch.setattr('Flask.modules.relations.shift_runner.run_and_publish', lambda **kw: ran.append(1))
    out = run_task(t.collect_gdelt)
    assert out == {'success': False, 'error': 'base inaccessible'} and ran == []


def test_stale_gdelt_is_reported_as_unsuccessful_but_still_runs_the_detector(monkeypatch):
    stale = dict(STATE, ok=False, error='fichiers GDELT en retard de 680 minutes', freshness={'level': 'stale', 'age_minutes': 680})
    seen = {}
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.run_and_publish', lambda **kw: stale)
    monkeypatch.setattr('Flask.modules.relations.shift_runner.run_and_publish',
                        lambda gdelt=None, **kw: seen.update(gdelt=gdelt) or {'ok': True, 'error': None, 'as_of': None, 'shifts': 0,
                                                                              'corroborated': 0, 'new_events': 0,
                                                                              'skipped': 'trop ancien'})
    out = run_task(t.collect_gdelt)
    assert out['success'] is False and out['freshness'] == 'stale' and seen['gdelt']['ok'] is False
    assert out['shifts']['skipped'] == 'trop ancien'


def test_backfill_requeues_itself_while_days_remain_and_stops_after_eight_chains(monkeypatch):
    state = dict(STATE, budget_exhausted=True)
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.backfill', lambda **kw: state)
    queued = []
    monkeypatch.setattr(t.gdelt_backfill, 'apply_async', lambda **kw: queued.append(kw))
    first = run_task(t.gdelt_backfill, days=90, chain=0)
    assert first['requeued'] is True and queued == [{'kwargs': {'days': 90, 'chain': 1}, 'countdown': 15, 'queue': 'data'}]
    last = run_task(t.gdelt_backfill, days=90, chain=8)
    assert last['requeued'] is False and len(queued) == 1
    monkeypatch.setattr('Flask.modules.relations.gdelt_runner.backfill', lambda **kw: dict(STATE))
    assert run_task(t.gdelt_backfill)['requeued'] is False


UN_REPORT = {'ok': True, 'error': None, 'budget_exhausted': False, 'new_total': 3,
             'resolutions': {'read': 2, 'unparsed': [], 'new_events': 2},
             'meetings': {'read': 4, 'votes': 1, 'inconsistent_votes': 0, 'new_events': 1},
             'state': {'resolution_next': 2830, 'meeting_next': 10225, 'meeting_max_seen': 10224, 'meeting_gaps': 3}}


def test_un_task_is_routed_and_scheduled_twice_a_day():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes['geopol.relations.collect_un_security_council'] == {'queue': 'data'}
    import inspect
    from Flask import celery_app as module
    source = inspect.getsource(module)
    assert "'relations-un-security-council'" in source and "'hour': '7,19', 'minute': 50" in source


def test_collect_un_security_council_reports_and_does_not_requeue_when_the_time_was_enough(monkeypatch):
    seen = {}
    monkeypatch.setattr('Flask.modules.relations.un_runner.run_and_publish', lambda **kw: seen.update(kw) or dict(UN_REPORT))
    requeued = []
    monkeypatch.setattr(t.collect_un_security_council, 'apply_async', lambda **kw: requeued.append(kw))
    out = run_task(t.collect_un_security_council)
    assert seen == {'max_seconds': 1200} and requeued == []
    assert out == {'success': True, 'error': None, 'new_events': 3, 'resolutions': 2, 'meetings': 4,
                   'state': UN_REPORT['state'], 'requeued': False}


def test_collect_un_security_council_requeues_itself_while_time_runs_out_up_to_twelve_times(monkeypatch):
    monkeypatch.setattr('Flask.modules.relations.un_runner.run_and_publish', lambda **kw: dict(UN_REPORT, budget_exhausted=True))
    requeued = []
    monkeypatch.setattr(t.collect_un_security_council, 'apply_async', lambda **kw: requeued.append(kw))
    assert run_task(t.collect_un_security_council)['requeued'] is True
    assert requeued == [{'kwargs': {'chain': 1}, 'countdown': 20, 'queue': 'data'}]
    requeued.clear()
    assert run_task(t.collect_un_security_council, chain=12)['requeued'] is False and requeued == []


def test_a_down_source_is_not_requeued_in_a_loop(monkeypatch):
    monkeypatch.setattr('Flask.modules.relations.un_runner.run_and_publish',
                        lambda **kw: dict(UN_REPORT, ok=False, error='S/PV.1 : panne', budget_exhausted=True))
    requeued = []
    monkeypatch.setattr(t.collect_un_security_council, 'apply_async', lambda **kw: requeued.append(kw))
    out = run_task(t.collect_un_security_council)
    assert out['success'] is False and out['requeued'] is False and requeued == []


def test_collect_un_security_council_never_raises(monkeypatch):
    def boom(**kw):
        raise RuntimeError('base inaccessible')
    monkeypatch.setattr('Flask.modules.relations.un_runner.run_and_publish', boom)
    assert run_task(t.collect_un_security_council) == {'success': False, 'error': 'base inaccessible'}
