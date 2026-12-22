"""
ICR : poids tirés de l'enquête sur le budget des ménages, composantes pondérées par l'IPCH, taux d'effort par quintile
(décisions de l'auteur du projet, 17/10/2026).

Les données sont les vraies réponses d'Eurostat du 17/10/2026 : références figées (data/eurostat_household_budget.json)
et fixtures (taux annuels de septembre 2026, niveaux mensuels base 2015). Les tests marqués « avant » échouaient sur
l'ancien code ; les autres visent des fonctions nouvelles. Contrôle des valeurs réelles sur le serveur : commandes de la
PR (`economic:icr:FR:effort:quintiles`).
"""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / 'fixtures'
RATES = json.loads((FIXTURES / 'eurostat_prc_hicp_minr_FR_DE_2026-09.json').read_text(encoding='utf-8'))
LEVELS = json.loads((FIXTURES / 'eurostat_prc_hicp_minr_I15_FR_DE_2015-2026-09.json').read_text(encoding='utf-8'))
REFERENCE = json.loads((Path(__file__).parents[1] / 'data' / 'eurostat_household_budget.json').read_text(encoding='utf-8'))


def _rates(country):
    """Taux annuels des sous-indices lus directement dans la réponse (sans le code testé)."""
    from Flask.modules.economic.real_cost_index import jsonstat_values
    ids = RATES['id']
    return {k[ids.index('coicop18')]: v for k, v in jsonstat_values(RATES, {'geo': country}).items()}


def _weighted(rates, codes, country):
    w = REFERENCE['countries'][country]['hicp_weights']['per_mille']
    return round(100 + sum(rates[c] * w[c] for c in codes) / sum(w[c] for c in codes), 1)


# ── composantes ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_housing_component_no_longer_counts_energy_twice():
    # Avant : logement = division CP04 entière, énergie comprise, alors que l'énergie (CP045) est déjà une composante
    from Flask.modules.economic.real_cost_index import parse_hicp_annual
    for cc in ('FR', 'DE'):
        categories, month = parse_hicp_annual(RATES, cc)
        assert month == '2026-09'
        assert categories['housing'] == _weighted(_rates(cc), ('CP041', 'CP043', 'CP044'), cc), cc


def test_health_includes_the_mutual_insurance_with_the_official_weights():
    # Décision du 17/10/2026 : la complémentaire santé (CP1212) est une dépense de santé, qui dépend des pouvoirs publics
    from Flask.modules.economic.real_cost_index import parse_hicp_annual
    for cc in ('FR', 'DE'):
        categories, _ = parse_hicp_annual(RATES, cc)
        assert categories['health'] == _weighted(_rates(cc), ('CP06', 'CP1212'), cc), cc
        assert categories['misc'] == _weighted(_rates(cc), ('CP09', 'CP1211', 'CP1213', 'CP1214', 'CP122', 'CP13'),
                                               cc), cc
        assert categories['digital'] == round(100 + _rates(cc)['CP083'], 1)          # services de communication


def test_the_icr_weights_come_from_the_household_budget_survey():
    # Avant : 30 / 20 / 12 / 12 / 8 / 8 / 10 %, annoncés « calibrés sur l'enquête Budget de famille 2022 », sans source
    from Flask.modules.economic.real_cost_index import RealCostIndex
    from Flask.modules.economic import household_budget
    result = RealCostIndex().detect({'eurostat_hicp': {'housing': 104.0, 'food': 102.0}}, 'FR')
    expected, provenance = household_budget.profile_weights('FR', 'global')
    assert result['weights'] == expected and 'HBS' in result['weights_source']
    assert result['weights']['housing'] == pytest.approx(0.297, abs=0.001)
    assert sum(result['weights'].values()) == pytest.approx(1.0, abs=0.001)


def test_the_us_keeps_the_author_weights_labelled_as_such():
    from Flask.modules.economic.real_cost_index import HOUSEHOLD_PROFILES, RealCostIndex
    result = RealCostIndex().detect({'eurostat_hicp': {'housing': 104.0}}, 'US')
    assert result['weights'] == HOUSEHOLD_PROFILES['global']['weights']
    assert 'auteur' in result['weights_source']


