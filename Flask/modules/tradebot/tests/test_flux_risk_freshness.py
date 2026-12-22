"""
Risques des matériaux : collecte qui s'arrête proprement, clés datées, lecture par OMEGA jusqu'à trois heures (décision
de l'auteur du 06/12/2026, addendum 144).

Constat (étude des sauts d'OMEGA et relevé A7) : le calcul horaire `precompute_flux_risk` était tué par sa limite de
temps (7 passages sur 15 le 06/12). La limite souple, attrapée comme une erreur de matériau, ne l'arrêtait pas ; les
matériaux non atteints n'étaient pas rafraîchis, sans que rien ne le dise, et leur clé expirait au bout de 2 h. Le nœud du
gallium quittait alors le graphe, et tous les semi-conducteurs perdaient leur chemin d'un coup.

Les tests de la tâche échouent sur l'ancien code (la boucle continue après la limite souple, l'ordre est fixe, les clés
vivent 2 h sans date). Le test de la lecture porte sur une fonction nouvelle. Redis, l'application et l'agrégateur sont des
doublures : ils prouvent la logique, pas l'état du serveur (commandes A7 et A8 de ETAT_AVANCEMENT.md).
"""

import contextlib
import json
from datetime import datetime, timedelta, timezone

import pytest

NOW = datetime(2026, 12, 6, 20, 30, tzinfo=timezone.utc)


@pytest.fixture
def task_env(monkeypatch):
    pytest.importorskip('celery')
    from celery.exceptions import SoftTimeLimitExceeded
    from Flask.fluxStrategiques import app_integration as ai
    from Flask.tasks import scheduled_tasks as st

    store, calls, fail_at = {}, [], {'n': None}

    class Aggregator:
        def analyze_material_risk(self, code, region=None):
            calls.append((code, region))
            if fail_at['n'] is not None and len(calls) == fail_at['n']:
                raise SoftTimeLimitExceeded()
            return {'composite_score': 82.76, 'risk_category': 'HIGH', 'indicators': None, 'data_source': 'essai'}

    monkeypatch.setattr(st, 'redis_conn', lambda: None)                    # verrou anti-doublon : pas de Redis
    monkeypatch.setattr(st, '_get_app', lambda: type('App', (), {'app_context': staticmethod(contextlib.nullcontext)}))
    monkeypatch.setattr(st, 'redis_get', lambda key: store.get(key, (None,))[0])
    monkeypatch.setattr(st, 'redis_set', lambda key, value, ttl: store.__setitem__(key, (value, ttl)))
    monkeypatch.setattr(ai, 'get_aggregator', lambda: Aggregator())
    monkeypatch.setattr(ai, 'STRATEGIC_MATERIALS', {'GALLIUM': {}, 'COPPER': {}})
    monkeypatch.setattr(ai, '_add_producers_to_indicators', lambda inds, info: None)
    monkeypatch.setattr(ai, 'risk_color_label', lambda score: ('rouge', 'élevé'))
    return st, store, calls, fail_at


def test_the_soft_time_limit_stops_the_run_and_names_the_keys_not_refreshed(task_env):
    st, store, calls, fail_at = task_env
    fail_at['n'] = 3
    out = st.precompute_flux_risk()
    # Avant : l'exception était comptée comme une erreur de matériau et la boucle continuait (5 calculés, succès)
    assert out['success'] is False and out['reason'] == 'soft_time_limit'
    assert out['computed'] == 2 and len(calls) == 3
    assert out['not_refreshed'] == ['GALLIUM:ASIAPAC', 'COPPER:EU27', 'COPPER:AMERICAS', 'COPPER:ASIAPAC']
    assert sorted(store) == ['flux:risk:GALLIUM:AMERICAS', 'flux:risk:GALLIUM:EU27']


