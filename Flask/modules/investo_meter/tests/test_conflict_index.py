"""
Indice de conflit par pays (methode arbitree le 10 octobre 2026).

Score = le plus eleve de : violence meurtriere sur 12 mois (ACLED, echelle log, 100 a
100 000 morts/an) ; plancher de belligerance (UCDP/PRIO, parties principales : 60 guerre,
28,3 conflit arme) ; agitation sans morts (manifestations ACLED en ecarts-types robustes),
plafonnee a 30 pour une vague d'un mois, 45 pour deux, 60 a partir de trois, et ponderee
par la democratie (WGI Voice and Accountability).
"""

import csv
import importlib
import io
import json
import pathlib
import zipfile
from datetime import datetime

import pytest

from Flask.modules.investo_meter import conflict_index as ci
from Flask.modules.investo_meter.tests.test_service import make_service, put
hdx = importlib.import_module('Flask.security_governance.acled_hdx_connector')   # le paquet expose une instance du meme nom

REPO = pathlib.Path(__file__).resolve().parents[4]
NORMAL = [480, 500, 520, 540, 460]          # mediane 500, sigma robuste 29,7
VA_FR = 1.1587806                            # WGI 2025


def normal(n):
    return [NORMAL[i % 5] for i in range(n)]


# ── Echelle et poids ─────────────────────────────────────────────────────

def test_lethal_scale_keeps_the_ucdp_landmarks():
    assert ci.lethal_score(0) == 0 and ci.lethal_score(100_000) == 100.0
    assert (ci.MINOR_SCORE, ci.WAR_SCORE) == (28.3, 60.0)
    assert (ci.lethal_score(61206), ci.lethal_score(766), ci.lethal_score(5)) == (95.7, 57.7, 15.6)


def test_voice_weight_maps_wgi_to_0_1():
    assert ci.voice_weight(VA_FR) == pytest.approx(0.7318, abs=1e-4)
    assert (ci.voice_weight(-3), ci.voice_weight(3), ci.voice_weight(None)) == (0.0, 1.0, None)


def test_robust_z_has_a_poisson_floor_for_small_counts():
    assert ci.robust_z(3, [0] * 24) == 3.0                   # sigma >= 1
    assert ci.robust_z(130, [100] * 24) == pytest.approx(3.0)  # sigma >= racine(100)


# ── Agitation : plafond selon la duree, ponderation democratique ─────────

def test_one_month_wave_is_capped_at_half_the_war_threshold():
    u = ci.unrest_component(normal(26) + [1177], VA_FR)
    assert (u['months'], u['ceiling']) == (1, 30.0)
    assert u['score'] == round(ci.voice_weight(VA_FR) * 30.0, 1)


@pytest.mark.parametrize('surge_months,ceiling', [(2, 45.0), (3, 60.0), (5, 60.0)])
def test_lasting_waves_rise_to_the_war_threshold(surge_months, ceiling):
    u = ci.unrest_component(normal(30 - surge_months) + [1177] * surge_months, 1.0)
    assert u['ceiling'] == ceiling and u['score'] == round(ci.voice_weight(1.0) * ceiling, 1)


def test_weak_or_falling_unrest_and_missing_inputs():
    u = ci.unrest_component(normal(26) + [500 + 1.5 * 29.652], 2.5)       # z = 1,5 : non significatif
    assert u['months'] == 0 and u['score'] == pytest.approx(30.0 * 0.5, abs=0.1)
    assert ci.unrest_component(normal(26) + [100], 2.5)['score'] == 0.0     # en baisse
    assert ci.unrest_component(normal(24), 2.5) is None                     # moins de 24 mois de reference
    assert ci.unrest_component(normal(30), None) is None                    # sans indice WGI


def test_autocracy_weighs_the_same_wave_less():
    demo, auto = (ci.unrest_component(normal(26) + [1177], va) for va in (1.5, -1.6))
    assert auto['score'] < demo['score'] and auto['score'] == round(ci.voice_weight(-1.6) * 30, 1)


# ── Plancher de belligerance (UCDP/PRIO) ─────────────────────────────────

ACD_HEADER = ['conflict_id', 'location', 'side_a', 'side_a_2nd', 'side_b', 'side_b_2nd', 'year',
              'intensity_level', 'type_of_conflict', 'gwno_a', 'gwno_a_2nd', 'gwno_b', 'gwno_b_2nd', 'gwno_loc']
