"""
Contrôle croisé des points chauds FIRMS et Sentinel-3 SLSTR (audit satellite de décembre 2026, 0.6).

Constat sur l'ancien code : FIRMS et SLSTR étaient servis côte à côte sans jamais être comparés. Une source qui se
dégrade, perd un satellite ou se décale ne se voyait que par son propre compte. Ces tests échouent sur l'ancien code :
module, champ des métadonnées et ligne du panneau absents.

Les détections sont des doublures aux formes de FIRMSService et d'EUMETViewFRPService. Elles prouvent la logique, pas
les données. L'essai sur données réelles est consigné dans l'audit (§ 18) ; sur le serveur, commande du § 8.6.
"""

import pytest

from Flask.modules.satellite.firms_grid import aggregate_detections, build_world_grid


def firms(lon, lat, sat='NOAA-20', conf='n', frp=5.0):
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'properties': {'satellite': sat, 'confidence': conf, 'frp': frp, 'acq_date': '2026-12-08', 'acq_time': '1342'}}


def slstr_point(lon, lat, sat='Sentinel-3A'):
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'properties': {'product': 'slstr', 'satellite': sat, 'observed_at': '2026-12-08T10:01:00Z', 'frp': 12.0}}


def slstr_answer(features, satellites=None, success=True, error=None):
    sats = satellites or {
        'S3A': {'satellite': 'Sentinel-3A', 'success': True, 'count': 1, 'error': None, 'truncated': False},
        'S3B': {'satellite': 'Sentinel-3B', 'success': True, 'count': 1, 'error': None, 'truncated': False}}
    return {'type': 'FeatureCollection', 'features': features, 'success': success, 'error': error,
            'metadata': {'satellites': sats, 'window_start': '2026-12-07T21:00:00Z', 'window_end': '2026-12-08T21:00:00Z'}}


OK_SOURCES = {'VIIRS_NOAA20_NRT': {'satellite': 'NOAA-20', 'success': True},
              'VIIRS_NOAA21_NRT': {'satellite': 'NOAA-21', 'success': True}}
WINDOW = {'window_start': '2026-12-07T21:00:00Z', 'window_end': '2026-12-08T21:00:00Z', 'window_hours': 24}

# Cellules de 0,5° : A = (10,0-10,5 ; 20,0-20,5), B = (30,0-30,5 ; 0,0-0,5), C = (50,0-50,5 ; -10,0 / -9,5), D = Pacifique
FIRMS_SET = [firms(10.1, 20.1), firms(10.2, 20.2, sat='NOAA-21'), firms(10.3, 20.3),      # A : 3 détections
             firms(30.1, 0.1),                                                            # B : 1
             firms(50.1, -9.9, conf='l')]                                                 # C : confiance faible, écartée
SLSTR_SET = [slstr_point(10.1, 20.4), slstr_point(10.4, 20.1, sat='Sentinel-3B'),         # A : 2
             slstr_point(50.2, -9.8),                                                     # C : 1
             slstr_point(-150.1, 10.1)]                                                   # D : 1


def test_both_shares_are_counted_in_grid_cells_and_low_confidence_firms_makes_no_cell():
    from Flask.modules.satellite.cross_check import cross_check
    r = cross_check(FIRMS_SET, OK_SOURCES, WINDOW, slstr_answer(SLSTR_SET))
    assert r['success'] is True and r['partial'] is False and r['incomplete'] == []
    assert r['firms']['detections'] == 4 and r['firms']['cells'] == 2              # la détection de confiance faible n'y est pas
    assert r['slstr']['detections'] == 4 and r['slstr']['cells'] == 3
    assert r['slstr_in_firms_cells'] == {'count': 2, 'share': 0.5}                  # A seulement : C n'a pas de FIRMS retenu
    assert r['firms_in_slstr_cells'] == {'count': 3, 'share': 0.75}
    assert r['cells'] == {'both': 1, 'firms_only': 1, 'slstr_only': 2}
    assert r['firms']['satellites'] == {'NOAA-20': 3, 'NOAA-21': 1}
    assert r['slstr']['satellites'] == {'Sentinel-3A': 3, 'Sentinel-3B': 1}
    assert r['firms']['window_start'] == WINDOW['window_start'] and r['slstr']['window_end'] == '2026-12-08T21:00:00Z'
    assert 'aucun seuil de verdict' in r['method']


def test_neighbouring_cells_do_not_match_and_the_method_says_so():
    from Flask.modules.satellite.cross_check import cross_check
    r = cross_check([firms(10.49, 20.1)], OK_SOURCES, WINDOW, slstr_answer([slstr_point(10.51, 20.1)]))
    assert r['slstr_in_firms_cells']['count'] == 0 and r['firms_in_slstr_cells']['count'] == 0
    assert 'sans les cellules voisines' in r['method']


def test_the_firms_count_is_the_grid_s_kept_detections():
    from Flask.modules.satellite.cross_check import cross_check
    grid = aggregate_detections(FIRMS_SET + [firms('x', 'y')])
    r = cross_check(FIRMS_SET + [firms('x', 'y')], OK_SOURCES, WINDOW, slstr_answer(SLSTR_SET))
    assert r['firms']['detections'] == grid['metadata']['detections_kept'] == 4


