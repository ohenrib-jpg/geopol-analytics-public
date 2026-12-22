"""Détecteur de bascule bilatérale : séries, écart robuste, persistance, couverture, éligibilité, corroboration, événements.
Fixture réelle : agrégats journaliers GDELT de huit couples (9 juillet - 7 octobre 2026) tirés d'un rattrapage de 90 jours."""

import json
import random
from datetime import date, timedelta

import pytest

from Flask.modules.relations import bilateral_shift as bs
from Flask.modules.relations.model import KINDS, LAYERS, STANCES, RelationEvent
from Flask.modules.relations.store import MemoryStore
from Flask.modules.relations.tests.helpers import path

T0 = date(2026, 10, 6)


def load_pairs():
    with open(path('gdelt_daily_pairs_sample.json'), encoding='utf-8') as fh:
        d = json.load(fh)
    rows = [{'day': r[0], 'actor': r[1], 'target': r[2], 'n_events': r[3], 'gold_sum': r[4], 'tone_sum': r[5],
             'codes': r[10]} for r in d['rows']]
    valid = {date.fromisoformat(c[0]) for c in d['coverage'] if c[2] / c[1] >= 0.9}
    return rows, valid


REAL_ROWS, REAL_VALID = load_pairs()


def synth(values, pair=('FR', 'DE'), end=T0, gold=0.0, codes=None):
    """Lignes d'un couple : `values[i]` événements le jour end − (len − 1 − i) ; `codes(i)` -> compteurs de codes ; `gold(i)`
    -> Goldstein moyen du jour. Tous les jours sont couverts."""
    rows, days = [], len(values)
    for i, n in enumerate(values):
        day = end - timedelta(days=days - 1 - i)
        g = gold(i) if callable(gold) else gold
        rows.append({'day': day.isoformat(), 'actor': pair[0], 'target': pair[1], 'n_events': n, 'gold_sum': g * n,
                     'codes': (codes(i) if codes else {})})
    valid = {end - timedelta(days=k) for k in range(days)}
    return rows, valid


def weekly_noise(days, base=20, weekend=6, seed=7):
    rnd = random.Random(seed)
    out = []
    for i in range(days):
        day = T0 - timedelta(days=days - 1 - i)
        mean = weekend if day.weekday() >= 5 else base
        out.append(max(0, int(mean * (0.8 + 0.4 * rnd.random()))))
    return out


def hits(rows, valid, end):
    return [(s.pair, s.metric) for s in bs.detect(rows, valid, end)]


# ---- séries --------------------------------------------------------------------------------------------------------

def test_build_series_adds_both_directions_into_one_unordered_pair():
    rows = [{'day': '2026-10-01', 'actor': 'US', 'target': 'IR', 'n_events': 3, 'gold_sum': -6.0, 'codes': {'c057': 1}},
            {'day': '2026-10-01', 'actor': 'IR', 'target': 'US', 'n_events': 2, 'gold_sum': -1.0, 'codes': {'c057': 2, 'c161': 1}},
            {'day': date(2026, 10, 2), 'actor': 'IR', 'target': 'US', 'n_events': 1, 'gold_sum': 0.5, 'codes': {}}]
    s = bs.build_series(rows)
    assert list(s) == [('IR', 'US')]
    d1 = s[('IR', 'US')][date(2026, 10, 1)]
    assert (d1.n, d1.gold, dict(d1.codes)) == (5, -7.0, {'c057': 3, 'c161': 1})
    assert s[('IR', 'US')][date(2026, 10, 2)].n == 1
    assert bs.unordered('US', 'IR') == bs.unordered('IR', 'US') == ('IR', 'US')


def test_robust_center_is_not_pulled_by_outliers():
    med, sigma = bs.robust_center([10, 11, 9, 10, 12, 10, 500])
    assert med == 10 and sigma == pytest.approx(1.4826 * 1)


