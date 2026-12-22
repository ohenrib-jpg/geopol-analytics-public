"""
OMEGA, série thermique : détections du monde en 24 h, NOAA-20 et NOAA-21 (audit satellite du 07/12/2026, 0.2 b ;
décision Q1b de l'auteur du 09/12/2026 ; protocole `Flask/modules/satellite/protocols/omega_thermal_series.md`).

Avant (PR S1, 0.2 a) : `thermal_total` lisait FIRMS Suomi NPP, arrêté le 02/11/2026, sur une boîte fixe, pour le jour
UTC en cours ; la valeur était absente avec sa raison tant que la source ne livrait rien (le faux zéro était arrêté,
décision Q1a). Désormais `thermal_world_24h` lit la grille mondiale de la carte (`map:firms:grid`, 30 min), vérifie
qu'elle a la définition de la série (sources, fenêtre, emprise, confiances retenues), additionne les deux satellites,
et publie l'absence avec sa raison quand la grille manque, est vieille, partielle ou calculée autrement ; jamais 0, ni
la somme d'un seul satellite. Ces tests échouaient sur l'ancien code (qui ne lisait pas la grille et publiait l'autre
clé), sauf le garde-fou de cohérence des listes d'OMEGA, noté comme tel.

Les grilles et Redis sont des doublures : elles prouvent la logique, pas les données du serveur (commande de contrôle,
§ 8.6 de AUDIT_SATELLITE_2026-12.md).
"""

from datetime import datetime, timedelta

import pytest

from Flask.lib import omega_collector as oc
from Flask.lib import omega_engine as oe
from Flask.lib.omega_collector import OmegaCollector

KEY = 'thermal_world_24h'


def _grid(age_min=5, n20=(True, 41000, None), n21=(True, 37000, None), by_satellite=None, **overrides):
    generated = datetime.utcnow() - timedelta(minutes=age_min)
    meta = {
        'source': 'VIIRS_NOAA20_NRT+VIIRS_NOAA21_NRT', 'days': 1, 'cell_deg': 0.5,
        'bbox': '-180,-90,180,90', 'kept_confidence': ['nominal', 'high'],
        'detections_total': 83000, 'detections_kept': 78000, 'low_confidence_dropped': 5000, 'invalid_dropped': 0,
        'generated_at': generated.isoformat(),
        'by_satellite': by_satellite if by_satellite is not None else {'NOAA-20': n20[1], 'NOAA-21': n21[1]},
        'latest_by_satellite': {'NOAA-20': '2026-12-09 07:12', 'NOAA-21': '2026-12-09 07:58'},
        'sources': {
            'VIIRS_NOAA20_NRT': {'satellite': 'NOAA-20', 'success': n20[0], 'count': n20[1], 'error': n20[2]},
            'VIIRS_NOAA21_NRT': {'satellite': 'NOAA-21', 'success': n21[0], 'count': n21[1], 'error': n21[2]},
        },
        'window': {'window_start': (generated - timedelta(hours=24)).isoformat(timespec='minutes'),
                   'window_end': generated.isoformat(timespec='minutes'), 'window_hours': 24},
        'cross_check': {'success': True, 'partial': False, 'incomplete': [], 'method': 'cellules de 0,5°',
                        'firms': {'detections': 78000}, 'slstr': {'detections': 5200},
                        'slstr_in_firms_cells': {'count': 4100, 'share': 0.788},
                        'firms_in_slstr_cells': {'count': 30000, 'share': 0.385}},
    }
    meta.update(overrides)
    return {'type': 'FeatureCollection', 'features': [], 'success': True, 'metadata': meta}


def _collector(monkeypatch, grid=None, status=None, boom=None):
    import Flask.utils.redis_cache as rc
    reads = []

    def get(k):
        reads.append(k)
        if boom:
            raise boom
        return {'map:firms:grid': grid, 'map:firms:status': status}.get(k)
    monkeypatch.setattr(rc, 'redis_get', get)
    collector = OmegaCollector()
    collector._reads = reads
    return collector


# ── Valeur mesurée ───────────────────────────────────────────────────────────

def test_a_fresh_complete_grid_gives_the_sum_of_both_satellites(monkeypatch):
    collector = _collector(monkeypatch, _grid())
    assert collector._collect_thermal() == {KEY: 78000}            # avant : {} et la clé thermal_total
    assert 'map:firms:grid' in collector._reads                   # la grille de la carte, pas une requête FIRMS


