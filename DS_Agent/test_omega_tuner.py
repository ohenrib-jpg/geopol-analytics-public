#!/usr/bin/env python3
"""
Test unitaire pour omega_tuner.py — Phase 5 DS_Agent Learning Loop
Teste l'ajustement progressif des seuils Omega basé sur des feedbacks simulés.
"""

import json
import logging
import tempfile
import os
from pathlib import Path
import sys

# Ajouter le répertoire courant au path pour importer les modules locaux
sys.path.insert(0, str(Path(__file__).parent))

from omega_tuner import OmegaTuner

logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)


def create_mock_feedback_report():
    """Crée un rapport de feedback simulé pour tester l'ajustement des seuils."""

    # Simuler des False Positives (alertes DS_Agent sans signal Omega)
    fp_list = [
        {
            'alert': {
                'id': 1,
                'title': 'Volatility spike in VIX detected',
                'category': 'financial',
                'severity': 'WARNING',
                'created_at': '2026-03-20T10:00:00Z'
            },
            'reason': 'No matching Omega signal in time window',
            'candidate_count': 0
        },
        {
            'alert': {
                'id': 2,
                'title': 'Conflict events increasing in Ukraine',
                'category': 'conflict',
                'severity': 'CRITICAL',
                'created_at': '2026-03-20T11:30:00Z'
            },
            'reason': 'No matching Omega signal in time window',
            'candidate_count': 1
        },
        {
            'alert': {
                'id': 3,
                'title': 'Thermal anomalies detected in Middle East',
                'category': 'thermal',
                'severity': 'WARNING',
                'created_at': '2026-03-20T12:15:00Z'
            },
            'reason': 'No matching Omega signal in time window',
            'candidate_count': 0
        }
    ]

    # Simuler des False Negatives (signaux Omega sans alerte DS_Agent)
    fn_list = [
        {
            'signal': {
                'metric_key': 'vix',
                'metric_label': 'VIX',
                'change_pct': 6.2,
                'level': 'high',
                'threshold': 5.0,
                'timestamp': '2026-03-20T09:45:00Z'
            },
            'reason': 'No DS_Agent alert in time window'
        },
        {
            'signal': {
                'metric_key': 'conflict_events',
                'metric_label': 'Conflict Events',
                'change_pct': 120.0,  # augmentation de 120%
                'level': 'critical',
                'threshold': 5,
                'timestamp': '2026-03-20T11:00:00Z'
            },
            'reason': 'No DS_Agent alert in time window'
        },
        {
            'signal': {
                'metric_key': 'btc',
                'metric_label': 'Bitcoin',
                'change_pct': 8.5,
                'level': 'high',
                'threshold': 5.0,
                'timestamp': '2026-03-20T13:20:00Z'
            },
            'reason': 'No DS_Agent alert in time window'
        },
        {
            'signal': {
                'metric_key': 'sdr_online',
                'metric_label': 'SDR Receivers Online',
                'change_pct': 66.7,  # +66.7% (de 3 à 5)
                'level': 'high',
                'threshold': 3,
                'timestamp': '2026-03-20T14:10:00Z'
            },
            'reason': 'No DS_Agent alert in time window'
        }
    ]

    # True Positives (pour complétude)
    tp_list = [
        {
            'alert': {
                'id': 4,
                'title': 'Gold price surge detected',
                'category': 'commodities',
                'severity': 'INFO',
                'created_at': '2026-03-20T08:20:00Z'
            },
            'signal': {
                'metric_key': 'gold',
                'metric_label': 'Gold',
                'change_pct': 3.5,
                'level': 'high',
                'threshold': 2.0,
                'timestamp': '2026-03-20T08:15:00Z'
            },
            'time_diff': 5.0
        }
    ]

    report = {
        'analysis_period': {
            'start': '2026-03-20T00:00:00Z',
            'end': '2026-03-20T15:00:00Z',
            'duration_hours': 15
        },
        'data_summary': {
            'ds_agent_alerts': 4,  # 3 FP + 1 TP
            'omega_sweeps': 12,
            'omega_signals': 5     # 4 FN + 1 TP
        },
        'performance_metrics': {
            'true_positives': 1,
            'false_positives': 3,
            'false_negatives': 4,
            'precision': 0.25,
            'recall': 0.2,
            'f1_score': 0.222,
            'total_alerts': 4,
            'total_signals': 5
        },
        'metrics_by_category': {
            'financial': {'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0, 'true_positives': 0, 'false_positives': 1, 'false_negatives': 1},
            'conflict': {'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0, 'true_positives': 0, 'false_positives': 1, 'false_negatives': 1},
            'thermal': {'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0, 'true_positives': 0, 'false_positives': 1, 'false_negatives': 0},
            'commodities': {'precision': 1.0, 'recall': 1.0, 'f1_score': 1.0, 'true_positives': 1, 'false_positives': 0, 'false_negatives': 0},
            'crypto': {'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0, 'true_positives': 0, 'false_positives': 0, 'false_negatives': 1},
            'sdr': {'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0, 'true_positives': 0, 'false_positives': 0, 'false_negatives': 1}
        },
        'details': {
            'true_positives': tp_list,
            'false_positives': fp_list,
            'false_negatives': fn_list
        },
        'timestamp': '2026-03-20T15:00:00Z',
        'feedback_id': 'feedback_20260320_150000_test'
    }

    return report


def test_tuner_with_mock_data():
    """Test principal: charge les seuils, applique ajustement, vérifie les résultats."""

    # Créer un fichier temporaire pour les seuils
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        temp_path = f.name

    try:
        logger.info("=== Test OmegaTuner avec données mock ===")

        # 1. Initialiser le tuner avec le fichier temporaire
        tuner = OmegaTuner(thresholds_path=temp_path, flask_base_url='http://localhost:5000')

        # 2. Charger les seuils (va créer les defaults)
        thresholds = tuner.load_current_thresholds()
        logger.info("Seuils par défaut chargés (%d métriques)", len(thresholds))

        # Afficher quelques valeurs initiales
        initial_vix = thresholds.get('vix')
        initial_conflict = thresholds.get('conflict_events')
        initial_btc = thresholds.get('btc')
        initial_sdr = thresholds.get('sdr_online')
        logger.info("Valeurs initiales: VIX=%.1f, conflict_events=%d, btc=%.1f, sdr_online=%d",
                   initial_vix, initial_conflict, initial_btc, initial_sdr)

        # 3. Créer un rapport de feedback simulé
        feedback_report = create_mock_feedback_report()
        logger.info("Rapport mock créé: %d FP, %d FN",
                   len(feedback_report['details']['false_positives']),
                   len(feedback_report['details']['false_negatives']))

        # 4. Ajuster les seuils basé sur le feedback
        new_thresholds = tuner.adjust_thresholds(feedback_report)

        # 5. Vérifier les ajustements
        changes = {}
        for key, new_val in new_thresholds.items():
            old_val = thresholds.get(key)
            if old_val is not None and new_val != old_val:
                changes[key] = {'old': old_val, 'new': new_val}

        logger.info("=== Résultats de l'ajustement ===")
        logger.info("%d métriques ajustées sur %d", len(changes), len(thresholds))

        # Vérifications spécifiques
        expected_adjustments = {
            'vix': 'devrait augmenter (FP financial + FN vix)',
            'conflict_events': 'devrait diminuer (FN conflict_events)',
            'btc': 'devrait diminuer (FN btc)',
            'sdr_online': 'devrait diminuer (FN sdr_online)',
            'thermal_total': 'devrait augmenter (FP thermal)'
        }

        for metric, reason in expected_adjustments.items():
            if metric in changes:
                change = changes[metric]
                direction = "↑" if change['new'] > change['old'] else "↓"
                percent = abs(change['new'] - change['old']) / change['old'] * 100
                logger.info("  %s: %.2f → %.2f (%s %.1f%%) %s",
                           metric, change['old'], change['new'], direction, percent, reason)
            else:
                logger.info("  %s: NON ajusté (attendu: %s)", metric, reason)

        # 6. Vérifier que les ajustements respectent les bornes min/max
        for metric_key, info in tuner.OMEGA_METRICS.items():
            new_val = new_thresholds.get(metric_key)
            if new_val is not None:
                min_val = info['min']
                max_val = info['max']
                if new_val < min_val or new_val > max_val:
                    logger.error("  ERREUR: %s=%.2f hors bornes [%.2f, %.2f]",
                               metric_key, new_val, min_val, max_val)
                else:
                    logger.debug("  OK: %s dans bornes [%.2f, %.2f]",
                               metric_key, min_val, max_val)

        # 7. Sauvegarder les nouveaux seuils
        tuner.save_thresholds(new_thresholds)
        logger.info("Seuils sauvegardés dans %s", temp_path)

        # 8. Vérifier que le fichier a été créé et contient les données
        with open(temp_path, 'r', encoding='utf-8') as f:
            saved_data = json.load(f)

        if 'thresholds' in saved_data and 'adjustment_history' in saved_data:
            logger.info("Fichier JSON valide: %d seuils, %d entrées d'historique",
                       len(saved_data['thresholds']), len(saved_data['adjustment_history']))
        else:
            logger.error("Structure JSON invalide")

        # 9. Tester l'application via API (optionnel - peut échouer si l'endpoint ne persiste pas)
        logger.info("Test application via API...")
        try:
            success = tuner.apply_to_omega(new_thresholds)
            if success:
                logger.info("  ✓ Seuils appliqués via API (note: endpoint ne persiste pas encore)")
            else:
                logger.warning("  ⚠ Échec application via API (normal si endpoint TODO)")
        except Exception as e:
            logger.warning("  ⚠ Exception lors de l'application API: %s", e)

        # 10. Afficher le résumé
        tuner.print_summary()

        return len(changes) > 0  # Test réussi si au moins un ajustement

    finally:
        # Nettoyer le fichier temporaire
        if os.path.exists(temp_path):
            os.unlink(temp_path)
            logger.debug("Fichier temporaire supprimé: %s", temp_path)


def test_load_and_save():
    """Test de chargement et sauvegarde basique."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        temp_path = f.name

    try:
        logger.info("=== Test load/save ===")

        tuner = OmegaTuner(thresholds_path=temp_path)

        # Test 1: Chargement avec fichier inexistant (doit créer defaults)
        thresholds = tuner.load_current_thresholds(auto_save=True)
        assert len(thresholds) == len(tuner.OMEGA_METRICS), "Nombre incorrect de seuils"
        logger.info("Test 1 OK: %d seuils par défaut chargés", len(thresholds))

        # Test 2: Modifier une valeur et sauvegarder
        tuner.current_thresholds['vix'] = 6.0
        tuner.save_thresholds()

        # Test 3: Recréer un nouveau tuner et vérifier que la valeur modifiée est chargée
        tuner2 = OmegaTuner(thresholds_path=temp_path)
        thresholds2 = tuner2.load_current_thresholds(auto_save=False)
        assert thresholds2['vix'] == 6.0, "Valeur modifiée non persistée"
        logger.info("Test 2 OK: valeur VIX persistée (%.1f)", thresholds2['vix'])

        # Test 4: Vérifier l'historique
        assert len(tuner2.adjustment_history) == 0, "Historique devrait être vide"
        logger.info("Test 3 OK: historique vide comme attendu")

        return True

    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


if __name__ == '__main__':
    logger.info("Démarrage des tests OmegaTuner...")

    try:
        # Test 1: Chargement et sauvegarde
        if test_load_and_save():
            logger.info("✓ Test load/save PASSÉ")
        else:
            logger.error("✗ Test load/save ÉCHOUÉ")

        # Test 2: Ajustement avec données mock
        if test_tuner_with_mock_data():
            logger.info("✓ Test ajustement PASSÉ")
        else:
            logger.error("✗ Test ajustement ÉCHOUÉ")

        logger.info("=== Tous les tests terminés ===")

    except Exception as e:
        logger.exception("Exception durant les tests: %s", e)
        sys.exit(1)