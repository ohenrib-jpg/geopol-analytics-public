"""
Directions OMEGA servies au Trade-Bot (methodologie §5.7 : le sens vient du moteur
d'intelligence, les marches jugent).
"""

import json

import pytest

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph
from Flask.modules.tradebot.config import TRACKED_ASSETS


# ── Sens lu dans le texte des chaines ────────────────────────────────────────

@pytest.mark.parametrize('text,node,label,expected', [
    ("Explosion prix gaz/ble/petrole, inflation record, BCE hausse taux",
     {'id': 'mkt_natgas', 'type': 'market'}, 'Gaz naturel', 1),
    ("Rupture chaine semi-conducteurs → crash tech mondial",
     {'id': 'sector_semiconductors'}, 'Secteur semi-conducteurs', -1),
    ("Prime de risque petrole +10-30%, hausse fret maritime",
     {'id': 'res_oil_brent'}, 'Brent petrole', 1),
    ("Inversion courbe des taux (2Y > 10Y) prolongee",
     {'id': 'res_t10y2y_spread'}, 'Spread 10Y-2Y', -1),
    ("Tension militaire detroit Ormuz (Iran/US/Israel)",
     {'id': 'evt_1', 'type': 'event'}, 'Anomalie radio militaire', 1),
    ("Apaisement des tensions dans le Golfe", {'id': 'evt_1', 'type': 'event'}, 'Golfe', -1),
    ("Mesures annoncees pour le secteur", {'id': 'sector_defense'}, 'Secteur defense', 0),
])
def test_chain_text_gives_the_direction(text, node, label, expected):
    assert omega_graph._text_direction(text, node, omega_graph._match_tokens(label)) == expected


# ── Scenario : Ormuz, Ukraine, Taiwan, refuges ───────────────────────────────

def _node(nid, ntype, label, **kw):
    return {'id': nid, 'type': ntype, 'label': label, **kw}


def _link(src, tgt, ltype, weight, **kw):
    return {'source': src, 'target': tgt, 'type': ltype, 'weight': weight, **kw}


def _scenario():
    nodes = [
        _node('evt_1', 'event', 'Tension Ormuz', location='Iran', delta=0.8),
        _node('evt_2', 'event', 'Blocus Taiwan', location='Chine', delta=0.7),
        _node('evt_3', 'event', 'Frappes russes en Ukraine', location='Ukraine', delta=0.9),
        _node('energy_stress_DE', 'energy', 'Stress energetique DE', delta=25),
        _node('causal_op_ormuz_oil', 'causal', 'Ormuz', source_type='seeded'),
        _node('causal_crisis_ukraine_2022', 'causal', 'Ukraine', source_type='historical'),
        _node('res_oil_brent', 'resonance', 'Brent (BZ=F)'),
        _node('mkt_natgas', 'market', 'Gaz naturel', severity='stable', pct_change=0.4),
        _node('producer_CN', 'event', 'Chine', location='CN', delta=0),
        _node('flux_GALLIUM_EU27', 'logistics', 'GALLIUM (EU27)', delta=0.99),
        _node('flux_NEODYMIUM_EU27', 'logistics', 'NEODYMIUM (EU27)', delta=0.87),
        _node('sector_semiconductors', 'demand', 'Semiconductors', delta=0),
    ]
    links = [
        _link('evt_1', 'causal_op_ormuz_oil', 'causal_trigger', 0.8, direction='positive'),
        _link('causal_op_ormuz_oil', 'res_oil_brent', 'causal_effect', 0.8, direction='positive'),
        _link('evt_3', 'causal_crisis_ukraine_2022', 'causal_trigger', 0.93, direction='positive'),
        _link('energy_stress_DE', 'causal_crisis_ukraine_2022', 'causal_trigger', 0.93, direction='positive'),
        _link('causal_crisis_ukraine_2022', 'mkt_natgas', 'causal_effect', 0.93, direction='positive'),
        _link('res_oil_brent', 'mkt_natgas', 'resonates_with', 0.82, rho=0.82),
        _link('producer_CN', 'flux_GALLIUM_EU27', 'produces', 0.8),
        _link('evt_2', 'flux_GALLIUM_EU27', 'event_logistics', 0.8),
        _link('evt_2', 'flux_NEODYMIUM_EU27', 'event_logistics', 0.8),
        _link('flux_GALLIUM_EU27', 'sector_semiconductors', 'feeds', 0.6),
    ]
    return {'nodes': nodes, 'links': links}


