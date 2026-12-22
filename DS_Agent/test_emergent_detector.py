"""
Tests unitaires pour emergent_detector.py — DS_Agent / EMMA Intelligence Platform

Teste les 3 détecteurs de patterns émergents:
- Combinaison inattendue (SDR + thermal + zone obscure)
- Accélération soudaine (dérivée seconde)
- Corrélation inverse (prix matières vs articles)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
import numpy as np
from emergent_detector import EmergentDetector, EmergentAlert

logging.basicConfig(level=logging.WARNING)

# ============== FIXTURES & MOCK DATA ==============

def mock_omega_sdr_thermal():
    """Omega data avec SDR et thermal en hausse."""
    return {
        'sdr_online': 28,
        'sdr_prev': 24,
        'hot_topics': ['Ukraine', 'Lithium']
    }

def mock_indicators_thermal_acceleration():
    """Indicators avec série thermique accélérante."""
    return {
        'geopolitical': {
            'thermal_anomalies': {
                'total': 8420,
                'change_24h': 35,
                'zones': ['Zone C', 'Zone D']
            },
            'thermal_24h_series': [100, 105, 108, 115, 130, 160, 210]  # accélération forte
        }
    }

def mock_indicators_no_acceleration():
    """Indicators avec série thermique stable."""
    return {
        'geopolitical': {
            'thermal_anomalies': {
                'total': 1000,
                'change_24h': 5,
                'zones': ['Zone A']
            },
            'thermal_24h_series': [100, 102, 101, 103, 104, 105, 106]  # stable
        }
    }

def mock_rag_articles():
    """Articles RAG génériques."""
    return [
        {'text': 'Fighting continues in Ukraine...'},
        {'text': 'Lithium prices surge in global markets...'},
        {'text': 'Syria conflict update: ceasefire violated...'}
    ]

def mock_commodities_indicators():
    """Indicateurs économiques avec commodities pour test inverse correlation."""
    return {
        'economic': {
            'commodities': [
                {'name': 'Lithium', 'change_percent': 25},
                {'name': 'Cobalt', 'change_percent': 5}
            ]
        }
    }

# ============== TESTS ==============

def test_detector_initialization():
    """Test de l'initialisation du détecteur."""
    detector = EmergentDetector()
    assert detector.thresholds['combination'] == 0.7
    assert detector.thresholds['acceleration'] == 50.0
    assert detector.thresholds['inverse_corr'] == 0.6
    assert detector.min_confidence == 0.6
    print("[OK] Initialisation EmergentDetector")

def test_combination_pattern_sdr_thermal():
    """
    Test: SDR online +10% + thermal +30% + zones non couvertes par RAG
    Doit générer une alerte CRITICAL/WARNING de catégorie 'combination'.
    """
    omega = mock_omega_sdr_thermal()
    indicators = mock_indicators_thermal_acceleration()
    rag = mock_rag_articles()  # zones=Ukraine, Lithium, Syria -> pas Zone C/D
    cross = []

    detector = EmergentDetector()
    alerts = detector.detect(omega, indicators, rag, cross)

    # Vérifier qu'au moins une alerte de type combination
    combo_alerts = [a for a in alerts if a.category == 'combination']
    assert len(combo_alerts) >= 1, "Expected at least 1 combination alert"

    alert = combo_alerts[0]
    assert alert.level in ('WARNING', 'CRITICAL'), f"Level should be WARNING or CRITICAL, got {alert.level}"
    assert 'SDR' in alert.title
    assert 'thermal' in alert.title.lower()
    assert 'sdr_online' in alert.evidence
    assert 'thermal_change_pct' in alert.evidence
    assert 'uncovered_zones' in alert.evidence
    assert alert.metadata['risk_score'] >= 0.7
    print(f"[OK] Combination pattern detected: {alert.title} ({alert.level}, score={alert.metadata['risk_score']})")

