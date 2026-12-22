"""
Ton GDELT des fichiers ouverts (module Relations) : seule source de ton du système depuis que `mode=artlist` n'en porte pas.

Le ton est lu dans `relation_daily` (somme des tons et nombre d'événements par jour et par couple dirigé de pays, périmètre des
pays-clés) : moyenne pondérée par les événements, sur les jours VALIDES (couverture des fichiers ≥ 90 %, même empreinte de
périmètre). Un événement n'est compté qu'une fois par jour (article, couple, famille de faits). Le ton d'un pays est celui des
événements où il est acteur ou cible face à un autre pays-clé : ce n'est ni un ton « intérieur » ni un ton de conflit.

Magasin en mémoire : ces tests prouvent la logique, pas les agrégats de la base du serveur (commande de contrôle dans le PR).
"""
from datetime import date, datetime, timedelta

import pytest

from Flask.modules.relations import tone as tone_module
from Flask.modules.relations.daily_store import MemoryDailyStore
from Flask.modules.relations.gdelt_events import DayResult
from Flask.modules.relations.tone import open_files_tone

TODAY = date(2026, 10, 26)
NOW = datetime(2026, 10, 26, 12, 0)


def pair(n, tone_sum):
    return {'n': n, 'mentions': n * 2, 'gold': 0.0, 'tone': tone_sum, 'q': [0, 0, n, 0], 'codes': {}}


def day(store, back, pairs, ok=96, expected=96, scope=None):
    result = DayResult(day=TODAY - timedelta(days=back), pairs=pairs, slots_expected=expected, slots_ok=ok)
    if scope:
        result.scope = scope
    store.replace_day(result)


def test_the_tone_is_the_event_weighted_mean_over_valid_days():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(10, -30.0), ('US', 'CN'): pair(30, -60.0)})     # −0,75 par événement au total
    day(store, 2, {('FR', 'DE'): pair(60, 0.0)})
    out = open_files_tone(store, now=NOW, days=7)
    assert out['success'] is True and out['n_events'] == 100
    assert out['avg_tone'] == pytest.approx(-0.9)                                    # (−30 − 60 + 0) / 100 : pas la moyenne des moyennes
    assert out['days_used'] == 2 and out['days_expected'] == 7
    assert out['window'] == {'from': '2026-10-20', 'to': '2026-10-26'}


def test_a_country_tone_covers_the_events_where_it_is_actor_or_target():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(10, -30.0), ('DE', 'FR'): pair(10, -10.0), ('US', 'CN'): pair(30, -60.0)})
    out = open_files_tone(store, now=NOW)
    assert out['by_country']['FR'] == {'avg_tone': -2.0, 'n_events': 20}              # (−30 − 10) / 20
    assert out['by_country']['DE'] == {'avg_tone': -2.0, 'n_events': 20}
    assert out['by_country']['US'] == {'avg_tone': -2.0, 'n_events': 30}
    assert 'JP' not in out['by_country']                                              # aucun événement : pas de ton, pas de 0


def test_a_zero_tone_is_a_measure():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(20, 0.0)})
    out = open_files_tone(store, now=NOW)
    assert out['avg_tone'] == 0.0 and out['by_country']['FR']['avg_tone'] == 0.0


def test_a_badly_covered_day_is_ignored_not_counted_as_calm():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(10, -20.0)})
    day(store, 2, {('FR', 'DE'): pair(500, 500.0)}, ok=40)                           # 40 fichiers lus sur 96 : écarté (seuil 90 %)
    out = open_files_tone(store, now=NOW)
    assert out['n_events'] == 10 and out['avg_tone'] == -2.0 and out['days_used'] == 1


def test_a_day_computed_with_another_scope_is_ignored():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(10, -20.0)})
    day(store, 2, {('FR', 'DE'): pair(500, 500.0)}, scope='autrepérimètre')
    assert open_files_tone(store, now=NOW)['n_events'] == 10


def test_days_outside_the_window_are_ignored():
    store = MemoryDailyStore()
    day(store, 1, {('FR', 'DE'): pair(10, -20.0)})
    day(store, 12, {('FR', 'DE'): pair(500, 500.0)})
    assert open_files_tone(store, now=NOW, days=7)['n_events'] == 10


def test_no_valid_day_is_an_absent_tone_with_its_reason():
    out = open_files_tone(MemoryDailyStore(), now=NOW)
    assert out['success'] is True and out['avg_tone'] is None and out['by_country'] == {}
    assert out['n_events'] == 0 and 'aucun jour' in out['reason']


def test_a_valid_day_without_any_event_is_an_absent_tone_not_zero():
    store = MemoryDailyStore()
    day(store, 1, {})
    out = open_files_tone(store, now=NOW)
    assert out['avg_tone'] is None and out['days_used'] == 1 and 'aucun événement' in out['reason']


def test_an_unreachable_store_is_a_failure():
    class Broken:
        def coverage(self, since=None):
            raise RuntimeError('base inaccessible')
    out = open_files_tone(Broken(), now=NOW)
    assert out['success'] is False and 'base inaccessible' in out['error'] and out.get('avg_tone') is None


def test_the_source_is_named():
    assert open_files_tone(MemoryDailyStore(), now=NOW)['source'] == tone_module.SOURCE