LATEST = {'changes': [{'key': 'gold', 'severity': 'high', 'pct_change': 5.0}]}
STRESS = {'regime': 'STRESS', 'composite_score': 58, 'transitions': [],
          'signals': [{'code': 'GOLD_FLIGHT', 'severity': 'high'}]}
FLIGHT = {'rfi': {'score': 55}, 'signals': [{'signal': 'FLIGHT_TO_SAFETY_EMERGING', 'severity': 'high'},
                                            {'signal': 'BTC_DIGITAL_GOLD', 'severity': 'medium'}]}


def _directions(graph=None, latest=LATEST, regime=STRESS, refuge=FLIGHT, cascade=None, holdings=None):
    out = od.compute_directions(graph or _scenario(), TRACKED_ASSETS, latest, regime, refuge,
                                cascade or {'cci': {'score': 20}}, holdings=holdings)
    return {k: v['direction'] for k, v in out['assets'].items()}, out


def test_the_system_gives_each_asset_its_direction():
    d, out = _directions()
    assert out['drivers'] == 3                         # les trois evenements, pas les niveaux
    assert d['BRENT'] == d['NAT_GAS'] == d['WHEAT'] == 'up'      # Ormuz, Ukraine (producteurs)
    assert d['SOXX'] == d['NVDA'] == d['TSM'] == 'down'          # Taiwan, gallium → semi-conducteurs
    assert d['SP500'] == d['SHANGHAI'] == 'down'                 # fuite vers les refuges
    assert d['GOLD'] == d['SILVER'] == 'up'                      # refuge, cascade or → argent
    assert d['BTC'] == 'up'                                      # « or numerique » constate
    assert d['EUR_USD'] == 'down'                                # le dollar refuge monte
    brent = out['assets']['BRENT']['explanation']
    assert any('Ormuz' in e['path'] for e in brent)


def test_bitcoin_follows_what_the_system_observes():
    flight = {'signal': 'FLIGHT_TO_SAFETY_EMERGING', 'severity': 'high'}
    d, _ = _directions(refuge={'rfi': {'score': 55}, 'signals': [flight, {'signal': 'BTC_RISK_OFF'}]})
    assert d['BTC'] == 'down'
    d, _ = _directions(refuge={'rfi': {'score': 55}, 'signals': [flight]})
    assert d['BTC'] is None


def test_a_calm_regime_alone_does_not_buy_equities():
    calm = {'regime': 'EXPANSION', 'composite_score': 20, 'transitions': [], 'signals': []}
    d, out = _directions(graph={'nodes': [], 'links': []}, latest={}, regime=calm,
                         refuge={'rfi': {'score': 10}, 'signals': []})
    assert out['orientation']['value'] == 0
    assert d['SP500'] is None and d['GOLD'] is None


def test_regime_change_rotates_refuges_into_equities():
    recovery = {'regime': 'RECOVERY', 'composite_score': 30,
                'signals': [{'code': 'RISK_ON_TOTAL', 'severity': 'info'}],
                'transitions': [{'from': 'RECOVERY', 'to': 'EXPANSION', 'probability': 0.45}]}
    d, out = _directions(graph={'nodes': [], 'links': []}, latest={}, regime=recovery,
                         refuge={'rfi': {'score': 8}, 'signals': []})
    assert out['orientation']['value'] < 0
    assert d['GOLD'] == 'down' and d['SP500'] == 'up'


def test_general_liquidation_sells_refuges_too():
    crisis = {'regime': 'CRISIS', 'composite_score': 80, 'transitions': [],
              'signals': [{'code': 'SELL_EVERYTHING', 'severity': 'critical'}]}
    d, _ = _directions(graph={'nodes': [], 'links': []}, latest={}, regime=crisis, refuge={})
    assert d['GOLD'] == 'down' and d['SP500'] == 'down'