def test_last_valid_day_never_returns_today_nor_stale_data():
    valid = {date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)}
    assert bs.last_valid_day(valid, date(2026, 10, 7)) == date(2026, 10, 6)       # aujourd'hui est partiel
    assert bs.last_valid_day({date(2026, 10, 4)}, date(2026, 10, 7)) == date(2026, 10, 4)       # 3 jours : accepté
    assert bs.last_valid_day({date(2026, 10, 3)}, date(2026, 10, 7)) is None                    # 4 jours : trop ancien
    assert bs.last_valid_day(set(), date(2026, 10, 7)) is None


# ---- cas synthétiques ----------------------------------------------------------------------------------------------

def test_a_stable_weekly_pattern_never_alarms_even_though_weekends_are_three_times_lower():
    rows, valid = synth(weekly_noise(80))
    assert bs.build_series(rows)
    for back in range(0, 15):
        assert hits(rows, valid, T0 - timedelta(days=back)) == [], back


def test_a_sustained_fivefold_rise_is_detected_and_dated_from_its_onset():
    values = weekly_noise(80)
    for i in range(1, 6):                                    # cinq derniers jours : ×5
        values[-i] = 100
    rows, valid = synth(values)
    found = bs.detect(rows, valid, T0)
    assert [(s.pair, s.metric, s.direction) for s in found] == [(('DE', 'FR'), 'volume', 'neutral')]
    s = found[0]
    assert s.z >= bs.Z_MIN and s.value >= 2 * s.baseline and s.window == 7
    assert T0 - timedelta(days=4) <= s.onset <= T0          # le début est daté dans les jours élevés
    # le même écart, relu les jours suivants, garde le même début : c'est un seul événement, pas un par jour
    later = synth(values + [100, 100], end=T0 + timedelta(days=2))
    again = bs.detect(later[0], later[1], T0 + timedelta(days=2))
    assert again and again[0].onset == s.onset


def test_a_one_day_spike_is_not_a_shift_because_it_does_not_persist():
    values = weekly_noise(80)
    values[-1] = 600                                         # un seul jour : un fait repris par des dizaines de journaux
    rows, valid = synth(values)
    res = bs.evaluate(bs.build_series(rows)[('DE', 'FR')], valid, 'volume', T0)
    assert res['z'] > bs.Z_MIN and res['value'] >= 600 and res['hit'] is False


def test_a_day_with_incomplete_gdelt_coverage_makes_the_window_unevaluable_not_calm():
    values = weekly_noise(80)
    for i in range(1, 6):
        values[-i] = 100
    rows, valid = synth(values)
    series = bs.build_series(rows)[('DE', 'FR')]
    assert bs.evaluate(series, valid, 'volume', T0)['hit'] is True
    assert bs.evaluate(series, valid - {T0 - timedelta(days=2)}, 'volume', T0) is None
    assert bs.detect(rows, valid - {T0 - timedelta(days=2)}, T0) == []


def test_too_short_a_history_is_not_judged():
    rows, valid = synth([20] * 20 + [100] * 5)
    assert bs.detect(rows, valid, T0) == []


def test_pairs_with_little_traffic_are_not_evaluated():
    rows, valid = synth([1] * 80)
    series = bs.build_series(rows)[('DE', 'FR')]
    assert bs._eligible(series, valid, T0) is False
    rows2, valid2 = synth([1] * 75 + [40] * 5)
    assert bs.detect(rows2, valid2, T0) == []


