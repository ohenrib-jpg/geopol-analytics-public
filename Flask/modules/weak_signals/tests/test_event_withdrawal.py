"""
Un événement est écrit pendant la journée qu'il lit ; celui du dernier jour relu que la lecture courante ne donne plus est
retiré (décision de l'auteur du 30/11/2026, addendum 130).

Constat : les faux « à surveiller » écrits sur une journée à peine commencée (part de 0 % sur quelques articles, 30/11/2026
à 00:12 UTC) restaient dans `signal_events`, que lit OMEGA (événements actifs et extrêmes d'hier et d'aujourd'hui), même une
fois la journée remplie.

Corpus posé à la main (MemoryMediaStore) ; stockage en mémoire, et PostgreSQL réel avec ARCHIVE_TEST_DATABASE_URL (schéma
propre au test, même fixture que test_signals_pipeline).
"""

from datetime import timedelta

import pytest

from Flask.modules.archive.store import MemoryArchiveStore
from Flask.modules.weak_signals import recorders, registry, runner
from Flask.modules.weak_signals.store import Event, MemorySignalStore
from Flask.modules.weak_signals.tests.test_incomplete_day import TODAY, _corpus
from Flask.modules.weak_signals.tests.test_signals_pipeline import pg, pgstore  # noqa: F401 (fixture)

YESTERDAY = TODAY - timedelta(days=1)
SECTORS = [registry.BY_ID['med.sector_share']]


def _event(day, level='watch', direction='down', subject='sector:energy'):
    return Event('med.sector_share', subject, day, level, direction, -3.0, 1.0, 0.0, 0.0, {}, 1, 3, {'partial': True})


def _run(store, today_articles):
    ctx = _corpus(today_articles=today_articles)
    ctx.archive = MemoryArchiveStore()
    return runner.run(store, ctx, metrics=SECTORS)


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr(recorders, 'SECTOR_WINDOWS', {'energy': 1})
    monkeypatch.setattr(recorders, 'THEME_WINDOWS', {'china': 1})


def _withdraws_the_watch_the_complete_day_does_not_give(store):
    # écrit le 29 sur une journée commencée ; relu le 30 à 00:12, le 29 complet vaut 15 % (écart 0) : plus de niveau
    store.upsert_events([_event(YESTERDAY)])
    report = _run(store, today_articles=3)
    assert store.events() == []                                        # l'ancien code gardait le « watch » du 29
    assert report['withdrawn'] == 1


def test_a_watch_the_complete_day_does_not_give_is_withdrawn():
    _withdraws_the_watch_the_complete_day_does_not_give(MemorySignalStore())


@pg
def test_a_watch_the_complete_day_does_not_give_is_withdrawn_in_postgresql(pgstore):  # noqa: F811
    _withdraws_the_watch_the_complete_day_does_not_give(pgstore)


def test_an_event_of_a_day_not_read_again_stays():
    # le 27 n'est pas le dernier jour relu : son événement n'est ni confirmé ni retiré par ce passage
    store = MemorySignalStore()
    store.upsert_events([_event(TODAY - timedelta(days=3))])
    report = _run(store, today_articles=3)
    assert [e['day'] for e in store.events()] == [TODAY - timedelta(days=3)] and report.get('withdrawn', 0) == 0


def test_an_event_the_reading_still_gives_stays():
    # le jour en cours a la moitié de son volume et aucun article du secteur : 0 sur 50 est une mesure (écart −10 environ),
    # l'événement du jour est réécrit, pas retiré
    store = MemorySignalStore()
    report = _run(store, today_articles=50)
    events = store.events()
    assert [(e['day'], e['level'], e['direction']) for e in events] == [(TODAY, 'watch', 'down')]
    assert report.get('withdrawn', 0) == 0
