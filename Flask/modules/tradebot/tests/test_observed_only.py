"""
Rendements et indices de volatilité : observés, jamais négociés (décision de l'auteur du 05/12/2026, addendum 142).

Constat (exports du 01 et du 04/12/2026) : le classificateur range tout symbole en ^ dans « equity_index ». Le rendement
américain à 10 ans (^TNX) comptait donc parmi les 67 actions de l'étude de classement d'OMEGA, et les moteurs
négociaient des instruments qui ne se négocient pas :
- le v1 (livre publié) a vendu ^TNX le 10/11 à 4,864 ; arrêté à 5,01, il a inscrit 302 de perte sur la variation du taux
  lui-même, qui n'est le rendement d'aucun placement ;
- le v2 a acheté le VIX au comptant le 23/11 à 31,38, arrêté le 27/11 à 24,02 (−208 inscrits).

Ces tests échouent sur l'ancien code : les contrôles d'ouverture acceptaient ces actifs, les deux moteurs en décidaient,
le scan les déclenchait et le domaine de mesure les rangeait parmi les actions. Les carnets, Redis et la base sont des
doublures : ils prouvent la logique, pas l'état du serveur (commande de contrôle dans la PR).
"""

import json
import types
from datetime import datetime, timezone

import pytest

from Flask.modules.tradebot import blocked_orders, config, omega_bulletin
from Flask.modules.tradebot.risk_manager import RiskManager
from Flask.modules.tradebot.risk_v2 import RiskManagerV2
from Flask.modules.tradebot.tests.test_concentration import FakePM, FakeRedis

TNX = {'label': 'CBOE Interest Rate 10 Year T No', 'class': 'equity_index', 'sector': 'other', 'layer': 'fast',
       'tickers': ['^TNX']}                                    # entrée du registre exporté le 01/12/2026
VIX = {'label': 'CBOE Volatility Index', 'class': 'equity_index', 'sector': 'other', 'layer': 'fast',
       'tickers': ['^VIX']}


def test_a_yield_and_the_vix_are_observed_not_traded():
    assert config.observed_only_family('^TNX', TNX) == 'rates' and not config.tradable('^TNX', TNX)
    assert config.observed_only_family('^VIX', VIX) == 'volatility' and not config.tradable('^VIX')
    assert not config.tradable('^IRX') and not config.tradable('^VIX3M')
    # Un identifiant du registre qui n'est pas le symbole : ses tickers décident
    assert not config.tradable('US10Y', {'class': 'equity_index', 'tickers': ['^tnx']})
    # Un indice boursier, le dollar, un ETF de secteur, un contrat à terme restent négociables
    for asset in ('SP500', 'CSI300', 'DXY', 'GOLD', 'ITA', 'NVDA'):
        assert config.tradable(asset), asset


def test_neither_engine_may_open_a_position_on_a_yield_or_the_vix():
    rm1 = RiskManager(FakePM(), drivers={}, profile={}, ta_loader=lambda a: None)
    rm2 = RiskManagerV2(FakePM(), drivers={}, profile={}, ta_loader=lambda a: None)
    assert rm1.can_open_position('^TNX', 'fast', 'SELL') == (False, 'not_tradable')        # avant : (True, 'ok')
    assert rm2.can_open('^VIX', action='BUY') == (False, 'not_tradable')                   # avant : (True, 'ok')
    assert rm1.can_open_position('SP500', 'fast', 'SELL') == (True, 'ok')
    assert rm2.can_open('GOLD', action='BUY') == (True, 'ok')


def test_the_v1_sale_of_the_10_year_yield_of_10_november_is_refused_without_a_capacity_note(monkeypatch):
    from Flask.tasks import tradebot_tasks as tt
    rc = FakeRedis()
    monkeypatch.setattr(blocked_orders, '_redis', lambda _rc: rc)
    opened = []

    class PM(FakePM):
        def open_position(self, *a, **k):
            opened.append(a)
            return True

    pm = PM()
    rm = RiskManager(pm, drivers={}, profile={}, ta_loader=lambda a: None)
    monkeypatch.setattr(tt, '_audit_v1', lambda *a, **k: None)
    # Cas du 10/11/2026 : vente de ^TNX à 4,864, confiance 0,796, couche rapide (export du 04/12)
    out = tt.open_v1(None, pm, rm, '^TNX', 'SELL', 4.864, 'fast', 0.796, None)
    assert out == {'opened': False, 'reason': 'not_tradable'}                  # avant : {'opened': True, ...}
    assert opened == [] and rc.h == {}            # aucun refus « faute de place » noté : il ne reviendrait pas


