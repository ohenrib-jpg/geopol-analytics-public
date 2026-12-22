"""Les print() des tâches Celery au niveau INFO (audit fonctionnel, lot 5).

Journal du serveur (A18, 30 jours) : 602 129 « avertissements » dans geopol-data-worker, presque tous des print()
d'information que Celery range au niveau WARNING par défaut (`worker_redirect_stdouts_level`).

Ce test garde le réglage ; il ne prouve pas son effet. Contrôle sur le serveur, après déploiement :
`journalctl -u geopol-data-worker --since -1h | grep -c "WARNING/ForkPoolWorker.*\\[INFO\\]"` doit tomber à 0.
"""
from Flask.celery_app import celery_app


def test_task_prints_are_logged_as_info():
    assert celery_app.conf.worker_redirect_stdouts_level == 'INFO'
