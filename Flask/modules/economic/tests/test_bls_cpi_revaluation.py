"""
Taux d'effort des États-Unis revalorisé aux prix courants (décision de l'auteur du projet du 17/10/2026).

Données : enquête du BLS figée (`data/bls_ce_quintiles.json`) et niveaux réels de l'IPC-U et des salaires CES de
janvier 2023 à septembre 2026, copiés depuis FRED, qui republie les séries du BLS (CUUR0000SA0 de septembre 2026 =
336,940, identique à l'API v2 du BLS interrogée sur le serveur le 17/10/2026). Octobre 2025 manque dans l'IPC (non
publié pendant la fermeture de l'administration fédérale) : c'est une vraie absence, gardée telle quelle.

Deux séries de la table de correspondance ne sont pas sur FRED (CUUR0000SEHM, CUUR0000SETE) : sans elles, le taux
n'est pas revalorisé et le dit. Pour éprouver le calcul complet, deux tests leur substituent des séries réelles voisines
(SAH3, SAT1) ; ils prouvent la logique, pas la valeur publiée en production. Contrôle sur le serveur dans la PR.
"""

import copy
import json
from pathlib import Path

import pytest

from Flask.modules.economic import household_budget as hb
from Flask.modules.economic.connectors import bls

FIXTURE = json.loads((Path(__file__).parent / 'fixtures' / 'bls_cpi_levels_fred_2023-2026-09.json')
                     .read_text(encoding='utf-8'))
LEVELS = FIXTURE['levels']
SUBSTITUTE = {**hb.US_PRICE_SERIES, 'OWNREPSV': 'CUUR0000SAH3', 'OWNREPSP': 'CUUR0000SAH3',
              '500110': 'CUUR0000SAT1'}


def _mean_2023(sid):
    values = [v for m, v in LEVELS[sid].items() if m.startswith('2023-')]
    assert len(values) == 12
    return sum(values) / 12


def test_api_points_become_months_and_the_annual_average_is_dropped():
    got = bls.monthly_levels({'S': {'2026-M09': 2.0, '2026-M13': 9.0, '2026-Q01': 5.0, '2025-M12': 1.0}})
    assert got == {'S': {'2026-09': 2.0, '2025-12': 1.0}}


def test_without_two_price_series_the_effort_is_not_revalued_and_says_why():
    result = hb.effort_us(levels=LEVELS)
    assert result['status'] == 'ok' and result['change_basis'] == 'measured_5y'
    assert result['revaluation']['status'] == 'unavailable'
    assert result['revaluation']['missing_series'] == ['CUUR0000SEHM', 'CUUR0000SETE']
    q1 = result['quintiles']['QU1']
    assert q1['revalued'] is False and q1['effort_low'] == q1['survey']['effort_pct'] == 122.2
    assert q1['change_low'] == q1['measured_change_5y']


def test_each_post_is_revalued_by_its_own_index_and_income_by_two_indexes():
    result = hb.effort_us(levels=LEVELS, price_map=SUBSTITUTE)
    assert result['revaluation']['status'] == 'ok' and result['price_month'] == '2026-09'
    assert result['change_basis'] == 'since_survey' and result['price_proxies'] == {}
    q1 = result['quintiles']['QU1']
    survey = hb._us_effort_year(hb.us_reference()['series'], 'QU1', 2023)
    spend = sum(amount * LEVELS[SUBSTITUTE[code]]['2026-09'] / _mean_2023(SUBSTITUTE[code])
                for code, amount in survey['amounts_usd'].items())
    by_index = {r['income_index']: r for r in q1['readings']}
    for name, sid in (('prix', 'CUUR0000SA0'), ('salaires', 'CEU0500000003')):
        income = survey['income_usd'] * LEVELS[sid]['2026-09'] / _mean_2023(sid)
        assert by_index[name]['effort_now_pct'] == pytest.approx(spend / income * 100, abs=0.05)
    assert q1['effort_low'] == min(r['effort_now_pct'] for r in q1['readings'])
    assert q1['effort_high'] == max(r['effort_now_pct'] for r in q1['readings'])
    assert q1['change_low'] == pytest.approx(q1['effort_low'] - survey['effort_pct'], abs=0.05)


def test_the_price_month_is_the_last_month_published_by_every_index():
    levels = copy.deepcopy(LEVELS)
    del levels['CUUR0000SETB']['2026-09']
    assert hb.effort_us(levels=levels, price_map=SUBSTITUTE)['price_month'] == '2026-08'


def test_an_incomplete_survey_year_makes_the_index_unusable():
    levels = copy.deepcopy(LEVELS)
    del levels['CUUR0000SEHA']['2023-06']                 # moyenne 2023 sur onze mois : refusée, jamais extrapolée
    result = hb.effort_us(levels=levels, price_map=SUBSTITUTE)
    assert result['revaluation']['missing_series'] == ['CUUR0000SEHA']
    assert all(not q['revalued'] for q in result['quintiles'].values())


def test_without_the_wage_index_the_interval_has_one_reading():
    levels = {k: v for k, v in LEVELS.items() if k != 'CEU0500000003'}
    q3 = hb.effort_us(levels=levels, price_map=SUBSTITUTE)['quintiles']['QU3']
    assert q3['revalued'] and [r['income_index'] for r in q3['readings']] == ['prix']
    assert q3['effort_low'] == q3['effort_high']


def test_a_failed_price_request_is_reported_not_hidden():
    result = hb.effort_us(levels=None, levels_error='daily threshold reached')
    assert result['revaluation']['status'] == 'unavailable'
    assert 'daily threshold' in result['revaluation']['reason']
    assert result['change_basis'] == 'measured_5y'


def test_the_price_request_covers_the_survey_year():
    first, last = hb.us_levels_window(today_year=2026)
    assert first == 2023 and last == 2026                  # dernière année publiée 2024, enquête exploitable 2023
    assert 'CUUR0000SA0' in hb.US_LEVEL_SERIES and 'CEU0500000003' in hb.US_LEVEL_SERIES
    assert len(hb.US_LEVEL_SERIES) <= bls.MAX_SERIES[1]    # une seule requête, même sans clé
