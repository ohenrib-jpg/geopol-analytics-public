"""
Étude multi-blocs (`multibloc_study.py`, protocole de l'addendum 103) sur séries SYNTHÉTIQUES : les doublures prouvent le
calcul (séance 0 à l'heure près, placebo, relations datées, règle, usage par pays ou par classe, précurseur), jamais le
résultat. Les vraies valeurs se lisent sur le serveur : `python -m Flask.modules.archive.multibloc_study`.
Module nouveau : aucun ancien comportement à faire échouer.
"""

import random
from datetime import date, datetime, timedelta, timezone

from Flask.lib import blocs
from Flask.modules.archive import multibloc_study as ms
from Flask.modules.archive.multibloc_events import AC, EVENTS, Event


def sessions(start, end):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def flat(symbol_days, value=100.0):
    return [(d, value) for d in symbol_days]


DAYS = sessions(date(2018, 1, 1), date(2020, 12, 31))


def relations(acd=None, events=EVENTS, with_sessions=False):
    return ms.Relations(blocs.seed()['members'], acd, events=events,
                        sessions={'TR': DAYS, 'IN': DAYS} if with_sessions else None)


# --- séance 0 et fenêtres (P4) --------------------------------------------------------------------------------------------

def test_the_base_is_the_last_close_before_the_shock_hour_in_each_market():
    prices = ms.Prices({'^FCHI': flat(DAYS), '^N225': flat(DAYS), '^GSPC': flat(DAYS)})
    friday = date(2019, 5, 3)
    i = DAYS.index(friday)
    after_close = Event('FR', 'crise', 'dette', '2019-05-03', AC, 'test')
    unknown = Event('FR', 'crise', 'chute', '2019-05-03', None, 'test')
    evening = Event('FR', 'crise', 'dissolution', '2019-05-03', '20:00', 'test')
    shock = ms.shock_instant
    assert prices.base('^FCHI', shock(after_close)) == i              # après la clôture de Paris : base du jour
    assert prices.base('^FCHI', shock(unknown)) == i - 1               # heure inconnue : base de la veille
    assert prices.base('^N225', shock(evening)) == i                   # 20 h à Paris : Tokyo a fermé le jour même
    assert prices.base('^GSPC', shock(evening)) == i - 1               # New York n'a pas encore fermé


def test_close_hours_follow_their_dated_changes():
    assert ms.close_instant('^N225', date(2024, 11, 1)) == datetime(2024, 11, 1, 6, 0, tzinfo=timezone.utc)
    assert ms.close_instant('^N225', date(2024, 11, 5)) == datetime(2024, 11, 5, 6, 30, tzinfo=timezone.utc)
    # Istanbul : 17 h 30 jusqu'au 11/11/2016, 18 h dès le 14/11/2016 ; heure turque UTC+3 permanente depuis 09/2016
    assert ms.close_instant('XU100.IS', date(2016, 11, 11)) == datetime(2016, 11, 11, 14, 30, tzinfo=timezone.utc)
    assert ms.close_instant('XU100.IS', date(2016, 11, 14)) == datetime(2016, 11, 14, 15, 0, tzinfo=timezone.utc)
    assert ms.close_instant('XU100.IS', date(2008, 3, 14)) == datetime(2008, 3, 14, 15, 30, tzinfo=timezone.utc)
    acp = [e for e in EVENTS if e.label.startswith('Demande de fermeture')][0]
    assert ms.shock_instant(acp) < ms.close_instant('XU100.IS', date(2008, 3, 14))      # 16 h 30 : pendant la séance


def test_a_missing_series_or_window_is_absent_with_its_reason_never_zero():
    prices = ms.Prices({'^FCHI': flat(DAYS[:3])})
    assert prices.window('^FCHI', 0, 5) == (None, 'fenêtre au-delà de la dernière séance archivée')
    assert prices.window('^FCHI', None, 1) == (None, 'aucune clôture avant le choc')
    assert prices.window('^KS11', 0, 1)[0] is None and 'absente' in prices.window('^KS11', 0, 1)[1]


# --- relations datées (P6) -------------------------------------------------------------------------------------------------

def test_peace_reads_the_economic_bloc_first_and_tension_the_military_one():
    rel = relations(with_sessions=True)
    assert rel.relation('IN', 'CN', date(2019, 2, 14)) == 'même bloc économique'      # BRICS, OCS, en paix
    assert rel.relation('IN', 'CN', date(2020, 6, 16)) == 'autre bloc'                # Galwan : tension, aucune alliance
    assert rel.relation('TR', 'FR', date(2019, 5, 6)) == 'même bloc économique'       # union douanière UE-Turquie
    assert rel.relation('TR', 'US', date(2019, 5, 6)) == 'même bloc militaire'        # tension (sanctions de 2018) : OTAN
    assert rel.relation('FR', 'JP', date(2019, 5, 6)) == 'autre bloc'
    assert rel.relation('FR', 'US', date(2019, 5, 6)) == 'même bloc militaire'        # aucun bloc économique commun
    assert rel.relation('CN', 'HK', date(2019, 5, 6)) == 'même État'
    assert rel.relation('FR', 'FR', date(2019, 5, 6)) == 'même pays'
    assert rel.relation('FR', None, date(2019, 5, 6)) == 'non classée'               # zone euro : pas de pays