def test_rare_codes_need_an_absolute_floor_and_persistence():
    base = weekly_noise(80)
    last = len(base)
    # sept actes sur quatre jours : persistant, assez loin de l'historique vide, mais sous le plancher absolu de 8
    seven = {last - 1: {'c057': 2}, last - 2: {'c057': 2}, last - 3: {'c057': 2}, last - 4: {'c062': 1}}
    rows, valid = synth(base, codes=lambda i: seven.get(i, {}))
    res = bs.evaluate(bs.build_series(rows)[('DE', 'FR')], valid, 'cooperation', T0)
    assert res['value'] == 7 and res['z'] >= bs.Z_MIN and res['hit'] is False
    eight = dict(seven)
    eight[last - 4] = {'c062': 2}
    rows, valid = synth(base, codes=lambda i: eight.get(i, {}))
    found = [s for s in bs.detect(rows, valid, T0) if s.metric == 'cooperation']
    assert len(found) == 1 and found[0].direction == 'ease' and found[0].value == 8
    # huit actes le même jour : pas de persistance, donc pas de bascule
    one_day = {last - 1: {'c057': 8}}
    rows, valid = synth(base, codes=lambda i: one_day.get(i, {}))
    assert [s for s in bs.detect(rows, valid, T0) if s.metric == 'cooperation'] == []


def test_ruptures_are_read_as_tightening():
    base = weekly_noise(80)
    many = {len(base) - k: {'c163': 2, 'c161': 1} for k in (1, 2, 3, 4)}
    rows, valid = synth(base, codes=lambda i: many.get(i, {}))
    found = [s for s in bs.detect(rows, valid, T0) if s.metric == 'rupture']
    assert len(found) == 1 and found[0].direction == 'tighten'


def test_tone_shift_is_signed_and_needs_a_real_change_in_goldstein_units():
    base = weekly_noise(80, base=25, weekend=12)
    down, valid = synth(base, gold=lambda i: -3.0 if i >= len(base) - 7 else 1.0)
    found = [s for s in bs.detect(down, valid, T0) if s.metric == 'tone']
    assert len(found) == 1 and found[0].direction == 'tighten' and found[0].z < 0 and found[0].value == pytest.approx(-3.0, abs=0.01)
    up, valid = synth(base, gold=lambda i: 4.0 if i >= len(base) - 7 else 0.5)
    found = [s for s in bs.detect(up, valid, T0) if s.metric == 'tone']
    assert len(found) == 1 and found[0].direction == 'ease' and found[0].z > 0
    small, valid = synth(base, gold=lambda i: 1.4 if i >= len(base) - 7 else 1.0)
    assert [s for s in bs.detect(small, valid, T0) if s.metric == 'tone'] == []        # écart de 0,4 : sous le seuil


# ---- données réelles ------------------------------------------------------------------------------------------------

def by_pair_metric(shifts):
    return {(s.pair, s.metric): s for s in shifts}


def test_real_data_uae_israel_volume_jump_is_a_single_dated_shift():
    found = by_pair_metric(bs.detect(REAL_ROWS, REAL_VALID, T0))
    s = found[(('AE', 'IL'), 'volume')]
    assert s.z >= 8 and s.value > 20 * s.baseline and s.onset == date(2026, 9, 28) and s.direction == 'neutral'
    earlier = by_pair_metric(bs.detect(REAL_ROWS, REAL_VALID, date(2026, 10, 3)))
    assert earlier[(('AE', 'IL'), 'volume')].onset == date(2026, 9, 28)          # même début : un seul événement


def test_real_data_iran_saudi_ruptures_and_cuba_us_tone_and_us_venezuela_volume():
    r = by_pair_metric(bs.detect(REAL_ROWS, REAL_VALID, date(2026, 9, 18)))
    assert r[(('IR', 'SA'), 'rupture')].direction == 'tighten' and r[(('IR', 'SA'), 'rupture')].onset == date(2026, 9, 16)
    cu = by_pair_metric(bs.detect(REAL_ROWS, REAL_VALID, date(2026, 9, 20)))[(('CU', 'US'), 'tone')]
    assert cu.direction == 'tighten' and cu.onset == date(2026, 9, 20) and cu.z <= -4
    ve = by_pair_metric(bs.detect(REAL_ROWS, REAL_VALID, date(2026, 9, 25)))[(('US', 'VE'), 'volume')]
    assert ve.onset == date(2026, 9, 21)