@pytest.mark.parametrize('answer, words', [
    (slstr_answer([], success=False, error='Sentinel-3A : HTTP 503'), 'SLSTR en échec : Sentinel-3A : HTTP 503'),
    (None, 'SLSTR en échec : réponse illisible'),
    (slstr_answer([slstr_point('x', None)]), 'aucune détection SLSTR lisible'),
])
def test_a_failed_or_empty_slstr_gives_no_share_rather_than_zero(answer, words):
    from Flask.modules.satellite.cross_check import cross_check
    r = cross_check(FIRMS_SET, OK_SOURCES, WINDOW, answer)
    assert r['success'] is False and words in r['error']
    assert 'slstr_in_firms_cells' not in r and 'firms_in_slstr_cells' not in r


def test_no_kept_firms_detection_gives_no_share():
    from Flask.modules.satellite.cross_check import cross_check
    r = cross_check([firms(10.1, 20.1, conf='l')], OK_SOURCES, WINDOW, slstr_answer(SLSTR_SET))
    assert r['success'] is False and 'aucune détection FIRMS retenue' in r['error']
    assert 'slstr_in_firms_cells' not in r


def test_an_incomplete_source_makes_the_check_partial_and_says_which():
    from Flask.modules.satellite.cross_check import cross_check
    sources = {**OK_SOURCES, 'VIIRS_NOAA21_NRT': {'satellite': 'NOAA-21', 'success': False, 'error': 'HTTP 503'}}
    sats = {'S3A': {'satellite': 'Sentinel-3A', 'success': True, 'truncated': True, 'granules_since': '2026-12-08T02:00:00Z'},
            'S3B': {'satellite': 'Sentinel-3B', 'success': False, 'error': 'délai dépassé'}}
    r = cross_check(FIRMS_SET, sources, WINDOW, slstr_answer(SLSTR_SET[:1], satellites=sats))
    assert r['success'] is True and r['partial'] is True
    assert r['incomplete'] == ['FIRMS NOAA-21 en échec (HTTP 503)',
                               'SLSTR Sentinel-3A : plafond de détections atteint (granules depuis 2026-12-08T02:00:00Z)',
                               'SLSTR Sentinel-3B en échec (délai dépassé)']


# ── Calcul avec la grille mondiale ───────────────────────────────────────────

class FirmsWorld:
    def get_active_fires(self, bbox, days=1, source=None, empty_is_failure=False):
        return {'success': True, 'features': list(FIRMS_SET),
                'metadata': {'sources': OK_SOURCES, **WINDOW}}


class SlstrWorld:
    def __init__(self, answer=None, exc=None):
        self.answer, self.exc, self.calls = answer, exc, []

    def get_hotspots(self, product, bbox, hours=None, empty_is_failure=False):
        self.calls.append((product, bbox, hours, empty_is_failure))
        if self.exc:
            raise self.exc
        return self.answer


def test_the_world_grid_carries_the_cross_check_over_the_whole_world_and_24_hours():
    slstr = SlstrWorld(slstr_answer(SLSTR_SET))
    meta = build_world_grid(FirmsWorld(), slstr_service=slstr)['grid']['metadata']
    assert slstr.calls == [('slstr', '-180,-90,180,90', 24, True)]          # zéro sur le monde : un échec, pas une mesure
    cc = meta['cross_check']
    assert cc['success'] is True and cc['slstr_in_firms_cells']['share'] == 0.5
    assert cc['firms']['window_start'] == WINDOW['window_start']


def test_an_unreachable_eumetview_leaves_the_grid_intact_and_says_why():
    plain = build_world_grid(FirmsWorld())['grid']
    built = build_world_grid(FirmsWorld(), slstr_service=SlstrWorld(exc=ConnectionError('x')))
    cc = built['grid']['metadata'].pop('cross_check')
    assert cc['success'] is False and cc['error'] == 'EUMETView : ConnectionError'
    assert built['grid']['features'] == plain['features']
    assert 'cross_check' not in plain['metadata']                              # sans service, aucun contrôle inventé


def test_the_task_computes_the_cross_check_with_the_grid():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[3] / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    body = src[src.index('def fetch_firms_snapshot'):src.index("name='Flask.tasks.scheduled_tasks.fetch_who_snapshot'")]
    assert 'build_world_grid(service, slstr_service=EUMETViewFRPService())' in body


# ── Santé des sources ────────────────────────────────────────────────────────

def test_the_firms_health_publishes_the_cross_check_without_changing_the_firms_state():
    from datetime import datetime, timezone
    from Flask.modules.satellite.source_health import firms_health
    now = datetime(2026, 12, 8, 21, 0, tzinfo=timezone.utc)
    cc = {'success': False, 'error': 'SLSTR en échec : x'}
    grid = {'metadata': {'generated_at': '2026-12-08T20:30:00', 'cross_check': cc,
                         'sources': {'VIIRS_NOAA20_NRT': {'satellite': 'NOAA-20', 'success': True, 'count': 3}},
                         'latest_by_satellite': {'NOAA-20': '2026-12-08 13:42'}}}
    h = firms_health(grid, None, True, now)
    assert h['state'] == 'ok' and h['cross_check'] == cc
    del grid['metadata']['cross_check']
    assert firms_health(grid, None, True, now)['cross_check'] == {
        'success': False, 'error': 'grille calculée avant le contrôle croisé'}
