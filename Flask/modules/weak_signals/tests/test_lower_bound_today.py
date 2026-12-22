"""
Comptes du jour en cours (`rel.measures_rhythm`, `sys.omega_new_nodes`) : le compte d'une journée commencée est une BORNE
BASSE du compte de la journée (décision de l'auteur du 30/11/2026, addendum 130). Une hausse déjà atteinte est acquise ;
une baisse n'apprend rien avant la fin de la journée : la lecture porte alors sur le dernier jour terminé.

Séries posées à la main (MemorySignalStore) : 40 jours de 9, 10 ou 11 actes (médiane 10, écart absolu médian 1), puis le
jour en cours. Les écarts attendus sont comptés sur le papier : z = 0,6745 × (x − 10) / 1.
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.archive.store import MemoryArchiveStore
from Flask.modules.weak_signals import recorders, registry, runner
from Flask.modules.weak_signals.store import Event, MemorySignalStore, Observation

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
TODAY = NOW.date()
YESTERDAY = TODAY - timedelta(days=1)
METRIC = registry.BY_ID['rel.measures_rhythm']
SUBJECT = 'system:measures-sanction'


def _store(today_count):
    store = MemorySignalStore()
    obs = [Observation(METRIC.id, SUBJECT, TODAY - timedelta(days=back), float((9, 10, 11)[back % 3]), 1, {})
           for back in range(1, 41)]
    obs.append(Observation(METRIC.id, SUBJECT, TODAY, float(today_count), 1, {'partial': True}))
    store.upsert_observations(obs)
    return store


def _row(store):
    _summary, events, series = runner.detect_all(store, TODAY, [METRIC])
    return next(r for r in series if r['subject'] == SUBJECT), events


def test_a_low_count_of_the_day_in_progress_is_not_a_fall():
    # 2 actes à 10:00 UTC : l'ancien code lisait le 30, z = 0,6745 × (2 − 10) = −5,4, « à surveiller » en baisse
    row, events = _row(_store(today_count=2))
    assert row['last_day'] == YESTERDAY.isoformat() and row['level'] == 'none' and events == []
    assert row['today_lower_bound'] is True


def test_a_rise_already_reached_is_read_on_the_day_in_progress():
    # 25 actes à 10:00 UTC : z = 0,6745 × 15 = 10,1, la journée complète ne pourra que l'augmenter
    row, events = _row(_store(today_count=25))
    assert row['last_day'] == TODAY.isoformat() and (row['level'], row['direction']) == ('watch', 'up')
    assert [(e.day, e.level, e.direction) for e in events] == [(TODAY, 'watch', 'up')]
    assert row['z'] == pytest.approx(0.6745 * 15, rel=1e-3)


def test_the_event_of_the_day_in_progress_goes_when_the_count_gives_no_rise():
    # un événement du 30 écrit plus tôt (relevé révisé à la baisse depuis) : le jour en cours n'a plus d'événement
    store = _store(today_count=2)
    store.upsert_events([Event(METRIC.id, SUBJECT, TODAY, 'watch', 'up', 3.0, 1.0, 15.0, 15.0, {}, 1, 3, {'partial': True})])
    ctx = recorders.Context(now=NOW, archive=MemoryArchiveStore())
    report = runner.run(store, ctx, metrics=[METRIC])
    assert store.events() == []                    # l'ancien code réécrivait l'événement du 30 en « watch » en baisse
    assert report['withdrawn'] == 1


def test_only_the_counts_of_the_day_are_lower_bounds():
    flagged = {m.id for m in registry.METRICS if m.lower_bound_today}
    assert flagged == {'rel.measures_rhythm', 'sys.omega_new_nodes'}