def test_the_oldest_keys_are_refreshed_first(task_env):
    st, store, calls, _ = task_env
    fresh = {'risk_score': 82.76, 'stored_at': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()}
    for region in ('EU27', 'AMERICAS', 'ASIAPAC'):
        store[f'flux:risk:GALLIUM:{region}'] = (dict(fresh), 10800)
    store['flux:risk:COPPER:AMERICAS'] = ({'risk_score': 74.97}, 7200)          # clé sans date : en tête
    st.precompute_flux_risk()
    # Avant : toujours le même ordre, le gallium d'abord ; le cuivre, absent ou sans date, passe désormais en tête
    assert [c for c, _ in calls[:3]] == ['COPPER', 'COPPER', 'COPPER'] and len(calls) == 6


def test_each_key_carries_its_measurement_date_and_lives_as_long_as_omega_reads_it(task_env):
    from Flask.lib import omega_graph
    st, store, _, _ = task_env
    out = st.precompute_flux_risk()
    assert out['success'] is True and out['computed'] == 6
    value, ttl = store['flux:risk:GALLIUM:EU27']
    assert ttl == 3 * 3600                                                                 # avant : 7 200 s
    assert 'stored_at' in value                                                            # avant : aucune date
    assert value['timeouts'] == []                     # étapes coupées par leur délai (addendum 144, § 8) : aucune ici
    assert st.FLUX_RISK_TTL_S == omega_graph.FLUX_RISK_MAX_AGE_S == ttl
    stored = datetime.fromisoformat(value['stored_at'])
    assert stored.tzinfo is not None and abs((datetime.now(timezone.utc) - stored).total_seconds()) < 60


def test_a_run_out_of_time_budget_starts_no_new_computation(task_env, monkeypatch):
    st, store, calls, _ = task_env
    monkeypatch.setattr(st, 'FLUX_RUN_BUDGET_S', -1, raising=False)
    out = st.precompute_flux_risk()
    assert calls == [] and store == {}                              # avant : aucun budget, les 6 clés calculées
    assert out['reason'] == 'budget' and len(out['not_refreshed']) == 6


class _Redis:
    def __init__(self, values):
        self.values = {k: json.dumps(v) for k, v in values.items()}

    def keys(self, pattern):
        return [k.encode() for k in self.values]

    def get(self, key):
        return self.values.get(key)


def test_omega_reads_a_material_score_with_its_age_and_drops_it_past_three_hours():
    from Flask.lib.omega_graph import flux_risk_nodes

    def at(hours):
        return (NOW - timedelta(hours=hours)).isoformat()
    r = _Redis({
        'flux:risk:GALLIUM:EU27': {'risk_score': 82.76, 'stored_at': at(1)},
        'flux:risk:GALLIUM:AMERICAS': {'risk_score': 82.76, 'stored_at': at(1)},
        'flux:risk:COPPER:EU27': {'risk_score': 74.97, 'stored_at': at(4)},        # au-delà de trois heures
        'flux:risk:TITANIUM:EU27': {'risk_score': None, 'stored_at': at(1)},       # aucun indicateur mesuré
        'flux:risk:TUNGSTEN:EU27': {'risk_score': 58.34},                          # clé sans date (route, 2 h)
        'flux:risk:ARSENIC:EU27': {'risk_score': 45.0, 'stored_at': at(1)},        # sous le seuil de 50
    })
    nodes, meta = flux_risk_nodes(r, set(), NOW)
    by_id = {n['id']: n for n in nodes}
    assert sorted(by_id) == ['flux_GALLIUM_AMERICAS', 'flux_TUNGSTEN_EU27']
    assert by_id['flux_GALLIUM_AMERICAS']['measured_age_s'] == 3600
    assert by_id['flux_GALLIUM_AMERICAS']['regions'] == ['AMERICAS', 'EU27']
    assert 'mesuré il y a 1.0 h' in by_id['flux_GALLIUM_AMERICAS']['blurb']
    assert by_id['flux_TUNGSTEN_EU27']['measured_age_s'] is None
    assert 'HHI concentration: non disponible' in by_id['flux_TUNGSTEN_EU27']['blurb']        # pas un 0 inventé
    assert meta == {'read': 4, 'no_score': ['flux:risk:TITANIUM:EU27'], 'stale': ['flux:risk:COPPER:EU27'],
                    'max_age_s': 3 * 3600}