def test_each_value_carries_its_provenance_in_the_snapshot(monkeypatch):
    collector = _collector(monkeypatch, _grid(age_min=12))
    for name in [n for n in dir(collector) if n.startswith('_collect_') and n != '_collect_thermal']:
        monkeypatch.setattr(collector, name, lambda: {})
    snap = collector.collect_snapshot()
    assert snap[KEY] == 78000 and KEY not in snap['_unavailable']
    p = snap['_thermal']
    assert p['series'] == KEY and p['series_start'] == '2026-12-09'
    assert p['protocol'].endswith('protocols/omega_thermal_series.md')
    assert p['by_satellite'] == {'NOAA-20': 41000, 'NOAA-21': 37000}
    assert 700 <= p['age_s'] <= 740 and p['grid_generated_at'] and p['window']['window_hours'] == 24
    assert p['low_confidence_dropped'] == 5000
    assert p['cross_check_slstr']['slstr_in_firms_cells'] == 0.788    # comparaison publiée, jamais additionnée
    assert 'thermal_total' not in snap                                # l'ancienne série n'est plus produite


def test_the_collector_accepts_the_grid_built_by_the_real_builder(monkeypatch):
    """La définition épinglée dans le collecteur est celle que produit le vrai constructeur de la grille."""
    from Flask.modules.satellite.firms_grid import build_world_grid

    def det(lat, lon, sat, conf='n'):
        return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                'properties': {'frp': 5.0, 'confidence': conf, 'acq_date': '2026-12-09', 'acq_time': '0712',
                               'satellite': sat}}

    class World:
        def get_active_fires(self, bbox, days=1, source=None, empty_is_failure=False):
            st = {'VIIRS_NOAA20_NRT': {'satellite': 'NOAA-20', 'success': True, 'count': 3, 'error': None},
                  'VIIRS_NOAA21_NRT': {'satellite': 'NOAA-21', 'success': True, 'count': 2, 'error': None}}
            feats = [det(10, 20, 'NOAA-20'), det(10, 20.2, 'NOAA-20'), det(-3, 25, 'NOAA-20', conf='l'),
                     det(5, 5, 'NOAA-21'), det(5.1, 5, 'NOAA-21')]
            return {'success': True, 'features': feats,
                    'metadata': {'bbox': bbox, 'sources': st, 'window_hours': 24,
                                 'window_start': '2026-12-08T08:00+00:00', 'window_end': '2026-12-09T08:00+00:00'}}

    grid = build_world_grid(World())['grid']
    collector = _collector(monkeypatch, grid)
    assert collector._collect_thermal() == {KEY: 4}       # 2 + 2 ; la détection de confiance faible n'entre pas


# ── Absences ─────────────────────────────────────────────────────────────────

def test_a_missing_grid_is_absent_and_says_where_the_failure_of_the_task_is_published(monkeypatch):
    collector = _collector(monkeypatch, None, status={'status': 'error', 'reason': 'sources', 'detail': 'HTTP 503'})
    assert collector._collect_thermal() == {}
    assert 'fetch_firms_snapshot' in collector._why[KEY] and '/satellite/api/firms/grid' in collector._why[KEY]
    assert collector._reads == ['map:firms:grid']       # la trace d'échec n'est pas lue (36.2 : clé du catalogue)


def test_a_stale_grid_is_absent_with_its_age(monkeypatch):
    collector = _collector(monkeypatch, _grid(age_min=55))
    assert collector._collect_thermal() == {}                      # jamais la valeur d'une grille de 55 min
    assert '55 min' in collector._why[KEY]


@pytest.mark.parametrize('generated', [None, 'hier', (datetime.utcnow() + timedelta(hours=2)).isoformat()])
def test_a_grid_without_a_readable_past_time_is_absent(monkeypatch, generated):
    collector = _collector(monkeypatch, _grid(generated_at=generated))
    assert collector._collect_thermal() == {} and KEY in collector._why


def test_one_failing_satellite_is_absent_never_the_sum_of_the_other(monkeypatch):
    collector = _collector(monkeypatch, _grid(n21=(False, 0, 'HTTP 503 : Service Unavailable'),
                                              by_satellite={'NOAA-20': 41000}))
    assert collector._collect_thermal() == {}                      # pas 41 000 : un seul satellite n'est pas la série
    assert 'NOAA-21' in collector._why[KEY] and 'HTTP 503' in collector._why[KEY]