def test_contagion_turns_substitution_into_pressure_on_alternative_producers():
    # REMX lit ses matériaux par ses positions réelles (addendum 95) : fichier de VanEck du 05/11/2026 ; avant, par
    # tous les matériaux du secteur « rare »
    from pathlib import Path
    from Flask.lib.fund_holdings import parse_vaneck
    if not (Path(__file__).parent / 'fixtures' / 'vaneck_remx_holdings_2026-11-05.xlsx').exists():
        pytest.skip("fichier d'émetteur (VanEck) non redistribuable, absent du dépôt public")
    holdings = {'REMX': parse_vaneck((Path(__file__).parent / 'fixtures' /
                                      'vaneck_remx_holdings_2026-11-05.xlsx').read_bytes())}
    calm = {'regime': 'EXPANSION', 'composite_score': 45, 'transitions': [], 'signals': []}
    _, out = _directions(regime=calm, refuge={}, holdings=holdings)
    low = out['assets']['REMX']['score']
    _, out = _directions(regime=calm, refuge={}, cascade={'cci': {'score': 90}}, holdings=holdings)
    high = out['assets']['REMX']['score']
    assert high < low
    paths = [e['path'] for e in out['assets']['REMX']['explanation']]
    assert any('Fonds, producteurs NEODYMIUM' in p for p in paths)


def test_permanent_risk_levels_alone_give_no_direction():
    graph = _scenario()
    graph['nodes'] = [n for n in graph['nodes'] if not n['id'].startswith('evt_')]
    neutral = {'regime': 'EXPANSION', 'composite_score': 45, 'transitions': [], 'signals': []}
    d, out = _directions(graph=graph, latest={}, regime=neutral, refuge={})
    assert out['drivers'] == 0
    assert d['SOXX'] is None and d['NAT_GAS'] is None


def test_chain_needs_its_cause_and_correlations_keep_their_sign():
    nodes = [_node('mkt_brent', 'market', 'Brent', severity='high', pct_change=-6.0),
             _node('causal_oil', 'causal', 'Choc petrolier', source_type='historical'),
             _node('mkt_sp500', 'market', 'S&P 500'),
             _node('causal_disc', 'causal', 'oil_brent ↔ gold', source_type='discovered', rho=-0.9),
             _node('res_gold_price', 'resonance', 'Or')]
    links = [_link('mkt_brent', 'causal_oil', 'causal_trigger', 0.9, direction='positive'),
             _link('causal_oil', 'mkt_sp500', 'causal_effect', 0.9, direction='negative'),
             _link('causal_disc', 'mkt_brent', 'resonates_with', 0.8, rho=-0.9),
             _link('causal_disc', 'res_gold_price', 'resonates_with', 0.8, rho=-0.9)]
    acc = od.propagate({'nodes': nodes, 'links': links})
    assert 'mkt_sp500' not in acc                     # le Brent baisse : pas de choc petrolier
    assert acc['res_gold_price']['pressure'] > 0      # rho < 0 : le Brent baisse, l'or monte


def test_graph_links_carry_the_direction_of_chain_texts(tmp_path, monkeypatch):
    from Flask.archiviste_v4.core import database as archiviste_db
    from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
    import Flask.utils.redis_cache as rcache
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'a.db'))
    seed_all_chains(db)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    store = {
        'omega:latest': {'metrics': {'natgas': {'level': 'HIGH', 'pct_change': 7.5}}},
        'omega:resonance:correlations': [{'series_a': 'oil_brent', 'series_b': 'natural_gas',
                                          'rho': 0.82, 'lag_days': 0}],
    }
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)
    graph = omega_graph.build_omega_graph()
    effect = next(l for l in graph['links'] if l['source'] == 'causal_crisis_ukraine_2022'
                  and l['type'] == 'causal_effect')
    assert effect['target'] == 'mkt_natgas' and effect['direction'] == 'positive'
    out = od.compute_directions(graph, TRACKED_ASSETS, {'changes': []}, {}, {}, {})
    # Le gaz (+7,5 %, severite haute) porte le Brent par leur correlation mesuree ;
    # sa propre hausse ne lui donne pas de direction (ce serait du momentum)
    assert out['assets']['BRENT']['direction'] == 'up'
    assert out['assets']['NAT_GAS']['direction'] is None
    json.dumps(out)


