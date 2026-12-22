"""Lot 8 de l'audit fonctionnel (20/12/2026) : AKShare, lecture groupée des contrats chinois.

Défaut (A18) : `futures_zh_spot(symbol="商品期货")` échouait à chaque passage (« Length mismatch », 1 821 fois en 30 jours) :
la fonction attend des codes de contrats Sina, pas une catégorie. Elle n'est plus appelée. Les champs absents d'une ligne
groupée restent absents (avant : prix précédent, variation et volume à 0).

AKShare n'est pas installé dans l'environnement de test : le module est une doublure, qui prouve la logique. Contrôle de la
version du serveur et de l'appel réel : commande T8, § 10.
"""

import importlib
import sys
import types

import pytest


@pytest.fixture
def connector(monkeypatch):
    pd = pytest.importorskip('pandas')
    calls = []
    fake = types.ModuleType('akshare')

    def futures_zh_spot(**kw):
        calls.append(('futures_zh_spot', kw))
        raise ValueError('Length mismatch: Expected axis has 0 elements')

    def futures_spot_em(**kw):
        calls.append(('futures_spot_em', kw))
        return pd.DataFrame([{'名称': '螺纹钢', '最新价': 3120.0}])          # ni prix précédent, ni variation, ni volume

    fake.futures_zh_spot = futures_zh_spot
    fake.futures_spot_em = futures_spot_em
    monkeypatch.setitem(sys.modules, 'akshare', fake)
    monkeypatch.delitem(sys.modules, 'Flask.modules.economic.connectors.akshare', raising=False)
    mod = importlib.import_module('Flask.modules.economic.connectors.akshare')
    c = mod.AKShareConnector.__new__(mod.AKShareConnector)
    c.rate_limiter = None
    c.logger = __import__('logging').getLogger('t')
    c._get_cached = lambda k: None
    c._set_cache = lambda *a, **k: None
    yield mod, c, calls
    sys.modules.pop('Flask.modules.economic.connectors.akshare', None)


def test_the_category_call_that_always_failed_is_no_longer_made(connector):
    mod, c, calls = connector
    index = c._get_futures_spot_em_batch()
    assert [name for name, _ in calls] == ['futures_spot_em']
    assert '螺纹钢' in index


def test_fields_missing_from_a_batch_row_stay_absent(connector):
    mod, c, calls = connector
    c.get_commodity_future = lambda key: {'success': False}
    c._ensure_translated = lambda f: f
    rebar = next(k for k, v in c.COMMODITY_FUTURES.items() if k == 'rebar')
    out = c.get_all_commodity_futures(categories=[c.COMMODITY_FUTURES[rebar]['category']])
    row = next(f for f in out['futures'] if f['commodity'] == 'rebar')
    # Avant : prix précédent 0, variation 0, volume 0, publiés comme des mesures
    assert row['price'] == 3120.0
    assert row['prev_settlement'] is None and row['change'] is None
    assert row['change_percent'] is None and row['volume'] is None
    assert out['statistics'] == {'total': 1, 'positive': 0, 'negative': 0, 'neutral': 0, 'unknown': 1}
