"""
Médianes du jour (séries de l'archive : transit AIS, indice de stress logistique et ses composantes, ports, marchés) : le jour
en cours ne compte qu'une fois relevée la moitié de son nombre habituel de relevés (décision de l'auteur du 01/12/2026,
addendum 131 : « la moitié donne déjà une tendance »).

Constat (relevé du 01/12/2026, `commande_jour_incomplet_130.sh`) : 24 des 55 événements du transit AIS et 27 des 71 des
composantes de l'indice logistique ne tenaient pas sur la journée complète. La concentration HHI du 29/11 valait 95,6 sur le
premier relevé du jour (écart +5,46, « à surveiller »), 87,5 sur la journée.

Archive posée à la main (MemoryArchiveStore) : six relevés par jour pendant 30 jours ; les écarts attendus sont comptés sur
le papier, z = 0,6745 × (x − 87,5) / 1 (plancher de l'écart absolu médian de la mesure : 1).
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.weak_signals import recorders, registry, runner
from Flask.modules.weak_signals.store import MemorySignalStore

NOW = datetime(2026, 11, 29, 0, 40, tzinfo=timezone.utc)
TODAY = NOW.date()
KEY = 'economic:logistics_stress:history'
SUBJECT = 'system:lsi-hhi_concentration'
HOURS = (0, 4, 8, 12, 16, 20)


def _archive(today_readings, value=95.6):
    rows = []
    for back in range(1, 31):
        day = TODAY - timedelta(days=back)
        for h in HOURS:
            ts = datetime(day.year, day.month, day.day, h, tzinfo=timezone.utc)
            rows.append(Row('redis', KEY, ts, 'instant', {'score': 50.0, 'components': {'hhi_concentration': 87.5}}))
    for h in HOURS[:today_readings]:
        ts = datetime(TODAY.year, TODAY.month, TODAY.day, h, tzinfo=timezone.utc)
        rows.append(Row('redis', KEY, ts, 'instant', {'score': 50.0, 'components': {'hhi_concentration': value}}))
    store = MemoryArchiveStore()
    store.upsert_many(rows)
    return recorders.Context(now=NOW, archive=store)


def _today(obs):
    return [o for o in obs if o.subject == SUBJECT and o.day == TODAY]


def test_the_first_reading_of_the_day_is_not_the_median_of_the_day():
    obs, info = recorders.collect_archive(_archive(today_readings=1))
    assert _today(obs) == []                                       # l'ancien code enregistrait 95,6 pour le 29
    assert info['today_incomplete'][f'log.lsi_component {SUBJECT}'] == {'readings': 1, 'usual': 6}


def test_the_false_watch_of_29_november_is_not_raised():
    obs, _info = recorders.collect_archive(_archive(today_readings=1))
    store = MemorySignalStore()
    store.upsert_observations(obs)
    _summary, events, series = runner.detect_all(store, TODAY, [registry.BY_ID['log.lsi_component']])
    row = next(r for r in series if r['subject'] == SUBJECT)
    # l'ancien code lisait le 29 : z = 0,6745 × 8,1 = 5,46, « à surveiller » ; la lecture porte sur le 28, dans la norme
    assert row['last_day'] == (TODAY - timedelta(days=1)).isoformat() and row['level'] == 'none' and events == []


def test_a_day_with_half_its_readings_counts_and_is_marked_partial():
    obs, info = recorders.collect_archive(_archive(today_readings=3, value=90.0))
    today = _today(obs)
    assert [(o.value, o.n, o.quality.get('partial')) for o in today] == [(90.0, 3, True)]
    assert f'log.lsi_component {SUBJECT}' not in info['today_incomplete']


def test_a_series_read_once_a_day_counts_with_its_one_reading():
    # une valeur par jour au plus (scènes optiques des ports) : un relevé est son volume habituel
    rows = [Row('redis', 'port:occupancy:history', datetime(d.year, d.month, d.day, 9, tzinfo=timezone.utc), 'instant',
                {'global_index': 50.0}) for d in (TODAY - timedelta(days=b) for b in range(0, 20))]
    store = MemoryArchiveStore()
    store.upsert_many(rows)
    obs, info = recorders.collect_archive(recorders.Context(now=NOW, archive=store))
    assert [o.n for o in obs if o.subject == 'system:ports-global' and o.day == TODAY] == [1] and info['today_incomplete'] == {}


@pytest.mark.parametrize('metric', ['soc.fz_global'])
def test_the_last_value_of_the_day_is_not_held(metric):
    # Facteur Z : la dernière valeur du jour est l'état à cette heure (décision de l'auteur du 01/12/2026) ; pas de seuil
    history = [{'recorded_at': (NOW - timedelta(hours=6 * k)).isoformat(), 'value': {'score': 1.0}} for k in range(1, 40)]
    history.append({'recorded_at': NOW.isoformat(), 'value': {'score': 9.0}})
    ctx = recorders.Context(now=NOW, indicator_history=lambda *a: history)
    obs, _info = recorders.collect_facteur_z(ctx)
    assert [(o.value, o.n) for o in obs if o.metric == metric and o.day == TODAY] == [(9.0, 1)]
