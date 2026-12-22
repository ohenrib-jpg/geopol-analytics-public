"""
Connecteur BLS et taux d'effort des États-Unis (décision de l'auteur du projet du 17/10/2026). Fonctions nouvelles.

Données : extrait réel du fichier en vrac `cx.data.1.AllData` (téléchargé le 17/10/2026) et référence figée
`data/bls_ce_quintiles.json` tirée du même fichier. Les doublures (faux réseau) prouvent la logique d'échec ; le
contrôle des valeurs réelles sur le serveur est dans la PR.
"""

import json
from pathlib import Path

import pytest

from Flask.modules.economic.connectors import bls

FIXTURES = Path(__file__).parent / 'fixtures'
EXCERPT = (FIXTURES / 'bls_cx_data_excerpt.txt').read_text(encoding='utf-8')


def test_bulk_data_is_parsed_and_unreadable_values_are_absent():
    series = bls.parse_bulk_data(EXCERPT)
    assert series['CXUWATERLB0102M']['2024-A01'] == 474.0
    assert '2024-A01' not in series['CXUINCAFTTXLB0102M']           # impôts 2024 non publiés : revenu après impôts absent
    only = bls.parse_bulk_data(EXCERPT, {'CXUWATERLB0102M'})
    assert set(only) == {'CXUWATERLB0102M'}


def test_bulk_access_without_contact_fails_explicitly():
    got = bls.fetch_bulk('cx', 'cx.data.1.AllData', contact='', get=lambda *a: pytest.fail('aucune requête'))
    assert got['success'] is False and 'BLS_CONTACT_EMAIL' in got['error']


def test_bulk_access_sends_the_configured_contact_only():
    seen = {}
    got = bls.fetch_bulk('cx', 'cx.item', contact='contact@example.org',
                         get=lambda url, ua: seen.update(url=url, ua=ua) or 'texte')
    assert got['success'] and seen['url'].endswith('/cx/cx.item') and 'contact@example.org' in seen['ua']


def test_an_exhausted_api_quota_is_a_failure_not_an_empty_series():
    refused = {'status': 'REQUEST_NOT_PROCESSED', 'message': ['daily threshold ... has been reached.'], 'Results': {}}
    got = bls.fetch_api(['CUUR0000SA0'], 2025, 2026, post=lambda url, payload: refused, api_key='')
    assert got['success'] is False and 'threshold' in got['error'] and got['series'] == {}


def test_the_api_uses_v2_with_a_key_and_batches_the_series():
    calls = []

    def post(url, payload):
        calls.append((url, payload))
        return {'status': 'REQUEST_SUCCEEDED', 'message': [], 'Results': {'series': [
            {'seriesID': s, 'data': [{'year': '2026', 'period': 'M09', 'value': '1.5'},
                                     {'year': '2026', 'period': 'M08', 'value': '-'}]} for s in payload['seriesid']]}}
    ids = [f'S{i}' for i in range(60)]
    got = bls.fetch_api(ids, 2025, 2026, post=post, api_key='clef')
    assert got['success'] and got['api_version'] == 2 and len(calls) == 2
    assert calls[0][0] == bls.API_V2 and calls[0][1]['registrationkey'] == 'clef'
    assert got['series']['S0'] == {'2026-M09': 1.5}                  # « - » : valeur non publiée, absente
    v1 = bls.fetch_api(ids[:30], 2025, 2026, post=post, api_key='')
    assert v1['api_version'] == 1 and len(calls) == 4 and 'registrationkey' not in calls[-1][1]


def test_the_us_effort_uses_the_last_year_with_after_tax_income():
    from Flask.modules.economic import household_budget as hb
    result = hb.effort_us()
    assert result['status'] == 'ok' and result['currency'] == 'USD'
    q1, q5 = result['quintiles']['QU1'], result['quintiles']['QU5']
    assert q1['survey_year'] == 2023                                  # 2024 : revenu après impôts non publié
    assert q1['effort_low'] == q1['effort_high'] and 'erreurs-types' in result['interval_basis']
    assert q1['effort_low'] > q5['effort_low']
    assert q1['compared_with'] == 2018 and q1['change_low'] is not None


def test_the_us_effort_chains_the_renamed_fuel_series():
    # Le BLS a remplacé GASOIL par GASFUEL en 2023 ; GASOIL 2023 vaut 1 (repère de rupture), jamais lu
    from Flask.modules.economic import household_budget as hb
    ref = json.loads(hb.US_REFERENCE_PATH.read_text(encoding='utf-8'))
    q = hb._us_effort_year(ref['series'], 'QU1', 2023)
    fuel = ref['series']['CXUGASFUELLB0102M']['2023-A01'] + ref['series']['CXUCAREPAIRLB0102M']['2023-A01']
    assert q['posts_pct_of_income']['carburant et entretien des véhicules'] == pytest.approx(
        fuel / q['income_usd'] * 100, abs=0.01)
    assert hb._us_effort_year(ref['series'], 'QU1', 2018) is not None   # GASOIL avant 2023


def test_without_reference_the_us_effort_is_unavailable():
    from Flask.modules.economic import household_budget as hb
    assert hb.effort_us({'series': {}})['status'] == 'unavailable'
