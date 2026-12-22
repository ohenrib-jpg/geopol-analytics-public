"""
Lecteurs du ton des fichiers ouverts : pont Maslow `flux:macro:gdelt:risk` et extracteurs `gdelt_tone_*`.

Avant : le pont publiait la moyenne des tons « 0.0 par défaut » des articles de matériaux (donc 0.0) et aucun ton par pays ;
l'extracteur français prenait le ton global avant le ton de la France (et `or` écartait un 0.0 mesuré) ; les autres pays
retombaient sur le ton global (la valeur d'une autre série).
Magasin en mémoire et faux Redis : la logique, pas les agrégats de la base du serveur.
"""
from datetime import date, datetime, timedelta

import pytest

from Flask.modules.maslow import interpreters as ip
from Flask.modules.relations.daily_store import MemoryDailyStore
from Flask.modules.relations.gdelt_events import DayResult
from Flask.tasks import maslow_tasks as mt


def pair(n, tone_sum):
    return {'n': n, 'mentions': n, 'gold': 0.0, 'tone': tone_sum, 'q': [0, 0, n, 0], 'codes': {}}


def store_with(pairs, back=1):
    store = MemoryDailyStore()
    store.replace_day(DayResult(day=datetime.utcnow().date() - timedelta(days=back), pairs=pairs, slots_expected=96, slots_ok=96))
    return store


@pytest.fixture
def redis(monkeypatch):
    kv, written = {}, {}
    monkeypatch.setattr(mt, 'redis_get', lambda key: kv.get(key))
    monkeypatch.setattr(mt, 'redis_set', lambda key, data, ttl=0: written.__setitem__(key, data))
    return kv, written


# ── Pont ────────────────────────────────────────────────────────────────────

def test_the_bridge_publishes_the_open_files_tone_and_a_tone_per_country(redis):
    kv, written = redis
    kv['flux:gdelt:risk:LITHIUM'] = {'components': {}, 'risk_score': 60.0, 'avg_tone': None}
    kv['flux:gdelt:risk:COBALT'] = {'components': {}, 'risk_score': None, 'avg_tone': None}
    out = mt.compute_gdelt_macro_bridge.run(store=store_with({('FR', 'DE'): pair(10, -30.0), ('US', 'CN'): pair(30, -60.0)}))
    assert out['success'] is True and out['avg_tone'] == -2.25 and out['n_events'] == 40       # (−30 − 60) / 40
    assert written['flux:macro:gdelt:risk']['by_country']['FR'] == {'avg_tone': -3.0, 'n_events': 10}
    assert written['flux:macro:gdelt:risk']['by_country']['US'] == {'avg_tone': -2.0, 'n_events': 30}
    assert out['avg_risk_score'] == 60.0 and out['n_materials_scored'] == 1                    # le score absent n'entre pas dans la moyenne
    assert out['tone_source'].startswith('gdelt_open_files')


def test_the_bridge_without_a_measured_tone_writes_nothing(redis):
    kv, written = redis
    out = mt.compute_gdelt_macro_bridge.run(store=MemoryDailyStore())                           # aucun jour valide
    assert out['success'] is False and out['error'] == 'no_gdelt_tone' and 'aucun jour' in out['reason']
    assert written == {}


def test_the_bridge_ignores_the_legacy_material_tone_entirely(redis):
    """Avant : le ton 0.0 des entrées de matériaux devenait le ton macro."""
    kv, written = redis
    kv['flux:gdelt:risk:LITHIUM'] = {'risk_score': 70.0, 'avg_tone': 0.0, 'countries': [['Unknown', 100]]}      # relevé du 25/10
    out = mt.compute_gdelt_macro_bridge.run(store=MemoryDailyStore())
    assert out['success'] is False and written == {}


def test_a_failing_store_is_reported_not_swallowed(redis):
    class Broken:
        def coverage(self, since=None):
            raise RuntimeError('base inaccessible')
    out = mt.compute_gdelt_macro_bridge.run(store=Broken())
    assert out['success'] is False and 'base inaccessible' in out['reason']


# ── Extracteurs ─────────────────────────────────────────────────────────────

PUBLISHED = {'avg_tone': -2.25, 'by_country': {'FR': {'avg_tone': -3.0, 'n_events': 10}, 'US': {'avg_tone': 0.0, 'n_events': 30}}}


def test_each_country_reads_its_own_tone():
    assert ip.extract_gdelt_tone_fr(PUBLISHED) == -3.0              # avant : le ton global (−2,25) passait devant
    assert ip._extract_gdelt_tone(PUBLISHED, 'US') == 0.0           # un 0.0 mesuré reste 0.0


def test_a_country_without_a_measured_tone_is_absent_not_the_global_tone():
    assert ip._extract_gdelt_tone(PUBLISHED, 'JP') is None          # avant : −2,25, la valeur d'une autre série
    assert ip.extract_gdelt_tone_fr({'avg_tone': -2.25}) is None


@pytest.mark.parametrize('bad', [None, {}, {'by_country': {'FR': None}}, {'by_country': {'FR': {'avg_tone': None}}},
                                 {'by_country': {'FR': {'avg_tone': True}}}])
def test_unusable_payloads_give_no_tone(bad):
    assert ip.extract_gdelt_tone_fr(bad) is None


def test_the_bridge_key_outlives_the_twelve_hours_between_two_runs(monkeypatch):
    """Le pont tourne à 8 h 30 et 20 h 30 ; le stress composite lit Redis seul : une clé de 8 h manquait 4 h sur 12."""
    ttls = {}
    monkeypatch.setattr(mt, 'redis_get', lambda key: None)
    monkeypatch.setattr(mt, 'redis_set', lambda key, data, ttl=0: ttls.__setitem__(key, ttl))
    out = mt.compute_gdelt_macro_bridge.run(store=store_with({('FR', 'DE'): pair(10, -30.0)}))
    assert out['success'] is True and ttls['flux:macro:gdelt:risk'] > 12 * 3600
