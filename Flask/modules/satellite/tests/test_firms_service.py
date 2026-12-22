"""
Service FIRMS (audit satellite du 07/12/2026, 0.1) : NOAA-20 et NOAA-21 par défaut, fenêtre glissante réelle, échecs dits.

Constats sur l'ancien service : source par défaut Suomi NPP (arrêté le 02/11/2026) ; « days=1 » = jour UTC calendaire de
l'API (0 détection sur l'Europe à 00:51 UTC le 08/12/2026, 429 la veille) ; plage bornée à 10 jours quand l'API refuse
au-delà de 5 ; un texte d'erreur de l'API ou une exception devenait une collection vide sans `success`, et le message
d'exception de requests citait l'URL, donc la clé.

La fausse API applique la sémantique documentée (https://firms.modaps.eosdis.nasa.gov/api/area/ : sans date, « TODAY to
TODAY - (DAY_RANGE-1) » ; avec une date D, « [DATE] .. [DATE + DAY_RANGE-1] » ; DAY_RANGE de 1 à 5) et renvoie les
messages réels relevés le 08/12/2026 (HTTP 400, « Invalid MAP_KEY. », « Invalid day range. Expects [1..5]. »). Les
lignes CSV reprennent l'en-tête et des valeurs des fichiers publics de FIRMS du 08/12/2026. C'est une doublure : elle
prouve la logique ; les vraies valeurs se contrôlent sur le site (feuille de route, § 8.6).
"""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.satellite.services import firms_service as fs
from Flask.modules.satellite.services.firms_service import FIRMSService

KEY = 'cle-de-test-0123456789abcdef'
NOW = datetime(2026, 12, 8, 0, 51, tzinfo=timezone.utc)
HEADER = 'latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight'


def row(lat, lon, acq_date, acq_time, sat='N20', conf='nominal', frp='3.12'):
    return f'{lat},{lon},331.2,0.39,0.36,{acq_date},{acq_time},{sat},{conf},2.0NRT,290.1,{frp},D'


class Resp:
    """Réponse de requests : raise_for_status lève une HTTPError dont le message cite l'URL (donc la clé), comme
    requests le fait."""

    def __init__(self, status, text, url=''):
        self.status_code, self.text, self.url = status, text, url

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.exceptions.HTTPError(f'{self.status_code} Client Error: Bad Request for url: {self.url}')


class FakeFirmsApi:
    """API FIRMS par emprise : rows[source] = lignes CSV ; aujourd'hui = date UTC de NOW."""

    def __init__(self, rows=None, today=NOW.date(), key=KEY):
        self.rows, self.today, self.key, self.urls = rows or {}, today, key, []
        self.fail = {}            # source → Resp à renvoyer
        self.raise_for = {}       # source → exception à lever

    def get(self, url, timeout=None):
        self.urls.append(url)
        parts = url.split('/api/area/csv/')[1].split('/')
        key, source, _bbox, n = parts[:4]
        start = parts[4] if len(parts) > 4 else None
        if source in self.raise_for:
            raise self.raise_for[source]
        if key != self.key:
            return Resp(400, 'Invalid MAP_KEY.', url)
        if not n.isdigit() or not 1 <= int(n) <= 5:
            return Resp(400, 'Invalid day range. Expects [1..5].', url)
        if source in self.fail:
            return Resp(*self.fail[source], url)
        first = date.fromisoformat(start) if start else self.today - timedelta(days=int(n) - 1)
        last = first + timedelta(days=int(n) - 1)
        lines = [r for r in self.rows.get(source, []) if first <= date.fromisoformat(r.split(',')[5]) <= last]
        return Resp(200, '\n'.join([HEADER] + lines) + '\n', url)


@pytest.fixture
def api(monkeypatch):
    import requests
    fake = FakeFirmsApi()
    monkeypatch.setattr(requests, 'get', fake.get)
    monkeypatch.setenv('NASA_FIRMS_MAP_KEY', KEY)
    monkeypatch.setattr(fs, '_utcnow', lambda: NOW, raising=False)
    return fake