# ── Taux et fragilite : la base lente amplifie, les mouvements orientent ──────

EMPTY = {'nodes': [], 'links': []}
CALM = {'regime': 'EXPANSION', 'composite_score': 27, 'transitions': [], 'signals': []}
# Etat du 2 octobre : 10 ans US a 5,29 %, 30 ans a 5,64 %, VIX a 16, Nasdaq porte par
# cinq valeurs
BONDS_2OCT = {'bonds': {'us_10y': 5.29, 'us_30y': 5.64, 'fr_10y': 3.4, 'de_10y': 2.7},
              'signals': [], 'vix': 16.34}
BED_2OCT = {'signals': [{'type': 'SOVEREIGN_CEILING', 'severity': 'high'},
                        {'type': 'LEVERAGE_CONCENTRATION', 'severity': 'medium'}]}
CONCENTRATION_2OCT = {
    'indices': {'nasdaq100': {'top5_names': ['NVDA', 'AAPL', 'MSFT', 'AMZN', 'GOOGL']}},
    'signals': [{'signal': 'TOP5_DOMINANCE', 'severity': 'high', 'index': 'nasdaq100'}]}


def _compute(regime=CALM, refuge=None, **kw):
    out = od.compute_directions(EMPTY, TRACKED_ASSETS, {}, regime, refuge or {}, {}, **kw)
    return out['assets'], out


def test_fragility_alone_gives_no_direction():
    assets, _ = _compute(bonds=BONDS_2OCT, bed=BED_2OCT, concentration=CONCENTRATION_2OCT)
    assert all(a['direction'] is None for a in assets.values())     # « le calme est relatif »
    assert assets['SP500']['fragility']['sources'] == ['LEVERAGE_CONCENTRATION', 'SOVEREIGN_CEILING US']
    # Taux et structure du marche se composent : 1 - (1 - 0,8)(1 - 0,8)
    assert assets['NASDAQ']['fragility']['dimensions'] == {'rates': 0.8, 'structure': 0.8}
    assert assets['NASDAQ']['fragility']['value'] == 0.96
    assert assets['CAC40']['fragility']['value'] == 0.8                          # taux seulement
    assert 'TOP5_DOMINANCE nasdaq100' in assets['NVDA']['fragility']['sources']   # valeur meneuse
    assert assets['GOLD']['fragility'] is None and assets['BRENT']['fragility'] is None


def test_fragility_amplifies_downside_movements_only():
    fragile = dict(bonds=BONDS_2OCT, bed=BED_2OCT, concentration=CONCENTRATION_2OCT)
    plain, _ = _compute(regime=STRESS, refuge=FLIGHT)
    amplified, _ = _compute(regime=STRESS, refuge=FLIGHT, **fragile)
    assert amplified['SP500']['fragility']['value'] == 0.92
    # La preuve à la baisse est amplifiée (1 + F) ; la force, bornée depuis O3 (« ou bruité », 11/11/2026), plafonne à -1
    assert [e['contribution'] for e in amplified['SP500']['explanation']] == pytest.approx(
        [e['contribution'] * 1.92 for e in plain['SP500']['explanation']])
    assert amplified['SP500']['score'] == pytest.approx(-min(1.0, -plain['SP500']['score'] * 1.92))
    assert amplified['SP500']['direction'] == 'down'
    assert amplified['GOLD']['score'] == plain['GOLD']['score']      # pas un actif fragilise
    recovery = {'regime': 'RECOVERY', 'composite_score': 30, 'signals': [],
                'transitions': [{'from': 'RECOVERY', 'to': 'EXPANSION', 'probability': 0.45}]}
    plain, _ = _compute(regime=recovery)
    amplified, _ = _compute(regime=recovery, **fragile)
    assert amplified['SP500']['direction'] == 'up'
    assert amplified['SP500']['score'] == plain['SP500']['score']    # la hausse n'est pas amplifiee