ACD_ROWS = [
    ['1', 'Russia, Ukraine', 'Government of Russia', 'Government of North Korea', 'Government of Ukraine', '',
     '2025', '2', '2', '365', '731', '369', '', '365, 369'],
    ['2', 'Iraq', 'Government of Iraq', 'Government of United States of America, Government of United Kingdom',
     'IS', '', '2025', '1', '4', '645', '2, 200', '', '', '645'],
    ['3', 'Yemen', 'Government of United Kingdom, Government of United States of America', '',
     'Government of Yemen (North Yemen)', '', '2025', '1', '2', '200, 2', '', '678', '', '678'],
    ['4', 'Switzerland', 'Government of Switzerland', '', 'X', '', '2024', '2', '3', '225', '', '', '', '225'],
]


def acd_rows():
    return [dict(zip(ACD_HEADER, r)) for r in ACD_ROWS]


def acd_zip():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(ACD_HEADER)
    w.writerows(ACD_ROWS)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('UcdpPrioConflict_v26_1.csv', buf.getvalue())
    return out.getvalue()


def test_floor_counts_primary_parties_of_the_latest_year_only():
    floors, year = ci.belligerency_floors(acd_rows())
    assert year == 2025
    assert floors['RU']['floor'] == floors['UA']['floor'] == 60.0
    assert floors['IQ']['floor'] == 28.3
    assert floors['US']['floor'] == floors['GB']['floor'] == 28.3   # parties principales au Yemen
    assert 'CH' not in floors                                        # 2024 : annee ecoulee
    assert 'Government of Russia' in floors['RU']['conflict']


def test_secondary_parties_get_no_floor():
    rows = [r for r in acd_rows() if r['conflict_id'] == '2']        # Irak seul : US et UK en soutien
    floors, _ = ci.belligerency_floors(rows)
    assert set(floors) == {'IQ'}


def test_combine_takes_the_highest_available_term():
    assert ci.combine(15.6, 0.0, 22.0) == 22.0 and ci.combine(57.7, 60.0, None) == 60.0
    assert ci.combine(None, None, None) is None


# ── Collecte (sources simulees) ──────────────────────────────────────────

class FakeACLED:
    def __init__(self, data):
        self.data, self.calls = data, []

    def get_monthly_totals(self, name, kind):
        self.calls.append((name, kind))
        if name not in self.data:
            raise ValueError(f'pas de jeu HDX pour {name}')
        return self.data[name][kind]


class FakeResp:
    def __init__(self, status=200, content=b'', payload=None):
        self.status_code, self.content, self._payload = status, content, payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')


WGI = [{'page': 1}, [
    {'country': {'id': 'FR', 'value': 'France'}, 'date': '2025', 'value': VA_FR},
    {'country': {'id': 'UA', 'value': 'Ukraine'}, 'date': '2025', 'value': -0.0835},
    {'country': {'id': 'RU', 'value': 'Russia'}, 'date': '2025', 'value': -1.44},
    {'country': {'id': '', 'value': 'Taiwan, China'}, 'date': '2025', 'value': 1.04695},
    {'country': {'id': 'BM', 'value': 'Bermuda'}, 'date': '2025', 'value': None},
]]


class FakeSession:
    def __init__(self, wgi_fails=False, ucdp_fails=False):
        self.wgi_fails, self.ucdp_fails, self.urls = wgi_fails, ucdp_fails, []

    def get(self, url, timeout=None):
        self.urls.append(url)
        if 'worldbank' in url:
            return FakeResp(500) if self.wgi_fails else FakeResp(payload=WGI)
        if 'acd-261' in url and not self.ucdp_fails:
            return FakeResp(content=acd_zip())
        return FakeResp(404)


def months(ref, n):
    return ci.months_back(ref, n)


def pv(fatalities_by_month):
    return {k: {'events': 10, 'fatalities': f} for k, f in fatalities_by_month.items()}


def demo(values, ref=(2026, 9)):
    return {k: {'events': v, 'fatalities': 0} for k, v in zip(months(ref, len(values)), values)}


def acled_data():
    last12 = months((2026, 9), 12)
    fr_pv = pv({k: (1 if i < 5 else 0) for i, k in enumerate(last12)})
    fr_pv[(2025, 9)] = {'events': 1, 'fatalities': 1000}       # hors fenetre de 12 mois
    fr_pv[(2026, 10)] = {'events': 1, 'fatalities': 5000}      # mois en cours, partiel : ignore
    return {
        'France': {'political_violence': fr_pv, 'demonstration': demo(normal(26) + [1177])},
        'Ukraine': {'political_violence': pv({k: 5000 for k in last12}), 'demonstration': demo(normal(27))},
        'Russia': {'political_violence': pv({k: (64 if i < 11 else 62) for i, k in enumerate(last12)}),
                   'demonstration': demo(normal(27))},
        'Taiwan': {'political_violence': pv({}), 'demonstration': demo(normal(27))},
    }


NOW = datetime(2026, 10, 9, 4, 50)
CODES = ['FR', 'UA', 'RU', 'TW', 'KY', 'HK']


