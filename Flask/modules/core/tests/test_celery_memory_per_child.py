"""Recyclage sur la mémoire des processus du profil « data » (audit fonctionnel, lot 5).

Relevés du serveur : geopol-data-worker passe de 3,2 Go à froid (deux enfants d'environ 1,5 Go, A23) à 4,6 Go et 68 %
du temps bloqué 36 minutes après un démarrage (A22), pour un plafond de 4 Go. Un enfant qui dépasse 2 000 000 Ko de pic
de mémoire résidente est remplacé après sa tâche ; les autres profils ne sont pas touchés.

Le réglage dépend de la variable CELERY_WORKER_TYPE lue à l'import : chaque cas tourne dans un processus Python neuf.
Ces tests gardent le réglage ; ils ne prouvent pas son effet. Contrôle sur le serveur, après déploiement : A22
(mémoire et freinage de geopol-data-worker) quelques heures après un démarrage.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


def _limit(worker_type):
    env = {**os.environ, 'PYTHONPATH': str(ROOT)}
    env.pop('CELERY_WORKER_TYPE', None)
    if worker_type is not None:
        env['CELERY_WORKER_TYPE'] = worker_type
    out = subprocess.run([sys.executable, '-c', 'from Flask.celery_app import celery_app; '
                          'print(celery_app.conf.worker_max_memory_per_child)'],
                         capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    return out.stdout.strip().splitlines()[-1]


def test_data_profile_children_are_recycled_above_2_gb():
    assert _limit('data') == '2000000'


@pytest.mark.parametrize('worker_type', ['slow', 'worker', 'llm', 'stream', None])
def test_other_profiles_are_left_alone(worker_type):
    assert _limit(worker_type) == 'None'
