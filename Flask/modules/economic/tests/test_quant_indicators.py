"""
Calculs des sous-modules du Quant-Lab : chaque test reproduit un défaut corrigé
(valeur réelle à 0 traitée comme absente, clés de paires dans le désordre,
composantes manquantes comptées comme « calmes », bases d'indices mélangées...).
"""

from datetime import date, timedelta

import pytest

from Flask.modules.economic.carry_trade_interpreter import CarryTradeInterpreter
from Flask.modules.economic.cascade_interpreter import CascadeInterpreter
from Flask.modules.economic.correlation_interpreter import CorrelationInterpreter, pair_rho
from Flask.modules.economic.logistics_stress_index import LogisticsStressIndex
from Flask.modules.economic.real_cost_index import (RealCostIndex, jsonstat_values,
                                                    record_price, yoy_index)
from Flask.modules.economic.regime_detector import MarketRegimeDetector


# ── Carry Trade ─────────────────────────────────────────────────────────────

def test_zero_policy_rate_is_a_real_value():
    """BNS à 0 % : le taux de secours ne doit pas le remplacer."""
    carry = CarryTradeInterpreter()
    data = {'fed_rate': 3.6, 'boj_rate': 0.75, 'snb_rate': 0.0}
    summary = {s['name']: s for s in carry.format_carry_summary(data)}
    assert summary['Taux SNB (CH)']['value'] == 0.0
    assert summary['Spread US-CH']['value'] == 3.6
    assert summary['Taux SNB (CH)']['source'] != 'valeur de secours'


def test_missing_rate_is_flagged_as_fallback():
    summary = {s['name']: s for s in CarryTradeInterpreter().format_carry_summary({'fed_rate': 3.6})}
    assert summary['Taux BOJ (JP)']['source'] == 'valeur de secours'
    assert summary['Taux Fed (US)']['source'] == 'FRED'


def test_curve_shift_compares_the_same_spread():
    """Ancien défaut : 10Y-2Y actuel comparé au 10Y-3M passé (écart permanent)."""
    carry = CarryTradeInterpreter()
    data = {'curve_10y_3m': 0.40, 'curve_10y_3m_5d_ago': 0.38,
            'us_10y': 4.2, 'us_2y': 3.5}
    assert not [s for s in carry.interpret(data) if s['signal'] == 'YIELD_CURVE_CARRY_SHIFT']
    cpi = carry.compute_carry_pressure_index(data)
    assert cpi['components']['yield_momentum']['score'] == pytest.approx(4.0)


def test_missing_market_data_does_not_look_calm():
    cpi = CarryTradeInterpreter().compute_carry_pressure_index({'fed_rate': 3.6, 'boj_rate': 0.75})
    comps = cpi['components']
    assert comps['forex_volatility']['score'] is None
    assert comps['cross_session']['score'] is None
    assert comps['vix_stress']['score'] is None
    assert comps['yield_momentum']['score'] is None
    # Seul le différentiel de taux est mesuré : le score est le sien
    assert cpi['score'] == comps['rate_differential']['score']


# ── Crisis Cascade ──────────────────────────────────────────────────────────

def test_cascade_without_vix_does_not_crash():
    """`c > 30` sur une composante None levait TypeError : le cache n'était plus mis à jour."""
    cci = CascadeInterpreter().compute_cascade_index({'carry_cpi': 70, 'carry_signal_count': 3})
    assert cci['components']['vix_regime']['score'] is None
    assert cci['components']['etf_stress']['score'] is None
    assert cci['active_vectors'] == 1
    assert cci['score'] == pytest.approx(90.0)


def test_cascade_leverage_beta_close_to_factor_is_normal():
    data = {'leveraged_ratios': {'TQQQ': {'actual': 2.97, 'theoretical': 3.0}}}
    signals = CascadeInterpreter().interpret(data)
    assert not [s for s in signals if 'LEVERAGE' in s['signal']]


# ── Corrélations ────────────────────────────────────────────────────────────