def test_build_index_combines_the_three_sources():
    session = FakeSession()
    index = ci.build_index(CODES, FakeACLED(acled_data()), session, now=NOW)
    c = index['countries']
    assert index['reference_month'] == '2026-09'
    assert index['sources']['ucdp'] == {'status': 'ok', 'version': '26.1', 'year': 2025}
    assert any('acd-271' in u for u in session.urls)                 # version suivante essayee d'abord
    fr = c['FR']
    assert fr['fatalities_12m'] == 5 and fr['lethal'] == 15.6       # ni septembre 2025 ni octobre 2026
    assert (fr['unrest_months'], fr['unrest_ceiling']) == (1, 30.0)
    assert fr['score'] == fr['unrest'] == round(ci.voice_weight(VA_FR) * 30, 1)
    assert c['UA']['score'] == ci.lethal_score(60000) and c['UA']['floor'] == 60.0
    assert c['RU']['lethal'] == 57.7 and c['RU']['score'] == 60.0   # plancher : guerre en Ukraine
    assert c['TW']['voice'] == 1.047                               # rattache par son nom
    assert 'KY' in index['sources']['acled']['failed'] and 'KY' not in c
    assert 'HK' not in c                                             # pas de jeu ACLED : secours RSS


def test_reference_month_follows_acled_publication():
    data = acled_data()
    for name in data:
        for kind in data[name]:
            data[name][kind] = {k: v for k, v in data[name][kind].items() if k < (2026, 9)}
    index = ci.build_index(['FR'], FakeACLED(data), FakeSession(), now=NOW)
    assert index['reference_month'] == '2026-08'


def test_a_failed_source_keeps_its_last_known_value():
    first = ci.build_index(CODES, FakeACLED(acled_data()), FakeSession(), now=NOW)
    data = acled_data()
    del data['France']
    second = ci.build_index(CODES, FakeACLED(data), FakeSession(wgi_fails=True, ucdp_fails=True),
                            now=NOW, previous=first)
    fr = second['countries']['FR']
    assert fr['stale'] is True and fr['score'] == first['countries']['FR']['score']
    assert second['countries']['RU']['score'] == 60.0                # plancher de la veille
    assert second['countries']['UA']['voice'] == -0.084              # WGI de la veille
    assert second['sources']['wgi']['status'] == second['sources']['ucdp']['status'] == 'stale'


def test_every_displayed_country_but_hong_kong_has_an_acled_file():
    from Flask.modules.investo_meter.service import COUNTRIES
    assert [c['code'] for c in COUNTRIES if c['code'] not in ci.ACLED_NAMES] == ['HK']
    states = {c['code'] for c in COUNTRIES} - {'HK', 'KY', 'BM'}
    assert states <= set(ci.GW_TO_ISO2.values())
    assert ci.GW_TO_ISO2['325'] == 'IT' and ci.GW_TO_ISO2['365'] == 'RU' and ci.GW_TO_ISO2['666'] == 'IL'


# ── Score de risque et decomposition ─────────────────────────────────────

def _index(**countries):
    return {'computed_at': '2026-10-09T04:50:00Z', 'countries': countries}


@pytest.fixture
def svc(monkeypatch):
    service = make_service()
    monkeypatch.setattr(service, '_get_bis_connector', lambda: None)
    monkeypatch.setattr(service, '_get_imf_connector', lambda: None)
    return service


def test_risk_and_breakdown_read_the_same_conflict_index(svc):
    put(svc, ci.REDIS_KEY, _index(FR={'score': 22.0}))
    assert svc._get_country_risk('FR') == (22.0, 'partial')
    assert svc._get_country_risk_breakdown('FR')['conflicts'] == 22.0


def test_rss_hotspots_only_stand_in_without_the_index(svc):
    put(svc, ci.REDIS_KEY, _index(FR={'score': 22.0}))
    put(svc, 'sec:local_conflicts:7_1', {'features': [
        {'properties': {'location': 'Hong Kong', 'tension_score': 40}},
        {'properties': {'location': 'Paris', 'tension_score': 95}}]})
    assert svc._conflict_measure('FR') == (22.0, True)               # la tension RSS de Paris est ignoree
    assert svc._conflict_measure('HK') == (40, True)                 # Hong Kong : secours RSS


# ── Connecteur ACLED : second fichier par pays ───────────────────────────

def test_monthly_totals_sum_regions_and_skip_bad_rows(tmp_path, monkeypatch):
    conn = hdx.ACLEDHDXConnector(cache_dir=str(tmp_path))
    rows = [{'Country': 'Nigeria', 'Admin1': 'Borno', 'Month': 'September', 'Year': 2026, 'Events': 3, 'Fatalities': 7},
            {'Country': 'Nigeria', 'Admin1': 'Lagos', 'Month': 'September', 'Year': 2026, 'Events': 2, 'Fatalities': 1},
            {'Country': 'Nigeria', 'Admin1': 'Kano', 'Month': 'Sept', 'Year': 2026, 'Events': 9, 'Fatalities': 9}]
    monkeypatch.setattr(conn, '_get_country_data', lambda country, kind: rows)
    assert conn.get_monthly_totals('Nigeria') == {(2026, 9): {'events': 5, 'fatalities': 8}}


