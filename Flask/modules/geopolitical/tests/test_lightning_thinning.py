"""
Foudre : réduction de la réponse de /api/lightning/geojson (audit /map, A7 / C13).

Mesuré le 6 octobre 2026 : 36 603 frappes, 14 Mo (383 octets chacune, avec un champ HTML par frappe), toutes âgées de moins
de 30 minutes. Un échantillonnage « par âge » n'apporterait rien ; c'est la densité qui sature. Réponse inchangée sans paramètre.
"""

import json
import random
import types

import pytest
from flask import Flask

from Flask.modules.geopolitical.lightning_routes import create_lightning_blueprint
from Flask.modules.geopolitical.lightning_thinning import KEEP_PROPS, compact_feature, thin_strikes


def strike(lat, lon, age=10.0, signal=100, **extra):
    props = {'age_minutes': age, 'signal_strength': signal, 'signal_category': 'moderate', 'station_count': 5, 'polarity': 0,
             'age_category': 'recent', 'time': '2026-10-06T22:00:00', 'id': f'blz_{lat}_{lon}',
             'description': '<b>Signal</b> ' + 'x' * 200, 'region': '8'}
    props.update(extra)
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]}, 'properties': props}


def storm_plus_scatter(n_storm=3000, n_scatter=500, seed=3):
    """Un orage très dense (superposition) + des frappes isolées partout : le cas réel."""
    rng = random.Random(seed)
    storm = [strike(45 + rng.random() * 0.2, 5 + rng.random() * 0.2, age=rng.random() * 30, signal=rng.randint(10, 400)) for _ in range(n_storm)]
    scatter = [strike(-50 + rng.random() * 100, -170 + rng.random() * 340, age=rng.random() * 30) for _ in range(n_scatter)]
    return storm + scatter


# ── compact ──────────────────────────────────────────────────────────────────

def test_compact_drops_heavy_fields_and_rounds_coordinates():
    f = compact_feature(strike(41.269639, 1.929165))
    assert set(f['properties']) <= set(KEEP_PROPS) and 'description' not in f['properties'] and 'id' not in f['properties']
    assert f['geometry']['coordinates'] == [1.929, 41.27]
    assert len(json.dumps(f)) < len(json.dumps(strike(41.269639, 1.929165))) / 2


def test_compact_keeps_what_the_map_reads():
    p = compact_feature(strike(0, 0, age=3.5, signal=222))['properties']
    assert p['age_minutes'] == 3.5 and p['signal_strength'] == 222 and p['signal_category'] == 'moderate' and p['station_count'] == 5


def test_compact_tolerates_malformed_features():
    assert compact_feature({'properties': None})['properties'] == {}
    assert compact_feature({'geometry': {'coordinates': ['x', 'y']}, 'properties': {}})['type'] == 'Feature'


# ── thin_strikes ─────────────────────────────────────────────────────────────

def test_no_cap_or_under_the_cap_returns_everything_unchanged():
    f = storm_plus_scatter(50, 20)
    assert thin_strikes(f, None)[0] is f and thin_strikes(f, 0)[0] is f
    out, meta = thin_strikes(f, 1000)
    assert out is f and meta == {'total': 70, 'kept': 70, 'per_cell_cap': None}


def test_the_cap_is_respected_and_uses_the_whole_budget():
    f = storm_plus_scatter()
    for cap in (500, 1200, 2000):
        out, meta = thin_strikes(f, cap)
        assert len(out) == cap and meta['kept'] == cap and meta['total'] == 3500


def test_density_is_capped_per_cell_so_geographic_coverage_survives():
    """Un orage de 3 000 frappes superposées ne doit pas manger le budget : les frappes isolées du reste du monde restent."""
    f = storm_plus_scatter()
    out, meta = thin_strikes(f, 1200)
    in_storm = sum(1 for x in out if 45 <= x['geometry']['coordinates'][1] <= 45.2 and 5 <= x['geometry']['coordinates'][0] <= 5.2)
    scattered = len(out) - in_storm
    assert scattered >= 400, 'les frappes isolées sont conservées (≥ 80 % des 500)'
    assert in_storm < 800, 'l\'orage dense est éclairci'
    assert meta['per_cell_cap'] >= 1


