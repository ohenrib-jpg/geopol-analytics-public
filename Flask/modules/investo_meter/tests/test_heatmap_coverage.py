"""
Heatmap d'exposition : chaque pays affiche a ses indices (correctif du 9 octobre 2026).

Avant : 24 des 51 pays de COUNTRIES (Suisse, Israel, Emirats, Italie, Indonesie...)
n'avaient pas de ligne dans HEATMAP_BASE. Leurs cases valaient 0 partout, ce qui
tirait aussi vers le bas les moyennes sectorielles et le GeoScore des actifs exposes.
"""

import json
import pathlib
import types

from flask import Flask

from Flask.modules.investo_meter.service import COUNTRIES, HEATMAP_BASE, RISK_FALLBACK, SECTORS
from Flask.modules.investo_meter.tests.test_service import make_service, put

REPO = pathlib.Path(__file__).resolve().parents[4]
SECTOR_IDS = {s['id'] for s in SECTORS}


def test_heatmap_coverage_every_displayed_country_has_a_full_row():
    missing = [c['code'] for c in COUNTRIES if c['code'] not in HEATMAP_BASE]
    assert missing == []
    for c in COUNTRIES:
        row = HEATMAP_BASE[c['code']]
        assert SECTOR_IDS <= set(row), c['code']
        assert all(isinstance(row[s], (int, float)) and 0 <= row[s] <= 100 for s in SECTOR_IDS), c['code']


def test_every_displayed_country_has_a_fallback_risk():
    assert [c['code'] for c in COUNTRIES if c['code'] not in RISK_FALLBACK] == []


def test_new_rows_derive_tech_like_the_others():
    ch = HEATMAP_BASE['CH']
    assert ch['tech'] == round(0.6 * ch['telecom'] + 0.4 * ch['semi'])


def _country(code, risk, source):
    return {'code': code, 'risk': risk, 'risk_source': source}


def test_heatmap_weights_live_risk_by_source_not_by_value():
    svc = make_service()
    # FR : score live egal a sa valeur de repli (25) — avant, pris pour du statique
    # CH : score de repli — ne doit pas etre traite comme une mesure live
    put(svc, 'investo:countries', [_country('FR', RISK_FALLBACK['FR'], 'live'),
                                   _country('CH', RISK_FALLBACK['CH'], 'fallback')])
    hm = svc.get_heatmap(force=True)
    factor = 0.6 + 0.4 * RISK_FALLBACK['FR'] / 100
    assert hm['FR']['energy'] == round(HEATMAP_BASE['FR']['energy'] * factor, 1)
    assert '_static' not in hm['FR'] and hm['_enriched'] is True
    assert hm['CH']['_static'] is True and hm['CH']['health'] == HEATMAP_BASE['CH']['health']
    assert all(c['code'] in hm for c in COUNTRIES)


def test_geo_score_of_a_country_outside_the_board_uses_its_fallback_risk():
    svc = make_service()
    put(svc, 'investo:countries', [])
    # Zone 'EU' du Trade-Bot, absente de COUNTRIES — avant, risque compte a 50
    expected = round(HEATMAP_BASE['EU']['defense'] * 0.4 + RISK_FALLBACK['EU'] * 0.4, 1)
    assert svc._compute_blended_geo_score(['EU'], 'defense') == expected


def test_new_country_weighs_in_the_asset_geo_score():
    svc = make_service()
    put(svc, 'investo:countries', [_country('IL', 70, 'live')])
    expected = round(HEATMAP_BASE['IL']['defense'] * 0.4 + 70 * 0.4, 1)
    assert svc._compute_blended_geo_score(['IL'], 'defense') == expected


def test_heatmap_route_serves_the_structural_base_while_warming():
    from Flask.modules.investo_meter.routes import create_investo_meter_blueprint

    class Svc:
        _redis = None

        def _redis_read(self, key):
            return None

    app = Flask(__name__)
    app.register_blueprint(create_investo_meter_blueprint(types.SimpleNamespace(), Svc()))
    body = json.loads(app.test_client().get('/investo-meter/api/heatmap').data)
    assert body['warming'] is True and body['heatmap']['_enriched'] is False
    assert body['heatmap']['IL'] == HEATMAP_BASE['IL']
    assert all(c['code'] in body['heatmap'] for c in COUNTRIES)


def test_page_shows_a_dash_for_a_missing_value_and_averages_known_values():
    js = (REPO / 'static' / 'js' / 'investo_meter.js').read_text(encoding='utf-8')
    table = js[js.index('function heatmapHTML'):js.index('function countryMiniMapSVG')]
    assert "return typeof v==='number'?v:null;" in table and "inv.heatmap_no_data" in table
    assert '||0;}' not in table
    cards = js[js.index('function renderSectorCards'):js.index('// mini trend')]
    assert ".filter(function(v){return typeof v==='number';})" in cards
    for lang in ('fr', 'en', 'es', 'ru', 'zh'):
        i18n = json.loads((REPO / 'static' / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))
        assert i18n['inv']['heatmap_no_data'], lang
