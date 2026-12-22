"""
Calcul horaire des risques des matériaux : délais tenus, limite souple arrêtée proprement, cours réutilisés une
heure seulement (relevés A9 et A10 du 12/12/2026, addendum 145).

Constat du journal du serveur (A10), sur les huit calculs les plus longs du 08 au 11/12 :
- le délai de 15 s du connecteur yfinance n'était pas tenu : après « Timeout après 15s », le processus restait
  muet 5 à 16 minutes, le temps que l'appel bloqué finisse (sortie du bloc `with ThreadPoolExecutor`, qui
  l'attend) ;
- la limite souple de Celery, levée à 06:20:09 le 11/12 pendant un calcul du silicium, a été avalée par un
  `except Exception` (« [yfinance] Error: get_historical_data(SOXX) » à la seconde même) : le passage a continué
  jusqu'à la limite dure, et a été tué ;
- les cours d'un ticker étaient gardés sans date dans une instance qui vit autant que le worker : réutilisés des
  jours, et un échec jamais retenté par la collecte, ce qui renvoyait chaque heure l'indicateur de volatilité vers
  son propre appel à yfinance.

Chaque test échoue sur l'ancien code. Redis, l'application, l'agrégateur, yfinance et la limite souple (un signal
SIGALRM qui lève SoftTimeLimitExceeded dans le fil principal, comme le fait Celery avec SIGUSR1) sont des
doublures : elles prouvent la logique, pas la durée réelle des appels (commandes A9 et A10 de ETAT_AVANCEMENT.md).
"""

import contextlib
import signal
import time

import pytest


def test_the_yfinance_timeout_returns_on_time_even_when_the_call_hangs(monkeypatch):
    from Flask.modules.economic.connectors import yfinance as yfc

    class Hanging:
        def __init__(self, symbol):
            pass

        def history(self, **kwargs):
            time.sleep(2.0)
            raise RuntimeError('réponse trop tardive')

    monkeypatch.setattr(yfc.yf, 'Ticker', Hanging)
    connector = yfc.YFinanceConnector()
    started = time.monotonic()
    out = connector.get_historical_data('ATI', start_date='2026-01-01', end_date='2026-12-01', timeout=0.3)
    took = time.monotonic() - started
    # Avant : rendu après 2 s, à la fin de l'appel bloqué (5 à 16 minutes sur le serveur pour un délai de 15 s)
    assert took < 1.2, took
    assert out.get('success') is False and 'Timeout' in str(out.get('error'))


@pytest.fixture
def task_env(monkeypatch):
    pytest.importorskip('celery')
    from Flask.fluxStrategiques import app_integration as ai
    from Flask.tasks import scheduled_tasks as st

    store, calls, behaviour = {}, [], {}

    class Aggregator:
        def analyze_material_risk(self, code, region=None):
            calls.append((code, region))
            action = behaviour.get((code, region))
            if action:
                action()
            return {'composite_score': 82.76, 'risk_category': 'HIGH', 'indicators': None, 'data_source': 'essai'}

    monkeypatch.setattr(st, 'redis_conn', lambda: None)                    # verrou anti-doublon : pas de Redis
    monkeypatch.setattr(st, '_get_app', lambda: type('App', (), {'app_context': staticmethod(contextlib.nullcontext)}))
    monkeypatch.setattr(st, 'redis_get', lambda key: store.get(key, (None,))[0])
    monkeypatch.setattr(st, 'redis_set', lambda key, value, ttl: store.__setitem__(key, (value, ttl)))
    monkeypatch.setattr(ai, 'get_aggregator', lambda: Aggregator())
    monkeypatch.setattr(ai, 'STRATEGIC_MATERIALS', {'SILICON': {}, 'COPPER': {}})
    monkeypatch.setattr(ai, '_add_producers_to_indicators', lambda inds, info: None)
    monkeypatch.setattr(ai, 'risk_color_label', lambda score: ('rouge', 'élevé'))
    return st, store, calls, behaviour