def test_neither_engine_takes_a_decision_on_the_vix_or_a_yield(monkeypatch):
    pytest.importorskip('celery')
    from Flask.modules.tradebot import engine_v2 as e, v2_inputs
    from Flask.modules.tradebot.tests.test_costs import FakeDB
    from Flask.modules.tradebot.tests.test_engine_v22 import TABLES, _Redis, _omega
    from Flask.tasks import tradebot_tasks, tradebot_v2_tasks

    # v2 : l'évaluation qui a ouvert l'achat du VIX ouvrirait ici une position (même montage que l'or dans test_engine_v22)
    strong = TABLES + [_omega(0.8)]
    conv = e.conviction(strong, 'directed')
    conv.update(raw=conv['conviction'], half_life_h=84.0)
    rc = _Redis()
    rc.kv[v2_inputs.V2_EVAL_KEY.format('^VIX')] = json.dumps({
        'contributions': strong, 'conviction': conv, 'layer': 'fast', 'coherence': 0.9, 'ignorance': 0.0,
        'rhythm': {'h': 5, 'sigma': 0.05, 'ret': 0.1, 'sessions': 5, 'crypto': False, 'off': None}})
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {'price': 31.38, 'age_s': 0, 'source': 'live'})
    monkeypatch.setattr(tradebot_tasks, '_insert_returning_id', lambda db, sql, params: 1)

    class DB(FakeDB):
        def execute_update(self, sql, params=()):
            if ' '.join(sql.split()).startswith('INSERT INTO tradebot_audit_log'):
                return
            return super().execute_update(sql, params)

    db = DB()
    out = tradebot_v2_tasks.decide_and_record(db, rc, '^VIX', {'tension': 60.0, 'v2_candidate': 'nouveau'}, 'v2',
                                              now=datetime(2026, 11, 23, 15, 30, tzinfo=timezone.utc))
    assert out == {'asset_id': '^VIX', 'skipped': 'not_tradable'}                # avant : achat exécuté
    assert db.trades == []

    # v1 : aucune construction de dossier, aucune décision enregistrée
    assert tradebot_tasks._build_trigger_context.run('^TNX', {'tension': 70.0}) == {
        'asset_id': '^TNX', 'skipped': 'not_tradable'}


def test_the_v2_never_picks_a_yield_or_the_vix_as_a_candidate():
    pytest.importorskip('celery')
    from Flask.modules.tradebot.tests.test_engine_v22 import _Redis
    from Flask.tasks import tradebot_tasks
    result = {'assets': {'GOLD': {'v2': {'conviction': 0.5, 'sessions': 10}},
                         '^VIX': {'v2': {'conviction': 0.6, 'sessions': 5}},
                         '^TNX': {'v2': {'conviction': -0.5, 'sessions': 5}}}}
    assert tradebot_tasks.v2_candidates(_Redis(), result, held=[]) == [('GOLD', 'nouveau')]
    assert tradebot_tasks.v2_candidates(_Redis(), {'assets': {}}, held=[], freed=['^VIX']) == []


@pytest.fixture
def scan_env(monkeypatch):
    from Flask.modules.tradebot import cache_contract
    from Flask.modules.tradebot import signal_aggregator as sa
    from Flask.modules.tradebot.tests.test_signal_hygiene import FakeRedis as ScanRedis
    assets = {'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast', 'tickers': ['GC=F']},
              '^VIX': dict(VIX)}
    monkeypatch.setattr(sa, 'get_tracked_assets', lambda: assets)
    monkeypatch.setattr(sa.SignalAggregator, '_batch_rss_sentiment', lambda self, t, rc=None: {})
    monkeypatch.setattr(cache_contract, 'batch_read_contracted',
                        lambda rc, keys: {k: types.SimpleNamespace(value=None, present=False) for k in keys})
    # Même tension, même dépassement pour les deux actifs : seule la nature de l'instrument les distingue
    monkeypatch.setattr(sa.SignalAggregator, '_compute_components', lambda self, a, cfg, raw, shared: {'geo': 80.0})
    monkeypatch.setattr(sa.SignalAggregator, '_weighted_tension', lambda self, comps: (80.0, 1.0))
    monkeypatch.setattr(sa, 'evaluate_trigger', lambda *a, **k: {
        'triggered': True, 'trigger_reason': 'critical_threshold', 'blocked_by': None, 'z': None, 'sigma': 5.0,
        'baseline': None})
    return sa, ScanRedis()


def test_the_scan_reads_the_vix_tension_but_never_triggers_a_decision_on_it(scan_env):
    sa, rc = scan_env
    result = sa.SignalAggregator().scan(rc)
    assert result['triggers'] == ['GOLD']                                       # avant : ['GOLD', '^VIX']
    vix = result['assets']['^VIX']
    assert vix['triggered'] is False and vix['blocked_by'] == 'not_tradable' and vix['trigger_reason'] is None
    assert vix['tension'] == 80.0 and result['global_stress'] == 80.0           # sa tension reste une entrée


def test_a_yield_is_not_measured_among_equities():
    assert omega_bulletin.domain_of(TNX) == 'taux'                              # avant : 'actions'
    assert omega_bulletin.domain_of(VIX) == 'volatilité'
    assert omega_bulletin.domain_of({'class': 'equity_index', 'tickers': ['^GSPC']}) == 'actions'
    assert omega_bulletin.domain_of({'class': 'etf_sector', 'tickers': ['ITA']}) == 'actions'
