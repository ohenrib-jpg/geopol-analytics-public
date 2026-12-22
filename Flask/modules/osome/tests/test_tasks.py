"""Tâches Celery OSoME : routage du rattrapage et verrou (Flask/tasks/scheduled_tasks.py).

Le rattrapage dure des heures, par tronçons de 15 min. Sur la file `data` (2 places, partagée avec le bot de
trading, les marchés, la sécurité…) il aurait retiré une place à des tâches sensibles au temps : il tourne
sur la file `slow` (tâches lourdes, slow-worker).
"""

import contextlib

import pytest

pytest.importorskip('celery')

from Flask import osome_pipeline as op                      # noqa: E402
from Flask.tasks import scheduled_tasks as st               # noqa: E402

TASK = 'Flask.tasks.scheduled_tasks.backfill_propagation'


class _App:
    config = {'db_manager': object(), 'propagation_detector': object()}

    def app_context(self):
        return contextlib.nullcontext()


class _LockedRedis:
    """Un autre rattrapage tient déjà le verrou."""
    def set(self, *a, **k):
        return False

    def get(self, *a, **k):
        return None

    def delete(self, *a, **k):
        return 0


@pytest.fixture
def requeued(monkeypatch):
    calls = []
    monkeypatch.setattr(st, '_get_app', lambda: _App())
    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    monkeypatch.setattr(op, 'backfill', lambda *a, **k: {'done': False, 'posts': 10, 'dry_run': k.get('dry_run')})
    monkeypatch.setattr(st.backfill_propagation, 'apply_async', lambda **kw: calls.append(kw))
    return calls


def test_backfill_is_routed_to_the_slow_queue_not_data():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes[TASK] == {'queue': 'slow'}
    assert st.BACKFILL_QUEUE == 'slow'


def test_unfinished_backfill_requeues_its_next_chunk_on_the_slow_queue(requeued):
    out = st.backfill_propagation.run('2026-09-01', '2026-09-11', False)
    assert out['success'] is True and out['chained'] is True
    assert requeued == [{'kwargs': {'since': '2026-09-01', 'until': '2026-09-11', 'dry_run': False},
                         'countdown': 30, 'queue': 'slow'}]


def test_simulation_never_requeues(requeued):
    out = st.backfill_propagation.run('2026-09-01', '2026-09-11', True)
    assert out['success'] is True and 'chained' not in out and requeued == []


def test_simulation_ignores_the_backfill_lock_but_a_real_run_respects_it(requeued, monkeypatch):
    monkeypatch.setattr(st, 'redis_conn', lambda: _LockedRedis())
    sim = st.backfill_propagation.run('2026-09-01', '2026-09-11', True)
    assert sim['success'] is True and 'skipped' not in sim            # lecture seule : jamais « déjà en cours »
    real = st.backfill_propagation.run('2026-09-01', '2026-09-11', False)
    assert real.get('skipped') and requeued == []                       # un seul rattrapage réel à la fois


def test_invalid_dates_are_refused(requeued):
    assert st.backfill_propagation.run('2026-09-11', '2026-09-01', False)['success'] is False
    assert st.backfill_propagation.run('demain', '2026-09-01', True)['success'] is False


# ── Simulation des modes de recherche (compare_candidate_modes) ──────────────

COMPARE = 'Flask.tasks.scheduled_tasks.compare_candidate_modes'


@pytest.fixture
def compared(monkeypatch):
    calls = []
    monkeypatch.setattr(st, '_get_app', lambda: _App())

    def fake(detector, db_manager, since, until, sample=200, variants=True):
        calls.append({'since': since, 'until': until, 'sample': sample, 'variants': variants})
        return {'legacy': {}, 'window': {}}
    monkeypatch.setattr(op, 'compare_candidate_modes', fake)
    return calls


def test_comparison_is_registered_and_routed_to_the_slow_queue():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes[COMPARE] == {'queue': 'slow'}
    assert COMPARE in celery_app.tasks, 'le worker ne connaît pas la tâche : il faut le redémarrer après un déploiement'


def test_comparison_runs_with_the_arguments_of_the_command_line(compared):
    out = st.compare_candidate_modes.run('2026-09-25', '2026-10-04', 150)
    assert out['success'] is True and 'window' in out
    assert [(c['since'].date().isoformat(), c['until'].date().isoformat(), c['sample'], c['variants']) for c in compared] == \
        [('2026-09-25', '2026-10-04', 150, True)]


def test_comparison_writes_nothing_and_queues_nothing(compared, monkeypatch):
    monkeypatch.setattr(st.backfill_propagation, 'apply_async', lambda **kw: pytest.fail('aucune tâche ne doit être mise en file'))
    assert st.compare_candidate_modes.run('2026-09-25', '2026-10-04')['success'] is True


def test_comparison_refuses_invalid_dates_and_reports_errors_instead_of_raising(compared, monkeypatch):
    assert st.compare_candidate_modes.run('2026-10-04', '2026-09-25')['success'] is False
    assert st.compare_candidate_modes.run('hier', '2026-09-25')['success'] is False
    assert compared == []

    def boom(*a, **k):
        raise RuntimeError('base indisponible')
    monkeypatch.setattr(op, 'compare_candidate_modes', boom)
    out = st.compare_candidate_modes.run('2026-09-25', '2026-10-04')
    assert out == {'success': False, 'error': 'base indisponible'}


# ── Origine d'un passage d'analyse (beat ou bouton) ──────────────────────────

@pytest.fixture
def analysis_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(st, '_get_app', lambda: _App())
    monkeypatch.setattr(st, '_run_propagation_analysis', lambda app, trigger, max_seconds=1500: calls.append(trigger) or {'success': True})
    monkeypatch.setattr(st, '_build_osome_dashboard_cache', lambda app: None)
    return calls


def test_the_scheduled_analysis_says_beat_and_the_button_says_manual(analysis_calls):
    st.analyze_propagation.run()
    st.analyze_propagation.run(trigger='manual')
    assert analysis_calls == ['beat', 'manual'], "l'état enregistré distingue le passage planifié de celui du bouton"
