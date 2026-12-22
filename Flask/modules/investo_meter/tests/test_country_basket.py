"""
Panier de pays de l'Investo-Meter (10 octobre 2026) : 12 zones du Trade-Bot rejoignent
le tableau (Ukraine, Irak, Venezuela, Libye...), avec ce que chaque pays affiche exige.

- un code ISO3 pour le FMI : sans lui, l'API repondait vide (« CH » au lieu de « CHE »)
  et 25 des 51 pays n'avaient aucune donnee macro dans leur score de risque ;
- des mots-cles de conflit, une ligne de heatmap, une valeur de repli ;
- un historique de l'indice de risque qui ne saute pas le jour de l'ajout.
"""

import importlib.util
import json
import pathlib

from Flask.modules.investo_meter.service import (
    COUNTRIES, HEATMAP_BASE, RISK_FALLBACK, InvestoMeterService, same_basket_history,
)
from Flask.modules.investo_meter.tests.test_service import make_service, put

REPO = pathlib.Path(__file__).resolve().parents[4]
CODES = [c['code'] for c in COUNTRIES]

# Module charge par son fichier : le paquet connectors importe yfinance des son __init__
_spec = importlib.util.spec_from_file_location(
    'imf_connector_under_test', REPO / 'Flask' / 'modules' / 'economic' / 'connectors' / 'imf_connector.py')
imf_connector = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imf_connector)
ADDED = ['UA', 'IQ', 'VE', 'LY', 'DZ', 'KZ', 'UZ', 'MM', 'NE', 'CI', 'GH', 'PE']


def test_the_twelve_zones_are_displayed_once_with_their_data():
    assert set(ADDED) <= set(CODES) and len(CODES) == len(set(CODES)) == 63
    for code in ADDED:
        assert code in HEATMAP_BASE and code in RISK_FALLBACK, code
    country = next(c for c in COUNTRIES if c['code'] == 'UA')
    assert country['label'] == 'Ukraine' and -90 <= country['lat'] <= 90 and -180 <= country['lon'] <= 180


def test_every_displayed_country_has_conflict_keywords():
    zones = InvestoMeterService._COUNTRY_CONFLICT_ZONES
    assert [c for c in CODES if not zones.get(c)] == []


def test_every_displayed_country_reaches_the_imf_with_its_iso3_code():
    table = imf_connector._ISO2_TO_ISO3
    assert [c for c in CODES if c not in table] == []
    assert all(len(v) == 3 and v.isupper() for v in table.values())
    assert table['CH'] == 'CHE' and table['UA'] == 'UKR' and table['CI'] == 'CIV'


def _connector(monkeypatch, fetch):
    conn = imf_connector.IMFConnector(redis_client=None)
    conn._cache, conn._cache_ts = {}, {}                  # caches de classe : isoles pour le test
    monkeypatch.setattr(conn, '_fetch_sdmx_observations', fetch)
    return conn


def test_weo_queries_the_iso3_key(monkeypatch):
    keys = []
    conn = _connector(monkeypatch, lambda agency, flow, key, start_period=None: keys.append(key) or [])
    conn.get_weo_forecasts('CH')
    assert keys and all(k.startswith('CHE.') for k in keys)


def test_weo_caches_an_empty_answer(monkeypatch):
    calls = []
    conn = _connector(monkeypatch, lambda *a, **k: calls.append(a) or [])
    assert conn.get_weo_forecasts('KY') == {}
    n = len(calls)
    assert conn.get_weo_forecasts('KY') == {} and len(calls) == n      # Caimans hors WEO : pas de 2e salve


def test_conflicts_in_ukraine_now_feed_the_ukrainian_risk(monkeypatch):
    svc = make_service()
    put(svc, 'sec:local_conflicts:7_1', {'features': [
        {'properties': {'location': 'Kharkiv', 'tension_score': 90}}]})
    monkeypatch.setattr(svc, '_get_bis_connector', lambda: None)
    monkeypatch.setattr(svc, '_get_imf_connector', lambda: None)
    risk, source = svc._get_country_risk('UA')
    assert source == 'partial' and risk == 90.0


# ── Historique de l'indice : meme panier de pays ─────────────────────────

def _snap(date, by_country):
    return {'date': date, 'value': round(sum(by_country.values()) / len(by_country), 1),
            'by_country': by_country}


def test_added_countries_do_not_make_the_index_jump():
    snaps = [_snap('2026-10-08', {'FR': 20, 'DE': 30}),
             _snap('2026-10-09', {'FR': 22, 'DE': 30}),
             _snap('2026-10-10', {'FR': 22, 'DE': 30, 'UA': 86})]
    assert [s['value'] for s in snaps] == [25.0, 26.0, 46.0]            # avant : +20 en un jour
    hist = same_basket_history(snaps)
    assert [s['value'] for s in hist] == [45.3, 46.0, 46.0]             # seul FR a bouge (+2/3)
    assert hist[-1]['value'] == snaps[-1]['value']                      # derniere valeur = moyenne du tableau
    assert snaps[0]['value'] == 25.0                                    # l'original n'est pas modifie


def test_removed_country_leaves_the_basket_and_old_days_stay():
    snaps = [{'date': '2026-01-01', 'value': 40.0},                     # ancien format, sans detail
             _snap('2026-10-08', {'FR': 20, 'XX': 80}),
             _snap('2026-10-09', {'FR': 24})]
    hist = same_basket_history(snaps)
    assert hist[0] == snaps[0] and [s['value'] for s in hist[1:]] == [20.0, 24.0]
    assert same_basket_history([]) == []


def test_risk_history_is_served_on_the_current_basket():
    svc = make_service()
    put(svc, 'investo:risk_snapshots', [_snap('2026-10-08', {'FR': 20, 'DE': 30}),
                                        _snap('2026-10-09', {'FR': 20, 'DE': 30}),
                                        _snap('2026-10-10', {'FR': 20, 'DE': 30, 'UA': 85})])
    assert [h['value'] for h in svc.get_risk_history(force=True)] == [45.0, 45.0, 45.0]
    routes = (REPO / 'Flask' / 'modules' / 'investo_meter' / 'routes.py').read_text(encoding='utf-8')
    assert "same_basket_history(service._redis_read('investo:risk_snapshots') or [])" in routes


# ── Page : boites a defilement ───────────────────────────────────────────

def test_heatmap_and_country_filters_scroll_in_their_own_box():
    js = (REPO / 'static' / 'js' / 'investo_meter.js').read_text(encoding='utf-8')
    table = js[js.index('function heatmapHTML'):js.index('function countryMiniMapSVG')]
    assert '<div class="inv-hm-scroll"><table class="inv-hm"' in table and "'</tbody></table></div>'" in table
    assert 'inv.heatmap_scroll_hint' in table
    assert 'class="inv-filter-countries"' in js
    css = (REPO / 'templates' / 'investo_meter.html').read_text(encoding='utf-8')
    assert '.inv-hm-scroll { max-height: 440px; overflow: auto;' in css
    assert '.inv-hm-scroll thead th { position: sticky; top: 0;' in css
    assert '.inv-hm-scroll .row-label { position: sticky; left: 0;' in css
    for lang in ('fr', 'en', 'es', 'ru', 'zh'):
        i18n = json.loads((REPO / 'static' / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))
        assert '{n}' in i18n['inv']['heatmap_scroll_hint'], lang
