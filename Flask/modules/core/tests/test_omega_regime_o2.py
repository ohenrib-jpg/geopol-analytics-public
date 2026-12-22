"""
O2 — modulation d'OMEGA par le régime de marché (audit des données du 16/10/2026, addendum ; décision du 17/10/2026).

OMEGA module ses seuils de sévérité et son verdict selon le régime (risk-off : vigilance accrue sur les métriques de
risque, seuils relevés sur les actifs refuges). Il attendait « risk-off » / « risk-on » / « transition » ; le détecteur
publie EXPANSION / EUPHORIA / STRESS / CRISIS / RECOVERY / UNKNOWN : la modulation n'a jamais joué. Ces tests
échouaient sur l'ancien code. Le faux Redis prouve la logique, pas les données réelles du serveur.
"""

from datetime import datetime, timedelta

import pytest

import Flask.utils.redis_cache as rcache
from Flask.lib import omega_engine


def _regime_payload(regime, hours_ago=1.0):
    ts = (datetime.utcnow() - timedelta(hours=hours_ago)).isoformat()
    return {'success': True, 'regime': regime, 'composite_score': 60.0, 'timestamp': ts}


@pytest.fixture
def regime(monkeypatch):
    def set_regime(payload):
        monkeypatch.setattr(rcache, 'redis_get',
                            lambda key: payload if key == 'economic:market_regime:signals' else None)
    monkeypatch.setattr(omega_engine, '_get_zscore_context', lambda: {})
    monkeypatch.setattr(omega_engine, '_get_correlation_context', lambda: {})
    monkeypatch.setattr(omega_engine, 'get_adaptive_threshold',
                        lambda key, kind='numeric': {'vix': 5.0, 'gold': 2.0}.get(key, 1000.0))
    return set_regime


@pytest.mark.parametrize('detector, omega', [('STRESS', 'risk-off'), ('CRISIS', 'risk-off'),
                                             ('EXPANSION', 'risk-on'), ('EUPHORIA', 'risk-on'),
                                             ('RECOVERY', 'transition')])
def test_the_detector_regimes_reach_omega_under_the_names_it_modulates(regime, detector, omega):
    regime(_regime_payload(detector))
    out = omega_engine._get_market_regime()
    assert out['regime'] == omega and out['detector_regime'] == detector       # avant : nom du détecteur, ignoré


@pytest.mark.parametrize('payload', [_regime_payload('UNKNOWN'), _regime_payload('STRESS', hours_ago=10),
                                     {'success': True, 'regime': 'STRESS', 'composite_score': 60.0}])
def test_an_unknown_stale_or_undated_regime_does_not_modulate(regime, payload):
    regime(payload)
    assert omega_engine._get_market_regime()['regime'] == 'unknown'


def _severity(result, key):
    return next(c.severity for c in result.changes if c.key == key)


def test_risk_off_lowers_the_threshold_of_risk_metrics_and_raises_that_of_havens(regime):
    current, previous = {'vix': 20.8, 'gold': 2050.0}, {'vix': 20.0, 'gold': 2000.0}   # VIX +4 %, or +2,5 %
    regime(_regime_payload('EXPANSION', hours_ago=30))                                   # périmé : aucun effet
    neutral = omega_engine.OmegaEngine().compute(current, previous)
    assert _severity(neutral, 'vix') == 'stable' and _severity(neutral, 'gold') == 'moderate'
    regime(_regime_payload('STRESS'))
    stressed = omega_engine.OmegaEngine().compute(current, previous)
    assert _severity(stressed, 'vix') == 'moderate'                            # seuil 5 × 0,7 = 3,5 % (avant : stable)
    assert _severity(stressed, 'gold') == 'stable'                             # seuil 2 × 1,4 = 2,8 %
    assert stressed.to_dict()['regime_modulation'] == {'detector_regime': 'STRESS', 'applied': 'risk-off'}


def test_risk_off_turns_two_high_signals_into_a_high_verdict(regime):
    regime(_regime_payload('CRISIS'))
    assert omega_engine.compute_risk_level(0, 2, 'STABLE') == 'HIGH'           # avant : ELEVATED
    regime(_regime_payload('EXPANSION'))
    assert omega_engine.compute_risk_level(0, 2, 'STABLE') == 'ELEVATED'
