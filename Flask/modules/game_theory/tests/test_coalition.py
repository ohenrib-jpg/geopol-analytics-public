"""
Coalitions des scénarios (décision de l'auteur du 07/11/2026, addendum 91). Ajoutée uniformément à toutes les
stratégies, la coalition ne changeait aucun équilibre, seulement la valeur du jeu et l'intervalle robuste lus par le
Trade-Bot (essai du 07/11 : 5 sorties sur 87 à 97 par scénario, signe de la valeur inversé pour le levier chinois).
Elle sort des gains et est publiée à part ; l'OTAN et l'UE viennent de la table des blocs datée.
"""

from unittest import mock

import numpy as np
import pytest

from Flask.modules.game_theory import actors as A
from Flask.modules.game_theory.scenarios.china_leverage import ChinaTripleLeverageScenario
from Flask.modules.game_theory.scenarios.kashmir import KashmirScenario
from Flask.modules.game_theory.scenarios.ormuz import OrmuzScenario
from Flask.modules.game_theory.scenarios.red_sea import RedSeaScenario
from Flask.modules.game_theory.scenarios.taiwan import TaiwanScenario

SCENARIOS = (OrmuzScenario, RedSeaScenario, TaiwanScenario, KashmirScenario, ChinaTripleLeverageScenario)


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    # Sans Redis (machine de test), le couplage économique cherche ses échanges commerciaux par une connexion qui
    # échoue lentement (~17 s par matrice) : Redis absent d'emblée, ce que le test ne vérifie pas
    monkeypatch.setattr('Flask.utils.redis_cache.redis_conn', lambda *a, **k: None)


@pytest.mark.parametrize('cls', SCENARIOS, ids=lambda c: c.__name__)
def test_the_payoffs_do_not_depend_on_the_alliance_graph(cls):
    data = {'sources_available': []}
    real_a, real_b = cls().build_payoff_matrix(dict(data))
    # Un graphe où chaque tiers soutient pleinement chaque joueur : les gains ne doivent pas bouger
    with mock.patch.object(A.AllianceGraph, 'get_weight', lambda self, s, t: 1.0), \
            mock.patch.object(A.AllianceGraph, '_support', lambda self, s, t: (1.0, 'essai'), create=True):
        allied_a, allied_b = cls().build_payoff_matrix(dict(data))
    assert np.array_equal(real_a, allied_a) and np.array_equal(real_b, allied_b)


def test_the_united_states_have_no_defence_treaty_with_israel():
    context = next(c for s, t, _w, c, _conf in A.STATIC_ALLIANCES if (s, t) == ('US', 'IL'))
    assert 'defense pact' not in context.lower() and 'no mutual defence treaty' in context


def test_nato_and_the_eu_are_the_dated_memberships_of_the_bloc_table():
    from datetime import date
    orgs = A.organizations(date(2026, 11, 7))
    assert len(orgs['NATO']) == 32 and len(orgs['EU']) == 27
    assert 'SE' not in A.organizations(date(2024, 3, 6))['NATO']               # Suède : 07/03/2024
    assert 'NATO' not in A.ORGANIZATIONS and 'EU' not in A.ORGANIZATIONS        # plus de liste d'experts incomplète


def test_the_published_coalition_says_what_it_rests_on_and_an_unknown_link_stays_absent():
    obs = A.AllianceGraph().coalition_observation('IR', 'US', ['CN', 'PH', 'GB'])
    ph = next(r for r in obs['third_parties'] if r['actor'] == 'PH')
    assert ph['weight_to_a'] is None and ph['basis_to_a'] is None              # aucun lien connu : absent, pas 0
    gb = next(r for r in obs['third_parties'] if r['actor'] == 'GB')
    assert gb['weight_to_b'] == 0.9 * 0.90 and gb['basis_to_b'].startswith('static')
    assert {e['bloc'] for e in obs['engagements']['US']} == {'NATO', 'US-JP', 'US-PH', 'US-KR', 'ANZUS'}
    assert obs['engagements']['IR'] == []                                      # RSII retirée de l'affichage
    assert "n'entre pas dans les gains" in obs['nature']


@pytest.mark.parametrize('cls', SCENARIOS, ids=lambda c: c.__name__)
def test_each_scenario_names_the_players_of_its_coalition(cls):
    row, col, thirds = cls.COALITION
    assert row not in thirds and col not in thirds and len(thirds) >= 9
    assert not hasattr(A.AllianceGraph, 'coalition_modifier')