def test_sovereign_ceilings_weigh_on_their_zone():
    ceiling = {'signals': [{'type': 'SOVEREIGN_CEILING', 'severity': 'high'}]}
    oat = {'bonds': {'us_10y': 4.2, 'fr_10y': 4.1, 'de_10y': 2.9}, 'signals': []}
    assets, _ = _compute(bonds=oat, bed=ceiling)
    assert assets['CAC40']['fragility']['sources'] == ['SOVEREIGN_CEILING EU']
    assert assets['DAX']['fragility'] and not assets['SP500']['fragility']
    assert not assets['NIKKEI']['fragility']
    # Les taux americains, reference mondiale, fragilisent toutes les actions exposees
    assets, _ = _compute(bonds=BONDS_2OCT, bed=ceiling)
    assert all(assets[a]['fragility'] for a in ('SP500', 'CAC40', 'NIKKEI', 'HSI', 'SOXX', 'REMX'))


def test_euro_rates_reach_markets_anchored_to_the_euro():
    ceiling = {'signals': [{'type': 'SOVEREIGN_CEILING', 'severity': 'high'}]}
    oat = {'bonds': {'us_10y': 4.2, 'fr_10y': 4.1}, 'signals': []}
    assets = {'BRVM': {'class': 'equity_index', 'tickers': ['BRVMC'], 'country_expo': ['CI', 'SN']},
              'NGX': {'class': 'equity_index', 'tickers': ['NGXASI'], 'country_expo': ['NG']}}
    frag = od.fragility_by_asset(assets, od._severity_weights(), bonds=oat, bed=ceiling)
    assert frag['BRVM']['sources'] == ['SOVEREIGN_CEILING EU']     # franc CFA
    assert 'NGX' not in frag                                       # naira : pas d'ancrage


def test_a_shares_keep_their_national_inertia():
    ceiling = {'signals': [{'type': 'SOVEREIGN_CEILING', 'severity': 'high'}]}
    assets, _ = _compute(bonds=BONDS_2OCT, bed=ceiling)
    assert assets['CSI300']['fragility'] is None and assets['SHANGHAI']['fragility'] is None
    assert assets['HSI']['fragility'] and assets['REMX']['fragility']   # ETF monde : references
    shock, _ = _compute(bonds={'signals': [{'signal': 'RISK_UP', 'severity': 'high'}]})
    assert shock['CSI300']['direction'] is None and shock['HSI']['direction'] == 'down'
    assert od._national_inertia('X', {'tickers': ['600519.SS']})
    assert not od._national_inertia('SHEL', {'tickers': ['SHEL']})


def test_a_rates_shock_weighs_on_equities_unless_markets_accept_it():
    risk_up = {'signal': 'RISK_UP', 'severity': 'high'}
    assets, out = _compute(bonds={'signals': [risk_up]})
    assert out['rates_shock'] == {'value': 0.8, 'sources': ['RISK_UP']}
    assert assets['SP500']['direction'] == assets['NIKKEI']['direction'] == 'down'
    assert assets['GOLD']['direction'] is None and assets['BTC']['direction'] is None
    accepted, _ = _compute(bonds={'signals': [risk_up, {'signal': 'GROWTH', 'severity': 'low'}]})
    assert accepted['SP500']['direction'] is None
    hawkish, _ = _compute(bonds={'signals': [{'signal': 'HAWKISH', 'severity': 'high'}]})
    assert hawkish['SP500']['direction'] == 'down'


def test_flight_to_quality_and_fear_spike_orient_towards_refuges():
    _, out = _compute(bonds={'signals': [{'signal': 'FLIGHT_TO_QUALITY', 'severity': 'medium'}]})
    assert out['orientation']['components'] == {'flight_to_quality': 0.6}
    assets, out = _compute(refuge={'signals': [{'signal': 'VIX_FEAR_SPIKE', 'severity': 'high'}]})
    assert out['orientation']['value'] > 0
    assert assets['GOLD']['direction'] == 'up' and assets['SP500']['direction'] == 'down'


