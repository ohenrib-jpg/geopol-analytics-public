"""
Fragilité sociale dans la couche de fragilité d'OMEGA (addenda 93 et 94). L'étude, lancée sur le serveur le
07/11/2026, a fait entrer les États-Unis (r = 2,457, intervalle [1,206 ; 3,909], F = 1) ; la France et l'Allemagne
restent des observations. Les états publiés ici sont des doublures : ils prouvent la logique, pas l'état réel, qui se
lit sur le serveur : redis-cli --raw GET omega:social_fragility:latest.
"""

from datetime import datetime

from Flask.lib import omega_directions as D
from Flask.lib import social_fragility as SF

SEV_W = {'critical': 1.0, 'high': 0.8, 'moderate': 0.6}
ASSETS = {'SP500': {'class': 'equity_index', 'country_expo': ['US']},
          'NVDA': {'class': 'stock', 'country_expo': ['US', 'TW']},
          'CAC40': {'class': 'equity_index', 'country_expo': ['FR']},
          'GOLD': {'class': 'commodity', 'country_expo': ['US']}}


def _social(us_stress, fr_stress=True):
    def entry(cc, stress):
        decided = SF.DECISIONS[cc]['fragility']
        return {'state_month': '2026-09', 'measured': True, 'stress': stress, 'severity': 'élevée' if stress else None,
                'fragility': decided if stress and decided else None}
    return {'countries': {'US': entry('US', us_stress), 'FR': entry('FR', fr_stress), 'DE': entry('DE', False)}}


def test_a_us_social_stress_weakens_us_equities_only():
    out = D.fragility_by_asset(ASSETS, SEV_W, social=_social(us_stress=True))
    assert out['SP500']['dimensions'] == {'social': 1.0} and out['SP500']['value'] == 1.0
    assert out['NVDA']['dimensions'] == {'social': 1.0}                      # pays d'origine : le premier
    assert 'SOCIAL_STRESS US 2026-09' in out['SP500']['sources']
    assert 'CAC40' not in out                                                # France : observation, hors des moteurs
    assert 'GOLD' not in out                                                 # ni action ni indice : hors de la couche


def test_no_stress_or_no_measure_adds_nothing():
    assert D.fragility_by_asset(ASSETS, SEV_W, social=_social(us_stress=False)) == {}
    assert D.fragility_by_asset(ASSETS, SEV_W, social=None) == {}
    absent = {'countries': {'US': {'measured': False, 'stress': None, 'fragility': None}}}
    assert D.fragility_by_asset(ASSETS, SEV_W, social=absent) == {}


def test_the_three_dimensions_compose():
    bed = {'signals': [{'type': 'BOND_EQUITY_DIVERGENCE', 'severity': 'moderate'}]}     # taux américains : 0,6
    out = D.fragility_by_asset({'SP500': ASSETS['SP500']}, SEV_W, bed=bed, social=_social(us_stress=True))
    assert out['SP500']['dimensions'] == {'rates': 0.6, 'social': 1.0}
    assert out['SP500']['value'] == 1.0                                      # 1 − (1 − 0,6)(1 − 1)


def test_the_state_of_month_m_applies_to_the_market_of_month_m_plus_two():
    assert SF.target_month(datetime(2026, 11, 7)) == '2026-09'
    assert SF.target_month(datetime(2027, 1, 3)) == '2026-11'


def test_the_decisions_are_those_of_the_study():
    assert SF.DECISIONS['US']['fragility'] == 1.0 and SF.DECISIONS['US']['interval'][0] > 1
    assert SF.DECISIONS['FR']['fragility'] is None and SF.DECISIONS['FR']['interval'][0] < 1
    assert SF.DECISIONS['DE']['fragility'] is None and SF.DECISIONS['DE']['down_months_stressed'] < 10
    assert SF.country_fragility(_social(us_stress=True), 'FR') is None
