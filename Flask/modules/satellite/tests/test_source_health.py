"""
Santé mesurée des sources du panneau satellite (audit satellite de décembre 2026, 0.6 ; défaut B6).

Constat sur l'ancien code : la ligne de santé comptait des couches déclarées (« NASA FIRMS (✓) » dès qu'une couche NASA
existait, vert pendant que FIRMS ne renvoyait rien) ; la grille FIRMS ne gardait pas la dernière acquisition de chaque
satellite et calculait sa dernière acquisition sur les seules cellules affichées ; le renouvellement du jeton Copernicus ne
laissait aucune trace d'échec. Ces tests échouent sur l'ancien code (module, route et champs absents).

Les grilles, statuts et jetons sont des doublures aux formes de Redis (`map:firms:grid`, `map:firms:status`,
`sat:cdse:token`) : elles prouvent la logique, pas l'état du serveur (commande du § 8.6 de l'audit).
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

NOW = datetime(2026, 12, 8, 21, 0, tzinfo=timezone.utc)
TOKEN = 'jeton-secret-0123456789'


def fire(lon, lat, sat, acq_date, acq_time, frp=5.0, conf='n'):
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'properties': {'satellite': sat, 'acq_date': acq_date, 'acq_time': acq_time, 'frp': frp, 'confidence': conf}}


def grid(sources, latest=None, generated='2026-12-08T20:30:00'):
    meta = {'generated_at': generated, 'sources': sources}
    if latest is not None:
        meta['latest_by_satellite'] = latest
    return {'type': 'FeatureCollection', 'features': [], 'metadata': meta}


OK20 = {'satellite': 'NOAA-20', 'success': True, 'count': 39006, 'error': None}
OK21 = {'satellite': 'NOAA-21', 'success': True, 'count': 35075, 'error': None}
KO21 = {'satellite': 'NOAA-21', 'success': False, 'count': 0, 'error': 'HTTP 503 : Service Unavailable'}


# ── Grille FIRMS : dernière acquisition par satellite ────────────────────────

def test_the_grid_keeps_the_latest_acquisition_of_each_satellite():
    from Flask.modules.satellite.firms_grid import aggregate_detections
    g = aggregate_detections([fire(10, 10, 'NOAA-20', '2026-12-08', '1342'), fire(20, 10, 'NOAA-20', '2026-12-08', '133'),
                              fire(30, 10, 'NOAA-21', '2026-12-08', '1250')])
    assert g['metadata']['latest_by_satellite'] == {'NOAA-20': '2026-12-08 13:42', 'NOAA-21': '2026-12-08 12:50'}


def test_the_latest_acquisition_counts_the_cells_beyond_the_display_cap():
    """La grille affiche les cellules les plus puissantes ; la plus récente peut être une petite cellule écartée."""
    from Flask.modules.satellite.firms_grid import aggregate_detections
    g = aggregate_detections([fire(10, 10, 'NOAA-20', '2026-12-08', '0130', frp=900.0),
                              fire(50, 10, 'NOAA-20', '2026-12-08', '1342', frp=1.0)], max_cells=1)
    assert g['metadata']['cells_shown'] == 1
    assert g['metadata']['acq_latest'] == '2026-12-08 13:42'               # avant : 01:30, celle de la cellule affichée


# ── FIRMS ────────────────────────────────────────────────────────────────────

def test_firms_reports_each_satellite_with_its_count_and_latest_acquisition():
    from Flask.modules.satellite.source_health import firms_health
    h = firms_health(grid({'VIIRS_NOAA20_NRT': OK20, 'VIIRS_NOAA21_NRT': OK21},
                          {'NOAA-20': '2026-12-08 17:48', 'NOAA-21': '2026-12-08 18:12'}), None, True, NOW)
    assert h['state'] == 'ok' and h['grid_age_minutes'] == 30
    assert h['satellites']['NOAA-20'] == {'source': 'VIIRS_NOAA20_NRT', 'success': True, 'count': 39006, 'error': None,
                                          'latest_acquisition': '2026-12-08T17:48:00Z', 'age_minutes': 192}


def test_a_failed_satellite_is_named_and_has_no_count_rather_than_zero():
    from Flask.modules.satellite.source_health import firms_health
    h = firms_health(grid({'VIIRS_NOAA20_NRT': OK20, 'VIIRS_NOAA21_NRT': KO21}, {'NOAA-20': '2026-12-08 17:48'}),
                     None, True, NOW)
    assert h['state'] == 'partial' and 'NOAA-21' in h['reason']
    assert h['satellites']['NOAA-21']['count'] is None and 'HTTP 503' in h['satellites']['NOAA-21']['error']


def test_a_grid_kept_after_a_failed_refresh_is_not_reported_as_healthy():
    from Flask.modules.satellite.source_health import firms_health
    failure = {'status': 'error', 'reason': 'empty', 'at': '2026-12-08T20:30:00Z'}
    h = firms_health(grid({'VIIRS_NOAA20_NRT': OK20, 'VIIRS_NOAA21_NRT': OK21}, {}, generated='2026-12-08T16:00:00'),
                     failure, True, NOW)
    assert h['state'] == 'partial' and h['grid_age_minutes'] == 300 and h['refresh_error']['reason'] == 'empty'


@pytest.mark.parametrize('failure,key,state,words', [
    ({'status': 'error', 'reason': 'empty', 'detail': 'sources muettes'}, True, 'failed', 'empty (sources muettes)'),
    (None, False, 'failed', 'clé NASA FIRMS absente'),
    (None, True, 'unknown', 'pas encore calculée'),
])
def test_without_a_grid_the_state_says_why(failure, key, state, words):
    from Flask.modules.satellite.source_health import firms_health
    h = firms_health(None, failure, key, NOW)
    assert h['state'] == state and words in h['reason'] and h['satellites'] == {}


def test_a_grid_computed_before_this_measure_says_its_latest_acquisition_is_unknown():
    from Flask.modules.satellite.source_health import firms_health
    h = firms_health(grid({'VIIRS_NOAA20_NRT': OK20}), None, True, NOW)
    assert h['satellites']['NOAA-20']['latest_acquisition'] is None and 'latest_reason' in h['satellites']['NOAA-20']


# ── EUMETView ────────────────────────────────────────────────────────────────

def test_eumetview_names_a_silent_layer():
    from Flask.modules.satellite.source_health import eumetview_health
    layers = {'S3A': {'satellite': 'Sentinel-3A', 'success': True, 'age_minutes': 206},
              'S3B': {'satellite': 'Sentinel-3B', 'success': False, 'error': 'couche muette'},
              'MTG': {'satellite': 'MTG FCI (0°)', 'success': True, 'age_minutes': 18}}
    h = eumetview_health({'success': True, 'layers': layers})
    assert h['state'] == 'partial' and 'Sentinel-3B' in h['reason'] and h['layers'] == layers
    assert eumetview_health(None)['state'] == 'unknown'


# ── GIBS ─────────────────────────────────────────────────────────────────────

class FakeGibs:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def get_wmts_url_for_layer(self, layer):
        self.asked.append(layer['gibs_product'])
        a = self.answers[layer['gibs_product']]
        if isinstance(a, Exception):
            raise a
        return a


def _gibs_layers(*products):
    return {f'gibs_{p}': {'type': 'gibs_wmts', 'gibs_product': p} for p in products} | {
        'google_satellite': {'type': 'satellite'}}


def test_gibs_counts_verified_late_absent_and_unverified_images():
    from Flask.modules.satellite.source_health import gibs_health
    svc = FakeGibs({'A': {'served_check': 'verified', 'latest_date': '2026-12-08', 'stale_series': False},
                    'B': {'served_check': 'verified', 'latest_date': '2026-11-30', 'stale_series': True},
                    'C': {'error': 'no_data'},
                    'D': {'served_check': 'unverified', 'unverified_reason': 'GIBS injoignable (ConnectTimeout)'},
                    'E': RuntimeError('sonde cassée')})
    h = gibs_health(svc, _gibs_layers('A', 'B', 'C', 'D', 'E'))
    assert sorted(svc.asked) == ['A', 'B', 'C', 'D', 'E']                 # seules les couches GIBS sont sondées
    assert h['state'] == 'partial' and h['layers_checked'] == 5 and h['verified'] == 2
    assert h['stale'] == [{'layer': 'gibs_B', 'latest_date': '2026-11-30'}] and h['no_data'] == ['gibs_C']
    assert [u['layer'] for u in h['unverified']] == ['gibs_D', 'gibs_E']


def test_gibs_without_any_verified_image_is_a_failure():
    from Flask.modules.satellite.source_health import gibs_health
    svc = FakeGibs({'A': {'served_check': 'unverified', 'unverified_reason': 'GIBS injoignable (ConnectTimeout)'}})
    h = gibs_health(svc, _gibs_layers('A'))
    assert h['state'] == 'failed' and 'ConnectTimeout' in h['reason']


# ── Copernicus ───────────────────────────────────────────────────────────────

def _epoch(t):
    return t.timestamp()


def test_copernicus_valid_token_is_ok_and_the_token_never_leaves_the_server():
    from Flask.modules.satellite.source_health import copernicus_health
    token = {'token': TOKEN, 'obtained_at': _epoch(NOW - timedelta(minutes=20)),
             'expires_at': _epoch(NOW + timedelta(minutes=39))}
    h = copernicus_health(True, token, {'success': True, 'at': '2026-12-08T20:40:00Z'}, NOW)
    assert h['state'] == 'ok' and h['token_age_minutes'] == 20 and h['token_expires_in_minutes'] == 39
    assert h['last_tile'] is None and 'aucune tuile' in h['tiles'] and TOKEN not in json.dumps(h)


def _valid_token():
    return {'token': TOKEN, 'obtained_at': _epoch(NOW - timedelta(minutes=20)),
            'expires_at': _epoch(NOW + timedelta(minutes=39))}


def test_copernicus_last_tile_served_by_the_server_is_measured():
    """Les tuiles passent par le serveur (audit satellite 2.1) : le dernier appel à Copernicus est publié, daté."""
    from Flask.modules.satellite.source_health import copernicus_health
    h = copernicus_health(True, _valid_token(), None, NOW, tiles={'success': True, 'error': None,
                                                                   'at': '2026-12-08T20:56:00Z'})
    assert h['state'] == 'ok' and h['tiles'] is None
    assert h['last_tile'] == {'success': True, 'at': '2026-12-08T20:56:00Z', 'age_minutes': 4, 'error': None}


def test_copernicus_valid_token_but_failed_last_tile_is_partial_with_its_reason():
    from Flask.modules.satellite.source_health import copernicus_health
    h = copernicus_health(True, _valid_token(), None, NOW, tiles={'success': False, 'error': 'Copernicus a répondu 503',
                                                                   'at': '2026-12-08T20:56:00Z'})
    assert h['state'] == 'partial' and 'Copernicus a répondu 503' in h['reason']


def test_copernicus_failed_refresh_is_a_failure_with_its_reason():
    from Flask.modules.satellite.source_health import copernicus_health
    expired = {'token': TOKEN, 'obtained_at': _epoch(NOW - timedelta(hours=2)), 'expires_at': _epoch(NOW - timedelta(hours=1))}
    h = copernicus_health(True, expired, {'success': False, 'at': '2026-12-08T20:40:00Z', 'error': 'HTTPError 401'}, NOW)
    assert h['state'] == 'failed' and 'HTTPError 401' in h['reason'] and TOKEN not in json.dumps(h)


@pytest.mark.parametrize('configured,state', [(False, 'not_configured'), (True, 'unknown')])
def test_copernicus_without_token_or_credentials(configured, state):
    from Flask.modules.satellite.source_health import copernicus_health
    assert copernicus_health(configured, None, None, NOW)['state'] == state


# ── Trace du renouvellement du jeton ─────────────────────────────────────────

class FakeRedis:
    def __init__(self):
        self.values = {}

    def set(self, key, value, ex=None):
        self.values[key] = json.loads(value)


class Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.exceptions.HTTPError(f'{self.status_code} Client Error: Unauthorized for url: https://x/token',
                                                response=self)

    def json(self):
        return self._body


@pytest.fixture
def cdse(monkeypatch):
    from Flask.tasks import yolo_tasks
    fake = FakeRedis()
    monkeypatch.setattr(yolo_tasks, '_get_redis', lambda: fake)
    monkeypatch.setenv('COPERNICUS_CLIENT_ID', 'client-id')
    monkeypatch.setenv('COPERNICUS_CLIENT_SECRET', 'secret-du-client')
    return yolo_tasks, fake


def test_a_successful_refresh_is_traced(cdse, monkeypatch):
    yolo_tasks, fake = cdse
    monkeypatch.setattr(yolo_tasks._req, 'post', lambda *a, **k: Resp(200, {'access_token': TOKEN, 'expires_in': 3600}))
    yolo_tasks.refresh_cdse_token()
    assert fake.values['sat:cdse:status']['success'] is True and fake.values['sat:cdse:status']['at']
    assert TOKEN not in json.dumps(fake.values['sat:cdse:status'])


def test_a_refused_refresh_is_traced_with_its_status_and_without_the_secret(cdse, monkeypatch):
    yolo_tasks, fake = cdse
    monkeypatch.setattr(yolo_tasks._req, 'post', lambda *a, **k: Resp(401, {}))
    yolo_tasks.refresh_cdse_token()
    st = fake.values['sat:cdse:status']
    assert st['success'] is False and st['error'] == 'HTTPError 401' and 'secret-du-client' not in json.dumps(st)


def test_missing_credentials_are_traced(cdse, monkeypatch):
    yolo_tasks, fake = cdse
    monkeypatch.delenv('COPERNICUS_CLIENT_SECRET')
    yolo_tasks.refresh_cdse_token()
    assert fake.values['sat:cdse:status'] == {'success': False, 'at': fake.values['sat:cdse:status']['at'],
                                              'error': 'credentials_missing'}


# ── Route ────────────────────────────────────────────────────────────────────

def test_the_route_reports_the_four_sources_without_the_token(monkeypatch):
    from flask import Flask
    from Flask.modules.satellite import routes_sources_health as rsh
    stored = {
        'map:firms:grid': grid({'VIIRS_NOAA20_NRT': OK20, 'VIIRS_NOAA21_NRT': KO21}, {'NOAA-20': '2026-12-08 17:48'}),
        'map:firms:status': None,
        'sat:cdse:token': {'token': TOKEN, 'obtained_at': _epoch(NOW - timedelta(minutes=5)),
                           'expires_at': _epoch(NOW + timedelta(minutes=50))},
        'sat:cdse:status': {'success': True, 'at': '2026-12-08T20:55:00Z'},
    }
    monkeypatch.setattr(rsh, '_read', lambda key: stored.get(key))
    monkeypatch.setattr(rsh, '_utcnow', lambda: NOW)

    class Firms:
        api_available = True

    class Eumet:
        def get_health(self):
            return {'success': True, 'layers': {'S3A': {'satellite': 'Sentinel-3A', 'success': True}}}

    class Catalog:
        def get_all_layers(self):
            return _gibs_layers('A')

    class WorldCover:                            # ajouté par S11 (audit satellite 0.7)
        def get_tile_template(self):
            return {'success': True, 'checked_at': '2026-12-08T20:59:00Z', 'vintage': 2021, 'source': 'PC'}

    app = Flask(__name__)
    app.register_blueprint(rsh.create_sources_health_blueprint(
        Firms(), Eumet(), FakeGibs({'A': {'served_check': 'verified', 'latest_date': '2026-12-08'}}), Catalog(), True,
        worldcover_service=WorldCover()))
    r = app.test_client().get('/satellite/api/sources/health')
    body = r.get_json()
    assert r.status_code == 200 and body['success'] is True and body['checked_at'] == '2026-12-08T21:00:00Z'
    assert {k: v['state'] for k, v in body['sources'].items()} == {
        'firms': 'partial', 'eumetview': 'ok', 'gibs': 'ok', 'worldcover': 'ok', 'copernicus': 'ok'}
    assert TOKEN not in r.get_data(as_text=True)
