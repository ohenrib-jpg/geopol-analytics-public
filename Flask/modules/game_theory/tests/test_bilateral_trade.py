"""Commerce bilatéral mesuré pour le couplage économique (cache `comtrade:bilateral:{A}:{B}`, 12/12/2026).

Le connecteur COMTRADE est doublé par des réponses au format de `get_partner_series` : la logique est vérifiée, pas
les données du serveur. Valeurs attendues calculées à la main. Contrôle sur le serveur après la première collecte
(lundi 05:53) : `redis-cli GET comtrade:bilateral:CN:US`.
"""

import math

import pytest

from Flask.modules.game_theory import bilateral_trade as bt
from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine

CODES = {'CN': '156', 'US': '842', 'IR': '364', 'PK': '586', 'IN': '699'}


def cell(world, partner_code=None, bilateral=None):
    out = {'0': {'value_usd': world}}
    if partner_code is not None and bilateral is not None:
        out[partner_code] = {'value_usd': bilateral}
    return out


class FakeConnector:
    """Réponses par appel : totaux (cmd TOTAL) puis chapitres."""

    def __init__(self, totals, chapters=None, fail=None):
        self.totals, self.chapters, self.fail, self.calls = totals, chapters or {}, fail, []

    def reporter_code(self, iso2):
        return CODES.get(iso2)

    def get_partner_series(self, reporters, hs_codes, years, flow='M', freq='A'):
        self.calls.append((tuple(reporters), tuple(hs_codes), tuple(years)))
        if self.fail:
            return {'success': False, 'error': self.fail}
        if hs_codes == ['TOTAL']:
            return {'success': True, 'values': self.totals}
        return {'success': True, 'values': self.chapters}


# Chine et États-Unis déclarent 2022 (pic) et 2025 ; importations de chacun depuis l'autre et totaux
TOTALS = {
    '156': {'TOTAL': {'2022': cell(2700.0, '842', 180.0), '2025': cell(2600.0, '842', 160.0)}},
    '842': {'TOTAL': {'2022': cell(3300.0, '156', 540.0), '2025': cell(3200.0, '156', 440.0)}},
}
CHAPTERS = {
    '156': {'27': {'2022': {'842': {'value_usd': 10.0}}, '2025': {'842': {'value_usd': 2.0}}},
            '85': {'2022': {'842': {'value_usd': 30.0}}, '2025': {'842': {'value_usd': 25.0}}}},
    '842': {'85': {'2022': {'156': {'value_usd': 200.0}}, '2025': {'156': {'value_usd': 150.0}}},
            '30': {'2022': {'0': {'value_usd': 1.0}}, '2025': {'0': {'value_usd': 1.0}}}},
}


def test_mutual_dependence_level_and_decline_against_the_peak():
    conn = FakeConnector(TOTALS, CHAPTERS)
    r = bt.build_pair(conn, 'CN', 'US', 2025)
    share_cn, share_us = 160 / 2600, 440 / 3200
    assert r['shares']['CN']['share'] == pytest.approx(share_cn, abs=1e-6)
    assert r['shares']['US']['share'] == pytest.approx(share_us, abs=1e-6)
    assert r['coupling_index'] == pytest.approx(min(1, math.sqrt(share_cn * share_us) / 0.10), abs=1e-4)
    # Pic : 2022 (180 + 540 = 720) ; récent : 2025 (160 + 440 = 600)
    assert (r['baseline_year'], r['current_year']) == (2022, 2025)
    assert r['total_baseline'] == 720 and r['total_current'] == 600 and r['retention'] == pytest.approx(0.8333, 1e-4)
    # Énergie (27) : 10 → 2 ; technologies duales (84, 85, 90) : 30 + 200 → 25 + 150 ; un chapitre sans ligne vaut 0
    assert r['sectors']['energy'] == {'current': 2.0, 'baseline': 10.0}
    assert r['sectors']['dual_use_tech'] == {'current': 175.0, 'baseline': 230.0}
    assert r['sectors']['health'] == {'current': 0.0, 'baseline': 0.0}
    # Deux appels : totaux sur dix ans, chapitres sur les deux années seulement
    assert conn.calls[0][2] == tuple(range(2016, 2026)) and conn.calls[1][2] == (2022, 2025)


def test_a_country_that_does_not_declare_leaves_the_coupling_absent():
    totals = {'842': {'TOTAL': {'2024': cell(3200.0, '364', 0.06), '2025': cell(3200.0, '364', 0.05)}}}
    r = bt.build_pair(FakeConnector(totals), 'IR', 'US', 2025)
    assert r['success'] is True and r['coupling_index'] is None
    assert 'IR' in r['reason'] and r['shares']['IR']['status'] == 'absent'
    # Le déclin se lit sur le seul déclarant (panel constant), sans inventer la part de l'Iran
    assert r['panel'] == ['842'] and r['total_current'] == 0.05


def test_a_declaration_too_old_is_not_used_for_the_level():
    totals = dict(TOTALS)
    totals['156'] = {'TOTAL': {'2019': cell(2000.0, '842', 100.0)}}
    r = bt.build_pair(FakeConnector(totals, CHAPTERS), 'CN', 'US', 2025)
    assert r['coupling_index'] is None and '2019' in r['shares']['CN']['reason']


def test_a_comtrade_failure_is_reported_and_writes_nothing():
    r = bt.build_pair(FakeConnector({}, fail='Quota epuise (403)'), 'CN', 'US', 2025)
    assert r['success'] is False and r['coupling_index'] is None and '403' in r['reason']


def test_sectors_stay_absent_when_a_year_is_missing_from_the_chapter_breakdown():
    chapters = {'156': {'27': {'2025': {'842': {'value_usd': 2.0}}}}, '842': CHAPTERS['842']}
    r = bt.build_pair(FakeConnector(TOTALS, chapters), 'CN', 'US', 2025)
    assert r['sectors'] == {} and 'incomplète' in r['sectors_error']


def test_the_engine_reads_the_measured_level_and_the_sector_decline():
    payload = bt.build_pair(FakeConnector(TOTALS, CHAPTERS), 'CN', 'US', 2025)
    e = EconomicCouplingEngine()
    e._redis_get = lambda key: payload if key == 'comtrade:bilateral:CN:US' else None
    r = e.compute_coupling('CN', 'US')
    assert r.status == 'measured' and r.coupling_index == pytest.approx(payload['coupling_index'], abs=1e-4)
    # Énergie tombée à 20 % de son pic : niveau 3 de l'échelle des sanctions
    assert r.sector_breakdown['energy'] == 0.2 and r.escalation_level == 3
    absent = e.compute_coupling('PK', 'IN')
    assert absent.status == 'absent' and absent.game_modifier is None


def test_the_engine_passes_on_the_reason_of_an_absent_level():
    payload = bt.build_pair(FakeConnector({'842': {'TOTAL': {'2025': cell(3200.0, '364', 0.05)}}}), 'IR', 'US', 2025)
    e = EconomicCouplingEngine()
    e._redis_get = lambda key: payload if key == 'comtrade:bilateral:IR:US' else None
    r = e.compute_coupling('IR', 'US')
    assert r.status == 'absent' and 'IR' in r.interpretation


def test_collect_covers_the_pairs_of_the_scenarios():
    keys = set(bt.collect(FakeConnector(TOTALS, CHAPTERS), last_year=2025))
    assert keys == {'comtrade:bilateral:IR:US', 'comtrade:bilateral:CN:US', 'comtrade:bilateral:PK:IN'}
