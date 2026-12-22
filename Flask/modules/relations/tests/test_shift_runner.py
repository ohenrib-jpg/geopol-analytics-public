"""Passage du détecteur : détection, corroboration, enregistrement, candidats, synthèse par pays pour le Trade-Bot."""

import json
from datetime import date, datetime, timedelta, timezone

from Flask.modules.relations import bilateral_shift as bs
from Flask.modules.relations import shift_runner as sr
from Flask.modules.relations.daily_store import MemoryDailyStore
from Flask.modules.relations.gdelt_events import DayResult
from Flask.modules.relations.model import RelationEvent
from Flask.modules.relations.store import MemoryStore
from Flask.modules.relations.tests.helpers import path

NOW = datetime(2026, 10, 7, 12, 0)


def real_daily_store():
    """Magasin journalier rempli avec les agrégats réels des huit couples (fixture) et leur couverture."""
    with open(path('gdelt_daily_pairs_sample.json'), encoding='utf-8') as fh:
        d = json.load(fh)
    by_day = {}
    for day, actor, target, n, gold, tone, q1, q2, q3, q4, codes in d['rows']:
        by_day.setdefault(day, {})[(actor, target)] = {'n': n, 'mentions': n, 'gold': gold, 'tone': tone,
                                                       'q': [q1, q2, q3, q4], 'codes': codes}
    store = MemoryDailyStore()
    for day, expected, ok in d['coverage']:
        store.replace_day(DayResult(day=date.fromisoformat(day), pairs=by_day.get(day, {}), slots_expected=expected,
                                    slots_ok=ok, slots_missing=expected - ok))
    return store


def measure(actor, target, days_before, stance='tighten', layer='trade', kind='tariff', severity=3, sid='M',
            source='federal_register', today=date(2026, 10, 7)):
    return RelationEvent(source=source, source_id=sid, layer=layer, kind=kind, actor=actor,
                         event_date=today - timedelta(days=days_before), title=f'{actor}→{target} {kind}', target=target,
                         stance=stance, severity=severity)


def test_valid_days_need_ninety_percent_of_the_files():
    rows = [{'day': '2026-10-01', 'slots_expected': 96, 'slots_ok': 87},      # 90,6 % : bon
            {'day': '2026-10-02', 'slots_expected': 96, 'slots_ok': 86},      # 89,6 % : écarté
            {'day': '2026-10-03', 'slots_expected': 0, 'slots_ok': 0}]
    assert sr.valid_days_of(rows) == {date(2026, 10, 1)}


def test_uncorroborated_shifts_stay_candidates_and_create_no_event():
    daily, events = real_daily_store(), MemoryStore()
    report = sr.run(daily, events, now=NOW)
    assert report['ok'] and report['as_of'] == '2026-10-06' and report['skipped'] is None
    assert report['shifts'] >= 1 and report['corroborated'] == 0 and report['new_events'] == 0
    assert events.rows == []
    cand = {tuple(c['pair']) + (c['metric'],): c for c in report['candidates']}
    assert cand[('AE', 'IL', 'volume')]['corroborated'] is False and cand[('AE', 'IL', 'volume')]['onset'] == '2026-09-28'
    assert report['summary']['shifts_available'] is True and report['summary']['candidates'] == report['shifts']


def test_a_corroborating_measure_publishes_one_mirrored_event_pair_once():
    daily, events = real_daily_store(), MemoryStore()
    events.insert_many([measure('IL', 'AE', 4, stance='tighten', sid='X1')])           # mesure notable, volume neutre
    first = sr.run(daily, events, now=NOW)
    assert first['corroborated'] == 1 and first['new_events'] == 2
    rows = [r for r in events.rows if r['kind'] == 'bilateral_shift']
    assert {(r['actor'], r['target']) for r in rows} == {('AE', 'IL'), ('IL', 'AE')}
    assert all(r['layer'] == 'diplomacy' and r['payload']['families'] == ['measures'] for r in rows)
    assert sorted(r['payload']['mirror'] for r in rows) == [False, True]
    again = sr.run(daily, events, now=NOW + timedelta(hours=1))
    assert again['corroborated'] == 1 and again['new_events'] == 0                   # même début : même événement
    assert len([r for r in events.rows if r['kind'] == 'bilateral_shift']) == 2
    shown = {tuple(c['pair']): c for c in again['candidates'] if c['metric'] == 'volume'}
    assert shown[('AE', 'IL')]['corroborated'] is True


def test_summary_counts_the_shift_once_and_lists_it_as_a_hot_pair():
    daily, events = real_daily_store(), MemoryStore()
    events.insert_many([measure('IL', 'AE', 4, sid='X1')])
    summary = sr.run(daily, events, now=NOW)['summary']
    assert summary['countries']['AE']['shifts_30d'] == 1 and summary['countries']['IL']['shifts_30d'] == 1   # miroir exclu
    assert len(summary['hot_pairs']) == 1
    hot = summary['hot_pairs'][0]
    assert hot['pair'] == ['AE', 'IL'] and hot['metric'] == 'volume' and hot['date'] == '2026-10-06'
    assert summary['countries']['AE']['against_30d'] == 1 and summary['countries']['IL']['by_30d'] == 1


