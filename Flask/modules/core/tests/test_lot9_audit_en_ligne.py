"""Lot 9 : défauts relevés par l'audit du site en ligne (geopolanalytics.fr, 20-21/12/2026).

S2  page économie : variations à 0 sur le bandeau (VIX : 0 écrit dans le code) ; volumes à 0, liste « plus actifs » triée
    sur des zéros.
S3  contrats chinois (AKShare, lecture contrat par contrat) : règlement à 0 en séance pour 22 contrats sur 25 ; un prix
    absent donnait un succès à 0.
S4  corruption : classement 0 et tendance « Stable » pour les 199 pays du WGI ; un score absent faisait tomber la source.
S5  sanctions : une liste en retard faisait échouer toute la consolidation (route 500, clé des moteurs non rafraîchie).

Doublures (application, Redis, connecteurs, module akshare) : elles prouvent la logique, pas les valeurs du serveur. Les
formes des données reprennent les réponses capturées sur le site le 21/12/2026. Contrôle réel : seconde passe de l'audit
en ligne après déploiement (pages économie, flux stratégiques, sécurité).
"""

import contextlib
import importlib
import sys
import time
import types

import pytest


class _App:
    def __init__(self, **config):
        self.config = config

    @contextlib.contextmanager
    def app_context(self):
        yield


# ── S2 : bandeau et « plus actifs » ──────────────────────────────────────────────────────────────────────────────

class _Market:
    def __init__(self, items):
        self.items = items

    def get_all_indices(self, cache_only=True):
        return self.items


@pytest.fixture
def eco_task(monkeypatch):
    import Flask.tasks.scheduled_tasks as st
    stored = {}
    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    monkeypatch.setattr(st, 'redis_set', lambda k, v, ttl=None: stored.__setitem__(k, v))

    def run(task, items, redis=None):
        monkeypatch.setattr(st, '_get_app', lambda: _App(market_service=_Market(items), commodity_service=None))
        monkeypatch.setattr(st, 'redis_get', lambda k: (redis or {}).get(k))
        assert task().get('success') is True          # la tâche va au bout (pas d'erreur avalée après l'écriture)
        return stored
    return st, run


# Forme réelle de /economic/api/macro/ticker-band (21/12/2026) : prix et variation en %, pas de variation absolue
INDICES = [{'symbol': '^DJI', 'name': 'Dow Jones', 'current_price': 49574.63, 'change_pct': 1.23},
           {'symbol': '^GSPC', 'name': 'S&P 500', 'current_price': 7301.33, 'change_pct': 1.46},
           {'symbol': 'GC=F', 'name': 'Or', 'current_price': 3677.9, 'change_percent': 0.0},   # 0 mesuré
           {'symbol': 'BTC-USD', 'name': 'BTC', 'current_price': 97000.0, 'change_pct': -0.5}]  # pas d'appel yfinance


def test_a_missing_change_stays_absent_on_the_ticker_band(eco_task):
    st, run = eco_task
    fred = {'flux:macro:fred:risk': {'data': {'VIXCLS': {'latest_value': 17.39, 'latest_date': '2026-12-18'}}}}
    band = {r['symbol']: r for r in run(st.precompute_ticker_band, INDICES, fred)['economic:ticker_band']['data']}
    # Avant : 0 pour la variation absolue absente, et 0 % écrit pour le VIX lu chez FRED
    assert band['^DJI']['change'] is None and band['^DJI']['change_pct'] == 1.23
    assert band['^VIX']['price'] == 17.39 and band['^VIX']['change_pct'] is None
    assert band['GC=F']['change_pct'] == 0.0                         # un 0 mesuré reste 0


def test_most_active_is_not_sorted_on_missing_volumes(eco_task):
    st, run = eco_task
    out = run(st.precompute_market_movers, INDICES)['economic:movers:all']
    # Avant : volume 0 partout et une liste « plus actifs » de 3 lignes triée sur des zéros
    assert out['active'] == [] and 'Volumes non disponibles' in out['active_note']
    assert all(i['volume'] is None for i in out['gainers'])
    out = run(st.precompute_market_movers, [dict(INDICES[0], volume=10), dict(INDICES[1], volume=30)])  # mesurés
    assert [i['symbol'] for i in out['economic:movers:all']['active']] == ['^GSPC', '^DJI']


# ── S3 : contrats chinois, lecture contrat par contrat ───────────────────────────────────────────────────────────

@pytest.fixture
def ak(monkeypatch):
    pd = pytest.importorskip('pandas')
    rows = {}
    fake = types.ModuleType('akshare')
    fake.futures_zh_realtime = lambda symbol=None: pd.DataFrame([rows['row']])
    monkeypatch.setitem(sys.modules, 'akshare', fake)
    monkeypatch.delitem(sys.modules, 'Flask.modules.economic.connectors.akshare', raising=False)
    mod = importlib.import_module('Flask.modules.economic.connectors.akshare')
    c = mod.AKShareConnector.__new__(mod.AKShareConnector)
    c.rate_limiter = None
    c.logger = __import__('logging').getLogger('t')
    c._get_cached = lambda k: None
    c._set_cache = lambda *a, **k: None
    c._apply_rate_limit = lambda: None
    yield c, rows
    sys.modules.pop('Flask.modules.economic.connectors.akshare', None)


# Ligne de la forme réelle de futures_zh_realtime pour le cuivre en séance (21/12/2026) : règlement pas encore publié
COPPER = {'symbol': 'CU0', 'name': '沪铜连续', 'trade': 91210.0, 'settlement': 0.0, 'prevsettlement': 91160.0,
          'open': 91000.0, 'high': 91400.0, 'low': 90900.0, 'volume': 38348, 'position': 161112,
          'changepercent': 0.00055}


