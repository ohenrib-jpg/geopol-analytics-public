"""
Risque pays, composante securite : sanctions comptees en regimes (option A, 10 octobre 2026).

Avant : le compte OFAC du profil securite cherchait le code pays en sous-chaine dans
les remarques de la liste non-SDN (« fr » dans « Africa », « us » dans « Russia ») ;
France, Allemagne, Etats-Unis, Suisse, Inde... obtenaient 100, comme la Russie.
Desormais : 20 points par autorite (US OFAC, UE, Royaume-Uni, ONU, Suisse) qui maintient
un regime de sanctions contre le pays, d'apres la table de reference verifiee.
"""

import pathlib

import pytest
from flask import Flask

from Flask.modules.investo_meter.service import InvestoMeterService
from Flask.modules.investo_meter.tests.test_service import make_service, put
from Flask.security_governance.opensanctions_connector import OpenSanctionsConnector

REPO = pathlib.Path(__file__).resolve().parents[4]
TABLE = OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES
AUTHORITIES = OpenSanctionsConnector.SANCTION_AUTHORITIES


def test_the_investo_copy_matches_the_reference_table():
    copy = InvestoMeterService._SANCTIONED_COUNTRIES
    assert copy == {code: len(info['sanctions_regimes']) for code, info in TABLE.items()}
    assert InvestoMeterService._SANCTION_AUTHORITY_COUNT == len(AUTHORITIES) == 5
    for code, info in TABLE.items():
        regimes = info['sanctions_regimes']
        assert set(regimes) <= set(AUTHORITIES) and len(regimes) == len(set(regimes)), code


def test_reference_table_facts():
    assert 'UN SC' not in TABLE['RU']['sanctions_regimes']          # veto russe : pas de regime de l'ONU
    assert len(TABLE['IR']['sanctions_regimes']) == 5               # ONU retablie le 27/09/2025
    assert 'US OFAC SDN' not in TABLE['SY']['sanctions_regimes']    # programme pays americain clos
    assert TABLE['CD']['sanctions_regimes'] and 'UA' not in TABLE   # RDC ajoutee ; l'Ukraine n'est pas visee
    assert TABLE['IR']['sanctions_regimes'] is not TABLE['KP']['sanctions_regimes']


@pytest.mark.parametrize('code,score', [('RU', 80), ('IR', 100), ('CN', 20), ('SY', 60), ('FR', 0), ('CH', 0)])
def test_sanctions_score_is_20_points_per_authority(code, score):
    assert make_service()._sanctions_score(code) == score


class FakeDashboard:
    """Profil securite avec le compte OFAC de l'ancien calcul (50 entrees « trouvees »)."""

    def __init__(self, corruption):
        self.corruption = corruption

    def get_country_profile(self, code):
        return {'success': True, 'data': {
            'corruption': {'current_score': self.corruption.get(code)},
            'sanctions': {'total_sanctions': 50},
            'humanitarian': {'datasets': [{'name': 'x'}]},     # cle en double dans le tableau de bord
        }}


@pytest.fixture
def svc(monkeypatch):
    service = make_service()
    monkeypatch.setattr(service, '_get_bis_connector', lambda: None)
    monkeypatch.setattr(service, '_get_imf_connector', lambda: None)
    return service


def _risk_in_app(service, code, corruption):
    app = Flask(__name__)
    app.config['security_analytics_dashboard'] = FakeDashboard(corruption)
    with app.app_context():
        return service._get_country_risk(code)


def test_the_ofac_substring_count_no_longer_reaches_the_risk(svc):
    # France : CC.EST 1,2 -> corruption 26 ; aucune sanction -> 0 ; securite (26 + 0) / 2
    risk, source = _risk_in_app(svc, 'FR', {'FR': 1.2})
    assert (risk, source) == (13.0, 'partial')                      # avant : (26 + 100) / 2 = 63
    # Russie : CC.EST -1,0 -> corruption 70 ; 4 autorites -> 80
    assert _risk_in_app(svc, 'RU', {'RU': -1.0})[0] == 75.0


def test_cached_wgi_score_stands_in_for_the_world_bank(svc):
    put(svc, 'wgi:scores:FR', {'control_corruption': 1.2})
    assert svc._get_country_risk('FR') == (13.0, 'partial')         # hors contexte d'application : pas de profil


def test_the_static_table_alone_does_not_make_a_live_score(svc):
    from Flask.modules.investo_meter.service import RISK_FALLBACK
    assert svc._get_country_risk('FR') == (RISK_FALLBACK['FR'], 'fallback')


def test_breakdown_shows_the_same_sanctions_and_survives_the_humanitarian_key(svc):
    app = Flask(__name__)
    app.config['security_analytics_dashboard'] = FakeDashboard({'VE': -1.5})
    with app.app_context():
        b = svc._get_country_risk_breakdown('VE')
    assert b['sanctions'] == 80 and b['corruption'] == 80.0 and b['governance'] == 77.0
    assert b['conflicts'] is None                                    # ni indice de conflit ni foyer RSS ici
    put(svc, 'wgi:scores:FR', {'control_corruption': 1.2})
    b = svc._get_country_risk_breakdown('FR')                        # sans profil : WGI en cache
    assert (b['sanctions'], b['corruption']) == (0, 26.0)


def test_asset_geo_score_uses_the_same_regime_counts(svc):
    put(svc, 'investo:countries', [{'code': 'IR', 'risk': 80, 'risk_source': 'live'}])
    hs = svc._heatmap()['IR']['energy']
    assert svc._compute_blended_geo_score(['IR'], 'energy') == round(min(100, hs * 0.4 + 80 * 0.4 + 30 * 0.67), 1)


def test_methodology_states_the_rule():
    html = (REPO / 'templates' / 'methodology.html').read_text(encoding='utf-8')
    assert '20 points per authority maintaining a sanctions regime against the country' in html