def _days(url):
    tail = url.split('/api/area/csv/')[1].split('/')
    return int(tail[3]), (tail[4] if len(tail) > 4 else None)


# ── Fenêtre glissante ────────────────────────────────────────────────────────

def test_one_day_is_the_last_24_hours_not_the_utc_calendar_day(api):
    """À 00:51 UTC, le jour UTC en cours est vide : l'ancien service répondait 0 détection."""
    api.rows['VIIRS_NOAA20_NRT'] = [row(36.1, 3.2, '2026-12-07', '133'), row(36.2, 3.3, '2026-12-07', '2340'),
                                    row(36.3, 3.4, '2026-12-07', '45'), row(36.4, 3.5, '2026-12-06', '2350')]
    r = FIRMSService().get_active_fires('-30,30,50,70', days=1, source='VIIRS_NOAA20_NRT')
    times = sorted(f['properties']['acq_time'] for f in r['features'])
    assert times == ['133', '2340']        # avant : [] ; 00:45 le 07/12 précède la fenêtre (07/12 00:51), le 06/12 aussi
    assert [_days(u) for u in api.urls] == [(2, None)]                     # la veille et le jour, en une requête
    assert r.get('success') is True and r['metadata']['window_hours'] == 24


def test_five_days_are_split_into_requests_the_api_accepts(api):
    FIRMSService().get_active_fires('0,0,1,1', days=5, source='VIIRS_NOAA20_NRT')
    assert [_days(u) for u in api.urls] == [(5, None), (1, '2026-12-03')]  # 03/12 au 08/12 : 6 jours UTC, 5 au plus par requête


def test_a_window_longer_than_five_days_never_asks_more_than_five(api):
    r = FIRMSService().get_active_fires('0,0,1,1', days=7, source='VIIRS_NOAA20_NRT')
    assert r['success'] is True                                            # avant : HTTP 400 « Invalid day range »
    assert all(n <= 5 for n, _ in (_days(u) for u in api.urls))


# ── Sources ──────────────────────────────────────────────────────────────────

def test_by_default_noaa_20_and_noaa_21_are_merged_and_each_detection_keeps_its_satellite(api):
    api.rows['VIIRS_NOAA20_NRT'] = [row(10, 10, '2026-12-07', '1201', 'N20')]
    api.rows['VIIRS_NOAA21_NRT'] = [row(10, 10, '2026-12-07', '1252', 'N21'), row(11, 11, '2026-12-08', '12', 'N21')]
    api.rows['VIIRS_SNPP_NRT'] = []
    r = FIRMSService().get_active_fires('-180,-90,180,90')
    assert r['success'] is True and r['metadata']['count'] == 3
    assert sorted(f['properties']['satellite'] for f in r['features']) == ['NOAA-20', 'NOAA-21', 'NOAA-21']
    assert set(r['metadata']['sources']) == {'VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT'}
    assert not any('VIIRS_SNPP_NRT' in u for u in api.urls)


def test_an_exact_duplicate_is_removed_and_counted_but_two_passes_are_two_detections(api):
    same = row(10, 10, '2026-12-07', '1201', 'N20')
    api.rows['VIIRS_NOAA20_NRT'] = [same, same]
    api.rows['VIIRS_NOAA21_NRT'] = [row(10, 10, '2026-12-07', '1252', 'N21')]
    r = FIRMSService().get_active_fires('0,0,20,20')
    assert r['metadata']['count'] == 2 and r['metadata']['duplicates_removed'] == 1


def test_an_unknown_source_is_refused_before_any_request(api):
    r = FIRMSService().get_active_fires('0,0,1,1', source='../../VIIRS_X')
    assert r['success'] is False and 'inconnue' in r['error'] and api.urls == []


# ── Échecs ───────────────────────────────────────────────────────────────────