def test_an_unpublished_settlement_is_absent_not_zero(ak):
    c, rows = ak
    rows['row'] = COPPER
    out = c.get_commodity_future('copper')
    # Avant : « settlement » 0,0 publié comme une mesure
    assert out['success'] and out['price'] == 91210.0 and out['settlement'] is None
    assert out['prev_settlement'] == 91160.0 and out['change'] == 50.0 and out['change_percent'] == 0.06
    assert out['volume'] == 38348 and out['open_interest'] == 161112


def test_a_contract_without_price_is_a_declared_failure(ak):
    c, rows = ak
    rows['row'] = {k: v for k, v in COPPER.items() if k != 'trade'}
    # Avant : succès avec un prix 0
    assert c.get_commodity_future('copper').get('success') is not True


# ── S4 : corruption ──────────────────────────────────────────────────────────────────────────────────────────────

class _Wgi:
    def get_latest_data(self, limit=50):          # forme réelle de get_latest_data (WGI 2025, CC.EST)
        return {'success': True, 'corruption_data': [
            {'country_name': 'Anguilla', 'year': 2025, 'readable_score': 73.6, 'corruption_level': 'Low'},
            {'country_name': 'Cook Islands', 'year': 2025, 'readable_score': 52.9, 'corruption_level': 'Moderate'},
            {'country_name': 'French Guiana', 'year': 2025, 'readable_score': 73.9, 'corruption_level': 'Low'},
            {'country_name': 'Sans score', 'year': 2025, 'readable_score': None}]}

    get_corruption_data = get_latest_data


@pytest.fixture
def corruption_env(monkeypatch):
    import Flask.security_governance as sg
    monkeypatch.setattr(sg, 'corruption_plugin', None)
    monkeypatch.setattr(sg, 'cpi_connector', None)
    monkeypatch.setattr(sg, 'worldbank_corruption_connector', _Wgi())
    return sg


def test_the_wgi_publishes_no_rank_and_no_trend(corruption_env, monkeypatch):
    import Flask.tasks.security_tasks as st
    stored = {}
    monkeypatch.setattr(st, '_redis_set', lambda k, v, ttl=None: stored.__setitem__(k, v))
    monkeypatch.setattr(st, '_redis_conn', lambda: None)
    monkeypatch.setattr(st, '_get_app', lambda: _App())
    st.refresh_corruption()
    out = stored['sec:corruption:summary']
    rows = {r['pays']: r for r in out['data']}
    # Avant : un score absent faisait tomber toute la source ; classement 0 et « Stable » pour tous
    assert out['success'] and set(rows) == {'Anguilla', 'Cook Islands', 'French Guiana'}
    assert all(r['classement_mondial'] is None and r['tendance'] is None for r in rows.values())
    assert rows['Anguilla']['type_corruption'] == 'WGI Control of Corruption'
    assert out['metrics']['score_moyen_corruption'] == 66.8


def test_the_route_labels_a_wgi_value_as_wgi(corruption_env, monkeypatch):
    sg = corruption_env
    from flask import Flask
    monkeypatch.setattr(sg, '_sec_redis_get', lambda k: None, raising=False)
    monkeypatch.setattr(sg, '_sec_redis_set', lambda *a, **k: None, raising=False)
    with Flask('t').app_context():
        out = sg.get_corruption().get_json()
    # Avant : étiquette « Indice Perception » (le CPI) et rang calculé, appelé classement mondial
    assert {r['type_corruption'] for r in out['data']} == {'WGI Control of Corruption'}
    assert all(r['classement_mondial'] is None for r in out['data'])


# ── S5 : sanctions, une liste en retard ──────────────────────────────────────────────────────────────────────────

class _Direct:
    def __init__(self, name, delay=0.0):
        self.name, self.delay = name, delay

    def get_sdn_list(self, limit=50):
        time.sleep(self.delay)
        return {'success': True, 'sdn_entries': [{'name': f'{self.name} 1', 'country': 'Russia'}]}

    get_sanctions_list = get_sdn_list


def test_a_late_list_does_not_bring_down_the_others(monkeypatch):
    import concurrent.futures
    import Flask.security_governance as sg
    from Flask.security_governance import opensanctions_public as osp
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: None)
    for attr, name in (('ofac_connector', 'OFAC'), ('eu_sanctions_connector', 'UE'),
                       ('un_sanctions_connector', 'ONU'), ('dg_tresor_connector', 'France')):
        monkeypatch.setattr(sg, attr, _Direct(name, delay=2.0 if name == 'ONU' else 0.0))
    # Délai ramené à 0,3 s pour le test (30 s en service), sur les deux versions du code
    monkeypatch.setattr(sg, 'SANCTIONS_FETCH_TIMEOUT_S', 0.3, raising=False)
    real = concurrent.futures.as_completed
    monkeypatch.setattr(concurrent.futures, 'as_completed', lambda fs, timeout=None: real(fs, timeout=0.3))
    t0 = time.time()
    out = sg._aggregate_direct_connectors(limit=10)        # avant : TimeoutError « 1 (of 4) futures unfinished »
    status = {s['source']: s['status'] for s in out['sources_status']}
    assert status['ONU'] == 'timeout' and status['OFAC'] == status['UE'] == status['France'] == 'success'
    assert {e['source'] for e in out['data']} == {'OFAC', 'UE', 'France'}
    assert time.time() - t0 < 1.5                         # la liste en retard n'est pas attendue
