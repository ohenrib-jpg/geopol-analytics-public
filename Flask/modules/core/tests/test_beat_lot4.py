"""Planificateur allégé pour geopol-worker, et caches qui survivent à un passage manqué (audit fonctionnel, lot 4).

Relevés du serveur (A20, A22, 17/12/2026) : geopol-worker est freiné par son plafond de mémoire et la moitié de ses
arrêts à la limite dure tombent pendant la création de l'application. Décision de l'auteur du 18/12 : alléger le
planificateur pour les tâches qui ne nourrissent ni OMEGA ni le Trade-Bot (leurs clés Redis ne sont lues que par les
pages).

Les durées de vie des instantanés égalaient à peu près l'intervalle du planificateur (séismes : 30 min pour un passage
toutes les 30 min ; stations météo : 35 min ; Safecast : 1 h ; page d'accueil : 10 min). Un seul passage tué suffisait à
vider la carte, à faire répondre la page d'accueil « snapshot_not_ready » (503), ou à faire appeler les stations météo
en direct depuis le site. Avec les anciennes valeurs, les quatre clés échouent à `test_a_cache_outlives_one_missed_run`.

Ces tests gardent la configuration ; ils ne prouvent pas son effet sur le serveur. L'effet se lit dans A20 (arrêts à la
limite dure de geopol-worker, par jour) et A22 (freinages), avant et après le déploiement.
"""
import pytest

from Flask.celery_app import celery_app
from Flask.tasks import scheduled_tasks, snapshot_tasks


def max_gap_s(entry):
    """Plus long écart entre deux passages d'une entrée du planificateur, sur une journée (en secondes)."""
    cron = celery_app.conf.beat_schedule[entry]['schedule']
    times = sorted(h * 60 + m for h in cron.hour for m in cron.minute)
    gaps = [b - a for a, b in zip(times, times[1:])] + [times[0] + 1440 - times[-1]]
    return max(gaps) * 60


@pytest.mark.parametrize('entry, gap', [
    ('homepage-snapshot', 600),
    ('check-alerts', 3600),
    ('map-weather-stations', 3600),
    ('map-earthquakes', 3600),
    ('map-safecast', 7200),
])
def test_lightened_rhythms(entry, gap):
    assert max_gap_s(entry) == gap


@pytest.mark.parametrize('entry, ttl', [
    ('homepage-snapshot', snapshot_tasks.HOMEPAGE_SNAPSHOT_TTL),
    ('map-earthquakes', scheduled_tasks.MAP_EARTHQUAKES_TTL),
    ('map-weather-stations', scheduled_tasks.MAP_WEATHER_STATIONS_TTL),
    ('map-safecast', scheduled_tasks.MAP_SAFECAST_TTL),
])
def test_a_cache_outlives_one_missed_run(entry, ttl):
    """Le passage suivant un passage manqué arrive avant que la donnée précédente n'expire, avec 10 minutes de marge."""
    assert ttl >= 2 * max_gap_s(entry) + 600


def test_a_queued_run_expires_before_the_next_one_is_due():
    """`expires` suit le nouvel intervalle : une tâche restée en file ne s'ajoute pas à la suivante."""
    for entry in ('homepage-snapshot', 'check-alerts', 'map-weather-stations', 'map-earthquakes', 'map-safecast'):
        assert celery_app.conf.beat_schedule[entry]['options']['expires'] <= max_gap_s(entry)


def test_omega_is_left_alone():
    """Le lot ne touche pas les entrées des moteurs : OMEGA garde son passage toutes les 15 minutes."""
    assert max_gap_s('omega-sweep') == 900