def test_pair_lookup_ignores_key_order():
    matrix = {('TLT', 'SPY'): 0.45}
    assert pair_rho(matrix, 'SPY', 'TLT') == 0.45
    assert pair_rho(matrix, 'SPY', 'GLD') is None


def test_sell_everything_detected_whatever_the_key_order():
    data = {
        'corr_matrix_21d': {('TLT', 'SPY'): 0.55},
        'returns_5d': {'SPY': -2.0, 'TLT': -1.5},
        'agro_returns_5d': {},
        'anomalies': [],
    }
    signals = CorrelationInterpreter().interpret(data)
    assert any(s['signal'] == 'SELL_EVERYTHING_CORR' for s in signals)


def test_regime_uses_reversed_pairs():
    matrix = {('TLT', 'SPY'): -0.7, ('DX-Y.NYB', 'GLD'): -0.7}
    regime = CorrelationInterpreter().detect_regime(matrix, {'SPY': -1.5, 'GLD': 1.0})
    assert regime['risk_off_score'] == 5
    assert regime['regime'] == 'RISK-OFF'


# ── Régime de marché ────────────────────────────────────────────────────────

def test_regime_indices_average_only_available_inputs():
    detector = MarketRegimeDetector()
    score, _ = detector._score_indices({'cci_score': 80})
    assert score == pytest.approx(80.0)


def test_regime_missing_fear_greed_is_excluded():
    result = MarketRegimeDetector().detect({'vix': 18, 'cpi_score': 30, 'cci_score': 30,
                                            'corr_regime_score': 30})
    assert result['components']['fear_greed']['score'] is None


# ── Logistics Stress Index ──────────────────────────────────────────────────

def test_lsi_missing_components_are_excluded_not_zero():
    data = {'fx': {'USDCNY': {'current': 7.2, 'avg_1y': 7.2, 'avg_30d': 7.2, 'volatility_30d': 25}}}
    result = LogisticsStressIndex().detect(data)
    assert result['components']['fx_volatility'] == 100.0
    assert result['components']['bdi_anomaly'] is None
    assert result['score'] == 100.0          # seule composante mesurée
    assert result['confidence'] == 10        # 1 composante sur 10 (les ports depuis Q26, protocols/lsi_ports.md § 6)
    assert 'rss_maritime' in result['weights']


def test_lsi_energy_corridor_reads_vulnerability_directly():
    """ESI : plus haut = plus vulnérable. L'ancien code inversait (100 - ESI)."""
    lsi = LogisticsStressIndex()
    score, signals = lsi._score_energy_corridor({'DE': {'score': 70}, 'JP': {'score': 80},
                                                 'RU': {'score': 10}})
    assert score == pytest.approx(75.0)
    assert signals and 'DE' in signals[0]['detail']
    assert lsi._score_energy_corridor({'RU': {'score': 10}})[0] is None


# ── Indice du Coût Réel ─────────────────────────────────────────────────────

def test_yoy_from_price_history():
    today = date(2026, 10, 1)
    history = record_price([], 1.60, today - timedelta(days=366))
    history = record_price(history, 1.70, today - timedelta(days=200))
    assert yoy_index(history, 1.76, today) == pytest.approx(110.0)
    # Pas de relevé vieux d'un an : pas de glissement
    assert yoy_index(history[1:], 1.76, today) is None


def test_record_price_replaces_today_and_prunes_old():
    today = date(2026, 10, 1)
    history = [{'date': '2025-01-01', 'value': 1.0}, {'date': today.isoformat(), 'value': 2.0}]
    history = record_price(history, 3.0, today)
    assert history == [{'date': today.isoformat(), 'value': 3.0}]


