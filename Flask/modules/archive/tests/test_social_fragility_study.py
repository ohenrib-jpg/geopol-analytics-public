"""
Fragilité sociale, étude selon le protocole de l'addendum 93 (écrit avant tout résultat). Séries et marchés sont des
doublures : elles prouvent la logique (centiles sans donnée future, corroboration, délai de publication, décision),
pas les valeurs réelles ; celles-ci se lisent sur le serveur : python -m Flask.modules.archive.social_fragility_study.
Module nouveau : aucun ancien comportement à faire échouer.
"""

from datetime import date

import pytest

from Flask.modules.archive import social_fragility_study as S


def _months(start: str, n: int):
    return [S.shift_month(start, k) for k in range(n)]


def test_a_percentile_never_reads_the_month_itself_or_the_future():
    months = _months('2000-01', 80)
    series = {m: float(i) for i, m in enumerate(months)}                      # chaque mois bat tous les précédents
    states = S.percentile_states(series, +1)
    assert min(states) == months[S.MIN_HISTORY]                               # 60 mois d'histoire d'abord
    assert all(s['percentile'] == 100.0 and s['severity'] == 'critique' for s in states.values())
    falling = S.percentile_states(series, -1)                          # une hausse n'est pas un stress à la baisse
    assert all(s['percentile'] == 0.0 and s['severity'] is None for s in falling.values())


def test_a_country_needs_two_of_its_three_series_in_stress():
    one = {'a': {'2020-01': {'severity': 'critique'}}, 'b': {'2020-01': {'severity': None}},
           'c': {'2020-01': {'severity': None}}}
    assert S.country_states(one)['2020-01']['stress'] is False
    two = {'a': {'2020-01': {'severity': 'critique'}}, 'b': {'2020-01': {'severity': 'modérée'}}}
    state = S.country_states(two)['2020-01']
    assert state['stress'] is True and state['severity'] == 'modérée'          # la seconde plus forte
    lonely = {'a': {'2020-01': {'severity': 'critique'}}, 'b': {}}
    assert '2020-01' not in S.country_states(lonely)                           # une seule série : absent


def test_a_missing_fred_value_is_absent_not_zero():
    text = 'observation_date,UMCSENT\n2020-01-01,99.8\n2020-02-01,.\n2020-03-01,89.1\n'
    assert S.parse_fred_csv(text) == {'2020-01': 99.8, '2020-03': 89.1}


def test_the_annual_change_needs_the_month_a_year_before():
    series = {'2019-01': 100.0, '2020-01': 110.0, '2020-02': 120.0}
    assert S.yoy(series) == {'2020-01': 10.0}


def test_the_state_of_a_month_applies_to_the_market_two_months_later():
    closes = [(date(2020, 1, 31), 100.0), (date(2020, 2, 28), 100.0), (date(2020, 3, 31), 90.0)]
    returns = S.monthly_returns(closes)
    assert returns == {'2020-02': 0.0, '2020-03': -10.0}
    # Le stress de janvier vaut pour mars ; celui de mars, pour mai
    decided = S.decide(returns, {'2020-01': {'stress': True}, '2020-03': {'stress': False}})
    assert decided['down_months_stressed'] == 1 and decided['down_months_calm'] == 0


def test_history_decides_the_amplitude():
    months = _months('2000-01', 200)
    returns, states = {}, {}
    for i, m in enumerate(months):
        stress = i % 4 == 0
        states[S.shift_month(m, -S.PUBLICATION_LAG)] = {'stress': stress}
        returns[m] = (-6.0 if stress else -3.0) if i % 2 == 0 else 1.0     # baisses deux fois plus fortes en stress
    out = S.decide(returns, states)
    assert out['r'] == pytest.approx(2.0) and out['interval'][0] > 1
    assert out['decision'] == 'entre dans la couche' and out['fragility'] == 1.0   # r − 1 = 1, borné à 1

    same = {m: (-3.0 if i % 2 == 0 else 1.0) for i, m in enumerate(months)}
    flat = S.decide(same, states)
    assert flat['r'] == pytest.approx(1.0) and flat['decision'] == 'observation, hors des moteurs'
    assert flat['fragility'] is None


def test_too_few_stressed_down_months_is_undecidable():
    months = _months('2000-01', 40)
    states = {S.shift_month(m, -S.PUBLICATION_LAG): {'stress': i < 3} for i, m in enumerate(months)}
    out = S.decide({m: -1.0 for m in months}, states)
    assert out['decision'] == 'indécidable' and out['r'] is None


def test_control_episodes_and_false_alarms_are_published():
    states = {'2008-01': {'stress': True}, '2015-01': {'stress': True}, '2015-02': {'stress': False}}
    out = S.episodes(states)
    assert out['crise alimentaire 2007-2008'] == {'months_measured': 1, 'months_active': 1}
    assert out['Covid'] == {'months_measured': 0, 'months_active': 0}
    assert out['hors épisodes'] == {'months_measured': 2, 'share_active': 0.5}