def test_a_satellite_without_retained_detection_is_absent_not_zero(monkeypatch):
    collector = _collector(monkeypatch, _grid(by_satellite={'NOAA-20': 41000, 'NOAA-21': 0}))
    assert collector._collect_thermal() == {} and 'NOAA-21' in collector._why[KEY]


def test_an_unexpected_satellite_in_the_counts_is_absent(monkeypatch):
    collector = _collector(monkeypatch, _grid(by_satellite={'NOAA-20': 41000, 'NOAA-21': 37000, 'Aqua': 900}))
    assert collector._collect_thermal() == {} and 'Aqua' in collector._why[KEY]


@pytest.mark.parametrize('field,value', [
    ('source', 'VIIRS_NOAA20_NRT'),                       # un seul satellite
    ('source', 'VIIRS_SNPP_NRT'),                         # l'ancienne source
    ('bbox', '-30,30,50,70'),                             # l'ancienne boîte
    ('bbox', None),                                       # emprise non dite
    ('kept_confidence', ['low', 'nominal', 'high']),      # confiance faible gardée
    ('kept_confidence', None),
    ('window', {'window_hours': 120}),                    # fenêtre de 5 jours
    ('window', None),
])
def test_a_grid_computed_with_another_definition_is_absent_not_followed(monkeypatch, field, value):
    collector = _collector(monkeypatch, _grid(**{field: value}))
    assert collector._collect_thermal() == {}
    assert 'définition' in collector._why[KEY]


def test_an_unreadable_redis_is_absent_with_its_kind(monkeypatch):
    collector = _collector(monkeypatch, boom=ConnectionError('refused'))
    assert collector._collect_thermal() == {} and 'ConnectionError' in collector._why[KEY]


@pytest.mark.parametrize('grid', ['texte', 42, {'metadata': 'x'}, {'features': []}])
def test_a_malformed_grid_is_absent(monkeypatch, grid):
    collector = _collector(monkeypatch, grid)
    assert collector._collect_thermal() == {} and KEY in collector._why


def test_an_absent_reading_is_published_with_its_reason_in_the_snapshot(monkeypatch):
    collector = _collector(monkeypatch, None)
    for name in [n for n in dir(collector) if n.startswith('_collect_') and n != '_collect_thermal']:
        monkeypatch.setattr(collector, name, lambda: {})
    snap = collector.collect_snapshot()
    assert KEY not in snap and '_thermal' not in snap
    assert 'grille' in snap['_unavailable'][KEY]


# ── Place de la série dans OMEGA ─────────────────────────────────────────────

def test_the_new_series_replaces_the_old_key_in_omega():
    counts = {k: (label, thr, pol) for k, label, thr, pol in oe.COUNT_METRICS}
    assert KEY in counts and 'thermal_total' not in counts         # avant : thermal_total (Suomi NPP, boîte fixe)
    assert counts[KEY][2] == 'risk' and 'monde' in counts[KEY][0]
    assert KEY in oe.RISK_KEYS and 'thermal_total' not in oe.RISK_KEYS
    assert oe.DOMAIN_METRICS['environment'] == [KEY]
    assert oc.THERMAL_SERIES_START == '2026-12-09'


def test_every_metric_named_by_omega_lists_is_a_collected_metric():
    """Garde-fou (passe aussi sur l'ancien code) : une clé renommée d'un côté seulement disparaîtrait en silence."""
    known = {k for k, *_ in oe.NUMERIC_METRICS} | {k for k, *_ in oe.COUNT_METRICS}
    named = (set(oe.RISK_KEYS) | {k for ks in oe.DOMAIN_METRICS.values() for k in ks} | set(oe._METRIC_TO_ARCHIVISTE)
             | set(oe._METRIC_ANALOGUE_TERMS_FR) | set(oe._RISK_CONFIRMATION_KEYS))
    assert named - known == set()


def test_the_other_readers_of_omega_name_the_new_series():
    """Le domaine « environnement » des rapports et les courbes par défaut du tableau d'OMEGA."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[4]
    for rel in ('Flask/lib/intelligence_engine.py', 'Flask/modules/core/omega_routes.py'):
        text = (root / rel).read_text(encoding='utf-8')
        assert "'thermal_total'" not in text and f"'{KEY}'" in text, rel
