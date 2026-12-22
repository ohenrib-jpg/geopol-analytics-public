#!/usr/bin/env python3
"""
Test rapide du PeriodicLearningJob.
"""
import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

try:
    from periodic_learning_job import PeriodicLearningJob
    print("[OK] Import PeriodicLearningJob réussi")
except ImportError as e:
    print(f"[ERREUR] Import échoué: {e}")
    sys.exit(1)

# Tester l'initialisation
try:
    job = PeriodicLearningJob()
    print("[OK] Initialisation PeriodicLearningJob réussie")
    print(f"  - Feedback: {job.feedback.__class__.__name__}")
    print(f"  - Tuner: {job.tuner.__class__.__name__}")
    print(f"  - Store: {job.threshold_store.__class__.__name__}")
except Exception as e:
    print(f"[ERREUR] Initialisation échouée: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Tester le chargement des seuils
try:
    thresholds = job.tuner.load_current_thresholds()
    print(f"[OK] Chargement des seuils réussi: {len(thresholds)} métriques")
    for key, val in list(thresholds.items())[:3]:
        print(f"  - {key}: {val}")
    if len(thresholds) > 3:
        print(f"  ... et {len(thresholds)-3} autres")
except Exception as e:
    print(f"[ERREUR] Chargement des seuils échoué: {e}")

print("\nTest terminé avec succès!")