def test_profile_weights_count_imputed_rents_and_move_the_mutual_insurance_to_health():
    from Flask.modules.economic import household_budget
    shares = REFERENCE['countries']['FR']['hbs']['2020']['all_households']
    weights, prov = household_budget.profile_weights('FR', 'global')
    covered = prov['covered_per_mille']
    housing = shares['CP041'] + shares['CP042'] + shares['CP043'] + shares['CP044']
    assert weights['housing'] == pytest.approx(housing / covered, abs=1e-3)          # équivalence locative
    hicp = REFERENCE['countries']['FR']['hicp_weights']['per_mille']
    mutual = shares['CP125'] * hicp['CP1212'] / hicp['CP121']
    assert weights['health'] == pytest.approx((shares['CP06'] + mutual) / covered, abs=1e-3)
    for profile in household_budget.PROFILE_HOUSEHOLD:
        w, _ = household_budget.profile_weights('DE', profile)
        assert sum(w.values()) == pytest.approx(1.0, abs=0.001), profile


# ── taux d'effort par quintile ───────────────────────────────────────────────────────────────────────────────────────

def _levels(country):
    from Flask.modules.economic.household_budget import parse_index_levels
    return parse_index_levels(LEVELS, country)


def test_the_effort_rate_is_an_interval_by_income_quintile():
    from Flask.modules.economic.household_budget import READINGS, effort_by_quintile
    for cc in ('FR', 'DE'):
        result = effort_by_quintile(cc, _levels(cc))
        assert result['status'] == 'ok' and result['price_month'] == '2026-09' and result['silc_year'] == 2025
        assert set(result['quintiles']) == {'QU1', 'QU2', 'QU3', 'QU4', 'QU5'}
        for q in result['quintiles'].values():
            assert len(q['readings']) == len(READINGS[cc])
            assert q['effort_low'] <= q['effort_high'] and q['change_low'] <= q['change_high']
        # Les ménages modestes consacrent une plus grande part de leur revenu aux dépenses contraintes
        assert result['quintiles']['QU1']['effort_low'] > result['quintiles']['QU5']['effort_high']


def test_the_squeeze_alert_can_switch_off():
    # Avant : poids contraints du ménage moyen = 74 % > seuil de 60 % : alerte allumée en permanence, sans revenu
    from Flask.modules.economic.household_budget import SQUEEZE_POINTS, effort_by_quintile
    result = effort_by_quintile('FR', _levels('FR'))
    flags = {q: e['squeeze_alert'] for q, e in result['quintiles'].items()}
    assert True in flags.values() and False in flags.values()
    for e in result['quintiles'].values():
        assert e['squeeze_alert'] == (e['change_low'] >= SQUEEZE_POINTS)


def test_a_constrained_post_without_price_makes_the_effort_absent():
    from Flask.modules.economic.household_budget import effort_by_quintile
    levels = _levels('FR')
    del levels['CP121']                                                               # assurances sans prix
    result = effort_by_quintile('FR', levels)
    assert result['status'] == 'unavailable' and result['missing_prices'] == ['CP121']


def test_the_us_effort_is_unavailable_not_invented():
    from Flask.modules.economic.household_budget import effort_by_quintile
    result = effort_by_quintile('US', _levels('FR'))
    assert result['status'] == 'unavailable' and 'quintiles' not in result


def test_the_housing_cost_share_with_mortgage_interest_is_published():
    from Flask.modules.economic.household_budget import effort_by_quintile
    housing = effort_by_quintile('FR', _levels('FR'))['housing_cost_share']
    assert housing['year'] == '2025' and housing['below_poverty_line_pct'] > housing['above_poverty_line_pct']


def test_the_effort_route_serves_the_quintiles(monkeypatch):
    # Avant : la route lisait les tranches SMIC / médian / supérieur (constantes sans source) par profil
    from flask import Flask
    from Flask.modules.economic import routes_macro
    from Flask.modules.economic.household_budget import effort_by_quintile
    stored = {'economic:icr:FR:effort:quintiles': json.loads(json.dumps(effort_by_quintile('FR', _levels('FR'))))}
    monkeypatch.setattr(routes_macro, 'redis_get', lambda key: stored.get(key), raising=False)

    class Ctx:
        db_manager = None
        redis_client = None

    app = Flask(__name__)
    app.register_blueprint(routes_macro.create_macro_blueprint(Ctx()))
    body = app.test_client().get('/economic/api/macro/quant/icr/effort?country=FR').get_json()
    assert body['success'] is True and set(body['quintiles']) == {'QU1', 'QU2', 'QU3', 'QU4', 'QU5'}
    assert any(s['type'] == 'EFFORT_SQUEEZE' for s in body['signals'])