def test_combination_pattern_no_rag_coverage():
    """
    Test: Si RAG couvre toutes les zones thermiques, pas d'alerte combinaison.
    Note: Les zones thermiques sont ['Zone C', 'Zone D'] mais _extract_zones_from_rag
    ne reconnaît que des zones spécifiques (ukraine, russia, syria, etc.).
    Donc pour que le test passe, il faut que les zones thermiques soient des zones
    que la liste zone_keywords reconnaît.
    """
    omega = mock_omega_sdr_thermal()
    indicators = mock_indicators_thermal_acceleration()
    # Modifier les zones thermiques pour correspondre aux zones reconnues
    indicators['geopolitical']['thermal_anomalies']['zones'] = ['ukraine', 'syria']
    # RAG qui mentionne Ukraine et Syria -> couvre toutes les zones
    rag = [
        {'text': 'Fighting in Ukraine continues...'},
        {'text': 'Syria conflict update...'},
        {'text': 'Lithium prices...'}
    ]
    cross = []

    detector = EmergentDetector()
    alerts = detector.detect(omega, indicators, rag, cross)

    combo_alerts = [a for a in alerts if a.category == 'combination']
    assert len(combo_alerts) == 0, "Should not trigger combination when all thermal zones are covered by RAG"
    print("[OK] Pas de fausse alerte combinaison quand RAG couvre toutes les zones")

def test_sudden_acceleration_detected():
    """
    Test: Série thermique avec accélération forte (accélération de la croissance).
    Doit détecter une alerte 'acceleration'.

    Note: Pour la série [100, 105, 108, 115, 130, 160, 210],
    second_diff = [ -2, 4, 8, 15, 20 ]
    La dernière accélération est 20.
    Si threshold=20, ça devrait passer.
    Si threshold=30, ça ne passe pas.
    """
    omega = {}
    indicators = mock_indicators_thermal_acceleration()  # series=[100, 105, 108, 115, 130, 160, 210]
    rag = []
    cross = []

    detector = EmergentDetector(acceleration_threshold=20.0)  # seuil 20 pour correspondre à la série
    alerts = detector.detect(omega, indicators, rag, cross)

    accel_alerts = [a for a in alerts if a.category == 'acceleration']
    assert len(accel_alerts) >= 1, f"Expected at least 1 acceleration alert, got {len(accel_alerts)}"

    alert = accel_alerts[0]
    assert alert.level in ('WARNING', 'CRITICAL')
    assert 'accélération' in alert.title.lower()
    assert 'thermal_series' in alert.evidence
    assert 'last_acceleration' in alert.evidence
    print(f"[OK] Acceleration detected: {alert.title} (score={alert.metadata['risk_score']})")

def test_sudden_acceleration_stable_series():
    """
    Test: Série stable ne doit pas déclencher d'alerte acceleration.
    """
    omega = {}
    indicators = mock_indicators_no_acceleration()  # series stable
    rag = []
    cross = []

    detector = EmergentDetector(acceleration_threshold=30.0)
    alerts = detector.detect(omega, indicators, rag, cross)

    accel_alerts = [a for a in alerts if a.category == 'acceleration']
    assert len(accel_alerts) == 0, "Should not trigger acceleration on stable series"
    print("[OK] Pas d'alerte acceleration sur série stable")

def test_inverse_correlation_price_up_articles_down():
    """
    Test: Prix Lithium +25% mais seulement 1 article -> corrélation inverse.
    Doit détecter une alerte 'inverse_corr'.
    """
    omega = {}
    indicators = mock_commodities_indicators()  # Lithium +25%
    rag = []  # 0 articles sur Lithium -> articles_count = 0
    cross = []

    detector = EmergentDetector(inverse_corr_threshold=0.5)
    alerts = detector.detect(omega, indicators, rag, cross)

    inv_alerts = [a for a in alerts if a.category == 'inverse_corr']
    assert len(inv_alerts) >= 1, "Expected at least 1 inverse correlation alert"

    alert = inv_alerts[0]
    assert alert.level in ('INFO', 'WARNING', 'CRITICAL')
    assert 'lithium' in alert.title.lower()
    # Éviter les caractères Unicode dans les asserts pour compatibilité console
    assert 'prix' in alert.description.lower() or 'price' in alert.description.lower()
    assert alert.evidence['price_change_pct'] == 25
    assert alert.evidence['articles_count'] == 0
    print(f"[OK] Inverse correlation detected: {alert.title} (score={alert.metadata['risk_score']})")

