"""Délai de démarrage des processus du pool Celery (audit fonctionnel du 17/12/2026, lot 3).

Journal du serveur (A18, 30 jours) : 19 170 « Timed out waiting for UP message » dans geopol-worker. Celery tue un
nouveau processus du pool qui ne s'est pas déclaré prêt dans `worker_proc_alive_timeout`, 4 s par défaut ; le pool de
prefork lit ce réglage dans la configuration de l'application (`celery/concurrency/prefork.py`, `TaskPool.on_start`).

Ce test garde le réglage ; il ne prouve pas son effet. L'effet se mesure sur le serveur, dans le journal : relevé A20,
ou `journalctl -u geopol-worker --since -1d | grep -c "Timed out waiting for UP message"` avant et après le déploiement.
"""
from Flask.celery_app import celery_app


def test_a_slow_pool_process_gets_30_seconds_to_start():
    assert celery_app.conf.worker_proc_alive_timeout >= 30
