"""Lot 8 C de l'audit fonctionnel (20/12/2026) : indicateurs précurseurs mesurés et publiés, sans entrée moteur.

Défaut : `PRECURSOR_INDICATORS` n'était lu par aucun code et citait une série FRED « CAPE » inexistante et le TED arrêté.
Doublures : réponses FRED et caches BRI au format de `FREDConnector.get_series` et de `BISConnector.get_series`. Elles
prouvent l'assemblage, pas les valeurs : contrôle sur le serveur avec T8 (§ 2 et 11) puis `redis-cli GET economic:precursors`.
"""

import sys
from datetime import date, datetime

from Flask.modules.economic import precursors as pc


def _fred(obs, **meta):
    return {'series_id': 'X', 'observations': [{'date': d, 'value': v} for d, v in obs], **meta}


def test_a_fred_series_gives_a_dated_point_or_an_absence_with_its_reason():
    p = pc.from_fred(_fred([('2026-12-17', None), ('2026-12-16', 2.91)], title='HY OAS'), 'BAMLH0A0HYM2', 'D')
    assert (p['value'], p['date'], p['status'], p['series']) == (2.91, '2026-12-16', 'mesuré', 'BAMLH0A0HYM2')
    q = pc.from_fred({'success': False, 'error': 'Bad Request. The series does not exist.'}, 'CAPE', 'M')
    assert q['value'] is None and q['status'] == 'absent' and 'does not exist' in q['reason']


def test_bank_credit_growth_is_a_dated_year_on_year_change():
    obs = [((date(2026, 12, 9).toordinal() - 7 * i), 100.0 + (5.0 if i == 0 else 0)) for i in range(53)]
    entry = _fred([(date.fromordinal(o).isoformat(), v) for o, v in obs])
    p = pc.from_fred(entry, 'TOTBKCR', 'W', yoy_weeks=52)
    assert p['value'] == 5.0 and p['date'] == '2026-12-09' and p['reference_date'] == '2025-12-10'
    short = pc.from_fred(_fred([('2026-12-09', 1.0)]), 'TOTBKCR', 'W', yoy_weeks=52)
    assert short['status'] == 'absent'


def test_the_precursors_are_published_as_measures_never_as_engine_inputs():
    from Flask.modules.tradebot.config import PRECURSOR_INDICATORS
    fred = {'BAMLH0A0HYM2': _fred([('2026-12-16', 2.91)]), 'NETFI': {'success': False, 'error': 'HTTP 500'}}
    bis_total = {'success': True, 'data': {'US': {'latest_value': 151.2, 'latest_date': '2026-Q2', 'unit': '% PIB'}}}
    cp = {'value': 0.21, 'date': '2026-12-17', 'source': 'FRED (DCPF3M − DTB3)'}
    out = pc.build(fred, bis_total, None, _fred([('2026-12-17', 16.1)]), cp, None, None, PRECURSOR_INDICATORS,
                   now=datetime(2026, 12, 20, 8, 0))
    ind = out['indicators']
    assert out['engine_input'] is False
    assert ind['credit_cycle']['credit_to_gdp']['value'] == 151.2
    assert ind['credit_cycle']['credit_to_gdp']['reference'] == {'danger_above': 180}
    assert ind['risk_appetite']['cp_tbill_spread']['value'] == 0.21
    assert ind['risk_appetite']['vix']['reference'] == {'threshold_below': 15}
    assert ind['external_imbalance']['us_current_account']['status'] == 'absent'
    assert ind['credit_cycle']['credit_gap']['status'] == 'absent'
    assert 'reason' in ind['valuation_excess']['shiller_cape']
    assert out['measured'] == 4 and out['total'] == 10


def test_the_configuration_names_real_series():
    from Flask.modules.tradebot.config import PRECURSOR_INDICATORS
    flat = {k: v for g in PRECURSOR_INDICATORS.values() for k, v in g.items()}
    # Avant : 'series': 'CAPE' chez FRED (inexistante) et 'TEDRATE' (arrêté le 21/01/2022)
    assert flat['shiller_cape']['source'] == 'shiller'
    assert not any(v.get('series') == 'TEDRATE' for v in flat.values())


def test_without_xlrd_the_cape_is_absent_and_says_why(monkeypatch):
    monkeypatch.setitem(sys.modules, 'xlrd', None)          # import xlrd → ImportError
    p = pc.read_cape_from_shiller(lambda u: None, date(2026, 12, 20))
    assert p['status'] == 'absent' and 'xlrd' in p['reason']