def test_a_refused_key_is_a_failure_with_the_api_reason_and_the_key_is_never_shown(api, monkeypatch):
    monkeypatch.setenv('NASA_FIRMS_MAP_KEY', 'autre-cle-refusee-9876543210')
    r = FIRMSService().get_active_fires('0,0,1,1', source='VIIRS_NOAA20_NRT')
    assert 'autre-cle-refusee' not in json.dumps(r)                      # avant : l'URL et la clé dans metadata.error
    assert r.get('success') is False and 'Invalid MAP_KEY' in r['error']


def test_a_network_error_says_its_kind_without_the_url_that_carries_the_key(api):
    import requests
    api.raise_for['VIIRS_NOAA20_NRT'] = requests.exceptions.ConnectionError(
        f"HTTPSConnectionPool(host='firms.modaps.eosdis.nasa.gov', port=443): Max retries exceeded with url: "
        f"/api/area/csv/{KEY}/VIIRS_NOAA20_NRT/0,0,1,1/2")
    r = FIRMSService().get_active_fires('0,0,1,1', source='VIIRS_NOAA20_NRT')
    assert KEY not in json.dumps(r)                                       # avant : l'URL et la clé dans metadata.error
    assert r.get('success') is False and 'ConnectionError' in r['error']


def test_a_non_csv_answer_is_a_failure_not_an_empty_collection(api):
    api.fail['VIIRS_NOAA20_NRT'] = (200, 'Exceeding allowed transaction limit.')
    r = FIRMSService().get_active_fires('0,0,1,1', source='VIIRS_NOAA20_NRT')
    assert r['success'] is False and 'transaction limit' in r['error']


def test_one_failing_satellite_leaves_the_other_and_says_which(api):
    api.rows['VIIRS_NOAA20_NRT'] = [row(10, 10, '2026-12-07', '1201', 'N20')]
    api.fail['VIIRS_NOAA21_NRT'] = (503, 'Service Unavailable')
    r = FIRMSService().get_active_fires('0,0,20,20')
    assert r['success'] is True and r['metadata']['partial'] is True and r['metadata']['count'] == 1
    assert r['metadata']['sources']['VIIRS_NOAA21_NRT']['success'] is False
    assert 'HTTP 503' in r['metadata']['sources']['VIIRS_NOAA21_NRT']['error']


def test_zero_detection_is_a_failure_where_zero_is_not_a_measurement(api):
    """Monde entier, ou emprise qui compte toujours des détections : une source muette est en échec (Suomi NPP)."""
    api.rows['VIIRS_SNPP_NRT'] = []
    r = FIRMSService().get_active_fires('-180,-90,180,90', source='VIIRS_SNPP_NRT', empty_is_failure=True)
    assert r['success'] is False and 'aucune détection' in r['error']
    regional = FIRMSService().get_active_fires('0,0,1,1', source='VIIRS_SNPP_NRT')
    assert regional['success'] is True and regional['features'] == []   # ailleurs, zéro reste une réponse possible


def test_detections_dated_outside_the_requested_days_are_refused(api):
    """Garde contre une lecture de travers des dates de l'API (forme avec date de début, par exemple)."""
    api.fail['VIIRS_NOAA20_NRT'] = (200, '\n'.join([HEADER, row(1, 1, '2026-12-09', '100')]))
    r = FIRMSService().get_active_fires('0,0,1,1', source='VIIRS_NOAA20_NRT')
    assert r['success'] is False and 'hors des jours demandés' in r['error']


def test_without_a_key_the_failure_says_so(api, monkeypatch):
    monkeypatch.delenv('NASA_FIRMS_MAP_KEY')
    r = FIRMSService().get_active_fires('0,0,1,1')
    assert r['success'] is False and 'NASA_FIRMS_MAP_KEY' in r['error'] and r['metadata']['mode'] == 'wms_only'
    assert api.urls == []


def test_a_failure_is_not_cached(api):
    api.fail['VIIRS_NOAA20_NRT'] = (503, 'Service Unavailable')
    service = FIRMSService()
    assert service.get_active_fires('0,0,20,20', source='VIIRS_NOAA20_NRT')['success'] is False
    del api.fail['VIIRS_NOAA20_NRT']
    api.rows['VIIRS_NOAA20_NRT'] = [row(10, 10, '2026-12-07', '1201')]
    assert service.get_active_fires('0,0,20,20', source='VIIRS_NOAA20_NRT')['metadata']['count'] == 1