def test_real_data_the_us_canada_trade_war_is_background_not_a_shift():
    """Les échanges États-Unis–Canada sont déjà au plus haut depuis des mois : trois semaines sans écart, le système ne
    prétend pas voir une bascule (le décret du 14 septembre se lit dans les mesures, pas dans ce détecteur)."""
    for back in range(0, 22):
        end = T0 - timedelta(days=back)
        got = [pm for pm in hits(REAL_ROWS, REAL_VALID, end) if pm[0] in (('CA', 'US'), ('CN', 'JP'))]
        assert got == [], (end, got)


def test_real_data_a_pair_with_little_press_coverage_is_not_evaluated():
    series = bs.build_series(REAL_ROWS)
    assert bs._eligible(series[('FI', 'HU')], REAL_VALID, T0) is False
    assert bs._eligible(series[('CA', 'US')], REAL_VALID, T0) is True


# ---- corroboration ----------------------------------------------------------------------------------------------------

def shift(pair=('IR', 'SA'), metric='rupture', direction='tighten', as_of=date(2026, 9, 18), z=4.7, **kw):
    base = dict(pair=pair, metric=metric, direction=direction, as_of=as_of, onset=as_of - timedelta(days=2), z=z,
                value=12.0, baseline=0.0, sigma=0.5, window=7, events_in_window=12)
    base.update(kw)
    return bs.Shift(**base)


def measure(actor, target, stance='tighten', days_before=3, layer='sanction', kind='designation', severity=2,
            source='ofac_actions', sid='M1', as_of=date(2026, 9, 18)):
    return RelationEvent(source=source, source_id=sid, layer=layer, kind=kind, actor=actor,
                         event_date=as_of - timedelta(days=days_before), title=f'{actor}→{target} {kind}', target=target,
                         stance=stance, severity=severity)


def test_a_matching_measure_in_either_direction_corroborates():
    store = MemoryStore()
    store.insert_many([measure('SA', 'IR', sid='A'), measure('IR', 'SA', sid='B', layer='trade', kind='tariff')])
    fam = bs.corroborate(shift(), store)
    assert set(fam) == {'measures'} and len(fam['measures']) == 2
    assert {e['actor'] for e in fam['measures']} == {'SA', 'IR'}


def test_the_wrong_way_the_wrong_time_or_the_wrong_pair_does_not_corroborate():
    store = MemoryStore()
    store.insert_many([measure('SA', 'IR', stance='ease', sid='A'),                      # assouplit : pas un durcissement
                       measure('SA', 'IR', days_before=40, sid='B'),                    # trop ancien
                       measure('SA', 'IR', days_before=-3, sid='C'),                    # après la date d'évaluation
                       measure('SA', 'TR', sid='D'),                                    # autre couple
                       measure('SA', 'IR', sid='E', layer='diplomacy', kind='bilateral_shift', source=bs.SOURCE)])
    assert bs.corroborate(shift(), store) == {}


def test_an_ease_shift_is_corroborated_by_easing_measures_only():
    store = MemoryStore()
    store.insert_many([measure('US', 'VE', stance='ease', layer='trade', kind='general_license', sid='A'),
                       measure('US', 'VE', stance='tighten', sid='B')])
    fam = bs.corroborate(shift(pair=('US', 'VE'), metric='cooperation', direction='ease'), store)
    assert [e['stance'] for e in fam['measures']] == ['ease']


def test_a_neutral_volume_shift_accepts_any_directional_measure_or_a_severe_one():
    store = MemoryStore()
    store.insert_many([measure('US', 'VE', stance='neutral', severity=1, sid='A'),     # information : ne corrobore pas
                       measure('US', 'VE', stance='neutral', severity=3, sid='B'),
                       measure('VE', 'US', stance='ease', severity=2, sid='C')])
    fam = bs.corroborate(shift(pair=('US', 'VE'), metric='volume', direction='neutral'), store)
    assert sorted(e['stance'] for e in fam['measures']) == ['ease', 'neutral']