def test_a_calculation_past_its_limit_is_abandoned_and_its_key_keeps_its_dated_measurement(task_env, monkeypatch):
    st, store, calls, behaviour = task_env
    monkeypatch.setattr(st, 'FLUX_CALC_LIMIT_S', 0.3, raising=False)    # absente de l'ancien code
    previous = {'risk_score': 61.0, 'stored_at': '2026-12-11T05:01:00+00:00'}
    store['flux:risk:SILICON:EU27'] = (dict(previous), 10800)                # la plus ancienne : calculée d'abord
    behaviour[('SILICON', 'EU27')] = lambda: time.sleep(1.5)                 # appel bloqué
    started = time.monotonic()
    out = st.precompute_flux_risk()
    took = time.monotonic() - started
    # Avant : le passage attendait le calcul bloqué (1 103 s pour le silicium le 11/12), puis l'écrivait
    assert took < 1.2, took
    assert out['success'] is True and out['abandoned'] == ['SILICON:EU27'] and out['computed'] == 5
    assert store['flux:risk:SILICON:EU27'][0] == previous                    # dernière mesure, datée, gardée
    assert len(calls) == 6


def test_the_soft_time_limit_stops_the_run_even_when_the_calculation_swallows_it(task_env):
    from celery.exceptions import SoftTimeLimitExceeded
    st, store, calls, behaviour = task_env

    def swallowing():                                                         # comme le connecteur yfinance le 11/12
        try:
            time.sleep(1.0)
        except Exception:
            pass

    def soft_limit(signum, frame):
        raise SoftTimeLimitExceeded()

    for code in ('SILICON', 'COPPER'):                       # le silicium EU27, le plus ancien, calculé d'abord
        for region in ('EU27', 'AMERICAS', 'ASIAPAC'):
            at = '2026-12-11T05:01:00+00:00' if (code, region) == ('SILICON', 'EU27') else '2026-12-11T06:01:00+00:00'
            store[f'flux:risk:{code}:{region}'] = ({'risk_score': 61.0, 'stored_at': at}, 10800)
    behaviour[('SILICON', 'EU27')] = swallowing
    old = signal.signal(signal.SIGALRM, soft_limit)
    signal.setitimer(signal.ITIMER_REAL, 0.2)
    try:
        out = st.precompute_flux_risk()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    # Avant : la limite souple avalée, le passage continuait et finissait « complet » (sur le serveur : tué à la
    # limite dure, sans liste des clés non rafraîchies)
    assert out['success'] is False and out['reason'] == 'soft_time_limit'
    assert out['computed'] == 0 and len(out['not_refreshed']) == 6


def _collector_with(fetch):
    from Flask.fluxStrategiques.data_collector import FluxStrategiquesDataCollector

    class YF:
        def get_historical_data(self, ticker, start_date=None, end_date=None):
            return fetch(ticker)

    return FluxStrategiquesDataCollector(yfinance_client=YF())


def test_prices_are_reused_within_the_hour_and_fetched_again_after_it(monkeypatch):
    from Flask.fluxStrategiques import data_collector as dc
    clock, fetched = {'t': 1000.0}, []
    monkeypatch.setattr(dc.time, 'monotonic', lambda: clock['t'])

    def fetch(ticker):
        fetched.append(ticker)
        return {'success': True, 'data': [{'close': 10.0 + len(fetched)}] * 30}

    collector = _collector_with(fetch)
    first = collector.get_price_history(['SOXX'])
    clock['t'] += 1800                                                        # même heure : réutilisé
    assert collector.get_price_history(['SOXX']) == first and fetched == ['SOXX']
    clock['t'] += dc.MATERIAL_MEMO_S                                          # une heure plus tard : rafraîchi
    later = collector.get_price_history(['SOXX'])
    # Avant : les cours du premier appel resservaient tant que vivait le worker, sans date
    assert fetched == ['SOXX', 'SOXX'] and later != first


def test_a_failed_ticker_is_tried_again_after_the_hour(monkeypatch):
    from Flask.fluxStrategiques import data_collector as dc
    clock, fetched = {'t': 1000.0}, []
    monkeypatch.setattr(dc.time, 'monotonic', lambda: clock['t'])

    def fetch(ticker):
        fetched.append(ticker)
        if len(fetched) == 1:
            return {'success': False, 'error': 'Timeout après 15s'}
        return {'success': True, 'data': [{'close': 42.0}] * 30}

    collector = _collector_with(fetch)
    assert collector.get_price_history(['WOLF']) is None
    clock['t'] += 600
    assert collector.get_price_history(['WOLF']) is None and fetched == ['WOLF']   # échec retenu dans l'heure
    clock['t'] += dc.MATERIAL_MEMO_S
    # Avant : un échec n'était jamais retenté par la collecte (l'indicateur de volatilité refaisait alors son propre
    # appel, sans borne, à chaque passage)
    assert collector.get_price_history(['WOLF']) == {'WOLF': [42.0] * 30} and fetched == ['WOLF', 'WOLF']