def test_an_acd_interstate_dyad_of_the_year_is_a_tension_and_an_unreadable_acd_adds_none():
    rows = [{'type_of_conflict': '2', 'year': '2019', 'side_a': 'Government of India', 'side_b': 'Government of Pakistan'},
            {'type_of_conflict': '3', 'year': '2019', 'side_a': 'Government of India', 'side_b': 'Kashmir insurgents'}]
    dyads = ms.acd_dyads(rows)
    assert dyads == {2019: {frozenset(('IN', 'PK'))}}
    no_events = ()
    assert relations(dyads, no_events).tension('IN', 'PK', date(2019, 3, 1))
    assert not relations(None, no_events).tension('IN', 'PK', date(2019, 3, 1))


# --- règle (P7) -----------------------------------------------------------------------------------------------------------

def test_the_rule_needs_five_events_a_majority_of_falls_and_a_median_below_the_placebo_quartile():
    placebo = [x / 10 for x in range(-30, 31)]                           # quartile bas : -1,5
    rng = random.Random(1)
    assert ms.rule([-3.0] * 4, placebo, rng)['status'] == 'insuffisante'
    supported = ms.rule([-3.0, -2.5, -2.0, -4.0, 1.0], placebo, rng)
    assert supported['status'] == 'soutenue' and supported['median'] == -2.5 and supported['falls'] == 4
    assert supported['interval'][0] <= -2.5 <= supported['interval'][1] and 0 <= supported['permutation'] <= 0.05
    assert ms.rule([-1.0, -0.5, -0.2, -0.8, 0.3], placebo, rng)['status'] == 'non soutenue'  # baisse ordinaire
    assert ms.rule([-3.0, -2.0, 1.0, 2.0, 3.0], placebo, rng)['status'] == 'non soutenue'    # pas de majorité


# --- usage par pays ou par classe (P8) et précurseur (P10) ------------------------------------------------------------------

def _market_with_drops(drop_days, days=DAYS):
    out, level = [], 100.0
    for d in days:
        if d in drop_days:
            level *= 0.96
        out.append((d, level))
    return out


def test_a_country_with_five_crises_is_decided_alone_and_a_small_one_by_its_regime_class():
    fr_days = [date(2018, 3, 5), date(2018, 7, 2), date(2019, 1, 7), date(2019, 6, 3), date(2020, 1, 6)]
    events = tuple(Event('FR', 'crise', 'chute', d.isoformat(), None, f'test {i}') for i, d in enumerate(fr_days)) + (
        Event('TW', 'crise', 'budget', '2019-09-02', None, 'test tw'),)
    prices = ms.Prices({'^FCHI': _market_with_drops(set(fr_days)), '^TWII': flat(DAYS)})
    rel = relations(events=())
    measures = ms.measure(prices, rel, events, symbols=('^FCHI', '^TWII'))
    classes = {('FR', y): 'démocratie libérale' for y in (2018, 2019, 2020)}
    classes.update({('TW', 2019): 'démocratie libérale'})
    out = ms.decisions(prices, measures, classes, random.Random(2))['countries']
    assert out['FR']['basis'] == 'pays' and out['FR']['status'] == 'soutenue'
    assert out['TW']['basis'] == 'classe de régime' and out['TW']['class'] == 'démocratie libérale'
    assert out['TW']['n_country'] == 1 and set(out['TW']['countries']) == {'FR', 'TW'}
    unpublished = {('FR', y): 'démocratie libérale' for y in (2018, 2019, 2020)}
    unpublished[('TW', 2018)] = 'démocratie libérale'                  # 2019 non publiée pour Taïwan
    no_class = ms.decisions(prices, measures, unpublished, random.Random(2))['countries']['TW']
    assert no_class['status'] == 'insuffisante' and 'non publiée' in no_class['reason']


