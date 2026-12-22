"""
Feux actifs FIRMS en grille (audit /map, A4 ; audit satellite du 07/12/2026, 0.1 et 0.3).

Avant : la 2D et la 3D téléchargeaient chacune les détections brutes (58 493 le 6 octobre, 12 Mo) et n'affichaient que les
8 000 plus puissantes après un tri dans le navigateur. Désormais : une tâche Celery agrège en cellules de 0,5° et dépose
la grille dans Redis ; la route /satellite/api/firms/grid ne fait que la lire.

Audit satellite du 07/12/2026 : la grille lisait Suomi NPP (arrêté le 02/11/2026) et la route répondait « succès » sans
grille (clé absente, tâche en échec, calcul en cours) ; /map retombait alors sur une couche Terra qui n'affichait rien.
Elle lit NOAA-20 et NOAA-21 sur 24 h glissantes, et une réponse sans grille est un échec qui dit pourquoi. Les faux
services sont des doublures : ils prouvent la logique, pas les données (commandes de contrôle, § 8.6 de l'audit).
"""

import pathlib
import types

import pytest
from flask import Flask

from Flask.modules.satellite.firms_grid import (
    CELL_DEG, HIGH, LOW, MAX_CELLS, NOMINAL, WORLD_BBOX, aggregate_detections, build_world_grid, confidence_class)
from Flask.modules.satellite.routes_firms import GRID_KEY, create_firms_blueprint
from Flask.modules.satellite.services.firms_service import DEFAULT_SOURCES, EMPTY_REASON

ROOT = pathlib.Path(__file__).resolve().parents[3]


def det(lat, lon, frp=10.0, conf='n', date='2026-10-06', time='33', sat=None):
    props = {'frp': frp, 'confidence': conf, 'acq_date': date, 'acq_time': time, 'brightness': 301.2}
    if sat:
        props['satellite'] = sat
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]}, 'properties': props}


# ── Confiance ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('value,expected', [
    ('l', LOW), ('L', LOW), ('low', LOW), ('n', NOMINAL), ('h', HIGH), ('high', HIGH),
    (10, LOW), ('29.9', LOW), (30, NOMINAL), (79, NOMINAL), (80, HIGH), (100, HIGH),
    (None, NOMINAL), ('?', NOMINAL), ('', NOMINAL),
])
def test_confidence_class(value, expected):
    assert confidence_class(value) == expected


# ── Agrégation ───────────────────────────────────────────────────────────────

def test_detections_in_the_same_cell_are_merged_with_their_power():
    g = aggregate_detections([det(10.10, 20.10, 10), det(10.20, 20.20, 30), det(10.40, 20.40, 5, 'h', time='1234')])
    assert len(g['features']) == 1
    p = g['features'][0]['properties']
    assert p['count'] == 3 and p['frp_total'] == 45.0 and p['frp_max'] == 30.0 and p['high_confidence'] == 1
    assert p['acq_date'] == '2026-10-06' and p['acq_time'] == '1234'          # la plus récente de la cellule


def test_cell_position_is_the_power_weighted_barycentre():
    g = aggregate_detections([det(10.0, 20.0, 90), det(10.4, 20.4, 10)])
    lon, lat = g['features'][0]['geometry']['coordinates']
    assert lat == pytest.approx(10.04, abs=1e-3) and lon == pytest.approx(20.04, abs=1e-3)   # tiré vers le feu le plus fort


def test_neighbouring_cells_stay_separate_and_are_sorted_by_total_power():
    g = aggregate_detections([det(10.1, 20.1, 5), det(10.1, 20.9, 50), det(-40.2, -70.2, 20)])
    assert [f['properties']['frp_total'] for f in g['features']] == [50.0, 20.0, 5.0]
    assert g['metadata']['cells_total'] == 3


def test_low_confidence_is_dropped_and_counted_not_silently_lost():
    g = aggregate_detections([det(1, 1, 10, 'l'), det(1, 1, 10, 'l'), det(1, 1, 10, 'n'), det(2, 2, 10, 15)])
    m = g['metadata']
    assert m['detections_total'] == 4 and m['low_confidence_dropped'] == 3 and m['detections_kept'] == 1
    assert m['cells_total'] == 1


def test_invalid_coordinates_are_counted_and_skipped():
    bad = [{'geometry': None}, {'geometry': {'coordinates': ['x', 'y']}}, det(95, 0), det(0, 200), det(float('nan'), 0), det(5, 5)]
    g = aggregate_detections(bad)
    assert g['metadata']['invalid_dropped'] == 5 and len(g['features']) == 1


