"""
Moteur directionnel v2 (PR 2) : contributions signees, conviction 30/40/30,
decision (algorithme d'abord, LLM pour les seuls conflits), refutation,
regles de risque et validation des reponses du LLM.
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import arbiter_v2, engine_v2 as e
from Flask.modules.tradebot.risk_v2 import (MAX_INVESTED_PCT, MAX_POSITION_PCT, RISK_PER_TRADE,
                                            RiskManagerV2)

GOLD = {'class': 'commodity_future'}
SP500 = {'class': 'equity_index'}
TSM = {'class': 'strategic_stock'}


def _inputs(**over):
    base = {'ta': None, 'change_pct': None, 'news': None, 'z': {}, 'geo_z': None,
            'scenarios': {}, 'icr_tension': None, 'lsi_score': None,
            'real_rate_10y': None, 'supply_hhi': None}
    base.update(over)
    return base


def _contrib(cs, key):
    return next((c for c in cs if c['key'] == key), None)


# ── Signes ──────────────────────────────────────────────────────────────

def test_risk_off_lifts_gold_and_sinks_equities():
    stress = {'z': {'regime': 2.5, 'refuge': 2.5}}
    assert _contrib(e.compute_contributions('GOLD', GOLD, _inputs(**stress)), 'risk_regime')['value'] == 1.0
    assert _contrib(e.compute_contributions('SP500', SP500, _inputs(**stress)), 'risk_regime')['value'] == -1.0
    # Ble : insensible au regime de risque → pas de contribution (pas un 0 qui dilue)
    wheat = e.compute_contributions('WHEAT', {'class': 'commodity'}, _inputs(**stress))
    assert _contrib(wheat, 'risk_regime') is None


def test_scenario_signs_follow_transmission():
    esc = {'scenarios': {'ormuz': {'z': 2.5, 'ignorance': 0.0}, 'taiwan': {'z': 2.5, 'ignorance': 0.0}}}
    brent = _contrib(e.compute_contributions('BRENT', GOLD, _inputs(**esc)), 'game_theory')
    tsm = _contrib(e.compute_contributions('TSM', TSM, _inputs(**esc)), 'game_theory')
    assert brent['value'] > 0      # Ormuz : le petrole monte
    assert tsm['value'] < 0        # Taiwan : les semi-conducteurs baissent
    # L'ignorance Dempster-Shafer attenue le signal
    unsure = {'scenarios': {'ormuz': {'z': 2.5, 'ignorance': 0.8}}}
    assert _contrib(e.compute_contributions('BRENT', GOLD, _inputs(**unsure)), 'game_theory')['value'] == pytest.approx(0.2)


def test_conflict_in_supply_country_pushes_commodity_up_and_index_down():
    geo = {'geo_z': 2.5}
    assert _contrib(e.compute_contributions('COCOA', {'class': 'commodity'}, _inputs(**geo)), 'geo_exposure')['value'] == 1.0
    assert _contrib(e.compute_contributions('CAC40', SP500, _inputs(**geo)), 'geo_exposure')['value'] == -1.0


def test_structural_levels():
    # v2.5 : lectures publiées à titre d'observation (structural_levels), hors de la conviction (test_engine_v25.py)
    low_real = _contrib(e.structural_levels('GOLD', GOLD, _inputs(real_rate_10y=0.0)), 'real_rates')
    high_real = _contrib(e.structural_levels('GOLD', GOLD, _inputs(real_rate_10y=2.5)), 'real_rates')
    assert low_real['value'] == 1.0 and high_real['value'] == -1.0
    infl = _contrib(e.structural_levels('SP500', SP500, _inputs(icr_tension=85.0)), 'real_cost')
    assert infl['value'] == pytest.approx(-0.3 * 0.7)
    hhi = _contrib(e.structural_levels('REMX', {'class': 'etf_strategic'}, _inputs(supply_hhi=0.5)),
                   'supply_concentration')
    assert hhi['value'] == pytest.approx(0.7)


def test_technical_reading():
    ta = {'trend_direction': 'up', 'triangle': {'detected': True, 'breakout_bias': 'up',
                                               'breakout_probability': 80},
          'candlestick': {'bullish_count': 3, 'bearish_count': 1}}
    assert e.technical_reading(ta) == 1.0  # 0.5 + 0.4 + 0.15, borne a 1
    mixed = {'trend_direction': 'up', 'triangle': {'detected': True, 'breakout_bias': 'down',
                                                  'breakout_probability': 0.6},
             'candlestick': {'bullish_count': 1, 'bearish_count': 3}}
    assert e.technical_reading(mixed) == pytest.approx(0.5 - 0.3 - 0.15)
    assert e.technical_reading({'trend_direction': 'down'}) == -0.5
    assert e.technical_reading(None) is None


def test_news_only_for_equity_like_assets():
    # Ton de presse (31/10/2026) : ecart a l'actualite puis a l'histoire propre, en ecarts-types (z / Z_SCALE)
    news = {'news': {'total': 8, 'avg_sentiment': -0.3, 'relative_sentiment': 0.05, 'tone_z': -1.5}}
    assert _contrib(e.compute_contributions('SP500', SP500, _inputs(**news)), 'news')['value'] == pytest.approx(-0.6)
    assert _contrib(e.compute_contributions('COCOA', {'class': 'commodity'}, _inputs(**news)), 'news') is None
    few = {'news': {'total': 2, 'avg_sentiment': -0.9, 'relative_sentiment': -0.5, 'tone_z': -3.0}}
    assert _contrib(e.compute_contributions('SP500', SP500, _inputs(**few)), 'news') is None


def test_the_raw_tone_of_the_press_is_not_a_signal():
    """Constat du 31/10/2026 : 2 x le sentiment brut donnait une vente a toute presse geopolitique (moyenne -0,145)."""
    warming = {'news': {'total': 25, 'avg_sentiment': -0.25, 'relative_sentiment': -0.1, 'tone_z': None}}
    assert _contrib(e.compute_contributions('SP500', SP500, _inputs(**warming)), 'news') is None    # avant : -0,5
    better = {'news': {'total': 25, 'avg_sentiment': -0.25, 'relative_sentiment': 0.1, 'tone_z': 1.25}}
    assert _contrib(e.compute_contributions('SP500', SP500, _inputs(**better)), 'news')['value'] == pytest.approx(0.5)


# ── Conviction et decision ──────────────────────────────────────────────

def _c(key, layer, value):
    return {'key': key, 'layer': layer, 'value': value,
            'weight': e.CONTRIBUTION_WEIGHTS[layer][key], 'label': key}


def test_conviction_is_30_40_30_over_available_layers():
    cs = [_c('technical', 'tactical', 0.6), _c('risk_regime', 'strategic', 0.5),
          _c('real_rates', 'structural', -0.2)]
    conv = e.conviction(cs)
    assert conv['conviction'] == pytest.approx(0.3 * 0.6 + 0.4 * 0.5 + 0.3 * -0.2, abs=1e-4)
    only_two = e.conviction(cs[:2])
    assert only_two['conviction'] == pytest.approx((0.3 * 0.6 + 0.4 * 0.5) / 0.7, abs=1e-4)
    assert only_two['layers']['structural'] is None


def test_clear_direction_is_decided_by_the_algorithm():
    cs = [_c('technical', 'tactical', 0.6), _c('risk_regime', 'strategic', 0.7),
          _c('real_rates', 'structural', 0.4)]
    d = e.decide(e.conviction(cs), cs)
    assert (d['action'], d['path'], d['stratum']) == ('BUY', 'algo', 'A')


def test_a_net_direction_contested_by_a_layer_goes_to_the_llm():
    cs = [_c('technical', 'tactical', 0.9), _c('risk_regime', 'strategic', -0.3),
          _c('real_rates', 'structural', 0.6)]
    conv = e.conviction(cs)
    assert conv['conviction'] >= e.V2_THRESHOLDS['act']
    d = e.decide(conv, cs)
    assert (d['action'], d['path'], d['reason'], d['stratum']) == ('WATCH', 'needs_llm', 'conflicting_layers', 'B')


def test_a_conflict_below_the_action_threshold_is_not_sent_to_the_llm():
    # Couches fortes de signes opposes, conviction nette +0,10 : le LLM ne pourrait que repondre WATCH
    cs = [_c('technical', 'tactical', 0.9), _c('risk_regime', 'strategic', -0.8),
          _c('real_rates', 'structural', 0.5)]
    d = e.decide(e.conviction(cs), cs)
    assert (d['action'], d['path'], d['reason'], d['stratum']) == ('WATCH', 'algo', 'conflict_below_threshold', 'B')


def test_weak_signals_mean_silence():
    cs = [_c('technical', 'tactical', 0.1), _c('risk_regime', 'strategic', -0.1)]
    d = e.decide(e.conviction(cs), cs)
    assert (d['action'], d['path'], d['stratum']) == ('HOLD', 'algo', 'C')


def test_one_layer_is_not_enough():
    cs = [_c('risk_regime', 'strategic', 0.9)]
    assert e.decide(e.conviction(cs), cs)['reason'] == 'insufficient_layers'


def test_refutation_blocks_a_bet_with_a_strong_counter_argument():
    cs = [_c('technical', 'tactical', 0.9), _c('momentum', 'tactical', 0.9),
          _c('risk_regime', 'strategic', 0.8), _c('game_theory', 'strategic', 0.6),
          _c('real_rates', 'structural', 0.5), _c('logistics', 'structural', -0.9)]
    conv = e.conviction(cs)
    assert abs(conv['conviction']) >= e.V2_THRESHOLDS['act']
    d = e.decide(conv, cs)
    assert d['action'] == 'WATCH' and d['reason'] == 'refuted'
    assert d['counter']['key'] == 'logistics'


def test_positions_are_known_to_the_algorithm():
    bullish = [_c('technical', 'tactical', 0.6), _c('risk_regime', 'strategic', 0.7)]
    bearish = [_c('technical', 'tactical', -0.6), _c('risk_regime', 'strategic', -0.7)]
    assert e.decide(e.conviction(bullish), bullish, position_side=1)['reason'] == 'position_held'
    d = e.decide(e.conviction(bearish), bearish, position_side=1)
    assert (d['action'], d['reason']) == ('SELL', 'signal_reversal')


def test_size_scale_and_scenario_group():
    assert e.size_scale(0.30) == 0.5 and e.size_scale(1.0) == 1.0
    assert e.scenario_group('BRENT') in ('ormuz', 'red_sea', 'china_triple_leverage')
    assert e.scenario_group('AMAT') is None


# ── Risque v2 ───────────────────────────────────────────────────────────

class FakePM:
    def __init__(self, cash=100_000.0, total=100_000.0, positions=None):
        self.state = {'cash': cash, 'total_value': total, 'drawdown_pct': 0.0, 'circuit_breaker': False}
        self.positions = positions or []

    def get_state(self):
        return dict(self.state)

    def get_open_positions(self):
        return list(self.positions)


def test_size_by_risk_with_caps():
    rm = RiskManagerV2(FakePM())
    s = rm.size(100.0, 'medium', 1.0)          # stop 5 % : 500 € de risque → 10 000 €
    assert s['value'] == pytest.approx(min(100_000 * RISK_PER_TRADE / 0.05, 100_000 * MAX_POSITION_PCT))
    assert s['risk_per_unit'] == pytest.approx(5.0)
    fast = rm.size(100.0, 'fast', 1.0)          # stop 3 % → 16 667 €, plafonne a 10 %
    assert fast['value'] == pytest.approx(10_000.0)
    half = rm.size(100.0, 'slow', 0.30)         # stop 8 %, conviction au seuil : x0,5
    assert half['value'] == pytest.approx(100_000 * RISK_PER_TRADE * 0.5 / 0.08)


def test_exposure_limits():
    # Plafond total : 12 depuis O3 (decision de l'auteur du 11/11/2026, concentration.py ; avant : 8)
    positions = [{'asset_id': f'A{i}', 'position_value': 3000} for i in range(12)]
    ok, why = RiskManagerV2(FakePM(positions=positions)).can_open('GOLD')
    assert not ok and why == 'max_positions_12'
    invested = [{'asset_id': 'X', 'position_value': 100_000 * MAX_INVESTED_PCT}]
    assert RiskManagerV2(FakePM(positions=invested)).can_open('GOLD') == (False, 'max_invested')
    same_scenario = [{'asset_id': 'BRENT', 'position_value': 5000}, {'asset_id': 'WTI', 'position_value': 5000}]
    ok, why = RiskManagerV2(FakePM(positions=same_scenario)).can_open('NAT_GAS')
    assert not ok and why.startswith('scenario_limit')


def _trade(action='BUY', entry=100.0, risk=5.0, stop=None, layer='medium', days=0, horizon=None):
    return {'action': action, 'entry_price': entry, 'risk_per_unit': risk,
            'stop_price': stop if stop is not None else entry - (1 if action == 'BUY' else -1) * risk,
            'layer': layer, 'horizon_days': horizon,
            'opened_at': datetime.now(timezone.utc) - timedelta(days=days)}


def test_exits_stop_reversal_and_trailing():
    rm = RiskManagerV2(FakePM())
    assert rm.review(_trade(), 94.0, 0.5) == {'close': 'stop_loss'}
    assert rm.review(_trade(), 101.0, -0.2) == {'close': 'signal_reversal'}
    trail = rm.review(_trade(), 106.0, 0.5)               # gain de 1,2 R : le stop suit a 101
    assert trail == {'stop_price': 101.0}
    assert rm.review(_trade(stop=101.0), 100.5, 0.5) == {'close': 'trailing_stop'}
    short = rm.review(_trade(action='SELL'), 94.0, -0.5)  # vente : gain de 1,2 R
    assert short == {'stop_price': 99.0}


def test_horizon_is_extended_while_the_signal_holds():
    rm = RiskManagerV2(FakePM())
    assert rm.review(_trade(days=8), 101.0, 0.4) == {'horizon_days': 14}
    assert rm.review(_trade(days=8), 101.0, 0.05) == {'close': 'horizon_expiry'}
    assert rm.review(_trade(days=15, horizon=14), 101.0, 0.6) == {'close': 'horizon_expiry'}


# ── Arbitre LLM ─────────────────────────────────────────────────────────

# Conviction nette +0,33 (au-dela du seuil d'action), contestee par la couche strategique
CONV = {'conviction': 0.33, 'layers': {'tactical': 0.9, 'strategic': -0.3, 'structural': 0.6}}


def test_parse_and_validate_llm_answers():
    text = 'Analyse...\n```json\n{"action": "buy", "confidence": 72, "dominant_layer": "tactical", ' \
           '"rationale": "La technique domine a 5 jours.", "counter_argument": "Regime de risque."}\n```'
    rec, why = arbiter_v2.validate(arbiter_v2.parse_response(text), CONV)
    assert why is None and rec['action'] == 'BUY' and rec['confidence'] == 0.72


@pytest.mark.parametrize('rec,reason', [
    (None, 'json_absent'),
    ({'action': 'MAYBE', 'confidence': 0.5, 'rationale': 'x'}, 'action_invalide'),
    ({'action': 'BUY', 'confidence': 'haut', 'rationale': 'x'}, 'confiance_invalide'),
    ({'action': 'BUY', 'confidence': 0.6, 'rationale': ''}, 'justification_absente'),
    ({'action': 'BUY', 'confidence': 0.6, 'rationale': 'x', 'dominant_layer': 'strategic'},
     'couche_dominante_incoherente'),
    ({'action': 'SELL', 'confidence': 0.6, 'rationale': 'x', 'dominant_layer': 'tactical'},
     'couche_dominante_incoherente'),
])
def test_invalid_llm_answers_are_rejected(rec, reason):
    assert arbiter_v2.validate(rec, CONV) == (None, reason)


def test_a_bet_needs_a_supporting_layer():
    flat = {'layers': {'tactical': 0.1, 'strategic': -0.1, 'structural': None}}
    rec = {'action': 'SELL', 'confidence': 0.7, 'rationale': 'x'}
    assert arbiter_v2.validate(rec, flat) == (None, 'aucune_couche_ne_soutient_le_pari')
    assert arbiter_v2.validate(dict(rec, action='WATCH'), flat)[0]['action'] == 'WATCH'


def test_the_only_admissible_bet_follows_the_net_conviction_beyond_the_threshold():
    assert arbiter_v2.allowed_bet({'conviction': 0.33}) == 'BUY'
    assert arbiter_v2.allowed_bet({'conviction': -0.30}) == 'SELL'
    assert arbiter_v2.allowed_bet({'conviction': 0.29}) is None
    assert arbiter_v2.allowed_bet({'layers': {}}) is None


def test_a_bet_against_or_below_the_conviction_is_rejected():
    # Cas de la premiere semaine : ETH achete a -0,154 (referme dans la minute), CORN a +0,085
    eth = {'conviction': -0.154, 'layers': {'tactical': 0.45, 'strategic': -0.5, 'structural': -0.1}}
    corn = {'conviction': 0.085, 'layers': {'tactical': 0.5, 'strategic': -0.3, 'structural': 0.2}}
    buy = {'action': 'BUY', 'confidence': 0.7, 'dominant_layer': 'tactical', 'rationale': 'x'}
    assert arbiter_v2.validate(buy, eth) == (None, 'pari_contraire_a_la_conviction')
    assert arbiter_v2.validate(buy, corn) == (None, 'conviction_sous_le_seuil')
    assert arbiter_v2.validate(dict(buy, action='SELL', dominant_layer='strategic'), CONV) == \
        (None, 'pari_contraire_a_la_conviction')
    for action in ('WATCH', 'HOLD'):                  # s'abstenir reste toujours possible
        assert arbiter_v2.validate(dict(buy, action=action), eth)[0]['action'] == action


def test_the_prompt_states_the_admissible_bet():
    strong = {'conviction': dict(CONV, intensity=0.6),
              'contributions': [_c('technical', 'tactical', 0.9), _c('risk_regime', 'strategic', -0.3)]}
    assert '- BUY (sens de la conviction nette) ou WATCH' in arbiter_v2.build_prompt('GOLD', 'Or', strong, None, [])
    weak = {'conviction': {'conviction': -0.1, 'intensity': 0.5, 'layers': CONV['layers']},
            'contributions': strong['contributions']}
    assert 'aucun : conviction sous le seuil' in arbiter_v2.build_prompt('GOLD', 'Or', weak, None, [], compact=True)


class FakeLLM:
    def __init__(self, remote_text=None, local_text=None, local_up=True):
        self.remote_text, self.local_text, self.local_up = remote_text, local_text, local_up
        self.calls = []

    def _get_remote(self):
        if self.remote_text is None:
            return None
        outer = self

        class R:
            def generate_structured(self, system_prompt, user_prompt, report_type):
                outer.calls.append(('remote', user_prompt))
                return {'success': True, 'text': outer.remote_text, 'model': 'remote-model'}
        return R()

    def _is_local_up(self):
        return self.local_up

    def _try_local_structured(self, system, user, kind, _):
        self.calls.append(('local', user))
        return {'success': True, 'text': self.local_text, 'model': 'local-model'}


EVAL = {'conviction': dict(CONV, conviction=0.05, intensity=0.4),
        'contributions': [_c('technical', 'tactical', 0.6), _c('risk_regime', 'strategic', -0.5)]}
GOOD = '```json\n{"action": "WATCH", "confidence": 0.6, "dominant_layer": "none", "rationale": "Equilibre."}\n```'
BAD = 'HOLD'


def test_remote_first_then_local_last_resort():
    llm = FakeLLM(remote_text=BAD, local_text=GOOD)
    out = arbiter_v2.arbitrate(llm, 'GOLD', 'Or', EVAL, None, remote_allowed=True, precedents=[])
    assert out['provider'] == 'local' and out['rejections'] == ['remote:json_absent']
    assert [c[0] for c in llm.calls] == ['remote', 'local']


def test_prompt_contains_evidence_but_no_position():
    llm = FakeLLM(remote_text=GOOD)
    arbiter_v2.arbitrate(llm, 'GOLD', 'Or', EVAL, {'decision_framework': {}}, remote_allowed=True,
                         precedents=[{'title': 'Crise 2019', 'excerpt': 'x', 'date': '2019'}])
    prompt = llm.calls[0][1]
    assert 'CONVICTION' in prompt and 'Crise 2019' in prompt
    assert 'position' not in prompt.lower()


def test_no_valid_answer_keeps_the_decision_prudent():
    out = arbiter_v2.arbitrate(FakeLLM(remote_text=BAD, local_text=BAD), 'GOLD', 'Or', EVAL, None,
                               remote_allowed=True, precedents=[])
    assert out['recommendation'] is None and len(out['rejections']) == 2


def test_the_v2_dossier_shows_omega_rendezvous_without_a_direction():
    """Rendez-vous datés des actes de l'UE (décision C de l'auteur, 25/10/2026) : visibles dans le dossier du v2 comme
    dans celui du v1 (decision_framework.omega_direction), sans direction."""
    strong = {'conviction': dict(CONV, intensity=0.6), 'contributions': [_c('technical', 'tactical', 0.9)]}
    rdv = [{'date': '2026-12-31', 'act': '2026/1455', 'article': '3', 'role': 'point de contrôle', 'text': 'acier'}]
    dossier = {'decision_framework': {'omega_direction': {'available': True, 'direction': None, 'rendezvous': rdv}}}
    prompt = arbiter_v2.build_prompt('CF', 'CF Industries', strong, dossier, [])
    assert '"omega_rendezvous": [{"date": "2026-12-31"' in prompt