def test_jsonstat_decoding_handles_extra_dimensions():
    """Plusieurs unités (bases) dans la réponse : l'index plat dépend de toutes les dimensions."""
    js = {
        'id': ['freq', 'unit', 'coicop', 'geo', 'time'],
        'size': [1, 2, 2, 1, 2],
        'dimension': {
            'freq': {'category': {'index': {'M': 0}}},
            'unit': {'category': {'index': {'I15': 0, 'I25': 1}}},
            'coicop': {'category': {'index': {'CP00': 0, 'CP01': 1}}},
            'geo': {'category': {'index': {'FR': 0}}},
            'time': {'category': {'index': {'2025-08': 0, '2026-08': 1}}},
        },
        'value': {'0': 120.0, '1': 122.4, '2': 130.0, '3': 133.9,
                  '4': 99.0, '5': 101.0, '6': 98.0, '7': 101.0},
    }
    cells = jsonstat_values(js, {'geo': 'FR'})
    assert cells[('M', 'I15', 'CP01', 'FR', '2026-08')] == 133.9
    assert cells[('M', 'I25', 'CP00', 'FR', '2025-08')] == 99.0
    assert len(cells) == 8


def test_icr_uses_fao_annual_change_not_its_level():
    data = {'fao_index': {'success': True, 'indices': {'composite': 128.0},
                          'yoy_changes': {'composite': 3.0}},
            'eurostat_hicp': {'food': 102.0}, 'official_cpi': 101.5}
    result = RealCostIndex().detect(data, 'FR')
    assert result['components']['food']['index'] == pytest.approx(102.5)


def test_icr_missing_components_are_not_counted_as_stable():
    data = {'eurostat_hicp': {'housing': 104.0, 'CP00': 102.0}, 'official_cpi': 102.0}
    result = RealCostIndex().detect(data, 'FR')
    assert result['icr_index'] == 104.0
    assert result['components']['health']['index'] is None
    assert result['components_available'] == 1
    # Une seule composante : pas d'écart publié avec l'IPC
    assert result['divergence'] is None
    assert not [s for s in result['signals'] if s['type'].startswith('ICR_DIVERGENCE')]


def test_icr_divergence_with_enough_components():
    hicp = {'housing': 104.0, 'food': 103.0, 'energy': 101.0, 'transport': 102.0, 'CP00': 102.0}
    result = RealCostIndex().detect({'eurostat_hicp': hicp, 'official_cpi': 102.0}, 'FR')
    assert result['components_available'] == 4
    assert result['divergence'] == pytest.approx(round(result['icr_index'] - 102.0, 1))


def test_icr_profiles_skip_missing_components():
    icr = RealCostIndex()
    prof = icr.detect_profile({'housing': 104.0, 'food': None}, 'global', 'FR', official_cpi=None)
    assert prof['icr_index'] == 104.0
    assert prof['divergence'] is None
    assert prof['components']['food']['index'] is None


def test_an_icr_without_any_measured_component_is_absent_not_100():
    # Constaté sur le serveur le 17/10/2026 : FR et DE publiaient 100,0 avec 0 composante, lu « Stable » et changé en
    # tension 20 par les deux moteurs du Trade-Bot (REGLES_DU_PROJET.md : une donnée absente reste absente).
    icr = RealCostIndex()
    result = icr.detect({}, 'FR')
    assert result['components_available'] == 0
    assert result['icr_index'] is None and result['level'] == 'INDISPONIBLE'      # avant : 100,0 « STABLE »
    prof = icr.detect_profile({'housing': None, 'food': None}, 'global', 'FR', official_cpi=None)
    assert prof['icr_index'] is None and prof['level'] == 'INDISPONIBLE'          # avant : 100,0


# ── Divergence obligations / actions ────────────────────────────────────────

def test_bed_reads_correlation_and_concentration_caches():
    from Flask.modules.economic.bond_equity_divergence import cached_quant_inputs
    caches = {
        'economic:correlations:signals': {'corr_matrix_21d': {'TLT|SPY': 0.35},
                                          'corr_matrix_90d': {'TLT|SPY': -0.2}},
        'economic:concentration:signals': {'concentration_score': {'score': 64.0}},
    }
    inputs = cached_quant_inputs(caches.get)
    assert inputs == {'spy_tlt_corr': 0.35, 'spy_tlt_corr_90d': -0.2, 'hhi_score': 64.0}
    assert cached_quant_inputs({}.get) == {}