def test_demonstration_file_has_its_own_cache_and_no_fallback(tmp_path, monkeypatch):
    conn = hdx.ACLEDHDXConnector(cache_dir=str(tmp_path))
    assert conn._disk_cache_path('France').endswith('hdx_france.json.gz')     # cache existant inchange
    assert conn._disk_cache_path('France', 'demonstration').endswith('hdx_france__demonstration.json.gz')
    resources = [{'name': 'france_political_violence_events_and_fatalities_by_month-year', 'format': 'XLSX', 'url': 'pv'},
                 {'name': 'france_demonstration_events_by_month-year', 'format': 'XLSX', 'url': 'demo'}]
    fetched = []

    class Session:
        def get(self, url, params=None, timeout=None, allow_redirects=True):
            fetched.append(url)
            return type('R', (), {'ok': True, 'status_code': 200, 'content': b'x',
                                  'json': lambda self: {'result': {'resources': resources}}})()

    conn.session = Session()
    monkeypatch.setattr(conn, '_parse_xlsx', lambda content: [])
    conn._download_country('France', 'demonstration')
    assert fetched[-1] == 'demo'
    resources.pop()                                                   # plus de fichier de manifestations
    with pytest.raises(ValueError):
        conn._download_country('France', 'demonstration')
    conn._download_country('France')                                  # fichier par defaut : repli conserve
    assert fetched[-1] == 'pv'


# ── Planification et documentation ───────────────────────────────────────

def test_daily_task_is_scheduled_on_the_data_queue():
    src = (REPO / 'Flask' / 'celery_app.py').read_text(encoding='utf-8')
    assert "'task': 'geopol.investo.precompute_conflict_index'" in src
    assert "'geopol.investo.precompute_conflict_index': {'queue': 'data'}" in src
    assert "('geopol.investo.precompute_conflict_index',                'investo:conflict_index',  195)" in src
    tasks = (REPO / 'Flask' / 'tasks' / 'investo_tasks.py').read_text(encoding='utf-8')
    assert "name='geopol.investo.precompute_conflict_index'" in tasks and 'ci.build_index(' in tasks


def test_methodology_documents_the_index():
    html = (REPO / 'templates' / 'methodology.html').read_text(encoding='utf-8')
    for phrase in ('Conflict Index (0&ndash;100)', 'half the war threshold (30) for a one-month wave',
                   'Secondary parties (troops sent in support) are excluded', 'Lethal violence is not weighted by regime'):
        assert phrase in html


def test_index_is_json_serialisable():
    index = ci.build_index(CODES, FakeACLED(acled_data()), FakeSession(), now=NOW)
    assert json.loads(json.dumps(index))['countries']['FR']['score'] == index['countries']['FR']['score']


# ── Points chauds d'OMEGA (23/10/2026) : les guerres hors des pays affichés ──────────────────────────────────────────
# Relevé : le Yémen, le Soudan, la Syrie, le Liban, la Palestine, l'Éthiopie, la Somalie, le Sahel, l'Afghanistan et le
# Pakistan n'avaient aucun indice ; les guerres que la presse ne couvre plus n'avaient aucune mesure pour rester au
# graphe. Avant : ces pays n'étaient pas dans ACLED_NAMES et HOTSPOT_CODES n'existait pas.

def test_hotspot_countries_get_the_same_index():
    data = acled_data()
    last12 = months((2026, 9), 12)
    data['Yemen'] = {'political_violence': pv({k: 300 for k in last12}), 'demonstration': demo(normal(27))}
    codes = ['FR'] + list(ci.HOTSPOT_CODES)
    index = ci.build_index(codes, FakeACLED(data), FakeSession(), now=NOW)
    ye = index['countries']['YE']
    assert ye['fatalities_12m'] == 3600 and ye['lethal'] == ci.lethal_score(3600)
    assert ye['floor'] == 28.3                                        # UCDP : partie principale (gwno 678)
    assert 'SD' in index['sources']['acled']['failed'] and 'SD' not in index['countries']   # pas de données : absent


def test_every_hotspot_has_an_acled_name_and_a_state_code_but_palestine():
    assert set(ci.HOTSPOT_CODES) <= set(ci.ACLED_NAMES)
    assert set(ci.HOTSPOT_CODES) - set(ci.GW_TO_ISO2.values()) == {'PS'}    # pas un État du jeu Gleditsch-Ward