def test_most_recent_then_strongest_survive_inside_a_dense_cell():
    """800 frappes superposées dans UNE cellule, plafond 500 : on garde les 500 plus récentes ; à âge égal, les plus fortes."""
    f = [strike(10, 10, age=round(i / 32, 3), signal=i % 7) for i in range(800)]          # âges 0 → 25 min
    out, meta = thin_strikes(f, 500)
    expected = sorted(f, key=lambda x: (x['properties']['age_minutes'], -x['properties']['signal_strength']))[:500]
    assert {id(x) for x in out} == {id(x) for x in expected}
    assert max(x['properties']['age_minutes'] for x in out) < min(x['properties']['age_minutes'] for x in f if id(x) not in {id(y) for y in out}) + 1e-9


def test_when_cells_outnumber_the_cap_the_most_recent_win():
    f = [strike(-60 + (i % 100), -170 + (i // 100) * 3, age=float(i % 30)) for i in range(1000)]   # toutes dans des cellules distinctes
    out, meta = thin_strikes(f, 100)
    assert len(out) == 100 and meta['per_cell_cap'] == 0
    assert max(x['properties']['age_minutes'] for x in out) <= 3                      # 100 plus récentes sur 30 âges × ~33 chacune


def test_invalid_geometry_does_not_break_the_thinning():
    f = storm_plus_scatter(200, 50) + [{'properties': {'age_minutes': 1}}, {'geometry': {'coordinates': ['a']}, 'properties': {}}]
    out, _ = thin_strikes(f, 100)
    assert len(out) == 100


def test_real_scale_is_fast_and_hits_the_target():
    import time
    f = storm_plus_scatter(30000, 6000)
    t = time.time()
    out, meta = thin_strikes(f, 12000)
    assert time.time() - t < 2.0 and len(out) == 12000


# ── Route ────────────────────────────────────────────────────────────────────

class FakeLightning:
    def __init__(self, features):
        self._features = features
        self.layer = types.SimpleNamespace(max_age_minutes=180, min_signal=0, refresh_interval=120)

    def generate_geojson(self):
        return {'type': 'FeatureCollection', 'features': list(self._features)}

    def update_layer_config(self, **kw):
        return False


def _client(monkeypatch, features, redis=True):
    app = Flask(__name__)
    app.register_blueprint(create_lightning_blueprint(FakeLightning(features)))
    if redis:
        import redis as redis_module

        class R:
            def __init__(self, *a, **k): pass
            def get(self, key):
                return json.dumps({'type': 'FeatureCollection', 'features': features}) if key == 'lightning:geojson' else None
        monkeypatch.setattr(redis_module, 'Redis', R)
    else:
        import redis as redis_module
        def boom(*a, **k): raise ConnectionError('pas de redis')
        monkeypatch.setattr(redis_module, 'Redis', boom)
    return app.test_client()


@pytest.mark.parametrize('redis', [True, False])
def test_route_without_parameters_is_unchanged(monkeypatch, redis):
    f = storm_plus_scatter(300, 100)
    body = _client(monkeypatch, f, redis).get('/api/lightning/geojson').get_json()
    assert body['count'] == 400 and body['total'] == 400 and len(body['geojson']['features']) == 400
    assert 'description' in body['geojson']['features'][0]['properties'] and 'thinning' not in body['geojson']


@pytest.mark.parametrize('redis', [True, False])
def test_route_compact_and_cap(monkeypatch, redis):
    f = storm_plus_scatter(3000, 500)
    body = _client(monkeypatch, f, redis).get('/api/lightning/geojson?max_features=1000&compact=1').get_json()
    assert body['count'] == 1000 and body['total'] == 3500
    assert body['geojson']['thinning'] == {'total': 3500, 'kept': 1000, 'per_cell_cap': body['geojson']['thinning']['per_cell_cap'],
                                           'max_features': 1000, 'compact': True}
    assert all('description' not in x['properties'] for x in body['geojson']['features'])


def test_route_clamps_a_silly_cap_and_ignores_garbage(monkeypatch):
    f = storm_plus_scatter(2000, 400)
    c = _client(monkeypatch, f)
    assert c.get('/api/lightning/geojson?max_features=3').get_json()['count'] == 500                 # plancher 500
    assert c.get('/api/lightning/geojson?max_features=abc').get_json()['count'] == 2400              # ignoré
    assert c.get('/api/lightning/geojson?max_features=999999').get_json()['count'] == 2400           # plafond 50 000 > total


def test_route_filters_apply_before_the_cap(monkeypatch):
    f = [strike(i % 80, i % 160, age=float(i % 30)) for i in range(3000)]
    body = _client(monkeypatch, f).get('/api/lightning/geojson?max_age_minutes=10&max_features=500&compact=1').get_json()
    assert body['total'] <= 1100 and body['count'] <= 500
    assert all(x['properties']['age_minutes'] <= 10 for x in body['geojson']['features'])