def test_data_older_than_three_days_produces_nothing_and_says_so():
    report = sr.run(real_daily_store(), MemoryStore(), now=datetime(2026, 10, 12, 12, 0))
    assert report['ok'] and report['as_of'] is None and report['candidates'] == [] and report['shifts'] == 0
    assert 'ne conclut pas' in report['skipped']
    assert report['summary']['shifts_available'] is False and report['summary']['as_of'] is None


def test_an_empty_gdelt_store_is_not_an_error():
    report = sr.run(MemoryDailyStore(), MemoryStore(), now=NOW)
    assert report['ok'] and report['skipped'] and report['summary']['countries'] == {}


def test_detector_failure_is_reported_not_raised_and_the_summary_is_still_built():
    full = real_daily_store()

    class BrokenFull(type(full)):
        def window(self, *a, **kw):
            raise RuntimeError('connexion perdue')
    full.__class__ = BrokenFull
    report = sr.run(full, MemoryStore(), now=NOW)
    assert report['ok'] is False and 'connexion perdue' in report['error']
    assert report['summary'] is not None and report['summary']['shifts_available'] is False


def test_events_store_failure_does_not_raise():
    class DownStore(MemoryStore):
        def query(self, *a, **kw):
            raise RuntimeError('base inaccessible')
    report = sr.run(real_daily_store(), DownStore(), now=NOW)
    assert report['ok'] is False and 'base inaccessible' in report['error'] and report['summary'] is None


def test_summary_by_country_counts_pressure_by_window_and_ignores_general_measures():
    events = MemoryStore()
    events.insert_many([
        measure('US', 'CA', 3, sid='a'),                                                     # sous 7 jours
        measure('US', 'CA', 20, layer='sanction', kind='designation', severity=4, sid='b'),  # sous 30 jours
        measure('US', 'CA', 45, sid='c'),                                                    # hors fenêtre
        measure('CA', 'US', 2, stance='ease', layer='travel', kind='advisory', sid='d', severity=2),
        measure('US', '*', 1, sid='e'),                                                      # générale : ignorée
        measure('GB', 'RU', 1, stance='neutral', layer='sanction', sid='f'),                 # neutre : ni pression ni détente
    ])
    s = sr.build_summary(events, NOW, date(2026, 10, 6), True, 4, {'ok': True, 'freshness': {'level': 'late'}})
    ca, us = s['countries']['CA'], s['countries']['US']
    assert (ca['against_7d'], ca['against_30d'], ca['max_severity_30d']) == (1, 2, 4)
    assert (us['by_30d'], us['eased_30d']) == (2, 1)
    assert 'RU' not in s['countries'] or s['countries']['RU']['against_30d'] == 0
    assert s['gdelt'] == {'ok': True, 'freshness': 'late'} and s['candidates'] == 4 and s['lookback_days'] == 30
    assert s['computed_at'] == NOW.isoformat() and s['as_of'] == '2026-10-06'


def test_summary_age_is_readable_by_the_trade_bot_contract_reader():
    from Flask.modules.tradebot.cache_contract import _extract_age
    s = sr.build_summary(MemoryStore(), datetime(2026, 10, 7, 12, 0), None, False, 0, None)
    now_epoch = datetime(2026, 10, 7, 12, 30, tzinfo=timezone.utc).timestamp()
    assert _extract_age(s, now_epoch) == 1800.0


def test_run_and_publish_writes_candidates_and_summary_keys():
    published = {}
    report = sr.run_and_publish(daily_store=real_daily_store(), events_store=MemoryStore(), now=NOW,
                                gdelt={'ok': True, 'freshness': {'level': 'ok'}},
                                sink=lambda k, v, ttl: published.update({k: (v, ttl)}))
    assert set(published) == {'relations:candidates:latest', 'relations:summary:latest'}
    cands, ttl = published['relations:candidates:latest']
    assert ttl == bs.TTL_CANDIDATES and cands['as_of'] == '2026-10-06' and cands['shifts'] == report['shifts']
    json.dumps(published)
    summary, ttl = published['relations:summary:latest']
    assert ttl == sr.TTL_SUMMARY and summary['gdelt']['ok'] is True


def test_stale_data_keeps_the_previous_candidates_in_redis():
    published = {}
    sr.run_and_publish(daily_store=real_daily_store(), events_store=MemoryStore(), now=datetime(2026, 10, 12, 12, 0),
                       sink=lambda k, v, ttl: published.update({k: v}))
    assert set(published) == {'relations:summary:latest'}              # pas de candidats écrasés par du vide


def test_publication_failure_does_not_raise():
    def sink(k, v, ttl):
        raise RuntimeError('redis hors ligne')
    report = sr.run_and_publish(daily_store=real_daily_store(), events_store=MemoryStore(), now=NOW, sink=sink)
    assert report['ok'] is True