def test_an_event_measured_on_two_proxy_markets_counts_once_in_its_regime_class():
    """Kazakhstan : HSBK.IL et KAP.IL sont publiés chacun à part (P3), mais un choc n'est qu'un événement. Avant le
    correctif du 14/11/2026, le regroupement par classe comptait chaque choc kazakh deux fois (une fois par marché)."""
    kz_days = [date(2018, 3, 5), date(2019, 3, 19), date(2020, 1, 6)]
    tr_days = [date(2018, 9, 3), date(2019, 9, 2)]
    events = tuple(Event('KZ', 'crise', 'chute', d.isoformat(), None, f'kz {i}') for i, d in enumerate(kz_days)) + tuple(
        Event('TR', 'crise', 'chute', d.isoformat(), None, f'tr {i}') for i, d in enumerate(tr_days))
    prices = ms.Prices({'HSBK.IL': _market_with_drops(set(kz_days)), 'KAP.IL': _market_with_drops(set(kz_days)),
                        'XU100.IS': _market_with_drops(set(tr_days))})
    measures = ms.measure(prices, relations(events=()), events, symbols=('HSBK.IL', 'KAP.IL', 'XU100.IS'))
    classes = {(cc, y): 'autocratie électorale' for cc in ('KZ', 'TR') for y in (2018, 2019, 2020)}
    out = ms.decisions(prices, measures, classes, random.Random(2))
    assert out['classes']['autocratie électorale']['n'] == 5               # 3 chocs kazakhs + 2 turcs, pas 8
    assert out['countries']['KZ']['n_country'] == 3 and out['countries']['KZ']['n'] == 5
    assert ms.regime_medians(measures, classes)['autocratie électorale']['n'] == 5


def test_the_precursor_counts_defiances_followed_by_a_crisis_within_n_sessions():
    defiance_days = [date(2018, 2, 5), date(2018, 9, 3), date(2019, 4, 1), date(2019, 11, 4), date(2020, 6, 1)]
    events = tuple(Event('FR', 'defiance', 'peuple', d.isoformat(), None, 'd') for d in defiance_days) + tuple(
        Event('FR', 'crise', 'chute', (d + timedelta(days=21)).isoformat(), None, 'c') for d in defiance_days)
    prices = ms.Prices({'^FCHI': flat(DAYS)})
    out = ms.precursor(prices, random.Random(3), events)
    assert out[63]['followed'] == 5 and out[63]['share'] == 1.0 and out[63]['status'] == 'soutenue'
    assert out[126]['defiances'] == 5


# --- liste du protocole ------------------------------------------------------------------------------------------------

def test_the_event_list_is_the_one_of_the_protocol():
    assert len(EVENTS) == 188 and sum(e.confusion for e in EVENTS) == 7
    for e in EVENTS:
        date.fromisoformat(e.day)
        assert e.group in ('crise', 'defiance', 'interetatique')
        assert e.moment in (None, AC) or len(e.moment) == 5
        assert all(c in ms.COUNTRY_TZ for c in ms.rows_of(e) + ([e.country] if e.country else list(e.parties)))
        if e.group != 'interetatique':
            assert ms.own_markets(e.country), e
        else:
            assert len(e.parties) >= 2 and ms.rows_of(e)


# --- répercussions intérieures (P11) -------------------------------------------------------------------------------------

def test_ged_counts_deadly_events_in_the_fourteen_days_after_the_shock_against_the_country_placebo():
    events = (Event(None, 'interetatique', 'interetatique', '2019-02-14', None, 'test', parties=('IN', 'PK')),)
    ged = {'IN': [date(2019, 2, 15), date(2019, 2, 20), date(2019, 3, 5), date(2018, 6, 1)], 'PK': []}
    out = ms.repercussions_ged(ged, date(2025, 12, 31), events=events)
    india = [e for e in out['events'] if e['country'] == 'IN'][0]
    assert india['count'] == 2                                       # 15/02 et 20/02 ; le 05/03 est au-delà de 14 jours
    assert out['placebo']['IN']['windows'] > 10000 and out['placebo']['IN']['median'] == 0
    late = ms.repercussions_ged(ged, date(2018, 12, 31), events=events)
    assert late['events'][0]['count'] is None and 'couverture' in late['events'][0]['absent']
    assert ms.repercussions_ged(None, None, 'échec : 403')['status'] == 'absent'


def test_hdx_reads_the_shock_month_and_the_next_and_an_unreadable_file_is_absent():
    events = (Event(None, 'interetatique', 'interetatique', '2019-02-14', None, 'test', parties=('IN', 'PK')),)
    totals = {(2019, m): {'events': 10 * m} for m in range(1, 13)}
    out = ms.repercussions_hdx({('IN', 'demonstration'): totals}, {('IN', 'civilian_targeting'): 'HTTP 202 challenge'},
                               events)
    assert out['events'][0]['count'] == 20 + 30 and out['absent'] == {'IN/civilian_targeting': 'HTTP 202 challenge'}
    assert out['placebo']['IN/demonstration']['pairs'] == 9          # 11 paires, moins celles qui touchent février
