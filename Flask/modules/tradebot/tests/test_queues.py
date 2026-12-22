"""
Files Celery du Trade-Bot (décision de l'auteur du 07/11/2026) : ses tâches à l'heure (scan, décisions et gestion des
positions des deux moteurs, valorisation, évaluation, instantané, calibration) ont un worker propre, file `tradebot`,
au lieu d'attendre derrière les tâches longues de la file `data` (2 processus ; `precompute_flux_risk`, jusqu'à 20 min,
et `refresh_local_conflicts`, jusqu'à 25 min, les occupaient tous deux le 07/11 à 0 h 25 UTC, 26 messages en attente).
Les deux moteurs changent de file ensemble. Les lectures lourdes de l'archive restent sur `slow`.
La configuration lue est la vraie (`celery_app.conf`) ; le worker du serveur, lui, se contrôle sur le serveur.
"""

from Flask.celery_app import celery_app

TIMELY = {'periodic_scan', 'build_trigger_context', 'record_recommendation', 'validate_outcomes', 'daily_snapshot',
          'mark_to_market', 'calibrate_confidence', 'v2_decide', 'v2_manage_positions'}
HEAVY = {'compute_inertia', 'omega_bulletin'}


def _route(task):
    return (celery_app.conf.task_routes.get(task) or {}).get('queue')


def test_both_engines_run_on_their_own_queue():
    for name in TIMELY:
        assert _route('geopol.tradebot.' + name) == 'tradebot', name
    for name in HEAVY:
        assert _route('geopol.tradebot.' + name) == 'slow', name


def test_the_scheduler_sends_them_there_too():
    # Les options du planificateur l'emportent sur les routes : chaque entrée doit dire la même file
    for entry in celery_app.conf.beat_schedule.values():
        task = entry['task']
        if task.startswith('geopol.tradebot.'):
            expected = 'tradebot' if task.split('.')[-1] in TIMELY else 'slow'
            assert entry.get('options', {}).get('queue') == expected, task


def test_no_other_task_is_sent_to_the_trade_bot_worker():
    others = [t for t, r in celery_app.conf.task_routes.items()
              if (r or {}).get('queue') == 'tradebot' and not t.startswith('geopol.tradebot.')]
    assert others == []


def test_the_daily_conflict_download_runs_on_the_slow_worker():
    task = 'Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts'
    assert celery_app.conf.beat_schedule['refresh-game-theory-conflicts']['options']['queue'] == 'slow'
    assert _route(task) == 'slow'