def test_a_detection_without_power_still_counts():
    g = aggregate_detections([det(3, 3, None), det(3, 3, 'abc'), det(3, 3, -2)])
    p = g['features'][0]['properties']
    assert p['count'] == 3 and p['frp_total'] == 0.0 and p['frp_max'] == 0.0


def test_extreme_coordinates_fall_in_a_cell():
    g = aggregate_detections([det(90, 180, 1), det(-90, -180, 1)])
    assert len(g['features']) == 2


def test_acquisition_time_is_zero_padded_and_latest_is_reported():
    g = aggregate_detections([det(1, 1, 1, time='33'), det(50, 50, 1, date='2026-10-06', time='2038'),
                              det(60, 60, 1, date='2026-10-05', time='2359')])
    assert g['metadata']['acq_latest'] == '2026-10-06 20:38'
    assert {f['properties']['acq_time'] for f in g['features']} == {'0033', '2038', '2359'}


def test_cap_keeps_the_most_powerful_cells_and_the_total_is_kept():
    detections = [det(-60 + (i % 100) * 1.0, -170 + (i // 100) * 1.0, float(i)) for i in range(300)]
    g = aggregate_detections(detections, max_cells=100)
    assert len(g['features']) == 100 and g['metadata']['cells_total'] == 300 and g['metadata']['cells_shown'] == 100
    assert min(f['properties']['frp_total'] for f in g['features']) >= 200      # les 200 plus faibles sont tombées


def test_empty_input_gives_an_empty_valid_collection():
    g = aggregate_detections([])
    assert g['type'] == 'FeatureCollection' and g['features'] == [] and g['metadata']['acq_latest'] is None


def test_defaults_are_the_documented_ones():
    assert CELL_DEG == 0.5 and MAX_CELLS >= 5620        # 5 620 cellules le 6 octobre : le plafond ne doit pas rogner un jour ordinaire


# ── Route /grid ──────────────────────────────────────────────────────────────

class FakeService:
    def __init__(self, key=True):
        self.api_available = key
        self.mode = 'api' if key else 'wms_only'


def _client(monkeypatch, stored=None, key=True, failure=None):
    import Flask.utils.redis_cache as rc
    calls = []
    monkeypatch.setattr(rc, 'redis_get', lambda k: stored if k == GRID_KEY else (failure if k == 'map:firms:status' else None))

    class R:
        def set(self, *a, **k):
            calls.append(a)
            return True
    monkeypatch.setattr(rc, 'redis_conn', lambda: R())
    app = Flask(__name__)
    app.register_blueprint(create_firms_blueprint(FakeService(key)))
    return app.test_client(), calls


def test_grid_route_serves_the_redis_grid_in_the_active_response_shape(monkeypatch):
    stored = aggregate_detections([det(10, 20, 30), det(40, 50, 5)])
    c, _ = _client(monkeypatch, stored)
    body = c.get('/satellite/api/firms/grid').get_json()
    assert body['success'] is True and body['mode'] == 'api' and body['count'] == 2
    assert body['data']['features'][0]['properties']['frp_total'] == 30.0         # raw.data.features : lu par le globe tel quel
    assert body['metadata']['cells_total'] == 2


def test_grid_route_without_a_key_says_so_and_asks_for_nothing(monkeypatch):
    """Avant : « succès » et status 'wms_only', d'où le repli de /map sur une couche Terra qui n'affichait rien."""
    c, calls = _client(monkeypatch, stored=None, key=False)
    body = c.get('/satellite/api/firms/grid').get_json()
    assert body['success'] is False and body['count'] == 0 and body['mode'] == 'wms_only'
    assert body['metadata'] == {'status': 'error', 'reason': 'no_map_key'}
    assert calls == []


def test_grid_route_cold_cache_reports_warming_and_queues_the_task_once(monkeypatch):
    queued = []
    sched = types.ModuleType('Flask.tasks.scheduled_tasks')
    sched.fetch_firms_snapshot = types.SimpleNamespace(apply_async=lambda **kw: queued.append(kw))
    monkeypatch.setitem(__import__('sys').modules, 'Flask.tasks.scheduled_tasks', sched)
    c, calls = _client(monkeypatch, stored=None)
    body = c.get('/satellite/api/firms/grid').get_json()
    assert body['count'] == 0 and body['metadata']['status'] == 'warming'
    assert body['success'] is False                                    # pas de grille : jamais un « succès » vide
    assert queued == [{'queue': 'data'}] and len(calls) == 1           # verrou posé, tâche déclenchée


def test_grid_route_says_error_and_why_when_the_task_keeps_failing_instead_of_warming_forever(monkeypatch):
    """Constaté au déploiement : la clé NASA est dans l'environnement de gunicorn mais pas dans celui de Celery -> la tâche
    échoue à chaque passage et la route répondait « warming » indéfiniment, sans rien dire à l'utilisateur."""
    queued = []
    sched = types.ModuleType('Flask.tasks.scheduled_tasks')
    sched.fetch_firms_snapshot = types.SimpleNamespace(apply_async=lambda **kw: queued.append(kw))
    monkeypatch.setitem(__import__('sys').modules, 'Flask.tasks.scheduled_tasks', sched)
    c, _ = _client(monkeypatch, stored=None, failure={'status': 'error', 'reason': 'no_map_key', 'at': '2026-10-06T23:10:00Z'})
    body = c.get('/satellite/api/firms/grid').get_json()
    assert body['success'] is False and body['count'] == 0             # avant : success True sur une grille vide
    assert body['metadata'] == {'status': 'error', 'reason': 'no_map_key', 'at': '2026-10-06T23:10:00Z'}
    assert queued == [{'queue': 'data'}]                      # la tâche est relancée : une réparation se voit toute seule


def test_a_good_grid_wins_over_a_stale_failure_trace(monkeypatch):
    stored = aggregate_detections([det(10, 20, 30)])
    c, _ = _client(monkeypatch, stored, failure={'status': 'error', 'reason': 'empty', 'at': '2026-12-08T01:00:00Z'})
    body = c.get('/satellite/api/firms/grid').get_json()
    assert body['count'] == 1 and 'status' not in body['metadata']
    # … mais la grille servie dit que le dernier calcul a échoué (elle date d'avant)
    assert body['metadata']['refresh_error'] == {'reason': 'empty', 'at': '2026-12-08T01:00:00Z'}


def test_the_existing_raw_route_is_untouched(monkeypatch):
    c, _ = _client(monkeypatch)
    assert c.get('/satellite/api/firms/active').status_code == 400       # bbox toujours requis


# ── Planification et tâche ───────────────────────────────────────────────────

def test_the_task_is_scheduled_routed_and_uses_the_world_grid():
    src = (ROOT / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    body = src[src.index('def fetch_firms_snapshot'):src.index("name='Flask.tasks.scheduled_tasks.fetch_who_snapshot'")]
    # avec le contrôle croisé Sentinel-3 SLSTR (audit satellite 0.6, S10 ; test_cross_check.py)
    assert 'build_world_grid(service, slstr_service=EUMETViewFRPService())' in body and "'map:firms:grid'" in body
    assert WORLD_BBOX == '-180,-90,180,90'
    assert 'kept_previous' in body                                       # un échec ne remplace pas une bonne grille
    # chaque échec laisse une trace lisible par la route (même quand la grille précédente est conservée), le succès l'efface
    assert "_firms_report('no_map_key')" in body and "_firms_report('exception'" in body
    assert body.index("_firms_report(reason, built['detail'])") < body.index('kept_previous')
    assert '_firms_report(None)' in body and "'map:firms:status'" in src
    celery_src = (ROOT / 'celery_app.py').read_text(encoding='utf-8')
    assert "'Flask.tasks.scheduled_tasks.fetch_firms_snapshot'" in celery_src
    assert "'map-firms'" in celery_src and GRID_KEY == 'map:firms:grid'


# ── Grille mondiale : NOAA-20 et NOAA-21, 24 h glissantes (audit satellite du 07/12/2026, 0.1) ──────────────────────

class WorldService:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def get_active_fires(self, bbox, days=1, source=None, empty_is_failure=False):
        self.calls.append({'bbox': bbox, 'days': days, 'source': source, 'empty_is_failure': empty_is_failure})
        return self.answer


def _statuses(n20=(True, 2, None), n21=(True, 1, None)):
    return {'VIIRS_NOAA20_NRT': {'satellite': 'NOAA-20', 'success': n20[0], 'count': n20[1], 'error': n20[2]},
            'VIIRS_NOAA21_NRT': {'satellite': 'NOAA-21', 'success': n21[0], 'count': n21[1], 'error': n21[2]}}


def test_the_world_grid_reads_both_noaa_satellites_over_the_last_24_hours():
    answer = {'success': True, 'features': [det(10, 20, 5, sat='NOAA-20'), det(10.1, 20.1, 7, sat='NOAA-20'),
                                            det(-5, 30, 9, sat='NOAA-21')],
              'metadata': {'sources': _statuses(), 'window_start': '2026-12-07T09:00+00:00',
                           'window_end': '2026-12-08T09:00+00:00', 'window_hours': 24}}
    service = WorldService(answer)
    built = build_world_grid(service)
    assert service.calls == [{'bbox': '-180,-90,180,90', 'days': 1, 'source': DEFAULT_SOURCES, 'empty_is_failure': True}]
    m = built['grid']['metadata']
    assert built['reason'] is None and m['by_satellite'] == {'NOAA-20': 2, 'NOAA-21': 1}
    assert m['source'] == 'VIIRS_NOAA20_NRT+VIIRS_NOAA21_NRT' and m['window']['window_hours'] == 24
    assert m['sources']['VIIRS_NOAA21_NRT']['success'] is True


def test_no_detection_on_the_whole_world_is_a_failure_not_an_empty_grid():
    """Suomi NPP depuis le 02/11/2026 : « succès, 0 détection » donnait une grille vide lue comme « aucun feu »."""
    answer = {'success': False, 'features': [], 'error': 'VIIRS_NOAA20_NRT : … ; VIIRS_NOAA21_NRT : …',
              'metadata': {'sources': _statuses((False, 0, EMPTY_REASON), (False, 0, EMPTY_REASON))}}
    built = build_world_grid(WorldService(answer))
    assert built['grid'] is None and built['reason'] == 'empty'


def test_failing_sources_give_no_grid_and_say_why():
    answer = {'success': False, 'features': [], 'error': 'VIIRS_NOAA20_NRT : HTTP 503 ; VIIRS_NOAA21_NRT : HTTP 503',
              'metadata': {'sources': _statuses((False, 0, 'HTTP 503'), (False, 0, 'HTTP 503'))}}
    built = build_world_grid(WorldService(answer))
    assert built['grid'] is None and built['reason'] == 'sources' and 'HTTP 503' in built['detail']


def test_one_failing_satellite_still_gives_a_grid_that_names_it():
    answer = {'success': True, 'features': [det(10, 20, 5, sat='NOAA-20')],
              'metadata': {'sources': _statuses(n21=(False, 0, 'HTTP 503')), 'window_hours': 24}}
    m = build_world_grid(WorldService(answer))['grid']['metadata']
    assert m['sources']['VIIRS_NOAA21_NRT'] == {'satellite': 'NOAA-21', 'success': False, 'count': 0, 'error': 'HTTP 503'}


def test_the_world_grid_states_its_extent_and_the_confidences_it_keeps():
    """La série thermique d'OMEGA lit cette grille et vérifie sa définition (protocole 0.2 b, T4) : la grille dit son
    emprise et les confiances retenues, au lieu de les laisser supposer."""
    answer = {'success': True, 'features': [det(10, 20, 5, sat='NOAA-20'), det(-5, 30, 9, sat='NOAA-21')],
              'metadata': {'sources': _statuses(), 'window_hours': 24}}
    m = build_world_grid(WorldService(answer))['grid']['metadata']
    assert m['bbox'] == WORLD_BBOX == '-180,-90,180,90'                  # avant : absente
    assert m['kept_confidence'] == [NOMINAL, HIGH] == ['nominal', 'high']  # avant : absente
    assert aggregate_detections([])['metadata']['kept_confidence'] == ['nominal', 'high']


def test_no_production_code_reads_suomi_npp_outside_a_dated_mention():
    """Suomi NPP n'est plus la source par défaut nulle part ; il ne reste nommé que là où une ligne date son arrêt."""
    repo = ROOT.parent
    files = [ROOT / 'modules' / 'satellite' / 'services' / 'firms_service.py', ROOT / 'modules' / 'satellite' / 'firms_grid.py',
             ROOT / 'modules' / 'satellite' / 'routes_firms.py', ROOT / 'modules' / 'satellite' / 'services' / 'layer_catalog.py',
             ROOT / 'tasks' / 'scheduled_tasks.py', ROOT / 'lib' / 'omega_collector.py', repo / 'static' / 'js' / 'satellite.js',
             repo / 'static' / 'js' / 'satellite_intelligence.js']
    offending = []
    for f in files:
        for i, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
            if 'VIIRS_SNPP_NRT' in line and '02/11/2026' not in line:
                offending.append(f'{f.name}:{i}: {line.strip()}')
    assert offending == []