def test_inverse_correlation_normal():
    """
    Test: Prix Lithium +25% et 10 articles -> pas d'alerte inverse correlation.
    """
    omega = {}
    indicators = mock_commodities_indicators()
    # RAG avec 10 articles sur Lithium
    rag = [{'text': 'Lithium ' * 10}] * 10
    cross = []

    detector = EmergentDetector(inverse_corr_threshold=0.6)
    alerts = detector.detect(omega, indicators, rag, cross)

    inv_alerts = [a for a in alerts if a.category == 'inverse_corr']
    assert len(inv_alerts) == 0, "Should not trigger inverse correlation when sufficient articles"
    print("[OK] Pas d'alerte inverse corr avec articles suffisants")

def test_min_confidence_filter():
    """
    Test: Les alertes avec risk_score < min_confidence doivent être filtrées.
    """
    omega = mock_omega_sdr_thermal()
    indicators = mock_indicators_thermal_acceleration()
    rag = []  # pas d'articles -> pas de combo
    cross = []

    detector = EmergentDetector(min_confidence=0.8)  # seuil haut
    alerts = detector.detect(omega, indicators, rag, cross)

    for alert in alerts:
        score = alert.metadata.get('risk_score', 0)
        assert score >= 0.8, f"Alert {alert.title} has score {score} < 0.8, should be filtered"
    print(f"[OK] Filtrage confiance min_confidence=0.8: {len(alerts)} alertes restantes")

def test_alert_serialization():
    """Test de la méthode to_dict() de EmergentAlert."""
    alert = EmergentAlert(
        level='WARNING',
        category='combination',
        title='Test',
        description='Test desc',
        sources=['omega', 'indicators'],
        evidence={'test': 123},
        timestamp=1234567890.0,
        metadata={'risk_score': 0.75}
    )
    d = alert.to_dict()
    assert d['level'] == 'WARNING'
    assert d['category'] == 'combination'
    assert d['timestamp'] == 1234567890.0
    assert d['metadata']['risk_score'] == 0.75
    print("[OK] EmergentAlert serialization")

def test_detector_config_override():
    """Test que les seuils peuvent être overridés via config."""
    config = {
        'thresholds': {
            'combination': 0.8,
            'acceleration': 60.0,
            'inverse_corr': 0.7
        },
        'min_confidence': 0.7,
        'history_window': 48
    }
    detector = EmergentDetector(config=config)
    assert detector.thresholds['combination'] == 0.8
    assert detector.thresholds['acceleration'] == 60.0
    assert detector.thresholds['inverse_corr'] == 0.7
    assert detector.min_confidence == 0.7
    assert detector.history_window == 48
    print("[OK] Config override works")

# ============== RUN ALL TESTS ==============

def run_all_tests():
    """Exécute tous les tests unitaires."""
    tests = [
        test_detector_initialization,
        test_combination_pattern_sdr_thermal,
        test_combination_pattern_no_rag_coverage,
        test_sudden_acceleration_detected,
        test_sudden_acceleration_stable_series,
        test_inverse_correlation_price_up_articles_down,
        test_inverse_correlation_normal,
        test_min_confidence_filter,
        test_alert_serialization,
        test_detector_config_override,
    ]

    passed = 0
    failed = 0

    print("\n=== TESTS UNITAIRES EMERGENT_DETECTOR ===\n")
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            failed += 1
            print(f"[FAIL] {test.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"[ERROR] {test.__name__}: {e}")

    print(f"\n=== Résumé: {passed} passés, {failed} échecs ===\n")
    return failed == 0

if __name__ == '__main__':
    success = run_all_tests()
    sys.exit(0 if success else 1)