# ── Heure d'acquisition ──────────────────────────────────────────────────────

@pytest.mark.parametrize('acq_date,acq_time,expected', [
    ('2026-12-07', '949', datetime(2026, 12, 7, 9, 49, tzinfo=timezone.utc)),
    ('2026-12-07', '0', datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)),
    ('2026-12-07', '0033', datetime(2026, 12, 7, 0, 33, tzinfo=timezone.utc)),
    ('2026-12-07', '2460', None), ('2026-12-07', '', None), ('07/12/2026', '100', None), (None, '100', None),
])
def test_acquisition_time(acq_date, acq_time, expected):
    assert fs.acquired_at(acq_date, acq_time) == expected


def test_a_detection_without_a_readable_time_is_counted_not_placed_in_the_window(api):
    api.rows['VIIRS_NOAA20_NRT'] = [row(10, 10, '2026-12-07', '1201'), row(10, 11, '2026-12-07', 'xx')]
    r = FIRMSService().get_active_fires('0,0,20,20', source='VIIRS_NOAA20_NRT')
    assert r['metadata']['count'] == 1 and r['metadata']['undated_dropped'] == 1


# ── Route /active (route et service réels, fausse API) ───────────────────────

def _active(api, query):
    from flask import Flask
    from Flask.modules.satellite.routes_firms import create_firms_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_firms_blueprint(FIRMSService()))
    return app.test_client().get('/satellite/api/firms/active?' + query)


def _sources(api):
    return [u.split('/api/area/csv/')[1].split('/')[1] for u in api.urls]


def test_the_active_route_reads_noaa_20_and_noaa_21_by_default(api):
    api.rows['VIIRS_NOAA20_NRT'] = [row(10, 10, '2026-12-07', '1201', 'N20')]
    api.rows['VIIRS_NOAA21_NRT'] = [row(10, 10, '2026-12-07', '1252', 'N21')]
    r = _active(api, 'bbox=0,0,20,20')
    body = r.get_json()
    assert r.status_code == 200 and body['success'] is True and body['count'] == 2
    assert sorted(_sources(api)) == ['VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT']      # avant : VIIRS_SNPP_NRT
    assert body['metadata']['window_hours'] == 24


def test_the_active_route_says_a_failure_with_its_reason(api):
    api.fail['VIIRS_NOAA20_NRT'] = api.fail['VIIRS_NOAA21_NRT'] = (503, 'Service Unavailable')
    r = _active(api, 'bbox=0,0,20,20')
    body = r.get_json()
    assert r.status_code == 502 and body['success'] is False and 'HTTP 503' in body['error']   # avant : succès, 0 feu


def test_the_active_route_without_a_key_is_unavailable(api, monkeypatch):
    monkeypatch.delenv('NASA_FIRMS_MAP_KEY')
    r = _active(api, 'bbox=0,0,20,20')
    assert r.status_code == 503 and r.get_json()['success'] is False and api.urls == []


def test_the_active_route_refuses_an_unknown_source_before_any_request(api):
    r = _active(api, 'bbox=0,0,20,20&source=VIIRS_NOAA20_NRT/../x')
    assert r.status_code == 400 and api.urls == []


def test_leaflet_bounds_beyond_the_antimeridian_are_brought_back_to_the_world(api):
    _active(api, 'bbox=-270.5,-95,270.5,95&source=VIIRS_NOAA20_NRT')
    assert api.urls and api.urls[0].split('/api/area/csv/')[1].split('/')[2] == '-180,-90,180,90'


@pytest.mark.parametrize('bbox', ['10,10,10,20', '1,2,3', 'a,b,c,d', '0,50,10,40', 'nan,0,1,1'])
def test_an_empty_or_malformed_bbox_is_refused(api, bbox):
    assert _active(api, f'bbox={bbox}').status_code == 400 and api.urls == []
