"""
Troubles sociaux et expositions non vérifiées (décisions de l'auteur du 01/11/2026 ; audit, addendum 63).

- Troubles sociaux : « effets marginaux s'ils ne durent pas trop longtemps ; à partir de troubles durables, les flux sont
  impactés » ; seuil de l'auteur : 14 jours. Relevé du 01/11/2026 : « Manifestations de la génération Z en Allemagne »
  baissait à −1,62 dix actions, « Social Unrest » en France le CAC 40, TotalEnergies et Engie.
- Expositions : BP, Shell, Equinor, Rio Tinto, Glencore, ASML et Linde portaient ['DE'] dans le registre, classés le
  28/09/2026 sans vérification ; seul l'ancien défaut ['US'] était revérifié (F-2).

Graphe, registre et Redis sont des doublures : ils prouvent la logique, pas les directions ni les expositions réelles.
Contrôle sur le serveur : la commande des directions (addendum 62) et celle du registre (addendum 63).
"""

import json

import pytest

from Flask.lib import omega_directions as D
from Flask.lib.omega_graph import carries_supply_risk
from Flask.modules.economic.services import ticker_classifier as tc
from Flask.modules.economic.services import ticker_registry as reg


def _unrest(age_days, location="Côte d'Ivoire", label='Grève générale des dockers'):
    return {'id': f'evt_{age_days}', 'type': 'event', 'event_type': 'social_unrest', '_etype': 'social_unrest',
            'delta': 0.9, 'label': label, 'location': location, 'age_days': age_days}


ASSETS = {'COCOA': {'class': 'commodity', 'country_expo': ['CI']},
          'BRVM': {'class': 'equity_index', 'country_expo': ['CI']}}


def test_short_unrest_moves_nothing():
    out = D.compute_directions({'nodes': [_unrest(3)], 'links': []}, ASSETS)['assets']
    assert out['BRVM']['intelligence']['explanation'] == []                  # avant : indice du pays à la baisse
    assert out['COCOA']['intelligence']['explanation'] == []


def test_durable_unrest_disrupts_the_flows_of_the_country_not_its_equities():
    out = D.compute_directions({'nodes': [_unrest(20)], 'links': []}, ASSETS)['assets']
    assert out['COCOA']['intelligence']['score'] > 0                          # avant : exclus de l'offre (24/10)
    assert out['BRVM']['intelligence']['explanation'] == []
    assert carries_supply_risk(_unrest(14)) and not carries_supply_risk(_unrest(13.9))


LEGACY = {'sector': 'energy', 'asset_class': 'stock', 'country_expo': '["DE"]', 'classification_source': 'yfinance_auto'}


def test_any_exposure_classified_before_f2_is_unverified():
    assert tc.legacy_unverified_exposure(LEGACY)                              # avant : seul ['US'] l'était
    assert not tc.legacy_unverified_exposure(dict(LEGACY, classification_source='manual'))
    assert not tc.legacy_unverified_exposure(dict(LEGACY, expo_status='known'))
    assert reg._expo_status(LEGACY, ['DE']) == 'unverified'


def test_the_engines_do_not_read_an_unverified_exposure(monkeypatch):
    from Flask.modules.tradebot import config as C
    entries = [{'ticker': 'BP', 'source': 'intelligence', 'asset_class': 'stock', 'sector': 'energy',
                'country_expo': ['DE'], 'expo_status': 'unverified'},
               {'ticker': 'SIE.DE', 'source': 'intelligence', 'asset_class': 'stock', 'sector': 'industrial',
                'country_expo': ['DE'], 'expo_status': 'known'}]
    monkeypatch.setattr(C, '_load_registry', lambda: entries)
    tracked = C.get_tracked_assets()
    assert tracked['BP']['country_expo'] == []                                # avant : ['DE']
    assert tracked['SIE.DE']['country_expo'] == ['DE']


def test_the_classification_pass_reads_the_declared_country_of_an_unverified_exposure(monkeypatch):
    pytest.importorskip('celery')
    import Flask.utils.redis_cache as rc_mod
    from Flask.modules.investo_meter.tests.test_risk_formula_and_exposure import _RegistryRedis
    from Flask.tasks import ticker_tasks
    r = _RegistryRedis({'BP': dict(LEGACY, taxonomy_v=str(tc.TAXONOMY_VERSION))})
    profiles = {'ticker:profile:BP': {'fundamentals': {'quote_type': 'EQUITY', 'country': 'United Kingdom'}}}
    monkeypatch.setattr(rc_mod, 'redis_conn', lambda: r)
    monkeypatch.setattr(rc_mod, 'redis_get', lambda key: profiles.get(key))
    monkeypatch.setattr(reg, '_redis', lambda: r)
    monkeypatch.setattr(reg, 'redis_get', lambda key: None)
    out = ticker_tasks.classify_unclassified_tickers.run(limit=0)
    meta = r.hashes[reg.META_PREFIX + 'BP']
    assert json.loads(meta['country_expo']) == ['GB'] and meta['expo_status'] == 'known'   # avant : ['DE'] gardé
    assert out['expo_fixed'] == ['BP:GB']