def test_stale_movements_stop_orienting_but_slow_states_remain():
    from datetime import datetime
    now = datetime(2026, 10, 2, 12, 0)
    bonds = {'timestamp': '2026-09-30T09:50:00', 'bonds': {},
             'signals': [{'signal': 'RISK_UP', 'severity': 'high'},
                         {'signal': 'FR_SPREAD', 'severity': 'high'}]}
    refuge = {'timestamp': '2026-10-02T07:45:00', 'signals': []}
    regime, refuge_out, bonds_out, stale = od.movement_inputs({'signals': []}, refuge, bonds, now)
    assert stale == ['bonds'] and refuge_out is refuge and regime == {'signals': []}
    assert [s['signal'] for s in bonds_out['signals']] == ['FR_SPREAD']
    _, _, fresh, stale = od.movement_inputs(None, None, {**bonds, 'timestamp': '2026-10-02T09:50:00'}, now)
    assert stale == [] and len(fresh['signals']) == 2


def test_published_directions_read_the_quant_lab_interpreters(monkeypatch):
    import Flask.utils.redis_cache as rcache
    store = {'economic:bonds:signals': {**BONDS_2OCT, 'signals': [{'signal': 'HAWKISH', 'severity': 'high'}]},
             'economic:bond_equity_divergence:signals': BED_2OCT,
             'economic:concentration:signals': CONCENTRATION_2OCT}
    written = {}
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, ttl=None: written.update({key: value}))
    out = od.publish_directions(EMPTY)
    assert written[od.REDIS_KEY] is out and out['stale_movements'] == []
    assert out['assets']['NASDAQ']['direction'] == 'down'
    assert out['assets']['NASDAQ']['fragility']['value'] == 0.96
    json.dumps(out)


# ── Trade-Bot : le moteur principal prend son sens d'OMEGA ────────────────────

def _decide(monkeypatch, omega, signal_dir='calm', ds_dir='stable'):
    from Flask.modules.tradebot.algo_decider import AlgoDecider
    monkeypatch.setattr(AlgoDecider, '_get_adaptive_thresholds',
                        lambda self: {'min_algo_confidence': 0.5})
    monkeypatch.setattr(AlgoDecider, '_apply_oracle_precision_adjustment', lambda self, c, comp: c)
    monkeypatch.setattr(AlgoDecider, '_apply_watch_decay', lambda self, a, c, rc: c)
    clarity = {'direction': signal_dir, 'stddev': 5, 'low_count': 5, 'high_count': 0, 'total': 5}
    return AlgoDecider()._make_algo_decision(
        'NVDA', 30.0, -2.0, {}, clarity, {'direction': ds_dir, 'ignorance': 0.1},
        {'stable': True}, {'signal': 'neutral'}, {'horizon': 'semaines'}, {}, {}, omega=omega)


def test_calm_markets_no_longer_mean_buying_everything(monkeypatch):
    none = _decide(monkeypatch, {'available': True, 'direction': None, 'score': 0.05})
    assert none.action == 'HOLD' and none.watch_reason == 'no_omega_direction'
    down = _decide(monkeypatch, {'available': True, 'direction': 'down', 'score': -1.6, 'coherence': 1.0,
                                 'explanation': [{'path': 'Pays CN : Blocus Taiwan'}]})
    assert down.action == 'SELL' and 'Blocus Taiwan' in down.rationale
    up = _decide(monkeypatch, {'available': True, 'direction': 'up', 'score': 0.9, 'coherence': 0.8})
    assert up.action == 'BUY'
    contradictory = _decide(monkeypatch, {'available': True, 'direction': 'up', 'score': 0.9},
                            signal_dir='stress', ds_dir='stable')
    assert contradictory.action == 'HOLD'