def test_advisory_changes_are_their_own_family():
    store = MemoryStore()
    store.insert_many([measure('CA', 'US', layer='travel', kind='advisory', source='travel_advisory', sid='ADV')])
    fam = bs.corroborate(shift(pair=('CA', 'US')), store)
    assert set(fam) == {'advisories'} and fam['advisories'][0]['actor'] == 'CA'


# ---- événements -----------------------------------------------------------------------------------------------------------

def test_to_events_gives_two_mirrored_rows_with_the_same_source_id_and_a_cautious_reading():
    s = shift(metric='rupture', families={'measures': [{'id': 1}], 'advisories': [{'id': 2}]})
    ev = bs.to_events(s)
    assert [(e.actor, e.target) for e in ev] == [('IR', 'SA'), ('SA', 'IR')]
    assert len({e.key() for e in ev}) == 2 and len({e.source_id for e in ev}) == 1
    e = ev[0]
    assert (e.layer, e.kind, e.stance, e.source, e.event_date) == ('diplomacy', 'bilateral_shift', 'tighten', 'gdelt_shift', s.as_of)
    assert e.layer in LAYERS and e.kind in KINDS and e.stance in STANCES
    assert e.severity == 3                                           # deux familles
    assert e.payload['reading'] == 'bascule possible' and e.payload['mirror'] is False and ev[1].payload['mirror'] is True
    assert e.payload['families'] == ['advisories', 'measures'] and e.payload['symmetric'] is True
    text = e.summary
    assert 'POSSIBLE' in text and "pas un acte signé" in text and 'GDELT' in text
    assert 'accord conclu' not in text.lower() and 'rupture consommée' not in text.lower()


def test_severity_is_two_with_one_family_unless_the_gap_is_very_large():
    assert bs.to_events(shift(families={'measures': [{'id': 1}]}))[0].severity == 2
    assert bs.to_events(shift(z=7.5, families={'measures': [{'id': 1}]}))[0].severity == 3


def test_source_id_is_stable_across_days_so_a_continuing_shift_is_one_event():
    a = bs.to_events(shift(as_of=date(2026, 9, 18), onset=date(2026, 9, 16), families={'measures': [{}]}))
    b = bs.to_events(shift(as_of=date(2026, 9, 19), onset=date(2026, 9, 16), families={'measures': [{}]}))
    assert a[0].key() == b[0].key()
    c = bs.to_events(shift(as_of=date(2026, 9, 19), onset=date(2026, 9, 19), families={'measures': [{}]}))
    assert c[0].key() != a[0].key()
    store = MemoryStore()
    assert store.insert_many(a) == 2 and store.insert_many(b) == 0


def test_summary_text_for_tone_and_counts_mentions_the_baseline():
    s = shift(metric='tone', direction='tighten', value=-2.9, baseline=1.1, z=-4.0, families={'measures': [{'id': 1}]})
    assert 'Goldstein' in bs.shift_summary(s) and '-2,9' in bs.shift_summary(s) and '1,1' in bs.shift_summary(s)
    assert 'dégradation' in bs.to_events(s)[0].title
    c = shift(metric='volume', direction='neutral', value=1161.0, baseline=29.0, z=9.3, families={'measures': [{}]})
    assert '1161' in bs.shift_summary(c) and '29' in bs.shift_summary(c) and 'z = 9,3' in bs.shift_summary(c)


def test_candidate_dict_is_json_serialisable_and_tells_whether_it_is_corroborated():
    s = shift(families={})
    d = bs.candidate_dict(s)
    json.dumps(d)
    assert d['corroborated'] is False and d['pair'] == ['IR', 'SA'] and d['onset'] == '2026-09-16'
    s.families = {'measures': [{}]}
    assert bs.candidate_dict(s)['corroborated'] is True