def test_a_fragile_base_is_stated_and_raises_the_risk_of_buying(monkeypatch):
    frag = {'value': 0.8, 'sources': ['SOVEREIGN_CEILING US']}
    up = _decide(monkeypatch, {'available': True, 'direction': 'up', 'score': 0.9, 'coherence': 0.8,
                               'fragility': frag})
    assert up.action == 'BUY' and up.risk_level == 'medium'
    assert 'Base fragile 80% (SOVEREIGN_CEILING US)' in up.rationale
    down = _decide(monkeypatch, {'available': True, 'direction': 'down', 'score': -1.4, 'coherence': 1.0,
                                 'fragility': frag})
    assert down.action == 'SELL' and down.risk_level == 'low'


def test_the_llm_confirms_or_declines_but_never_inverts():
    from Flask.modules.tradebot.algo_decider import apply_omega_guard
    up = {'available': True, 'direction': 'up'}
    assert apply_omega_guard({'action': 'BUY', 'rationale': 'x'}, up)['action'] == 'BUY'
    assert apply_omega_guard({'action': 'HOLD'}, up)['action'] == 'HOLD'
    inverted = apply_omega_guard({'action': 'SELL', 'rationale': 'x'}, up)
    assert inverted['action'] == 'HOLD' and inverted['watch_reason'] == 'llm_contradicts_omega'
    created = apply_omega_guard({'action': 'BUY', 'rationale': 'x'}, {'available': False})
    assert created['action'] == 'WATCH' and created['llm_action'] == 'BUY'


def test_cached_decision_expires_when_the_omega_direction_changes():
    from Flask.modules.tradebot.decision_cache import fingerprint
    scan = {'tension': 30, 'delta': -2, 'layer': 'medium', 'components': {'a': 30}}
    assert fingerprint('NVDA', {**scan, 'omega_direction': 'up'}) != \
        fingerprint('NVDA', {**scan, 'omega_direction': 'down'})


def test_decision_framework_serves_the_omega_direction():
    from Flask.modules.tradebot.decision_framework import DecisionFramework

    class _Rc:
        def get(self, key):
            if key == 'omega:directions':
                return json.dumps({'computed_at': 't', 'orientation': {'value': 0.5},
                                   'assets': {'GOLD': {'direction': 'up', 'score': 1.2}}})
            return None

    df = DecisionFramework()
    assert df._build_omega_direction('GOLD', _Rc())['direction'] == 'up'
    assert df._build_omega_direction('SP500', _Rc())['available'] is False


# ── v2.3 (audit du 21/10/2026) : direction « intelligence » et indice de volatilite ──

def test_a1_the_intelligence_direction_leaves_out_the_market_orientation():
    # Du 15 au 21/10/2026, une orientation « fuite vers les refuges » de +0,8 a donne « baisse » de force pleine a tous
    # les actifs risques ; le Trade-Bot lit deja ce stress dans ses tables (regime de risque)
    assets, out = _compute(refuge={'signals': [{'signal': 'PERSISTENT_FLIGHT_5D', 'severity': 'high'}]})
    assert out['orientation']['value'] == pytest.approx(0.8)
    sp = assets['SP500']
    assert sp['direction'] == 'down'                                   # direction complete : inchangee
    assert sp['intelligence']['direction'] is None and sp['intelligence']['score'] == 0
    assert assets['GOLD']['intelligence']['direction'] is None


def test_a1_the_intelligence_direction_keeps_the_rates_shock_out_as_well():
    assets, _ = _compute(bonds={'signals': [{'signal': 'HAWKISH', 'severity': 'high'}]})
    assert assets['SP500']['direction'] == 'down' and assets['SP500']['intelligence']['direction'] is None


def test_the_vix_rises_when_refuges_are_sought():
    # Le registre classe ^VIX comme un indice actions : OMEGA lui donnait « baisse » (-1,44) en fuite vers les refuges
    tracked = {'^VIX': {'class': 'equity_index', 'tickers': ['^VIX']}, 'SP500': TRACKED_ASSETS['SP500']}
    out = od.compute_directions(EMPTY, tracked, {}, CALM, {'signals': [{'signal': 'VIX_FEAR_SPIKE', 'severity': 'high'}]},
                                {})
    assert out['assets']['^VIX']['direction'] == 'up' and out['assets']['SP500']['direction'] == 'down'
